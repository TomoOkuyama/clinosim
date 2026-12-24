"""An open stay shows no document and no clinical impression after the end date (Issue #4038).

The document enricher plans the whole stay and reads no end date. The output view (``snapshot_view``) cuts the
stubs at the end day (inclusive; a note authored after the end day is not written yet).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.document.engine import document_enricher
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.clinical import ClinicalDocument
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 7, 1, 10, 0)
SNAPSHOT = date(2026, 7, 3)
PLANNED_DAYS = 27


def stay_record(discharge: datetime = ADMISSION + timedelta(days=PLANNED_DAYS)) -> CIFPatientRecord:
    """A stay simulated whole: admitted ``ADMISSION``, discharged ``discharge``."""
    encounter = Encounter(
        encounter_id="enc1",
        encounter_type=EncounterType.INPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=ADMISSION,
        discharge_datetime=discharge,
        attending_physician_id="dr1",
    )
    return CIFPatientRecord(patient=PatientProfile(patient_id="pt1"), encounters=[encounter])


def run(record: CIFPatientRecord, snapshot: str | None) -> CIFPatientRecord:
    """The enricher on the whole stay, then the view at ``snapshot`` (none: the raw stay)."""
    config = SimpleNamespace(country="us", snapshot_date=snapshot)
    document_enricher(SimpleNamespace(master_seed=42, records=[record], config=config))
    if snapshot is not None:
        view_records_at([record], datetime.fromisoformat(snapshot).replace(hour=23, minute=59, second=59))
    return record


def by_type(record: CIFPatientRecord, task_type: str) -> list:
    return [d for d in record.documents if d.task_type == task_type]


def test_no_document_is_authored_after_the_snapshot_day() -> None:
    record = run(stay_record(), SNAPSHOT.isoformat())
    assert record.documents
    assert all(datetime.fromisoformat(d.authored_datetime).date() <= SNAPSHOT for d in record.documents)
    assert all(datetime.fromisoformat(d.period_end).date() <= SNAPSHOT for d in record.documents if d.period_end)


def test_a_document_covering_the_open_day_has_no_period_end_yet() -> None:
    """A document authored by the end day whose period runs past it shows the period as not ended."""
    record = stay_record()
    record.documents.append(
        ClinicalDocument(
            document_id="covering",
            authored_datetime="2026-07-03T09:00:00",
            period_start="2026-07-03T00:00:00",
            period_end="2026-07-05T00:00:00",
        )
    )
    run(record, SNAPSHOT.isoformat())
    covering = next(d for d in record.documents if d.document_id == "covering")
    assert covering.period_end == ""
    done = [d for d in record.documents if d.period_end]
    assert all(datetime.fromisoformat(d.period_end).date() <= SNAPSHOT for d in done)


def test_a_daily_note_is_written_for_every_day_up_to_and_including_the_snapshot_day() -> None:
    record = run(stay_record(), SNAPSHOT.isoformat())
    days = [datetime.fromisoformat(d.authored_datetime).date() for d in by_type(record, "progress_note")]
    assert days == [SNAPSHOT - timedelta(days=2), SNAPSHOT - timedelta(days=1), SNAPSHOT]


def test_a_shift_note_that_ends_after_the_snapshot_day_is_not_written() -> None:
    record = run(stay_record(), SNAPSHOT.isoformat())
    authored = [datetime.fromisoformat(d.authored_datetime) for d in by_type(record, "nursing_shift_note")]
    # Admitted 10:00 on day 0: that day's evening shift, then three shifts on day 1, two on the
    # snapshot day (its evening shift ends at midnight, after the snapshot day).
    assert len(authored) == 6
    assert max(authored) == datetime(2026, 7, 3, 16, 0)


def test_clinical_impressions_stop_at_the_snapshot_day() -> None:
    record = run(stay_record(), SNAPSHOT.isoformat())
    impressions = record.extensions["clinical_impressions"]
    assert [i.date.date() for i in impressions] == [
        SNAPSHOT - timedelta(days=2),
        SNAPSHOT - timedelta(days=1),
        SNAPSHOT,
    ]


def test_the_view_is_what_removes_the_later_days() -> None:
    """Without the view the same stay holds notes for its whole planned length."""
    record = run(stay_record(), None)
    assert len(by_type(record, "progress_note")) == PLANNED_DAYS


def test_the_last_impression_of_an_open_stay_is_in_progress() -> None:
    record = run(stay_record(), SNAPSHOT.isoformat())
    impressions = record.extensions["clinical_impressions"]
    assert [i.is_in_progress for i in impressions] == [False, False, True]


def test_a_stay_discharged_by_the_end_day_is_not_cut() -> None:
    discharge = ADMISSION + timedelta(days=10)
    record = run(stay_record(discharge=discharge), "2026-12-31")
    assert len(by_type(record, "progress_note")) == 10
