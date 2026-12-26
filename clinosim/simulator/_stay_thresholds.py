"""Coefficients and fallbacks of one inpatient stay that stay in Python: the effect of a transfusion on the
patient state, the hour range of an emergency admission and the fallback ward capacity.

Admission and discharge hours are data in ``reference_data/stay.yaml`` (``_parameters.load_stay_parameters``).
"""

from __future__ import annotations

__all__ = [
    "TRANSFUSION_ANEMIA_LIFT",
    "TRANSFUSION_VOLUME_LIFT",
    "EMERGENCY_ADMISSION_HOUR_MAX_EXCLUSIVE",
    "INPATIENT_WARD_CAPACITY_DEFAULT",
]

TRANSFUSION_ANEMIA_LIFT: float = 0.15
"""Fixed reduction in ``anemia_level`` applied when a blood-transfusion
bedside procedure fires.

Represents ~2 units of packed RBCs (each unit raises Hb ~1 g/dL; the
anemia_level scale is inverted, so ``-0.15`` corresponds roughly to
2 g/dL Hb rise on the observed CBC). Empirical tuning; the model
assumes 1-2 units per transfusion event without tracking exact unit
counts."""

TRANSFUSION_VOLUME_LIFT: float = 0.05
"""Fixed increase in ``volume_status`` applied post-transfusion.

Each RBC unit adds ~250 mL to circulating volume, so a 1-2 unit
transfusion nudges volume status modestly positive. Empirical tuning;
too large a value would trigger downstream heart-failure lifts
(``HF_SEVERE_THRESHOLD = 0.3``) inappropriately."""

EMERGENCY_ADMISSION_HOUR_MAX_EXCLUSIVE: int = 24
"""Exclusive upper bound of the emergency-admission hour draw
(``rng.choice(24)`` = uniform 0-23). Represents "any hour of day" —
emergency admissions can occur around the clock. Named explicitly so
the intent ("all 24 hours are eligible") is readable at the call
site."""

INPATIENT_WARD_CAPACITY_DEFAULT: int = 10
"""Fallback ward capacity used only for bed-number generation when
``hospital_ops.ward_capacity`` does not list the assigned ward. Does
not affect the actual bed allocation, only the printed bed number's
digit range. Matches the same fallback used in
:mod:`clinosim.simulator._unknown_condition_thresholds`."""
