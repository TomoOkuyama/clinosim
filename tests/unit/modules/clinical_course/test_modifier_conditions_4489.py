"""The severity-modifier and archetype-modifier vocabularies on the named-predicate registry (Issue #4489)."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

import clinosim
from clinosim.modules.clinical_course import modifier_conditions as mc
from clinosim.modules.clinical_course.engine import _eval_archetype_condition, validate_archetype_modifiers
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.disease import severity

pytestmark = pytest.mark.unit

_DIST = {"mild": 0.3, "moderate": 0.4, "severe": 0.3}


def test_severity_vocabulary_kinds() -> None:
    reg = mc.SEVERITY_MODIFIER_PREDICATES
    assert reg.names_of_kind(PLANNED) == mc.RESERVED_INTRINSIC_CONDITIONS
    assert mc.PERSON_CONDITIONS.isdisjoint(mc.RESERVED_INTRINSIC_CONDITIONS)
    assert reg.exact_names() == mc.PERSON_CONDITIONS | mc.RESERVED_INTRINSIC_CONDITIONS
    assert mc.PATIENT_CONDITIONS <= mc.PERSON_CONDITIONS
    assert reg.resolve("age_over_70") is None  # only the four listed thresholds, unlike the risk factors
    # the names kept in disease.severity are derived from the registry
    assert severity.EVALUABLE_CONDITIONS == mc.PERSON_CONDITIONS
    assert severity.RESERVED_INTRINSIC_CONDITIONS == mc.RESERVED_INTRINSIC_CONDITIONS
    assert severity.KNOWN_MODIFIER_CONDITIONS == reg.exact_names()


def test_archetype_vocabulary_kinds() -> None:
    reg = mc.ARCHETYPE_MODIFIER_PREDICATES
    planned = (mc.ARCHETYPE_RESERVED_CONDITIONS | mc.RESERVED_INTRINSIC_CONDITIONS) - mc.ARCHETYPE_STAY_CONDITIONS
    assert reg.names_of_kind(PLANNED) == planned
    assert reg.names_of_kind("home_medication") == mc.ARCHETYPE_STAY_CONDITIONS
    assert reg.names_of_kind("person") == mc.PERSON_CONDITIONS
    kinds = {
        "age >= 80": "age",
        "  age<5 ": "age",
        "immune_reactivity < 0.3": "profile_threshold",
        "treatment_sensitivity == 1": "profile_threshold",
        "prior_dka_episodes >= 3": PLANNED,
        "prior_abdominal_surgery > 2": PLANNED,
        "diabetes": "person",
        "tpa_received": PLANNED,
    }
    for name, kind in kinds.items():
        predicate = reg.resolve(name)
        assert predicate is not None and predicate.kind == kind, name
    for unknown in ("bmi >= 30", "Age >= 80", "age => 80", "age >= x", "made_up", ""):
        assert reg.resolve(unknown) is None, unknown


def test_planned_names_evaluate_false() -> None:
    rich = SimpleNamespace(age=90, bmi=40.0, smoking_status="current", chronic_conditions=["E11", "I50", "N18"])
    profile = SimpleNamespace(immune_reactivity=0.1, treatment_sensitivity=2.0)
    for name in mc.RESERVED_INTRINSIC_CONDITIONS:
        assert severity.evaluate_condition(name, rich) is False
    for name in mc.ARCHETYPE_RESERVED_CONDITIONS | {"prior_dka_episodes >= 0", "prior_abdominal_surgery > -1"}:
        assert _eval_archetype_condition(name, profile, rich) is False


def test_unknown_severity_condition_names_the_file_and_key_path() -> None:
    block = {
        "distribution": _DIST,
        "modifiers": [{"condition": "diabetes", "severe_multiplier": 1.5}, {"condition": "diabetis"}],
    }
    with pytest.raises(ValueError) as err:
        severity._validate_severity_block("sepsis", block, None)
    assert str(err.value).startswith(
        "sepsis.yaml: severity.modifiers[1].condition: unknown severity modifier condition 'diabetis'"
    )
    with pytest.raises(ValueError, match=r"^custom\.yaml: severity\.modifiers\[0\]"):
        severity._validate_severity_block(
            "x", {"distribution": _DIST, "modifiers": [{"c": 1}]}, None, source="custom.yaml"
        )


def test_unknown_archetype_condition_names_the_file_and_key_path() -> None:
    mods = [{"condition": "age >= 80", "effect": {"a": 0.1}}, {"condition": "agee >= 80", "effect": {"a": 0.1}}]
    with pytest.raises(ValueError) as err:
        validate_archetype_modifiers("influenza", mods, {"a"})
    assert str(err.value).startswith(
        "influenza.yaml: archetype_modifiers[1].condition: unknown archetype_modifier condition 'agee >= 80'"
    )
    validate_archetype_modifiers("influenza", mods[:1] + [{"condition": "sepsis", "effect": {"a": 0.1}}], {"a"})


def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
        elif isinstance(node, ast.Import):
            out.update(alias.name for alias in node.names)
    return out


def test_clinical_course_does_not_import_disease_severity() -> None:
    """The dependency runs disease -> clinical_course: severity imports the vocabulary, not the reverse."""
    package = Path(clinosim.__file__).parent / "modules" / "clinical_course"
    offenders = sorted(
        str(p.relative_to(package)) for p in package.rglob("*.py") if "clinosim.modules.disease.severity" in _imports(p)
    )
    assert offenders == []
    assert _imports(package / "modifier_conditions.py") <= {
        "__future__",
        "collections.abc",
        "functools",
        "pathlib",
        "typing",
        "pydantic",
        "clinosim.codes.drugs",
        "clinosim.codes.valuesets",
        "clinosim.datafiles",
        "clinosim.modules.clinical_course.predicates",
    }
