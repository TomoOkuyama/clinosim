"""Issue #4015: no dose of an order is charted after a stop marker of its drug.

A disease-course ``stop:`` entry (``_stop_archetype_medications``) and the stroke
antithrombotic plan (aspirin until the anticoagulant starts) write a
``DISCONTINUE:`` stop marker, but only the markers a complication wrote
(``-COMPHOLD-``) used to cut the doses already charted for the rest of the stay,
so the stopped drug went on being given until discharge. Every stop marker now
ends the orders of its drug placed before it and removes their doses from it on;
a later new order of the drug is given until its own stop.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules._shared import MED_STOP_ORDER_ID_MARKER
from clinosim.modules.order.supersede import drop_doses_after_stop
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay  # noqa: F401

pytestmark = pytest.mark.unit


def _order(order_id: str, name: str, at) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        frequency="daily",
        frequency_per_day=1,
    )


def _marker(order_id: str, name: str, at) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name=f"DISCONTINUE: {name}",
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def _dose(order: Order, at) -> MedicationAdministration:
    return MedicationAdministration(order_id=order.order_id, drug_name=order.display_name, scheduled_datetime=at)


def test_a_disease_course_stop_cuts_the_doses_charted_after_it() -> None:
    stay = _stay("japan")
    cefmetazole = _order("ORD-E1-ADM-M01", "Cefmetazole 1g IV q12h", ADMIT)
    run = _run([cefmetazole])
    dl._stop_archetype_medications(stay, run, 1, {"stop": ["Cefmetazole"]})
    (marker,) = [o for o in run.orders if MED_STOP_ORDER_ID_MARKER in o.order_id]
    stop = marker.ordered_datetime
    before, at, after = (_dose(cefmetazole, stop + timedelta(hours=h)) for h in (-2, 0, 10))
    assert drop_doses_after_stop(run.orders, [before, at, after]) == [before]
    assert cefmetazole.end_datetime == stop


def test_the_antithrombotic_plan_stop_ends_the_aspirin_at_its_time() -> None:
    aspirin = _order("ORD-E1-ANTITHR-D1-Aspirin-MAINT", "Aspirin 100mg PO daily", ADMIT + timedelta(days=1))
    stop = ADMIT + timedelta(days=4, hours=10)
    marker = _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D4-AT0-Aspirin", "Aspirin", stop)
    other = _order("ORD-E1-HM-01", "Amlodipine 5mg PO daily", ADMIT)
    doses = [_dose(aspirin, stop - timedelta(hours=2)), _dose(aspirin, stop + timedelta(days=1))]
    kept = drop_doses_after_stop([aspirin, marker, other], [*doses, _dose(other, stop + timedelta(days=1))])
    assert [m.order_id for m in kept] == [aspirin.order_id, other.order_id]
    assert aspirin.end_datetime == stop and other.end_datetime is None


def test_a_new_order_after_the_stop_runs_until_its_own_stop() -> None:
    first = _order("ORD-E1-ADM-M01", "Ceftriaxone 2g IV daily", ADMIT)
    stop1 = ADMIT + timedelta(days=2, hours=10)
    again = _order("ORD-E1-START-D4-Ceftriax", "Ceftriaxone 2g IV daily", ADMIT + timedelta(days=4, hours=10))
    stop2 = ADMIT + timedelta(days=7, hours=10)
    orders = [
        first,
        _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D2-0-Ceftriax", "Ceftriaxone", stop1),
        again,
        _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D7-0-Ceftriax", "Ceftriaxone", stop2),
    ]
    doses = [_dose(first, stop1 - timedelta(hours=1)), _dose(first, stop1 + timedelta(days=1))]
    doses += [_dose(again, stop1 + timedelta(days=2, hours=1)), _dose(again, stop2 + timedelta(hours=1))]
    kept = drop_doses_after_stop(orders, doses)
    assert kept == [doses[0], doses[2]]
    assert (first.end_datetime, again.end_datetime) == (stop1, stop2)


def test_an_order_placed_with_its_stop_is_not_cut() -> None:
    order = _order("ORD-E1-START-D2-Ceftriax", "Ceftriaxone 2g IV daily", ADMIT + timedelta(days=2, hours=10))
    marker = _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D2-0-Ceftriax", "Ceftriaxone", order.ordered_datetime)
    dose = _dose(order, order.ordered_datetime + timedelta(hours=1))
    assert drop_doses_after_stop([order, marker], [dose]) == [dose]
    assert order.end_datetime is None


def test_a_one_time_dose_and_a_finished_course_keep_their_own_end() -> None:
    loading = _order("ORD-E1-ANTITHR-D1-Aspirin", "Aspirin 300mg PO once", ADMIT)
    loading.single_dose, loading.frequency = True, "once"
    course = _order("ORD-E1-ADM-M01", "Cefazolin 2g IV q8h x2 days", ADMIT)
    course.duration_days = 2
    stop = ADMIT + timedelta(days=4, hours=10)
    markers = [
        _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D4-AT0-Aspirin", "Aspirin", stop),
        _marker(f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D4-0-Cefazoli", "Cefazolin", stop),
    ]
    doses = [_dose(loading, ADMIT + timedelta(hours=1)), _dose(course, ADMIT + timedelta(days=1))]
    assert drop_doses_after_stop([loading, course, *markers], doses) == doses
    assert loading.end_datetime is None and course.end_datetime is None
