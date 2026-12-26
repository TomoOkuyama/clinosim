"""The bedside-procedure fallback that stays in Python.

The tunable values of bedside procedures (severity multipliers, timing after admission, default duration) are
data in ``reference_data/procedure_parameters.yaml`` (Issue #5186).
"""

from __future__ import annotations

__all__ = [
    "BEDSIDE_SEVERITY_MULTIPLIER_FALLBACK",
]

BEDSIDE_SEVERITY_MULTIPLIER_FALLBACK: float = 1.0
"""Multiplier used when the admission severity string is neither
``severe`` / ``moderate`` / ``mild``.

Falls back to the moderate multiplier (1.0) so an unrecognized severity
label produces a plausible default rather than dropping the procedure
entirely."""
