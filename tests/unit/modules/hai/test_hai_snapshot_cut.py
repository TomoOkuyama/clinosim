"""``cut_at_snapshot``: the snapshot truncation of HAI events and cultures (AD-32)."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim import fired_counters
from clinosim.modules.hai import cut_at_snapshot

SNAPSHOT = datetime(2025, 3, 10, 23, 59, 59)


def _culture(reported):
    return SimpleNamespace(reported_datetime=reported)


def _cut(hai_dates, reported_dates, snapshot=SNAPSHOT):
    record = SimpleNamespace(
        extensions={"hai": [SimpleNamespace(onset_date=d) for d in hai_dates]},
        microbiology=[_culture(r) for r in reported_dates],
    )
    fired_counters.reset()
    cut_at_snapshot(record, snapshot)
    return record


@pytest.mark.unit
def test_event_with_onset_after_the_snapshot_date_is_dropped_and_counted():
    record = _cut(["2025-03-10", "2025-03-11"], [])
    assert [e.onset_date for e in record.extensions["hai"]] == ["2025-03-10"]
    assert fired_counters.snapshot() == {"hai.snapshot.dropped": 1}


@pytest.mark.unit
def test_event_with_an_unparseable_onset_is_kept():
    record = _cut(["", None, "not-a-date", "2025-04-01"], [])
    assert [e.onset_date for e in record.extensions["hai"]] == ["", None, "not-a-date"]
    assert fired_counters.snapshot() == {"hai.snapshot.dropped": 1}


@pytest.mark.unit
def test_culture_reported_after_the_snapshot_is_dropped_and_unreported_kept():
    inside = datetime(2025, 3, 10, 12, 0)
    record = _cut([], [inside, None, datetime(2025, 3, 11, 0, 0)])
    assert [m.reported_datetime for m in record.microbiology] == [inside, None]
    assert fired_counters.snapshot() == {"hai.snapshot.dropped": 1}


@pytest.mark.unit
def test_nothing_removed_counts_nothing_and_keeps_the_same_event_list():
    record = SimpleNamespace(extensions={"hai": []}, microbiology=[])
    fired_counters.reset()
    cut_at_snapshot(record, SNAPSHOT)
    assert fired_counters.snapshot() == {}
    assert record.extensions["hai"] == []


@pytest.mark.unit
def test_record_without_extensions_is_left_alone():
    record = SimpleNamespace(extensions=None, microbiology=[])
    cut_at_snapshot(record, SNAPSHOT)
    assert record.extensions is None
