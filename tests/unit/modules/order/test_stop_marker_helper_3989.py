"""The one helper that knows how a medication stop is written (Issue #3989).

Every case compares the helper with the inline expression a call site used
before the helper existed (copied verbatim below), over the inputs the sites
see: a typed order, a duck-typed record order, a dict order and a bare name.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import clinosim
from clinosim.modules._shared import COMPLICATION_HOLD_ORDER_ID_MARKER, MED_STOP_ORDER_ID_MARKER, sanitize_id_token
from clinosim.modules.order import stop_marker as sm
from clinosim.types.encounter import Order, OrderType

P = "DISCONTINUE:"
NAMES = [
    "DISCONTINUE: Cefazolin",
    "DISCONTINUE:Cefazolin",
    "DISCONTINUE:   heparin  ",
    "DISCONTINUE:",
    "Cefazolin 2g",
    "discontinue: cefazolin",
    " DISCONTINUE: x",
    "",
    "Heparin DISCONTINUE: x",
]
IDS = [
    "ORD-E1-STOP-D3-0-cefazol",
    "ORD-E1-STOP-D3-COMPHOLD-0-apixaban",
    "ORD-E1-COMPHOLD-0-x",
    "ORD-E1-START-D3-x",
    "",
]


def _order(name: Any, order_id: str = "ORD-1") -> Order:
    return Order(order_id=order_id, patient_id="P1", order_type=OrderType.MEDICATION, display_name=name)


def test_construct_matches_the_three_hand_written_forms() -> None:
    # daily_loop: f"DISCONTINUE: {drug_name}" / {drug} / {name or key}
    for drug in ("Cefazolin", "heparin", "Ceftriaxone 1g"):
        assert sm.make_stop_marker(drug) == f"DISCONTINUE: {drug}"
    assert sm.make_stop_marker("") == "DISCONTINUE: "


@pytest.mark.parametrize("name", NAMES)
def test_is_stop_marker_strict_forms(name: str) -> None:
    order = _order(name)
    # `(o.display_name or "").startswith("DISCONTINUE:")` (medication_pipeline, complication_actions, ...)
    assert sm.is_stop_marker(order) is (order.display_name or "").startswith(P)
    # `o.display_name.startswith(...)` where a truthy display_name was tested first
    if order.display_name:
        assert sm.is_stop_marker(order) is order.display_name.startswith(P)
    # a bare name: `name.startswith(...)` (observation, drug_safety)
    assert sm.is_stop_marker(name) is name.startswith(P)
    # a dict order: `(order.get("display_name") or "").startswith(...)` (inline_bb)
    assert sm.is_stop_marker({"display_name": name}) is (({"display_name": name}).get("display_name") or "").startswith(
        P
    )


def test_is_stop_marker_strict_none_and_missing() -> None:
    assert sm.is_stop_marker(None) is False
    assert sm.is_stop_marker(_order(None)) is False
    assert sm.is_stop_marker({}) is False
    assert sm.is_stop_marker({"display_name": None}) is False
    # the strict form raises on an object without the field, exactly as `o.display_name` did
    with pytest.raises(AttributeError):
        sm.is_stop_marker(SimpleNamespace())


@pytest.mark.parametrize("name", NAMES)
def test_is_stop_marker_lenient_forms(name: str) -> None:
    # `str(getattr(o, "display_name", "") or "").startswith(...)` (supersede, discontinue_flip)
    for o in (SimpleNamespace(display_name=name), _order(name)):
        assert sm.is_stop_marker_lenient(o) is str(getattr(o, "display_name", "") or "").startswith(P)
    assert sm.is_stop_marker_lenient(SimpleNamespace()) is False
    assert sm.is_stop_marker_lenient(SimpleNamespace(display_name=None)) is False
    assert sm.is_stop_marker_lenient({"display_name": name}) is name.startswith(P)
    assert sm.is_stop_marker_lenient(name) is name.startswith(P)
    assert sm.is_stop_marker_lenient(None) is False


def test_lenient_coerces_a_non_string_name_the_strict_form_rejects() -> None:
    odd = SimpleNamespace(display_name=12)
    assert sm.is_stop_marker_lenient(odd) is False
    with pytest.raises(AttributeError):
        sm.is_stop_marker(odd)


@pytest.mark.parametrize("name", NAMES)
def test_stopped_drug(name: str) -> None:
    # `(o.display_name or "").removeprefix("DISCONTINUE:").strip()`
    assert sm.stopped_drug(_order(name)) == (name or "").removeprefix(P).strip()
    assert sm.stopped_drug(name) == name.removeprefix(P).strip()
    if name.startswith(P):
        # `display[len("DISCONTINUE:"):].strip()` (discontinue_flip, _medication_plan)
        assert sm.stopped_drug(name) == name[len(P) :].strip()
    assert sm.stopped_drug({"display_name": name}) == name.removeprefix(P).strip()
    assert sm.stopped_drug(_order(None)) == ""


def test_make_then_read_round_trips() -> None:
    assert sm.stopped_drug(sm.make_stop_marker("Cefazolin")) == "Cefazolin"
    assert sm.is_stop_marker(sm.make_stop_marker("Cefazolin"))


@pytest.mark.parametrize("oid", IDS)
def test_stop_id_forms(oid: str) -> None:
    order = _order("x", oid)
    # `MED_STOP_ORDER_ID_MARKER in o.order_id`
    assert sm.is_stop_order_id(order) is (MED_STOP_ORDER_ID_MARKER in oid)
    assert sm.is_stop_order_id(oid) is (MED_STOP_ORDER_ID_MARKER in oid)
    # `MED_STOP_ORDER_ID_MARKER in str(getattr(o, "order_id", ""))`
    rec = SimpleNamespace(order_id=oid)
    assert sm.is_stop_order_id_lenient(rec) is (MED_STOP_ORDER_ID_MARKER in str(getattr(rec, "order_id", "")))
    assert sm.is_stop_order_id_lenient(SimpleNamespace()) is False
    assert sm.is_stop_order_id_lenient({"order_id": oid}) is (MED_STOP_ORDER_ID_MARKER in oid)
    # `is_complication_hold`: both markers, `o.order_id`
    assert sm.is_complication_hold(order) is (
        MED_STOP_ORDER_ID_MARKER in oid and COMPLICATION_HOLD_ORDER_ID_MARKER in oid
    )


def test_make_stop_order_id_matches_the_hand_written_ids() -> None:
    enc, day = "E9", 4
    # daily_loop: f"ORD-{enc}{STOP}D{day}-{stop_idx}-{sanitize_id_token(drug, 8)}" and "-AT{idx}-"
    for label in ("0", "2", "AT1"):
        for drug in ("Cefazolin", "Piperacillin/tazobactam", "heparin"):
            assert (
                sm.make_stop_order_id(enc, day, label, drug)
                == f"ORD-{enc}{MED_STOP_ORDER_ID_MARKER}D{day}-{label}-{sanitize_id_token(drug, 8)}"
            )
    # daily_loop complication hold
    for idx in (0, 3):
        for key in ("apixaban", "Ibuprofen 400 mg"):
            oid = sm.make_stop_order_id(enc, day, str(idx), key, complication_hold=True)
            hold = COMPLICATION_HOLD_ORDER_ID_MARKER
            assert oid == f"ORD-{enc}{MED_STOP_ORDER_ID_MARKER}D{day}{hold}{idx}-{sanitize_id_token(key, 8)}"
            assert sm.is_complication_hold(_order("x", oid))
    assert not sm.is_complication_hold(_order("x", sm.make_stop_order_id(enc, day, "0", "x")))


CLINOSIM = Path(clinosim.__file__).parent


def _docstring_ids(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


def test_the_stop_literal_is_written_only_in_the_helper() -> None:
    offenders: list[str] = []
    for path in sorted(CLINOSIM.rglob("*.py")):
        if path.name == "stop_marker.py" and path.parent.name == "order":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = _docstring_ids(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                if "DISCONTINUE" in node.value:
                    offenders.append(f"{path.relative_to(CLINOSIM)}:{node.lineno}")
    assert not offenders, "the stop marker text belongs to modules/order/stop_marker.py: " + ", ".join(offenders)


def test_the_stop_id_markers_are_known_only_to_the_helper() -> None:
    allowed = {Path("modules/_shared.py"), Path("modules/order/stop_marker.py")}
    offenders = []
    for path in sorted(CLINOSIM.rglob("*.py")):
        rel = path.relative_to(CLINOSIM)
        if rel in allowed:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = {getattr(node, "id", None), getattr(node, "attr", None)}
            if isinstance(node, ast.ImportFrom):
                names |= {a.name for a in node.names}
            if names & {"MED_STOP_ORDER_ID_MARKER", "COMPLICATION_HOLD_ORDER_ID_MARKER"}:
                offenders.append(f"{rel}:{node.lineno}")
    assert not offenders, "the stop id markers belong to modules/order/stop_marker.py: " + ", ".join(offenders)
