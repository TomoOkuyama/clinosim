"""A home medication a disease protocol holds at discharge stays on the
patient's record as held (Issue #4243).

The discharge prescription replaces the person's current medications, so a
home anticoagulant held after an intracerebral hemorrhage used to leave the
record without a trace. The write-back of the stay now keeps it as a held
medication (the drug and its home regimen, the date of the discharge, the
holding protocol and the encounter), shared by the person and every cached
profile; it is not a current medication, so no visit renews it. The hold ends
when the drug is a current medication again: a later discharge prescription
that carries it, or a later year's profile that derives it again.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator._setup import _activate_cached_person
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.encounter import Encounter, EncounterType, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import HeldMedication, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 8, 4, 13, 0)
DISCHARGE = datetime(2025, 8, 8, 12, 30)
APIXABAN = HomeMedication(drug_name="Apixaban", dose="5mg", route="PO", frequency="bid")
STATIN = HomeMedication(drug_name="Atorvastatin", dose="40mg", route="PO", frequency="daily")


def _person(chronic: list[str] | None = None) -> PersonRecord:
    return PersonRecord(
        person_id="T-4243",
        household_id="HH-T-4243",
        age=72,
        sex="M",
        date_of_birth=date(1953, 1, 1),
        family_name="Test",
        given_name="Patient",
        chronic_conditions=chronic or [],
        current_medications=[APIXABAN, STATIN],
    )


def _discharged_record(patient: PatientProfile, items: list[dict], *, enc: str = "ENC-T-4243-1", discharge=DISCHARGE):
    return CIFPatientRecord(
        patient=patient,
        encounters=[
            Encounter(
                encounter_id=enc,
                patient_id=patient.patient_id,
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=ADMIT,
                discharge_datetime=discharge,
            )
        ],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T", patient_id=patient.patient_id, prescriber_id="PR", issue_date=ADMIT, items=items
        ),
        home_medications_at_admission=[APIXABAN, STATIN],
    )


def _write_back_stay(person: PersonRecord, disease_id: str, items: list[dict], **kw) -> dict:
    patient = PatientProfile(patient_id=person.person_id, current_medications=[APIXABAN, STATIN])
    cache = {(person.person_id, 2025): patient}
    _deactivate_to_layer1(person, _discharged_record(patient, items, **kw), disease_id, patient_cache=cache)
    return cache


STATIN_ITEM = {"drug_name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "daily", "duration_days": 28}
APIXABAN_ITEM = {"drug_name": "Apixaban", "dose": "5mg", "route": "PO", "frequency": "bid", "duration_days": 28}


def test_a_protocol_held_home_anticoagulant_is_recorded_as_held() -> None:
    person = _person()
    cache = _write_back_stay(person, "hemorrhagic_stroke", [STATIN_ITEM])
    assert [m.drug_name for m in person.current_medications] == ["Atorvastatin"]
    (held,) = person.held_medications
    assert held == HeldMedication(
        medication=APIXABAN, held_on=date(2025, 8, 8), encounter_id="ENC-T-4243-1", reason="hemorrhagic_stroke"
    )
    assert held.ended_on is None
    profile = cache[(person.person_id, 2025)]
    assert profile.held_medications == person.held_medications
    assert [m.drug_name for m in profile.current_medications] == ["Atorvastatin"]


def test_no_hold_without_a_protocol_discharge_hold() -> None:
    person = _person()
    _write_back_stay(person, "bacterial_pneumonia", [STATIN_ITEM])
    assert person.held_medications == []


def test_a_disease_id_without_a_protocol_file_holds_nothing() -> None:
    person = _person()
    _write_back_stay(person, "hypertension", [STATIN_ITEM])
    assert person.held_medications == []


def test_a_later_discharge_that_prescribes_the_drug_ends_the_hold() -> None:
    person = _person()
    _write_back_stay(person, "hemorrhagic_stroke", [STATIN_ITEM])
    later = datetime(2025, 11, 2, 10, 0)
    _write_back_stay(
        person, "atrial_fibrillation_rvr", [STATIN_ITEM, APIXABAN_ITEM], enc="ENC-T-4243-2", discharge=later
    )
    (held,) = person.held_medications
    assert held.ended_on == date(2025, 11, 2)


def test_a_drug_held_again_keeps_its_first_hold_date() -> None:
    person = _person()
    _write_back_stay(person, "hemorrhagic_stroke", [STATIN_ITEM])
    _write_back_stay(
        person, "subdural_hematoma", [STATIN_ITEM], enc="ENC-T-4243-2", discharge=datetime(2025, 10, 1, 10, 0)
    )
    (held,) = person.held_medications
    assert (held.held_on, held.reason, held.ended_on) == (date(2025, 8, 8), "hemorrhagic_stroke", None)


def test_a_later_profile_that_derives_the_drug_again_ends_the_hold() -> None:
    """The yearly profile derives the home medications of the chronic
    conditions again (atrial fibrillation: an anticoagulant); a held drug it
    puts back is no longer held, from the first day of that year."""
    person = _person(["I48.91"])
    person.current_medications = []
    demo = load_demographics("US")
    cache: dict = {}
    profile = None
    for i in range(1, 40):
        person.person_id = f"T-4243-{i:03d}"
        profile = _activate_cached_person(person, as_of_year=2026, patient_cache=cache, master_seed=42, demo=demo)
        derived = [m for m in profile.current_medications if m.drug_name in ("Apixaban", "Warfarin")]
        if derived:
            break
    assert profile is not None and derived
    drug = derived[0]
    person.held_medications = [
        HeldMedication(medication=drug, held_on=date(2025, 8, 8), encounter_id="E1", reason="hemorrhagic_stroke"),
        HeldMedication(medication=STATIN, held_on=date(2025, 8, 8), encounter_id="E1", reason="hemorrhagic_stroke"),
    ]
    profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
    ended = {h.medication.drug_name: h.ended_on for h in profile.held_medications}
    assert profile.held_medications == person.held_medications
    assert ended[drug.drug_name] == date(2026, 1, 1)
    if not any(m.drug_name == "Atorvastatin" for m in profile.current_medications):
        assert ended["Atorvastatin"] is None


def test_cif_writes_the_held_list_only_when_there_is_one() -> None:
    patient = PatientProfile(patient_id="P")
    assert "held_medications" not in cif_record_dict(_discharged_record(patient, [STATIN_ITEM]))["patient"]
    patient.held_medications = [
        HeldMedication(medication=APIXABAN, held_on=date(2025, 8, 8), encounter_id="E", reason="hemorrhagic_stroke")
    ]
    (row,) = cif_record_dict(_discharged_record(patient, [STATIN_ITEM]))["patient"]["held_medications"]
    assert row["medication"]["drug_name"] == "Apixaban" and row["reason"] == "hemorrhagic_stroke"
