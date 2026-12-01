"""Issue #4341: an antibiotic ordered on admission is named with its regimen,
as the antibiotics the day loop starts are ("Meropenem 500mg IV q12h"), so a
note's medication list states every antibiotic the same way."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.order.engine import protocol_medication_orders, regimen_order_name
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def _orders(spec: dict, country: str = "us", minutes: int = 120):
    return protocol_medication_orders(
        spec,
        order_id="ORD-E1-ADM-M01",
        encounter_id="E1",
        patient_id="P1",
        country=country,
        ordered_datetime=ADMIT + timedelta(minutes=minutes),
        ordered_by="DR1",
    )


def test_the_naming_rule_is_the_drug_then_its_written_dose() -> None:
    assert regimen_order_name("Meropenem", "500mg IV q12h") == "Meropenem 500mg IV q12h"
    assert regimen_order_name("Meropenem", "") == "Meropenem"


def test_an_admission_antibiotic_is_named_with_its_regimen() -> None:
    (order,) = _orders({"drug_id": "piperacillin_tazobactam", "dose": "4.5g IV q6h"})
    assert order.display_name == "Piperacillin/Tazobactam 4.5g IV q6h"
    assert (order.dose_quantity, order.frequency) == (4.5, "Q6H")


def test_an_admission_antibiotic_is_named_as_the_day_loop_names_it() -> None:
    """The daily loop's archetype start names an order ``<drug> <dose>``."""
    spec = {"drug_id": "meropenem", "dose": "1g IV q8h"}
    (order,) = _orders(spec)
    assert order.display_name == f"Meropenem {spec['dose']}"


def test_a_drug_that_is_not_an_antibiotic_keeps_its_drug_name() -> None:
    (order,) = _orders({"drug_id": "famotidine", "dose": "20mg IV q12h"})
    assert order.display_name == "Famotidine"


def test_the_renal_dose_decided_at_placement_is_in_the_name() -> None:
    """Creatinine 4.0 resulted before the first dose: the piperacillin/
    tazobactam is placed at the renal regimen, and its name states that
    regimen, not the written one."""
    stay = _stay()
    (order,) = _orders({"drug_id": "piperacillin_tazobactam", "dose": "4.5g IV q6h"}, minutes=180)
    run = _run(orders=[order], creatinine=4.0)
    dl._decide_admission_renal_doses(stay, run)
    assert order.renal_dose_adjusted
    assert order.display_name == f"Piperacillin/Tazobactam {order.dose_quantity:g}g IV {order.frequency.lower()}"


def test_a_label_fixed_first_dose_keeps_the_written_regimen_name() -> None:
    """A US vancomycin keeps its written first dose (label): the first-dose
    name states the regimen that was written, the order the adjusted one."""
    stay = _stay()
    (order,) = _orders({"drug_id": "vancomycin", "dose": "1g IV q12h"}, minutes=180)
    run = _run(orders=[order], creatinine=4.0)
    dl._decide_admission_renal_doses(stay, run)
    assert order.renal_dose_adjusted
    assert order.renal_first_dose_name == "Vancomycin 1g IV q12h"
    assert order.display_name != order.renal_first_dose_name
    assert order.display_name.startswith("Vancomycin ")


def test_the_loading_and_maintenance_antibiotic_orders_each_state_their_dose() -> None:
    loading, maintenance = _orders({"drug_id": "vancomycin", "dose": "25mg/kg IV loading, then 15mg/kg IV q12h"})
    assert loading.display_name == "Vancomycin 25mg/kg IV"
    assert maintenance.display_name == "Vancomycin 15mg/kg IV q12h"
