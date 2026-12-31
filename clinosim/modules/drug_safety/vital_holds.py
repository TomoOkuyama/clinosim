"""Holds scheduled inpatient doses on vital signs: a dose is held when a vital-sign parameter applies
to its drug (systolic blood pressure below a limit, heart rate below a limit), judged on the latest
vital signs before the dose, or while a permissive-hypertension window holds an antihypertensive.
It sets held doses in the generated medication record and draws no random number.

A scheduled dose is held when a vital-sign hold parameter of the
``hold_conditions`` of ``chronic_medications.yaml`` applies to its drug (SBP
below, HR below), or the class-wide pressure limit of
``reference_data/low_pressure_hold.yaml`` (Issue #5323), judged on the latest vital signs recorded
before the dose (:func:`latest_vitals_at`), or while a permissive-hypertension window holds an
antihypertensive (``order.permissive_hypertension``). Both inpatient loops call
:func:`apply_vital_holds` once the day's vital signs are recorded; the triage
module calls :func:`apply_arrival_vital_holds` once it has recorded the
emergency-department arrival vital signs, which the loop does not have. No
function draws a random number.

See Issue #2296, #3233, #3557, #4207, #5323.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import all_drug_ids, drug_classes, is_same_drug
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.drug_safety.hold_conditions import hold_conditions
from clinosim.modules.order.permissive_hypertension import permissive_hold_reason, permissive_windows
from clinosim.types.encounter import MedicationAdministration, Order, VitalSignRecord

_VITAL_HOLD_LABELS: dict[str, str] = {"systolic_bp": "SBP", "heart_rate": "HR"}


class LowPressureHoldRules(BaseModel):
    """Schema of ``reference_data/low_pressure_hold.yaml`` (Issue #5323)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    held_classes: tuple[str, ...] = Field(min_length=1)
    systolic_below: int = Field(gt=0)

    @field_validator("held_classes")
    @classmethod
    def _catalog_classes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"drug classes {unknown} are not classes of any catalog drug")
        return v


@cache
def load_low_pressure_hold_rules() -> LowPressureHoldRules:
    """The validated class-wide pressure limit."""
    return LowPressureHoldRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "low_pressure_hold.yaml")
    )


def mar_vital_hold_reason(drug_name: str, vitals: Any) -> str | None:
    """Hold reason ("SBP < 90") when a vital-sign hold parameter in
    ``chronic_medications.yaml`` applies to ``drug_name``, or when it is in a
    class of ``low_pressure_hold.yaml`` and the systolic pressure is below its
    limit (Issue #5323), else None."""
    if vitals is None or not drug_name:
        return None
    for rule in hold_conditions():
        field = rule.get("field")
        if field not in _VITAL_HOLD_LABELS or rule.get("direction") != "below":
            continue
        if not is_same_drug(str(rule.get("drug_name", "")), drug_name):
            continue
        value = getattr(vitals, field, None)
        threshold = rule.get("threshold")
        if value is not None and threshold is not None and value < threshold:
            return f"{_VITAL_HOLD_LABELS[field]} < {threshold}"
    rules = load_low_pressure_hold_rules()
    systolic = getattr(vitals, "systolic_bp", None)
    if (
        systolic is not None
        and systolic < rules.systolic_below
        and set(rules.held_classes) & set(drug_classes(drug_name))
    ):
        return f"{_VITAL_HOLD_LABELS['systolic_bp']} < {rules.systolic_below}"
    return None


class _LatestVitals(NamedTuple):
    """The vital signs a dose is judged on (one field per hold parameter)."""

    systolic_bp: float | None
    heart_rate: float | None


def latest_vitals_at(vitals: Iterable[VitalSignRecord], at: datetime, baseline: Any) -> _LatestVitals:
    """Per hold-parameter field, the latest value recorded at or before ``at``
    in ``vitals``; the patient's baseline value when none is recorded yet
    (Issue #3233)."""
    latest: dict[str, tuple[datetime, float]] = {}
    for vs in vitals:
        if vs.recorded_datetime > at:
            continue
        for field in _VITAL_HOLD_LABELS:
            value = getattr(vs, field, None)
            if value is not None and (field not in latest or vs.recorded_datetime >= latest[field][0]):
                latest[field] = (vs.recorded_datetime, value)
    return _LatestVitals(**{f: latest[f][1] if f in latest else getattr(baseline, f, None) for f in _VITAL_HOLD_LABELS})


def apply_vital_holds(
    mars: Iterable[MedicationAdministration],
    vitals: Iterable[VitalSignRecord],
    baseline: Any,
    orders: Iterable[Order] = (),
) -> None:
    """Hold the given doses in ``mars`` that a vital-sign hold parameter
    (``mar_vital_hold_reason``) stops, judged on the latest vital signs
    recorded before each dose (``latest_vitals_at``; Issue #3233 — formerly
    the pre-admission baseline, which never changes during the stay). A
    refused dose, or one already held for another reason, is left as it is.
    ``orders``: a dose of an antihypertensive is also held while a
    permissive-hypertension order of ``orders`` is in its window and the
    latest systolic pressure is below its limit (Issue #3557). Draws nothing."""
    records = list(vitals)
    windows = permissive_windows(orders)
    for mar in mars:
        if mar.status != "given":
            continue
        latest = latest_vitals_at(records, mar.scheduled_datetime, baseline)
        reason = mar_vital_hold_reason(mar.drug_name, latest) or permissive_hold_reason(
            mar.drug_name, mar.scheduled_datetime, latest.systolic_bp, windows
        )
        if reason:
            count("drug_safety.vital_hold.applied")
            mar.status, mar.hold_reason, mar.actual_datetime = "held", reason, None


def doses_to_judge(
    mars: Iterable[MedicationAdministration], admission_datetime: datetime, day: int
) -> list[MedicationAdministration]:
    """The doses of ``mars`` that stay day ``day`` judges on its vital signs: those
    scheduled from the start of the calendar day before it (Issue #5323). The
    midnight round of a day may be charted minutes before midnight, so a first
    dose that a late admission placed after midnight, charted on the day before,
    is due after a reading that did not exist when it was charted. Judging a
    dose again changes nothing unless a newer reading precedes it. Draws nothing."""
    since = datetime.combine(admission_datetime.date() + timedelta(days=day - 1), datetime.min.time())
    return [m for m in mars if m.scheduled_datetime >= since]


def apply_arrival_vital_holds(
    mars: Iterable[MedicationAdministration],
    vitals: Iterable[VitalSignRecord],
    arrival: VitalSignRecord,
    baseline: Any,
    orders: Iterable[Order] = (),
) -> None:
    """Judge again the doses the ``arrival`` vital signs of the emergency
    department are the latest reading for: scheduled at or after them and
    before the next recorded systolic pressure (Issue #5323). They are recorded
    after the inpatient loop, which judged these doses on the usual pressure
    from before the illness. Draws nothing."""
    records = list(vitals)
    later = [
        v.recorded_datetime
        for v in records
        if v.recorded_datetime > arrival.recorded_datetime and v.systolic_bp is not None
    ]
    until = min(later, default=None)
    apply_vital_holds(
        [
            m
            for m in mars
            if m.scheduled_datetime >= arrival.recorded_datetime and (until is None or m.scheduled_datetime < until)
        ],
        records,
        baseline,
        orders,
    )
