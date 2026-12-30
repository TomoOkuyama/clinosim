"""Issue #4178: a stopped drug leaves the in-effect medication list after its
washout, and its effect on the lab value fades over that washout.

``observation.engine.medications_in_effect`` is the one "is the patient on drug
X" decision (INR value, its flag and its FHIR therapeutic range). A stop marker
ends the drug's course (``order.medication_course``); the drug stays in effect
for the washout read from ``observation/reference_data/medication_effect_washout.yaml``
(warfarin: the FDA label's "may persist for about 2 to 5 days" after
discontinuation), and its remaining effect falls linearly from the stop day to
the end of the washout.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.codes.drugs import get_drug, is_same_drug
from clinosim.modules.observation.engine import (
    load_medication_effect_washout_days,
    medication_effect_share,
    medication_name,
    medications_in_effect,
)
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD, stop_marker_order
from clinosim.modules.output.fhir_r4.labs.observations import _medications_on_result_day
from clinosim.modules.physiology.engine import derive_lab_values, medication_flags_from_context
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = date(2026, 3, 1)
# After warfarin's onset (Issue #4274: full effect 4 days after the order day),
# so the stop falls from the full effect.
STOP_DAY = 6


def _order(order_id: str, name: str, day: int, drug_id: str = "warfarin", hour: int = 9) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=datetime(2026, 3, 1 + day, hour, 0),
    )


def _stop(day: int, stopped: Order, drug_name: str = "Warfarin") -> Order:
    return stop_marker_order(
        drug_name,
        stops_order_id=stopped.order_id,
        stop_reason=STOP_REASON_COMPLICATION_HOLD,
        encounter_id="E1",
        day=day,
        label="0",
        id_drug=stopped.drug_id,
        patient_id="P1",
        ordered_datetime=datetime(2026, 3, 1 + day, 13, 0),
        urgency="urgent",
        clinical_intent="bleed",
        clinical_intent_ja="出血",
    )


def _on_warfarin(meds: list) -> bool:
    # In effect (the drug acts on the INR value); since Issue #4280 a drug in its
    # washout no longer sets the therapeutic range, so the range is no proxy.
    return any(is_same_drug(medication_name(m), "warfarin") for m in meds)


def _stopped_warfarin() -> list[Order]:
    order = _order("o1", "Warfarin 5mg PO daily", 0)
    return [order, _stop(STOP_DAY, order)]


def test_warfarin_washout_is_the_label_value() -> None:
    # FDA warfarin label, 17 Patient Counseling Information: "the anticoagulant
    # effects of warfarin sodium may persist for about 2 to 5 days".
    assert load_medication_effect_washout_days() == {"warfarin": 5}


def test_washout_drugs_are_catalog_ids() -> None:
    for drug_id in load_medication_effect_washout_days():
        assert get_drug(drug_id) is not None, drug_id


def test_stopped_warfarin_counts_until_the_washout_ends_and_not_after() -> None:
    orders = _stopped_warfarin()
    washout = load_medication_effect_washout_days()["warfarin"]
    for day in range(STOP_DAY, STOP_DAY + washout):
        assert _on_warfarin(medications_in_effect([], orders, ADMIT, day)), day
    for day in (STOP_DAY + washout, STOP_DAY + washout + 3):
        assert medications_in_effect([], orders, ADMIT, day) == [], day


def test_never_stopped_warfarin_is_in_effect_as_before() -> None:
    orders = [_order("o1", "Warfarin 5mg PO daily", 0)]
    assert _on_warfarin(medications_in_effect([], orders, ADMIT, 20))
    assert medication_effect_share("warfarin", [], orders, ADMIT, 20) == 1.0


def test_home_warfarin_whose_course_a_stop_ended_follows_the_same_rule() -> None:
    home = [HomeMedication(drug_name="Warfarin 3mg PO")]
    orders = _stopped_warfarin()
    washout = load_medication_effect_washout_days()["warfarin"]
    assert _on_warfarin(medications_in_effect(home, orders, ADMIT, STOP_DAY + washout - 1))
    assert medications_in_effect(home, orders, ADMIT, STOP_DAY + washout) == []
    # Other home medications stay.
    home.append(HomeMedication(drug_name="Atorvastatin 20mg PO"))
    assert [m.drug_name for m in medications_in_effect(home, orders, ADMIT, STOP_DAY + washout)] == [
        "Atorvastatin 20mg PO"
    ]


def test_a_drug_without_a_washout_keeps_todays_behavior() -> None:
    home = [HomeMedication(drug_name="Atorvastatin 20mg PO")]
    order = _order("o1", "Atorvastatin 20mg PO", 0, drug_id="atorvastatin")
    orders = [order, _stop(1, order, "Atorvastatin")]
    assert medications_in_effect(home, orders, ADMIT, 30) == home


def test_remaining_effect_falls_linearly_over_the_washout() -> None:
    orders = _stopped_warfarin()
    washout = load_medication_effect_washout_days()["warfarin"]
    assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY - 1) == 1.0
    assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY) == 1.0
    for k in range(1, washout):
        assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY + k) == pytest.approx(1 - k / washout)
    assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY + washout) == 0.0


def test_a_new_course_after_the_stop_is_in_effect_again() -> None:
    orders = [*_stopped_warfarin(), _order("o2", "Warfarin 3mg PO daily", STOP_DAY + 2)]
    washout = load_medication_effect_washout_days()["warfarin"]
    assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY + 1) == pytest.approx(1 - 1 / washout)
    # Issue #4274: the new course rises over the onset from the level the
    # washout left, not to the full effect at once.
    assert medication_effect_share("warfarin", [], orders, ADMIT, STOP_DAY + 2) == pytest.approx(1 - 2 / washout)
    assert _on_warfarin(medications_in_effect([], orders, ADMIT, STOP_DAY + washout + 1))


def test_physiology_flags_carry_the_fading_effect() -> None:
    patient = SimpleNamespace(current_medications=[], patient_id="P1")
    orders = _stopped_warfarin()
    washout = medication_flags_from_context(patient, orders, ADMIT, STOP_DAY + 2)
    assert washout["on_warfarin"] is True
    assert washout["warfarin_effect"] == pytest.approx(1 - 2 / load_medication_effect_washout_days()["warfarin"])
    running = medication_flags_from_context(patient, orders[:1], ADMIT, STOP_DAY + 2)
    assert running["on_warfarin"] is True and running["warfarin_effect"] == 1.0
    after = medication_flags_from_context(patient, orders, ADMIT, STOP_DAY + 10)
    assert after["on_warfarin"] is False


def test_inr_returns_toward_baseline_in_proportion_to_the_remaining_effect() -> None:
    state = PhysiologicalState()
    off = derive_lab_values(state, sex="M", age=60, on_warfarin=False)["PT_INR"]
    full = derive_lab_values(state, sex="M", age=60, on_warfarin=True)["PT_INR"]
    # A full effect is bit-identical to the former boolean path.
    assert derive_lab_values(state, sex="M", age=60, on_warfarin=True, warfarin_effect=1.0)["PT_INR"] == full
    half = derive_lab_values(state, sex="M", age=60, on_warfarin=True, warfarin_effect=0.5)["PT_INR"]
    assert half == pytest.approx(off + 0.5 * (full - off))


def test_fhir_reading_of_the_cif_orders_agrees() -> None:
    # The CIF carries the stopped order with status "stopped" (the post-stay flip)
    # and datetimes as ISO strings.
    orders = _stopped_warfarin()
    order_dicts = [
        {
            "order_id": o.order_id,
            "order_type": "medication",
            "display_name": o.display_name,
            "drug_id": o.drug_id,
            "status": "placed" if o.order_id != "o1" else "stopped",
            "ordered_datetime": o.ordered_datetime.isoformat(),
        }
        for o in orders
    ]
    washout = load_medication_effect_washout_days()["warfarin"]
    for day in range(0, STOP_DAY + washout + 2):
        sim = _on_warfarin(medications_in_effect([], orders, ADMIT, day))
        at = datetime(2026, 3, 1 + day, 8, 0).isoformat()
        assert _on_warfarin(_medications_on_result_day([], order_dicts, ADMIT, at)) is sim, day
