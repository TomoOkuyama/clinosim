"""The end date only stops the event loop: events dated after it stay queued."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.simulator.engine import simulate_forward
from tests.unit.simulator.conftest import small_config


@pytest.mark.unit
def test_events_after_the_end_day_stay_queued():
    end = date(2025, 6, 17)
    fwd = simulate_forward(small_config(country="US", population=200, seed=42, start="2025-01-01", end="2025-06-17"))
    heap = fwd.ctx.queue._heap
    days = [entry[0] for entry in heap]
    assert days and min(days) > end
    assert any(e[-1].kind == "calendar" for e in heap)
