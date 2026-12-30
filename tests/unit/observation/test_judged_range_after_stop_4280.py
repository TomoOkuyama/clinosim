"""Issue #4280: a PT-INR is judged against the warfarin therapeutic range only
while warfarin is being given, not during its washout after a stop or hold.

The drug's effect on the value (the in-effect list, Issue #4178) and the range
the value is judged by are two questions. A stopped or held warfarin stays in
effect over its washout, so the INR still falls gradually; from the day after
the stop day, the patient is no longer kept in the therapeutic range and the
result is judged against the general reference range. The simulator's flag and
the FHIR reference range read the same decision.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.codes.drugs import is_same_drug
from clinosim.modules.observation.engine import (
    determine_flag,
    load_medication_effect_washout_days,
    medication_effect_share,
    medication_name,
    medications_being_given,
    medications_in_effect,
    therapeutic_range,
)
from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, stop_marker_order
from clinosim.modules.output.fhir_r4.labs.observations import _medications_on_result_day
from clinosim.modules.output.fhir_r4.lib.common import build_reference_range, judged_reference_range
from clinosim.modules.physiology.engine import medication_flags_from_context
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2026, 3, 1)
ADMISSION_TIME = datetime(2026, 3, 1, 14, 30)
HOME = [HomeMedication(drug_name="Warfarin", dose="3mg"), HomeMedication(drug_name="Amlodipine", dose="5mg")]


def _admission_hold() -> Order:
    return stop_marker_order(
        "Warfarin",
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


def _bleed_stop(day: int) -> Order:
    return stop_marker_order(
        "Warfarin",
        stops_order_id="o1",
        stop_reason="complication_hold",
        encounter_id="E1",
        day=day,
        label="0",
        patient_id="P1",
        ordered_datetime=datetime(2026, 3, 1 + day, 13, 0),
        urgency="urgent",
        clinical_intent="bleed",
        clinical_intent_ja="出血",
    )


def _order(order_id: str, name: str, day: int, drug_id: str) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=datetime(2026, 3, 1 + day, 9, 0),
    )


def _in_effect(meds: list) -> bool:
    return any(is_same_drug(medication_name(m), "warfarin") for m in meds)


def _judged_therapeutic(meds: list, country: str = "US") -> bool:
    return therapeutic_range("PT_INR", country, medications=meds, age=60) is not None


WASHOUT = load_medication_effect_washout_days()["warfarin"]


def test_held_warfarin_stays_in_effect_but_is_judged_by_the_general_range_after_the_stop_day() -> None:
    orders = [_order("o1", "Amlodipine", 0, "amlodipine"), _admission_hold()]
    # The stop day (the admission day) carries the full effect and the range.
    day0 = medications_in_effect(HOME, orders, ADMIT, 0)
    assert _in_effect(day0) and _judged_therapeutic(day0)
    for day in range(1, WASHOUT):
        meds = medications_in_effect(HOME, orders, ADMIT, day)
        # The effect on the value is unchanged: still in effect, fading.
        assert _in_effect(meds), day
        assert 0.0 < medication_effect_share("warfarin", HOME, orders, ADMIT, day) < 1.0, day
        # The range is the general one: an INR of 1.6 is high, not low.
        assert not _judged_therapeutic(meds), day
        assert not any(is_same_drug(medication_name(m), "warfarin") for m in medications_being_given(meds)), day
        assert determine_flag("PT_INR", 1.6, "M", country="US", medications=meds, age=60) == "H", day
        assert determine_flag("PT_INR", 1.6, "M", country="JP", medications=meds, age=75) == "H", day
    for day in (WASHOUT, WASHOUT + 3):
        assert not _in_effect(medications_in_effect(HOME, orders, ADMIT, day)), day


def test_an_in_stay_stop_keeps_the_range_on_its_day_and_drops_it_from_the_next() -> None:
    orders = [_order("o1", "Warfarin 3mg PO daily", 0, "warfarin"), _bleed_stop(3)]
    for day in range(0, 4):
        assert _judged_therapeutic(medications_in_effect(HOME, orders, ADMIT, day)), day
    for day in range(4, 3 + WASHOUT):
        meds = medications_in_effect(HOME, orders, ADMIT, day)
        assert _in_effect(meds) and not _judged_therapeutic(meds), day


def test_a_patient_kept_on_warfarin_keeps_the_therapeutic_range() -> None:
    orders = [_order("o1", "Warfarin 3mg PO daily", 0, "warfarin")]
    for day in range(0, 15):
        meds = medications_in_effect(HOME, orders, ADMIT, day)
        assert medications_being_given(meds) == meds, day
        assert therapeutic_range("PT_INR", "US", medications=meds, age=60) == (
            2.0,
            3.0,
            "Therapeutic range (warfarin)",
        ), day
        assert determine_flag("PT_INR", 2.4, "M", country="US", medications=meds, age=60) is None, day
    # Without orders (outpatient / ED paths) the home medications are given.
    assert _judged_therapeutic(medications_in_effect(HOME))


def test_a_course_begun_after_the_hold_is_judged_by_the_therapeutic_range_again() -> None:
    restart = 3
    orders = [_admission_hold(), _order("o2", "Warfarin 3mg PO daily", restart, "warfarin")]
    assert not _judged_therapeutic(medications_in_effect(HOME, orders, ADMIT, restart - 1))
    assert _judged_therapeutic(medications_in_effect(HOME, orders, ADMIT, restart))


def test_the_physiology_effect_is_unchanged_over_the_washout() -> None:
    patient = SimpleNamespace(current_medications=HOME, patient_id="P1")
    orders = [_admission_hold()]
    for day in range(0, WASHOUT):
        flags = medication_flags_from_context(patient, orders, ADMIT, day)
        assert flags["on_warfarin"] is True, day
        assert flags["warfarin_effect"] == pytest.approx(1 - day / WASHOUT), day


@pytest.mark.parametrize("country,age", [("US", 60), ("JP", 75), ("JP", 60)])
def test_fhir_reference_range_and_interpretation_agree_with_the_cif_flag(country: str, age: int) -> None:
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
    for day in range(0, WASHOUT + 2):
        sim = medications_in_effect(HOME, orders, ADMIT, day)
        fhir = _medications_on_result_day(home_dicts, order_dicts, ADMIT, datetime(2026, 3, 1 + day, 6, 0).isoformat())
        ranges = build_reference_range("PT_INR", "male", country, medications=fhir, age=age) or []
        has_therapeutic = any((r.get("type") or {}).get("coding", [{}])[0].get("code") == "therapeutic" for r in ranges)
        assert has_therapeutic is (day == 0), day
        judged = judged_reference_range(ranges) or {}
        for value in (0.9, 1.3, 1.6, 2.2, 3.4):
            flag = determine_flag("PT_INR", value, "M", country=country, medications=sim, age=age)
            low = (judged.get("low") or {}).get("value")
            high = (judged.get("high") or {}).get("value")
            fhir_flag = "L" if low is not None and value < low else "H" if high is not None and value > high else None
            assert flag == fhir_flag, (day, value)
