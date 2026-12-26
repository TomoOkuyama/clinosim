"""The tunable values of surgery records, bedside procedures and post-operative rehabilitation.

The values are data in ``reference_data/procedure_parameters.yaml``; this module loads and checks that
file. The coefficients of the model formulas stay in ``_surgery_thresholds.py`` and
``_rehab_thresholds.py``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml

__all__ = [
    "load_procedure_parameters",
]

_PARAMETERS_YAML = Path(__file__).resolve().parent / "reference_data" / "procedure_parameters.yaml"


class _Block(BaseModel):
    """Common settings: no unknown key, no type coercion, read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _Spread(_Block):
    """Mean and standard deviation of a normal draw."""

    mean: int = Field(gt=0)
    sd: int = Field(ge=0)


class _AsaClass(_Block):
    """The ASA class ladder."""

    base: int = Field(ge=1, le=5)
    raised: int = Field(ge=1, le=5)
    highest: int = Field(ge=1, le=5)
    raised_at_conditions: int = Field(ge=0)
    raised_at_age_years: int = Field(ge=0)
    highest_at_conditions: int = Field(ge=0)
    highest_at_age_years: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> _AsaClass:
        if not self.base <= self.raised <= self.highest:
            raise ValueError("asa_class: base <= raised <= highest is required")
        return self


class _ComplicationProbability(_Block):
    """Chance of each intra-operative complication."""

    excessive_bleeding: float = Field(ge=0, le=1)
    anesthesia_hypotension: float = Field(ge=0, le=1)


class _Surgery(_Block):
    """The ``surgery`` block."""

    default_duration_minutes: _Spread
    minimum_duration_minutes: int = Field(gt=0)
    default_estimated_blood_loss_ml: _Spread
    minimum_estimated_blood_loss_ml: int = Field(ge=0)
    spinal_anesthesia_probability: float = Field(ge=0, le=1)
    asa_class: _AsaClass
    intraoperative_complication_probability: _ComplicationProbability


class _SeverityMultiplier(_Block):
    """Multiplier of a bedside procedure's probability, per admission severity."""

    severe: float = Field(ge=0)
    moderate: float = Field(ge=0)
    mild: float = Field(ge=0)


class _HoursAfterAdmission(_Block):
    """Timing of a bedside procedure."""

    minimum: float = Field(ge=0)
    mean: float = Field(gt=0)


class _BedsideDuration(_Spread):
    """Default duration of a bedside procedure."""

    minimum: int = Field(gt=0)


class _Bedside(_Block):
    """The ``bedside`` block."""

    severity_multiplier: _SeverityMultiplier
    hours_after_admission: _HoursAfterAdmission
    default_duration_minutes: _BedsideDuration


class _PhaseLastDay(_Block):
    """Last postoperative day of the early and the mid rehabilitation phase."""

    early: int = Field(ge=0)
    mid: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> _PhaseLastDay:
        if self.early >= self.mid:
            raise ValueError("phase_last_day: early < mid is required")
        return self


class _Rehabilitation(_Block):
    """The ``rehabilitation`` block."""

    start_postoperative_day: int = Field(ge=0)
    session_start_hour: int = Field(ge=0, le=23)
    skip_day_probability: float = Field(ge=0, le=1)
    phase_last_day: _PhaseLastDay
    refusal_probability: float = Field(ge=0, le=1)
    fair_participation_above_pain_score: int = Field(ge=0, le=10)
    improved_after_postoperative_day: int = Field(ge=0)


class _ProcedureParameters(_Block):
    """Shape of ``procedure_parameters.yaml``."""

    surgery: _Surgery
    bedside: _Bedside
    rehabilitation: _Rehabilitation


@lru_cache(maxsize=1)
def load_procedure_parameters() -> _ProcedureParameters:
    """The checked content of ``procedure_parameters.yaml``."""
    return _ProcedureParameters.model_validate(load_validated_yaml(_PARAMETERS_YAML, _ProcedureParameters))
