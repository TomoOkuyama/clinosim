"""The per-patient index of inpatient records holds what a scan of every record of the run finds (Issue #5156)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.types.encounter import EncounterType


def _record(person_id: str, kind: EncounterType, admitted: datetime, **extra: object) -> SimpleNamespace:
    encounter = SimpleNamespace(encounter_type=kind, admission_datetime=admitted)
    return SimpleNamespace(patient=SimpleNamespace(patient_id=person_id), encounters=[encounter], **extra)


def test_stays_are_indexed_as_the_run_appends_them() -> None:
    day = datetime(2025, 3, 1, 8)
    records = [
        _record("A", EncounterType.INPATIENT, day),
        _record("A", EncounterType.OUTPATIENT, day),
        SimpleNamespace(patient=SimpleNamespace(patient_id="A"), encounters=[]),
        _record("B", EncounterType.INPATIENT, day),
    ]
    index = InpatientStayIndex()
    assert index.records_of(records, "A") == [records[0]]

    # A readmission, a stay that ends the day it starts, and the records of a patient loaded later.
    records.append(_record("A", EncounterType.INPATIENT, day, is_readmission=True))
    records.append(_record("C", EncounterType.INPATIENT, day))
    assert index.records_of(records, "A") == [records[0], records[4]]
    assert index.records_of(records, "C") == [records[5]]
    assert index.records_of(records, "B") == [records[3]]
    assert index.records_of(records, "Z") == []
