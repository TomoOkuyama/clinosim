"""The history names are evaluated the same way in the three condition vocabularies (#4676)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course import modifier_conditions as mc
from clinosim.modules.clinical_course.complication_risk_conditions import RiskFactorFacts
from clinosim.modules.clinical_course.engine import RISK_FACTOR_PREDICATES
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_HISTORY_NAMES,
    ARCHETYPE_MODIFIER_PREDICATES,
    HISTORY_KINDS,
    SEVERITY_MODIFIER_PREDICATES,
    ArchetypeFacts,
)
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.disease import severity
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.patient import ChronicCondition, OutpatientVisitLedger
from clinosim.types.population import HospitalizationSummary

pytestmark = pytest.mark.unit

ADMITTED = date(2024, 6, 1)


def _earlier_stay(disease: str, *, icu: bool = False, dx: str = "") -> HospitalizationSummary:
    return HospitalizationSummary(
        encounter_id="E",
        disease_id=disease,
        admission_date=date(2023, 5, 1),
        discharge_date=date(2023, 5, 3),
        los_days=2,
        outcome="discharged",
        discharge_diagnoses=[dx or disease],
        icu_transferred=icu,
    )


def _person_holding(chronic: list[Any] | None = None, stays: list[HospitalizationSummary] | None = None, **kw: Any):
    ledger = OutpatientVisitLedger()
    ledger.hospitalizations.extend(stays or [])
    return SimpleNamespace(chronic_conditions=chronic or [], visit_ledger=ledger, current_medications=[], **kw)


def _in_all(name: str, record: Any) -> tuple[bool, bool, bool]:
    sev = SEVERITY_MODIFIER_PREDICATES.resolve(name)
    risk = RISK_FACTOR_PREDICATES.resolve(name)
    arch = ARCHETYPE_MODIFIER_PREDICATES.resolve(name)
    assert sev is not None and risk is not None and arch is not None, name
    assert PLANNED not in (sev.kind, risk.kind, arch.kind), name
    return (
        bool(sev.evaluate(record)),
        bool(risk.evaluate(RiskFactorFacts(None, record, 1, "moderate", None))),
        bool(arch.evaluate(ArchetypeFacts(None, record, ADMITTED))),
    )


CASES = [
    ("prior_stroke", dict(chronic=[ChronicCondition(code="I69.3")]), True),
    ("prior_stroke", dict(chronic=[ChronicCondition(code="I10")]), False),
    ("FEV1_below_30", dict(chronic=[ChronicCondition(code="J44.9", stage="GOLD 4")]), True),
    ("FEV1_below_30", dict(chronic=[ChronicCondition(code="J44.9", stage="GOLD 2")]), False),
    ("prior_vte", dict(stays=[_earlier_stay("deep_vein_thrombosis")]), True),
    ("prior_vte", dict(stays=[_earlier_stay("cellulitis")]), False),
    ("peptic_ulcer_history", dict(stays=[_earlier_stay("gi_bleeding", dx="K25.4")]), True),
    ("peptic_ulcer_history", dict(stays=[_earlier_stay("gi_bleeding", dx="K92.2")]), False),
    ("prior_icu_admission", dict(stays=[_earlier_stay("copd_exacerbation", icu=True)]), True),
    ("prior_icu_admission", dict(stays=[_earlier_stay("copd_exacerbation")]), False),
    ("prior_icu_for_asthma", dict(stays=[_earlier_stay("asthma_exacerbation", icu=True)]), True),
    ("prior_icu_for_asthma", dict(stays=[_earlier_stay("copd_exacerbation", icu=True)]), False),
    ("prior_dka_episodes >= 2", dict(stays=[_earlier_stay("diabetic_ketoacidosis")] * 2), True),
    ("prior_dka_episodes >= 2", dict(stays=[_earlier_stay("diabetic_ketoacidosis")]), False),
]


@pytest.mark.parametrize(("name", "kw", "expected"), CASES)
def test_a_name_decides_the_same_in_every_vocabulary(name: str, kw: dict[str, Any], expected: bool) -> None:
    assert _in_all(name, _person_holding(**kw)) == (expected, expected, expected)


def test_a_person_record_states_the_copd_stage_through_the_longitudinal_history() -> None:
    """The severity draw reads a person record, whose problem list is code strings."""
    person = _person_holding(
        ["J44.9"], longitudinal_history=[YearSnapshot(year=2023, chronic_stages={"J44": "GOLD 4"})]
    )
    assert SEVERITY_MODIFIER_PREDICATES.resolve("FEV1_below_30").evaluate(person)
    earlier = _person_holding(
        ["J44.9"],
        longitudinal_history=[
            YearSnapshot(year=2022, chronic_stages={"J44": "GOLD 4"}),
            YearSnapshot(year=2023, chronic_stages={"J44": "GOLD 3"}),
        ],
    )
    assert not SEVERITY_MODIFIER_PREDICATES.resolve("FEV1_below_30").evaluate(earlier)
    assert not SEVERITY_MODIFIER_PREDICATES.resolve("FEV1_below_30").evaluate(
        _person_holding(["I10"], longitudinal_history=[YearSnapshot(year=2023, chronic_stages={"J44": "GOLD 4"})])
    )


def test_no_ledger_is_no_history() -> None:
    bare = SimpleNamespace(chronic_conditions=[])
    for name in ("prior_vte", "prior_icu_admission", "prior_dka_episodes >= 1"):
        assert _in_all(name, bare) == (False, False, False)


def test_the_history_names_are_not_person_conditions() -> None:
    assert ARCHETYPE_HISTORY_NAMES.isdisjoint(mc.PERSON_CONDITIONS)
    for kind in HISTORY_KINDS:
        assert kind in {"history", "stay_count"}


def test_no_history_name_of_a_disease_yaml_is_planned_in_any_vocabulary() -> None:
    seen = 0
    for disease in known_disease_ids():
        data = load_data_yaml(disease_yaml_path(disease))
        conditions = [m["condition"] for m in (data.get("severity") or {}).get("modifiers") or []]
        conditions += [rf["condition"] for c in data.get("complications") or [] for rf in c.get("risk_factors") or []]
        for cond in conditions:
            if cond in ARCHETYPE_HISTORY_NAMES:
                seen += 1
                reg = SEVERITY_MODIFIER_PREDICATES if cond in str(data["severity"]) else RISK_FACTOR_PREDICATES
                assert reg.resolve(cond).kind == "history", (disease, cond)
    assert seen >= 4


def test_severity_draw_is_centred_on_the_expected_multiplier(monkeypatch: pytest.MonkeyPatch) -> None:
    dist = {"mild": 0.3, "moderate": 0.4, "severe": 0.3}
    mods = [{"condition": "prior_icu_admission", "severe_multiplier": 2.0}]
    holder = _person_holding(stays=[_earlier_stay("copd_exacerbation", icu=True)])
    other = _person_holding()
    assert severity._apply_modifiers(dist, mods, holder)["severe"] == pytest.approx(0.6)
    assert severity._apply_modifiers(dist, mods, other)["severe"] == pytest.approx(0.3)
    expected = {"severe": 1.2}  # a 20 % share: 1 + 0.2 * (2.0 - 1)
    assert severity._apply_modifiers(dist, mods, holder, expected)["severe"] == pytest.approx(0.5)
    assert severity._apply_modifiers(dist, mods, other, expected)["severe"] == pytest.approx(0.25)
    # the mean over the cohort is the authored weight
    share = 0.2
    mean = share * 0.5 + (1 - share) * 0.25
    assert mean == pytest.approx(0.3)


def test_each_history_severity_modifier_has_a_measured_expectation() -> None:
    for disease in known_disease_ids():
        mods = (load_data_yaml(disease_yaml_path(disease)).get("severity") or {}).get("modifiers") or []
        for mod in mods:
            predicate = SEVERITY_MODIFIER_PREDICATES.resolve(mod["condition"])
            if predicate is not None and predicate.kind in HISTORY_KINDS:
                cats = {k.removesuffix("_multiplier") for k in mod if k.endswith("_multiplier")}
                assert cats <= set(mc.expected_severity_multiplier(disease)), (disease, mod["condition"])
