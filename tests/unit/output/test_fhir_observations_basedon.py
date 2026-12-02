"""Tests for Observation.basedOn linkage to ServiceRequest (PR1)."""

import hashlib
from datetime import datetime

from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.labs.service_request import _resolve_service_request_id
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType


def _panel_sr_ref(enc: str, panel: str, order_ids: list[str]) -> str:
    return f"ServiceRequest/{_resolve_service_request_id(_panel_key(enc, panel, order_ids))}"


def _panel_key(enc: str, panel: str, order_ids: list[str]) -> str:
    """Structural key of a panel ServiceRequest: the hash of its sorted member order ids (Issue #4392)."""
    return f"{enc}-{panel}-" + hashlib.sha256("|".join(sorted(order_ids)).encode()).hexdigest()[:12]


def _make_lab_order(order_id, panel_key, lab_name, value, t):
    o = Order(
        order_id=order_id,
        encounter_id="enc1",
        patient_id="pt1",
        order_type=OrderType.LAB,
        order_code="6690-2",
        display_name=lab_name,
        ordered_datetime=t,
        ordered_by="doc1",
        status=OrderStatus.RESULTED,
        panel_key=panel_key,
    )
    o.result = OrderResult(
        result_datetime=t,
        performed_by="tech1",
        lab_name=lab_name,
        value=value,
        unit="x10^3/uL",
    )
    return o


def _make_ctx(orders):
    return BundleContext(
        record={"orders": orders},
        country="us",
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="pt1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="enc1",  # must match order.encounter_id (assert in _build_lab_observation)
        patient_sex="",
    )


def test_lab_observation_has_basedon_panel():
    """Panel lab Observation → basedOn references panel SR."""
    t = datetime(2026, 6, 29, 8, 5)
    orders = [_make_lab_order(f"O{i}", "CBC", name, 6.0, t) for i, name in enumerate(["WBC", "Hb", "Hct", "Plt"])]
    ctx = _make_ctx(orders)
    obs = _bb_labs(ctx)
    lab_obs = [o for o in obs if o.get("resourceType") == "Observation"]
    assert len(lab_obs) == 4
    for o in lab_obs:
        assert "basedOn" in o
        assert o["basedOn"] == [{"reference": _panel_sr_ref("enc1", "CBC", ["O0", "O1", "O2", "O3"])}]


def test_lab_observation_has_basedon_standalone():
    """Stand-alone lab Observation → basedOn references its own SR."""
    t = datetime(2026, 6, 29, 8, 5)
    o = _make_lab_order("ORD-pt1-ADM-L05", "", "Troponin_I", 0.05, t)
    ctx = _make_ctx([o])
    obs = _bb_labs(ctx)
    assert obs[0]["basedOn"] == [{"reference": f"ServiceRequest/{_resolve_service_request_id('ORD-pt1-ADM-L05')}"}]


# === Production-path dict tests (Fix 2: basedOn now populated for dict orders) ===
# These tests verify that the previously silent omission (sr_id = None on dict path)
# is fixed. Dict orders are what json.load() produces in production CIF.


def _make_dict_lab_order(order_id: str, panel_key: str, lab_name: str, value: float) -> dict:
    """Dict-style order with a result, matching json.load() CIF output."""
    t = "2026-06-29T08:05:00"
    return {
        "order_id": order_id,
        "encounter_id": "enc1",
        "patient_id": "pt1",
        "order_type": "lab",
        "order_code": "6690-2",
        "display_name": lab_name,
        "urgency": "routine",
        "clinical_intent": "test",
        "ordered_datetime": t,
        "ordered_by": "doc1",
        "status": "resulted",
        "panel_key": panel_key,
        "result": {
            "result_datetime": t,
            "performed_by": "tech1",
            "lab_name": lab_name,
            "value": value,
            "unit": "x10^3/uL",
        },
    }


def test_lab_observation_basedon_dict_input_panel():
    """Production-path: Observation.basedOn populated for dict-style panel Orders."""
    orders = [_make_dict_lab_order(f"O{i}", "CBC", name, 6.0) for i, name in enumerate(["WBC", "Hb", "Hct", "Plt"])]
    ctx = _make_ctx(orders)  # type: ignore[arg-type]
    obs = _bb_labs(ctx)
    lab_obs = [o for o in obs if o.get("resourceType") == "Observation"]
    assert len(lab_obs) > 0
    for o in lab_obs:
        assert "basedOn" in o, f"basedOn missing from {o.get('id')}"
        assert o["basedOn"][0]["reference"] == _panel_sr_ref("enc1", "CBC", ["O0", "O1", "O2", "O3"])


def test_lab_observation_basedon_dict_input_standalone():
    """Production-path: Observation.basedOn populated for dict-style stand-alone Order."""
    orders = [_make_dict_lab_order("ORD-pt1-ADM-L05", "", "Troponin_I", 0.05)]
    ctx = _make_ctx(orders)  # type: ignore[arg-type]
    obs = _bb_labs(ctx)
    assert len(obs) > 0
    assert obs[0]["basedOn"] == [{"reference": f"ServiceRequest/{_resolve_service_request_id('ORD-pt1-ADM-L05')}"}]


# === Dataclass/dict filter-condition equivalence (drift-prevention) ===
# _bb_labs used to maintain two independently-written filter conditions (one
# per isinstance branch) for "is this a resulted lab order" — a prior fix
# elsewhere in this file already closed one such drift (silent basedOn
# omission on the dict path). These pin that both branches skip a non-lab
# order / a resultless order identically, so a future edit to only one
# branch's condition is caught immediately.


def test_non_lab_order_filtered_for_both_dataclass_and_dict():
    t = datetime(2026, 6, 29, 8, 5)
    o = _make_lab_order("O1", "", "WBC", 6.0, t)
    o.order_type = OrderType.MEDICATION
    assert _bb_labs(_make_ctx([o])) == []

    d = _make_dict_lab_order("O1", "", "WBC", 6.0)
    d["order_type"] = "medication"
    assert _bb_labs(_make_ctx([d])) == []  # type: ignore[list-item]


def test_resultless_order_filtered_for_both_dataclass_and_dict():
    t = datetime(2026, 6, 29, 8, 5)
    o = _make_lab_order("O1", "", "WBC", 6.0, t)
    o.result = None
    assert _bb_labs(_make_ctx([o])) == []

    d = _make_dict_lab_order("O1", "", "WBC", 6.0)
    d["result"] = {}
    assert _bb_labs(_make_ctx([d])) == []  # type: ignore[list-item]
