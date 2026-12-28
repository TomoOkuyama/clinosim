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
from clinosim.age_bands import age_in_years, pediatric_upper_age_years
from clinosim.fired_counters import count
from clinosim.modules.patient.medication_timeline import medications_of_record
from clinosim.modules.population.pediatric_anthropometry import (
    pediatric_snapshot_profile as _peds_snapshot_profile,
)
from clinosim.next_change import report_next_birthday, writing_record
from clinosim.types.output import CIFDataset
from clinosim.types.patient import OutpatientVisitLedger


def _apply_baby_snapshot_anthropometry(
    patient_dict: dict[str, Any],
    snapshot_date: str | None,
    country: str,
    admission_datetime: datetime | None = None,
) -> None:
    """Patients born during the run (``mother_patient_id``) have a
    ``PatientProfile`` initialised at delivery with newborn
    anthropometry (``height_cm=50 w=3.2 bmi=12.8 age=0``). Nothing
    advances those stored scalars as sim time moves forward, so a baby
    born in sim year 1 and audited at sim year 5 still carries the
    newborn snapshot even though the per-encounter FHIR anthropometric
    emit already walks the growth chart by age-at-encounter. Patch the
    stored CIF profile to the growth-chart median at
    ``snapshot_date`` so direct consumers of the CIF JSON see a
    plausible age-matched profile.

    Issue #1759 — ``admission_datetime`` guard: when the record being
    written represents the DELIVERY encounter (admission within one
    day of DOB), the patch is suppressed and the hardcoded newborn
    scalars are preserved. Pre-fix this pass back-propagated the
    end-of-sim age / height / weight onto the delivery record,
    producing records like ``age=3, h=97.0, w=14.7`` on an encounter
    whose own admission_datetime landed in the DOB month.

    Scope: a patient with a ``mother_patient_id`` only — these are the
    perinatal.py mid-sim-birth records whose stored anthropometry is
    unambiguously frozen at birth. Pre-sim pediatric persons (sampled
    at generation time with per-patient variability) are intentionally
    left alone in this PR: overwriting them with the growth-chart
    median would also discard their initial sampling noise and
    broaden the scope beyond the audit's CRITICAL finding.

    No-op when ``snapshot_date`` is missing, when the DOB is missing,
    when the baby is already at or past the pediatric upper age at
    snapshot time, when the growth-chart has no row for that age, or
    (Issue #1759) when ``admission_datetime`` is within one day of DOB.
    """
    pid = patient_dict.get("patient_id") or ""
    if not patient_dict.get("mother_patient_id"):
        return
    if not snapshot_date:
        return
    dob = patient_dict.get("date_of_birth")
    if not dob:
        return
    try:
        dob_d = date.fromisoformat(str(dob)[:10])
        snap_d = date.fromisoformat(str(snapshot_date)[:10])
    except ValueError:
        return
    # Issue #1759: delivery encounter guard. Preserve the newborn scalars
    # when the record's own admission landed within one day of DOB — the
    # catch-up is for LATER encounters of the same baby, not the one that
    # recorded the birth itself.
    if admission_datetime is not None:
        try:
            adm_d = (
                admission_datetime.date()
                if hasattr(admission_datetime, "date")
                else date.fromisoformat(str(admission_datetime)[:10])
            )
        except (ValueError, AttributeError):
            adm_d = None
        if adm_d is not None and adm_d >= dob_d and (adm_d - dob_d) <= timedelta(days=1):
            return
    if snap_d < dob_d:
        return
    age = age_in_years(dob_d, snap_d)
    patient_dict["age"] = age
    if age >= pediatric_upper_age_years():
        return
    report_next_birthday(pid, dob_d, snap_d)
    prof = _peds_snapshot_profile(country, patient_dict.get("sex", "M"), age)
    if prof is None:
        return
    count("anthropometry.pediatric.snapshot_profile")
    patient_dict["height_cm"] = prof["height_cm"]
    patient_dict["weight_kg"] = prof["weight_kg"]
    patient_dict["bmi"] = prof["bmi"]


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


def write_cif(dataset: CIFDataset, output_dir: str, patients: Collection[str] | None = None) -> None:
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
    are those of ``dataset``.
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
        # The next change dates the record's own writing reports belong to the record, so that a resume can
        # regenerate it alone (docs/reference/incremental-generation.md).
        # Issue #1759: pass the record's own first-encounter admission
        # datetime so ``_apply_baby_snapshot_anthropometry`` can
        # suppress the catch-up on the delivery encounter (admission
        # within one day of DOB).
        _first_adm = patient_record.encounters[0].admission_datetime if patient_record.encounters else None
        with writing_record(enc_id):
            _apply_baby_snapshot_anthropometry(
                record_dict.get("patient") or {},
                dataset.metadata.snapshot_date,
                dataset.metadata.country,
                admission_datetime=_first_adm,
            )
        # AD-65: strip narrative content from documents (Stage 2 writes separately)
        for doc in record_dict.get("documents", []) or []:
            doc["narrative"] = None
        filepath = os.path.join(structural_dir, f"{enc_id}.json")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(json.dumps(record_dict, cls=_CIFEncoder, indent=2, ensure_ascii=False))
        bytes_out += os.path.getsize(filepath)

    elapsed = time.perf_counter() - t0
    sim_log.info(
        "cif_writer",
        "cif_write_end",
        patients=len(dataset.patients),
        bytes_out=bytes_out,
        elapsed_s=round(elapsed, 3),
    )
