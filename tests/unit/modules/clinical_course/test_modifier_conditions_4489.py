"""The severity-modifier and archetype-modifier vocabularies on the named-predicate registry (Issue #4489)."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

import clinosim
from clinosim.modules.clinical_course import modifier_conditions as mc
from clinosim.modules.clinical_course.engine import _evaluate_archetype_condition, validate_archetype_modifiers
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.disease import severity

pytestmark = pytest.mark.unit

_DIST = {"mild": 0.3, "moderate": 0.4, "severe": 0.3}


def test_severity_vocabulary_kinds() -> None:
    reg = mc.SEVERITY_MODIFIER_PREDICATES
    assert reg.names_of_kind(PLANNED) == mc.RESERVED_INTRINSIC_CONDITIONS
    assert mc.PERSON_CONDITIONS.isdisjoint(mc.RESERVED_INTRINSIC_CONDITIONS)
    assert reg.exact_names() == mc.PERSON_CONDITIONS | mc.RESERVED_INTRINSIC_CONDITIONS | mc.ARCHETYPE_HISTORY_NAMES
    assert (
        reg.names_of_kind("history") == mc.ARCHETYPE_HISTORY_NAMES
    )  # evaluated, like the archetype vocabulary (#4676)
    assert mc.ARCHETYPE_HISTORY_NAMES.isdisjoint(mc.PERSON_CONDITIONS | mc.RESERVED_INTRINSIC_CONDITIONS)
    assert mc.PATIENT_CONDITIONS <= mc.PERSON_CONDITIONS
    assert reg.resolve("age >= 70").kind == "age"  # any whole-number age threshold is the comparison form (#5359)
    assert reg.resolve("age_over_70") is None and reg.resolve("age == 70") is None
    # the names kept in disease.severity are derived from the registry
    assert severity.EVALUABLE_CONDITIONS == mc.PERSON_CONDITIONS | mc.ARCHETYPE_HISTORY_NAMES
    assert severity.RESERVED_INTRINSIC_CONDITIONS == mc.RESERVED_INTRINSIC_CONDITIONS
    assert severity.KNOWN_MODIFIER_CONDITIONS == reg.exact_names()


def test_archetype_vocabulary_kinds() -> None:
    reg = mc.ARCHETYPE_MODIFIER_PREDICATES
    assert reg.names_of_kind(PLANNED) == frozenset()  # every archetype name evaluates (Issue #4641)
    assert reg.names_of_kind("home_medication") == frozenset({"anticoagulant_use"})
    assert reg.names_of_kind("history") == mc.ARCHETYPE_HISTORY_NAMES
    assert reg.names_of_kind("person") == mc.PERSON_CONDITIONS
    kinds = {
        "age >= 80": "age",
        "  age<5 ": "age",
        "immune_reactivity < 0.3": "profile_threshold",
        "treatment_sensitivity == 1": "profile_threshold",
        "prior_dka_episodes >= 3": "stay_count",
        "diabetes": "person",
        "prior_stroke": "history",
        "anticoagulant_use": "home_medication",
    }
    for name, kind in kinds.items():
        predicate = reg.resolve(name)
        assert predicate is not None and predicate.kind == kind, name
    for unknown in (
        "bmi >= 30",
        "Age >= 80",
        "age => 80",
        "age >= x",
        "made_up",
        "",
        "prior_abdominal_surgery > 2",  # no source of a surgical history (Issue #4641)
        "tpa_received",  # decided after the archetype is chosen
        "sepsis",
    ):
        assert reg.resolve(unknown) is None, unknown


def test_planned_names_evaluate_false() -> None:
    rich = SimpleNamespace(age=90, bmi=40.0, smoking_status="current", chronic_conditions=["E11", "I50", "N18"])
    profile = SimpleNamespace(immune_reactivity=0.1, treatment_sensitivity=2.0)
    for name in mc.RESERVED_INTRINSIC_CONDITIONS:
        assert severity.evaluate_condition(name, rich) is False
    # the archetype vocabulary has no planned name since Issue #4641: the names the record does not decide
    # at admission are rejected at load, and a history name without a history is False
    for name in mc.ARCHETYPE_HISTORY_NAMES | {"prior_dka_episodes >= 1"}:
        assert _evaluate_archetype_condition(name, profile, rich) is False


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
    validate_archetype_modifiers("influenza", mods[:1] + [{"condition": "prior_stroke", "effect": {"a": 0.1}}], {"a"})
    # a decision made after the archetype is chosen is not accepted as a planned name (Issue #4641)
    with pytest.raises(ValueError, match="unknown archetype_modifier condition 'tpa_received'"):
        validate_archetype_modifiers("influenza", [{"condition": "tpa_received", "effect": {"a": 0.1}}], {"a"})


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
        "dataclasses",
        "datetime",
        "functools",
        "pathlib",
        "typing",
        "pydantic",
        "clinosim.codes.drugs",
        "clinosim.codes.valuesets",
        "clinosim.datafiles",
        "clinosim.modules.clinical_course.person_attributes",
        "clinosim.modules.clinical_course.predicates",
        "clinosim.types.clinical",
    }
