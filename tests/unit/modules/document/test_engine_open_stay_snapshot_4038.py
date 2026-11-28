"""An open stay has no document and no clinical impression after the snapshot (Issue #4038).

AD-32: ``--end`` is the snapshot date and nothing is generated after it. The
document planners size an open stay from its per-day physiological states,
which cover the whole planned stay, so the stubs are cut at the snapshot day
(inclusive; a note authored after the snapshot day is not written yet).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.document.engine import document_enricher

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 7, 1, 10, 0)
SNAPSHOT = date(2026, 7, 3)
PLANNED_DAYS = 27


def open_stay_record(discharge: datetime | None = None, status: str = "in_progress") -> SimpleNamespace:
    encounter = SimpleNamespace(
        encounter_id="enc1",
        encounter_type="inpatient",
        status=status,
        admission_datetime=ADMISSION,
        discharge_datetime=discharge,
        attending_physician_id="dr1",
    )
    patient = SimpleNamespace(
        patient_id="pt1",
        chronic_conditions=[],
        current_medications=[],
        allergies=[],
        smoking_status="never",
        alcohol_use="none",
        occupation="",
    )
    return SimpleNamespace(
        patient=patient,
        encounters=[encounter],
        documents=[],
        extensions={},
        physiological_states=[SimpleNamespace()] * (PLANNED_DAYS + 1),
    )


def run(record: SimpleNamespace, snapshot: str | None) -> SimpleNamespace:
    config = SimpleNamespace(country="us", snapshot_date=snapshot)
    document_enricher(SimpleNamespace(master_seed=42, records=[record], config=config))
    return record


def by_type(record: SimpleNamespace, task_type: str) -> list:
    return [d for d in record.documents if d.task_type == task_type]


def test_no_document_is_authored_after_the_snapshot_day() -> None:
    record = run(open_stay_record(), SNAPSHOT.isoformat())
    assert record.documents
    assert all(datetime.fromisoformat(d.authored_datetime).date() <= SNAPSHOT for d in record.documents)
    assert all(datetime.fromisoformat(d.period_end).date() <= SNAPSHOT for d in record.documents)


def test_a_daily_note_is_written_for_every_day_up_to_and_including_the_snapshot_day() -> None:
    record = run(open_stay_record(), SNAPSHOT.isoformat())
    days = [datetime.fromisoformat(d.authored_datetime).date() for d in by_type(record, "progress_note")]
    assert days == [SNAPSHOT - timedelta(days=2), SNAPSHOT - timedelta(days=1), SNAPSHOT]


def test_a_shift_note_that_ends_after_the_snapshot_day_is_not_written() -> None:
    record = run(open_stay_record(), SNAPSHOT.isoformat())
    authored = [datetime.fromisoformat(d.authored_datetime) for d in by_type(record, "nursing_shift_note")]
    # Admitted 10:00 on day 0: that day's evening shift, then three shifts on day 1, two on the
    # snapshot day (its evening shift ends at midnight, after the snapshot day).
    assert len(authored) == 6
    assert max(authored) == datetime(2026, 7, 3, 16, 0)


def test_clinical_impressions_stop_at_the_snapshot_day() -> None:
    record = run(open_stay_record(), SNAPSHOT.isoformat())
    impressions = record.extensions["clinical_impressions"]
    assert [i.date.date() for i in impressions] == [
        SNAPSHOT - timedelta(days=2),
        SNAPSHOT - timedelta(days=1),
        SNAPSHOT,
    ]


def test_the_cut_is_what_removes_the_later_days() -> None:
    """Without a snapshot the same stay holds notes for its whole planned length."""
    record = run(open_stay_record(), None)
    assert len(by_type(record, "progress_note")) == PLANNED_DAYS


def test_a_discharged_stay_is_not_cut() -> None:
    discharge = ADMISSION + timedelta(days=10)
    record = run(open_stay_record(discharge=discharge, status="completed"), SNAPSHOT.isoformat())
    assert len(by_type(record, "progress_note")) == 10
