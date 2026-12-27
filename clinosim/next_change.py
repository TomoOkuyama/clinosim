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


class NextChanges:
    """The dates reported while the output at end date ``end`` was produced, per patient and per record."""

    def __init__(self, end: date) -> None:
        self.end = end
        self.dates: dict[str, date] = {}
        self.record_dates: dict[str, date] = {}
        self.bare_dates: dict[str, date] = {}

    def next_change_date(self, patient_id: str) -> date | None:
        """The first end date on which the patient's output can differ with no new or modified record, or None when
        only such a record can change it."""
        return self.dates.get(patient_id)

    def bare_next_change_date(self, patient_id: str) -> date | None:
        """The earliest date the patient reported outside any record of theirs, which therefore reaches all of them;
        None when every date of theirs belongs to a record."""
        return self.bare_dates.get(patient_id)

    def record_next_change_date(self, record_key: str) -> date | None:
        """The same for one record, as the writers reported it inside :func:`writing_record`; None when the record
        reported nothing, which includes everything a patient reported outside a record of theirs."""
        return self.record_dates.get(record_key)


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

    A resume regenerates a record whose date has come; a date reported outside such a block belongs to the patient
    alone and so reaches every record of theirs.
    """
    token = _RECORD.set(record_key)
    try:
        yield
    finally:
        _RECORD.reset(token)


@contextmanager
def writing_patient_level() -> Iterator[None]:
    """Attribute what is reported inside the block to the patient and to no one record.

    The export builds the resources it writes once per patient while it builds every record of theirs, so a date
    reported there would land on all of them. It belongs to the record the export keeps them at, which the resume
    finds for itself (Issue #5275).
    """
    token = _RECORD.set("")
    try:
        yield
    finally:
        _RECORD.reset(token)


def report(patient_id: str, when: date | datetime | str | None) -> None:
    """The output of ``patient_id`` can change at ``when`` (a date, a datetime or an ISO 8601 string).

    A date on or before the end date means "on the next end date"; an empty value or patient id is ignored. Inside
    :func:`writing_record` the date is kept for that record too.
    """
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
    known = collector.dates.get(patient_id)
    if known is None or day < known:
        collector.dates[patient_id] = day
    record_key = _RECORD.get()
    target = collector.record_dates if record_key else collector.bare_dates
    marker = record_key or patient_id
    seen = target.get(marker)
    if seen is None or day < seen:
        target[marker] = day


def report_next_birthday(patient_id: str, born: date, as_of: date) -> None:
    """Report the first birthday of ``born`` after ``as_of`` (a 29 February birthday counts from the 28th, which is
    never too late)."""
    for year in (as_of.year, as_of.year + 1):
        birthday = born.replace(year=year, day=28) if (born.month, born.day) == (2, 29) else born.replace(year=year)
        if birthday > as_of:
            report(patient_id, birthday)
            return
