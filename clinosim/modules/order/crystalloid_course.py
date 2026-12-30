"""Ends the AKI crystalloid challenge: a protocol fluid line that states ``regimen: challenge`` is a
bounded course reassessed against the record, not an infusion for the whole stay. It sets when the
order's administrations stop and draws no random number.

The AKI protocol's first-line crystalloid ("200-500 mL/h IV (if prerenal, fluid-responsive)") ran at
500 mL/h until discharge, also in an anuric, hyperkalemic patient on dialysis (Issue #4876). The
order now ends (``administration_end``, the end the MAR honours per dose) at the first of

* ``course_hours`` after its start,
* the midnight after a day whose urine output was below ``anuria_ml_per_day``,
* a potassium result at or above the hyperkalemia treatment threshold
  (``drug_safety/reference_data/hyperkalemia_response.yaml``),
* the start of a dialysis session.

The values are data (``reference_data/crystalloid_course.yaml``, sources there). Everything here is
RNG-free.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules
from clinosim.types.encounter import IntakeOutputRecord, Order, OrderStatus, OrderType


class CrystalloidCourseRules(BaseModel):
    """Schema of ``reference_data/crystalloid_course.yaml`` (Issue #4876)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    challenge_regimen: str = Field(min_length=1)
    course_hours: float = Field(gt=0)
    anuria_ml_per_day: int = Field(gt=0)
    regimen_max_hours: dict[str, float]
    maintenance_rate_cap_ml_per_hour: float = Field(gt=0)


@cache
def load_crystalloid_course_rules() -> CrystalloidCourseRules:
    """The validated crystalloid course rules."""
    return CrystalloidCourseRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "crystalloid_course.yaml")
    )


def bound_fluid_course(order: Order, spec: Mapping[str, Any]) -> None:
    """Bound a protocol fluid order at placement (Issues #4895, #4896): a maintenance drip is capped
    at ``maintenance_rate_cap_ml_per_hour``; an entry's ``start_after_hours`` delays its start; and a
    bolus, titrated, resuscitation or perioperative order ends ``course_hours`` of its entry (else the
    regimen's ``regimen_max_hours``) after its start (``administration_end``, honoured per dose by the
    MAR). A challenge ends by the record (``end_crystalloid_courses``). Draws nothing."""
    rules = load_crystalloid_course_rules()
    regimen = order.fluid_regimen
    if not regimen or order.order_type != OrderType.MEDICATION:
        return
    if regimen == load_maintenance_iv_fluid_rules().maintenance_regimen:
        capped = order.dose_unit == "mL/h" and (order.dose_quantity or 0) > rules.maintenance_rate_cap_ml_per_hour
        if capped:
            # The name states the rate the order is charted at ("NS 125 mL/h" becomes "NS 100 mL/h").
            was = f"{order.dose_quantity:g} mL/h"
            order.dose_quantity = rules.maintenance_rate_cap_ml_per_hour
            order.display_name = order.display_name.replace(was, f"{order.dose_quantity:g} mL/h")
        count("order.fluid_course.maintenance_rate_capped", when=capped)
        return
    hours = spec.get("course_hours") or rules.regimen_max_hours.get(regimen)
    if hours is None:
        return
    delay = float(spec.get("start_after_hours") or 0)
    if delay:
        order.administration_start = order.ordered_datetime + timedelta(hours=delay)
    start = order.administration_start or order.ordered_datetime
    order.administration_end = start + timedelta(hours=float(hours))
    count(f"order.fluid_course.bounded.{regimen}")


def is_crystalloid_challenge(order: Order) -> bool:
    """Whether ``order`` is a running fluid challenge: a medication whose ``fluid_regimen`` (the
    ``regimen`` of its protocol entry) is the challenge regimen."""
    return (
        order.order_type == OrderType.MEDICATION
        and order.status == OrderStatus.PLACED
        and order.fluid_regimen == load_crystalloid_course_rules().challenge_regimen
    )


def _midnight_after(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time())


def end_crystalloid_courses(
    orders: Iterable[Order],
    *,
    day_start: datetime,
    io_records: Sequence[IntakeOutputRecord],
    potassium: Iterable[tuple[datetime, float]],
    dialysis_starts: Iterable[datetime],
) -> list[Order]:
    """Set the end of every running fluid challenge in ``orders`` to the first of its ends, as the
    record stands at the start of the hospital day ``day_start`` and after that day's results and
    dialysis decision; return the orders whose end moved earlier. An end is never later than one
    already set and never before the order's start.

    ``io_records``: the daily intake/output records of the days before ``day_start``;
    ``potassium``: ``(resulted at, mmol/L)`` of the stay's potassium results; ``dialysis_starts``:
    the start of each dialysis session of the stay."""
    from clinosim.modules.drug_safety.hyperkalemia import load_hyperkalemia_rules

    rules = load_crystalloid_course_rules()
    threshold = load_hyperkalemia_rules().treat_threshold_mmol_l
    results = sorted(potassium)
    sessions = sorted(dialysis_starts)
    changed: list[Order] = []
    for order in orders:
        if not is_crystalloid_challenge(order):
            continue
        start = order.administration_start or order.ordered_datetime
        ends: list[tuple[datetime, str]] = [(start + timedelta(hours=rules.course_hours), "course_hours")]
        anuric = [
            r.date
            for r in io_records
            if start.date() <= r.date < day_start.date() and r.output_urine_ml < rules.anuria_ml_per_day
        ]
        if anuric:
            ends.append((_midnight_after(min(anuric)), "anuria"))
        high = [at for at, value in results if at >= start and value >= threshold]
        if high:
            ends.append((high[0], "hyperkalemia"))
        started = [at for at in sessions if at >= start]
        if started:
            ends.append((started[0], "dialysis"))
        end, reason = min(ends)
        end = max(end, start)
        if order.administration_end is not None and order.administration_end <= end:
            continue
        order.administration_end = end
        count(f"order.crystalloid_course.ended.{reason}")
        changed.append(order)
    return changed
