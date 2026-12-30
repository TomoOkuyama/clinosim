"""Decides one state per vital-sign finding of a progress note (new, persisting, improving, resolved and so on), so
that one note never says a finding both resolved and persists.

The states are judged only on the readings up to the note's authored time.

The Subjective sentences (fever, consciousness) and the Assessment's course
line of a daily note are written from the table :func:`finding_states`
returns, so one note never says a finding both resolved and persists, or new
and persistent. The table is judged only on the readings up to the note's
authored time.

States of an ``progress_exam.yaml`` course item:

``new``            present at the latest reading, absent and clear of the limit over the
                   previous period
``persisting``     present at the latest reading and over the previous period (or
                   the previous period only borderline, Issue #3964)
``improving``      absent at the latest reading, present in the previous period,
                   but not yet absent over the sustained window (``course_state``)
``resolved``       absent over the sustained window, with enough readings
``borderline``     absent at the latest reading but within the vital's ``exit_margin``
                   of the limit, present in the previous period: no course is stated
                   (Issue #3964)
``absent``         absent now and in the previous period (a brief abnormal reading
                   earlier in the period is stated time-qualified by the
                   Subjective, not as a course)
``unobserved_before`` present now, the previous period did not record the vital
``unknown``        the period did not record the vital

The states are :class:`~clinosim.modules.document.narrative._state_change.Transition`
members, chosen by its ``FindingCourseRule`` (Issue #4503).

Background: see Issue #3541 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import timedelta
from functools import cached_property
from typing import TYPE_CHECKING, Any

from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.document.narrative._state_change import FindingCourseRule, classify_transition
from clinosim.timeutil import parse_iso_datetime

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext

__all__ = ["finding_states"]

_AVPU = frozenset({"A", "V", "P", "U"})


def _is_measured(reading: Any, vital: str) -> bool:
    """Whether ``reading`` recorded ``vital`` (a blank AVPU is not a value; the
    oxygen state comes with the SpO2 reading)."""
    if vital == "consciousness":
        return str(_o(reading, "consciousness_level", "") or "") in _AVPU
    if vital == "on_oxygen":
        return _o(reading, "spo2", None) is not None
    return _o(reading, vital, None) is not None


def _series(
    ctx: NarrativeContext, readings: list, before: list | tuple = (), after: list | tuple = ()
) -> list[dict[str, set[str]]]:
    """The state of each reading; a newborn's low counts only when sustained
    over its neighbours, those of ``before`` / ``after`` (the readings preceding
    / following ``readings``) included (Issue #3563)."""
    from clinosim.modules.document.narrative._progress_exam import period_states

    chain = [*before, *readings, *after]
    offset = len(before)
    return [period_states(ctx, [r], chain[: offset + i], chain[offset + i + 1 :]) for i, r in enumerate(readings)]


def finding_states(ctx: NarrativeContext, readings: list, previous: list) -> dict[tuple[str, str], str]:
    """The state of each course item, keyed ``(vital, state)`` as in
    ``progress_exam.yaml`` ``course_items``, from the readings of the note's
    period and of the previous one (oldest first)."""
    from clinosim.modules.document.narrative._progress_exam import load_progress_exam_rules

    rules = load_progress_exam_rules()
    window = rules.course_state
    as_of = getattr(ctx, "authored_datetime", None)
    cur_series, prev_series = _series(ctx, readings, previous), _series(ctx, previous, after=readings)
    sustained = list(range(len(readings)))
    if as_of is not None:
        start = as_of - timedelta(hours=window.resolved_window_hours)
        sustained = [
            i
            for i, r in enumerate(readings)
            if (ts := parse_iso_datetime(_o(r, "recorded_datetime", None), lenient=True)) is not None and ts > start
        ]
    when = as_of or _o(getattr(ctx, "encounter", None), "admission_datetime", None)
    rule = FindingCourseRule(resolved_min_readings=window.resolved_min_readings)
    out: dict[tuple[str, str], str] = {}
    for item in rules.course_items:
        cur = _ItemPeriod(ctx, item.vital, item.state, when, readings, cur_series, sustained)
        prev = _ItemPeriod(ctx, item.vital, item.state, when, previous, prev_series, None)
        out[(item.vital, item.state)] = classify_transition(prev, cur, rule)
    return out


class _ItemPeriod:
    """One period's readings of one course item as a ``FindingPeriod``; each
    flag list is computed on first use (Issue #4503)."""

    def __init__(
        self,
        ctx: NarrativeContext,
        vital: str,
        state: str,
        when: Any,
        rows: list,
        series: list[dict[str, set[str]]],
        sustained: list[int] | None,
    ) -> None:
        self._ctx, self._vital, self._state, self._when = ctx, vital, state, when
        self._rows, self._series, self._sustained = rows, series, sustained

    def _flags(self, idx: list[int] | None) -> list[bool]:
        picked = range(len(self._rows)) if idx is None else idx
        return [
            self._state in self._series[i].get(self._vital, set())
            for i in picked
            if _is_measured(self._rows[i], self._vital)
        ]

    def _borderline(self, idx: list[int] | None) -> list[bool]:
        """Per measured reading: inside the limit but within the exit margin."""
        from clinosim.modules.document.narrative._progress_exam import is_in_exit_band

        picked = range(len(self._rows)) if idx is None else idx
        return [
            is_in_exit_band(self._ctx, self._rows[i], self._vital, self._state, self._when)
            for i in picked
            if _is_measured(self._rows[i], self._vital)
        ]

    @cached_property
    def present(self) -> list[bool]:
        return self._flags(None)

    @cached_property
    def near(self) -> list[bool]:
        return self._borderline(None)

    @cached_property
    def sustained_present(self) -> list[bool]:
        return self._flags(self._sustained)

    @cached_property
    def sustained_near(self) -> list[bool]:
        return self._borderline(self._sustained)
