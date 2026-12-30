"""The stop markers and the anticoagulation withhold of a complication live in ``clinical_course``
(Issue #4184; the behavior of Issues #3864, #3896, #3960 and #3972).

``complication_stop_orders`` builds the ``DISCONTINUE`` markers of a stop action for the running drugs
of its classes (and the planned VTE prophylaxis drug), ``log_anticoagulation_withhold`` records the
withheld therapeutic anticoagulant in the safety-skip log. Both act on the stay only through the
``ComplicationActionContext``; these tests run them over a fake context and pin the marker ids,
names, times and intents, the log entries and the counters the day loop produced before the move.
The stay-level behavior is pinned by ``tests/unit/simulator/test_complication_treatment_3864.py``
and the byte-identity by ``scripts/refactor-diff.sh``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import is_same_drug
from clinosim.modules.clinical_course.complication_handlers.context import ComplicationActionContext
from clinosim.modules.clinical_course.complication_handlers.stop_orders import (
    complication_stop_orders,
    localize_complication_name,
    log_anticoagulation_withhold,
)
from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_ONSET = datetime(2026, 6, 22, 12, 0)
_ORDER_TIME = _ONSET.replace(hour=13)
_DAY = 4


@dataclass
class _FakeContext:
    """A stay seen through the context: its orders, the planned prophylaxis, the protocol's drug blocks."""

    orders: list[Order] = field(default_factory=list)
    encounter_id: str = "E1"
    patient_id: str = "P1"
    country: str = "us"
    attending_id: str = "DR1"
    is_dvt_prophylaxis_planned: bool = False
    protocol_drugs: dict[str, Any] = field(default_factory=dict)
    is_intubated: bool = False
    skips: list[Any] = field(default_factory=list)

    def is_still_running(self, drug: str) -> bool:
        running = False
        for order in self.orders:
            if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED:
                continue
            name = order.display_name or ""
            if is_stop_marker(name):
                running = running and not is_same_drug(stopped_drug(name), drug)
            elif is_same_drug(order.drug_id or name, drug):
                running = True
        return running

    def log_safety_skip(self, entry: Any) -> None:
        self.skips.append(entry)

    # the rest of the Protocol, unused here
    def is_airway_escalation_allowed(self) -> bool:
        return True

    def start_oxygen_support(self, kind: str, at: datetime) -> None: ...

    def secure_airway(self, at: datetime) -> None: ...

    def trigger_icu(self, day: int) -> None: ...

    def is_running(self, drug: str) -> bool:
        return False

    def running_medication_names(self) -> list[str]:
        return []

    def gate_medication_orders(self, orders: list[Order], at: datetime, accepted: list[str]) -> list[Order]:
        return orders

    def chart(self, orders: list[Order], seed: int) -> None: ...


def _med(name: str, drug_id: str | None, order_id: str, duration_days: int | None = None) -> Order:
    return Order(
        order_id=order_id,
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=datetime(2026, 6, 18, 10, 0),
        duration_days=duration_days,
    )


def _delta(before: dict[str, int], path: str) -> int:
    return fired_counters.snapshot().get(path, 0) - before.get(path, 0)


def test_the_fake_context_satisfies_the_protocol() -> None:
    ctx: ComplicationActionContext = _FakeContext()
    assert ctx.is_still_running("enoxaparin") is False
    assert ctx.is_dvt_prophylaxis_planned is False and ctx.protocol_drugs == {}


def test_a_bleed_writes_one_marker_per_running_anticoagulant_and_the_planned_prophylaxis_once() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(
        orders=[_med("Enoxaparin", "enoxaparin", "ORD-E1-ADM-M01"), _med("Apixaban", "apixaban", "ORD-E1-ADM-M02")],
        is_dvt_prophylaxis_planned=True,  # the US regimen is enoxaparin, already held: no second marker
    )
    markers = complication_stop_orders(ctx, _DAY, "gi_bleeding", "hold_anticoagulation", _ONSET)
    assert [(m.order_id, m.display_name) for m in markers] == [
        ("ORD-E1-STOP-D4-COMPHOLD-0-enoxapar", "DISCONTINUE: Enoxaparin"),
        ("ORD-E1-STOP-D4-COMPHOLD-1-apixaban", "DISCONTINUE: Apixaban"),
    ]
    for m in markers:
        assert (m.patient_id, m.order_type, m.urgency, m.status) == (
            "P1",
            OrderType.MEDICATION,
            "urgent",
            OrderStatus.PLACED,
        )
        assert m.ordered_datetime == _ORDER_TIME
        assert m.clinical_intent == "Day 4: anticoagulant stopped for GI bleeding"
        assert m.clinical_intent_ja == "第4病日 消化管出血の発症に対し抗凝固薬を中止"
    assert ctx.orders[2:] == []  # the markers are returned, not added
    assert _delta(before, "complication.stop_markers.hold_anticoagulation") == 2
    assert _delta(before, "stop_marker.complication_stop_orders.written") == 2
    assert _delta(before, "complication.label.treatment_order") == 2
    assert _delta(before, "stop_marker.complication_stop_orders.marker_skipped") == 0


