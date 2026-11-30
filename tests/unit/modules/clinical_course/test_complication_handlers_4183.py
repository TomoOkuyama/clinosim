"""The complication action handler registry of ``clinical_course`` (Issue #4183, AD-72).

The actions of a triggered complication that the inpatient day runs after the antibiotic and the
treatment / stop steps are the entries of
``clinical_course.complication_handlers.COMPLICATION_ACTION_HANDLERS``, run in ``order`` over a
``ComplicationActionContext`` that the simulator implements. These tests pin the registered kinds
and orders, the import boundary (no handler imports the simulator), and each handler's rule over a
fake context; the byte-identity of the whole step is proven by ``scripts/refactor-diff.sh`` on the
corpus scenarios that fire each counter.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

import clinosim
from clinosim import fired_counters
from clinosim.modules.clinical_course.complication_handlers import (
    COMPLICATION_ACTION_HANDLERS,
    run_complication_handlers,
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    OXYGEN_SUPPORT_NIV,
    ComplicationActionContext,
    ComplicationActionEvent,
    complication_action_seed,
)
from clinosim.modules.critical_care.oxygen_course import oxygen_course_rules
from clinosim.seeding import text_seed
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent
_PACKAGE = _REPO_ROOT / "clinosim" / "modules" / "clinical_course" / "complication_handlers"
_ONSET = datetime(2026, 3, 3, 12, 0)
_DAY = 2


@dataclass
class _FakeContext:
    """Records what the handlers ask of the stay; ``secure_airway`` intubates, as the simulator's does."""

    orders: list[Order] = field(default_factory=list)
    intubated: bool = False
    allowed: bool = True
    calls: list[tuple[Any, ...]] = field(default_factory=list)

    def airway_escalation_allowed(self) -> bool:
        self.calls.append(("airway_escalation_allowed",))
        return self.allowed

    def start_oxygen_support(self, kind: str, at: datetime) -> None:
        self.calls.append(("start_oxygen_support", kind, at))

    def secure_airway(self, at: datetime) -> None:
        self.calls.append(("secure_airway", at))
        self.intubated = True

    def trigger_icu(self, day: int) -> None:
        self.calls.append(("trigger_icu", day))


def _event(**entry: Any) -> ComplicationActionEvent:
    return ComplicationActionEvent(entry=dict(entry), onset=_ONSET, day=_DAY)


def _handler(kind: str):  # type: ignore[no-untyped-def]
    (handler,) = (h for h in COMPLICATION_ACTION_HANDLERS if h.kind == kind)
    return handler


def _fired(path: str) -> int:
    return fired_counters.snapshot().get(path, 0)


def _medication(order_id: str, name: str, status: OrderStatus = OrderStatus.PLACED) -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        status=status,
    )


def test_the_registry_lists_the_kinds_in_todays_order() -> None:
    # AD-72 point 4: antibiotic 10 is a handler since Issue #4182; treatment / stop 20 is still
    # called directly, between the handlers below and above it.
    assert [(h.kind, h.order) for h in COMPLICATION_ACTION_HANDLERS] == [
        ("antibiotic", 10),
        ("niv", 30),
        ("airway", 40),
        ("icu_transfer", 50),
        ("aki_drug_cancellation", 60),
    ]


