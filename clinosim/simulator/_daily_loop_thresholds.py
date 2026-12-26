"""The treatment-escalation decision of the daily inpatient loop: the day and the inflammation level at which a
patient who is not improving is escalated.

The other values of the daily loop (laboratory draw times and frequencies, day jitter, diet cut-offs, airway hour)
are data in ``reference_data/daily_loop.yaml`` (``_parameters.load_daily_loop``).
"""

from __future__ import annotations

__all__ = [
    "TREATMENT_ESCALATION_DAY",
    "TREATMENT_ESCALATION_INFLAMMATION_MIN",
]

TREATMENT_ESCALATION_DAY: int = 3
"""Post-admission day on which the "not improving → escalate" gate
fires."""

TREATMENT_ESCALATION_INFLAMMATION_MIN: float = 0.3
"""``inflammation_level`` strictly above which day-3 treatment
escalation is triggered.

Empirical tuning for the synthetic simulator: PODs 3+ still-inflamed
patients (level > 0.3) plausibly failed first-line therapy and need
escalation (second-line antibiotics, escalated fluid resuscitation,
etc.)."""
