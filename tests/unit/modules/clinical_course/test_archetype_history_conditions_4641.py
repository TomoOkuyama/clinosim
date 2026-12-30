"""Archetype-modifier names decided by the history the record holds at admission (#4641)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_HISTORY_NAMES,
    ARCHETYPE_MODIFIER_PREDICATES,
    ARCHETYPE_STAY_KINDS,
    ArchetypeFacts,
    archetype_modifier_prevalence,
)
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids
from clinosim.types.patient import ChronicCondition, OutpatientVisitLedger
from clinosim.types.population import HospitalizationSummary

pytestmark = pytest.mark.unit

ADMITTED = date(2024, 6, 1)


def _prior_stay(disease: str, discharged: date, *, icu: bool = False, dx: str = "") -> HospitalizationSummary:
    return HospitalizationSummary(
        encounter_id="E",
        disease_id=disease,
        admission_date=discharged,
        discharge_date=discharged,
        los_days=1,
        outcome="discharged",
        discharge_diagnoses=[dx or disease],
        icu_transferred=icu,
    )


def _person_with(chronic: list[ChronicCondition] | None = None, stays: list[HospitalizationSummary] | None = None):
    ledger = OutpatientVisitLedger()
    ledger.hospitalizations.extend(stays or [])
    return SimpleNamespace(chronic_conditions=chronic or [], visit_ledger=ledger, current_medications=[])


def _holds(name: str, patient: object, admitted_on: date | None = ADMITTED) -> bool:
    predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(name)
    assert predicate is not None, name
    return bool(predicate.evaluate(ArchetypeFacts(None, patient, admitted_on)))


def test_prior_stroke_reads_the_problem_list() -> None:
    assert _holds("prior_stroke", _person_with([ChronicCondition(code="I69.3")]))
    assert _holds("prior_stroke", _person_with([ChronicCondition(code="I69.1")]))
    assert _holds("prior_stroke", _person_with([ChronicCondition(code="I63.9")]))
    assert not _holds("prior_stroke", _person_with([ChronicCondition(code="I10"), ChronicCondition(code="E11.9")]))
    assert not _holds("prior_stroke", _person_with())


def test_fev1_below_30_is_gold_stage_4_of_a_copd_problem() -> None:
    assert _holds("fev1_below_30", _person_with([ChronicCondition(code="J44.9", stage="GOLD 4")]))
    assert not _holds("fev1_below_30", _person_with([ChronicCondition(code="J44.9", stage="GOLD 3")]))
    assert not _holds("fev1_below_30", _person_with([ChronicCondition(code="N18.4", stage="GOLD 4")]))
    assert not _holds("fev1_below_30", _person_with())


def test_earlier_stays_are_those_discharged_on_or_before_the_admission() -> None:
    before = _person_with(stays=[_prior_stay("deep_vein_thrombosis", date(2024, 1, 5))])
    assert _holds("prior_vte", before)
    assert _holds("prior_vte", _person_with(stays=[_prior_stay("pulmonary_embolism", ADMITTED)]))
    # a stay after the admission is not history, and nor is any stay when the day is not given
    assert not _holds("prior_vte", _person_with(stays=[_prior_stay("deep_vein_thrombosis", date(2024, 6, 2))]))
    assert not _holds("prior_vte", before, admitted_on=None)
    assert not _holds("prior_vte", _person_with(stays=[_prior_stay("cellulitis", date(2024, 1, 5))]))
    assert not _holds("prior_vte", SimpleNamespace(chronic_conditions=[]))  # no ledger


def test_peptic_ulcer_history_reads_the_coded_discharge_diagnosis() -> None:
    assert _holds(
        "peptic_ulcer_history", _person_with(stays=[_prior_stay("gi_bleeding", date(2023, 5, 1), dx="K25.4")])
    )
    assert _holds(
        "peptic_ulcer_history", _person_with(stays=[_prior_stay("gi_bleeding", date(2023, 5, 1), dx="K26.4")])
    )
    assert not _holds(
        "peptic_ulcer_history", _person_with(stays=[_prior_stay("gi_bleeding", date(2023, 5, 1), dx="K92.2")])
    )


def test_icu_history_names() -> None:
    icu_copd = _person_with(stays=[_prior_stay("copd_exacerbation", date(2023, 5, 1), icu=True)])
    ward_asthma = _person_with(stays=[_prior_stay("asthma_exacerbation", date(2023, 5, 1), icu=False)])
    icu_asthma = _person_with(stays=[_prior_stay("asthma_exacerbation", date(2023, 5, 1), icu=True)])
    assert _holds("prior_icu_admission", icu_copd) and _holds("prior_icu_admission", icu_asthma)
    assert not _holds("prior_icu_admission", ward_asthma)
    # an ICU stay of another disease is not an ICU stay for asthma
    assert _holds("prior_icu_for_asthma", icu_asthma)
    assert not _holds("prior_icu_for_asthma", icu_copd) and not _holds("prior_icu_for_asthma", ward_asthma)


def test_prior_dka_episodes_counts_earlier_dka_stays() -> None:
    dka = [_prior_stay("diabetic_ketoacidosis", date(2023, m, 1)) for m in (1, 2, 3)]
    assert _holds("prior_dka_episodes >= 3", _person_with(stays=dka))
    assert not _holds("prior_dka_episodes >= 3", _person_with(stays=dka[:2]))
    assert _holds("prior_dka_episodes >= 1", _person_with(stays=dka[:1]))
    # the third stay discharged after the admission is not counted
    late = [*dka[:2], _prior_stay("diabetic_ketoacidosis", date(2024, 7, 1))]
    assert not _holds("prior_dka_episodes >= 3", _person_with(stays=late))
    assert not _holds("prior_dka_episodes >= 3", _person_with(stays=[_prior_stay("cellulitis", date(2023, 1, 1))] * 3))


def test_every_archetype_modifier_name_of_the_disease_yamls_is_evaluated() -> None:
    """No planned name is left: each condition is evaluated from what the record holds (Issue #4641)."""
    for disease in known_disease_ids():
        for mod in load_data_yaml(disease_yaml_path(disease)).get("archetype_modifiers") or []:
            predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(mod["condition"])
            assert predicate is not None and predicate.kind != PLANNED, (disease, mod["condition"])


def test_each_history_modifier_of_a_disease_has_a_measured_share() -> None:
    used: dict[str, set[str]] = {}
    for disease in known_disease_ids():
        for mod in load_data_yaml(disease_yaml_path(disease)).get("archetype_modifiers") or []:
            predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(mod["condition"])
            if predicate is not None and predicate.kind in ARCHETYPE_STAY_KINDS:
                used.setdefault(disease, set()).add(mod["condition"])
    assert used, "no history modifier"
    for disease, names in used.items():
        assert names <= set(archetype_modifier_prevalence(disease, "US")), (disease, names)
    assert {"prior_stroke", "fev1_below_30", "prior_vte", "peptic_ulcer_history"} <= ARCHETYPE_HISTORY_NAMES
