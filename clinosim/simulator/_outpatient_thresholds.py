"""Named constants of the outpatient follow-up visit: the four timing points of the visit (arrival, triage vital signs,
provider assessment, lab order) and the default prescription duration, each with its unit in its comment.

The outpatient simulator in ``clinosim/simulator/outpatient.py`` shapes
each follow-up visit's timing and prescription defaults with a small
set of previously-inline scalars — lifted here per policy §5.

Compared to inpatient / ED, an outpatient follow-up is a much simpler
workflow: patient arrives → vitals in triage → provider assessment →
labs sent to core lab → prescription renewal → discharge. The
constants below capture the four timing points and the standard
prescription-duration default that shape that flow.

Byte-diff verification: swapping the inline literals for these named
constants MUST NOT change any RNG-consuming call.
``rng.integers(low, high)`` and ``timedelta(...)`` both produce
bit-identical values whether their args come from literals or
module-scope constants.

Background: see Issue #637 for the discussion behind this module.
"""

from __future__ import annotations

__all__ = [
    "OUTPATIENT_LAB_ORDER_OFFSET_MIN",
    "OUTPATIENT_LAB_RESULT_OFFSET_HOURS",
    "OUTPATIENT_PRESCRIPTION_DURATION_DAYS",
    "OUTPATIENT_PROCEDURE_DEFAULT_MIN",
    "OUTPATIENT_VITALS_OFFSET_MIN",
]


# ---------------------------------------------------------------------------
# Visit-timing distributions
# ---------------------------------------------------------------------------

# Issue #927: the pre-fix flat ``rng.integers(15, 45)`` visit-duration
# constants ``OUTPATIENT_VISIT_DURATION_MIN_MIN`` / ``..._MAX_MIN`` were
# removed. Length now comes from a per-visit-type triangular
# distribution whose parameters live in
# ``locale/<country>/ambulatory_visit_length.yaml`` (grand-design rule:
# tunable numbers live in yaml, not code). See
# ``clinosim.simulator.outpatient._sample_ambulatory_visit_length_minutes``.

OUTPATIENT_VITALS_OFFSET_MIN: int = 5
"""Fixed minutes from ``visit_date`` at which outpatient vitals are
captured.

Same convention as ED (``ED_VITALS_OFFSET_MIN``): the triage nurse
records vitals immediately upon rooming, so a deterministic 5-minute
offset from the visit start is a good model of the real workflow."""

OUTPATIENT_LAB_ORDER_OFFSET_MIN: int = 10
"""Fixed minutes from ``visit_date`` at which the outpatient lab order
is placed.

10 minutes after the visit start models the "vitals → brief history →
lab order" outpatient flow. The offset is fixed (not sampled) because
outpatient lab orders queue behind a single provider workflow rather
than the multi-provider parallelism seen in the ED — the timing
variance is negligible."""

OUTPATIENT_LAB_RESULT_OFFSET_HOURS: int = 2
"""Fixed hours from ``visit_date`` at which the outpatient lab result
is reported back.

2 hours matches the standard core-lab turnaround for routine
outpatient chemistry / hematology at an average hospital. Faster than
inpatient because outpatient specimens are prioritized in the "routine
outpatient" batch rather than the "STAT inpatient" batch — but slower
than ED because the ED batch has higher priority."""


# ---------------------------------------------------------------------------
# Prescription defaults
# ---------------------------------------------------------------------------

OUTPATIENT_PRESCRIPTION_DURATION_DAYS: int = 30
"""Default prescription duration (days) for renewals issued at an
outpatient follow-up visit.

30 days is the standard chronic-medication refill interval in both
US (30-day supply is the pharmacy-benefit standard for non-mail-order
pharmacies) and JP (30-day 処方せん is the default for stable chronic
patients under 特定疾患療養管理料 monitoring). Longer intervals
(60 / 90 days) exist but are not modeled today — every outpatient
renewal in ``current_medications`` gets this fixed duration."""

OUTPATIENT_PROCEDURE_DEFAULT_MIN: int = 15
"""Length in minutes of an outpatient procedure whose entry gives none
(``chronic_followup.yaml`` surveillance procedures). A protocol procedure
states its own ``duration_minutes`` (Issue #2870)."""
