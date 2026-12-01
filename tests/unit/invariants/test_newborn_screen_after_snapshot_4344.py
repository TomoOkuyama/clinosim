"""A newborn screening result reported after the snapshot is a record violation (Issue #4344, AD-32).

The result of the metabolic screen follows a closed birth stay by days (an
allowance), so only the snapshot catches one reported after it: the rule
``result.after_snapshot`` holds for CIF records whatever the stay's window.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from clinosim.modules.encounter import load_temporal_allowances
from tests.invariants import registry
from tests.invariants.cif import ENC, RecordView, sample_record

pytestmark = pytest.mark.unit

SNAPSHOT = date(2025, 8, 3)


def _with_screen(screen: dict[str, Any]) -> dict[str, Any]:
    rec = sample_record()
    rec["encounters"][0]["discharge_datetime"] = "2025-08-03T11:00:00"
    rec["extensions"] = {"newborn": {"metabolic_screen": {"patient_id": "P-1", "encounter_id": ENC, **screen}}}
    return rec


def _rules(rec: dict[str, Any]) -> list[str]:
    view = RecordView.of(rec, SNAPSHOT, load_temporal_allowances())
    return sorted(v.rule for v in registry.check_record(view))


def test_a_result_after_the_snapshot_day_is_a_violation() -> None:
    assert _rules(_with_screen({"result_datetime": "2025-08-08T10:15:18"})) == ["result.after_snapshot"]


def test_a_result_on_or_before_the_snapshot_day_passes() -> None:
    assert _rules(_with_screen({"result_datetime": "2025-08-03T23:00:00"})) == []


def test_a_pending_screen_passes() -> None:
    assert _rules(_with_screen({"result_pending": True})) == []
