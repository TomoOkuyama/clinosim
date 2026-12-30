"""The tunable values of the inpatient, emergency and outpatient simulators.

The values are data in ``reference_data/``; this module loads and checks those files. The coefficients and
cut-points of the model formulas stay in the ``_<topic>_thresholds.py`` modules.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml

__all__ = [
    "load_daily_loop",
    "load_discharge_gate",
    "load_ed_workflow",
    "load_outpatient_visit",
    "load_stay_parameters",
    "load_vitals_schedule",
]

_DIR = Path(__file__).resolve().parent / "reference_data"
_VITALS_YAML = _DIR / "vitals_schedule.yaml"
_DISCHARGE_YAML = _DIR / "discharge_gate.yaml"
_DAILY_LOOP_YAML = _DIR / "daily_loop.yaml"
_STAY_YAML = _DIR / "stay.yaml"
_ED_YAML = _DIR / "ed_workflow.yaml"
_OUTPATIENT_YAML = _DIR / "outpatient_visit.yaml"


_HourOfDay = Annotated[int, Field(ge=0, le=23)]


class _ParameterBlock(BaseModel):
    """Common settings: no unknown key, no type coercion, read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _Days(_ParameterBlock):
    """Days of the stay that change the charting routine."""

    max_critical_day: int = Field(ge=0)
    max_early_day: int = Field(ge=0)
    late_stable_min_day: int = Field(ge=0)


class _HourGrid(_ParameterBlock):
    """Hours of the day from ``start`` up to, not including, ``end_exclusive``."""

    start: int = Field(ge=0, le=23)
    end_exclusive: int = Field(ge=1, le=24)
    step: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> _HourGrid:
        if self.start >= self.end_exclusive:
            raise ValueError("start < end_exclusive is required")
        return self


class _ChartingHours(_ParameterBlock):
    """Hours of the full vital-sign sets, per routine."""

    critical: _HourGrid
    unstable: list[_HourOfDay] = Field(min_length=1)
    early_stable: list[_HourOfDay] = Field(min_length=1)
    late_stable: list[_HourOfDay] = Field(min_length=1)
    default: list[_HourOfDay] = Field(min_length=1)


class _NursingNote(_ParameterBlock):
    """Triggers of nursing notes."""

    spo2_low_below: float = Field(ge=0, le=100)
    improving_min_day: int = Field(ge=0)


class _VitalsSchedule(_ParameterBlock):
    """Shape of ``vitals_schedule.yaml``."""

    days: _Days
    charting_hours: _ChartingHours
    monitoring_hours: _HourGrid
    nursing_note: _NursingNote


class _DischargeLimits(_ParameterBlock):
    """Safety limits of going home."""

    inflammation_unsafe_at: float = Field(ge=0)
    anemia_below: float = Field(ge=0)
    sympathetic_below: float = Field(ge=0)
    max_oxygenation_excess: float = Field(ge=0)
    consciousness_excess_below: float = Field(ge=0)
    min_perfusion_safe: float = Field(ge=0)


class _Hypoperfusion(_ParameterBlock):
    """What shows hypoperfusion in a record."""

    systolic_bp_below: int = Field(gt=0)
    lactate_above: float = Field(gt=0)
    lactate_lab: str
    window_hours: int = Field(gt=0)


class _AboveMultiplier(_ParameterBlock):
    """A multiplier that applies above a value."""

    above: float = Field(ge=0)
    multiplier: float = Field(ge=0)


class _AgeMultiplier(_ParameterBlock):
    """A multiplier that applies from an age."""

    from_years: int = Field(ge=0)
    multiplier: float = Field(ge=0)


class _DaysAfterDischarge(_ParameterBlock):
    """Range of the day of a readmission."""

    min: int = Field(ge=0)
    max_exclusive: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> _DaysAfterDischarge:
        if self.min >= self.max_exclusive:
            raise ValueError("days_after_discharge: min < max_exclusive is required")
        return self


class _Readmission(_ParameterBlock):
    """The ``readmission`` block."""

    base_rate_default: float = Field(ge=0, le=1)
    final_inflammation: _AboveMultiplier
    oldest_age: _AgeMultiplier
    older_age: _AgeMultiplier
    per_chronic_condition: float = Field(ge=0)
    missed_diagnosis_multiplier: float = Field(ge=0)
    rate_cap_multiplier: float = Field(ge=0)
    days_after_discharge: _DaysAfterDischarge

    @model_validator(mode="after")
    def _ordered(self) -> _Readmission:
        if self.older_age.from_years > self.oldest_age.from_years:
            raise ValueError("readmission: older_age must not be above oldest_age")
        return self


class _EarlyDays(_ParameterBlock):
    """The days of the early weight."""

    first_day: int = Field(ge=0)
    last_day: int = Field(ge=0)
    weight: float = Field(ge=0)


