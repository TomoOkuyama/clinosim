"""The ICU course of a record is checked against the snapshot (Issue #4343).

The ICU transfer and the ICU discharge (step-down) of a stay are timed items
of the record invariants: in the CIF the hospital days ``icu_transferred_day``
and ``icu_discharge_day`` (the admission clock time plus that many days), in
FHIR the start of each ``Encounter.classHistory`` period after the first. An
open stay that keeps one dated after the snapshot day is a
``window.after_snapshot`` violation.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import RecordView, sample_record
from tests.invariants.fhir import records_from_resources

pytestmark = pytest.mark.unit

SNAPSHOT = date(2025, 8, 3)  # the sample stay is admitted 2025-08-01T10:00


def _open_record(**kw: Any) -> dict[str, Any]:
    rec = sample_record(**kw)
    rec["encounters"][0]["discharge_datetime"] = None
    rec["orders"], rec["medication_administrations"], rec["documents"] = [], [], []
    return rec


def _violations(record: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((v.rule, v.item) for v in registry.check_record(RecordView.of(record, SNAPSHOT, {})))


def test_an_icu_discharge_after_the_snapshot_day_is_a_violation() -> None:
    rec = _open_record(icu_transferred=True, icu_transferred_day=1, icu_discharge_day=3)
    assert _violations(rec) == [("window.after_snapshot", "icu_discharge 2025-08-04T10:00:00")]


def test_an_icu_transfer_after_the_snapshot_day_is_a_violation() -> None:
    rec = _open_record(icu_transferred=True, icu_transferred_day=3, icu_discharge_day=None)
    assert _violations(rec) == [("window.after_snapshot", "icu_transfer 2025-08-04T10:00:00")]


def test_an_icu_course_through_the_snapshot_day_is_clean() -> None:
    assert _violations(_open_record(icu_transferred=True, icu_transferred_day=1, icu_discharge_day=2)) == []
    assert _violations(_open_record(icu_transferred=False, icu_transferred_day=-1, icu_discharge_day=None)) == []


def _fhir_record(class_history: list[dict[str, Any]]) -> dict[str, Any]:
    enc = {
        "resourceType": "Encounter",
        "id": "ENC-1",
        "class": {"code": "IMP"},
        "subject": {"reference": "Patient/P-1"},
        "period": {"start": "2025-08-01T10:00:00"},
        "classHistory": class_history,
    }
    return records_from_resources({"Patient": [{"resourceType": "Patient", "id": "P-1"}], "Encounter": [enc]})[0]


def _period(code: str, start: str, end: str | None = None) -> dict[str, Any]:
    return {"class": {"code": code}, "period": {"start": start, **({"end": end} if end else {})}}


def test_a_fhir_class_history_period_after_the_snapshot_day_is_a_violation() -> None:
    rec = _fhir_record(
        [
            _period("IMP", "2025-08-01T10:00:00", "2025-08-02T10:00:00"),
            _period("ACUTE", "2025-08-02T10:00:00", "2025-08-04T10:00:00"),
            _period("IMP", "2025-08-04T10:00:00"),
        ]
    )
    assert [r for r, _ in _violations(rec)] == ["window.after_snapshot"]


def test_a_fhir_class_history_ending_in_an_open_icu_period_is_clean() -> None:
    rec = _fhir_record(
        [_period("IMP", "2025-08-01T10:00:00", "2025-08-02T10:00:00"), _period("ACUTE", "2025-08-02T10:00:00")]
    )
    assert _violations(rec) == []
