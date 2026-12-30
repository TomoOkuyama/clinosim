"""A home medication a disease protocol holds at discharge stays on the
patient's record as held (Issue #4243).

The discharge prescription replaces the person's current medications, so a
home anticoagulant held after an intracerebral hemorrhage used to leave the
record without a trace. The write-back of the stay now keeps it as a held
medication (the drug and its home regimen, the date of the discharge, the
holding protocol and the encounter), shared by the person and every cached
profile; it is not a current medication, so no visit renews it. A later
discharge prescription that carries the drug ends the hold (outcome
``prescribed``); the restart by rule and the yearly profile are covered by
``test_held_anticoagulant_restart_4288.py`` (Issue #4288).
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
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
            prescription_id="RX-T", patient_id=patient.patient_id, prescriber_id="PR", issue_datetime=ADMIT, items=items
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
        medication=APIXABAN,
        hold_date=date(2025, 8, 8),
        encounter_id="ENC-T-4243-1",
        reason="hemorrhagic_stroke",
        admission_date=date(2025, 8, 4),
    )
    assert held.hold_end_date is None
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
    assert (held.hold_end_date, held.outcome) == (date(2025, 11, 2), "prescribed")


def test_a_drug_held_again_keeps_its_first_hold_date() -> None:
    person = _person()
    _write_back_stay(person, "hemorrhagic_stroke", [STATIN_ITEM])
    _write_back_stay(
        person, "subdural_hematoma", [STATIN_ITEM], enc="ENC-T-4243-2", discharge=datetime(2025, 10, 1, 10, 0)
    )
    (held,) = person.held_medications
    assert (held.hold_date, held.reason, held.hold_end_date) == (date(2025, 8, 8), "hemorrhagic_stroke", None)


def test_cif_writes_the_held_list_only_when_there_is_one() -> None:
    patient = PatientProfile(patient_id="P")
    assert "held_medications" not in cif_record_dict(_discharged_record(patient, [STATIN_ITEM]))["patient"]
    patient.held_medications = [
        HeldMedication(medication=APIXABAN, hold_date=date(2025, 8, 8), encounter_id="E", reason="hemorrhagic_stroke")
    ]
    (row,) = cif_record_dict(_discharged_record(patient, [STATIN_ITEM]))["patient"]["held_medications"]
    assert row["medication"]["drug_name"] == "Apixaban" and row["reason"] == "hemorrhagic_stroke"


def test_a_later_discharge_with_another_drug_of_the_held_class_ends_the_hold() -> None:
    """Issue #4288: the hold covers the drugs its protocol entry holds
    together; a later discharge prescription with another anticoagulant ends
    the apixaban hold (the patient is anticoagulated again)."""
    person = _person()
    _write_back_stay(person, "hemorrhagic_stroke", [STATIN_ITEM])
    edoxaban = {"drug_name": "Edoxaban", "dose": "60mg", "route": "PO", "frequency": "daily", "duration_days": 28}
    later = datetime(2026, 3, 7, 10, 0)
    _write_back_stay(person, "pulmonary_embolism", [STATIN_ITEM, edoxaban], enc="ENC-T-4243-2", discharge=later)
    (held,) = person.held_medications
    assert (held.hold_end_date, held.outcome) == (date(2026, 3, 7), "prescribed")