def test_no_handler_module_imports_the_simulator() -> None:
    for path in sorted(_PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith("clinosim.simulator"), f"{path.name} imports {name}"


_PROBE = """
import sys

sys.path.insert(0, {root!r})

from clinosim.modules.clinical_course import complication_handlers

assert complication_handlers.COMPLICATION_ACTION_HANDLERS
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_the_registry_imports_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_fake_context_satisfies_the_protocol() -> None:
    ctx: ComplicationActionContext = _FakeContext()
    assert ctx.intubated is False


def test_niv_starts_non_invasive_ventilation_at_the_onset() -> None:
    niv = _handler("niv")
    action = oxygen_course_rules().niv.start_action
    assert niv.applies({"name": "x", "actions": [action]})
    assert not niv.applies({"name": "x", "actions": ["icu_transfer"]})
    assert not niv.applies({"name": "x"})
    ctx = _FakeContext()
    niv.run(_event(name="x", actions=[action]), ctx)
    assert ctx.calls == [("start_oxygen_support", OXYGEN_SUPPORT_NIV, _ONSET)]


def test_airway_secures_the_airway_of_a_patient_not_yet_intubated() -> None:
    airway = _handler("airway")
    assert airway.applies({"name": "x", "actions": ["intubation"]})
    assert not airway.applies({"name": "x", "actions": ["icu_transfer"]})
    before = _fired("complication.airway.secured")
    ctx = _FakeContext()
    airway.run(_event(name="x", actions=["intubation"]), ctx)
    assert ctx.calls == [("airway_escalation_allowed",), ("secure_airway", _ONSET)]
    assert _fired("complication.airway.secured") == before + 1


def test_airway_does_nothing_when_intubated_or_declined() -> None:
    airway = _handler("airway")
    before = _fired("complication.airway.secured")
    intubated = _FakeContext(intubated=True)
    airway.run(_event(name="x", actions=["intubation"]), intubated)
    # The decision against intubation is not consulted for an intubated patient.
    assert intubated.calls == []
    declined = _FakeContext(allowed=False)
    airway.run(_event(name="x", actions=["intubation"]), declined)
    assert declined.calls == [("airway_escalation_allowed",)]
    assert _fired("complication.airway.secured") == before


def test_icu_transfer_on_the_action_or_on_an_intubating_complication_of_an_intubated_patient() -> None:
    icu = _handler("icu_transfer")
    assert icu.applies({"name": "x", "actions": ["icu_transfer"]})
    assert icu.applies({"name": "x", "actions": ["intubation"]})
    assert not icu.applies({"name": "x", "actions": ["iv_fluid_bolus"]})
    before = _fired("complication.icu_transfer")
    ctx = _FakeContext()
    icu.run(_event(name="x", actions=["icu_transfer"]), ctx)
    assert ctx.calls == [("trigger_icu", _DAY)]
    intubated = _FakeContext(intubated=True)
    icu.run(_event(name="x", actions=["intubation"]), intubated)
    assert intubated.calls == [("trigger_icu", _DAY)]
    not_intubated = _FakeContext()
    icu.run(_event(name="x", actions=["intubation"]), not_intubated)
    assert not_intubated.calls == []
    assert _fired("complication.icu_transfer") == before + 2


def test_aki_cancels_every_placed_metformin_order() -> None:
    aki = _handler("aki_drug_cancellation")
    assert aki.applies({"name": "acute_kidney_injury"})
    assert not aki.applies({"name": "dvt"})
    assert not aki.applies({})
    orders = [
        _medication("M1", "Metformin"),
        _medication("M2", "Metformin", OrderStatus.STOPPED),
        _medication("M3", "Amlodipine"),
        Order(order_id="L1", order_type=OrderType.LAB, display_name="Metformin level"),
        _medication("M4", "Metformin"),
    ]
    before = _fired("complication.aki.metformin_cancelled")
    aki.run(_event(name="acute_kidney_injury"), _FakeContext(orders=orders))
    assert [o.status for o in orders] == [
        OrderStatus.CANCELLED,
        OrderStatus.STOPPED,
        OrderStatus.PLACED,
        OrderStatus.PLACED,
        OrderStatus.CANCELLED,
    ]
    assert _fired("complication.aki.metformin_cancelled") == before + 2


def test_the_icu_handler_sees_the_intubation_of_the_airway_handler() -> None:
    ctx = _FakeContext()
    run_complication_handlers(_event(name="ards", actions=["mechanical_ventilation"]), ctx)
    assert ctx.calls == [("airway_escalation_allowed",), ("secure_airway", _ONSET), ("trigger_icu", _DAY)]


def test_handlers_run_in_order() -> None:
    action = oxygen_course_rules().niv.start_action
    ctx = _FakeContext(intubated=True)
    run_complication_handlers(_event(name="x", actions=["icu_transfer", action]), ctx)
    assert ctx.calls == [("start_oxygen_support", OXYGEN_SUPPORT_NIV, _ONSET), ("trigger_icu", _DAY)]


def test_a_new_kind_seed_is_a_named_digest_of_the_kind() -> None:
    seed = complication_action_seed("niv", "ENC-1", 2, "ards")
    assert seed == text_seed("complication-action:niv:ENC-1:2:ards")
    assert seed != complication_action_seed("airway", "ENC-1", 2, "ards")
