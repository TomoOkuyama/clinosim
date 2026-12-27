"""Issue #5274: a next change date belongs to the record that reported it, or to the patient when no record did."""

from __future__ import annotations

from datetime import date

from clinosim.next_change import collecting, report, writing_record


def test_a_date_reported_inside_a_record_belongs_to_it_and_to_the_patient() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        with writing_record("ENC-1"):
            report("P1", date(2025, 8, 1))
        with writing_record("ENC-2"):
            report("P1", date(2025, 12, 1))

    assert changes.record_next_change_date("ENC-1") == date(2025, 8, 1)
    assert changes.record_next_change_date("ENC-2") == date(2025, 12, 1)
    assert changes.next_change_date("P1") == date(2025, 8, 1)
    assert changes.bare_next_change_date("P1") is None


def test_a_date_reported_outside_a_record_reaches_every_record_of_the_patient() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        report("P1", date(2025, 9, 9))
        with writing_record("ENC-1"):
            report("P1", date(2025, 11, 11))

    assert changes.bare_next_change_date("P1") == date(2025, 9, 9)
    assert changes.record_next_change_date("ENC-1") == date(2025, 11, 11)
    assert changes.next_change_date("P1") == date(2025, 9, 9)


def test_the_earliest_date_of_a_record_wins_and_a_silent_record_has_none() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        with writing_record("ENC-1"):
            report("P1", date(2026, 1, 1))
            report("P1", date(2025, 7, 1))

    assert changes.record_next_change_date("ENC-1") == date(2025, 7, 1)
    assert changes.record_next_change_date("ENC-2") is None
