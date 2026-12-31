"""Issue #4340: a minor's weight-based dose is decided when the order is placed
(``order.dose_placement.decide_dose_at_placement``); the MAR generator only
charts it. A child with a renal-rule antibiotic is dosed by weight, not by
kidney function (the order of application: the child dose, renal dose
skipped)."""

from __future__ import annotations

import inspect
from datetime import timedelta

import numpy as np
import pytest

from clinosim.modules.order import mar
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.order.pediatric_dose import ChildDosing
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit

CHILD = ChildDosing(48, 16.0, "us")  # a 4-year-old of 16 kg: ceftriaxone 50 mg/kg = 800 mg


def _order(drug: str = "ceftriaxone", dose: str = "2g IV q24h", suffix: str = "A"):
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-START-{suffix}",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=ADMIT + timedelta(hours=2),
        ordered_by="DR1",
    )
    return order


def test_a_childs_order_carries_the_weight_dose_right_after_placement() -> None:
    stay, run = _stay(), _run()
    stay.child = CHILD
    order = _order()
    placed = dl._place_medication_orders(stay, run, [order])
    assert placed == [order]
    assert (order.dose_quantity, order.dose_unit) == (800.0, "mg")


def test_an_adult_order_is_not_redosed_by_weight() -> None:
    stay, run = _stay(), _run()
    order = _order()
    dl._place_medication_orders(stay, run, [order])
    assert (order.dose_quantity, order.dose_unit) == (2.0, "g")


def test_a_child_with_a_renal_rule_antibiotic_is_dosed_by_weight_and_not_renally() -> None:
    stay, run = _stay(), _run(creatinine=4.0)
    stay.child = CHILD
    order = _order("meropenem", "2g IV q8h", "B")
    dl._place_medication_orders(stay, run, [order])
    assert (order.dose_quantity, order.dose_unit) == (320.0, "mg")
    assert not order.renal_dose_adjusted and order.renal_crcl_ml_per_minute is None


def test_admission_orders_of_a_child_are_dosed_at_the_admission_decision() -> None:
    stay = _stay()
    stay.child = CHILD
    order = _order(suffix="C")
    run = _run(orders=[order])
    dl._decide_admission_renal_doses(stay, run)
    assert order.dose_quantity == 800.0


def test_a_complication_order_of_a_child_is_dosed_when_placed() -> None:
    stay, run = _stay(), _run()
    stay.child = CHILD
    order = _order(suffix="D")
    dl._StayComplicationActions(stay, run, 2).decide_doses_at_placement([order])
    assert order.dose_quantity == 800.0


def test_the_mar_charts_an_order_without_changing_its_dose() -> None:
    stay = _stay()
    order = _order(suffix="E")
    before = (order.dose_quantity, order.dose_unit, order.display_name)
    doses = mar.generate_mar(
        stay.patient,
        [order],
        0,
        ADMIT,
        roster=StaffRoster(),
        rng=np.random.default_rng(1),
        child=CHILD,
    )
    assert (order.dose_quantity, order.dose_unit, order.display_name) == before
    assert doses  # charted, and the per-kg dose is given per kg of the charted weight


def test_the_mar_and_the_loop_end_no_longer_redose() -> None:
    assert "dose_orders_for_child" not in inspect.getsource(mar)
    assert "dose_orders_for_child" not in inspect.getsource(dl)
