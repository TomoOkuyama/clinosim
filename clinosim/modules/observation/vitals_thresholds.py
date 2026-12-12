"""Nursing vital-sign thresholds for the febrile recheck cadence: a temperature at or above 38.5
degrees Celsius triggers provider notification and a short-interval recheck. Fever itself is
defined in the clinical findings table. They set the vital-sign recheck pattern of generated stays.

Nursing vital-sign thresholds — febrile recheck cadence (Issue #561).

Fever itself (38.0 °C, at or above which the nursing note surfaces as
"febrile") is the ``fever`` finding of ``reference_data/clinical_findings.yaml``
(``observation.findings``, Issue #4502).

Clinical citations:

- ``HIGH_FEVER_RECHECK_C`` (38.5 °C) — commonly used cutoff for provider
  notification and short-interval recheck (JCS / AHA analgesic and antipyretic
  protocol). At or above, nursing protocol pulls a recheck vitals reading
  within :data:`FEBRILE_RECHECK_WINDOW_MIN` minutes with probability
  :data:`FEBRILE_RECHECK_PROB` (models real-world documentation gaps —
  every-time recheck would over-state adherence).

All values would otherwise be bare literals inside
``clinosim/simulator/vitals_pipeline.py``; extracted here so a clinician review
can adjust the cutoffs in one place with a code-level citation.
"""

from __future__ import annotations

__all__ = [
    "FEBRILE_RECHECK_PROB",
    "FEBRILE_RECHECK_WINDOW_MIN",
    "HIGH_FEVER_RECHECK_C",
]

HIGH_FEVER_RECHECK_C: float = 38.5
"""High-fever cutoff (°C) — triggers short-interval recheck at
:data:`FEBRILE_RECHECK_PROB` probability."""

FEBRILE_RECHECK_PROB: float = 0.7
"""Probability that a febrile recheck actually happens (models documentation
gap — 30% of high-fever patients do NOT get a recorded recheck in the
30–60-min window)."""

FEBRILE_RECHECK_WINDOW_MIN: tuple[int, int] = (30, 60)
"""Recheck window (min, max) in minutes when a recheck DOES fire — matches
standard nursing protocol for post-antipyretic monitoring."""
