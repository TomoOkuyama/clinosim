"""Issue #4270: a home medication a disease protocol holds on admission stops
being in effect by the washout rule of a stopped order (Issue #4178).

The admission hold writes a stop marker at the admission time (reason
``admission_hold``) and orders nothing of the drug. The marker ends no course of
the stay, so it ends the course the patient was on before admission: the drug
stays in effect from the admission day (the stop day) until its washout is
over, and its effect falls linearly over that washout. The simulator and the
FHIR reference range read the same decision.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.codes.drugs import is_same_drug
from clinosim.modules.observation.engine import (
    load_medication_effect_washout_days,
    medication_effect_share,
    medication_name,
    medications_in_effect,
)
from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, stop_marker_order
from clinosim.modules.output.fhir_r4.labs.observations import _medications_on_result_day
from clinosim.modules.physiology.engine import medication_flags_from_context
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2026, 3, 1)
ADMISSION_TIME = datetime(2026, 3, 1, 14, 30)


def _admission_hold(drug_name: str = "Warfarin") -> Order:
    return stop_marker_order(
        drug_name,
        stops_order_id="",
        stop_reason=STOP_REASON_ADMISSION_HOLD,
        encounter_id="E1",
        day=0,
        label="AH0",
        patient_id="P1",
        ordered_datetime=ADMISSION_TIME,
        urgency="routine",
        clinical_intent="held",
        clinical_intent_ja="休薬",
    )


def _order(order_id: str, name: str, day: int, drug_id: str) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=datetime(2026, 3, 1 + day, 9, 0),
    )


def _on_warfarin(meds: list) -> bool:
    # In effect (the drug acts on the INR value); since Issue #4280 a drug in its
    # washout no longer sets the therapeutic range, so the range is no proxy.
    return any(is_same_drug(medication_name(m), "warfarin") for m in meds)


HOME = [HomeMedication(drug_name="Warfarin", dose="3mg"), HomeMedication(drug_name="Amlodipine", dose="5mg")]


def test_held_home_warfarin_counts_until_the_washout_ends_and_not_after() -> None:
    orders = [_order("o1", "Amlodipine", 0, "amlodipine"), _admission_hold()]
    washout = load_medication_effect_washout_days()["warfarin"]
    for day in range(0, washout):
        assert _on_warfarin(medications_in_effect(HOME, orders, ADMIT, day)), day
    for day in (washout, washout + 10):
        assert [m.drug_name for m in medications_in_effect(HOME, orders, ADMIT, day)] == ["Amlodipine"], day


def test_effect_falls_linearly_from_the_admission_day() -> None:
    # The stop day is the admission day: the last home dose was taken before
    # admission, so the admission INR carries the full effect.
    orders = [_admission_hold()]
    washout = load_medication_effect_washout_days()["warfarin"]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 0) == 1.0
    for k in range(1, washout):
        assert medication_effect_share("warfarin", HOME, orders, ADMIT, k) == pytest.approx(1 - k / washout)
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, washout) == 0.0


def test_a_course_begun_in_the_stay_after_the_hold_is_in_effect_again() -> None:
    restart = 8
    orders = [_admission_hold(), _order("o2", "Warfarin 3mg PO daily", restart, "warfarin")]
    washout = load_medication_effect_washout_days()["warfarin"]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 2) == pytest.approx(1 - 2 / washout)
    assert medications_in_effect(HOME[:1], orders, ADMIT, restart - 1) == []
    # Issue #4274: the new course rises over the onset from none (the washout
    # is over), so it is in effect from the day after its order day.
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, restart) == 0.0
    assert medications_in_effect(HOME[:1], orders, ADMIT, restart) == []
    assert _on_warfarin(medications_in_effect(HOME[:1], orders, ADMIT, restart + 1))


def test_a_marker_that_ends_a_course_of_the_stay_keeps_the_rule_of_4178() -> None:
    # Home warfarin continued in hospital and stopped on day 3: the stop day is
    # the marker's day, not the admission day.
    order = _order("o1", "Warfarin", 0, "warfarin")
    marker = stop_marker_order(
        "Warfarin",
        stops_order_id="o1",
        stop_reason="complication_hold",
        encounter_id="E1",
        day=3,
        label="0",
        patient_id="P1",
        ordered_datetime=datetime(2026, 3, 4, 13, 0),
        urgency="urgent",
        clinical_intent="bleed",
        clinical_intent_ja="出血",
    )
    washout = load_medication_effect_washout_days()["warfarin"]
    assert medication_effect_share("warfarin", HOME, [order, marker], ADMIT, 3) == 1.0
    assert medication_effect_share("warfarin", HOME, [order, marker], ADMIT, 4) == pytest.approx(1 - 1 / washout)


def test_physiology_flags_carry_the_fading_effect_of_the_held_drug() -> None:
    patient = SimpleNamespace(current_medications=HOME, patient_id="P1")
    orders = [_admission_hold()]
    washout = load_medication_effect_washout_days()["warfarin"]
    day0 = medication_flags_from_context(patient, orders, ADMIT, 0)
    assert day0["on_warfarin"] is True and day0["warfarin_effect"] == 1.0
    day2 = medication_flags_from_context(patient, orders, ADMIT, 2)
    assert day2["on_warfarin"] is True
    assert day2["warfarin_effect"] == pytest.approx(1 - 2 / washout)
    assert medication_flags_from_context(patient, orders, ADMIT, washout)["on_warfarin"] is False


def test_fhir_reading_of_the_cif_orders_agrees() -> None:
    orders = [_order("o1", "Amlodipine", 0, "amlodipine"), _admission_hold()]
    order_dicts = [
        {
            "order_id": o.order_id,
            "order_type": "medication",
            "display_name": o.display_name,
            "drug_id": o.drug_id,
            "status": "placed",
            "ordered_datetime": o.ordered_datetime.isoformat(),
            "stop_reason": o.stop_reason,
        }
        for o in orders
    ]
    home_dicts = [{"drug_name": m.drug_name, "dose": m.dose} for m in HOME]
    for day in range(0, load_medication_effect_washout_days()["warfarin"] + 3):
        sim = _on_warfarin(medications_in_effect(HOME, orders, ADMIT, day))
        at = datetime(2026, 3, 1 + day, 6, 0).isoformat()
        assert _on_warfarin(_medications_on_result_day(home_dicts, order_dicts, ADMIT, at)) is sim, day
