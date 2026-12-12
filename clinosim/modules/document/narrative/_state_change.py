"""The course words of the notes (new, persisting, improving, resolved, worsening, stable, changed) and the rules that
choose them from two points in time.

A vital finding, a lab and the breathing each have their own rule object; each reproduces its caller's decision
exactly (thresholds, inclusive or strict edges, margins), and `classify_transition` applies a rule to the previous
and the current observation.

A note says how something moved between two points in time: a vital finding
is new, persisting or resolved, a lab is improving or worsening, the breathing
is better than yesterday. :class:`Transition` is the one vocabulary of those
words, and each place that decides one names its rule as an object here;
:func:`classify_transition` applies it to the previous and the current
observation. The words are the values the phrase keys and the narrative labels
are built from (``progress.labs_course_improving``, ``lab_trend_direction``).

The rules are deliberately separate, each reproducing its caller's decision
exactly (thresholds, inclusive or strict edges, margins):

- :class:`FindingCourseRule`: the progress note's vital finding course
  (``_progress_state.finding_states``), from the finding flags and the
  exit-margin band of each reading (``progress_exam.yaml`` ``limits`` and
  ``course_state``, the findings of ``observation/reference_data/clinical_findings.yaml``).
- :class:`LabFlagTrendRule`: the direction of a lab between two draws
  (``lab_timeseries.lab_trend``): flag severity first, then a relative band,
  then the side of the abnormality.
- :class:`LabMeaningfulChangeRule`: whether a key lab moved enough to be named
  in the progress note's course (``progress_course.yaml`` ``lab_course``).
- :class:`RespiratoryDirectionRule`: the direction of the Subjective's
  breathing line when a breathing finding is present in both periods
  (``progress_exam.yaml`` ``course_items`` ``min_change``).

The two lab rules answer different questions with different thresholds; they
are not merged here.

Background: see Issue #4503 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _o

__all__ = [
    "FindingCourseRule",
    "FindingPeriod",
    "LabFlagTrendRule",
    "LabMeaningfulChangeRule",
    "LabReading",
    "LabValue",
    "RespiratoryDirectionRule",
    "RespiratoryPeriod",
    "Transition",
    "TransitionRule",
    "classify_transition",
]


class Transition(StrEnum):
    """A course word of the notes. The value is the word the phrase keys and
    label tables use; a member compares and hashes equal to it."""

    # A finding of a progress-note course item (``FindingCourseRule``).
    UNKNOWN = "unknown"  # the current period did not record the vital
    NEW = "new"  # present now, absent and clear of the limit over the previous period
    UNOBSERVED_BEFORE = "unobserved_before"  # present now, the previous period did not record the vital
    PERSISTING = "persisting"  # present now and before (or before only within the exit margin)
    BORDERLINE = "borderline"  # absent now but within the exit margin, present before: no course stated
    IMPROVING = "improving"  # better than before, not yet resolved (also a lab or breathing direction)
    RESOLVED = "resolved"  # absent over the sustained window, with enough readings
    ABSENT = "absent"  # absent now and in the previous period
    # A direction between two values (``LabFlagTrendRule``, ``RespiratoryDirectionRule``).
    WORSENING = "worsening"
    STABLE = "stable"
    INITIAL = "initial"  # no previous value to compare with
    # The size of a change (``LabMeaningfulChangeRule``).
    CHANGED = "changed"


class TransitionRule(Protocol):
    """A named rule: the transition from ``prev`` to ``cur``."""

    def classify(self, prev: Any, cur: Any) -> Transition: ...


def classify_transition(prev: Any, cur: Any, rule: TransitionRule) -> Transition:
    """The course word ``rule`` gives the move from ``prev`` to ``cur`` (each in
    the observation type of the rule)."""
    return rule.classify(prev, cur)


# ---------------------------------------------------------------------------
# Finding course of a progress note
# ---------------------------------------------------------------------------


class FindingPeriod(Protocol):
    """One period's readings of one course item, one flag per reading that
    measured the vital (oldest first). The sustained flags are read only from
    the current period."""

    @property
    def present(self) -> Sequence[bool]:
        """The finding is present at the reading."""

    @property
    def near(self) -> Sequence[bool]:
        """The reading is inside the limit but within the exit margin."""

    @property
    def sustained_present(self) -> Sequence[bool]:
        """``present`` of the readings inside the sustained window."""

    @property
    def sustained_near(self) -> Sequence[bool]:
        """``near`` of the readings inside the sustained window."""


@dataclass(frozen=True)
class FindingCourseRule:
    """The state of a vital finding of a progress note (Issues #3541, #3964):
    present at the latest reading and before is persisting (a previous period
    only within the exit margin counts as before); present now only is new
    (``unobserved_before`` when the previous period did not record the vital);
    absent now after a present previous period is borderline when the latest
    reading is within the exit margin, resolved when at least
    ``resolved_min_readings`` readings of the sustained window are all absent
    and clear of the margin, else improving."""

    resolved_min_readings: int

    def classify(self, prev: FindingPeriod, cur: FindingPeriod) -> Transition:
        """Classify how a vital-sign finding moved between the previous period and the current one: new,
        persisting, improving,
        resolved, or unknown when the current period has no reading."""
        now = cur.present
        if not now:
            return Transition.UNKNOWN
        if now[-1]:
            before = prev.present
            clear = not any(prev.near)
            if any(before) or not clear:
                return Transition.PERSISTING
            return Transition.NEW if before else Transition.UNOBSERVED_BEFORE
        if any(prev.present):
            held, near = cur.sustained_present, cur.sustained_near
            if cur.near[-1]:
                return Transition.BORDERLINE
            ok = len(held) >= self.resolved_min_readings and not any(held) and not any(near)
            return Transition.RESOLVED if ok else Transition.IMPROVING
        return Transition.ABSENT


# ---------------------------------------------------------------------------
# Lab flag trend
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LabReading:
    """One draw of an analyte: its flag (``""`` normal), numeric value and the
    side of the range the value is on (``"low"`` / ``"high"``, ``None``
    unknown). The rule reads ``side`` only for a flag that does not name its
    side (a panic flag, set on either side of the range, Issue #4524)."""

    flag: str
    value: float
    side: str | None = None


@dataclass(frozen=True)
class LabFlagTrendRule:
    """The direction of a lab between two draws (``lab_timeseries.lab_trend``).

    1. A change of flag severity wins (H → normal improving, normal → H
       worsening).
    2. Same severity: a relative change within ``stable_relative_delta`` of the
       previous value (inclusive) is stable; a previous value of 0 is stable.
    3. Same severity, larger change: the direction follows the side of the
       current value's abnormality (Issue #4524): on the low side a higher
       value is improving and a lower one worsening, on the high side the
       reverse. A ``low_flags`` / ``high_flags`` flag names its side; a
       ``panic_flags`` flag (a panic value on either side) takes the side of
       the reading (:attr:`LabReading.side`). A normal value, or a panic flag
       without a side, is stable.

    Both values are compared against today's range (Issue #4280): a value now
    flagged on the high side by a ``high_flags`` flag (H, H*) that is lower
    than the previous one (or by a ``low_flags`` flag, L, L*, and higher) was
    out of today's range on the same side before, so a less severe previous
    flag came from another range and the flags count as equal."""

    flag_severity: Mapping[str, int]
    unlisted_flag_severity: int
    stable_relative_delta: float
    low_flags: frozenset[str]
    high_flags: frozenset[str]
    panic_flags: frozenset[str]

    def severity(self, flag: str | None) -> int:
        if flag is None:
            return 0
        return self.flag_severity.get(flag, self.unlisted_flag_severity)

    def side(self, reading: LabReading) -> str | None:
        """``"low"`` / ``"high"``: the side of the range ``reading`` is
        abnormal on, ``None`` normal or unknown."""
        if reading.flag in self.low_flags:
            return "low"
        if reading.flag in self.high_flags:
            return "high"
        if reading.flag in self.panic_flags:
            return reading.side
        return None

    def classify(self, prev: LabReading, cur: LabReading) -> Transition:
        """Classify a lab's course between two readings as improving, worsening or stable.

        The abnormal-flag severity (for example high or critical high) is compared first, and a value that moved
        toward the
        normal range counts as improving; with equal severity, a relative change within the stable band is stable, and
        otherwise the direction of the value decides.
        """
        cur_sev = self.severity(cur.flag)
        pri_sev = self.severity(prev.flag)
        toward_range = (cur.flag in self.high_flags and cur.value < prev.value) or (
            cur.flag in self.low_flags and cur.value > prev.value
        )
        count("narrative.lab_trend.prior_flag_of_other_range", when=toward_range and pri_sev < cur_sev)
        if toward_range:
            pri_sev = max(pri_sev, cur_sev)
        if cur_sev < pri_sev:
            return Transition.IMPROVING
        if cur_sev > pri_sev:
            return Transition.WORSENING
        if prev.value == 0:
            return Transition.STABLE
        rel = (cur.value - prev.value) / abs(prev.value)
        if abs(rel) <= self.stable_relative_delta:
            return Transition.STABLE
        side = self.side(cur)
        count("narrative.lab_trend.panic_flag_without_side", when=side is None and cur.flag in self.panic_flags)
        if side == "low":
            return Transition.IMPROVING if cur.value > prev.value else Transition.WORSENING
        if side == "high":
            return Transition.IMPROVING if cur.value < prev.value else Transition.WORSENING
        return Transition.STABLE


# ---------------------------------------------------------------------------
# Key-lab meaningful change
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LabValue:
    """A lab value as recorded: the canonical analyte name, the unit and the
    raw value (not necessarily numeric)."""

    analyte: str
    unit: str
    value: Any


@dataclass(frozen=True)
class LabMeaningfulChangeRule:
    """Whether a key lab moved enough to be named in a progress note's course
    (``progress_course.yaml`` ``lab_course``): changed when the absolute move
    reaches the analyte's ``min_absolute_change`` (``(value, unit)``, applied
    only when the unit matches) or the move relative to the previous value
    reaches ``min_relative_change`` (both inclusive, rounded to 6 decimals; a
    previous value of 0 has no relative move). A value that is not a number
    is stable."""

    min_relative_change: float
    min_absolute_change: Mapping[str, tuple[float, str]]

    def classify(self, prev: LabValue, cur: LabValue) -> Transition:
        """Classify a lab as changed or stable between two values.

        A change counts when it reaches the analyte's minimum absolute change (in the unit of the analyte) or
        the minimum
        relative change (a fraction of the earlier value); a non-numeric value is stable.
        """
        try:
            before, now = float(prev.value), float(cur.value)
        except (TypeError, ValueError):
            return Transition.STABLE
        delta = abs(now - before)
        absolute = self.min_absolute_change.get(cur.analyte)
        if absolute is not None and cur.unit == absolute[1] and round(delta, 6) >= absolute[0]:
            return Transition.CHANGED
        if before != 0 and round(delta / abs(before), 6) >= self.min_relative_change:
            return Transition.CHANGED
        return Transition.STABLE


# ---------------------------------------------------------------------------
# Respiratory direction
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RespiratoryPeriod:
    """The latest vital-sign values of a period and whether the patient was on
    supplemental oxygen."""

    vitals: Mapping[str, Any]
    on_oxygen: bool


@dataclass(frozen=True)
class RespiratoryDirectionRule:
    """The direction of the breathing between two periods' latest readings
    (Issue #3454): each vital of ``better_when_higher`` that moved by at least
    its ``min_change`` scores +1 in its better direction and -1 in the other;
    stopping oxygen scores +1, starting it -1. A positive total is improving,
    a negative one worsening, zero persisting."""

    better_when_higher: Mapping[str, bool]
    min_change: Mapping[str, float]

    def classify(self, prev: RespiratoryPeriod, cur: RespiratoryPeriod) -> Transition:
        """Classify whether breathing got better or worse between two periods, from the respiratory rate, oxygen
        saturation
        (SpO2) and whether the patient is on oxygen.

        Each vital that moved by at least its minimum change votes for better or worse; going off oxygen counts
        as better,
        going on oxygen as worse.
        """
        score = 0
        for vital, higher_is_better in self.better_when_higher.items():
            sign = 1 if higher_is_better else -1
            a, b = _o(prev.vitals, vital, None), _o(cur.vitals, vital, None)
            if a is None or b is None or abs(float(b) - float(a)) < self.min_change[vital]:
                continue
            score += sign if float(b) > float(a) else -sign
        if prev.on_oxygen and not cur.on_oxygen:
            score += 1
        elif cur.on_oxygen and not prev.on_oxygen:
            score -= 1
        if score > 0:
            return Transition.IMPROVING
        if score < 0:
            return Transition.WORSENING
        return Transition.PERSISTING
