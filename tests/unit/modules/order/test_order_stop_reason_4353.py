"""Issue #4353: an order stopped without a stop marker records why it stopped.

Every site that stops an order itself calls ``stop_marker.stop_order`` with the
reason of its decision; the post-stay stop flip records the reason of the
marker that ends the order and leaves a one-time dose, which ran its course,
completed; a superseded order records the switch unless it had already ended
with a reason of its own; the FHIR MedicationRequest states the order's own
reason (US ``statusReason``, JP note).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.locale.i18n import t
from clinosim.modules.antibiotic.enricher import _mark_order_stopped
from clinosim.modules.metabolic.ketoacidosis_resolution import stop_ketoacidosis_infusions
from clinosim.modules.order import stop_marker as sm
from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip
from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules, stop_maintenance_iv_fluid
from clinosim.modules.order.supersede import supersede_orders
from clinosim.modules.output.fhir_r4.medications.medications import (
    _apply_mr_stop_reason,
    order_stop_reason,
)
from clinosim.simulator.vasoactive_support import hospital_day_start, stop_weaned_vasoactive_infusions
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType, VitalSignRecord

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 3, 1, 9, 0)

_NEW_REASONS = (
    "superseded",
    "superseded_with_another",
    "oral_intake_resumed",
    "maintenance_fluid_day_limit",
    "subcutaneous_insulin_transition",
    "ketoacidosis_resolved",
    "hemodynamics_stable",
    "de_escalation",
    "renal_dose_change",
    "therapeutic_anticoagulation",
)


def _order(order_id: str, name: str, *, at: datetime = ADMIT, drug_id: str = "", **kw) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        **kw,
    )


# --- the reasons and the helper ------------------------------------------------


@pytest.mark.parametrize("reason", _NEW_REASONS)
def test_every_new_reason_is_a_key_with_an_english_and_a_japanese_phrase(reason: str) -> None:
    assert reason in sm.STOP_REASONS
    en = t(f"fhir_emit_text.medication_stop_reason_{reason}", "en")
    ja = t(f"fhir_emit_text.medication_stop_reason_{reason}", "ja")
    assert en.startswith("Stopped") and not any("぀" <= ch <= "鿿" for ch in en)
    assert ja.endswith("中止") and ja != en


def test_stop_order_sets_the_status_and_the_reason() -> None:
    o = _order("O1", "Cefazolin")
    sm.stop_order(o, stop_reason="superseded")
    assert o.status == OrderStatus.STOPPED and o.stop_reason == "superseded"


def test_stop_order_rejects_an_unknown_reason() -> None:
    o = _order("O1", "Cefazolin")
    with pytest.raises(ValueError, match="unknown stop reason"):
        sm.stop_order(o, stop_reason="discharged")
    assert o.status == OrderStatus.PLACED and o.stop_reason == ""


# --- the stop sites ------------------------------------------------------------


def test_maintenance_fluid_stopped_when_the_diet_is_oral_states_oral_intake() -> None:
    o = _order("ORD-E1-ADM-S00", "NS 125 mL/h", fluid_regimen="maintenance")
    grace = load_maintenance_iv_fluid_rules().grace_days
    assert stop_maintenance_iv_fluid([o], 3, 3 - grace, datetime(2025, 3, 4)) == [o]
    assert o.stop_reason == "oral_intake_resumed"


def test_maintenance_fluid_stopped_at_the_cap_states_the_day_limit() -> None:
    o = _order("ORD-E1-ADM-S00", "NS 125 mL/h", fluid_regimen="maintenance")
    day = load_maintenance_iv_fluid_rules().max_days
    assert stop_maintenance_iv_fluid([o], day, None, datetime(2025, 3, 1) + timedelta(days=day)) == [o]
    assert o.stop_reason == "maintenance_fluid_day_limit"


def test_ketoacidosis_infusions_state_the_subcutaneous_transition() -> None:
    orders = [
        _order("O-ins", "x", drug_id="insulin_regular_human", route="IV"),
        _order("O-k", "x", drug_id="potassium_chloride", route="IV"),
    ]
    basal = _order("O-sc", "x", drug_id="insulin_glargine", route="SC")
    stopped = stop_ketoacidosis_infusions(orders, datetime(2025, 3, 3), basal)
    assert stopped == orders
    # Issue #4614: only the insulin infusion is replaced by the basal order; the potassium order ends
    # because the ketoacidosis resolved.
    assert orders[0].stop_reason == "subcutaneous_insulin_transition" and basal.prior_order_id == "O-ins"
    assert orders[1].stop_reason == "ketoacidosis_resolved"


def test_a_weaned_vasopressor_states_stable_hemodynamics() -> None:
    start = datetime(2026, 3, 2, 10, 0)
    ne = _order("ORD-NE", "Norepinephrine 0.1ug/kg/min IV drip", at=start, route="IV")
    at = hospital_day_start(datetime(2026, 3, 1, 14, 0), 3)
    given = MedicationAdministration(
        order_id=ne.order_id, drug_name=ne.display_name, scheduled_datetime=start, actual_datetime=start, status="given"
    )
    vitals = [
        VitalSignRecord(recorded_datetime=at - timedelta(hours=h), systolic_bp=128, diastolic_bp=74, heart_rate=80)
        for h in range(24, 0, -4)
    ]
    assert stop_weaned_vasoactive_infusions([ne], [given], vitals, False, at) == [ne]
    assert ne.stop_reason == "hemodynamics_stable"


def test_a_narrowed_empirical_antibiotic_states_de_escalation() -> None:
    o = _order("req-abx-1", "Piperacillin/Tazobactam")
    _mark_order_stopped(SimpleNamespace(orders=[o]), SimpleNamespace(regimen_id="abx-1"))
    assert o.status == OrderStatus.STOPPED and o.stop_reason == "de_escalation"


def test_a_superseded_order_states_the_switch() -> None:
    old = _order("O-old", "Ceftriaxone", drug_id="ceftriaxone", frequency="daily")
    new = _order("O-new", "Meropenem", at=ADMIT + timedelta(days=2), drug_id="meropenem", frequency="q8h")
    supersede_orders([old, new], [])
    assert old.status == OrderStatus.STOPPED and old.stop_reason == "superseded"
    assert new.status == OrderStatus.PLACED and new.stop_reason == ""


def test_an_order_that_ended_before_the_switch_keeps_its_own_reason() -> None:
    old = _order("O-old", "Ceftriaxone", drug_id="ceftriaxone", frequency="daily")
    old.end_datetime = ADMIT + timedelta(days=1)
    old.stop_reason = "complication_stop"
    new = _order("O-new", "Meropenem", at=ADMIT + timedelta(days=2), drug_id="meropenem", frequency="q8h")
    supersede_orders([old, new], [])
    assert old.status == OrderStatus.STOPPED and old.stop_reason == "complication_stop"


def test_a_switch_before_the_marker_replaces_the_markers_reason() -> None:
    old = _order("O-old", "Ceftriaxone", drug_id="ceftriaxone", frequency="daily")
    old.end_datetime = ADMIT + timedelta(days=5)  # the later marker's end
    old.stop_reason = "complication_stop"
    new = _order("O-new", "Meropenem", at=ADMIT + timedelta(days=2), drug_id="meropenem", frequency="q8h")
    supersede_orders([old, new], [])
    assert old.stop_reason == "superseded"


# --- the post-stay flip --------------------------------------------------------


def _flip(orders: list[Order]) -> None:
    encounter = SimpleNamespace(encounter_id="E1", admission_datetime=ADMIT)
    record = SimpleNamespace(orders=orders, encounters=[encounter], patient=SimpleNamespace(safety_skip_log=[]))
    enrich_discontinue_flip(SimpleNamespace(records=[record]))


def _marker(drug: str, at: datetime, reason: str, stops: str) -> Order:
    return sm.stop_marker_order(
        drug,
        stops_order_id=stops,
        stop_reason=reason,
        encounter_id="E1",
        day=3,
        label="0",
        patient_id="P1",
        ordered_datetime=at,
        urgency="routine",
        clinical_intent="",
        clinical_intent_ja="",
    )


def test_the_flip_records_the_markers_reason_on_every_order_it_stops() -> None:
    first = _order("O-hep-1", "Heparin", drug_id="heparin")
    infusion = _order("O-hep-2", "Heparin", at=ADMIT + timedelta(minutes=30), drug_id="heparin")
    marker = _marker("Heparin", ADMIT + timedelta(days=3), "complication_hold", infusion.order_id)
    _flip([first, infusion, marker])
    assert [(o.status, o.stop_reason) for o in (first, infusion)] == [(OrderStatus.STOPPED, "complication_hold")] * 2


def test_the_flip_leaves_a_one_time_dose_completed() -> None:
    bolus = _order("O-hep-bolus", "Heparin", drug_id="heparin", single_dose=True)
    infusion = _order("O-hep-inf", "Heparin", at=ADMIT + timedelta(minutes=30), drug_id="heparin")
    marker = _marker("Heparin", ADMIT + timedelta(days=3), "complication_hold", infusion.order_id)
    _flip([bolus, infusion, marker])
    assert bolus.status == OrderStatus.PLACED and bolus.stop_reason == ""
    assert infusion.status == OrderStatus.STOPPED and infusion.stop_reason == "complication_hold"


# --- FHIR ----------------------------------------------------------------------


def test_the_orders_own_reason_comes_before_the_markers() -> None:
    assert order_stop_reason({"stop_reason": "superseded"}, "complication_hold") == "superseded"
    assert order_stop_reason({"stop_reason": ""}, "complication_hold") == "complication_hold"
    assert order_stop_reason({}, "") == ""


def test_us_states_the_reason_as_status_reason() -> None:
    resource = {"status": "stopped"}
    _apply_mr_stop_reason(resource, order_stop_reason({"stop_reason": "oral_intake_resumed"}), "US")
    assert resource["statusReason"] == {"text": "Stopped as the patient was eating and drinking"}


def test_jp_states_the_reason_as_a_note() -> None:
    resource = {"status": "stopped"}
    _apply_mr_stop_reason(resource, order_stop_reason({"stop_reason": "de_escalation"}), "JP")
    assert "statusReason" not in resource
    assert resource["note"] == [{"text": "理由: 培養の感受性結果に基づく抗菌薬の狭域化のため中止"}]


def test_a_completed_request_states_no_reason() -> None:
    resource = {"status": "completed"}
    _apply_mr_stop_reason(resource, order_stop_reason({"stop_reason": "superseded"}), "US")
    assert "statusReason" not in resource and "note" not in resource
