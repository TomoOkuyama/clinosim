"""Holds scheduled inpatient doses on vital signs: a dose is held when a vital-sign parameter applies
to its drug (systolic blood pressure below a limit, heart rate below a limit), judged on the latest
vital signs before the dose, or while a permissive-hypertension window holds an antihypertensive.
It sets held doses in the generated medication record and draws no random number.

The vital-sign dose holds of the inpatient MAR (Issues #2296, #3233, #3557, #4207).

A scheduled dose is held when a vital-sign hold parameter of the
``hold_conditions`` of ``chronic_medications.yaml`` applies to its drug (SBP
below, HR below), judged on the latest vital signs recorded before the dose
(:func:`latest_vitals_at`), or while a permissive-hypertension window holds an
antihypertensive (``order.permissive_hypertension``). Both inpatient loops call
:func:`apply_vital_holds` once the day's vital signs are recorded. No function
draws a random number.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any, NamedTuple

from clinosim.codes.drugs import same_drug
from clinosim.fired_counters import count
from clinosim.modules.drug_safety.hold_conditions import hold_conditions
from clinosim.modules.order.permissive_hypertension import permissive_hold_reason, permissive_windows
from clinosim.types.encounter import MedicationAdministration, Order, VitalSignRecord

_VITAL_HOLD_LABELS: dict[str, str] = {"systolic_bp": "SBP", "heart_rate": "HR"}


def mar_vital_hold_reason(drug_name: str, vitals: Any) -> str | None:
    """Hold reason ("SBP < 90") when a vital-sign hold parameter in
    ``chronic_medications.yaml`` applies to ``drug_name``, else None."""
    if vitals is None or not drug_name:
        return None
    for rule in hold_conditions():
        field = rule.get("field")
        if field not in _VITAL_HOLD_LABELS or rule.get("direction") != "below":
            continue
        if not same_drug(str(rule.get("drug", "")), drug_name):
            continue
        value = getattr(vitals, field, None)
        threshold = rule.get("threshold")
        if value is not None and threshold is not None and value < threshold:
            return f"{_VITAL_HOLD_LABELS[field]} < {threshold}"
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
        if vs.timestamp > at:
            continue
        for field in _VITAL_HOLD_LABELS:
            value = getattr(vs, field, None)
            if value is not None and (field not in latest or vs.timestamp >= latest[field][0]):
                latest[field] = (vs.timestamp, value)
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
