"""A home oral anticoagulant held after an intracerebral hemorrhage is
restarted at the first outpatient visit on or after its rule's day
(Issue #4288).

The renewal prescription of that visit carries the held drug with its home
regimen, the drug is a current medication again, and the hold ends on the
visit day with the outcome ``resumed``. Before the day, at a visit that renews
no prescription, or without atrial fibrillation, the drug stays held. The
yearly profile no longer derives a drug with an open hold again (it used to
restart the anticoagulant silently on 1 January); once the hold has ended it
derives it as before.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim.locale.loader import load_chronic_followup, load_demographics
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator._setup import _activate_cached_person
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.types.patient import HeldMedication, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

ADMIT = date(2025, 8, 4)
DISCHARGE = date(2025, 8, 20)
APIXABAN = HomeMedication(drug_name="Apixaban", dose="2.5mg", route="PO", frequency="bid")
ASPIRIN = HomeMedication(drug_name="Aspirin", dose="100mg", route="PO", frequency="daily")
STATIN = HomeMedication(drug_name="Atorvastatin", dose="40mg", route="PO", frequency="daily")


def _hold(med: HomeMedication = APIXABAN) -> HeldMedication:
    return HeldMedication(
        medication=med, hold_date=DISCHARGE, admission_date=ADMIT, encounter_id="ENC-ICH", reason="hemorrhagic_stroke"
    )


def _with_held(
    patient_factory, chronic: tuple[str, ...] = ("I48.91",), held: tuple[HeldMedication, ...] | None = None
) -> PatientProfile:
    """A ``patient_factory`` patient on atorvastatin with the given held list."""
    p = patient_factory(patient_id="POP-4288", age=72, date_of_birth=date(1953, 1, 1), chronic_icds=list(chronic))
    p.current_medications = [STATIN]
    p.held_medications = list(held) if held is not None else [_hold()]
    return p


def _visit(patient: PatientProfile, when: date, code: str = "I48"):
    return _simulate_outpatient_visit(
        patient=patient,
        visit_type="chronic_followup",
        visit_date=datetime.combine(when, datetime.min.time()).replace(hour=10),
        roster=StaffRoster(),
        rng=np.random.default_rng(0),
        chronic_code=code,
        followup_spec=load_chronic_followup().get(code),
        country="US",
    )


def _rx(record) -> dict[str, dict]:
    return {it["drug_name"]: it for it in record.discharge_prescription.items}


def test_a_visit_before_the_day_keeps_the_hold(patient_factory) -> None:
    patient = _with_held(patient_factory)
    record = _visit(patient, date(2025, 9, 21))  # day 48 after the hemorrhage
    assert "Apixaban" not in _rx(record)
    (hold,) = patient.held_medications
    assert (hold.hold_end_date, hold.outcome) == (None, "")
    assert [m.drug_name for m in patient.current_medications] == ["Atorvastatin"]


def test_the_first_visit_on_the_day_restarts_the_home_regimen(patient_factory) -> None:
    patient = _with_held(patient_factory)
    record = _visit(patient, date(2025, 9, 22))  # day 49
    item = _rx(record)["Apixaban"]
    assert (item["dose"], item["route"], item["frequency"]) == ("2.5mg", "PO", "bid")
    (hold,) = patient.held_medications
    assert (hold.hold_end_date, hold.outcome) == (date(2025, 9, 22), "resumed")
    assert [m.drug_name for m in patient.current_medications] == ["Atorvastatin", "Apixaban"]
    # The next visit renews it as a current medication; the hold stays ended.
    later = _visit(patient, date(2025, 11, 21))
    assert "Apixaban" in _rx(later)
    assert hold.hold_end_date == date(2025, 9, 22)


def test_no_restart_without_atrial_fibrillation_or_for_an_antiplatelet(patient_factory) -> None:
    no_af = _with_held(patient_factory, chronic=("I10",))
    assert "Apixaban" not in _rx(_visit(no_af, date(2025, 12, 1), code="I10"))
    assert no_af.held_medications[0].hold_end_date is None
    antiplatelet = _with_held(patient_factory, held=(_hold(ASPIRIN),))
    assert "Aspirin" not in _rx(_visit(antiplatelet, date(2025, 12, 1)))
    assert antiplatelet.held_medications[0].hold_end_date is None


def test_a_visit_that_renews_no_prescription_restarts_nothing(patient_factory) -> None:
    from clinosim.simulator.outpatient import _renewal_prescription
    from clinosim.types.encounter import Encounter, EncounterType

    patient = _with_held(patient_factory)
    enc = Encounter(encounter_id="E", patient_id=patient.patient_id, encounter_type=EncounterType.OUTPATIENT)
    assert (
        _renewal_prescription(
            patient,
            {},
            enc,
            datetime(2025, 12, 1, 10),
            lab_results=(),
            country="US",
            post_discharge=False,
        )
        is None
    )
    assert patient.held_medications[0].hold_end_date is None


def test_the_restart_draws_nothing(patient_factory) -> None:
    """The visit's random stream ends in the same state with and without a due
    hold (the restart adds no draw)."""

    def end_state(held: tuple[HeldMedication, ...]) -> object:
        rng = np.random.default_rng(7)
        _simulate_outpatient_visit(
            patient=_with_held(patient_factory, held=held),
            visit_type="chronic_followup",
            visit_date=datetime(2025, 12, 1, 10),
            roster=StaffRoster(),
            rng=rng,
            chronic_code="I48",
            followup_spec=load_chronic_followup().get("I48"),
            country="US",
        )
        return rng.bit_generator.state

    assert end_state((_hold(),)) == end_state(())


def _person() -> PersonRecord:
    return PersonRecord(
        person_id="T-4288",
        household_id="HH-T-4288",
        age=72,
        sex="M",
        date_of_birth=date(1953, 1, 1),
        family_name="Test",
        given_name="Patient",
        chronic_conditions=["I48.91"],
    )


def _derived_anticoagulant(person: PersonRecord) -> HomeMedication:
    """The anticoagulant the 2026 profile derives for a person with atrial
    fibrillation (a person id whose derivation picks apixaban or warfarin)."""
    demo = load_demographics("US")
    for i in range(1, 40):
        person.person_id = f"T-4288-{i:03d}"
        profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
        derived = [m for m in profile.current_medications if m.drug_name in ("Apixaban", "Warfarin")]
        if derived:
            return derived[0]
    raise AssertionError("no person id derives an anticoagulant")


def test_the_yearly_profile_does_not_derive_a_drug_with_an_open_hold() -> None:
    person = _person()
    drug = _derived_anticoagulant(person)
    person.held_medications = [_hold(drug)]
    demo = load_demographics("US")
    profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
    assert drug.drug_name not in [m.drug_name for m in profile.current_medications]
    assert profile.held_medications == person.held_medications
    assert person.held_medications[0].hold_end_date is None


def test_the_yearly_profile_derives_the_drug_again_once_the_hold_ended() -> None:
    person = _person()
    drug = _derived_anticoagulant(person)
    hold = _hold(drug)
    hold.hold_end_date, hold.outcome = date(2025, 9, 22), "resumed"
    person.held_medications = [hold]
    demo = load_demographics("US")
    profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
    assert drug.drug_name in [m.drug_name for m in profile.current_medications]
    assert hold.hold_end_date == date(2025, 9, 22)


def test_the_yearly_profile_derives_no_other_drug_of_the_held_class() -> None:
    """The hold covers the class its protocol entry holds: with an open hold
    on one anticoagulant, the yearly profile derives no other anticoagulant
    either (a cohort patient held on edoxaban was given warfarin on
    1 January and then restarted on edoxaban as well)."""
    person = _person()
    drug = _derived_anticoagulant(person)
    other = HomeMedication(
        drug_name="Warfarin" if drug.drug_name == "Apixaban" else "Apixaban", dose="5mg", route="PO", frequency="daily"
    )
    person.held_medications = [_hold(other)]
    demo = load_demographics("US")
    profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
    assert drug.drug_name not in [m.drug_name for m in profile.current_medications]


def test_no_second_anticoagulant_is_restarted(patient_factory) -> None:
    patient = _with_held(patient_factory)
    warfarin = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")
    patient.current_medications = [STATIN, warfarin]
    rx = _rx(_visit(patient, date(2025, 12, 1)))
    assert "Apixaban" not in rx and "Warfarin" in rx
    assert [m.drug_name for m in patient.current_medications] == ["Atorvastatin", "Warfarin"]
