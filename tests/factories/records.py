"""``build_record``: a minimal ``CIFPatientRecord`` for enricher and document tests (Issue #4591)."""

from __future__ import annotations

from typing import Any

from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile


def build_record(
    patient_id: str = "POP-000001",
    *,
    age: int = 55,
    sex: str = "M",
    patient: PatientProfile | None = None,
    **fields: Any,
) -> CIFPatientRecord:
    """A ``CIFPatientRecord`` with a minimal patient and any other field of the record.

    ``patient`` replaces the built ``PatientProfile`` (``patient_id``, ``age`` and
    ``sex`` are then unused); ``fields`` are passed to ``CIFPatientRecord``
    (``documents=[...]``, ``encounters=[...]``). An unknown field raises ``TypeError``.
    """
    profile = patient if patient is not None else PatientProfile(patient_id=patient_id, age=age, sex=sex)
    return CIFPatientRecord(patient=profile, **fields)
