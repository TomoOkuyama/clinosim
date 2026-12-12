"""Sets the length of an operated stay's antibiotic course from the source control (the operation): a
protocol may give, by severity, the days the course lasts after the operation, zero meaning a
course around the operation only. The intravenous order and its oral step-down are ended
accordingly. It sets antibiotic course lengths of operated stays.

The length of an operated stay's antibiotic course follows the source control (Issue #4718).

A ``drugs.first_line`` entry of an operated disease's protocol may carry
``course_after_source_control_days``: by the stay's severity, the days the course lasts after the
operation (the source control). ``0`` is a course around the operation only: the admission IV
antibiotic ends when the operation ends and, having no course left, is not stepped down
(``order.antibiotic_step_down``). A positive number of days ends the course that many days after
the operation: the IV order states its stated course (``duration_days``, the days it is given from
the day it starts, ending before the day the end falls on, so no more than the stated days follow
the operation), and the oral step-down of such a course is ordered for the days it has left
(:func:`cap_step_down_course`). A ``drugs.discharge_oral`` entry that carries
``source_control_course: true`` continues the course at discharge for the days it has left
(:func:`source_control_days_left`); one with ``only_if_severity`` is prescribed only for those
severities (``simulator.discharge_rx``).

``reference_data`` of the disease protocols quotes the guideline of each number and says which
severity is the complicated stay. Nothing draws a random number.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.order.antibiotic_step_down import _admission_order_of
from clinosim.modules.order.medication_course import running_order
from clinosim.modules.order.step_down import step_down_days_left
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType

__all__ = [
    "apply_source_control_courses",
    "cap_step_down_course",
    "escalation_course_days",
    "course_days_after_source_control",
    "course_days_left_at_discharge",
    "source_control_days_left",
]


def course_days_after_source_control(entry: Mapping[str, Any], severity: str) -> int | None:
    """The days the course of ``entry`` lasts after the source control for ``severity``;
    ``None`` when the entry states no such course for it."""
    stated = entry.get("course_after_source_control_days")
    if not isinstance(stated, Mapping) or severity not in stated:
        return None
    return int(stated[severity])


def _entries(drugs: Mapping[str, Any], block_name: str, country: str) -> list[dict[str, Any]]:
    block = drugs.get(block_name)
    entries = block.get(country.lower(), []) if isinstance(block, dict) else []
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries if isinstance(e, dict)]


def _admission_iv(orders: list[Order], drug_id: str, encounter_id: str) -> Order | None:
    """The IV order that gives ``drug_id`` of the admission (the latest of its course)."""
    running = running_order(orders, drug_id)
    if (
        running is None
        or running.order_type != OrderType.MEDICATION
        or running.status != OrderStatus.PLACED
        or (running.route or "").upper() != "IV"
        or running.single_dose
    ):
        return None
    prefix = f"ORD-{encounter_id}-ADM-"
    return running if _admission_order_of(running, {o.order_id: o for o in orders}, prefix) else None


def _start_date(order: Order, admission_time: datetime) -> Any:
    return max(order.ordered_datetime.date(), admission_time.date())


def apply_source_control_courses(
    orders: list[Order],
    drugs: Mapping[str, Any],
    country: str,
    encounter_id: str,
    severity: str,
    operation_end: datetime,
    admission_time: datetime,
) -> None:
    """Give the admission IV antibiotics that state a course after the source control (see the
    module text) their end for ``severity``: the operation's end (0 days) or the stated course
    (``duration_days``). Draws nothing."""
    for entry in _entries(drugs, "first_line", country):
        days = course_days_after_source_control(entry, severity)
        if days is None:
            continue
        order = _admission_iv(orders, str(entry.get("drug_id")), encounter_id)
        if order is None:
            continue
        if days == 0:
            order.administer_until = operation_end
            count("order.source_control_course.ended_at_operation")
        else:
            end_date = (operation_end + timedelta(days=days)).date()
            order.duration_days = max(1, (end_date - _start_date(order, admission_time)).days)
            count("order.source_control_course.days_after_operation")


def escalation_course_days(
    entry: Mapping[str, Any], severity: str, operation_end: datetime, ordered: datetime
) -> int | None:
    """``duration_days`` of an escalation antibiotic (a ``drugs.escalation`` entry, or a drug an archetype
    starts) that states a
    course after the source control: the days from the day it is ordered until the course's end,
    at least one; ``None`` when the entry states none for ``severity``. Draws nothing."""
    days = course_days_after_source_control(entry, severity)
    if not days:
        return None
    count("order.source_control_course.escalation_course")
    return max(1, ((operation_end + timedelta(days=days)).date() - ordered.date()).days)


def cap_step_down_course(
    oral: Iterable[Order],
    entry: Mapping[str, Any],
    severity: str,
    operation_end: datetime,
    switch_day: datetime,
) -> None:
    """The oral step-down of a course that states its days after the source control is ordered for
    the days the course has left from the switch (at least one). Draws nothing."""
    days = course_days_after_source_control(entry, severity)
    if not days:
        return
    end_date = (operation_end + timedelta(days=days)).date()
    for order in oral:
        order.duration_days = max(1, (end_date - switch_day.date()).days)
        count("order.source_control_course.step_down_capped")


def source_control_days_left(
    orders: list[Order],
    administrations: Iterable[MedicationAdministration],
    drugs: Mapping[str, Any],
    country: str,
    encounter_id: str,
    severity: str,
) -> dict[str, int]:
    """By ``drug_id``, the days of the source-control course left at discharge for the
    ``discharge_oral`` entries of ``source_control_course: true``: the most days any admission IV
    antibiotic of the stated course has left (its ``duration_days`` less the days on which a dose of
    it was charted). Empty when the stay has no such course. Draws nothing."""
    charted: dict[str, set[Any]] = {}
    for mar in administrations:
        charted.setdefault(mar.order_id, set()).add(mar.scheduled_datetime.date())
    # The latest antibiotic of the stated course: an admission order, or the escalation that replaced it.
    candidates: list[Order] = []
    for entry in _entries(drugs, "first_line", country):
        if course_days_after_source_control(entry, severity):
            order = _admission_iv(orders, str(entry.get("drug_id")), encounter_id)
            if order is not None and order.duration_days:
                candidates.append(order)
    for entry in _entries(drugs, "escalation", country):
        if course_days_after_source_control(entry, severity):
            candidates += [
                o
                for o in orders
                if o.drug_id == entry.get("drug_id") and f"ORD-{encounter_id}-ESC-D" in o.order_id and o.duration_days
            ]
    if not candidates:
        return {}
    latest = max(candidates, key=lambda o: o.ordered_datetime)
    left = max(0, (latest.duration_days or 0) - len(charted.get(latest.order_id, ())))
    block = drugs.get("discharge_oral")
    entries = block.get(country.lower(), []) if isinstance(block, dict) else []
    out = {
        str(e["drug_id"]): left
        for e in (entries if isinstance(entries, list) else [entries])
        if isinstance(e, dict) and e.get("source_control_course") and e.get("drug_id")
    }
    count("order.source_control_course.days_left_at_discharge", when=bool(out) and left > 0)
    return out


def course_days_left_at_discharge(
    orders: list[Order],
    administrations: Iterable[MedicationAdministration],
    drugs: Mapping[str, Any],
    country: str,
    encounter: Any,
) -> dict[str, int]:
    """The days left at discharge of every oral course the discharge prescription continues, by
    ``drug_id``: the source-control course, and where the stay stepped down to an oral drug
    (Issue #4113) that course's own days left. Draws nothing."""
    administrations = list(administrations)
    encounter_id, severity = encounter.encounter_id, str(getattr(encounter, "severity", "") or "")
    return {
        **source_control_days_left(orders, administrations, drugs, country, encounter_id, severity),
        **step_down_days_left(orders, administrations),
    }
