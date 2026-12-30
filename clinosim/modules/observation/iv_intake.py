"""The IV intake of a hospital day, derived from the day's charted IV administrations.

The daily intake/output record used to draw its IV intake from the patient state, unrelated to
the IV fluid orders and doses of the same stay (Issue #4888). The IV intake of a day is now the
volume of that day's IV administrations: a continuous infusion is its rate times the time it
ran, a dose that states a volume (mL, L) that volume, any other IV dose the small bag or syringe
it is given in (``reference_data/iv_intake.yaml``). The state-drawn value stays the fallback of a
day with no IV dose.

A continuous infusion is charted as slots (every four hours); a slot covers the time from its
own start to the next slot of the order, the order's ``administration_end`` or midnight, whichever
is first. The first slot of a day an infusion continued into covers the day from midnight.

Only the finished record's intake and net balance take the derived volume
(:func:`reconcile_iv_intake`, after the last change to the doses). The state-drawn value is still
made during the stay: it drives the day's urine output and the volume-status feedback of the fluid
model, which are calibrated on it, so the physiological state and every record built from it are
unchanged. Pure functions; draw nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.types.encounter import IntakeOutputRecord, MedicationAdministration, Order

__all__ = ["IvIntakeRules", "iv_intake_ml", "load_iv_intake_rules", "reconcile_iv_intake"]


class IvIntakeRules(BaseModel):
    """Schema of ``reference_data/iv_intake.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    iv_routes: tuple[str, ...] = Field(min_length=1)
    intermittent_diluent_ml: float = Field(gt=0)
    push_ml: float = Field(gt=0)
    push_drugs: tuple[str, ...]
    dose_ml_by_drug: dict[str, float]
    drug_infusion_ml_per_hour: float = Field(gt=0)


@cache
def load_iv_intake_rules() -> IvIntakeRules:
    """The validated IV intake rules."""
    return IvIntakeRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "iv_intake.yaml")
    )


# "500.0mL/h CONTINUOUS", "1.5L/h", "15.0mL/kg/h"; any other "<n><unit>/h|min" is a drug rate.
_RATE = re.compile(r"^\s*([\d.]+)\s*(m?L)(/kg)?\s*/\s*h\b", re.IGNORECASE)
_DRUG_RATE = re.compile(r"^\s*[\d.]+\s*\S*/(?:kg/)?(?:h|hr|min)\b", re.IGNORECASE)
_VOLUME = re.compile(r"^\s*([\d.]+)\s*(m?L)\b(?!\s*/)", re.IGNORECASE)


def _when(m: MedicationAdministration) -> datetime:
    return m.actual_datetime or m.scheduled_datetime


def _ml(amount: float, unit: str) -> float:
    return amount * 1000.0 if unit.lower() == "l" else amount


def _dose_volume_ml(m: MedicationAdministration) -> float:
    """The volume of a dose that is not a running rate."""
    rules = load_iv_intake_rules()
    match = _VOLUME.match(m.dose or "")
    if match:
        return _ml(float(match.group(1)), match.group(2))
    if m.drug_id in rules.dose_ml_by_drug:
        return rules.dose_ml_by_drug[m.drug_id]
    if m.drug_id in rules.push_drugs:
        return rules.push_ml
    return rules.intermittent_diluent_ml


def _rate_ml_per_hour(dose: str, weight_kg: float) -> float | None:
    """The volume rate of a continuous infusion's dose text, ``None`` for a dose that is not a rate."""
    fluid = _RATE.match(dose or "")
    if fluid:
        rate = _ml(float(fluid.group(1)), fluid.group(2))
        return rate * weight_kg if fluid.group(3) else rate
    if _DRUG_RATE.match(dose or ""):
        return load_iv_intake_rules().drug_infusion_ml_per_hour
    return None


def iv_intake_ml(
    administrations: Iterable[MedicationAdministration],
    orders: Iterable[Order],
    on_date: date,
    *,
    weight_kg: float,
) -> int | None:
    """The IV volume (mL, rounded) of the doses given on ``on_date``, or ``None`` when the day has no
    given IV dose (the caller then keeps the patient-state value)."""
    rules = load_iv_intake_rules()
    ends = {o.order_id: o.administration_end for o in orders if o.administration_end is not None}
    day_start = datetime.combine(on_date, time())
    day_end = day_start + timedelta(days=1)
    todays: list[MedicationAdministration] = []
    yesterday_orders: set[str] = set()
    for m in administrations:
        if m.status != "given" or m.route not in rules.iv_routes:
            continue
        when_date = _when(m).date()
        if when_date == on_date:
            todays.append(m)
        elif when_date == on_date - timedelta(days=1):
            yesterday_orders.add(m.order_id)
    if not todays:
        return None
    total = 0.0
    by_order: dict[str, list[MedicationAdministration]] = {}
    for m in sorted(todays, key=_when):
        rate = _rate_ml_per_hour(m.dose, weight_kg)
        if rate is None:
            total += _dose_volume_ml(m)
        else:
            by_order.setdefault(m.order_id, []).append(m)
    for order_id, slots in by_order.items():
        stop = ends.get(order_id)
        for i, m in enumerate(slots):
            start = day_start if i == 0 and order_id in yesterday_orders else _when(m)
            end = _when(slots[i + 1]) if i + 1 < len(slots) else day_end
            if stop is not None:
                end = min(end, stop)
            rate = _rate_ml_per_hour(m.dose, weight_kg) or 0.0
            total += rate * max(0.0, (end - start).total_seconds() / 3600.0)
    return round(total)


def reconcile_iv_intake(
    io_records: Sequence[IntakeOutputRecord],
    administrations: Sequence[MedicationAdministration],
    orders: Sequence[Order],
    *,
    weight_kg: float,
) -> list[IntakeOutputRecord]:
    """The I/O records with the IV intake of every day that has a given IV dose set to the volume of
    the finished record's doses, and the day's net balance moved by the change. Doses are changed
    after a day's record is made (vital-sign holds, the discharge cut), so the finished record is
    the one the intake must agree with; a day with no IV dose keeps its value."""
    for rec in io_records:
        volume = iv_intake_ml(administrations, orders, rec.date, weight_kg=weight_kg)
        if volume is None:
            continue
        rec.net_balance_ml += volume - rec.intake_iv_ml
        rec.intake_iv_ml = volume
    return list(io_records)
