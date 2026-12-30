"""Oxygen device selection and saturation targets.

The device ladder, flow ranges and saturation targets are data in ``reference_data/oxygen_therapy.yaml``; this
module loads and checks that file. The two coefficients of the saturation response formula stay here.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml

__all__ = [
    "O2_COPD_SPO2_CAP",
    "O2_REFRACTORY_SHUNT_FACTOR",
    "O2_SPO2_CAP",
    "O2_SPO2_GAIN_PER_LPM",
    "O2_MODERATE_FLOW_LPM_MAX",
    "O2_MODERATE_FLOW_LPM_MIN",
    "O2_NASAL_CANNULA_FLOW_MAX_LPM",
    "O2_NON_REBREATHER_FLOW_MIN_LPM",
    "O2_SEVERE_FLOW_LPM_MAX",
    "O2_SEVERE_FLOW_LPM_MIN",
    "SPO2_TARGET_COPD",
]

_OXYGEN_YAML = Path(__file__).resolve().parent / "reference_data" / "oxygen_therapy.yaml"


class _Block(BaseModel):
    """No unknown key, no type coercion, read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _Band(_Block):
    """The flow range of one hypoxemia band."""

    flow_lpm: list[float] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def _ordered(self) -> _Band:
        if not 0 < self.flow_lpm[0] <= self.flow_lpm[1]:
            raise ValueError("oxygen_therapy.yaml: flow_lpm must be [low, high] with 0 < low <= high")
        return self


class _SevereBand(_Band):
    """Severe hypoxemia."""

    non_rebreather_from_lpm: float = Field(gt=0)


class _ModerateBand(_Band):
    """Moderate hypoxemia."""

    nasal_cannula_up_to_lpm: float = Field(gt=0)


class _OxygenTherapyFile(_Block):
    """Shape of ``oxygen_therapy.yaml``."""

    severe: _SevereBand
    moderate: _ModerateBand
    copd_start_below_spo2: float = Field(gt=0, le=100)
    spo2_cap: float = Field(gt=0, le=100)
    copd_spo2_cap: float = Field(gt=0, le=100)


@lru_cache(maxsize=1)
def _load_thresholds() -> _OxygenTherapyFile:
    """The checked content of ``oxygen_therapy.yaml``."""
    return _OxygenTherapyFile.model_validate(load_validated_yaml(_OXYGEN_YAML, _OxygenTherapyFile))


O2_SEVERE_FLOW_LPM_MIN: float = _load_thresholds().severe.flow_lpm[0]
O2_SEVERE_FLOW_LPM_MAX: float = _load_thresholds().severe.flow_lpm[1]
O2_NON_REBREATHER_FLOW_MIN_LPM: float = _load_thresholds().severe.non_rebreather_from_lpm
O2_MODERATE_FLOW_LPM_MIN: float = _load_thresholds().moderate.flow_lpm[0]
O2_MODERATE_FLOW_LPM_MAX: float = _load_thresholds().moderate.flow_lpm[1]
O2_NASAL_CANNULA_FLOW_MAX_LPM: float = _load_thresholds().moderate.nasal_cannula_up_to_lpm
SPO2_TARGET_COPD: float = _load_thresholds().copd_start_below_spo2
O2_SPO2_CAP: float = _load_thresholds().spo2_cap
O2_COPD_SPO2_CAP: float = _load_thresholds().copd_spo2_cap

O2_SPO2_GAIN_PER_LPM: float = 1.5
"""SpO2 rise (points) per L/min of supplemental oxygen in responsive
(V/Q-mismatch) hypoxemia: 2-5 L/min nasal cannula lifts 89% to ~92-96%,
6-10 L/min mask lifts 85% to ~94-98% (ward target 94-98%)."""

O2_REFRACTORY_SHUNT_FACTOR: float = 0.7
"""Fraction of the oxygen response lost at full ``oxygenation_impairment``
(shunt physiology: ARDS / severe pneumonia respond poorly to oxygen)."""
