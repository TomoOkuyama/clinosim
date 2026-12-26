"""The per-patient index of inpatient records holds what a scan of every record of the run finds (Issue #5156)."""

from __future__ import annotations

from datetime import datetime

from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.types.encounter import Encounter, EncounterType
from tests.factories import build_record


def _admitted(kind: EncounterType) -> list[Encounter]:
    return [Encounter(encounter_type=kind, admission_datetime=datetime(2025, 3, 1, 8))]


def test_stays_are_indexed_as_the_run_appends_them() -> None:
    records = [
        build_record("A", encounters=_admitted(EncounterType.INPATIENT)),
        build_record("A", encounters=_admitted(EncounterType.OUTPATIENT)),
        build_record("A", encounters=[]),
        build_record("B", encounters=_admitted(EncounterType.INPATIENT)),
    ]
    index = InpatientStayIndex()
    assert index.records_of(records, "A") == [records[0]]

    # A readmission, and the records of a patient loaded later.
    records.append(build_record("A", encounters=_admitted(EncounterType.INPATIENT), is_readmission=True))
    records.append(build_record("C", encounters=_admitted(EncounterType.INPATIENT)))
    assert index.records_of(records, "A") == [records[0], records[4]]
    assert index.records_of(records, "C") == [records[5]]
    assert index.records_of(records, "B") == [records[3]]
    assert index.records_of(records, "Z") == []
