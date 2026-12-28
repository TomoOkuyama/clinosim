"""CIF Writer — Stage 1: write structural data to JSON files.

v0.1-alpha: JSON format only. Single file per patient.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Collection
from copy import copy
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timedelta
from typing import Any

from clinosim import log as sim_log
from clinosim.age_bands import age_in_years
from clinosim.fired_counters import count
from clinosim.modules.patient.medication_timeline import medications_of_record
from clinosim.modules.population.encounter_anthropometry import child_encounter_body
from clinosim.types.output import CIFDataset
from clinosim.types.patient import OutpatientVisitLedger


def _set_newborn_patient_at_visit(patient: dict[str, Any], record: Any, country: str) -> None:
    """Give a patient born during the run the age and body of the record's own visit.

    Such a patient (``mother_patient_id``) keeps the profile of the day of birth for the whole run (age 0, 50 cm,
    3.2 kg). A later visit is written with the age on that day and the height, weight and BMI charted there, the values
    of its FHIR body-measurement Observations (``encounter_anthropometrics``). They depend on the visit only, never on
    the end date of the run, so taking a run further does not change a past record (Issue #5273). The delivery record
    (admission within a day of birth) keeps the newborn values (Issue #1759), and from the age the growth charts end
    at only the age is set. Children who were in the population from the start keep their profile.
    """
    born = patient.get("date_of_birth")
    visit = record.encounters[0] if record.encounters else None
    if not patient.get("mother_patient_id") or visit is None or not isinstance(born, date):
        return
    at = visit.admission_datetime
    if at is None or at.date() <= born + timedelta(days=1):
        return
    body = child_encounter_body(patient, visit.encounter_id, at, country)
    patient["age"] = age_in_years(born, at)
    if body is None:
        return
    count("anthropometry.newborn.at_visit")
    height, weight = body
    patient.update(height_cm=height, weight_kg=weight, bmi=round(weight / (height / 100) ** 2, 1))


# The indentation of the record files of an output.
INDENT = 2


class _CIFEncoder(json.JSONEncoder):
    """JSON encoder that handles datetime, date, timedelta, and Enum objects."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, date):
            return obj.isoformat()
        if isinstance(obj, timedelta):
            return obj.total_seconds()
        if hasattr(obj, "value"):  # Enum
            return obj.value
        return super().default(obj)


def _cut_history_at_record(record_dict: dict[str, Any]) -> None:
    """Cut ``patient.longitudinal_history`` at the record's own date (Issue #5171).

    Every profile of a person shares the person's history, which gains a yearly
    snapshot each January, so a later run would change the records of earlier
    years. The record's date is that of the visit it is about (its first
    encounter): a visit added to it afterwards (a vaccination) does not move it.
    A record keeps the snapshots up to the year of that visit's discharge (else
    admission); a record before the first snapshot keeps the first one (the year
    its values are read from, ``longitudinal.latent_at``). A record without an
    encounter keeps the whole list. The profile itself is not changed.
    """
    patient = record_dict.get("patient") or {}
    history = patient.get("longitudinal_history")
    encounters = record_dict.get("encounters") or []
    visit = encounters[0] if encounters else {}
    when = visit.get("discharge_datetime") or visit.get("admission_datetime")
    if history and isinstance(when, datetime):
        patient["longitudinal_history"] = [s for s in history if s["year"] <= when.year] or history[:1]


def _without_visit_ledger(record: Any) -> Any:
    """``record`` with a patient whose ``visit_ledger`` is empty; ``record`` itself is not changed. The ledger is not
    written and grows with every visit, so copying it with each record made the cost of a run grow with the square of
    its length (Issue #5276)."""
    patient = getattr(record, "patient", None)
    if patient is None or getattr(patient, "visit_ledger", None) is None:
        return record
    slim_patient, slim = copy(patient), copy(record)
    slim_patient.visit_ledger = OutpatientVisitLedger()
    slim.patient = slim_patient
    return slim


def cif_record_dict(record: Any) -> dict[str, Any]:
    """The CIF content of a patient record: ``asdict`` without the simulator's
    internal per-patient bookkeeping (``PatientProfile.visit_ledger``,
    ``PatientProfile.chronic_onset``, the forced-scenario knob ``PatientProfile.anticoagulant_choice``).
    ``PatientProfile.held_medications``
    (Issue #4243) is written only when the patient has one, so the record of
    a patient without a held medication keeps its content. ``ProcedureRecord.outcome_pending``
    (Issue #4387) likewise only when set. ``Order.stop_action`` (Issue #4337,
    the complication stop action of a stop marker, read by the discharge in the
    same run) is simulator-internal and not written; so is ``Order.fluid_regimen``
    (Issue #4398, the regimen of a supportive IV fluid, read by the maintenance
    fluid stop rule in the same run), ``Order.supportive_type`` and
    ``Order.hemodialysis_supplemental_dose_mg`` (Issue #4657, the supplemental
    dose charted after each hemodialysis session in the same run). The patient's
    ``current_medications`` are those the record's encounter began with
    (``medications_of_record``, Issue #4577): the profile the record shares
    with the person's other records holds the list at the end of the run,
    which may name a drug first started after this encounter. Its
    ``longitudinal_history`` ends at the record's own date
    (``_cut_history_at_record``, Issue #5171)."""
    record_dict = asdict(_without_visit_ledger(record))
    if record_dict.get("patient"):
        record_dict["patient"]["current_medications"] = [
            asdict(m) if is_dataclass(m) and not isinstance(m, type) else m for m in medications_of_record(record)
        ]
    _cut_history_at_record(record_dict)
    for order in record_dict.get("orders") or []:
        order.pop("stop_action", None)
        order.pop("fluid_regimen", None)
        order.pop("supportive_type", None)
        order.pop("hemodialysis_supplemental_dose_mg", None)
    (record_dict.get("patient") or {}).pop("visit_ledger", None)
    (record_dict.get("patient") or {}).pop("chronic_onset", None)
    (record_dict.get("patient") or {}).pop("anticoagulant_choice", None)  # forced-scenario knob (Issue #4633)
    if not (record_dict.get("patient") or {}).get("held_medications"):
        (record_dict.get("patient") or {}).pop("held_medications", None)
    # Issue #4764: likewise the mother link of a child born during the run.
    if not (record_dict.get("patient") or {}).get("mother_patient_id"):
        (record_dict.get("patient") or {}).pop("mother_patient_id", None)
    # Issue #4644: likewise the maintenance-dialysis marker, only when set.
    if not (record_dict.get("patient") or {}).get("maintenance_dialysis"):
        (record_dict.get("patient") or {}).pop("maintenance_dialysis", None)
    for procedure in record_dict.get("procedures") or []:
        if not procedure.get("outcome_pending"):
            procedure.pop("outcome_pending", None)
    return record_dict


def record_text(record: dict[str, Any], *, indent: int | None = INDENT) -> str:
    """The text of a CIF record file. ``indent=None`` is the compact form, one line, of the working files of a
    resume (:func:`compact_text`)."""
    return json.dumps(record, cls=_CIFEncoder, indent=indent, ensure_ascii=False)


def compact_text(raw: bytes, record: dict[str, Any]) -> bytes:
    """The compact form of a record file, given its bytes and what they parse to.

    A resume writes its working files in this form, because Python writes it several times faster than the indented
    one, and compares records by it, so both layouts of a record compare equal (Issue #5273).
    """
    # JSON text holds a line break only between its elements, so a file without one is compact already.
    return record_text(record, indent=None).encode("utf-8") if b"\n" in raw else raw


def write_cif(
    dataset: CIFDataset, output_dir: str, patients: Collection[str] | None = None, *, indent: int | None = INDENT
) -> None:
    """Write structural CIF to JSON files. Narrative content is stripped
    from documents[] — Stage 2 TemplateNarrativePass writes narrative
    separately to cif/narratives/<version>/documents/ (AD-65).

    Emits `sim_log` events (Issue #175):
      - ``cif_write_start`` / ``cif_write_end`` bracket the whole call,
        so a `tail -f` on ``simulator.log`` sees the boundary + ``elapsed_s``
        without waiting for the next print in the caller.
      - ``cif_written`` summary line carries ``patients``, ``bytes_out``,
        ``elapsed_s`` so profile tooling can bucket the write phase.

    With ``patients`` only the record files of those patients are written; ``metadata.json`` and ``hospital.json``
    are those of ``dataset``. ``indent=None`` writes the record files in the compact form (:func:`record_text`).
    """
    t0 = time.perf_counter()
    sim_log.info(
        "cif_writer",
        "cif_write_start",
        patients=len(dataset.patients),
        output_dir=output_dir,
    )
    structural_dir = os.path.join(output_dir, "structural", "patients")
    os.makedirs(structural_dir, exist_ok=True)

    metadata_dict = asdict(dataset.metadata)
    with open(os.path.join(output_dir, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata_dict, f, cls=_CIFEncoder, indent=2, ensure_ascii=False)

    if dataset.hospital_roster or dataset.hospital_config:
        roster_dict = [asdict(m) for m in dataset.hospital_roster] if dataset.hospital_roster else []
        with open(os.path.join(output_dir, "hospital.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "staff": roster_dict,
                    "config": dataset.hospital_config or {},
                },
                f,
                cls=_CIFEncoder,
                indent=2,
                ensure_ascii=False,
            )

    bytes_out = 0
    for idx, patient_record in enumerate(dataset.patients):
        patient_id = patient_record.patient.patient_id
        if patients is not None and patient_id not in patients:
            continue
        enc_id = patient_record.encounters[0].encounter_id if patient_record.encounters else f"{patient_id}-{idx:04d}"
        record_dict = cif_record_dict(patient_record)
        _set_newborn_patient_at_visit(record_dict.get("patient") or {}, patient_record, dataset.metadata.country)
        # AD-65: strip narrative content from documents (Stage 2 writes separately)
        for doc in record_dict.get("documents", []) or []:
            doc["narrative"] = None
        filepath = os.path.join(structural_dir, f"{enc_id}.json")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(record_text(record_dict, indent=indent))
        bytes_out += os.path.getsize(filepath)

    elapsed = time.perf_counter() - t0
    sim_log.info(
        "cif_writer",
        "cif_write_end",
        patients=len(dataset.patients),
        bytes_out=bytes_out,
        elapsed_s=round(elapsed, 3),
    )
