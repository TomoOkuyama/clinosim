"""Orders and gives the oral step-down of a protocol's parenteral course in hospital: the oral drug
(for example prednisolone after intravenous methylprednisolone in an asthma exacerbation) is
ordered with the parenteral course and first given on the day after the parenteral course ends, so
the drug class does not pause before discharge. It sets the orders and administrations of those
drugs in generated stays.

A ``drugs.first_line`` entry of a disease protocol may name its oral step-down
(``step_down``: the ``drug_id`` of a ``drugs.discharge_oral`` entry of the
same country). The oral drug is then ordered with the parenteral course and
given in hospital, so the drug class does not pause between the end of the
parenteral course and the discharge (the asthma exacerbation's IV
methylprednisolone, then oral prednisolone / prednisone):

* the switch is the oral drug's first scheduled dose on the day after the
  parenteral course's last day (its ``duration_days`` calendar days from the
  day it starts, the course the MAR gives, Issue #3640); the parenteral course
  runs until then (``administration_end``) and the oral drug starts then
  (``administration_start`` and ``first_dose_at_start``), for the ``duration_days``
  of its ``discharge_oral`` entry;
* the oral order replaces the parenteral course (``prior_order_id``), so it
  follows the course's drug-safety verdict;
* at discharge the days of the oral course that remain are continued
  (:func:`step_down_days_left`: its days less the days the stay charted a dose
  of it), none once the course ended in hospital;
* while the patient cannot take the oral drug (nil by mouth: on the
  ventilator, on non-invasive ventilation, a reduced level of consciousness,
  Issue #3552), the parenteral drug is given instead
  (:func:`continue_parenteral_while_nil_by_mouth`, Issue #4466): the course
  continues and the switch moves to the oral drug's slot of the next day, or,
  after the switch, the parenteral drug is given again from the oral dose
  time until the next one, day by day.

The switch is placed on the oral drug's own schedule, so its first dose is a
regular dose and every later dose keeps that time of day. Nothing draws a
random number.

See Issue #4113.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.order.mar_schedule import admin_hours_from_frequency
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType

__all__ = [
    "RESUMED_ORDER_ID_INFIX",
    "STEP_DOWN_ORDER_ID_SUFFIX",
    "continue_parenteral_while_nil_by_mouth",
    "is_step_down_order",
    "link_step_down",
    "step_down_days_left",
    "step_down_entry",
]

# The order id of a step-down: the id of the parenteral course order it
# replaces plus this suffix.
STEP_DOWN_ORDER_ID_SUFFIX = "-STEPDOWN"
# The order id of the parenteral drug given again while the patient cannot
# take its oral step-down (Issue #4466): the id of the parenteral course plus
# this infix and the number of the resumption (1, 2, ...).
RESUMED_ORDER_ID_INFIX = "-RESUMED-"


def is_step_down_order(order: Order) -> bool:
    """Whether ``order`` is the oral step-down of a parenteral course: its id carries the suffix
    (a substitute the drug-safety gate placed keeps it before its own ``-SUB``)."""
    return STEP_DOWN_ORDER_ID_SUFFIX in order.order_id


def _entries(block: Any, country: str) -> list[dict[str, Any]]:
    entries = (block or {}).get(country, []) if isinstance(block, dict) else []
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries if isinstance(e, dict)]


def step_down_entry(drugs: Mapping[str, Any], country: str, drug_id: str) -> dict[str, Any] | None:
    """The ``drugs.discharge_oral`` entry of ``country`` (``us`` / ``japan``)
    whose ``drug_id`` is ``drug_id``: the oral step-down a ``first_line``
    entry names (``step_down``); ``None`` when there is none."""
    return next(
        (e for e in _entries(drugs.get("discharge_oral"), country.lower()) if e.get("drug_id") == drug_id),
        None,
    )


def _switch_time(course: Order, oral: Order, admission_datetime: datetime) -> datetime:
    """The oral drug's first scheduled dose (the first slot of its frequency)
    on the day after the last day of ``course``: ``duration_days`` calendar
    days from the day it starts, the admission day for an order written in
    the emergency department the evening before (the course the MAR gives)."""
    first_day = max(course.ordered_datetime.date(), admission_datetime.date())
    hours = admin_hours_from_frequency(int(oral.frequency_per_day or 1))
    return datetime.combine(first_day + timedelta(days=course.duration_days or 0), time()) + timedelta(hours=hours[0])


def link_step_down(course_orders: list[Order], oral_orders: list[Order], admission_datetime: datetime) -> None:
    """Join the oral step-down orders to the parenteral course they follow
    (Issue #4113): the course runs until the switch (``administration_end`` on
    every order of it but a one-time dose), and each oral order starts then
    (``administration_start``, ``first_dose_at_start``), replaces the course
    (``prior_order_id``) and takes the id of the course plus
    :data:`STEP_DOWN_ORDER_ID_SUFFIX`. Draws nothing."""
    course = [o for o in course_orders if not o.single_dose]
    if len(course) != 1 or not course[0].duration_days:
        raise ValueError(f"a step-down follows one parenteral course with duration_days: {course_orders}")
    (iv,) = course
    for oral in oral_orders:
        switch = _switch_time(iv, oral, admission_datetime)
        iv.administration_end = switch
        oral.administration_start = switch
        oral.first_dose_at_start = True
        oral.prior_order_id = iv.order_id
        oral.order_id = f"{iv.order_id}{STEP_DOWN_ORDER_ID_SUFFIX}"
        oral.urgency = "routine"
        count("order.step_down.linked")


def step_down_days_left(orders: Iterable[Order], administrations: Iterable[MedicationAdministration]) -> dict[str, int]:
    """The days of each oral step-down course (by ``drug_id``) left at the
    discharge (Issue #4113): the course's ``duration_days`` less the days on
    which the stay charted a dose of it (given, held or refused: a day of the
    course passed); the whole course when the stay ends before it starts, 0
    once it ended in hospital. A cancelled order is no course. Draws nothing."""
    charted: dict[str, set[Any]] = {}
    for mar in administrations:
        charted.setdefault(mar.order_id, set()).add(mar.scheduled_datetime.date())
    out: dict[str, int] = {}
    for order in orders:
        if (
            order.order_type != OrderType.MEDICATION
            or not is_step_down_order(order)
            or order.status == OrderStatus.CANCELLED
            or order.administration_start is None
            or not order.duration_days
            or not order.drug_id
        ):
            continue
        out[order.drug_id] = max(0, order.duration_days - len(charted.get(order.order_id, ())))
        count("order.step_down.days_left_at_discharge", when=out[order.drug_id] > 0)
    return out


def _step_down_pairs(orders: list[Order]) -> list[tuple[Order, Order]]:
    """(oral step-down, the parenteral course it replaces) of ``orders``, both
    still in force (not cancelled or stopped)."""
    ended = (OrderStatus.CANCELLED, OrderStatus.STOPPED)
    by_id = {o.order_id: o for o in orders}
    pairs: list[tuple[Order, Order]] = []
    for oral in orders:
        if (
            oral.order_type != OrderType.MEDICATION
            or not is_step_down_order(oral)
            or oral.administration_start is None
            or oral.status in ended
        ):
            continue
        course = by_id.get(oral.prior_order_id)
        if course is not None and course.status not in ended:
            pairs.append((oral, course))
    return pairs


def continue_parenteral_while_nil_by_mouth(
    orders: list[Order], on_date: date, nil_by_mouth_at: Callable[[datetime], bool]
) -> list[Order]:
    """Give the parenteral drug of a step-down while the patient cannot take
    its oral drug (Issue #4466), for the MAR of ``on_date``; called before the
    day's MAR with what is known then (``nil_by_mouth_at``: the patient is nil
    by mouth at a time). GINA 2023 report, chapter 4: intravenous
    corticosteroids when the patient is too dyspneic to swallow or needs
    non-invasive ventilation or intubation.

    * The switch falls on ``on_date`` and the patient is nil by mouth then: the
      parenteral course continues (``administration_end``) and the oral drug
      starts (``administration_start``) at the same time of the next day; checked
      again that day.
    * The oral drug has started, its course has a day on ``on_date`` and the
      patient is nil by mouth at its dose time: the parenteral drug is given
      from that dose until the same time of the next day — a parenteral order
      running until that dose time is extended by a day, else a new one (the
      course's order, id ``<course>-RESUMED-<n>``) is returned. The oral
      doses due meanwhile stay on the record, held (Issue #3552).

    Changes the orders in place and returns the new parenteral orders, for
    the caller to add. Draws nothing."""
    added: list[Order] = []
    for oral, course in _step_down_pairs(orders):
        start = oral.administration_start
        assert start is not None  # _step_down_pairs
        if start.date() == on_date:
            if course.administration_end == start and nil_by_mouth_at(start):
                course.administration_end = oral.administration_start = start + timedelta(days=1)
                count("order.step_down.switch_deferred")
            continue
        days_in = (on_date - start.date()).days
        if days_in <= 0 or not oral.duration_days or days_in >= oral.duration_days:
            continue
        due = datetime.combine(on_date, start.time())
        if not nil_by_mouth_at(due):
            continue
        prefix = f"{course.order_id}{RESUMED_ORDER_ID_INFIX}"
        resumed = [o for o in [*orders, *added] if o.order_id.startswith(prefix)]
        running = next((o for o in resumed if o.administration_end == due), None)
        if running is not None:
            running.administration_end = due + timedelta(days=1)
            count("order.step_down.parenteral_extended")
            continue
        added.append(
            replace(
                course,
                order_id=f"{prefix}{len(resumed) + 1}",
                ordered_datetime=due,
                administration_start=due,
                administration_end=due + timedelta(days=1),
                first_dose_at_start=True,
                urgency="routine",
                duration_days=None,
                end_datetime=None,
            )
        )
        count("order.step_down.parenteral_resumed")
    return added
