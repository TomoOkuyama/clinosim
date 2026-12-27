"""Issue #5274: the ledger keeps the contribution and the next change date of each record."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from clinosim.simulator.state.ledger import create_ledger, open_ledger

DIGEST = b"d" * 32


def test_the_digest_and_the_contribution_of_a_record_are_written_in_either_order(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_record_contribution("r1", "P1", {"summary": {"stays": 1}}, "2025-09-01")
        ledger.set_record("r1", "P1", DIGEST)
        ledger.set_record("r2", "P2", DIGEST)
        ledger.set_record_contribution("r2", "P2", {"summary": {"stays": 2}}, "")

    with open_ledger(tmp_path) as ledger:
        assert ledger.record_digests() == {"r1": DIGEST, "r2": DIGEST}
        assert list(ledger.record_contributions()) == [
            ("P1", {"summary": {"stays": 1}}),
            ("P2", {"summary": {"stays": 2}}),
        ]


def test_the_records_whose_date_has_come_are_those_a_resume_must_regenerate(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_record_contribution("due", "P1", {}, "2025-09-30")
        ledger.set_record_contribution("later", "P1", {}, "2025-10-01")
        ledger.set_record_contribution("never", "P2", {}, "")
        ledger.set_record_contribution("undated", "P3", {}, None)

    with open_ledger(tmp_path) as ledger:
        due, dated = ledger.record_next_changes(date(2025, 9, 30))

    assert due == {"due"}
    assert dated == {"due", "later", "never"}


def test_a_patient_keeps_the_dates_that_belong_to_no_one_record(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_patient_next_change("P1", "2025-07-01", "2025-07-01")
        ledger.set_patient_next_change("P2", "2025-07-01", "")
        ledger.set_patient_next_change("P3", "2026-01-01", "2026-01-01")

    with open_ledger(tmp_path) as ledger:
        assert ledger.bare_next_changes(date(2025, 9, 30)) == {"P1"}
        due, dated, known = ledger.next_changes(date(2025, 9, 30))

    assert due == {"P1", "P2"}
    assert dated == known == {"P1", "P2", "P3"}
