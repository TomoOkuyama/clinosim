"""Issue #4577: an encounter's record lists the medications current at the
encounter's own date, never a drug the patient first started later.

The per-year profiles of a person share one ``PatientProfile``, whose
``current_medications`` the simulation keeps replacing (a discharge
prescription, a statin titration, the longitudinal engine). Records are
written after the forward loop, so a record that copied the shared list
listed, for a 2023 outpatient visit, the drugs a 2024 stay started. The
CIF writer and the post-records monitoring enricher now read the list the
record's encounter began with (``medication_timeline.medications_of_record``).
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.monitoring.enricher import enrich_medication_monitoring
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.modules.patient.medication_timeline import (
    medications_of_record,
    note_encounter_medications,
    with_medications,
)
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import HomeMedication, PatientProfile

pytestmark = pytest.mark.unit

AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")
WARFARIN = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")


def _encounter(eid: str, kind: EncounterType, start: datetime, end: datetime | None = None) -> Encounter:
    return Encounter(
        encounter_id=eid,
        patient_id="POP-4577",
        encounter_type=kind,
        admission_datetime=start,
        discharge_datetime=end,
        attending_physician_id="STAFF-DOC-001",
    )


def _patient_whose_later_stay_starts_warfarin() -> tuple[PatientProfile, CIFPatientRecord, CIFPatientRecord]:
    """A 2023 outpatient visit on amlodipine, then a 2024 stay whose discharge
    starts warfarin. Both records share the patient, as in the forward loop."""
    patient = PatientProfile(patient_id="POP-4577", age=70, sex="M", current_medications=[AMLODIPINE])
    patient.visit_ledger.medications_at_activation = (AMLODIPINE,)
    visit = CIFPatientRecord(
        patient=patient,
        encounters=[_encounter("ENC-4577-OPD", EncounterType.OUTPATIENT, datetime(2023, 5, 1, 10, 0))],
        home_medications_at_admission=[AMLODIPINE],
    )
    note_encounter_medications(visit)
    stay = CIFPatientRecord(
        patient=patient,
        encounters=[
            _encounter("ENC-4577-IP", EncounterType.INPATIENT, datetime(2024, 4, 2, 13, 0), datetime(2024, 4, 8, 11, 0))
        ],
        home_medications_at_admission=[AMLODIPINE],
    )
    patient.current_medications = [AMLODIPINE, WARFARIN]  # the stay's discharge prescription
    note_encounter_medications(stay)
    return patient, visit, stay


def _names(rows: list) -> list[str]:
    return [r["drug_name"] if isinstance(r, dict) else r.drug_name for r in rows]


# --- CIF writer ---------------------------------------------------------------


def test_an_earlier_record_does_not_list_a_drug_a_later_stay_started() -> None:
    _, visit, stay = _patient_whose_later_stay_starts_warfarin()
    assert _names(cif_record_dict(visit)["patient"]["current_medications"]) == ["Amlodipine"]
    # The stay's record lists what the patient took when it began, too.
    assert _names(cif_record_dict(stay)["patient"]["current_medications"]) == ["Amlodipine"]


def test_a_record_without_a_snapshot_lists_the_medications_on_its_date() -> None:
    patient, _, _ = _patient_whose_later_stay_starts_warfarin()
    earlier = CIFPatientRecord(
        patient=patient,
        encounters=[_encounter("ENC-4577-ABT", EncounterType.OUTPATIENT, datetime(2023, 9, 1, 9, 0))],
    )
    later = CIFPatientRecord(
        patient=patient,
        encounters=[_encounter("ENC-4577-LATE", EncounterType.OUTPATIENT, datetime(2024, 6, 1, 9, 0))],
    )
    assert _names(cif_record_dict(earlier)["patient"]["current_medications"]) == ["Amlodipine"]
    assert _names(cif_record_dict(later)["patient"]["current_medications"]) == ["Amlodipine", "Warfarin"]


def test_the_shared_patient_keeps_its_live_list() -> None:
    patient, visit, _ = _patient_whose_later_stay_starts_warfarin()
    cif_record_dict(visit)
    assert _names(patient.current_medications) == ["Amlodipine", "Warfarin"]


def test_medications_of_record_prefers_the_records_snapshot() -> None:
    patient, visit, _ = _patient_whose_later_stay_starts_warfarin()
    assert medications_of_record(visit) == [AMLODIPINE]
    empty = CIFPatientRecord(
        patient=patient,
        encounters=[_encounter("ENC-4577-NB", EncounterType.INPATIENT, datetime(2024, 6, 1, 9, 0))],
        home_medications_at_admission=[],
    )
    assert medications_of_record(empty) == []


def test_with_medications_copies_only_when_the_list_differs() -> None:
    patient, _, _ = _patient_whose_later_stay_starts_warfarin()
    assert with_medications(patient, list(patient.current_medications)) is patient
    earlier = with_medications(patient, [AMLODIPINE])
    assert earlier is not patient and earlier.current_medications == [AMLODIPINE]
    assert patient.current_medications == [AMLODIPINE, WARFARIN]


# --- monitoring enricher (post-records) ---------------------------------------


def _ctx(records: list) -> object:
    from types import SimpleNamespace

    return SimpleNamespace(config=SimpleNamespace(country="US"), master_seed=42, records=records)


def test_no_warfarin_monitoring_at_a_visit_before_warfarin_was_started() -> None:
    _, visit, _ = _patient_whose_later_stay_starts_warfarin()
    enrich_medication_monitoring(_ctx([visit]))
    assert not [o for o in visit.orders if "Warfarin" in (o.clinical_intent or "")]


def test_warfarin_monitoring_at_a_visit_after_warfarin_was_started() -> None:
    patient, _, _ = _patient_whose_later_stay_starts_warfarin()
    after = CIFPatientRecord(
        patient=patient,
        encounters=[_encounter("ENC-4577-OPD2", EncounterType.OUTPATIENT, datetime(2024, 6, 1, 10, 0))],
        home_medications_at_admission=[AMLODIPINE, WARFARIN],
    )
    enrich_medication_monitoring(_ctx([after]))
    assert [o.display_name for o in after.orders if "Warfarin" in (o.clinical_intent or "")] == ["PT_INR"]
