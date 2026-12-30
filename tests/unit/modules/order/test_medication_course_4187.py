"""The medication course view of one encounter's orders (Issue #4187).

``running_order`` and ``has_placed_order`` replace the day loop's private
``_running_order`` / ``_running_drug`` scans. Every case compares them with
those scans, copied verbatim below as the oracle, over order lists that
exercise each branch: a stop marker of the drug, of another drug and of no
drug, a stopped-then-restarted drug, a later order of a running drug, orders
that are not placed or not medications, and a drug named by its catalog id,
its name or an order string with a dose.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import product

import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key, is_same_drug
from clinosim.modules.order.medication_course import has_placed_order, medication_courses, running_order
from clinosim.modules.order.stop_marker import is_stop_marker, make_stop_marker, stopped_drug
from clinosim.types.encounter import Order, OrderStatus, OrderType

T0 = datetime(2026, 1, 5, 10, 0)


def _oracle_running_order(orders: list[Order], drug: str) -> Order | None:
    # Verbatim the day loop's ``_running_order`` before Issue #4187.
    running: Order | None = None
    for order in orders:
        if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED:
            continue
        name = order.display_name or ""
        if is_stop_marker(name):
            fired_counters.count("stop_marker.running_order.marker_seen")
            if is_same_drug(stopped_drug(name), drug):
                running = None
        elif is_same_drug(order.drug_id or name, drug):
            running = order
    return running


def _oracle_running_drug(orders: list[Order], drug: str) -> bool:
    # Verbatim the day loop's ``_running_drug`` before Issue #4187.
    return any(o.status == OrderStatus.PLACED and is_same_drug(o.drug_id or o.display_name, drug) for o in orders)


def _med(order_id: str, name: str, hours: int, *, drug_id: str = "", status: OrderStatus = OrderStatus.PLACED) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=T0 + timedelta(hours=hours),
        status=status,
    )


def _stop(order_id: str, drug: str, hours: int, *, status: OrderStatus = OrderStatus.PLACED) -> Order:
    return _med(order_id, make_stop_marker(drug), hours, status=status)


ORDER_LISTS: dict[str, list[Order]] = {
    "empty": [],
    "one order": [_med("A", "Heparin 5000 units SC q8h", 0)],
    "stopped": [_med("A", "Heparin 5000 units SC q8h", 0), _stop("S", "Heparin", 24)],
    "stopped then restarted": [
        _med("A", "Ceftriaxone 1g IV q24h", 0),
        _stop("S1", "Ceftriaxone", 24),
        _med("B", "Ceftriaxone 2g IV q24h", 48),
    ],
    "restarted and stopped again": [
        _med("A", "Ceftriaxone 1g IV q24h", 0),
        _stop("S1", "Ceftriaxone", 24),
        _med("B", "Ceftriaxone 2g IV q24h", 48),
        _stop("S2", "ceftriaxone", 72),
    ],
    "later order runs": [_med("A", "Heparin 5000 units SC q8h", 0), _med("B", "Heparin infusion 18 units/kg/h", 5)],
    "stop of another drug": [_med("A", "Heparin 5000 units SC q8h", 0), _stop("S", "Aspirin", 24)],
    "stop before any order": [_stop("S", "Enoxaparin", 0), _med("A", "Enoxaparin 40mg SC daily", 5)],
    "stop of no drug": [_med("A", "Heparin 5000 units SC q8h", 0), _med("S", "DISCONTINUE:", 24)],
    "repeated stop": [
        _med("A", "Metronidazole 500mg IV q8h", 0),
        _stop("S1", "Metronidazole", 24),
        _stop("S2", "Metronidazole", 30),
    ],
    "drug id and alias": [_med("A", "Enoxaparin 40mg SC daily", 0, drug_id="enoxaparin"), _stop("S", "enoxaparin", 24)],
    "not placed": [
        _med("A", "Heparin 5000 units SC q8h", 0, status=OrderStatus.CANCELLED),
        _stop("S", "Aspirin", 2, status=OrderStatus.CANCELLED),
        _med("B", "Aspirin 81mg PO daily", 3),
    ],
    "not a medication": [
        Order(order_id="L", order_type=OrderType.LAB, display_name="Heparin", ordered_datetime=T0),
        Order(order_id="P", order_type=OrderType.PROCEDURE, display_name="DISCONTINUE: Aspirin", ordered_datetime=T0),
        _med("B", "Aspirin 81mg PO daily", 3),
    ],
    "several drugs interleaved": [
        _med("A", "Heparin 5000 units SC q8h", 0),
        _med("B", "Aspirin 81mg PO daily", 1),
        _stop("S1", "Heparin", 2),
        _med("C", "Apixaban 5mg PO BID", 3),
        _stop("S2", "Aspirin", 4),
        _med("D", "Aspirin 325mg PO once", 5),
        _med("E", "Uncatalogued Remedy 1 tab", 6),
    ],
}
DRUGS = [
    "Heparin",
    "heparin",
    "Ceftriaxone",
    "Enoxaparin",
    "enoxaparin",
    "Metronidazole",
    "Aspirin",
    "Apixaban",
    "uncatalogued  remedy 1 TAB",
    "Insulin",
    "",
]


@pytest.mark.parametrize(("case", "drug"), list(product(ORDER_LISTS, DRUGS)))
def test_running_order_is_the_day_loop_scan(case: str, drug: str) -> None:
    orders = ORDER_LISTS[case]
    fired_counters.reset()
    expected = _oracle_running_order(orders, drug)
    oracle_counts = fired_counters.snapshot()
    fired_counters.reset()
    got = running_order(orders, drug)
    # The very same order object, and the marker counter counts the same markers.
    assert got is expected
    assert fired_counters.snapshot() == oracle_counts
    fired_counters.reset()


@pytest.mark.parametrize(("case", "drug"), list(product(ORDER_LISTS, DRUGS)))
def test_has_placed_order_is_the_day_loop_scan(case: str, drug: str) -> None:
    orders = ORDER_LISTS[case]
    assert has_placed_order(orders, drug) is _oracle_running_drug(orders, drug)


def test_has_placed_order_ignores_stop_markers_unlike_running_order() -> None:
    orders = ORDER_LISTS["stopped"]
    assert has_placed_order(orders, "Heparin") is True
    assert running_order(orders, "Heparin") is None


def test_a_stopped_then_restarted_drug_has_two_courses() -> None:
    courses = [c for c in medication_courses(ORDER_LISTS["restarted and stopped again"]) if c.drug_id]
    assert [(c.drug_id, c.order_ids, c.start, c.stop_datetime) for c in courses] == [
        (drug_key("Ceftriaxone"), ("A",), T0, T0 + timedelta(hours=24)),
        (drug_key("Ceftriaxone"), ("B",), T0 + timedelta(hours=48), T0 + timedelta(hours=72)),
    ]


def test_courses_are_in_order_placed_and_a_later_order_joins_the_running_course() -> None:
    courses = medication_courses(ORDER_LISTS["several drugs interleaved"])
    assert [(c.drug_id, c.order_ids, c.stop_datetime is None) for c in courses] == [
        (drug_key("Heparin"), ("A",), False),
        (drug_key("Aspirin"), ("B",), False),
        (drug_key("Apixaban"), ("C",), True),
        (drug_key("Aspirin"), ("D",), True),
        (drug_key("Uncatalogued Remedy 1 tab"), ("E",), True),
    ]
    joined = medication_courses(ORDER_LISTS["later order runs"])
    assert [c.order_ids for c in joined] == [("A", "B")]


def test_a_course_is_built_only_from_placed_medication_orders() -> None:
    for case in ("not placed", "not a medication"):
        courses = medication_courses(ORDER_LISTS[case])
        assert [(c.order_ids, c.stop_datetime) for c in courses] == [(("B",), None)]
