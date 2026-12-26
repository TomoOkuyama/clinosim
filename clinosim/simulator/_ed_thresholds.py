"""The effect of one round of emergency-department treatment on the patient state.

The timings, test panel, procedure lists and release criteria of the emergency department are data in
``reference_data/ed_workflow.yaml`` (``_parameters.load_ed_workflow``).
"""

from __future__ import annotations

__all__ = [
    "ED_TREATMENT_RESPONSE_FACTOR",
]

ED_TREATMENT_RESPONSE_FACTOR: float = 0.5
"""Fraction of each symptom axis (pain, oxygenation, sympathetic,
consciousness) and of a volume deficit left after one round of ED treatment
(analgesia, bronchodilators / oxygen, benzodiazepines, IV fluids)."""
