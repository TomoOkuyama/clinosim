"""An intracranial bleed holds every running antithrombotic (Issue #4295).

The hemorrhagic transformation of a cerebral infarction declares ``hold_antithrombotics``. It is
an executed stop action: every running anticoagulant and antiplatelet, whichever path started it
(a complication's therapeutic heparin, the stroke plan's agents, a home drug), gets a
``DISCONTINUE`` marker at the onset order time that names the stopped order and the reason
``complication_hold``. The planned VTE prophylaxis is held too since Issue #4384
(``test_prophylaxis_held_at_brain_bleed_4384.py``).
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim import fired_counters
from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules, stop_actions_of
from clinosim.modules.clinical_course.complication_handlers.stop_orders import complication_stop_orders
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.modules.clinical_course.test_complication_stop_orders_4184 import _FakeContext

pytestmark = pytest.mark.unit

_ONSET = datetime(2026, 6, 24, 12, 0)
_DAY = 6


def _order(name: str, drug_id: str, order_id: str, frequency: str = "") -> Order:
    return Order(
        order_id=order_id,
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=datetime(2026, 6, 20, 13, 0),
        frequency=frequency,
    )


def _hemorrhagic_transformation() -> dict:
    protocol = load_disease_protocol("cerebral_infarction")
    (entry,) = [c for c in protocol.complications if c.get("name") == "hemorrhagic_transformation"]
    return entry


def test_the_hemorrhagic_transformation_declares_an_executed_hold_of_every_antithrombotic() -> None:
    assert stop_actions_of(_hemorrhagic_transformation()) == ["hold_antithrombotics"]
    spec = load_complication_action_rules().stop_actions["hold_antithrombotics"]
    assert set(spec.classes) == {"anticoagulant", "antiplatelet"}
    assert spec.stop_reason == STOP_REASON_COMPLICATION_HOLD
    assert spec.planned_prophylaxis is True  # Issue #4384


def test_a_running_complication_heparin_infusion_and_the_plan_agents_are_held_at_the_bleed() -> None:
    before = fired_counters.snapshot()
    infusion = _order("Heparin", "heparin", "ORD-E1-COMPTX-D3-dvt-0-INFUSION", frequency="continuous")
    oral = _order("Edoxaban", "edoxaban", "ORD-E1-COMPTX-D3-dvt-1")
    aspirin = _order("Aspirin", "aspirin", "ORD-E1-ANTITHR-D0-Aspirin-MAINT")
    clopidogrel = _order("Clopidogrel", "clopidogrel", "ORD-E1-ANTITHR-D0-Clopidog-MAINT")
    statin = _order("Atorvastatin", "atorvastatin", "ORD-E1-ADM-M01")
    ctx = _FakeContext(
        orders=[infusion, oral, aspirin, clopidogrel, statin], country="japan", is_dvt_prophylaxis_planned=True
    )
    markers = complication_stop_orders(ctx, _DAY, "hemorrhagic_transformation", "hold_antithrombotics", _ONSET)
    assert [(m.display_name, m.stops_order_id) for m in markers] == [
        ("DISCONTINUE: Heparin", infusion.order_id),
        ("DISCONTINUE: Edoxaban", oral.order_id),
        ("DISCONTINUE: Aspirin", aspirin.order_id),
        ("DISCONTINUE: Clopidogrel", clopidogrel.order_id),
    ]
    for marker in markers:
        assert marker.stop_reason == STOP_REASON_COMPLICATION_HOLD
        assert marker.ordered_datetime == _ONSET.replace(hour=13)
        assert marker.clinical_intent == "Day 6: antithrombotic stopped for hemorrhagic transformation"
        assert marker.clinical_intent_ja == "第6病日 出血性変化の発症に対し抗血栓薬を中止"
    assert fired_counters.snapshot().get("complication.stop_markers.hold_antithrombotics", 0) - before.get(
        "complication.stop_markers.hold_antithrombotics", 0
    ) == len(markers)


def test_no_planned_vte_prophylaxis_and_no_running_agent_gets_no_marker() -> None:
    # Issue #4384: a planned prophylaxis is held (see test_prophylaxis_held_at_brain_bleed_4384.py).
    ctx = _FakeContext(country="japan", is_dvt_prophylaxis_planned=False)
    assert complication_stop_orders(ctx, _DAY, "hemorrhagic_transformation", "hold_antithrombotics", _ONSET) == []
