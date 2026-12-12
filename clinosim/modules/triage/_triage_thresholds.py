"""Thresholds of the emergency department (ED) arrival vital signs: the vital-sign set is recorded at
a fixed offset from the arrival and carries a pain score from the ED pain model, which skews higher
than baseline because ED presentations are acute. The ED simulator reads the same offset and pain
bounds. They set the arrival vitals and pain scores of ED patients.

ED arrival vital-sign thresholds (Issue #637, moved here by Issue #4003).

The arrival vital-sign set of an ED patient (``arrival_vitals.ed_arrival_vitals``)
is recorded at a fixed offset from the arrival and carries a pain score from the
ED pain model. ED presentations are acute → pain skews higher than baseline.
The score is ``clamp(ED_PAIN_MIN, ED_PAIN_MAX, rng.normal(inflammation * scale +
baseline, noise))`` where the coefficients are the ones in this module. The ED
simulator (``clinosim/simulator/emergency.py``, ``ed_procedures.py``) reads the
same offset and pain bounds through this module.

Byte-diff verification: the constants keep their values and the order of the
draws of the arrival set is unchanged. ``rng.normal(mean, std)`` produces
bit-identical draws whether the arguments come from literals or module-scope
floats.
"""

from __future__ import annotations

__all__ = [
    "ED_PAIN_BASELINE",
    "ED_PAIN_INFLAMMATION_SCALE",
    "ED_PAIN_MAX",
    "ED_PAIN_MIN",
    "ED_PAIN_NOISE_STD",
    "ED_VITALS_OFFSET_MIN",
]


# ---------------------------------------------------------------------------
# Vital-sign capture offset
# ---------------------------------------------------------------------------

ED_VITALS_OFFSET_MIN: int = 5
"""Fixed minutes from ``visit_time`` at which ED vitals are captured.

No variance — the triage nurse always records vital signs immediately
upon patient rooming, so a fixed 5-minute offset from visit_time is
the deterministic pattern."""


# ---------------------------------------------------------------------------
# ED pain-score model
# ---------------------------------------------------------------------------

ED_PAIN_MIN: int = 0
"""Lower bound of the 0-10 pain scale. Values below 0 (rare via the
noise draw) are clamped up to 0."""

ED_PAIN_MAX: int = 10
"""Upper bound of the 0-10 pain scale (standard 0-10 NRS). Values
above 10 (also rare) are clamped down to 10."""

ED_PAIN_INFLAMMATION_SCALE: float = 4.0
"""Multiplier applied to ``inflammation_level`` in the ED pain-score
model.

``pain ≈ inflammation_level * ED_PAIN_INFLAMMATION_SCALE + ED_PAIN_BASELINE
+ noise``. With inflammation ranging 0-1, this contributes 0-4 points
to the pain score — enough to push severe inflammation to
mid-scale-high pain (7-8) once the baseline and noise are added."""

ED_PAIN_BASELINE: float = 2.0
"""Baseline pain score for an ED presentation (no inflammation, no
noise). 2/10 reflects the empirical observation that even
inflammation-negative ED presentations (e.g. isolated trauma, minor
injury) carry some discomfort — pure 0/10 pain is rare in an ED
population."""

ED_PAIN_NOISE_STD: float = 1.5
"""Standard deviation of the pain-score noise draw. 1.5 points reflects
the subjectivity of self-reported NRS pain — the same clinical
substrate can be scored 1-2 points apart depending on patient
demographics, reporting bias, and time of day."""
