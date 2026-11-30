"""Both inpatient loops chart through the one MAR hold path (Issue #4135).

The inpatient day is simulated by two loops: ``daily_loop._run_daily_loop``
(the disease protocols) and ``unknown_condition._simulate_unknown_condition``
(the unknown-condition admission). A dose hold rule is added in one place,
``drug_safety.mar_holds.mar_hold_reason`` (asked by ``order.mar.generate_mar``)
or ``drug_safety.vital_holds.apply_vital_holds`` (the vital-sign holds, once
the day's vitals are known), so it reaches both loops only while both produce their MAR through
``generate_mar`` and then call ``apply_vital_holds``. This guard reads the
source with the AST and fails when either loop stops doing so, or when
``generate_mar`` stops asking ``mar_hold_reason`` (Issue #4206: the MAR
generator lives in ``order``, and the simulator defines none).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import clinosim

pytestmark = pytest.mark.unit

_SIMULATOR = Path(clinosim.__file__).resolve().parent / "simulator"
_ORDER = Path(clinosim.__file__).resolve().parent / "modules" / "order"


def _function(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(found) == 1, f"{path.name}: expected one {name}, found {len(found)}"
    return found[0]


def _called(fn: ast.FunctionDef) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


@pytest.mark.parametrize(
    ("module", "loop"),
    [("daily_loop.py", "_run_daily_loop"), ("unknown_condition.py", "_simulate_unknown_condition")],
)
def test_inpatient_loop_charts_through_generate_mar_and_vital_holds(module: str, loop: str) -> None:
    called = _called(_function(_SIMULATOR / module, loop))
    assert {"generate_mar", "apply_vital_holds"} <= called, f"{module}::{loop} calls {sorted(called)}"


@pytest.mark.parametrize("module", ["daily_loop.py", "unknown_condition.py"])
def test_inpatient_loop_takes_the_vital_holds_from_drug_safety(module: str) -> None:
    """The ``apply_vital_holds`` both loops call is ``drug_safety``'s (Issue #4207)."""
    tree = ast.parse((_SIMULATOR / module).read_text(encoding="utf-8"))
    sources = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and any(a.name == "apply_vital_holds" for a in node.names)
    }
    assert sources == {"clinosim.modules.drug_safety.vital_holds"}, f"{module} imports it from {sorted(sources)}"


def test_generate_mar_asks_mar_hold_reason() -> None:
    called = _called(_function(_ORDER / "mar.py", "generate_mar"))
    assert {"mar_hold_reason", "mar_hold_flags"} <= called


def test_the_simulator_defines_no_mar_generator() -> None:
    tree = ast.parse((_SIMULATOR / "medication_pipeline.py").read_text(encoding="utf-8"))
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert not {"_generate_mar", "generate_mar"} & defined
