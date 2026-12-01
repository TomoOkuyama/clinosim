"""The empirical antibiotic of an infectious complication is handler 10 of the complication action
registry (Issue #4182, AD-72; the behavior of Issue #3543).

The handler orders the first-line antibiotic of the protocol ``complication_actions.yaml`` names for
the complication, through the stay's drug-safety gate, falls back to the protocol's
``alternative_penicillin_allergy`` agent when the gate rules the whole first line out, and orders
nothing when the drug already runs or no regimen is named. These tests run it over a fake context;
the stay-level behavior is pinned by ``tests/unit/simulator/test_complication_antibiotic_3543.py``
and the byte-identity by ``scripts/refactor-diff.sh``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import same_drug
from clinosim.modules.clinical_course.complication_handlers import (
    COMPLICATION_ACTION_HANDLERS,
    run_complication_handlers,
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    TREATMENT_ORDER,
    ComplicationActionContext,
    ComplicationActionEvent,
)
from clinosim.seeding import complication_antibiotic_seed
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_ONSET = datetime(2026, 6, 22, 12, 0)
_DAY = 4
_ASPIRATION = {"name": "aspiration_pneumonia", "actions": ["start_antibiotic", "NPO_or_NG_tube"]}


@dataclass
class _FakeContext:
    """A stay seen through the context; ``reject`` names drugs the fake drug-safety gate rules out."""

    orders: list[Order] = field(default_factory=list)
    intubated: bool = False
    encounter_id: str = "E1"
    patient_id: str = "P1"
    country: str = "us"
    attending_id: str = "DR1"
    reject: tuple[str, ...] = ()
    running_names: list[str] = field(default_factory=list)
    calls: list[tuple[Any, ...]] = field(default_factory=list)

    def airway_escalation_allowed(self) -> bool:
        return True

    def start_oxygen_support(self, kind: str, at: datetime) -> None:
        self.calls.append(("start_oxygen_support", kind, at))

    def secure_airway(self, at: datetime) -> None:
        self.calls.append(("secure_airway", at))

    def trigger_icu(self, day: int) -> None:
        self.calls.append(("trigger_icu", day))

    def running(self, drug: str) -> bool:
        return any(o.status == OrderStatus.PLACED and same_drug(o.drug_id or o.display_name, drug) for o in self.orders)

    def running_medication_names(self) -> list[str]:
        self.calls.append(("running_medication_names",))
        return list(self.running_names)

    def gate_medication_orders(self, orders: list[Order], at: datetime, accepted: list[str]) -> list[Order]:
        self.calls.append(("gate", [o.display_name for o in orders], at, list(accepted)))
        return [o for o in orders if o.display_name not in self.reject]

    def decide_doses_at_placement(self, orders: list[Order]) -> None:
        self.calls.append(("decide_doses_at_placement", [o.order_id for o in orders], list(self.orders)))

    def chart(self, orders: list[Order], seed: int) -> None:
        self.calls.append(("chart", [o.order_id for o in orders], seed))


def _event(entry: dict[str, Any] = _ASPIRATION) -> ComplicationActionEvent:
    return ComplicationActionEvent(entry=dict(entry), onset=_ONSET, day=_DAY)


def _antibiotic():  # type: ignore[no-untyped-def]
    (handler,) = (h for h in COMPLICATION_ACTION_HANDLERS if h.kind == "antibiotic")
    return handler


def _fired(path: str) -> int:
    return fired_counters.snapshot().get(path, 0)


def test_the_antibiotic_is_handler_10_before_the_treatment_step() -> None:
    handler = _antibiotic()
    assert handler.order == 10 < TREATMENT_ORDER
    assert handler.applies(_ASPIRATION)
    assert handler.applies({"name": "urinary_tract_infection", "actions": ["start_antibiotics"]})  # an alias
    assert not handler.applies({"name": "dvt", "actions": ["anticoagulation"]})
    assert not handler.applies({"name": "x"})


def test_the_fake_context_satisfies_the_protocol() -> None:
    ctx: ComplicationActionContext = _FakeContext()
    assert ctx.running("ceftriaxone") is False


def test_the_first_line_regimen_is_gated_ordered_and_charted() -> None:
    before = _fired("complication.antibiotic.ordered")
    ctx = _FakeContext(running_names=["Amlodipine"])
    _antibiotic().run(_event(), ctx)
    (order,) = ctx.orders
    assert order.display_name == "Ampicillin/Sulbactam 3g IV q6h"
    assert order.order_id == "ORD-E1-COMPABX-D4-aspiration-p-0"
    assert order.ordered_datetime == _ONSET.replace(hour=13)
    assert order.ordered_by == "DR1" and order.patient_id == "P1" and order.encounter_id == "E1"
    assert order.clinical_intent and order.clinical_intent_ja
    assert ctx.calls == [
        ("running_medication_names",),
        ("gate", ["Ampicillin/Sulbactam 3g IV q6h"], _ONSET.replace(hour=13), ["Amlodipine"]),
        # Issue #4179: the renal dose is decided before the order joins the stay's orders.
        ("decide_doses_at_placement", [order.order_id], []),
        ("chart", [order.order_id], complication_antibiotic_seed("E1", _DAY, "aspiration_pneumonia")),
    ]
    assert _fired("complication.antibiotic.ordered") == before + 1


def test_a_first_line_ruled_out_by_the_gate_falls_back_to_the_allergy_alternative() -> None:
    ctx = _FakeContext(reject=("Ampicillin/Sulbactam 3g IV q6h",))
    _antibiotic().run(_event(), ctx)
    assert [o.display_name for o in ctx.orders] == ["Clindamycin 600mg IV q8h"]
    gates = [c[1] for c in ctx.calls if c[0] == "gate"]
    assert gates == [["Ampicillin/Sulbactam 3g IV q6h"], ["Clindamycin 600mg IV q8h"]]


def test_a_running_antibiotic_is_not_ordered_again() -> None:
    running = Order(
        order_id="ORD-OLD",
        order_type=OrderType.MEDICATION,
        display_name="Ampicillin/Sulbactam",
        drug_id="ampicillin_sulbactam",
        status=OrderStatus.PLACED,
    )
    before = _fired("complication.antibiotic.ordered")
    ctx = _FakeContext(orders=[running])
    _antibiotic().run(_event(), ctx)
    assert ctx.orders == [running]
    assert [c for c in ctx.calls if c[0] in ("gate", "chart")] == []
    assert _fired("complication.antibiotic.ordered") == before


def test_nothing_is_ordered_when_the_gate_rules_out_every_block() -> None:
    ctx = _FakeContext(reject=("Ampicillin/Sulbactam 3g IV q6h", "Clindamycin 600mg IV q8h"))
    _antibiotic().run(_event(), ctx)
    assert ctx.orders == []
    assert [c for c in ctx.calls if c[0] == "chart"] == []


def test_a_complication_without_a_named_regimen_orders_nothing() -> None:
    ctx = _FakeContext()
    _antibiotic().run(_event({"name": "intra_abdominal_abscess", "actions": ["antibiotics"]}), ctx)
    assert ctx.orders == [] and ctx.calls == []


def test_the_registry_runs_the_antibiotic_before_the_later_handlers() -> None:
    # Issue #4185: one registry call runs every kind (the treatment step, 20, does not apply here).
    ctx = _FakeContext()
    entry = {"name": "aspiration_pneumonia", "actions": ["start_antibiotic", "icu_transfer"]}
    run_complication_handlers(_event(entry), ctx)
    assert [c[0] for c in ctx.calls] == [
        "running_medication_names",
        "gate",
        "decide_doses_at_placement",
        "chart",
        "trigger_icu",
    ]
