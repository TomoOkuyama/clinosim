"""The clinical course of a record is checked against the snapshot too (Issue #4298).

The complications, working diagnoses and physiological states of a CIF record
are timed items of the record invariants: an open stay that keeps one dated
after the snapshot day is a ``window.after_snapshot`` violation. A
physiological state is the state of a hospital day stamped at the admission
clock time, so it is checked against the snapshot only.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import ENC, RecordView, sample_record

pytestmark = pytest.mark.unit

SNAPSHOT = date(2025, 8, 3)


def _open_record(**kw: Any) -> dict[str, Any]:
    rec = sample_record(**kw)
    rec["encounters"][0]["discharge_datetime"] = None
    rec["orders"], rec["medication_administrations"], rec["documents"] = [], [], []
    return rec


def _violations(record: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((v.rule, v.item) for v in registry.check_record(RecordView.of(record, SNAPSHOT, {})))


def test_a_complication_after_the_snapshot_day_is_a_violation() -> None:
    rec = _open_record(
        complications_occurred=[
            {"name": "dvt", "onset_day": 1, "onset_datetime": "2025-08-02T12:00:00", "source": "daily_loop"},
            {"name": "c_diff_colitis", "onset_day": 3, "onset_datetime": "2025-08-04T12:00:00", "source": "daily_loop"},
        ]
    )
    assert _violations(rec) == [("window.after_snapshot", "complication c_diff_colitis#1")]


def test_a_resolution_after_the_snapshot_day_is_a_violation() -> None:
    rec = _open_record(
        complications_occurred=[
            {
                "name": "disseminated_intravascular_coagulation",
                "onset_day": 1,
                "onset_datetime": "2025-08-02T12:00:00",
                "source": "daily_loop",
                "resolution_day": 3,  # 2025-08-04
                "duration_days": 2,
            }
        ]
    )
    assert _violations(rec) == [
        ("window.after_snapshot", "complication_resolution disseminated_intravascular_coagulation#0")
    ]


def test_a_working_diagnosis_after_the_snapshot_day_is_a_violation() -> None:
    rec = _open_record(
        clinical_diagnosis={
            "working_diagnoses": [
                {"disease_id": "D65", "onset_day": 1, "onset_datetime": "2025-08-02T12:00:00"},
                {"disease_id": "A04.72", "onset_day": 3, "onset_datetime": "2025-08-04T12:00:00"},
            ]
        }
    )
    assert _violations(rec) == [("window.after_snapshot", "working_diagnosis A04.72#1")]


def test_a_physiological_state_after_the_snapshot_day_is_a_violation() -> None:
    states = [{"state_datetime": f"2025-08-0{d}T10:00:00"} for d in range(1, 6)]
    rec = _open_record(physiological_states=states)
    assert _violations(rec) == [
        ("window.after_snapshot", "physiological_state 2025-08-04T10:00:00"),
        ("window.after_snapshot", "physiological_state 2025-08-05T10:00:00"),
    ]


def test_the_state_of_the_discharge_day_after_the_discharge_hour_is_not_a_violation() -> None:
    # Discharge 2025-08-05T11:00; the day's state is stamped at the admission clock time.
    states = [{"state_datetime": f"2025-08-0{d}T20:00:00"} for d in range(1, 6)]
    rec = sample_record(physiological_states=states, patient={"patient_id": "P-1", "death_datetime": None})
    # A snapshot after the discharge (a stay discharged after the snapshot day is its own violation, Issue #4418).
    view = RecordView.of(rec, date(2025, 8, 10), {})
    assert registry.check_record(view) == []
    assert ENC in RecordView.of(rec, SNAPSHOT, {}).windows
