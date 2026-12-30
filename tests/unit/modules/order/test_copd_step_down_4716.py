"""Issue #4716: the IV ceftriaxone a COPD course archetype starts is stepped down to the oral drug.

The course is not an admission order: the ``dip_then_recovery`` archetype starts it, so the entry that
names the step-down is in ``drugs.antibiotics_if_infectious``.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.antibiotic_step_down import (
    load_antibiotic_step_down_rules,
    meets_criteria,
    step_down_courses,
    step_down_orders,
)
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import Order, OrderStatus, OrderType, VitalSignRecord

pytestmark = pytest.mark.unit

_DAY3 = datetime(2026, 3, 5)


def _course(order_id: str) -> Order:
    return Order(
        order_id=order_id,
        patient_id="P1",
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        drug_id="ceftriaxone",
        display_name="ceftriaxone 1g IV daily",
        route="IV",
        frequency_per_day=1,
        ordered_datetime=_DAY3 - timedelta(hours=14),
        status=OrderStatus.PLACED,
    )


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_archetype_started_course_steps_down_to_the_oral_drug(country: str) -> None:
    drugs = load_disease_protocol("copd_exacerbation").drugs
    orders = [_course("ORD-E1-START-D2-ceftriax")]
    courses, companions = step_down_courses(orders, drugs, country, "E1", _DAY3)
    assert not companions
    ((course, entry),) = courses
    assert entry["step_down_criteria"] == "copd_oral_switch"
    (po,) = step_down_orders(course, entry, drugs, country, _DAY3, encounter_id="E1", patient_id="P1", ordered_by="DR1")
    assert (po.drug_id, po.route, po.prior_order_id) == ("amoxicillin_clavulanate", "PO", course.order_id)


def test_a_course_of_another_origin_is_not_taken_up() -> None:
    drugs = load_disease_protocol("copd_exacerbation").drugs
    orders = [_course("ORD-E1-ADM-ceftriax")]
    assert step_down_courses(orders, drugs, "us", "E1", _DAY3) == ([], [])


@pytest.mark.parametrize(
    "kw",
    [
        {"temperature_celsius": 37.2},
        {"heart_rate": 100},
        {"respiratory_rate": 24},
        {"systolic_bp": 90},
        {"spo2": 90.0},
        {"consciousness_level": "V"},
    ],
)
def test_the_limits_are_the_strict_ones_of_the_review(kw: dict) -> None:
    base = {
        "temperature_celsius": 37.1,
        "heart_rate": 99,
        "respiratory_rate": 23,
        "systolic_bp": 91,
        "spo2": 90.1,
        "on_supplemental_oxygen": True,
        "consciousness_level": "A",
    }
    at = _DAY3 - timedelta(hours=3)
    assert meets_criteria("copd_oral_switch", [VitalSignRecord(recorded_datetime=at, **base)], _DAY3, oral_intake=True)
    assert not meets_criteria(
        "copd_oral_switch", [VitalSignRecord(recorded_datetime=at, **{**base, **kw})], _DAY3, oral_intake=True
    )
    assert not load_antibiotic_step_down_rules().criteria["copd_oral_switch"].room_air


def test_the_oral_days_given_and_prescribed_add_up_to_the_course() -> None:
    """The dose given on the discharge day counts: the prescription holds only the days left after it."""
    dataset = run_forced(
        ForcedScenario(disease_id="copd_exacerbation", country="JP", count=60, archetype="dip_then_recovery"),
        SimulatorConfig(country="JP", random_seed=42),
    )
    checked = 0
    for record in dataset.patients:
        oral = {o.order_id for o in record.orders if o.order_id.endswith("-STEPDOWN")}
        resumed = any("-RESUMED-" in o.order_id for o in record.orders)
        if not oral or resumed or record.discharge_prescription is None:
            continue
        days = {m.scheduled_datetime.date() for m in record.medication_administrations if m.order_id in oral}
        prescribed = sum(
            item["duration_days"]
            for item in record.discharge_prescription.items
            if item.get("drug_id") == "amoxicillin_clavulanate"
        )
        assert len(days) + prescribed == 5, record.patient.patient_id
        checked += 1
    assert checked
