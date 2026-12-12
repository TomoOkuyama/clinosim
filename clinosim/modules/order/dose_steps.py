"""Handles a drug given in steps over the stay, each step with its own dose text and frequency (for
example a short-acting bronchodilator that is intensive while the patient is acutely ill and steps
down as they improve). It sets the doses and frequencies of such drugs in generated stays.

A drug given in steps over the stay (Issue #4048; ADR AD-73).

A ``drugs.first_line`` entry may carry a ``schedule`` (``DoseSchedule``): the
steps of one drug, each with its own dose text and so its own frequency, one
after the other, the last either open (to the end of the stay) or ending the
drug. It is how an exacerbation's short-acting bronchodilator is intensive
while the patient is acutely ill and steps down as the patient improves,
instead of keeping its first frequency to the day of discharge.

* The day a step ends (``until_day``) counts on the schedule's clock. On the
  ``calendar`` clock it is a hospital day. On the ``course`` clock it is a day
  of the authored clinical course; the stay runs ``course_time_scale`` times
  faster than authored, so the step ends on hospital day
  ``until_day / course_time_scale`` (rounded to whole days, at least one day
  after the step before). The course clock is for response-driven steps only
  (AD-73).
* Each step is an order of its own, dated its start (so only one step of the
  drug runs at a time), the later ones replacing the one before
  (``prior_order_id``; the id of a step is the entry's order id plus
  ``-STEP<n>``): a step runs until the next one starts (``administer_until``),
  which starts at the first dose slot of its frequency on the first day it runs
  (``administer_from``). A step without a scheduled clock (an as-needed one) is
  charted on its trigger (``order.prn_bronchodilator``).

Nothing draws a random number.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.order.mar_schedule import admin_hours_from_frequency, is_triggered_prn
from clinosim.types.encounter import Order, OrderStatus, OrderType

__all__ = ["STEP_ORDER_ID_INFIX", "end_scheduled_steps", "link_dose_steps", "step_end_days"]

# The order id of the n-th step: the entry's order id plus this infix and n
# (every step of a schedule has one, the first included).
STEP_ORDER_ID_INFIX = "-STEP"
_STEP_ORDER_ID = re.compile(rf"{STEP_ORDER_ID_INFIX}\d+$")


def step_end_days(schedule: dict[str, Any], course_time_scale: float) -> list[int | None]:
    """The hospital day (counted from the day the first step starts) on which
    each step ends, ``None`` for an open last step. A step ends at the start of
    that day. On the course clock the authored day is divided by
    ``course_time_scale``; the days increase from step to step."""
    scale = course_time_scale if schedule.get("clock") == "course" else 1.0
    out: list[int | None] = []
    previous = 0
    for step in schedule["steps"]:
        until = step.get("until_day")
        if until is None:
            out.append(None)
            continue
        day = max(previous + 1, int(until / scale + 0.5))
        out.append(day)
        previous = day
    return out


def link_dose_steps(
    step_orders: list[list[Order]], schedule: dict[str, Any], admission_time: datetime, scale: float
) -> list[Order]:
    """Join the orders of each step (``step_orders[n]``, the order(s) of step
    ``n``; a step is one order) into the schedule and return the orders of the
    later steps (the first step's order stays as built). Draws nothing."""
    ends = step_end_days(schedule, scale)
    first = step_orders[0][0]
    first_day = max(first.ordered_datetime.date(), admission_time.date())
    day_start = lambda n: datetime.combine(first_day + timedelta(days=n), time())  # noqa: E731
    later: list[Order] = []
    previous = first
    base_id = first.order_id
    for n, orders in enumerate(step_orders):
        (order,) = orders
        order.order_id = f"{base_id}{STEP_ORDER_ID_INFIX}{n + 1}"
        if n > 0:
            hours = admin_hours_from_frequency(int(order.frequency_per_day or 1))
            order.administer_from = day_start(ends[n - 1] or 0) + timedelta(hours=hours[0])
            # The step is in force from its start: the earlier steps are not running then.
            order.ordered_datetime = order.administer_from
            order.prior_order_id = previous.order_id
            order.urgency = "routine"
            later.append(order)
            previous.administer_until = order.administer_from
            count("order.dose_steps.step_linked")
        previous = order
    end = ends[-1]
    if end is not None:
        previous.administer_until = day_start(end)
        count("order.dose_steps.course_ended")
    return later


def end_scheduled_steps(orders: list[Order], day_start: datetime) -> int:
    """End the scheduled (not as-needed) steps still running at ``day_start``,
    the start of the discharge day: the acute schedule is not the schedule the
    patient goes home on (the home inhaler is, GOLD: the long-acting
    bronchodilator continues or starts before discharge), so a step with a
    fixed clock does not run on the day of discharge. An as-needed step stays
    (given on its trigger). Returns the number of steps ended. Draws nothing."""
    ended = 0
    for order in orders:
        if (
            order.order_type == OrderType.MEDICATION
            and order.status == OrderStatus.PLACED
            and _STEP_ORDER_ID.search(order.order_id)
            and not is_triggered_prn(order)
            and (order.administer_until is None or order.administer_until > day_start)
        ):
            order.administer_until = day_start
            ended += 1
    count("order.dose_steps.ended_at_discharge", ended)
    return ended
