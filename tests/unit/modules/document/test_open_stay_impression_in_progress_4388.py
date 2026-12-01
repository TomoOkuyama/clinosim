"""The in-progress ClinicalImpression of a stay open at the snapshot is the snapshot day's (Issue #4388, AD-32).

The flag sat on the planned last day (``los_days - 1``), which the snapshot
cut removes, so no remaining impression of an open stay was ``in-progress``.
It belongs on the last impression that exists.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.document.engine import _clinical_impression_records, _through_snapshot

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 6, 26, 7, 2)


def _kept(los_days: int, *, in_progress: bool, snapshot: date | None, country: str = "US") -> list:
    enc = SimpleNamespace(disease_id="sepsis", severity="severe")
    built = _clinical_impression_records(
        enc, "inpatient", "ENC-1", ADMITTED, los_days, in_progress, "DR-1", country, snapshot_day=snapshot
    )
    return _through_snapshot(built, snapshot, lambda c: c.date.date())


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_snapshot_days_impression_of_an_open_stay_is_in_progress(country: str) -> None:
    kept = _kept(27, in_progress=True, snapshot=date(2026, 6, 30), country=country)
    assert [c.day_index for c in kept] == [0, 1, 2, 3, 4]
    assert [c.day_index for c in kept if c.is_in_progress] == [4]
    assert kept[-1].date.date() == date(2026, 6, 30)


def test_an_open_stay_whose_planned_end_is_before_the_snapshot_keeps_its_last_day() -> None:
    kept = _kept(3, in_progress=True, snapshot=date(2026, 6, 30))
    assert [c.day_index for c in kept if c.is_in_progress] == [2]


def test_an_open_stay_without_a_snapshot_keeps_the_planned_last_day() -> None:
    kept = _kept(27, in_progress=True, snapshot=None)
    assert [c.day_index for c in kept if c.is_in_progress] == [26]


def test_a_completed_stay_flags_no_impression() -> None:
    kept = _kept(27, in_progress=False, snapshot=None)
    assert not any(c.is_in_progress for c in kept)
