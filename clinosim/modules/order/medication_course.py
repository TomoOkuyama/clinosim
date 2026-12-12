"""A read view of the medication courses of one encounter's orders: a placed medication order starts
or joins the course of its drug and a stop marker ends it, with two references being the same drug
when their drug keys are equal. It tells which order still gives a drug, writes no order and draws
nothing.

Medication courses of one encounter's orders: which order still gives a drug (Issue #4187).

A read view over the order list as placed, in list order. A placed medication
order starts the course of its drug, or joins the drug's running course (the
later order is the one that gives it); a ``DISCONTINUE: <drug>`` stop marker
ends the drug's running course. Two references are the same drug when
``clinosim.codes.drugs.same_drug`` holds, that is when their non-empty
``drug_key`` is equal; a course is keyed by that key. Stop markers are read
only through ``clinosim.modules.order.stop_marker``. The view writes no order
and draws nothing; it does not replace ``TemporalStatePeriod`` (AD-71).

``medication_courses_in_time_order`` reads the same orders in the order they
were placed in time, for a reader that runs after orders were appended out of
time order (Issue #4195: the post-encounter stop flip, which sees the VTE
prophylaxis order the POST_ENCOUNTER prophylaxis enricher appends after the
day loop's markers). There a marker ends only the orders placed strictly
before it, the rule ``clinosim.modules.order.supersede.drop_doses_after_stop``
cuts doses by.
"""

from __future__ import annotations

from clinosim.codes.drugs import drug_key, same_drug
from clinosim.fired_counters import count
from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.medication_course import MedicationCourse

__all__ = ["has_placed_order", "medication_courses", "medication_courses_in_time_order", "running_order"]


def medication_courses(orders: list[Order]) -> list[MedicationCourse]:
    """The medication courses of ``orders``, in the order their first order was placed.

    Only placed medication orders are read. Each stop marker seen counts
    ``stop_marker.running_order.marker_seen``; a marker of a drug with no
    running course, or naming no drug, ends nothing. An order whose drug
    reference has an empty key is the same drug as nothing and starts no course.
    """
    return _courses(orders, "stop_marker.running_order.marker_seen")


def medication_courses_in_time_order(orders: list[Order]) -> list[MedicationCourse]:
    """The medication courses of ``orders`` read in the order they were placed
    in time: by ``ordered_datetime``, a stop marker before an order of the same
    time, and list order otherwise.

    A stop marker ends the course of its drug running at the marker's time: an
    order dated before the marker is ended by it wherever it is listed, and an
    order of the drug placed at the marker's time or later starts a new course
    (the rule ``supersede.drop_doses_after_stop`` cuts doses by, so the stop and
    the doses agree). ``orders`` itself is not reordered. Each stop marker seen
    counts ``stop_marker.course_in_time_order.marker_seen``.
    """
    in_time = sorted(orders, key=lambda o: (o.ordered_datetime, not is_stop_marker(o.display_name or "")))
    return _courses(in_time, "stop_marker.course_in_time_order.marker_seen")


def _courses(orders: list[Order], marker_counter: str) -> list[MedicationCourse]:
    """The courses of ``orders`` in the order given (see ``medication_courses``)."""
    built: list[tuple[str, list[Order]]] = []
    stops: list[Order | None] = []
    running: dict[str, int] = {}
    for order in orders:
        if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED:
            continue
        name = order.display_name or ""
        if is_stop_marker(name):
            count(marker_counter)
            ended = running.pop(drug_key(stopped_drug(name)), None)
            if ended is not None:
                stops[ended] = order
            continue
        key = drug_key(order.drug_id or name)
        if not key:
            continue
        index = running.get(key)
        if index is None:
            running[key] = len(built)
            built.append((key, [order]))
            stops.append(None)
        else:
            built[index][1].append(order)
    return [
        MedicationCourse(
            drug_id=key,
            orders=tuple(course),
            start=course[0].ordered_datetime,
            stop=None if stop is None else stop.ordered_datetime,
        )
        for (key, course), stop in zip(built, stops, strict=True)
    ]


def running_order(orders: list[Order], drug: str) -> Order | None:
    """The latest order still giving ``drug`` (a catalog id or name), None when
    there is none: the last order of the drug's course that no stop marker ended."""
    key = drug_key(drug)
    for course in medication_courses(orders):
        if course.stop is None and course.drug_id == key:
            return course.orders[-1]
    return None


def has_placed_order(orders: list[Order], drug: str) -> bool:
    """Whether a placed order of ``drug`` (a drug id or name) exists, of any
    order type; stop markers are not considered, so a stopped drug still has one."""
    return any(o.status == OrderStatus.PLACED and same_drug(o.drug_id or o.display_name, drug) for o in orders)
