"""One name per meaning in the condition vocabularies of the disease protocols (Issue #5359, naming-spec section 4).

No two names of a vocabulary table read the same thing, a retired name is rejected at load with the name that
replaced it, and the shipped disease protocols write lower-case names and the comparison form for an age.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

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
from clinosim.modules.clinical_course.predicates import PLANNED, load_retired_condition_names, retired_name_hint
from clinosim.modules.clinical_course.stay_risk_conditions import STAY_LAB, load_stay_risk_factors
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
    assert _duplicates({n: spec.model_dump() for n, spec in load_stay_risk_factors().labs.items()}) == []
    assert _duplicates({n: spec.model_dump() for n, spec in load_stay_risk_factors().medications.items()}) == []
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


# --- A limit is written in a comparison, not in a name ---


def _result(lab: str, value: float, hour: int) -> SimpleNamespace:
    return SimpleNamespace(
        lab_name=lab, value=value, flag="", result_datetime=datetime(2025, 1, 1) + timedelta(hours=hour)
    )


def _risk(name: str, ctx: risk.ComplicationContext | None, day: int = 1) -> bool:
    predicate = RISK_FACTOR_PREDICATES.resolve(name)
    assert predicate is not None, name
    facts = risk.RiskFactorFacts(state=None, patient=SimpleNamespace(), day=day, severity="moderate", context=ctx)
    return bool(predicate.evaluate(facts))


def test_a_stay_lab_limit_is_a_comparison_on_a_declared_reading() -> None:
    """``bun > 80`` reads the latest BUN of the stay, as the retired name ``bun_above_80`` did; the limit is in
    the disease file, so another limit or operator needs no new entry."""
    assert RISK_FACTOR_PREDICATES.resolve("bun > 80").kind == STAY_LAB
    late = risk.ComplicationContext(lab_results=[_result("BUN", 40, 0), _result("BUN", 81, 24)])
    assert _risk("bun > 80", late) and not _risk("bun > 81", late) and _risk("bun >= 81", late)
    assert not _risk("bun > 80", risk.ComplicationContext(lab_results=[_result("BUN", 90, 0), _result("BUN", 80, 24)]))
    assert _risk("inr > 2.5", risk.ComplicationContext(lab_results=[_result("PT_INR", 2.6, 0)]))
    assert not _risk("bun > 80", risk.ComplicationContext()) and not _risk("bun > 80", None)  # never resulted
    assert RISK_FACTOR_PREDICATES.resolve("creatinine > 2") is None  # not a declared reading: unknown, not False
    either = [_result("K", 6.2, 0)], [_result("K", 2.9, 0)]
    assert all(_risk("potassium_derangement", risk.ComplicationContext(lab_results=r)) for r in either)
    assert not _risk("potassium_derangement", risk.ComplicationContext(lab_results=[_result("K", 4.5, 0)]))


def test_a_stay_duration_is_a_comparison_on_the_days_since_it_started() -> None:
    """``icu_days > 7`` is more than seven days since the ICU day, as ``icu_stay_over_7_days`` was."""
    ctx = risk.ComplicationContext(icu_day=1, intubated_day=3, antibiotic_start_day=0)
    assert not _risk("icu_days > 7", ctx, day=8) and _risk("icu_days > 7", ctx, day=9)
    assert not _risk("mechanical_ventilation_days > 7", ctx, day=10) and _risk(
        "mechanical_ventilation_days > 7", ctx, day=11
    )
    assert not _risk("antibiotic_days > 7", ctx, day=7) and _risk("antibiotic_days > 7", ctx, day=8)
    assert _risk("antibiotic_days >= 7", ctx, day=7)
    assert not _risk("icu_days > 7", risk.ComplicationContext(), day=30) and not _risk("icu_days > 7", None, day=30)
    assert RISK_FACTOR_PREDICATES.resolve("icu_days > 7").kind == "context"


def test_a_limit_on_a_value_not_read_yet_is_a_planned_comparison() -> None:
    """A comparison on a variable the evaluators do not read is accepted, is False, and is reported as planned;
    a comparison on a variable nobody declared is unknown."""
    for name in ("ejection_fraction < 30", "ph < 7.0", "platelets < 50", "sodium < 125", "glucose_drop_per_hour > 100"):
        predicate = RISK_FACTOR_PREDICATES.resolve(name)
        assert predicate is not None and predicate.kind == PLANNED and not _risk(name, risk.ComplicationContext())
    for name in ("gcs < 8", "apache_ii > 8", "symptom_duration_hours > 48"):
        predicate = mc.SEVERITY_MODIFIER_PREDICATES.resolve(name)
        assert predicate is not None and predicate.kind == PLANNED and not predicate.evaluate(SimpleNamespace(age=80))
    assert RISK_FACTOR_PREDICATES.resolve("lactate > 4") is None
    assert mc.SEVERITY_MODIFIER_PREDICATES.resolve("ejection_fraction < 30") is None


def test_no_shipped_condition_writes_a_limit_into_a_name() -> None:
    named = re.compile(r"_(over|under|above|below)_?[0-9]")
    assert not [(file_name, name) for file_name, name in _authored_names() if named.search(name)]
    assert load_retired_condition_names()["bun_above_80"] == "bun > 80"
    assert (
        retired_name_hint("ef_below_30")
        == "; write 'ejection_fraction < 30' (docs/design-guides/naming-spec.md section 4)"
    )
