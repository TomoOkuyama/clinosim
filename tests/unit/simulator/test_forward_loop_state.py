"""The forward loop's resumable state can be copied out and restored."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.modules.newborn import (
    mark_perinatal_baseline_emitted,
    perinatal_baseline_snapshot,
    reset_perinatal_baseline_tracker,
    restore_perinatal_baseline,
)
from clinosim.modules.newborn.engine import has_perinatal_baseline_emitted
from clinosim.simulator.phases._ed_slot import EDSlotSampler
from clinosim.simulator.phases._forward_loop import EventQueue

pytestmark = pytest.mark.unit


def _filled() -> EventQueue:
    q = EventQueue()
    for day in (5, 6):
        q.push(datetime(2025, 1, day, 9), "ed", f"ed{day}")
        q.push(datetime(2025, 1, day, 9), "calendar", f"cal{day}")
        q.push(datetime(2025, 1, day, 9), "life", f"life{day}")
    return q


def _drain(q: EventQueue) -> list[tuple[str, str]]:
    return [(e.kind, e.payload) for e in q.pop_through(date(2025, 1, 31))]


def test_event_queue_snapshot_restore_keeps_order() -> None:
    q = _filled()
    heap, seq = q.snapshot()
    r = EventQueue.restore(heap, seq)
    for queue in (q, r):
        queue.push(datetime(2025, 1, 5, 9), "life", "late")
    assert q.snapshot()[1] == r.snapshot()[1] == seq + 1
    assert sorted(q.snapshot()[0]) == sorted(r.snapshot()[0])
    assert _drain(q) == _drain(r)


def test_event_queue_sequence_numbers_start_at_zero() -> None:
    heap, seq = _filled().snapshot()
    assert sorted(item[3] for item in heap) == list(range(6))
    assert seq == 6


def test_event_queue_snapshot_is_a_copy() -> None:
    q = _filled()
    heap, _seq = q.snapshot()
    n = len(heap)
    next(iter(q.pop_through(date(2025, 1, 31))))
    assert len(heap) == n


def test_ed_sampler_state_round_trip() -> None:
    a = object.__new__(EDSlotSampler)
    a.carry, a.n_slots, a.prefix_share = 0.37, 12, {"I10": 0.2}
    b = object.__new__(EDSlotSampler)
    b.carry, b.n_slots, b.prefix_share = 0.0, 0, {}
    state = a.state()
    b.restore_state(state)
    assert (b.carry, b.n_slots, b.prefix_share) == (0.37, 12, {"I10": 0.2})
    state["prefix_share"]["X"] = 1.0
    assert "X" not in a.prefix_share


def test_perinatal_tracker_snapshot_restore() -> None:
    reset_perinatal_baseline_tracker()
    mark_perinatal_baseline_emitted("P1", "413083006")
    mark_perinatal_baseline_emitted("P1", "428447008")
    snap = perinatal_baseline_snapshot()
    reset_perinatal_baseline_tracker()
    assert not has_perinatal_baseline_emitted("P1", "413083006")
    restore_perinatal_baseline(snap)
    assert has_perinatal_baseline_emitted("P1", "413083006")
    assert has_perinatal_baseline_emitted("P1", "428447008")
    snap["P1"].add("other")
    assert not has_perinatal_baseline_emitted("P1", "other")
    reset_perinatal_baseline_tracker()