def test_the_planned_prophylaxis_alone_gets_a_marker_in_japan() -> None:
    ctx = _FakeContext(country="japan", is_dvt_prophylaxis_planned=True)
    (marker,) = complication_stop_orders(ctx, _DAY, "gi_bleeding", "hold_anticoagulation", _ONSET)
    assert (marker.order_id, marker.display_name) == ("ORD-E1-STOP-D4-COMPHOLD-0-Heparin", "DISCONTINUE: Heparin")


def test_the_inciting_antibiotic_is_stopped_with_the_no_replacement_intent() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(
        orders=[
            _med("Ceftriaxone", "ceftriaxone", "ORD-E1-ADM-M01", duration_days=3),  # its course is over
            _med("Levofloxacin", "levofloxacin", "ORD-E1-ADM-M02"),
            _med("Metronidazole", "metronidazole", "ORD-E1-ADM-M03"),  # spared nitroimidazole
        ]
    )
    (marker,) = complication_stop_orders(ctx, _DAY, "c_diff_colitis", "stop_offending_antibiotic", _ONSET)
    assert (marker.order_id, marker.display_name) == (
        "ORD-E1-STOP-D4-COMPHOLD-0-levoflox",
        "DISCONTINUE: Levofloxacin",
    )
    assert marker.clinical_intent == (
        "Day 4: inciting antibiotic stopped for C. difficile colitis; no replacement antibiotic ordered"
        " (the protocol defines no lower-risk alternative)"
    )
    assert _delta(before, "complication.stop_markers.stop_offending_antibiotic") == 1


def test_a_protocol_with_the_replacement_block_keeps_the_plain_intent() -> None:
    ctx = _FakeContext(
        orders=[_med("Levofloxacin", "levofloxacin", "ORD-E1-ADM-M02")],
        protocol_drugs={"lower_cdi_risk_alternative": [{"drug_id": "x"}]},
    )
    (marker,) = complication_stop_orders(ctx, _DAY, "c_diff_colitis", "stop_offending_antibiotic", _ONSET)
    assert "no replacement" not in marker.clinical_intent
    assert marker.clinical_intent.startswith("Day 4: inciting antibiotic stopped for C. difficile colitis")


def test_a_drug_already_stopped_by_a_marker_gets_no_second_marker() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(
        orders=[_med("Ibuprofen", "ibuprofen", "ORD-E1-ADM-M01"), _med("DISCONTINUE: Ibuprofen", None, "ORD-X-STOP")]
    )
    assert complication_stop_orders(ctx, _DAY, "dvt", "stop_interacting_nsaid", _ONSET) == []
    assert _delta(before, "stop_marker.complication_stop_orders.marker_skipped") == 1
    assert _delta(before, "complication.stop_markers.stop_interacting_nsaid") == 0


def test_the_nsaid_stop_marker() -> None:
    ctx = _FakeContext(orders=[_med("Naproxen", "naproxen", "ORD-E1-ADM-M01")])
    (marker,) = complication_stop_orders(ctx, _DAY, "dvt", "stop_interacting_nsaid", _ONSET)
    assert marker.order_id == "ORD-E1-STOP-D4-COMPHOLD-0-naproxen"
    assert marker.clinical_intent == "Day 4: NSAID stopped because therapeutic anticoagulation was started for DVT"


def test_the_anticoagulant_withheld_for_a_bleed_is_logged() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext()
    log_anticoagulation_withhold(
        ctx, "start_anticoagulation", _ONSET, "anticoagulant_withheld_for_bleeding", "gi_bleeding", "bleeding", None
    )
    (entry,) = ctx.skips
    assert (entry.encounter_id, entry.candidate_drug, entry.candidate_drug_ja) == (
        "E1",
        "Rivaroxaban",
        "リバーロキサバン",
    )
    assert (entry.event_type, entry.stopped_on_day, entry.timestamp) == ("hold", None, "2026-06-22T12:00:00")
    assert entry.verdict.rule_id == "complication-anticoagulation-withheld"
    assert entry.verdict.matched_classes == ("anticoagulant", "bleeding")
    assert entry.active_conflict == "active GI bleeding, which rules out therapeutic anticoagulation"
    assert _delta(before, "complication.treatment.withheld_for_bleeding") == 1


def test_the_anticoagulant_withheld_for_an_intracranial_hemorrhage_is_logged_in_japan() -> None:
    before = fired_counters.snapshot()
    ctx = _FakeContext(country="japan")
    log_anticoagulation_withhold(
        ctx,
        "start_anticoagulation",
        _ONSET,
        "anticoagulant_withheld_for_intracranial_hemorrhage",
        "pulmonary_embolism",
        "intracranial_hemorrhage",
        5,
    )
    (entry,) = ctx.skips
    assert (entry.candidate_drug, entry.stopped_on_day) == ("Heparin", 5)
    assert entry.verdict.matched_classes == ("anticoagulant", "intracranial_hemorrhage")
    assert entry.active_conflict_ja == "頭蓋内出血の入院中で出血リスクが高く、肺塞栓症に対する抗凝固療法を行わないため"
    assert _delta(before, "complication.treatment.withheld_for_intracranial_hemorrhage") == 1


def test_the_localized_name_counts_the_treatment_order_label() -> None:
    before = fired_counters.snapshot()
    assert localize_complication_name("gi_bleeding", "en") == "GI bleeding"
    assert localize_complication_name("gi_bleeding", "ja") == "消化管出血"
    assert _delta(before, "complication.label.treatment_order") == 2
