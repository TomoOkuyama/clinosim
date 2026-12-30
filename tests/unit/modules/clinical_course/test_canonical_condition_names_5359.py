"""One name per meaning in the condition vocabularies of the disease protocols (Issue #5359, naming-spec section 4).

No two names of a vocabulary table read the same thing, a retired name is rejected at load with the name that
replaced it, and the shipped disease protocols write lower-case names and the comparison form for an age.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pytest

import clinosim
from clinosim.codes.valuesets import concept_group, group_names
from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course import complication_risk_conditions as risk
from clinosim.modules.clinical_course import modifier_conditions as mc
from clinosim.modules.clinical_course.engine import (
    RISK_FACTOR_PREDICATES,
    validate_archetype_modifiers,
    validate_complication_risk_factors,
)
from clinosim.modules.clinical_course.predicates import load_retired_condition_names, retired_name_hint
from clinosim.modules.clinical_course.stay_risk_conditions import stay_risk_factors
from clinosim.modules.disease.protocol_blocks import SeverityModifier

pytestmark = pytest.mark.unit

_DISEASE_YAMLS = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_REGISTRIES = (mc.SEVERITY_MODIFIER_PREDICATES, mc.ARCHETYPE_MODIFIER_PREDICATES, RISK_FACTOR_PREDICATES)


def _duplicates(table: dict[str, object]) -> list[list[str]]:
    by_meaning: dict[str, list[str]] = defaultdict(list)
    for name, meaning in table.items():
        by_meaning[repr(meaning)].append(name)
    return sorted(sorted(names) for names in by_meaning.values() if len(names) > 1)


def test_no_two_internal_code_groups_have_the_same_members() -> None:
    groups = {
        name: (concept_group(name).match, tuple(sorted(concept_group(name).members)))
        for name in group_names()
        if concept_group(name).space == "internal"
    }
    assert _duplicates(groups) == []


def test_no_two_names_of_a_vocabulary_table_read_the_same_thing() -> None:
    assert _duplicates(dict(risk.CONTEXT_RESOLVED)) == []
    assert _duplicates(dict(risk.STATE_ALIASES)) == []
    assert _duplicates({n: spec.model_dump() for n, spec in stay_risk_factors().labs.items()}) == []
    assert _duplicates({n: spec.model_dump() for n, spec in stay_risk_factors().medications.items()}) == []
    assert risk.SEVERITY_ALIASES == frozenset()


def test_a_retired_name_is_unknown_and_its_replacement_resolves() -> None:
    retired = load_retired_condition_names()
    assert retired
    for old, new in retired.items():
        assert RISK_FACTOR_PREDICATES.resolve(old) is None, old
        assert mc.SEVERITY_MODIFIER_PREDICATES.resolve(old) is None, old
        assert any(registry.resolve(new) is not None for registry in _REGISTRIES), (old, new)


@pytest.mark.parametrize(
    ("name", "hint"),
    [
        ("pre_existing_CKD", "; write 'ckd' (docs/design-guides/naming-spec.md section 4)"),
        ("age_over_75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("age_under_5", "; write 'age < 5' (docs/design-guides/naming-spec.md section 4)"),
        ("COPD", "; write 'copd' (docs/design-guides/naming-spec.md section 4)"),
        ("not_a_condition", ""),
        ("age >= 75", ""),
        ("age ≥ 75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("age ≧ 75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("age ＞＝ 75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("age >= ７５", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("age\u3000<\u30005", "; write 'age < 5' (docs/design-guides/naming-spec.md section 4)"),
        ("age => 75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        ("Age >= 75", "; write 'age >= 75' (docs/design-guides/naming-spec.md section 4)"),
        (
            "coagulation_status ≦ 0.3",
            "; write 'coagulation_status <= 0.3' (docs/design-guides/naming-spec.md section 4)",
        ),
        ("ＣＫＤ", "; write 'ckd' (docs/design-guides/naming-spec.md section 4)"),
        ("a sentence that is not a condition", ""),
    ],
)
def test_the_hint_names_the_replacement(name: str, hint: str) -> None:
    assert retired_name_hint(name) == hint


@pytest.mark.parametrize(
    "text", ["age ≥ 75", "age ≧ 75", "age ＞＝ 75", "age >= ７５", "age\u3000>=\u300075", "age => 75"]
)
def test_a_comparison_is_written_with_half_width_characters_only(text: str) -> None:
    """A comparison typed with full-width characters or a one-character operator is not silently read:
    each vocabulary rejects it, and the hint is the half-width text, which resolves."""
    for registry in (mc.SEVERITY_MODIFIER_PREDICATES, mc.ARCHETYPE_MODIFIER_PREDICATES, RISK_FACTOR_PREDICATES):
        assert registry.resolve(text) is None, text
        assert registry.resolve("age >= 75") is not None
    assert "'age >= 75'" in retired_name_hint(text)


def test_each_loader_rejects_a_retired_name_with_the_replacement() -> None:
    with pytest.raises(ValueError, match=r"unknown severity modifier condition 'N18'; write 'ckd'"):
        SeverityModifier(condition="N18", severe_multiplier=1.5)
    with pytest.raises(ValueError, match=r"unknown risk factor 'intubation' .*; write 'mechanical_ventilation'"):
        validate_complication_risk_factors(
            "x", [{"name": "c", "risk_factors": [{"condition": "intubation", "multiplier": 2.0}]}], source="x.yaml"
        )
    with pytest.raises(ValueError, match=r"unknown archetype_modifier condition 'age_over_80'; write 'age >= 80'"):
        validate_archetype_modifiers("x", [{"condition": "age_over_80", "effect": {"a": 0.1}}], {"a"}, source="x.yaml")


def test_an_age_threshold_is_the_comparison_in_every_vocabulary() -> None:
    for registry in _REGISTRIES:
        assert registry.resolve("age >= 75").kind == "age", registry.vocabulary
        assert registry.resolve("age_over_75") is None, registry.vocabulary
    person = type("P", (), {"age": 75})()
    assert mc.evaluate_person_condition("age >= 75", person) and not mc.evaluate_person_condition("age > 75", person)
    assert not mc.evaluate_person_condition("age >= 75", object())  # a record without an age holds no threshold


def _authored_names() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for path in sorted(_DISEASE_YAMLS.glob("*.yaml")):
        data = load_data_yaml(path) or {}
        blocks = list((data.get("severity") or {}).get("modifiers") or []) + list(data.get("archetype_modifiers") or [])
        for comp in data.get("complications") or []:
            blocks += comp.get("risk_factors") or []
        out += [(path.name, str(b.get("condition", ""))) for b in blocks]
    return out


def test_the_shipped_protocols_write_lower_case_names_and_no_named_age() -> None:
    names = _authored_names()
    assert len(names) > 700
    assert [(f, n) for f, n in names if n != n.lower()] == []
    assert [(f, n) for f, n in names if re.fullmatch(r"age_(over|under)_[0-9]+", n)] == []