class _LateDays(_ParameterBlock):
    """The days of the late weight."""

    after_day: int = Field(ge=0)
    weight: float = Field(ge=0)


class _DayWeight(_ParameterBlock):
    """Weight of each day of a stay in the death risk."""

    early: _EarlyDays
    late: _LateDays
    middle: float = Field(ge=0)


class _ConsciousnessMultiplier(_ParameterBlock):
    """Death-risk multipliers of impaired consciousness."""

    coma: float = Field(ge=0)
    stupor: float = Field(ge=0)


class _OxygenationMultiplier(_ParameterBlock):
    """Death-risk multipliers of a shortage of oxygen."""

    severe_hypoxemia: float = Field(ge=0)
    hypoxemia: float = Field(ge=0)


class _DailyRate(_ParameterBlock):
    """Daily death risk of a disease without its own rate."""

    severe: float = Field(ge=0, le=1)
    moderate: float = Field(ge=0, le=1)


class _Mortality(_ParameterBlock):
    """The ``mortality`` block."""

    day_weight: _DayWeight
    consciousness_multiplier: _ConsciousnessMultiplier
    oxygenation_multiplier: _OxygenationMultiplier
    disease_rate_oldest_multiplier: float = Field(ge=0)
    disease_rate_multiplier_cap: float = Field(gt=0)
    daily_rate: _DailyRate
    oldest_age: _AgeMultiplier
    old_age: _AgeMultiplier

    @model_validator(mode="after")
    def _ordered(self) -> _Mortality:
        if self.old_age.from_years > self.oldest_age.from_years:
            raise ValueError("mortality: old_age must not be above oldest_age")
        return self


class _DischargeGate(_ParameterBlock):
    """Shape of ``discharge_gate.yaml``."""

    discharge: _DischargeLimits
    hypoperfusion: _Hypoperfusion
    readmission: _Readmission
    mortality: _Mortality


class _MinuteRange(_ParameterBlock):
    """A random minute in ``[minute_start, minute_end_exclusive)`` of an hour."""

    hour: int = Field(ge=0, le=23)
    minute_start: int = Field(ge=0, le=59)
    minute_end_exclusive: int = Field(ge=1, le=60)

    @model_validator(mode="after")
    def _ordered(self) -> _MinuteRange:
        if self.minute_start >= self.minute_end_exclusive:
            raise ValueError("minute_start < minute_end_exclusive is required")
        return self


class _EarlyDraw(_MinuteRange):
    """The draw before the round."""

    probability: float = Field(ge=0, le=1)


class _MorningDraw(_MinuteRange):
    """The morning laboratory draw."""

    early: _EarlyDraw


class _SeverityFrequency(_ParameterBlock):
    """Frequency multiplier per admission severity."""

    severe: float = Field(ge=0)
    moderate: float = Field(ge=0)
    mild: float = Field(ge=0)
    other: float = Field(ge=0)


class _NearDischarge(_ParameterBlock):
    """Fewer tests close to discharge."""

    days_before_target: int = Field(ge=0)
    inflammation_below: float = Field(ge=0)
    multiplier: float = Field(ge=0)


class _LateStay(_ParameterBlock):
    """Fewer tests late in a stable stay."""

    min_day: int = Field(ge=0)
    inflammation_below: float = Field(ge=0)
    multiplier: float = Field(ge=0)


class _LabFrequency(_ParameterBlock):
    """The ``lab_frequency`` block."""

    severity: _SeverityFrequency
    near_discharge: _NearDischarge
    weekend_multiplier: float = Field(ge=0)
    late_stay: _LateStay


class _Diet(_ParameterBlock):
    """Which stays start nil by mouth, and the inflammation cut-offs of the diet orders."""

    # Disease ids whose stay starts nil by mouth (Issue #5345).
    nil_by_mouth_on_admission: list[str]
    # A stay operated on within this many days of admission starts nil by mouth too.
    operation_within_days: int = Field(ge=0)
    clear_liquid_above: float = Field(ge=0)
    soft_above: float = Field(ge=0)


class _DailyLoop(_ParameterBlock):
    """Shape of ``daily_loop.yaml``."""

    morning_lab_draw: _MorningDraw
    lab_frequency: _LabFrequency
    archetype_day_shift_probability: float = Field(ge=0, le=1)
    diet: _Diet
    airway_escalation_hour: int = Field(ge=0, le=23)


class _ElectiveAdmission(_ParameterBlock):
    """Hours of a planned surgical admission and their weights."""

    hours: list[_HourOfDay] = Field(min_length=1)
    weights: list[Annotated[float, Field(ge=0)]] = Field(min_length=1)

    @model_validator(mode="after")
    def _matched(self) -> _ElectiveAdmission:
        if len(self.hours) != len(self.weights) or not math.isclose(sum(self.weights), 1.0):
            raise ValueError("elective_surgery_admission: one weight per hour, weights add up to 1")
        return self


