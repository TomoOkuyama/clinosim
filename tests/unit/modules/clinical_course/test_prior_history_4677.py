"""History that precedes the simulated window, among the admitted patients of a disease (#4677)."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_MODIFIER_PREDICATES,
    HISTORY_KINDS,
    SEVERITY_MODIFIER_PREDICATES,
    ArchetypeFacts,
    archetype_modifier_prevalence,
)
from clinosim.modules.clinical_course.prior_history import (
    PRE_WINDOW_DATE,
    SEEDED_ID_PREFIX,
    load_prior_history_prevalence,
    seed_prior_history,
)
from clinosim.modules.disease.reference_ids import known_disease_ids
from clinosim.types.patient import ChronicCondition, OutpatientVisitLedger

pytestmark = pytest.mark.unit

ADMITTED = date(2023, 1, 2)
rng = np.random.default_rng(20230102)


def _admitted_patient(i: int) -> SimpleNamespace:
    return SimpleNamespace(patient_id=f"P{i:05d}", chronic_conditions=[], visit_ledger=OutpatientVisitLedger())


def _holds(name: str, patient: object) -> bool:
    predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(name)
    assert predicate is not None
    return bool(predicate.evaluate(ArchetypeFacts(None, patient, ADMITTED)))


def _seeded_stays(patient: SimpleNamespace, name: str) -> int:
    return sum(h.encounter_id.startswith(SEEDED_ID_PREFIX + name) for h in patient.visit_ledger.hospitalizations)


def test_every_entry_names_a_disease_a_history_name_and_a_stay_that_makes_the_name_true() -> None:
    entries = load_prior_history_prevalence().prevalence
    assert entries
    for disease, names in entries.items():
        assert disease in known_disease_ids()
        for name, entry in names.items():
            assert SEVERITY_MODIFIER_PREDICATES.resolve(name).kind in HISTORY_KINDS, name
            patient = _admitted_patient(0)
            for i in range(2000):
                patient = _admitted_patient(i)
                seed_prior_history(patient, disease, rng, "US")
                if patient.visit_ledger.hospitalizations:
                    break
            assert _seeded_stays(patient, name) == entry.count
            assert _holds(name, patient), (disease, name)
            assert SEVERITY_MODIFIER_PREDICATES.resolve(name).evaluate(patient)
            assert 0.0 < entry.share < 1.0


def test_a_patient_who_holds_the_history_is_not_given_it_again() -> None:
    patient = _admitted_patient(1)
    patient.chronic_conditions = [ChronicCondition(code="I69.3")]
    for i in range(300):
        patient.visit_ledger = OutpatientVisitLedger()
        seed_prior_history(patient, "cerebral_infarction", rng, "US")
        assert patient.visit_ledger.hospitalizations == []


def test_the_total_share_is_the_published_share() -> None:
    """The record holds `recorded_share` without the table; a patient who does not is given the history with the
    remaining probability, so the total is `share`."""
    n = 20000
    for disease, names in load_prior_history_prevalence().prevalence.items():
        for name, entry in names.items():
            held = 0
            for i in range(n):
                patient = _admitted_patient(i)
                seed_prior_history(patient, disease, rng, "US")
                held += _seeded_stays(patient, name) > 0
            assert held / n == pytest.approx(entry.added_share, abs=0.012), (disease, name)
            assert entry.recorded_share + (1 - entry.recorded_share) * entry.added_share == pytest.approx(entry.share)


def test_a_name_is_decided_once_per_person_with_one_draw() -> None:
    patient = _admitted_patient(1)
    r = np.random.default_rng(5)
    seed_prior_history(patient, "deep_vein_thrombosis", r, "US")
    after_first = r.bit_generator.state
    held = list(patient.visit_ledger.hospitalizations)
    for _ in range(3):
        seed_prior_history(patient, "deep_vein_thrombosis", r, "US")
    assert r.bit_generator.state == after_first  # no further draw, no second chance
    assert patient.visit_ledger.hospitalizations == held
    assert patient.visit_ledger.prior_history_decided == {"prior_vte"}
    same = np.random.default_rng(5)
    other = _admitted_patient(1)
    seed_prior_history(other, "deep_vein_thrombosis", same, "US")
    assert [h.encounter_id for h in other.visit_ledger.hospitalizations] == [h.encounter_id for h in held]


def test_a_stay_precedes_the_window_and_a_disease_without_an_entry_is_untouched() -> None:
    for i in range(500):
        patient = _admitted_patient(i)
        seed_prior_history(patient, "cerebral_infarction", rng, "US")
        for h in patient.visit_ledger.hospitalizations:
            assert h.discharge_date == PRE_WINDOW_DATE < ADMITTED
    patient = _admitted_patient(0)
    seed_prior_history(patient, "copd_exacerbation", rng, "US")  # no sourced share: not seeded
    seed_prior_history(SimpleNamespace(patient_id="x"), "gi_bleeding", rng, "US")  # no ledger: nothing to write
    assert patient.visit_ledger.hospitalizations == []


def test_the_names_without_a_sourced_share_are_not_seeded() -> None:
    seeded = {n for names in load_prior_history_prevalence().prevalence.values() for n in names}
    assert seeded == {"prior_stroke", "prior_vte", "peptic_ulcer_history", "prior_dka_episodes >= 3"}


def test_a_history_known_for_one_country_is_not_drawn_elsewhere() -> None:
    """The share of admissions with three or more earlier DKA stays is known for the United States only (#4714)."""
    name = "prior_dka_episodes >= 3"
    generator = np.random.default_rng(3)
    before = generator.bit_generator.state
    for i in range(200):
        patient = _admitted_patient(i)
        seed_prior_history(patient, "diabetic_ketoacidosis", generator, "JP")
        assert patient.visit_ledger.hospitalizations == []
        assert patient.visit_ledger.prior_history_decided == set()
    assert generator.bit_generator.state == before
    assert archetype_modifier_prevalence("diabetic_ketoacidosis", "JP")[name] == 0.0


def test_the_centring_share_of_a_country_is_the_share_its_admissions_are_given() -> None:
    for disease, names in load_prior_history_prevalence().prevalence.items():
        for name, entry in names.items():
            for country in entry.countries:
                assert archetype_modifier_prevalence(disease, country)[name] == pytest.approx(entry.share)


def test_an_admission_given_as_a_date_time_reads_the_earlier_stays() -> None:
    patient = _admitted_patient(0)
    patient.visit_ledger.hospitalizations = [
        SimpleNamespace(disease_id="diabetic_ketoacidosis", discharge_date=PRE_WINDOW_DATE) for _ in range(3)
    ]
    predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve("prior_dka_episodes >= 3")
    assert predicate is not None
    assert predicate.evaluate(ArchetypeFacts(None, patient, datetime(2023, 1, 2, 9, 30)))


def test_earlier_stays_of_the_window_count_toward_the_number() -> None:
    """A patient whose record already holds three DKA stays is not given more."""
    patient = _admitted_patient(0)
    for i in range(300):
        patient.visit_ledger = OutpatientVisitLedger()
        patient.visit_ledger.hospitalizations = [
            SimpleNamespace(encounter_id=f"E{k}", disease_id="diabetic_ketoacidosis", discharge_date=PRE_WINDOW_DATE)
            for k in range(3)
        ]
        seed_prior_history(patient, "diabetic_ketoacidosis", rng, "US")
        assert len(patient.visit_ledger.hospitalizations) == 3
