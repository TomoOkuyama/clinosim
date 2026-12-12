"""Defines the window of an encounter and places a timed item inside it: a time drawn as an anchor
plus a random offset can fall outside the window, so it is clamped after the draw and the random
stream does not change. It keeps the order, specimen, result and report times of generated
encounters inside the encounter.

The window of an encounter and the placement of a timed item in it (Issue #4202).

A timed CIF item of an encounter (an order, and the specimen, result and
report that inherit its time) lies in the encounter's window. A placement
time drawn as an anchor plus a normal offset can fall outside it, so the time
is placed after the draw and the random stream does not change (Issue #3957).

Only the ``clamp`` policy exists today; the other placement policies of the
encounter-window design are added with their first caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from clinosim.fired_counters import count

PlacementPolicy = Literal["clamp"]


@dataclass(frozen=True)
class EncounterWindow:
    """The window ``[start, end]`` of an encounter; ``end`` ``None`` leaves it open."""

    start: datetime
    end: datetime | None = None


def place_in_window(when: datetime, window: EncounterWindow, policy: PlacementPolicy = "clamp") -> datetime:
    """``when`` placed in ``window`` by ``policy``.

    ``clamp``: a time before the start is the start, a time after a closed end
    is the end, any other time is kept. Each moved time is counted as the
    fired counter ``encounter.window.clamped``.

    Raises:
        ValueError: ``policy`` is not a known placement policy.
    """
    if policy != "clamp":
        raise ValueError(f"unknown placement policy {policy!r}; known: 'clamp'")
    if when < window.start:
        count("encounter.window.clamped")
        return window.start
    if window.end is not None and when > window.end:
        count("encounter.window.clamped")
        return window.end
    return when
