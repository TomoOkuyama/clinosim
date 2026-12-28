"""Issue #5274: a next change date belongs to the record that reported it, or to the patient when no record did."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.next_change import collecting, report, resource_written, writing_record


def test_a_date_reported_inside_a_record_belongs_to_it_and_to_the_patient() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        with writing_record("ENC-1"):
            report("P1", date(2025, 8, 1))
        with writing_record("ENC-2"):
            report("P1", date(2025, 12, 1))

    assert changes.record_next_change_date("ENC-1") == date(2025, 8, 1)
    assert changes.record_next_change_date("ENC-2") == date(2025, 12, 1)
    assert changes.next_change_date("P1") == date(2025, 8, 1)


def test_a_date_reported_outside_a_record_belongs_to_the_patient_alone() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        report("P1", date(2025, 9, 9))
        with writing_record("ENC-1"):
            report("P1", date(2025, 11, 11))

    assert changes.record_next_change_date("ENC-1") == date(2025, 11, 11)
    assert changes.next_change_date("P1") == date(2025, 9, 9)


def test_the_earliest_date_of_a_record_wins_and_a_silent_record_has_none() -> None:
    with collecting(date(2025, 6, 30)) as changes:
        with writing_record("ENC-1"):
            report("P1", date(2026, 1, 1))
            report("P1", date(2025, 7, 1))

    assert changes.record_next_change_date("ENC-1") == date(2025, 7, 1)
    assert changes.record_next_change_date("ENC-2") is None


def test_a_date_of_a_resource_belongs_to_the_record_it_is_written_at() -> None:
    """Both records build the Coverage and one writes it: a resume writes it again there, and neither record
    (Issues #5292, #5273)."""
    with collecting(date(2025, 6, 30)) as changes:
        for key in ("ENC-1", "ENC-2"):
            with writing_record(key):
                report("P1", date(2026, 1, 1), resource=("Coverage", "c1"))
                if key == "ENC-1":
                    resource_written("Coverage", "c1")

    assert changes.record_refresh_date("ENC-1") == date(2026, 1, 1)
    assert changes.record_refresh_date("ENC-2") is None
    assert changes.record_next_change_date("ENC-1") is changes.record_next_change_date("ENC-2") is None
    assert changes.next_change_date("P1") == date(2026, 1, 1)


def test_a_date_cannot_concern_a_resource_that_a_resume_would_not_build_alone() -> None:
    with pytest.raises(ValueError, match="Condition"):
        report("P1", date(2026, 1, 1), resource=("Condition", "c1"))
