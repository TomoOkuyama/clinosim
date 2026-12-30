"""Stops the maintenance intravenous fluid order of an admission once the patient is on an oral diet
(after a grace period) or after a maximum number of days, so the administration record gives no
later dose and the intake record carries no maintenance fluid. It sets when the fluid order ends
and draws no random number.

The admission ``IV_fluid`` supportive order (for example "NS 125 mL/h"; the
protocol line's ``regimen`` is ``maintenance``, Issue #4398) ends
once the patient is on an oral diet (after a grace period) or after a maximum
number of days (``reference_data/maintenance_iv_fluid.yaml``). A stopped order
gets ``status`` STOPPED and ``end_datetime``, so the MAR gives no dose of it
from then on, and the day's I/O record carries no maintenance IV intake.
Everything here is RNG-free.

See Issue #3409.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.stop_marker import (
    STOP_REASON_MAINTENANCE_FLUID_DAY_LIMIT,
    STOP_REASON_ORAL_INTAKE_RESUMED,
    stop_order,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType


class MaintenanceIVFluidRules(BaseModel):
    """Schema of ``reference_data/maintenance_iv_fluid.yaml`` (Issue #3409)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    oral_diets: tuple[str, ...] = Field(min_length=1)
    grace_days: int = Field(ge=0)
    max_days: int = Field(ge=1)
    oral_intake_mean_ml_after_stop: float = Field(gt=0)
    oral_intake_sd_ml_after_stop: float = Field(ge=0)
    fluid_regimens: tuple[str, ...] = Field(min_length=1)
    maintenance_regimen: str = Field(min_length=1)
    oral_stop_regimens: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _maintenance_regimen_is_one_of_them(self) -> MaintenanceIVFluidRules:
        if not {self.maintenance_regimen, *self.oral_stop_regimens} <= set(self.fluid_regimens):
            raise ValueError("oral_stop_regimens must be among fluid_regimens")
        if self.maintenance_regimen not in self.fluid_regimens:
            raise ValueError(f"maintenance_regimen {self.maintenance_regimen!r} is not one of fluid_regimens")
        return self


@cache
def load_maintenance_iv_fluid_rules() -> MaintenanceIVFluidRules:
    """The validated maintenance IV-fluid stop rules."""
    return MaintenanceIVFluidRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "maintenance_iv_fluid.yaml")
    )


def is_maintenance_iv_fluid(order: Order) -> bool:
    """Whether ``order`` is a maintenance IV-fluid order (not a bolus or a
    titrated / resuscitation regimen): its ``fluid_regimen``, the ``regimen`` of
    its protocol line, is the maintenance one (Issue #4398)."""
    return (
        order.fluid_regimen in load_maintenance_iv_fluid_rules().oral_stop_regimens
        and order.order_type == OrderType.MEDICATION
    )


def stop_maintenance_iv_fluid(
    orders: Iterable[Order], day: int, oral_diet_since_day: int | None, day_start: datetime
) -> list[Order]:
    """Stop, at ``day_start`` (the start of hospital day ``day``), every running
    maintenance IV-fluid order when the diet has been oral for ``grace_days``
    days (``oral_diet_since_day``: the day the diet first reached an oral diet,
    None while it has not) or ``day`` reached ``max_days``; return the stopped
    orders. Each records why (Issue #4353): ``oral_intake_resumed`` when the
    diet is oral, else ``maintenance_fluid_day_limit``.

    The fluid is not stopped for an oral diet that is not in force yet (Issue #5345): a diet
    order is placed seven hours into its day of the stay, which for an evening admission is
    after the start of the next hospital day, so the stop waits for the day after. ``orders``
    without any diet order state the diet through ``oral_diet_since_day`` alone."""
    rules = load_maintenance_iv_fluid_rules()
    orders = list(orders)
    oral_done = (
        oral_diet_since_day is not None
        and day - oral_diet_since_day >= rules.grace_days
        and _is_oral_diet_in_force(orders, day_start, rules)
    )
    if not (oral_done or day >= rules.max_days):
        return []
    running = [o for o in orders if o.status == OrderStatus.PLACED and is_maintenance_iv_fluid(o)]
    reason = STOP_REASON_ORAL_INTAKE_RESUMED if oral_done else STOP_REASON_MAINTENANCE_FLUID_DAY_LIMIT
    for order in running:
        stop_order(order, stop_reason=reason)
        order.end_datetime = max(day_start, order.ordered_datetime)
        count("order.maintenance_iv_fluid.stopped")
    return running


def _is_oral_diet_in_force(orders: list[Order], at: datetime, rules: MaintenanceIVFluidRules) -> bool:
    """Whether the diet order in force at ``at`` is an oral diet; True when ``orders`` hold no
    diet order at all."""
    diets = [o for o in orders if o.order_type == OrderType.DIET and o.status != OrderStatus.CANCELLED]
    placed = [o for o in diets if o.ordered_datetime <= at]
    if not placed:
        count("order.maintenance_iv_fluid.oral_diet_not_in_force", when=bool(diets))
        return not diets
    return max(placed, key=lambda o: o.ordered_datetime).display_name in rules.oral_diets


def is_maintenance_iv_fluid_stopped(orders: Iterable[Order], at: datetime) -> bool:
    """Whether a maintenance IV-fluid order was stopped at or before ``at``."""
    stopped = any(
        o.status == OrderStatus.STOPPED
        and o.end_datetime is not None
        and o.end_datetime <= at
        and is_maintenance_iv_fluid(o)
        for o in orders
    )
    count("order.maintenance_iv_fluid.stop_seen", when=stopped)
    return stopped