class _ClampedHour(_ParameterBlock):
    """An hour drawn from a normal distribution and kept inside ``min`` and ``max``."""

    mean: float = Field(ge=0, le=23)
    sd: float = Field(ge=0)
    min: int = Field(ge=0, le=23)
    max: int = Field(ge=0, le=23)

    @model_validator(mode="after")
    def _ordered(self) -> _ClampedHour:
        if self.min > self.max:
            raise ValueError("min <= max is required")
        return self


class _StayFile(_ParameterBlock):
    """Shape of ``stay.yaml``."""

    elective_surgery_admission: _ElectiveAdmission
    emergency_admission_severity_above: float = Field(ge=0, le=1)
    urgent_admission_hour: _ClampedHour
    planned_discharge_hour: _ClampedHour


class _PanelTest(_ParameterBlock):
    """One test of the default panel and its chance of being drawn."""

    test: str
    probability: float = Field(ge=0, le=1)


class _DefaultWorkup(_ParameterBlock):
    """Work-up of a visit whose scenario names none."""

    probability: float = Field(ge=0, le=1)
    panel: list[_PanelTest] = Field(min_length=1)


class _Spread(_ParameterBlock):
    """Mean and standard deviation of a normal draw, in minutes."""

    mean: float = Field(ge=0)
    sd: float = Field(ge=0)


class _EdLab(_ParameterBlock):
    """Laboratory timing in the emergency department."""

    order_offset_minutes: _Spread
    result_offset_minutes: _Spread
    minimum_turnaround_minutes: int = Field(ge=0)
    serial_interval_hours: float = Field(gt=0)
    repeat_on_raised: list[str]


class _EdImaging(_ParameterBlock):
    """Imaging timing in the emergency department."""

    order_offset_minutes: _Spread
    read_minutes: int = Field(ge=0)


class _EdProcedures(_ParameterBlock):
    """Procedures with their own time of start."""

    on_arrival: list[str]
    after_imaging: list[str]


class _Reassessment(_ParameterBlock):
    """Check before release and extra observation."""

    minutes_before_departure: int = Field(ge=0)
    observation_extension_hours: float = Field(ge=0)
    max_extensions: int = Field(ge=0)


class _Release(_ParameterBlock):
    """Release criteria."""

    min_spo2: float = Field(ge=0, le=100)
    spo2_min_copd: float = Field(ge=0, le=100)
    min_sbp: int = Field(gt=0)
    max_pain: int = Field(ge=0, le=10)


class _EdWorkflow(_ParameterBlock):
    """Shape of ``ed_workflow.yaml``."""

    default_workup: _DefaultWorkup
    lab: _EdLab
    medication_delay_minutes: int = Field(ge=0)
    imaging: _EdImaging
    treatment_order_offset_minutes: _Spread
    procedures: _EdProcedures
    reassessment: _Reassessment
    release: _Release


class _OutpatientVisit(_ParameterBlock):
    """Shape of ``outpatient_visit.yaml``."""

    vital_signs_offset_minutes: int = Field(ge=0)
    lab_order_offset_minutes: int = Field(ge=0)
    lab_result_offset_hours: int = Field(ge=0)
    prescription_duration_days: int = Field(gt=0)
    procedure_default_minutes: int = Field(gt=0)


@lru_cache(maxsize=1)
def load_vitals_schedule() -> _VitalsSchedule:
    """The checked content of ``vitals_schedule.yaml``."""
    return _VitalsSchedule.model_validate(load_validated_yaml(_VITALS_YAML, _VitalsSchedule))


@lru_cache(maxsize=1)
def load_discharge_gate() -> _DischargeGate:
    """The checked content of ``discharge_gate.yaml``."""
    return _DischargeGate.model_validate(load_validated_yaml(_DISCHARGE_YAML, _DischargeGate))


@lru_cache(maxsize=1)
def load_daily_loop() -> _DailyLoop:
    """The checked content of ``daily_loop.yaml``."""
    return _DailyLoop.model_validate(load_validated_yaml(_DAILY_LOOP_YAML, _DailyLoop))


@lru_cache(maxsize=1)
def load_stay_parameters() -> _StayFile:
    """The checked content of ``stay.yaml``."""
    return _StayFile.model_validate(load_validated_yaml(_STAY_YAML, _StayFile))


@lru_cache(maxsize=1)
def load_ed_workflow() -> _EdWorkflow:
    """The checked content of ``ed_workflow.yaml``."""
    return _EdWorkflow.model_validate(load_validated_yaml(_ED_YAML, _EdWorkflow))


@lru_cache(maxsize=1)
def load_outpatient_visit() -> _OutpatientVisit:
    """The checked content of ``outpatient_visit.yaml``."""
    return _OutpatientVisit.model_validate(load_validated_yaml(_OUTPATIENT_YAML, _OutpatientVisit))
