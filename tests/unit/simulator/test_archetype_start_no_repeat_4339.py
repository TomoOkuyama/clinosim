"""Issue #4339: an archetype start that repeats the running order of its drug is not placed.

A disease-course archetype's ``start:`` entry (``daily_loop._start_archetype_treatments``)
placed its drug even when the admission orders, or the same start one day
earlier (the archetype day jitter), already ran that drug at the same dose,
dose unit, route and frequency: one stay carried two or three identical orders
of one drug. A start is now compared with the running order of its drug as
both are placed (renal dose decided), as the day-3 escalation is (Issue #4083),
and a repeat is not placed. A start of the drug at another regimen is a change
and is placed as before; a rate or dose change of the running order
(``adjusts_active``) is always placed.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.fired_counters import reset, snapshot
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit

_SKIPPED = "archetype.start.repeat_of_running_order_skipped"


def _admission(drug: str, dose: str) -> Order:
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-ADM-{drug[:8]}",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=ADMIT,
        ordered_by="DR1",
    )
    return order


def _start(drug: str, dose: str) -> dict:
    return {"start": {"us": [{"drug_id": drug, "dose": dose}]}}


def _ids(run) -> list[str]:
    return [o.order_id for o in run.orders]


def test_a_start_that_repeats_the_running_order_is_not_placed() -> None:
    stay, run = _stay(), _run([_admission("meropenem", "1g IV q8h")])
    reset()
    dl._start_archetype_treatments(stay, run, 3, _start("meropenem", "1g IV q8h"))
    assert _ids(run) == ["ORD-E1-ADM-meropene"]
    assert snapshot().get(_SKIPPED) == 1


def test_the_same_start_on_the_next_day_is_not_placed_again() -> None:
    """The archetype day jitter fires one start on two consecutive days."""
    stay, run = _stay(), _run()
    dl._start_archetype_treatments(stay, run, 3, _start("meropenem", "1g IV q8h"))
    dl._start_archetype_treatments(stay, run, 4, _start("meropenem", "1g IV q8h"))
    assert _ids(run) == ["ORD-E1-START-D3-Meropene"]


def test_a_start_of_the_running_drug_at_another_dose_is_placed() -> None:
    stay, run = _stay(), _run([_admission("meropenem", "1g IV q8h")])
    reset()
    dl._start_archetype_treatments(stay, run, 3, _start("meropenem", "2g IV q8h"))
    assert _ids(run) == ["ORD-E1-ADM-meropene", "ORD-E1-START-D3-Meropene"]
    assert snapshot().get(_SKIPPED) is None


def test_a_start_of_a_drug_that_was_stopped_is_placed() -> None:
    from clinosim.types.encounter import OrderStatus, OrderType

    stop = Order(
        order_id="ORD-E1-STOP-D2-0-Meropene",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="DISCONTINUE: Meropenem",
        ordered_datetime=ADMIT + timedelta(days=2),
        status=OrderStatus.PLACED,
    )
    stay, run = _stay(), _run([_admission("meropenem", "1g IV q8h"), stop])
    dl._start_archetype_treatments(stay, run, 3, _start("meropenem", "1g IV q8h"))
    assert _ids(run)[-1] == "ORD-E1-START-D3-Meropene"


def test_the_start_is_compared_as_placed_with_its_renal_dose_decided() -> None:
    """Creatinine 4.0 (Cockcroft-Gault about 17 mL/min): the running meropenem
    was placed as 1 g q12h; the start written as "2g IV q8h" is decided to the
    same regimen and repeats it."""
    stay, run = _stay(), _run(creatinine=4.0)
    dl._start_archetype_treatments(stay, run, 2, _start("meropenem", "2g IV q8h"))
    (running,) = run.orders
    assert (running.dose_quantity, running.frequency) == (1.0, "q12h")
    reset()
    dl._start_archetype_treatments(stay, run, 3, _start("meropenem", "2g IV q8h"))
    assert _ids(run) == ["ORD-E1-START-D2-Meropene"]
    assert snapshot().get(_SKIPPED) == 1


def test_a_change_of_the_running_order_is_placed_although_it_is_given_like_it() -> None:
    """An ``adjusts_active`` entry (a heparin rate increase) copies the running
    order's dose fields, so it compares equal to it; it is a change, not a repeat."""
    stay, run = _stay(), _run([_admission("heparin", "18U/kg/h IV")])
    mod = {"start": {"us": [{"drug_id": "heparin", "dose": "increase_rate_by_20%", "adjusts_active": True}]}}
    dl._start_archetype_treatments(stay, run, 3, mod)
    assert run.orders[-1].prior_order_id == "ORD-E1-ADM-heparin"


def test_a_one_time_dose_given_again_on_a_later_day_is_placed() -> None:
    """A one-time infusion (hypertonic saline over 15 minutes) runs no course:
    the same bolus on the next day is a new dose, not a repeat."""
    stay, run = _stay(), _run()
    bolus = {
        "start": {"us": [{"drug_name": "Sodium Chloride 23.4% Injectable Solution", "dose": "30mL IV over 15min"}]}
    }
    dl._start_archetype_treatments(stay, run, 1, bolus)
    dl._start_archetype_treatments(stay, run, 2, bolus)
    assert [o.order_id[-11:] for o in run.orders] == ["D1-Sodium-C", "D2-Sodium-C"]
