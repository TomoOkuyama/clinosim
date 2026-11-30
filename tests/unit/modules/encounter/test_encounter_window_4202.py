"""A timed item of an encounter is placed in its window by one helper (Issue #4202).

``encounter.timing.place_in_window(when, window, policy="clamp")`` holds a
placement time (an anchor plus a drawn offset) inside ``EncounterWindow(start,
end)`` after the draw: a time before the start is the start, a time after a
closed end is the end, any other time is kept. Each moved time is counted as
``encounter.window.clamped``. The rule replaced ``clamp_to_window`` of
``simulator/encounter_setup.py`` (Issue #3957) with the same results.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import fired_counters
from clinosim.modules.encounter.timing import EncounterWindow, place_in_window

pytestmark = pytest.mark.unit

_START = datetime(2026, 3, 1, 21, 49)
_END = _START + timedelta(hours=3)


@pytest.fixture(autouse=True)
def _fresh_counters():
    fired_counters.reset()
    yield
    fired_counters.reset()


def test_a_negative_offset_is_held_at_the_start_and_counted() -> None:
    assert place_in_window(_START - timedelta(minutes=5), EncounterWindow(_START)) == _START
    assert fired_counters.snapshot() == {"encounter.window.clamped": 1}


def test_a_positive_offset_is_kept_and_not_counted() -> None:
    inside = _START + timedelta(minutes=7)
    assert place_in_window(inside, EncounterWindow(_START)) == inside
    assert place_in_window(_START, EncounterWindow(_START)) == _START
    assert place_in_window(_END, EncounterWindow(_START, _END)) == _END
    assert fired_counters.snapshot() == {}


def test_a_closed_end_holds_a_late_time_and_an_open_end_keeps_it() -> None:
    late = _END + timedelta(minutes=1)
    assert place_in_window(late, EncounterWindow(_START, _END)) == _END
    assert place_in_window(late, EncounterWindow(_START)) == late
    assert fired_counters.snapshot() == {"encounter.window.clamped": 1}


def test_clamp_is_the_default_policy() -> None:
    early = _START - timedelta(minutes=1)
    assert place_in_window(early, EncounterWindow(_START)) == place_in_window(
        early, EncounterWindow(_START), policy="clamp"
    )


def test_an_unknown_policy_is_rejected() -> None:
    with pytest.raises(ValueError, match="drop"):
        place_in_window(_START, EncounterWindow(_START), policy="drop")  # type: ignore[arg-type]


def test_a_window_is_a_value() -> None:
    assert EncounterWindow(_START, _END) == EncounterWindow(_START, _END)
    assert EncounterWindow(_START).end is None
    with pytest.raises(AttributeError):
        EncounterWindow(_START).start = _END  # type: ignore[misc]
