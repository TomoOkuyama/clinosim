"""Marrow suppression of a cytotoxic chemotherapy cycle: a regimen's profile gives the depth of
suppression on each cycle day and the spread of a patient's sensitivity, and this module turns two
standard-normal scores, the cycle day and the days a dose was delayed into the factors the blood
counts are multiplied by. It draws nothing and sets neutrophil and platelet counts of chemotherapy
patients.

Marrow suppression of a cytotoxic chemotherapy cycle (Issue #4687).

A regimen's profile (``reference_data/chemo_myelosuppression.yaml``) gives the
depth of the suppression on each cycle day and the distribution of a patient's
sensitivity of the neutrophils and the platelets. A patient's sensitivity is
fixed by two standard-normal scores the caller draws once per course; this
module turns the scores, the cycle day and the days a delayed dose waited into
the factors the blood count is multiplied by. It draws nothing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml

__all__ = ["MarrowSuppression", "marrow_profile_known", "marrow_suppression"]

_DAYS_PER_WEEK = 7


@dataclass(frozen=True)
class MarrowSuppression:
    """The factors a visit's counts are multiplied by: ``neutrophil`` and ``platelet`` (at most 1)
    and ``non_neutrophil_exponent``, the power of the neutrophil factor the other white cells fall
    by."""

    neutrophil: float
    platelet: float
    non_neutrophil_exponent: float


class _Sensitivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mu: float
    sigma: float = Field(gt=0)


class _Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depth_by_day: dict[int, float]
    first_cycle_day1_depth: float = Field(ge=0, le=1)
    recovery_per_week: float = Field(gt=0, le=1)
    neutrophil: _Sensitivity
    platelet: _Sensitivity
    non_neutrophil_exponent: float = Field(ge=0, le=1)


class _Myelosuppression(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    profiles: dict[str, _Profile]


@cache
def _profiles() -> dict[str, _Profile]:
    path = Path(__file__).resolve().parent / "reference_data" / "chemo_myelosuppression.yaml"
    return _Myelosuppression.model_validate(load_data_yaml(path) or {}).profiles


def marrow_profile_known(profile: str) -> bool:
    """Whether ``profile`` is a profile of ``chemo_myelosuppression.yaml``."""
    return profile in _profiles()


def _depth(profile: _Profile, cycle: int, day: int, waited_days: int) -> float:
    """The suppression depth on ``day`` of ``cycle``: the profile's depth of the day (the day
    before the first dose of the course has none), halved per week a delayed dose has waited."""
    if cycle <= 1 and day == 1:
        depth = profile.first_cycle_day1_depth
    else:
        days = sorted(profile.depth_by_day)
        # The latest profile day not after ``day`` (a day the profile does not list takes the
        # depth of the day before it).
        depth = profile.depth_by_day[max((d for d in days if d <= day), default=days[0])]
    return depth * profile.recovery_per_week ** (max(0, waited_days) / _DAYS_PER_WEEK)


def marrow_suppression(
    profile: str, cycle: int, day: int, scores: tuple[float, float], waited_days: int = 0
) -> MarrowSuppression:
    """The suppression of ``profile`` on ``day`` of ``cycle`` for a patient whose neutrophil and
    platelet sensitivity scores (standard normal) are ``scores``; ``waited_days`` is how long a
    delayed Day 1 has waited. The factor of a count is ``exp(-sensitivity * depth)``, the
    sensitivity ``exp(mu + sigma * score)``."""
    p = _profiles()[profile]
    depth = _depth(p, cycle, day, waited_days)
    neutrophil = math.exp(-math.exp(p.neutrophil.mu + p.neutrophil.sigma * scores[0]) * depth)
    platelet = math.exp(-math.exp(p.platelet.mu + p.platelet.sigma * scores[1]) * depth)
    return MarrowSuppression(neutrophil, platelet, p.non_neutrophil_exponent)
