"""Assigns chronic kidney disease (N18) to residents under 60. It sets which young adults carry the
diagnosis in the generated population.

Before this rule the US population had no chronic kidney disease prevalence below age 60 (Issue
#2023).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from clinosim.locale.loaders.clinical import load_ckd_under60_prevalence

_CODE = "N18"


def assign_ckd_under60(person: Any, country: str, rng: np.random.Generator) -> bool:
    """Append ``N18`` when the person's age band and a draw from ``rng`` select it."""
    if any(str(getattr(c, "code", c)).startswith(_CODE) for c in person.chronic_conditions):
        return False
    for band in load_ckd_under60_prevalence(country):
        if int(band["min_age"]) <= person.age <= int(band["max_age"]):
            if rng.random() < float(band["prevalence"]):
                person.chronic_conditions.append(_CODE)
                return True
            return False
    return False
