"""Issue #4083: an escalation that repeats a running order is not written.

On hospital day 3 the escalation step (``daily_loop._escalate_treatment``)
wrote the protocol's escalation antibiotic even when the archetype's day-3
treatment change had just ordered the same drug at the same dose, route and
frequency, at the same time. The second order changed nothing: the
same-time duplicate rule of the supersede pass cancelled it and removed its
doses, and the FHIR export folded its request into the first one. The
escalation now writes no order that repeats a running order exactly; a
running order of the same drug at another dose, route or frequency is a real
change and is still written. The escalation's probability draw is taken
before the check, so the stay's random stream is unchanged.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from clinosim import determinism
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import repeats_order
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay

pytestmark = pytest.mark.unit

DAY = 3


def _running(name: str, route: str = "IV", order_id: str = "ORD-E1-START-D3-Piperaci") -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        route=route,
        status=OrderStatus.PLACED,
        ordered_datetime=ADMIT.replace(hour=19),
    )


def _escalations(run) -> list[Order]:
    return [o for o in run.orders if "-ESC-" in o.order_id]


def test_an_escalation_that_repeats_the_running_order_is_not_written() -> None:
    # US bacterial pneumonia escalates to piperacillin / tazobactam 4.5g IV q6h.
    stay, run = _stay(), _run(orders=[_running("Piperacillin/Tazobactam 4.5g IV q6h")])
    dl._escalate_treatment(stay, run, DAY)
    assert _escalations(run) == []
    assert [o.order_id for o in run.orders] == ["ORD-E1-START-D3-Piperaci"]


def test_an_escalation_of_a_running_drug_at_another_dose_is_written() -> None:
    stay, run = _stay(), _run(orders=[_running("Piperacillin/Tazobactam 3.375g IV q6h")])
    dl._escalate_treatment(stay, run, DAY)
    (esc,) = _escalations(run)
    assert esc.display_name == "Piperacillin/Tazobactam 4.5g IV q6h"


def test_an_escalation_without_a_running_order_is_written() -> None:
    stay, run = _stay(), _run()
    dl._escalate_treatment(stay, run, DAY)
    assert [o.display_name for o in _escalations(run)] == ["Piperacillin/Tazobactam 4.5g IV q6h"]


def test_a_stopped_order_is_not_a_running_order() -> None:
    stopped = replace(_running("Piperacillin/Tazobactam 4.5g IV q6h"), status=OrderStatus.STOPPED)
    stay, run = _stay(), _run(orders=[stopped])
    dl._escalate_treatment(stay, run, DAY)
    assert len(_escalations(run)) == 1


def test_the_probability_draw_is_taken_whether_or_not_the_order_is_written() -> None:
    # US urinary tract infection: meropenem (p 0.4), then piperacillin / tazobactam (p 0.2).
    def draws_after(orders: list[Order]) -> float:
        stay, run = _stay(), _run(orders=orders)
        stay.protocol = load_disease_protocol("urinary_tract_infection")
        stay.rng = determinism.default_rng(7)
        dl._escalate_treatment(stay, run, DAY)
        return float(stay.rng.random())

    running = [_running("Meropenem 1g IV q8h", order_id="ORD-E1-START-D3-Meropene")]
    assert draws_after(running) == draws_after([])


def test_repeats_order_compares_drug_dose_route_and_frequency() -> None:
    order = _running("Meropenem 1g IV q8h")
    assert repeats_order(_running("Meropenem 1g IV q8h"), order)
    assert not repeats_order(_running("Meropenem 2g IV q8h"), order)
    assert not repeats_order(_running("Meropenem 1g IV q12h"), order)
    assert not repeats_order(_running("Meropenem 1g PO q8h", route="PO"), order)
    assert not repeats_order(_running("Imipenem 1g IV q8h"), order)
    assert order.dose_quantity is None, "the comparison does not change the orders"
