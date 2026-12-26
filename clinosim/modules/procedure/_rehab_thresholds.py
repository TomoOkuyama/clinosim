"""Coefficients of the pain model of the post-operative rehabilitation sessions.

``generate_rehab_sessions`` in ``clinosim/modules/procedure/engine.py`` draws one pain score per session from
these. The schedule, phase, participation and progress values are data in
``reference_data/procedure_parameters.yaml`` (Issue #5186); the session length per country is in
``locale/<cc>/care_practice.yaml`` (Issue #3142).
"""

from __future__ import annotations

__all__ = [
    "REHAB_PAIN_BASE_SCORE",
    "REHAB_PAIN_DECAY_PER_POD",
    "REHAB_PAIN_MAX_SCORE",
    "REHAB_PAIN_MIN_SCORE",
    "REHAB_PAIN_STD",
]


# ---------------------------------------------------------------------------
# Pain model
# ---------------------------------------------------------------------------

REHAB_PAIN_BASE_SCORE: float = 4.0
"""Baseline pain score sampled at POD 0 before the daily decay applies.

Empirical tuning for the synthetic simulator: a NRS pain score of 4/10
approximates typical post-op day-1 pain after uncomplicated hip
fracture ORIF under multimodal analgesia (severe unmanaged pain would
be 7+; adequately-managed post-op pain typically sits at 3-5)."""

REHAB_PAIN_DECAY_PER_POD: float = 0.1
"""Amount by which the mean pain score decays per POD.

Empirical tuning for the synthetic simulator: 0.1 NRS/day produces
~1-point pain reduction per 10-day recovery block, matching the
typical convalescence trajectory for uncomplicated post-op patients."""

REHAB_PAIN_STD: float = 1.5
"""Standard deviation (NRS points) of the daily pain-score distribution.

Empirical tuning for the synthetic simulator: 1.5 NRS keeps ~95% of
sampled scores within ±3 points of the day's mean — matches the
day-to-day variability seen in real post-op pain charts."""

REHAB_PAIN_MIN_SCORE: int = 0
"""Minimum allowed integer pain score (NRS floor)."""

REHAB_PAIN_MAX_SCORE: int = 10
"""Maximum allowed integer pain score (NRS ceiling)."""
