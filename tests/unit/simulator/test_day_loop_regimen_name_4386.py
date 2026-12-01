"""Issue #4386: the day loop names an order and decides a repeat through the shared helpers.

``order.engine.regimen_order_name`` is the one function that names an order with
its regimen; the archetype start, the vasopressor start and the escalation named
theirs with an inline ``f"{drug} {dose}".strip()``. ``_repeats_running_order`` is
the one decision "this order repeats the running order of its drug"; the
escalation carried its own copy. Behavior-preserving: no output changes.
"""

from __future__ import annotations

import ast
import inspect
from types import SimpleNamespace

import pytest

from clinosim.fired_counters import reset, snapshot
from clinosim.modules.order.engine import regimen_order_name
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


def test_no_order_name_is_built_inline_in_the_day_loop() -> None:
    """No ``f"..{..}..".strip()`` remains: an order name comes from ``regimen_order_name``."""
    tree = ast.parse(inspect.getsource(dl))
    inline = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "strip"
        and isinstance(node.func.value, ast.JoinedStr)
    ]
    assert inline == []


def test_the_archetype_start_is_named_as_regimen_order_name_names_it() -> None:
    stay, run = _stay(), _run()
    dl._start_archetype_treatments(stay, run, 3, {"start": {"us": [{"drug_id": "meropenem", "dose": "1g IV q8h"}]}})
    (order,) = run.orders
    assert order.display_name == regimen_order_name("Meropenem", "1g IV q8h")


def test_the_escalation_is_named_as_regimen_order_name_names_it() -> None:
    stay, run = _stay(), _run()
    stay.protocol = SimpleNamespace(
        drugs={"escalation": {"us": [{"drug_id": "meropenem", "dose": "1g IV q8h", "route": "IV"}]}}
    )
    dl._escalate_treatment(stay, run, 3)
    (order,) = run.orders
    assert order.display_name == regimen_order_name("Meropenem", "1g IV q8h")


def test_an_escalation_asks_repeats_running_order_whether_it_repeats(monkeypatch) -> None:
    """The decision has one owner: when it says repeat, the escalation is skipped."""
    stay, run = _stay(), _run()
    stay.protocol = SimpleNamespace(
        drugs={"escalation": {"us": [{"drug_id": "meropenem", "dose": "1g IV q8h", "route": "IV"}]}}
    )
    asked = []
    monkeypatch.setattr(dl, "_repeats_running_order", lambda s, r, o, d: asked.append(d) or True)
    reset()
    dl._escalate_treatment(stay, run, 3)
    assert run.orders == []
    assert len(asked) == 1
    assert snapshot().get("escalation.repeat_of_running_order_skipped") == 1
