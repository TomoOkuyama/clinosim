"""Coefficients of the physiological impact of an operation: the intra-operative bleeding multiplier and the
changes of the patient state after surgery.

The tunable values of a surgery record (default duration and blood loss, anesthesia, ASA class, complication
rates) are data in ``reference_data/procedure_parameters.yaml`` (Issue #5186). The hip-fracture procedure split
is ``procedure.alternatives`` of ``disease/reference_data/hip_fracture.yaml`` (Issue #4501).
"""

from __future__ import annotations

__all__ = [
    "EBL_ANEMIA_LIFT_DIVISOR",
    "EBL_ANEMIA_LIFT_THRESHOLD_ML",
    "EBL_MAJOR_BLEED_PERFUSION_PENALTY",
    "EBL_MAJOR_BLEED_THRESHOLD_ML",
    "INTRAOP_EBL_BLEEDING_MULTIPLIER",
    "SURGERY_INFLAMMATION_LIFT",
    "SURGERY_VOLUME_LIFT",
]


INTRAOP_EBL_BLEEDING_MULTIPLIER: int = 2
"""EBL multiplier applied when the excessive-bleeding complication
fires. Doubles the sampled EBL to reflect the extra intraop blood
loss beyond the base distribution."""


EBL_ANEMIA_LIFT_THRESHOLD_ML: int = 200
"""EBL (mL) threshold at or above which the anemia-level lift fires.
Below 200 mL of loss the CBC drop is negligible and the lift is
skipped."""

EBL_ANEMIA_LIFT_DIVISOR: int = 5000
"""Divisor applied to EBL to compute the anemia-level lift delta.
``anemia_level += ebl / EBL_ANEMIA_LIFT_DIVISOR`` — 500 mL loss
produces ~0.1 anemia_level increase, matching the ~1 g/dL Hb drop
per 500 mL blood loss (250-mL RBC content per unit convention)."""

EBL_MAJOR_BLEED_THRESHOLD_ML: int = 800
"""EBL (mL) threshold at or above which the perfusion-status penalty
fires. 800 mL corresponds to ~15 % of the average adult blood
volume, which is the class-II hemorrhage threshold in ATLS
classification."""

EBL_MAJOR_BLEED_PERFUSION_PENALTY: float = -0.10
"""Perfusion-status delta applied when EBL exceeds
:data:`EBL_MAJOR_BLEED_THRESHOLD_ML`. -0.10 reflects the small but
measurable drop in tissue perfusion post major intraop blood loss."""

SURGERY_VOLUME_LIFT: float = 0.10
"""Fixed volume_status delta applied post-surgery to reflect the
intraop IV-fluid administration (crystalloid + blood-product
replacement). Applied to every surgery regardless of EBL."""

SURGERY_INFLAMMATION_LIFT: float = 0.10
"""Fixed inflammation_level delta applied post-surgery to reflect
the acute inflammatory response to tissue trauma. Applied to every
surgery regardless of EBL / duration."""
