"""Coefficients of the nursing score formulas: the Glasgow Coma Scale decrement and jitter, and the
Braden moisture cut-points and nutrition jitter. They shape the nursing scores recorded in the
generated data.

These are tier 1 constants of the placement rule (configuration and reference-data spec, section 4):
they belong to the formulas of :mod:`clinosim.modules.observation.nursing`. The score ranges, item
cut-points and age limits of the instruments are data in ``reference_data/nursing_scores.yaml``
(Issue #5169).

See Issue #637.
"""

from __future__ import annotations

__all__ = [
    "BARTHEL_DEFAULT",
    "BRADEN_MOISTURE_HIGH_THRESHOLD",
    "BRADEN_MOISTURE_LOW_THRESHOLD",
    "BRADEN_MOISTURE_MID_THRESHOLD",
    "BRADEN_NUTRITION_JITTER_HIGH",
    "BRADEN_NUTRITION_JITTER_LOW",
    "GCS_JITTER_HIGH",
    "GCS_JITTER_LOW",
    "GCS_PERFUSION_DECREMENT_SCALE",
]


# ---------------------------------------------------------------------------
# GCS perfusion-linked adjustment + jitter
# ---------------------------------------------------------------------------

GCS_PERFUSION_DECREMENT_SCALE: float = 2.0
"""Multiplier applied to ``(1 - perfusion_status)`` to compute the
GCS decrement for shock / encephalopathy.

Empirical tuning for the synthetic simulator: 2.0 gives a
perfusion_status=0.5 patient a −1 decrement, and a
perfusion_status=0.0 patient a −2 decrement — a modest but non-zero
nudge that lets severely-shocked patients bias toward GCS 13-14
without collapsing to GCS < 8 (which would trigger cascading
critical-care logic)."""

GCS_JITTER_LOW: int = 0
"""Inclusive lower bound of the GCS jitter draw (``rng.integers``
with ``endpoint=True``)."""

GCS_JITTER_HIGH: int = 1
"""Inclusive upper bound of the GCS jitter draw. Combined with
:data:`GCS_JITTER_LOW` yields 0 or 1 — a small deterministic-per-
sub-seed nudge that avoids clumping GCS observations at exact
computed values."""


# ---------------------------------------------------------------------------
# Braden score internals
# ---------------------------------------------------------------------------

BARTHEL_DEFAULT: int = 100
"""Fallback Barthel ADL score when the ``adl`` dict is None or
missing ``barthel_score``. 100 = fully independent — a safe default
that biases toward under-treatment risk (over-treating an actually-
independent patient is more visible than under-treating an actually-
dependent one)."""

BRADEN_MOISTURE_HIGH_THRESHOLD: float = 0.5
"""``volume_status`` cutoff above which Braden moisture subscale =
1 (constantly moist). Volume overload / edema / incontinence proxy.

Empirical tuning for the synthetic simulator: 0.5 flags the top
~15% of patients (severe volume overload) into the highest
moisture-risk band."""

BRADEN_MOISTURE_MID_THRESHOLD: float = 0.3
"""``volume_status`` cutoff above which Braden moisture subscale =
2 (very moist)."""

BRADEN_MOISTURE_LOW_THRESHOLD: float = 0.0
"""``volume_status`` cutoff above which Braden moisture subscale =
3 (occasionally moist). Zero or negative volume_status = subscale 4
(dry)."""

BRADEN_NUTRITION_JITTER_LOW: int = -1
"""Inclusive lower bound of Braden nutrition-subscale jitter — allows
the nutrition subscale to deviate ±1 from the activity subscale
(realistic patient variability)."""

BRADEN_NUTRITION_JITTER_HIGH: int = 1
"""Inclusive upper bound of Braden nutrition-subscale jitter."""
