"""A stop marker names the order it stops and why, in typed fields (Issue #4180).

Every ``DISCONTINUE: <drug>`` stop marker carries ``Order.stops_order_id`` (the
running order of its drug when the marker is written, by the medication course
view) and ``Order.stop_reason`` (a key: ``archetype_switch``,
``antithrombotic_plan``, ``complication_hold``, ``complication_stop``). Markers are
built only by ``order.stop_marker.stop_marker_order``, which takes both fields as
required keyword arguments and rejects an unknown reason, so a marker without the
fields cannot be written. The text and the id of the marker are unchanged.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import clinosim
from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules
from clinosim.modules.clinical_course.complication_handlers.stop_orders import complication_stop_orders
from clinosim.modules.order import stop_marker as sm
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.output import CIFPatientRecord
from tests.unit.modules.clinical_course.test_complication_stop_orders_4184 import _FakeContext, _med
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay

pytestmark = pytest.mark.unit

_AT = datetime(2026, 6, 22, 13, 0)
_ONSET = datetime(2026, 6, 22, 12, 0)


def _kwargs() -> dict[str, object]:
    return {
        "stops_order_id": "ORD-E1-ADM-M01",
        "stop_reason": sm.STOP_REASON_ARCHETYPE_SWITCH,
        "encounter_id": "E1",
        "day": 3,
        "label": "0",
        "patient_id": "P1",
        "ordered_datetime": _AT,
        "urgency": "routine",
        "clinical_intent": "Day 3: Cefazolin stopped",
        "clinical_intent_ja": "第3病日 セファゾリン中止",
    }


def _marker(**overrides: object) -> Order:
    return sm.stop_marker_order("Cefazolin", **{**_kwargs(), **overrides})  # type: ignore[arg-type]


def test_the_order_defaults_carry_no_stop() -> None:
    order = Order()
    assert (order.stops_order_id, order.stop_reason) == ("", "")


def test_the_builder_writes_the_marker_text_and_id_of_before_and_the_typed_fields() -> None:
    marker = _marker()
    assert marker.display_name == sm.make_stop_marker("Cefazolin") == "DISCONTINUE: Cefazolin"
    assert marker.order_id == sm.make_stop_order_id("E1", 3, "0", "Cefazolin") == "ORD-E1-STOP-D3-0-Cefazoli"
    assert (marker.stops_order_id, marker.stop_reason) == ("ORD-E1-ADM-M01", "archetype_switch")
    assert (marker.patient_id, marker.order_type, marker.status, marker.urgency) == (
        "P1",
        OrderType.MEDICATION,
        OrderStatus.PLACED,
        "routine",
    )
    assert marker.ordered_datetime == _AT and marker.encounter_id == ""
    assert sm.is_stop_marker(marker) and sm.is_stop_order_id(marker)


@pytest.mark.parametrize("reason", sorted(sm.STOP_REASONS))
def test_a_complication_reason_writes_the_complication_hold_id(reason: str) -> None:
    marker = _marker(stop_reason=reason, id_drug="cefazolin")
    assert sm.is_complication_hold(marker) is (reason in {"complication_hold", "complication_stop"})
    assert marker.order_id.endswith("-cefazoli")


def test_the_reasons_are_the_four_keys_of_the_design() -> None:
    assert sm.STOP_REASONS == frozenset(
        {
            "archetype_switch",
            "antithrombotic_plan",
            "complication_hold",
            "complication_stop",
            "interaction_yield",
            # Issue #4270: a disease protocol holds a home medication on admission.
            "admission_hold",
            # Issue #4353: the reasons of a stop without a marker.
            "superseded",
            # Issue #4614: replaced together with another order that the later order names.
            "superseded_with_another",
            "oral_intake_resumed",
            "maintenance_fluid_day_limit",
            "subcutaneous_insulin_transition",
            "hemodynamics_stable",
            "de_escalation",
            "renal_dose_change",
            "therapeutic_anticoagulation",
            # Issue #4422: a creatinine of the stay puts a running oral drug outside its label.
            "renal_withhold",
            # Issue #4614: ketoacidosis infusions that end with nothing replacing them.
            "ketoacidosis_resolved",
        }
    )


@pytest.mark.parametrize("missing", ["stops_order_id", "stop_reason"])
def test_a_marker_without_a_typed_field_cannot_be_built(missing: str) -> None:
    kwargs = {k: v for k, v in _kwargs().items() if k != missing}
    with pytest.raises(TypeError, match=missing):
        sm.stop_marker_order("Cefazolin", **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("reason", ["", "stopped", "Archetype_switch"])
def test_an_unknown_reason_is_rejected(reason: str) -> None:
    with pytest.raises(ValueError, match="stop reason"):
        _marker(stop_reason=reason)


def test_a_non_string_stopped_order_id_is_rejected() -> None:
    with pytest.raises(TypeError, match="stops_order_id"):
        _marker(stops_order_id=None)


def test_only_the_stop_marker_module_builds_the_marker_text_or_id() -> None:
    """Guard: every production marker goes through ``stop_marker_order`` (so it has the fields)."""
    root = Path(clinosim.__file__).resolve().parent
    offenders = []
    for path in sorted(root.rglob("*.py")):
        if path.name == "stop_marker.py" and path.parent.name == "order":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                if name in {"make_stop_marker", "make_stop_order_id"}:
                    offenders.append(f"{path.relative_to(root)}:{node.lineno}")
    assert offenders == []


def test_the_cif_record_carries_the_fields() -> None:
    record = CIFPatientRecord(orders=[_marker()])
    (order,) = cif_record_dict(record)["orders"]
    assert (order["stops_order_id"], order["stop_reason"]) == ("ORD-E1-ADM-M01", "archetype_switch")


# --- the writer sites -------------------------------------------------------------------------


def _placed(order_id: str, name: str, at: datetime) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def _markers(orders: list[Order]) -> list[Order]:
    return [o for o in orders if sm.is_stop_marker(o)]


def test_an_archetype_stop_names_the_running_order_of_its_drug() -> None:
    first = _placed("ORD-E1-ADM-M01", "Cefmetazole 1g IV q12h", ADMIT)
    later = _placed("ORD-E1-MOD-D1-M02", "Cefmetazole 2g IV q12h", ADMIT + timedelta(days=1))
    run = _run([first, later])
    dl._stop_archetype_medications(_stay("japan"), run, 2, {"stop": ["Cefmetazole"]})
    (marker,) = _markers(run.orders)
    assert (marker.stops_order_id, marker.stop_reason) == (later.order_id, "archetype_switch")
    assert marker.order_id == "ORD-E1-STOP-D2-0-Cefmetaz"


def test_an_antithrombotic_plan_stop_names_the_running_aspirin(monkeypatch: pytest.MonkeyPatch) -> None:
    from clinosim.simulator import antithrombotic_plan

    aspirin = _placed("ORD-E1-ANTITHR-D1-Aspirin", "Aspirin 81mg PO daily", ADMIT + timedelta(days=1))
    run = _run([aspirin])
    stay = _stay("us")
    stay.protocol = SimpleNamespace(antithrombotic_plan=object())
    spec = {"drug_id": "aspirin", "dose": "81mg PO daily", "route": "PO"}
    monkeypatch.setattr(
        antithrombotic_plan,
        "steps_for_day",
        lambda *a, **k: [antithrombotic_plan.PlanStep("stop", spec)] if k["is_running"]("aspirin") else [],
    )
    monkeypatch.setattr(dl, "_gate_medication_orders", lambda stay, orders, *a, **k: orders)
    dl._apply_antithrombotic_plan(stay, run, 7)
    (marker,) = _markers(run.orders)
    assert (marker.stops_order_id, marker.stop_reason) == (aspirin.order_id, "antithrombotic_plan")
    assert marker.order_id == "ORD-E1-STOP-D7-AT0-Aspirin"


def test_a_complication_hold_names_each_running_anticoagulant() -> None:
    ctx = _FakeContext(
        orders=[_med("Enoxaparin", "enoxaparin", "ORD-E1-ADM-M01"), _med("Apixaban", "apixaban", "ORD-E1-ADM-M02")]
    )
    markers = complication_stop_orders(ctx, 4, "gi_bleeding", "hold_anticoagulation", _ONSET)
    assert [(m.stops_order_id, m.stop_reason) for m in markers] == [
        ("ORD-E1-ADM-M01", "complication_hold"),
        ("ORD-E1-ADM-M02", "complication_hold"),
    ]


def test_the_planned_prophylaxis_not_yet_ordered_has_no_stopped_order() -> None:
    """The planned VTE prophylaxis is ordered after the stay's loop, so no order of it runs yet."""
    ctx = _FakeContext(country="japan", is_dvt_prophylaxis_planned=True)
    (marker,) = complication_stop_orders(ctx, 4, "gi_bleeding", "hold_anticoagulation", _ONSET)
    assert (marker.stops_order_id, marker.stop_reason) == ("", "complication_hold")


@pytest.mark.parametrize(
    ("action", "name", "drug_id"),
    [("stop_offending_antibiotic", "Levofloxacin", "levofloxacin"), ("stop_interacting_nsaid", "Naproxen", "naproxen")],
)
def test_a_complication_stop_names_the_running_order(action: str, name: str, drug_id: str) -> None:
    ctx = _FakeContext(orders=[_med(name, drug_id, "ORD-E1-ADM-M01"), _med(name, drug_id, "ORD-E1-MOD-D2-M02")])
    (marker,) = complication_stop_orders(ctx, 4, "c_diff_colitis", action, _ONSET)
    assert (marker.stops_order_id, marker.stop_reason) == ("ORD-E1-MOD-D2-M02", "complication_stop")


def test_every_stop_action_declares_a_complication_reason() -> None:
    reasons = {name: spec.stop_reason for name, spec in load_complication_action_rules().stop_actions.items()}
    assert reasons == {
        "hold_anticoagulation": "complication_hold",
        "hold_antithrombotics": "complication_hold",  # Issue #4295: an intracranial bleed
        "stop_interacting_nsaid": "complication_stop",
        "stop_offending_antibiotic": "complication_stop",
    }
