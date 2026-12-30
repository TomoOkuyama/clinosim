"""Builders of whole stays for the end-date output view tests (``clinosim.simulator.snapshot_view``)."""

from __future__ import annotations

from datetime import datetime, timedelta

from clinosim.types.clinical import ClinicalDiagnosis
from clinosim.types.encounter import (
    ADLAssessment,
    Encounter,
    EncounterStatus,
    EncounterType,
    MedicationAdministration,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
    PrescriptionRecord,
    VitalSignRecord,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile, PersonName
from clinosim.types.procedure import ProcedureRecord


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


def inpatient_record(
    *,
    admit: str,
    discharge: str,
    died: bool = False,
    lab_reported: str | None = None,
    patient_id: str = "POP-000001",
    encounter_id: str = "ENC-1",
) -> CIFPatientRecord:
    """A stay simulated whole: one vital sign, lab order, dose, assessment and procedure a day, then the discharge.

    ``lab_reported`` is the report time of the one lab order ``LAB-1`` (reported the morning after the last day when
    omitted). ``died`` marks the stay as an in-hospital death at the discharge.
    """
    admitted, discharged = _dt(admit), _dt(discharge)
    days = (discharged.date() - admitted.date()).days + 1
    reported = _dt(lab_reported) if lab_reported else discharged + timedelta(hours=20)
    record = CIFPatientRecord(
        patient=PatientProfile(patient_id=patient_id, age=70, sex="M"),
        encounters=[
            Encounter(
                encounter_id=encounter_id,
                patient_id=patient_id,
                encounter_type=EncounterType.INPATIENT,
                status=EncounterStatus.COMPLETED,
                admission_datetime=admitted,
                discharge_datetime=discharged,
                discharge_disposition="expired" if died else "home",
                discharging_physician_id="DR-1",
            )
        ],
        clinical_diagnosis=ClinicalDiagnosis(),
        discharge_prescription=PrescriptionRecord(),
        deceased=died,
        death_day=days - 1 if died else None,
    )
    for d in range(days):
        at = admitted + timedelta(days=d, hours=2)
        record.vital_signs.append(VitalSignRecord(recorded_datetime=at))
        record.medication_administrations.append(
            MedicationAdministration(order_id="MED-1", scheduled_datetime=at, actual_datetime=at)
        )
        record.adl_assessments.append(ADLAssessment(date=at.date()))
        record.procedures.append(
            ProcedureRecord(
                procedure_id=f"PROC-{d}",
                procedure_type="dialysis_acute",
                start_datetime=at,
                end_datetime=at + timedelta(minutes=60),
                duration_minutes=60,
            )
        )
    result = OrderResult(result_datetime=reported)
    record.orders.append(
        Order(
            order_id="LAB-1",
            patient_id=patient_id,
            order_type=OrderType.LAB,
            display_name="CRP",
            status=OrderStatus.RESULTED,
            ordered_datetime=admitted + timedelta(hours=1),
            result=result,
        )
    )
    return record


def delivery_records(
    *, delivered: str, discharge: str, given_name: str = "Aiko"
) -> tuple[CIFPatientRecord, CIFPatientRecord]:
    """The mother's and the newborn's records of a delivery stay simulated whole (the baby carries a given name)."""
    mother = inpatient_record(admit=delivered, discharge=discharge, patient_id="POP-000002", encounter_id="ENC-M")
    baby = inpatient_record(admit=delivered, discharge=discharge, patient_id="POP-000002-BABY", encounter_id="ENC-B")
    born = _dt(delivered).date()
    baby.patient = PatientProfile(
        patient_id="POP-000002-BABY",
        age=0,
        sex="F",
        date_of_birth=born,
        name=PersonName(family_name="Sato", given_name=given_name, phonetic="Sato Aiko"),
    )
    return mother, baby
