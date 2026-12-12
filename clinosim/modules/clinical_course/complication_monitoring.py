"""Decides on which days the monitoring labs of a complication (for example the coagulation panel of
disseminated intravascular coagulation) are drawn, and when the complication is recorded as
resolved. It adds the follow-up lab results of a complication to the generated stay.

When a complication's monitoring labs are drawn, and when it is recorded resolved (Issue #4175).

A complication entry of a disease protocol may name the labs that follow its
course (``monitoring_labs``, e.g. the DIC panel of disseminated intravascular
coagulation). They are drawn with the morning labs from the day after the onset
(the onset day's labs were drawn before the complication) while the complication
is active, read from the stay's complication record (``complications_occurred``):

- through the morning of its ``resolution_day`` when one is recorded: the draw
  of that morning is the one that shows the recovery, so the course of the
  complication ends on a documented result, not on a still-abnormal one;
- to the end of the stay when none is recorded, the same reading as every
  other consumer of the record (a complication without a recorded course lasts
  to the end of the stay).

The daily loop records a resolution only for a complication with a declared
course (``sustained_state``, ``sustained_complication.py``): it is resolved on
the first morning none of its declared state variables is held any more, and
its record gains ``resolution_day`` and ``duration_days`` (the days from the
onset to the resolution), the keys an episode complication already carries
(``complications.py``). The inflammation a complication pushes (its fever,
``inflammation_push_hold``) is not its course and resolves nothing. A
complication with only a one-time ``state_impact`` has no recorded end, so its
monitoring labs are drawn to discharge.

RNG-free.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Any

from clinosim.fired_counters import count


def record_complication_resolutions(
    occurred: Iterable[dict[str, Any] | str],
    entries: Iterable[dict[str, Any]],
    held: Collection[tuple[str, str]],
    day: int,
) -> None:
    """Record ``resolution_day`` (``day``) and ``duration_days`` on every unresolved
    record whose complication declares a course (``sustained_state``) of which no
    state variable is held on the morning of ``day``.

    ``occurred`` is the stay's complication record (mutated in place), ``entries``
    the protocol's complication entries and ``held`` the ``(complication, state
    variable)`` keys of the holds still active. Nothing is recorded on or before
    the onset day.
    """
    declared = {
        str(comp.get("name", "")): set(comp.get("sustained_state") or {})
        for comp in entries
        if comp.get("sustained_state")
    }
    for record in occurred:
        if not isinstance(record, dict) or "resolution_day" in record:
            continue
        name = str(record.get("name", ""))
        onset = record.get("onset_day")
        if name not in declared or onset is None or int(onset) >= day:
            continue
        if any((name, var) in held for var in declared[name]):
            continue
        count("clinical_course.complication.resolved")
        record["resolution_day"] = day
        record["duration_days"] = day - int(onset)


def complications_monitored_on(
    entries: Iterable[dict[str, Any]], occurred: Iterable[dict[str, Any] | str], day: int
) -> list[dict[str, Any]]:
    """The protocol complication entries (in protocol order) whose ``monitoring_labs``
    are drawn with the morning labs of hospital day ``day``: the complication's
    record has an onset before ``day`` and no ``resolution_day`` before ``day``."""
    active: set[str] = set()
    for record in occurred:
        if not isinstance(record, dict) or record.get("onset_day") is None:
            continue
        resolved = record.get("resolution_day")
        if int(record["onset_day"]) < day and (resolved is None or day <= int(resolved)):
            active.add(str(record.get("name", "")))
    due = [comp for comp in entries if comp.get("monitoring_labs") and comp.get("name", "") in active]
    count("clinical_course.complication.monitored", len(due))
    return due
