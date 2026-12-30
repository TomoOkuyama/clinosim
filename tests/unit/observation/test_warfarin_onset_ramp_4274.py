"""Issue #4274: warfarin's effect on the INR rises over its onset after a start,
the mirror of the fade over its washout after a stop (Issue #4178).

``observation.engine.medication_effect_share`` is the share (0.0 to 1.0) of a
drug's effect on lab values on a stay day: it rises linearly over the drug's
onset while a course runs (``observation/reference_data/medication_effect_onset.yaml``;
warfarin: the FDA label's "peak anticoagulant effect may be delayed 72 to 96
hours", 4 days) and falls linearly over its washout after a stop, from the
level reached. A home medication taken before admission is at full effect on
the admission day. The in-effect list (INR value, flag, FHIR therapeutic
range) holds a drug with such data while its share is above 0.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from clinosim.codes.drugs import get_drug
from clinosim.modules.observation._reference_models import MedicationEffectOnset
from clinosim.modules.observation.engine import (
    load_medication_effect_onset_days,
    load_medication_effect_washout_days,
    medication_effect_share,
    medications_in_effect,
    therapeutic_range,
)
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ADMISSION_HOLD,
    STOP_REASON_COMPLICATION_HOLD,
    stop_marker_order,
)
from clinosim.modules.output.fhir_r4.labs.observations import _medications_on_result_day
from clinosim.modules.physiology.engine import derive_lab_values, medication_flags_from_context
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2026, 3, 1)
HOME_WARFARIN = [HomeMedication(drug_name="Warfarin", dose="3mg")]


def _order(order_id: str, day: int, hour: int = 9) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name="Warfarin",
        drug_id="warfarin",
        ordered_datetime=datetime(2026, 3, 1 + day, hour, 0),
    )


def _stop(day: int, stops_order_id: str = "", reason: str = STOP_REASON_COMPLICATION_HOLD, hour: int = 13) -> Order:
    return stop_marker_order(
        "Warfarin",
        stops_order_id=stops_order_id,
        stop_reason=reason,
        encounter_id="E1",
        day=day,
        label="0",
        id_drug="warfarin",
        patient_id="P1",
        ordered_datetime=datetime(2026, 3, 1 + day, hour, 0),
        urgency="urgent",
        clinical_intent="held",
        clinical_intent_ja="休薬",
    )


def _on_warfarin(meds: list) -> bool:
    return therapeutic_range("PT_INR", "US", medications=meds, age=60) is not None


def _share(home: list, orders: list, day: int) -> float:
    return medication_effect_share("warfarin", home, orders, ADMIT, day)


def test_warfarin_onset_is_the_label_value() -> None:
    # FDA warfarin label, 12.2 Pharmacodynamics: "An anticoagulation effect
    # generally occurs within 24 hours after warfarin administration. However,
    # peak anticoagulant effect may be delayed 72 to 96 hours." The upper bound,
    # 96 hours, is 4 days.
    assert load_medication_effect_onset_days() == {"warfarin": 4}


def test_onset_drugs_are_catalog_ids() -> None:
    for drug_id in load_medication_effect_onset_days():
        assert get_drug(drug_id) is not None, drug_id


def test_onset_data_is_validated() -> None:
    assert MedicationEffectOnset.model_validate({"onset_days": {"warfarin": 4}}).onset_days == {"warfarin": 4}
    with pytest.raises(ValidationError):
        MedicationEffectOnset.model_validate({"onset_days": {"warfarin": 0}})
    with pytest.raises(ValidationError):
        MedicationEffectOnset.model_validate({"onset_days": {"warfarin": 4}, "shape": "linear"})


def test_a_start_rises_linearly_from_none_on_the_order_day_to_full_at_the_end_of_the_onset() -> None:
    onset = load_medication_effect_onset_days()["warfarin"]
    orders = [_order("o1", 0)]
    assert _share([], orders, 0) == 0.0
    for k in range(1, onset):
        assert _share([], orders, k) == pytest.approx(k / onset), k
    for k in (onset, onset + 1, onset + 20):
        assert _share([], orders, k) == 1.0, k


def test_a_start_on_a_later_day_counts_from_its_order_day() -> None:
    onset = load_medication_effect_onset_days()["warfarin"]
    orders = [_order("o1", 4, hour=23)]
    for day in range(0, 5):
        assert _share([], orders, day) == 0.0, day
    assert _share([], orders, 5) == pytest.approx(1 / onset)
    assert _share([], orders, 4 + onset) == 1.0


def test_a_started_drug_is_in_effect_from_the_first_day_its_share_is_above_none() -> None:
    orders = [_order("o1", 0)]
    assert medications_in_effect([], orders, ADMIT, 0) == []
    for day in range(1, 10):
        assert _on_warfarin(medications_in_effect([], orders, ADMIT, day)), day


def test_physiology_flags_carry_the_rising_share() -> None:
    patient = SimpleNamespace(current_medications=[], patient_id="P1")
    orders = [_order("o1", 0)]
    onset = load_medication_effect_onset_days()["warfarin"]
    assert medication_flags_from_context(patient, orders, ADMIT, 0)["on_warfarin"] is False
    for k in range(1, onset + 2):
        flags = medication_flags_from_context(patient, orders, ADMIT, k)
        assert flags["on_warfarin"] is True
        assert flags["warfarin_effect"] == pytest.approx(min(1.0, k / onset)), k


def test_the_inr_rises_without_a_one_day_step() -> None:
    patient = SimpleNamespace(current_medications=[], patient_id="P1")
    orders = [_order("o1", 0)]
    state = PhysiologicalState()
    off = derive_lab_values(state, sex="M", age=60, on_warfarin=False)["PT_INR"]
    full = derive_lab_values(state, sex="M", age=60, on_warfarin=True)["PT_INR"]
    onset = load_medication_effect_onset_days()["warfarin"]
    inr = [
        derive_lab_values(state, sex="M", age=60, **medication_flags_from_context(patient, orders, ADMIT, day))[
            "PT_INR"
        ]
        for day in range(0, onset + 3)
    ]
    assert inr[0] == off
    # Full effect is bit-identical to the on-warfarin value.
    assert inr[onset:] == [full] * 3
    steps = [b - a for a, b in zip(inr, inr[1:], strict=False)]
    assert all(step >= 0.0 for step in steps)
    assert max(steps) == pytest.approx((full - off) / onset)


def test_home_warfarin_continued_in_hospital_stays_at_full_effect() -> None:
    # The patient is at steady state on admission: an in-stay order of the home
    # drug does not restart the onset.
    orders = [_order("o1", 0)]
    for day in range(0, 8):
        assert _share(HOME_WARFARIN, orders, day) == 1.0, day
        assert _share(HOME_WARFARIN, [], day) == 1.0, day
    patient = SimpleNamespace(current_medications=HOME_WARFARIN, patient_id="P1")
    assert medication_flags_from_context(patient, orders, ADMIT, 1) == {
        "on_warfarin": True,
        "warfarin_effect": 1.0,
        "ldl_reduction": 0.0,
    }


def test_a_stop_during_the_onset_falls_from_the_level_reached() -> None:
    onset = load_medication_effect_onset_days()["warfarin"]
    washout = load_medication_effect_washout_days()["warfarin"]
    orders = [_order("o1", 0), _stop(2, "o1")]
    reached = 2 / onset
    assert _share([], orders, 2) == pytest.approx(reached)
    assert _share([], orders, 3) == pytest.approx(reached - 1 / washout)
    last = 2 + int(reached * washout) + 1
    assert _share([], orders, last) == 0.0
    assert medications_in_effect([], orders, ADMIT, last) == []


def test_a_stop_from_full_effect_keeps_the_washout_of_4178_bit_for_bit() -> None:
    washout = load_medication_effect_washout_days()["warfarin"]
    orders = [_order("o1", 0), _stop(6, "o1")]
    for k in range(0, washout + 2):
        assert _share([], orders, 6 + k) == min(1.0, max(0.0, 1.0 - k / washout)), k


def test_a_restart_during_the_washout_rises_from_the_level_left() -> None:
    onset = load_medication_effect_onset_days()["warfarin"]
    washout = load_medication_effect_washout_days()["warfarin"]
    orders = [_stop(0, reason=STOP_REASON_ADMISSION_HOLD, hour=14), _order("o2", 2)]
    left = 1.0 - 2 / washout
    assert _share(HOME_WARFARIN, orders, 2) == pytest.approx(left)
    assert _share(HOME_WARFARIN, orders, 3) == pytest.approx(left + 1 / onset)
    assert _share(HOME_WARFARIN, orders, 4) == 1.0


def test_a_restart_after_the_washout_is_over_rises_from_none() -> None:
    onset = load_medication_effect_onset_days()["warfarin"]
    restart = 8
    orders = [_stop(0, reason=STOP_REASON_ADMISSION_HOLD, hour=14), _order("o2", restart)]
    assert medications_in_effect(HOME_WARFARIN, orders, ADMIT, restart) == []
    assert _share(HOME_WARFARIN, orders, restart + 1) == pytest.approx(1 / onset)
    assert _on_warfarin(medications_in_effect(HOME_WARFARIN, orders, ADMIT, restart + 1))
    assert _share(HOME_WARFARIN, orders, restart + onset) == 1.0


def test_fhir_reading_of_the_cif_orders_agrees() -> None:
    orders = [_order("o1", 0)]
    order_dicts = [
        {
            "order_id": o.order_id,
            "order_type": "medication",
            "display_name": o.display_name,
            "drug_id": o.drug_id,
            "status": "placed",
            "ordered_datetime": o.ordered_datetime.isoformat(),
        }
        for o in orders
    ]
    for day in range(0, 8):
        sim = _on_warfarin(medications_in_effect([], orders, ADMIT, day))
        at = datetime(2026, 3, 1 + day, 6, 0).isoformat()
        assert _on_warfarin(_medications_on_result_day([], order_dicts, ADMIT, at)) is sim, day


def test_a_drug_rising_over_its_onset_is_given_not_in_washout() -> None:
    # Issue #4280: the range follows the drugs being given; a start in its onset
    # is given, so its INR is judged against the therapeutic range.
    orders = [_order("o1", 0)]
    for day in range(1, 6):
        meds = medications_in_effect([], orders, ADMIT, day)
        assert meds.in_washout == (), day
        assert _on_warfarin(meds), day


def test_a_stop_during_the_onset_is_in_washout_from_the_next_day() -> None:
    orders = [_order("o1", 0), _stop(2, "o1")]
    assert medications_in_effect([], orders, ADMIT, 2).in_washout == ()
    assert _on_warfarin(medications_in_effect([], orders, ADMIT, 2))
    for day in (3, 4):
        meds = medications_in_effect([], orders, ADMIT, day)
        assert meds.in_washout == ("warfarin",), day
        assert not _on_warfarin(meds), day
