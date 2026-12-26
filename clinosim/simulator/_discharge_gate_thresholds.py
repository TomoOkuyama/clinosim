"""Coefficients of the discharge gate and of the readmission and mortality calculations that stay in Python: the
severity lift of a readmission, the low-perfusion mortality factor, the arithmetic of a mean arterial pressure and
the fallbacks of missing values.

The release limits, readmission and mortality rates, multipliers, age tiers and day weights are data in
``reference_data/discharge_gate.yaml`` (``_parameters.load_discharge_gate``).
"""

from __future__ import annotations

__all__ = [
    "READMISSION_ORIGINAL_SEVERITY_FALLBACK",
    "READMISSION_SEVERITY_LIFT_MIN",
    "READMISSION_SEVERITY_LIFT_MAX",
    "MAP_PULSE_PRESSURE_FRACTION",
    "MORTALITY_DEFAULT_AGE",
    "MORTALITY_LOW_PERFUSION_THRESHOLD",
    "MORTALITY_LOW_PERFUSION_MULTIPLIER",
    "MORTALITY_DAILY_RATE_FALLBACK",
]

READMISSION_ORIGINAL_SEVERITY_FALLBACK: float = 0.5
"""Fallback severity used for the readmission event when the original
encounter has no recorded ``physiological_states``.

Empirical tuning for the synthetic simulator: 0.5 is the mid-point of
the [0, 1] severity scale — a moderate baseline that avoids either
extreme when the source data is missing."""

READMISSION_SEVERITY_LIFT_MIN: float = 0.05
"""Minimum incremental severity (inclusive lower bound of ``rng.uniform``)
added to the original inflammation level when constructing the
readmission event."""

READMISSION_SEVERITY_LIFT_MAX: float = 0.15
"""Maximum incremental severity (exclusive upper bound of ``rng.uniform``)
added to the original inflammation level when constructing the
readmission event.

Empirical tuning for the synthetic simulator: a readmission is
typically a modest escalation from the discharge baseline (patients
return with worsening but not catastrophic symptoms). The 0.05-0.15
range plus a 1.0 ceiling captures this trajectory."""

MAP_PULSE_PRESSURE_FRACTION: float = 1 / 3
"""Fraction of the pulse pressure (systolic minus diastolic) added to the
diastolic pressure to estimate the mean arterial pressure from a cuff reading
(MAP = DBP + (SBP - DBP) / 3), the standard bedside formula. Used by the
vasopressor weaning rule (``vasoactive_support.py``, Issue #3270), whose
target is a MAP."""

MORTALITY_DEFAULT_AGE: int = 70
"""Fallback age used when ``patient`` has no ``age`` attribute.

70 is a reasonable inpatient-cohort default that keeps the age
multiplier at ~1.0 for missing-data cases."""

MORTALITY_LOW_PERFUSION_THRESHOLD: float = 0.3
"""``perfusion_status`` strictly below which the low-perfusion
mortality multiplier fires (YAML-benchmark path only)."""

MORTALITY_LOW_PERFUSION_MULTIPLIER: float = 1.3
"""Individual-modifier multiplier applied when perfusion drops below
the low-perfusion threshold.

Empirical tuning for the synthetic simulator: +30% mortality risk
matches the well-documented hemodynamic-instability mortality
association."""

MORTALITY_DAILY_RATE_FALLBACK: float = 0.0001
"""Fallback daily mortality rate applied to unrecognized severities
(also serves as the mild-severity rate).

Very low: mild admissions typically survive without incident."""
