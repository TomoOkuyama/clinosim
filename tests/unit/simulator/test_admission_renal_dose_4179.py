"""Issue #4179: the admission antibiotics and a complication's antibiotic are
decided like the day loop's starts, when placed, from what is known then: the
latest creatinine resulted by the order's first dose, else the patient's home
(chronic baseline) creatinine; never a creatinine resulted after the first
dose."""

from __future__ import annotations

import inspect
from datetime import timedelta

import pytest

from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.physiology.engine import baseline_creatinine
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import OrderResult
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def _admission(drug: str, dose: str, minutes: int = 30):
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-ADM-M01-{drug[:8]}",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=ADMIT + timedelta(minutes=minutes),
        ordered_by="DR1",
    )
    return order


def _creatinine(value: float, hours: float) -> OrderResult:
    return OrderResult(
        result_datetime=ADMIT + timedelta(hours=hours),
        performed_by="T",
        lab_name="Creatinine",
        value=value,
        unit="mg/dL",
        flag="",
    )


def test_an_admission_order_placed_before_the_panel_is_decided_on_the_home_creatinine() -> None:
    """The admission panel (creatinine 4.0, resulted 1 h after admission) is
    not known when the meropenem is ordered 30 minutes after admission: the
    home creatinine decides (renal reserve 0.8, about 1.0 mg/dL, no band)."""
    stay = _stay()
    order = _admission("meropenem", "2g IV q8h")
    run = _run(orders=[order], creatinine=4.0)
    dl._decide_admission_renal_doses(stay, run)
    home = baseline_creatinine(stay.patient)
    assert home is not None and home < 1.5
    assert order.renal_crcl_ml_per_minute is not None and order.renal_crcl_ml_per_minute > 50
    assert not order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (2.0, "q8h")


def test_an_admission_order_placed_after_a_result_reads_it() -> None:
    stay = _stay()
    order = _admission("meropenem", "2g IV q8h", minutes=120)
    run = _run(orders=[order], creatinine=4.0)
    dl._decide_admission_renal_doses(stay, run)
    assert order.renal_dose_adjusted and order.renal_crcl_ml_per_minute == pytest.approx(17.0, abs=0.1)
    assert (order.dose_quantity, order.frequency) == (1.0, "q12h")


def test_the_admission_decision_follows_the_first_day_results() -> None:
    """The daily loop decides the admission orders on day 0 right after the
    day's results are drawn (the results dated before each order's first dose
    are what was known when it was placed), before any later step of the day."""
    source = inspect.getsource(dl._run_daily_loop)
    results = source.index("day_results_start = _result_labs(")
    decision = source.index("_decide_admission_renal_doses(stay, run)")
    assert results < decision < source.index("respond_to_hyperkalemia(")


def test_a_complication_antibiotic_is_decided_when_placed() -> None:
    stay = _stay()
    run = _run(creatinine=4.0)
    order = _admission("meropenem", "2g IV q8h", minutes=60 * 24 * 2)
    dl._StayComplicationActions(stay, run, 2).decide_doses_at_placement([order])
    assert order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (1.0, "q12h")


def test_baseline_creatinine_follows_the_chronic_state() -> None:
    from clinosim.types.patient import ChronicCondition

    stay = _stay()
    healthy = baseline_creatinine(stay.patient)
    stay.patient.chronic_conditions = [ChronicCondition(code="N18.4", severity_score=0.8)]
    ckd = baseline_creatinine(stay.patient)
    assert healthy is not None and ckd is not None and ckd > 2 * healthy
