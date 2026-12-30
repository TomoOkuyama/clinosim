"""Rounds a child's dose computed from the body weight to a dose that can be
measured: the nearest step of its band in ``reference_data/dose_rounding.yaml``. It sets the mg
amounts of weight-based orders and draws no random number.

See Issue #5344.
"""

from __future__ import annotations

import math
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.datafiles import load_validated_yaml

__all__ = ["DoseRoundingFile", "rounded_mg"]

_REF = Path(__file__).resolve().parent / "reference_data" / "dose_rounding.yaml"


class _RoundingStep(BaseModel):
    """Doses below ``below_mg`` are rounded to the nearest ``step_mg``."""

    model_config = ConfigDict(extra="forbid")
    below_mg: float | None = Field(default=None, gt=0)  # None: every larger dose
    step_mg: float = Field(gt=0)


class DoseRoundingFile(BaseModel):
    """Shape of ``dose_rounding.yaml``."""

    model_config = ConfigDict(extra="forbid")
    rounding_steps: list[_RoundingStep] = Field(min_length=1)

    @field_validator("rounding_steps")
    @classmethod
    def _ascending(cls, steps: list[_RoundingStep]) -> list[_RoundingStep]:
        tops = [s.below_mg for s in steps[:-1] if s.below_mg is not None]
        if steps[-1].below_mg is not None or len(tops) != len(steps) - 1 or tops != sorted(set(tops)):
            raise ValueError("rounding_steps: ascending below_mg, and the last band has none")
        return steps


@cache
def _steps() -> list[dict[str, Any]]:
    return list(load_validated_yaml(_REF, DoseRoundingFile)["rounding_steps"])


def rounded_mg(mg: float, cap: float | None = None) -> float:
    """``mg`` rounded to the nearest step of its band, and ``cap`` itself when the step would
    carry it above ``cap`` (the drug's maximum, the written adult dose)."""
    step = next(float(b["step_mg"]) for b in _steps() if b.get("below_mg") is None or mg < float(b["below_mg"]))
    rounded = round(math.floor(mg / step + 0.5) * step, 2)
    if cap is not None and rounded > cap:
        rounded = round(cap, 2)
    return rounded
