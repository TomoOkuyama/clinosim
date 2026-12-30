"""A child's unknown-condition stay is dosed by weight (Issue #4427).

The supportive orders of an unknown-condition stay (acetaminophen, a
maintenance normal saline) are written at adult doses. Every other inpatient
path decides a minor's dose by the weight charted at admission when the order
is placed (``dose_placement.decide_dose_at_placement``, Issues #3004, #4340);
the unknown-condition stay placed the orders with the renal decision only, so
an 8-year-old was given acetaminophen 500 mg and saline at 80 mL/h. The orders
now go through the same placement decision.
"""

from __future__ import annotations

from functools import cache

import pytest

from clinosim.modules.order.pediatric_dose import ChildDosing, child_dosing, maintenance_fluid_ml_per_h
from clinosim.types.encounter import Order, OrderType
from clinosim.types.output import CIFPatientRecord
from tests.refactor_corpus.run_corpus import _unknown_condition_dataset

pytestmark = pytest.mark.unit


@cache
def _unknown_condition_stay(country: str, age: int) -> CIFPatientRecord:
    """A fever of unknown origin of a boy aged ``age`` admitted on 2024-06-15, built by the corpus helper (seed 42)."""
    scenario = {"pattern": "fever_unknown", "patient": {"age": age, "sex": "M"}, "admitted": "2024-06-15"}
    (record,) = _unknown_condition_dataset(scenario, country).patients
    return record


def _child(record: CIFPatientRecord, country: str) -> ChildDosing:
    enc = record.encounters[0]
    child = child_dosing(record.patient, enc.encounter_id, enc.admission_datetime, country)
    assert child is not None and child.age_months == 8 * 12 + 5
    return child


def _supportive(record: CIFPatientRecord, drug: str) -> Order:
    (order,) = [
        o
        for o in record.orders
        if o.order_type == OrderType.MEDICATION and "-ADM-M" in o.order_id and drug in o.display_name
    ]
    return order


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_childs_acetaminophen_is_15_mg_per_kg_of_the_charted_weight(country: str) -> None:
    record = _unknown_condition_stay(country, 8)
    child = _child(record, country)
    order = _supportive(record, "Acetaminophen")
    computed = min(15 * child.weight_kg, 1000, 500)
    assert computed < 500  # an 8-year-old's weight-based dose is below the adult tablet
    assert order.dose_unit == "mg"
    assert order.dose_quantity == pytest.approx(computed, rel=0.05)  # rounded to a measurable dose (Issue #5344)
    expected = f"{order.dose_quantity:g}"
    assert order.display_name.startswith(f"Acetaminophen {expected}mg")


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_childs_maintenance_saline_runs_at_the_holliday_segar_rate(country: str) -> None:
    record = _unknown_condition_stay(country, 8)
    child = _child(record, country)
    order = _supportive(record, "NS")
    rate = maintenance_fluid_ml_per_h(child.weight_kg)
    assert rate < 80
    assert (order.dose_quantity, order.dose_unit) == (rate, "mL/h")
    mars = [m for m in record.medication_administrations if m.order_id == order.order_id]
    assert mars
    assert all(m.dose == f"{float(rate)}mL/h CONTINUOUS" for m in mars), {m.dose for m in mars}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_an_adults_supportive_orders_keep_the_written_doses(country: str) -> None:
    record = _unknown_condition_stay(country, 55)
    acetaminophen = _supportive(record, "Acetaminophen")
    saline = _supportive(record, "NS")
    assert (acetaminophen.dose_quantity, acetaminophen.dose_unit) == (500, "mg")
    assert (saline.dose_quantity, saline.dose_unit) == (80, "mL/h")
    assert saline.display_name == "NS 80mL/h"
    # Named without the category, the fluid is still given by infusion (Issue #4398).
    assert saline.route == "IV"
