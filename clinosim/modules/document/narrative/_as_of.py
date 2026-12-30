"""Picks the data a document could know at the time it was written: the notes only reflect what had been recorded up to
the document's authored time, so no section reads a later value of the stay.

A narrative document reflects only the data recorded up to the time it was
written (``NarrativeContext.authored_datetime``). The helpers here pick that
data out of the stay-wide CIF lists so that no builder reads the last entry
of the stay by position.

Background: see Issue #3236 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinosim.modules._shared import get_attr_or_key
from clinosim.timeutil import parse_iso_datetime

__all__ = [
    "in_force_at",
    "procedures_after",
    "procedures_started_by",
    "latest_recorded_by",
    "recorded_by",
    "results_after",
    "results_known_at",
]


def in_force_at(records: list[Any], as_of: datetime | None, key: str = "date") -> Any | None:
    """The record in force at ``as_of``: the latest one whose ``key`` time is
    at or before ``as_of`` (a date-only value counts from the start of its
    day). Before the first dated record, the first record (the admission
    assessment). ``as_of`` None (no authored time): the last record. ``None``
    for an empty list."""
    rows = list(records or [])
    if not rows:
        return None
    if as_of is None:
        return rows[-1]
    best: Any | None = None
    best_datetime: datetime | None = None
    for row in rows:
        at = parse_iso_datetime(get_attr_or_key(row, key, None), lenient=True)
        if at is None or at > as_of:
            continue
        if best_datetime is None or at >= best_datetime:
            best, best_datetime = row, at
    return best if best is not None else rows[0]


def recorded_by(records: list[Any], as_of: datetime | None, key: str = "recorded_datetime") -> list[Any]:
    """The records whose ``key`` time is at or before ``as_of`` (Issue #3241):
    what existed when a document was written. A record without a parseable
    time is kept (it cannot be placed after the document); ``as_of`` None (no
    authored time): every record."""
    rows = list(records or [])
    if as_of is None:
        return rows
    kept: list[Any] = []
    for row in rows:
        at = parse_iso_datetime(get_attr_or_key(row, key, None), lenient=True)
        if at is None or at <= as_of:
            kept.append(row)
    return kept


def latest_recorded_by(records: list[Any], as_of: datetime | None, key: str = "recorded_datetime") -> Any | None:
    """The latest record whose ``key`` time is at or before ``as_of`` (Issue
    #3548): the reading a note written at ``as_of`` can quote. A record without
    a parseable time counts as known (the first such one is used when no timed
    record qualifies); ``None`` when nothing was recorded by ``as_of``."""
    best: Any | None = None
    best_datetime: datetime | None = None
    untimed: Any | None = None
    for row in recorded_by(records, as_of, key):
        at = parse_iso_datetime(get_attr_or_key(row, key, None), lenient=True)
        if at is None:
            untimed = row if untimed is None else untimed
        elif best_datetime is None or at >= best_datetime:
            best, best_datetime = row, at
    return best if best is not None else untimed


def _naive(when: datetime | None) -> datetime | None:
    return when.replace(tzinfo=None) if when is not None else None


def _result_at(row: Any) -> datetime | None:
    return _naive(parse_iso_datetime(get_attr_or_key(row, "result_datetime", None), lenient=True))


def results_known_at(labs: list[Any], as_of: datetime | None) -> list[Any]:
    """The lab results reported at or before ``as_of`` (Issue #3396): a test
    drawn at the visit is resulted some hours later, so a note authored at the
    visit cannot quote it. A result without a parseable time is kept; ``as_of``
    None (no authored time): every result."""
    rows = list(labs or [])
    cutoff = _naive(as_of)
    if cutoff is None:
        return rows
    return [r for r in rows if (at := _result_at(r)) is None or at <= cutoff]


def results_after(labs: list[Any], as_of: datetime | None) -> list[Any]:
    """The lab results reported after ``as_of``: the complement of
    :func:`results_known_at` (what the note can only word as pending)."""
    cutoff = _naive(as_of)
    if cutoff is None:
        return []
    return [r for r in list(labs or []) if (at := _result_at(r)) is not None and at > cutoff]


def _started_at(proc: Any) -> datetime | None:
    return _naive(parse_iso_datetime(get_attr_or_key(proc, "start_datetime", None), lenient=True))


def procedures_started_by(procs: list[Any], as_of: datetime | None) -> list[Any]:
    """The procedures that started at or before ``as_of`` (Issue #3468): what
    a note can list as done. A procedure without a parseable start is kept;
    ``as_of`` None (no authored time): every procedure."""
    rows = list(procs or [])
    cutoff = _naive(as_of)
    if cutoff is None:
        return rows
    return [r for r in rows if (at := _started_at(r)) is None or at <= cutoff]


def procedures_after(procs: list[Any], as_of: datetime | None) -> list[Any]:
    """The procedures that start after ``as_of``: the complement of
    :func:`procedures_started_by` (what the note can only word as planned)."""
    cutoff = _naive(as_of)
    if cutoff is None:
        return []
    return [r for r in list(procs or []) if (at := _started_at(r)) is not None and at > cutoff]
