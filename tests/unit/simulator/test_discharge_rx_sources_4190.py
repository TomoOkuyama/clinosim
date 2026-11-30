"""The item sources of the discharge prescription as named steps (Issue #4190).

``build_discharge_rx`` builds one draft (``_DischargeDraft``) and fills it from
its sources in a fixed order: the protocol's ``discharge_oral`` selection, the
continued home medications, the protocol's ``continue_at_discharge``
categories, the complication's continuation (with the triple-antithrombotic
limit and the held-anticoagulant decisions), then the minor's weight-based
doses and the queued holds. Each source is a module-level step; only the two
steps that sample (``select_with_exclusive_classes``) receive the sub-RNG.
These tests pin that structure; the effect of every check is pinned by
``test_discharge_rx_item_checks_4189.py`` and the other discharge tests.
"""

from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from clinosim.simulator import discharge_rx

pytestmark = pytest.mark.unit

STEPS = (
    "_add_protocol_discharge_oral",
    "_add_chronic_continuation",
    "_add_continue_at_discharge",
    "_add_complication_continuation",
    "_dose_for_child",
    "_log_pending_holds",
)
DRAWING_STEPS = {"_add_protocol_discharge_oral", "_add_continue_at_discharge"}
MAX_LINES = 150


def _tree(func) -> ast.FunctionDef:
    node = ast.parse(textwrap.dedent(inspect.getsource(func))).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


def _called_names(node: ast.AST) -> list[str]:
    calls = [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    calls.sort(key=lambda c: (c.lineno, c.col_offset))
    return [c.func.id for c in calls]  # type: ignore[attr-defined]


def test_build_discharge_rx_calls_each_source_once_in_order() -> None:
    called = [name for name in _called_names(_tree(discharge_rx.build_discharge_rx)) if name in STEPS]
    assert called == list(STEPS)


def test_each_step_takes_the_draft_first() -> None:
    for name in STEPS:
        first = next(iter(inspect.signature(getattr(discharge_rx, name)).parameters))
        assert first == "state", name


def test_only_the_sampling_steps_receive_the_rng() -> None:
    for name in STEPS:
        params = inspect.signature(getattr(discharge_rx, name)).parameters
        assert ("rng" in params) == (name in DRAWING_STEPS), name
    build = _tree(discharge_rx.build_discharge_rx)
    assert "select_with_exclusive_classes" not in _called_names(build)
    for name in STEPS:
        samples = "select_with_exclusive_classes" in _called_names(_tree(getattr(discharge_rx, name)))
        assert samples == (name in DRAWING_STEPS), name


def test_build_and_steps_are_short() -> None:
    for name in ("build_discharge_rx", *STEPS):
        lines, _ = inspect.getsourcelines(getattr(discharge_rx, name))
        assert len(lines) < MAX_LINES, (name, len(lines))
