"""Offsets that decide how long after admission, or after a per-day anchor, an order is placed: labs
are bundled at admission, medications take longer because of pharmacy verification, supportive
orders come later. They set the order times in the generated data.

Companion to :mod:`clinosim.modules.order._lab_result_timing` and
:mod:`clinosim.modules.order._imaging_result_timing` — those files
model how long AFTER an order is placed the RESULT is available.
This file models how long AFTER admission (or a per-day anchor) the
ORDER itself is placed.

The two axes are orthogonal: placement timing captures physician
workflow (labs bundle at admission, meds take longer to order because
of pharmacy verification, supportive orders come in later), while
result timing captures the laboratory / imaging turnaround. Both
apply on every emitted Order but are drawn from independent RNG
calls.

The means and standard deviations are modelling choices of this simulator
(minutes), not measurements from a real hospital or from a comparison
cohort: they are set so that the order times look like a plausible hospital
workflow (labs first, medications after pharmacy verification) without
letting the tail cross day boundaries.

See Issue #637.
"""

from __future__ import annotations

__all__ = [
    "ADMISSION_IMAGING_PLACEMENT_MEAN_MINUTES",
    "ADMISSION_IMAGING_PLACEMENT_STD_MINUTES",
    "ADMISSION_LAB_PLACEMENT_MEAN_MINUTES",
    "ADMISSION_LAB_PLACEMENT_STD_MINUTES",
    "ADMISSION_MED_PLACEMENT_MEAN_MINUTES",
    "ADMISSION_MED_PLACEMENT_STD_MINUTES",
    "ADMISSION_SUPPORTIVE_PLACEMENT_MEAN_MINUTES",
    "ADMISSION_SUPPORTIVE_PLACEMENT_STD_MINUTES",
    "DAILY_IMAGING_PLACEMENT_MEAN_MINUTES",
    "DAILY_IMAGING_PLACEMENT_STD_MINUTES",
]


# ---------------------------------------------------------------------------
# Daily imaging orders — per-day placement offset from day-start anchor
# ---------------------------------------------------------------------------

DAILY_IMAGING_PLACEMENT_MEAN_MINUTES: float = 15
"""Mean minute-offset from the day-start anchor at which a daily
imaging order is placed. 15 min into the day matches typical
morning rounds.

Empirical tuning for the synthetic simulator."""

DAILY_IMAGING_PLACEMENT_STD_MINUTES: float = 5
"""Standard deviation of the daily imaging placement offset. 5 min σ
keeps the vast majority of placements within a plausible rounding
window."""


# ---------------------------------------------------------------------------
# Admission-workup orders — offset from admission_datetime
# ---------------------------------------------------------------------------

ADMISSION_LAB_PLACEMENT_MEAN_MINUTES: float = 5
"""Mean minute-offset from admission_datetime at which admission-workup
lab orders (both panels and stand-alone) are placed. 5 min reflects
the "labs go first" clinical priority — CBC / BMP / lactate are
ordered immediately after the H&P is dictated."""

ADMISSION_LAB_PLACEMENT_STD_MINUTES: float = 3
"""Standard deviation of the admission lab placement offset."""

ADMISSION_MED_PLACEMENT_MEAN_MINUTES: float = 30
"""Mean minute-offset from admission_datetime at which first-line
medication orders are placed. 30 min reflects the workflow gap:
labs first, then medications after the physician confirms allergies
+ selects the specific agent based on the initial assessment."""

ADMISSION_MED_PLACEMENT_STD_MINUTES: float = 10
"""Standard deviation of the admission medication placement offset —
higher than the lab σ because medication order composition is more
variable (dose adjustments, allergy checks, agent selection)."""

ADMISSION_SUPPORTIVE_PLACEMENT_MEAN_MINUTES: float = 45
"""Mean minute-offset from admission_datetime at which supportive-care
orders (IV fluids, DVT prophylaxis, diet, activity) are placed.
45 min reflects the "third wave" of admission orders — after labs
and first-line meds, the intern rounds back through the supportive
bundle."""

ADMISSION_SUPPORTIVE_PLACEMENT_STD_MINUTES: float = 15
"""Standard deviation of the admission supportive-order placement
offset — the largest σ because supportive orders are the most
variable in composition (some patients get 3 supportive orders,
others get 8)."""

ADMISSION_IMAGING_PLACEMENT_MEAN_MINUTES: float = 20
"""Mean minute-offset from admission_datetime at which admission imaging
orders (CXR, EKG-adjacent studies) are placed. 20 min sits between
labs and first-line meds — imaging is typically ordered during the
initial physical exam."""

ADMISSION_IMAGING_PLACEMENT_STD_MINUTES: float = 8
"""Standard deviation of the admission imaging placement offset."""
