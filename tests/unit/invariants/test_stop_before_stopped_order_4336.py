"""Record invariant ``medication.stop_before_stopped_order`` (Issue #4336).

A stop marker ends only the orders placed before it (Issue #4195), so a marker
dated before the order it names in ``stops_order_id`` stops nothing and the
named order's doses go on. The invariant flags such a marker.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import ENC, RecordView, sample_medication_order, sample_record

pytestmark = pytest.mark.unit

_RULE = "medication.stop_before_stopped_order"


def _violations(record: dict[str, Any]) -> list[registry.Violation]:
    return [v for v in registry.check_record(RecordView.of(record, date(2026, 6, 30), {})) if v.rule == _RULE]


def _with_marker(marker_at: str, stops: str = "A1") -> dict[str, Any]:
    rec = sample_record()
    rec["orders"].append(sample_medication_order("A1", "2025-08-02T01:35:00", drug="aspirin"))
    rec["orders"].append(
        sample_medication_order(
            "STOP-A1", marker_at, drug="aspirin", display_name="DISCONTINUE: Aspirin", stops_order_id=stops
        )
    )
    return rec


def test_a_marker_dated_before_the_order_it_stops_is_a_violation() -> None:
    (v,) = _violations(_with_marker("2025-08-01T13:00:00"))
    assert (v.encounter_id, v.item, v.time) == (ENC, "stop STOP-A1@2025-08-01T13:00:00", "2025-08-01T13:00:00")
    assert v.bound == ">= 2025-08-02T01:35:00 (A1)"


@pytest.mark.parametrize("marker_at", ["2025-08-02T01:35:00", "2025-08-02T13:00:00"])
def test_a_marker_at_or_after_its_order_is_not(marker_at: str) -> None:
    assert _violations(_with_marker(marker_at)) == []


def test_a_marker_that_names_no_order_is_not_judged() -> None:
    assert _violations(_with_marker("2025-08-01T13:00:00", stops="")) == []
