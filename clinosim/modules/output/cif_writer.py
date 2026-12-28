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
from clinosim.types.patient import OutpatientVisitLedger, PatientProfile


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


def _cut_history_at_record(patient: dict[str, Any], record: Any) -> None:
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
    history = patient.get("longitudinal_history")
    visit = record.encounters[0] if record.encounters else None
    when = (visit.discharge_datetime or visit.admission_datetime) if visit is not None else None
    if history and isinstance(when, datetime):
        patient["longitudinal_history"] = [s for s in history if s["year"] <= when.year] or history[:1]


# The simulator's bookkeeping on a patient profile, which no CIF record holds, and the fields written only when set.
_INTERNAL_PATIENT_FIELDS = ("visit_ledger", "chronic_onset", "anticoagulant_choice")
_PATIENT_FIELDS_WHEN_SET = ("held_medications", "mother_patient_id", "maintenance_dialysis")
_INTERNAL_ORDER_FIELDS = ("stop_action", "fluid_regimen", "supportive_type", "hemodialysis_supplemental_dose_mg")

Profiles = dict[int, tuple[Any, dict[str, Any]]]


def cif_patient_dict(record: Any, profiles: Profiles | None = None) -> dict[str, Any]:
    """The CIF content of the patient of ``record``: the profile without the simulator's own bookkeeping.

    * ``PatientProfile.visit_ledger``, ``chronic_onset`` and the forced-scenario knob ``anticoagulant_choice`` (Issue
      #4633) are never written. The ledger grows with every visit, so it is not even copied (Issue #5276).
    * ``held_medications`` (Issue #4243), the mother link of a child born during the run (Issue #4764) and the
      maintenance-dialysis marker (Issue #4644) are written only when the patient has one, so the record of a patient
      without them keeps its content.
    * ``current_medications`` are those the record's encounter began with (``medications_of_record``, Issue #4577): the
      profile the record shares with the person's other records holds the list at the end of the run, which may name a
      drug first started after this encounter.
    * ``longitudinal_history`` ends at the record's own date (``_cut_history_at_record``, Issue #5171).

    The records of a year share one profile. With ``profiles``, a dict the caller keeps while it writes and no profile
    changes, a profile is read once; the result is then shared below its top level and must not be changed there.
    """
    profile = record.patient
    if profile is None:
        return {}
    if not isinstance(profile, PatientProfile):
        return dict(profile)
    known = profiles.get(id(profile)) if profiles is not None else None
    if known is None:
        slim = profile
        if getattr(profile, "visit_ledger", None) is not None:
            slim = copy(profile)
            slim.visit_ledger = OutpatientVisitLedger()
        known = (profile, asdict(slim))  # the profile is held too, so its id stays its own
        if profiles is not None:
            profiles[id(profile)] = known
    patient = dict(known[1])
    patient["current_medications"] = [
        asdict(m) if is_dataclass(m) and not isinstance(m, type) else m for m in medications_of_record(record)
    ]
    _cut_history_at_record(patient, record)
    for name in _INTERNAL_PATIENT_FIELDS:
        patient.pop(name, None)
    for name in _PATIENT_FIELDS_WHEN_SET:
        if not patient.get(name):
            patient.pop(name, None)
    return patient


def cif_record_dict(record: Any, profiles: Profiles | None = None) -> dict[str, Any]:
    """The CIF content of a patient record: ``asdict`` with the patient of :func:`cif_patient_dict` (which see for
    ``profiles``) and without the fields the simulator keeps for its own use.

    ``Order.stop_action`` (Issue #4337, the complication stop action of a stop marker, read by the discharge in the
    same run) is not written; nor is ``Order.fluid_regimen`` (Issue #4398, the regimen of a supportive IV fluid, read by
    the maintenance fluid stop rule in the same run), ``Order.supportive_type`` and
    ``Order.hemodialysis_supplemental_dose_mg`` (Issue #4657, the supplemental dose charted after each hemodialysis
    session in the same run). ``ProcedureRecord.outcome_pending`` (Issue #4387) is written only when set.
    """
    slim = copy(record)
    slim.patient = None
    record_dict = asdict(slim)
    record_dict["patient"] = cif_patient_dict(record, profiles)
    for order in record_dict.get("orders") or []:
        for name in _INTERNAL_ORDER_FIELDS:
            order.pop(name, None)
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


def record_key(record: Any, index: int) -> str:
    """The key of a record, the stem of its file: its first encounter, else its patient and place in the dataset."""
    if record.encounters:
        return str(record.encounters[0].encounter_id)
    return f"{record.patient.patient_id}-{index:04d}"


class RecordWriter:
    """Writes the files of one finished dataset into a CIF directory, record by record.

    The records are final when it is created, so what several records share is read once (:func:`cif_patient_dict`).
    ``indent=None`` writes the record files in the compact form (:func:`record_text`).
    """

    def __init__(self, dataset: CIFDataset, output_dir: str, *, indent: int | None = INDENT) -> None:
        """Create the directory with ``metadata.json`` and ``hospital.json``, and no record yet."""
        self.country = dataset.metadata.country
        self.indent = indent
        self.records_dir = os.path.join(output_dir, "structural", "patients")
        self._profiles: Profiles = {}
        os.makedirs(self.records_dir, exist_ok=True)
        _write_json(os.path.join(output_dir, "metadata.json"), asdict(dataset.metadata))
        if dataset.hospital_roster or dataset.hospital_config:
            staff = [asdict(m) for m in dataset.hospital_roster] if dataset.hospital_roster else []
            _write_json(
                os.path.join(output_dir, "hospital.json"), {"staff": staff, "config": dataset.hospital_config or {}}
            )

    def patient_text(self, record: Any) -> str:
        """The compact text of the patient part of ``record``, as its file holds it."""
        return record_text(self._at_visit(cif_patient_dict(record, self._profiles), record), indent=None)

    def write(self, key: str, record: Any) -> str:
        """Write the file of ``record`` and return its text."""
        record_dict = cif_record_dict(record, self._profiles)
        self._at_visit(record_dict["patient"], record)
        # AD-65: strip narrative content from documents (Stage 2 writes separately)
        for doc in record_dict.get("documents", []) or []:
            doc["narrative"] = None
        text = record_text(record_dict, indent=self.indent)
        with open(os.path.join(self.records_dir, f"{key}.json"), "w", encoding="utf-8") as f:
            f.write(text)
        return text

    def _at_visit(self, patient: dict[str, Any], record: Any) -> dict[str, Any]:
        _set_newborn_patient_at_visit(patient, record, self.country)
        return patient


def _write_json(path: str, content: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(content, f, cls=_CIFEncoder, indent=INDENT, ensure_ascii=False)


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
    writer = RecordWriter(dataset, output_dir)
    bytes_out = 0
    for index, record in enumerate(dataset.patients):
        if patients is None or record.patient.patient_id in patients:
            bytes_out += len(writer.write(record_key(record, index), record).encode("utf-8"))

    elapsed = time.perf_counter() - t0
    sim_log.info(
        "cif_writer",
        "cif_write_end",
        patients=len(dataset.patients),
        bytes_out=bytes_out,
        elapsed_s=round(elapsed, 3),
    )
