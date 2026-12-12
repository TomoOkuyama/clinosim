"""Calculates the absolute neutrophil count of a blood count as the white-cell count times a
neutrophil share that rises with inflammation. It draws nothing and sets the neutrophil counts of
the generated labs.

The absolute neutrophil count of a blood count (Issue #4688).

``reference_data/neutrophil_fraction.yaml`` gives the share of the white-cell
count that is neutrophils and how it rises with inflammation; the count is the
white-cell count times that share. Draws nothing.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml

__all__ = ["neutrophil_fraction"]


class _NeutrophilFraction(BaseModel):
    """Shape of ``reference_data/neutrophil_fraction.yaml`` (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    baseline: float = Field(gt=0, lt=1)
    inflammation_slope: float = Field(ge=0, le=1)
    maximum: float = Field(gt=0, le=1)


@cache
def _rules() -> _NeutrophilFraction:
    path = Path(__file__).resolve().parent / "reference_data" / "neutrophil_fraction.yaml"
    return _NeutrophilFraction.model_validate(load_data_yaml(path) or {})


def neutrophil_fraction(inflammation: float) -> float:
    """The share of the white cells that are neutrophils at ``inflammation``
    (0 to 1): the baseline plus the slope times the inflammation, at most the
    maximum."""
    rules = _rules()
    return min(rules.maximum, rules.baseline + rules.inflammation_slope * max(0.0, inflammation))
