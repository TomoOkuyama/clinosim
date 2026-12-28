"""The next change date of each patient's output.

The output is a view of the records at the end date. Each place that hides or changes something because of the end
date reports here the earliest later date at which it would show something else; the earliest of those dates is the
patient's next change date. Reporting draws nothing and changes no output, and does nothing unless a caller is
collecting.

A date is the first end date on which the output can differ. Too early a date only costs a recompute; too late a date
leaves the patient's output stale.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any

# The resource types a date alone can change, without the record they are written at (``report(..., resource=...)``).
# When such a date comes a resume builds these again and leaves the rest of the record as it was.
REFRESHED_TYPES = frozenset({"Patient", "Coverage"})


class NextChanges:
    """The dates reported while the output at end date ``end`` was produced, per patient and per record."""

    def __init__(self, end: date) -> None:
        self.end = end
        self.dates: dict[str, date] = {}
        self.record_dates: dict[str, date] = {}
        self.resource_dates: dict[tuple[str, str], date] = {}
        self.refresh_dates: dict[str, date] = {}

    def next_change_date(self, patient_id: str) -> date | None:
        """The first end date on which the patient's output can differ with no new or modified record, or None when
        only such a record can change it."""
        return self.dates.get(patient_id)

    def record_next_change_date(self, record_key: str) -> date | None:
        """The same for one record, as the writers reported it inside :func:`writing_record`; None when the record
        reported nothing, which includes everything a patient reported outside a record of theirs."""
        return self.record_dates.get(record_key)

    def record_refresh_date(self, record_key: str) -> date | None:
        """The first end date on which one of the ``REFRESHED_TYPES`` written at the record can differ, the record
        being the same; None when only the record can change them."""
        return self.refresh_dates.get(record_key)


_ACTIVE: ContextVar[NextChanges | None] = ContextVar("clinosim_next_change", default=None)
_RECORD: ContextVar[str] = ContextVar("clinosim_next_change_record", default="")


@contextmanager
def collecting(end: date) -> Iterator[NextChanges]:
    """Collect the next change dates of the output produced at end date ``end`` inside the block.

    Yields the :class:`NextChanges` the output steps report into.
    """
    collector = NextChanges(end)
    token = _ACTIVE.set(collector)
    try:
        yield collector
    finally:
        _ACTIVE.reset(token)


@contextmanager
def writing_record(record_key: str) -> Iterator[None]:
    """Attribute what is reported inside the block to the CIF record ``record_key`` as well as to its patient.

    A resume writes a record again when its date has come. A date reported outside such a block belongs to the patient
    alone: the resume recomputes the patient and writes the records whose inputs that changed.
    """
    token = _RECORD.set(record_key)
    try:
        yield
    finally:
        _RECORD.reset(token)


def resource_written(rtype: str, rid: str) -> None:
    """The export wrote the resource ``rtype/rid`` at the record being written, so a date reported for the resource
    belongs to that record (:meth:`NextChanges.record_refresh_date`).

    A resource the patient has one of is built with every record of theirs and written at one of them; a date reported
    for the record being built would bring all of them back (Issue #5292).
    """
    collector, record_key = _ACTIVE.get(), _RECORD.get()
    if collector is None or not record_key:
        return
    day = collector.resource_dates.get((rtype, rid))
    if day is not None:
        _keep_earlier(collector.refresh_dates, record_key, day)


def _keep_earlier(dates: dict[Any, date], key: Any, day: date) -> None:
    known = dates.get(key)
    if known is None or day < known:
        dates[key] = day


def report(patient_id: str, when: date | datetime | str | None, *, resource: tuple[str, str] | None = None) -> None:
    """The output of ``patient_id`` can change at ``when`` (a date, a datetime or an ISO 8601 string).

    A date on or before the end date means "on the next end date"; an empty value or patient id is ignored. Inside
    :func:`writing_record` the date is kept for that record too, or, when it concerns only the ``resource``
    ``(type, id)`` (one of the ``REFRESHED_TYPES``), for the record that resource is written at
    (:func:`resource_written`).
    """
    if resource is not None and resource[0] not in REFRESHED_TYPES:
        raise ValueError(f"a date cannot concern a {resource[0]} alone: a resume would not build it again")
    collector = _ACTIVE.get()
    if collector is None or not patient_id or not when:
        return
    if isinstance(when, str):
        day = date.fromisoformat(when[:10])
    elif isinstance(when, datetime):
        day = when.date()
    else:
        day = when
    day = max(day, collector.end + timedelta(days=1))
    _keep_earlier(collector.dates, patient_id, day)
    record_key = _RECORD.get()
    if resource is not None:
        _keep_earlier(collector.resource_dates, resource, day)
    elif record_key:
        _keep_earlier(collector.record_dates, record_key, day)
