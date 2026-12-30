"""Issue #4095: a planned oral step-down written with its IV course is a sequence.

The IV PPI course of a gastrointestinal bleed (``IV_PPI``, 3 days) and its oral
step-down (Issue #3896) are written at the same time; the oral order states a
later start (``administration_start``, the end of the IV course). Two orders of one
drug written together whose stated administration periods do not overlap are
a sequence: neither is cancelled, and the oral order records the IV course as
its prior order. Orders of one drug written together whose periods overlap
are still duplicates (Issue #2983).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.supersede import enrich_supersede_orders
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ONSET = datetime(2024, 6, 17, 13, 0)


def _order(order_id: str, name: str, route: str, frequency: str, **fields) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id="omeprazole",
        ordered_datetime=ONSET,
        status=OrderStatus.PLACED,
        route=route,
        frequency=frequency,
        **fields,
    )


def _doses(order: Order, start: datetime, n: int, every_h: int) -> list[MedicationAdministration]:
    return [
        MedicationAdministration(
            order_id=order.order_id,
            drug_name=order.display_name,
            scheduled_datetime=start + timedelta(hours=every_h * i),
            actual_datetime=start + timedelta(hours=every_h * i),
        )
        for i in range(n)
    ]


def _run(orders: list[Order], mars: list[MedicationAdministration]) -> SimpleNamespace:
    rec = SimpleNamespace(orders=orders, medication_administrations=mars, encounters=[])
    enrich_supersede_orders(SimpleNamespace(records=[rec]))
    return rec


def _iv_course() -> Order:
    return _order("IV", "Omeprazole 8mg/h IV", "IV", "continuous", duration_days=3)


def test_the_oral_step_down_after_the_iv_course_is_kept_with_its_doses() -> None:
    iv = _iv_course()
    oral = _order(
        "PO",
        "Omeprazole 20mg PO daily",
        "PO",
        "DAILY",
        duration_days=11,
        administration_start=ONSET + timedelta(days=3),
    )
    iv_doses = _doses(iv, ONSET + timedelta(hours=3), 14, 4)  # last on day 3 of the course
    oral_doses = _doses(oral, ONSET + timedelta(days=4, hours=-5), 6, 24)  # 08:00, the first slot after the start
    rec = _run([iv, oral], iv_doses + oral_doses)
    assert [iv.status, oral.status] == [OrderStatus.PLACED, OrderStatus.PLACED]
    assert rec.medication_administrations == iv_doses + oral_doses
    # The step-down continues the IV course: one running order per drug.
    assert oral.prior_order_id == "IV"


def test_the_sequence_is_read_from_the_stated_periods_not_the_list_order() -> None:
    iv = _iv_course()
    oral = _order(
        "PO",
        "Omeprazole 20mg PO daily",
        "PO",
        "DAILY",
        duration_days=11,
        administration_start=ONSET + timedelta(days=3),
    )
    _run([oral, iv], _doses(iv, ONSET, 3, 8))
    assert [iv.status, oral.status] == [OrderStatus.PLACED, OrderStatus.PLACED]
    assert (oral.prior_order_id, iv.prior_order_id) == ("IV", "")


def test_a_true_same_time_duplicate_is_still_cancelled() -> None:
    first = _order("O1", "Omeprazole 20mg PO daily", "PO", "DAILY")
    second = _order("O2", "Omeprazole 20mg PO daily", "PO", "DAILY")
    rec = _run([first, second], _doses(first, ONSET, 3, 24) + _doses(second, ONSET, 3, 24))
    assert [first.status, second.status] == [OrderStatus.PLACED, OrderStatus.CANCELLED]
    assert {m.order_id for m in rec.medication_administrations} == {"O1"}


def test_an_oral_order_starting_inside_the_iv_course_is_still_a_duplicate() -> None:
    iv = _iv_course()
    oral = _order(
        "PO",
        "Omeprazole 20mg PO daily",
        "PO",
        "DAILY",
        duration_days=11,
        administration_start=ONSET + timedelta(days=2),
    )
    rec = _run([iv, oral], _doses(iv, ONSET, 9, 8) + _doses(oral, ONSET + timedelta(days=2), 2, 24))
    assert [iv.status, oral.status] == [OrderStatus.PLACED, OrderStatus.CANCELLED]
    assert {m.order_id for m in rec.medication_administrations} == {"IV"}


def test_an_open_ended_first_order_overlaps_every_later_start() -> None:
    iv = _order("IV", "Omeprazole 8mg/h IV", "IV", "continuous")  # no stated course
    oral = _order(
        "PO",
        "Omeprazole 20mg PO daily",
        "PO",
        "DAILY",
        duration_days=11,
        administration_start=ONSET + timedelta(days=3),
    )
    _run([iv, oral], _doses(iv, ONSET, 9, 8))
    assert [iv.status, oral.status] == [OrderStatus.PLACED, OrderStatus.CANCELLED]


def test_a_step_down_planned_after_the_discharge_never_began_and_is_removed() -> None:
    # The stay ends on day 2 of the IV course: the oral step-down, kept as the
    # sequence's second order, was never started; closing it at the discharge
    # would give it an end before its own start.
    iv = _iv_course()
    oral = _order(
        "PO",
        "Omeprazole 20mg PO daily",
        "PO",
        "DAILY",
        duration_days=11,
        administration_start=ONSET + timedelta(days=3),
    )
    stay = SimpleNamespace(
        encounter_id="E1", encounter_type="inpatient", status="completed", discharge_datetime=ONSET + timedelta(days=2)
    )
    rec = SimpleNamespace(orders=[iv, oral], medication_administrations=_doses(iv, ONSET, 6, 8), encounters=[stay])
    enrich_supersede_orders(SimpleNamespace(records=[rec]))
    assert iv.status == OrderStatus.PLACED and iv.end_datetime == ONSET + timedelta(hours=40)
    assert rec.orders == [iv]  # Issue #4764: the discharge prescription carries the oral drug


def test_a_stated_stop_ends_the_first_period() -> None:
    # A lead-in written with its stated stop (``administration_end``, Issue
    # #4088) ends there; the oral order from that time follows it.
    iv = _order("IV", "Omeprazole 8mg/h IV", "IV", "continuous", administration_end=ONSET + timedelta(days=3))
    oral = _order(
        "PO", "Omeprazole 20mg PO daily", "PO", "DAILY", administration_start=ONSET + timedelta(days=3, hours=4)
    )
    late = _order("IV", "Omeprazole 8mg/h IV", "IV", "continuous", administration_end=ONSET + timedelta(days=4))
    oral_2 = _order(
        "PO2", "Omeprazole 20mg PO daily", "PO", "DAILY", administration_start=ONSET + timedelta(days=3, hours=4)
    )
    _run([iv, oral], _doses(iv, ONSET, 9, 8))
    _run([late, oral_2], _doses(late, ONSET, 12, 8))
    assert [iv.status, oral.status, oral.prior_order_id] == [OrderStatus.PLACED, OrderStatus.PLACED, "IV"]
    assert [late.status, oral_2.status] == [OrderStatus.PLACED, OrderStatus.CANCELLED]
