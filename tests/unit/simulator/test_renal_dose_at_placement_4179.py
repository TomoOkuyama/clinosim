"""Issue #4179: an antibiotic the daily loop starts is placed with its renal
dose already decided (dose, interval, name, clearance), from the creatinine
resulted by its first dose, so no step that reads the order before its first
administration sees the written dose."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.fired_counters import reset, snapshot
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def _start(drug: str, dose: str, day: int = 2):
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-START-D{day}-{drug[:8]}",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=ADMIT + timedelta(days=day, hours=10),
        ordered_by="DR1",
    )
    return order


def _placed(drug: str, dose: str, creatinine: float | None):
    stay, run = _stay(), _run(creatinine=creatinine)
    reset()
    dl._place_medication_orders(stay, run, [_start(drug, dose)])
    return run.orders[-1]


def test_a_day_loop_start_is_placed_with_its_renal_dose_decided() -> None:
    # 70-year-old man, 70 kg, creatinine 4.0: Cockcroft-Gault about 17 mL/min.
    order = _placed("meropenem", "2g IV q8h", 4.0)
    assert (order.dose_quantity, order.dose_unit, order.frequency) == (1.0, "g", "q12h")
    assert order.renal_dose_adjusted and order.renal_crcl_ml_per_minute == pytest.approx(17.0, abs=0.1)
    assert "CrCl 17" in order.clinical_intent
    assert snapshot().get("renal.antibiotic_dose.placement.decided") == 1


def test_a_start_without_a_creatinine_is_decided_on_the_home_creatinine() -> None:
    """Issue #4179: no creatinine resulted yet, the patient's home creatinine
    (renal reserve 0.8: about 1.0 mg/dL, above every band) decides."""
    order = _placed("meropenem", "2g IV q8h", None)
    assert order.renal_crcl_ml_per_minute is not None and order.renal_crcl_ml_per_minute > 50
    assert not order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (2.0, "q8h")
    assert snapshot().get("renal.antibiotic_dose.placement.home_creatinine") == 1


def test_a_start_whose_label_fixes_the_first_dose_records_the_written_first_dose() -> None:
    """US vancomycin: the order states the table dose from placement and
    records the written 15 mg/kg (70 kg: 1050 mg) as the first dose given."""
    order = _placed("vancomycin", "15mg/kg IV q8-12h", 4.0)
    assert order.renal_dose_adjusted and order.dose_unit == "mg"
    assert order.renal_first_dose == "1050mg" and order.renal_first_dose_name == "Vancomycin 15mg/kg IV q8-12h"
    assert snapshot().get("renal.antibiotic_dose.placement.first_dose_label") == 1


def test_an_escalation_that_repeats_the_decided_running_order_is_not_placed() -> None:
    """The day-3 escalation is compared with the running order of its drug as
    both are placed, renal dose decided (Issue #4083): a meropenem escalation
    whose decided regimen is the running one changes nothing and is not
    written (it used to be compared as written with a decided running order,
    placed, and cancelled as a duplicate)."""
    from types import SimpleNamespace

    stay, run = _stay(), _run(creatinine=4.0)
    dl._place_medication_orders(stay, run, [_start("meropenem", "2g IV q8h", day=3)])
    stay.protocol = SimpleNamespace(
        drugs={"escalation": {"us": [{"drug_id": "meropenem", "dose": "2g IV q8h", "route": "IV"}]}}
    )
    reset()
    dl._escalate_treatment(stay, run, 3)
    assert [o.order_id for o in run.orders] == ["ORD-E1-START-D3-meropene"]
    assert snapshot().get("escalation.repeat_of_running_order_skipped") == 1
