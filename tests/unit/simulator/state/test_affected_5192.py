"""Which patients a resume recomputes (Issue #5192)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from clinosim.simulator.state.affected import (
    NEXT_CHANGE_DATE,
    NO_NEXT_CHANGE_DATE,
    STATE_CHANGED,
    affected_patients,
)
from clinosim.simulator.state.ledger import create_ledger


def test_affected_patients_by_reason(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_patient_next_change("changed", "2025-12-01")
        ledger.set_patient_next_change("due", "2025-03-31")
        ledger.set_patient_next_change("later", "2025-04-01")
        ledger.set_patient_next_change("never", "")
        ledger.set_patient_next_change("undated", None)
    # Only the records read or added are passed in; the others are known from the ledger.
    records = ["changed", "unknown"]

    affected = affected_patients({"changed", "no-record"}, records, tmp_path, date(2025, 3, 31))

    assert affected.total == 6
    assert affected.reasons == {
        STATE_CHANGED: {"changed"},
        NEXT_CHANGE_DATE: {"due"},
        NO_NEXT_CHANGE_DATE: {"undated", "unknown"},
    }
    assert affected.patients == {"changed", "due", "undated", "unknown"}
