"""Issue #4306: a reversal of warfarin ends its effect on the INR.

A prothrombin complex concentrate or vitamin K order of the stay ends
warfarin's effect on lab values from the day after its order day
(``reference_data/medication_effect_reversal.yaml``): KCENTRA lowers the INR
to 1.3 or less within 30 minutes in most patients, and IV vitamin K gives a
normal prothrombin level in 12 to 14 hours. The PT-INR of the order day is the
pre-treatment value that doses the reversal. The washout of the held drug
(Issues #4178, #4270) applies until then.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.modules.observation.engine import (
    load_medication_effect_reversal_drugs,
    medication_effect_share,
    medications_in_effect,
)
from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, stop_marker_order
from clinosim.modules.physiology.engine import medication_flags_from_context
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2026, 3, 1)
ADMISSION_TIME = datetime(2026, 3, 1, 14, 30)
HOME = [HomeMedication(drug_name="Warfarin", dose="3mg")]


def _hold() -> Order:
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


def _order(order_id: str, drug_id: str, at: datetime) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=drug_id,
        drug_id=drug_id,
        ordered_datetime=at,
        single_dose=True,
    )


def test_the_reversal_drugs_of_warfarin_are_listed() -> None:
    assert {"prothrombin_complex_concentrate", "vitamin_k"} <= set(load_medication_effect_reversal_drugs()["warfarin"])


@pytest.mark.parametrize("drug", ["prothrombin_complex_concentrate", "vitamin_k"])
def test_a_reversal_ends_the_warfarin_effect_from_the_next_day(drug: str) -> None:
    orders = [_hold(), _order("R1", drug, datetime(2026, 3, 1, 13, 15))]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 0) == 1.0
    for day in (1, 2, 6):
        assert medication_effect_share("warfarin", HOME, orders, ADMIT, day) == 0.0, day
        assert medications_in_effect(HOME, orders, ADMIT, day) == [], day


def test_without_a_reversal_the_washout_applies() -> None:
    orders = [_hold()]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 1) == pytest.approx(0.8)


def test_a_reversal_given_in_the_ed_before_midnight_counts_from_admission_day() -> None:
    # The ED order the evening before the admission date is a day-0 order: the
    # admission day's INR is still the pre-treatment value.
    orders = [_hold(), _order("R1", "prothrombin_complex_concentrate", datetime(2026, 2, 28, 23, 40))]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 0) == 1.0
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 1) == 0.0


def test_the_inr_flag_follows_the_reversal() -> None:
    patient = type("P", (), {"current_medications": HOME, "patient_id": "P1"})()
    orders = [_hold(), _order("R1", "prothrombin_complex_concentrate", datetime(2026, 3, 1, 15, 0))]
    day0 = medication_flags_from_context(patient, orders, ADMIT, 0)
    day1 = medication_flags_from_context(patient, orders, ADMIT, 1)
    assert (day0["on_warfarin"], day0["warfarin_effect"]) == (True, 1.0)
    assert (day1["on_warfarin"], day1["warfarin_effect"]) == (False, 0.0)


def test_a_restart_after_a_reversal_rises_from_no_effect() -> None:
    from clinosim.modules.observation.engine import load_medication_effect_onset_days

    onset = load_medication_effect_onset_days()["warfarin"]
    orders = [
        _hold(),
        _order("R1", "vitamin_k", datetime(2026, 3, 1, 15, 0)),
        Order(
            order_id="W2",
            order_type=OrderType.MEDICATION,
            display_name="Warfarin",
            drug_id="warfarin",
            ordered_datetime=datetime(2026, 3, 4, 9, 0),
        ),
    ]
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 3) == 0.0
    assert medication_effect_share("warfarin", HOME, orders, ADMIT, 4) == pytest.approx(1 / onset)
