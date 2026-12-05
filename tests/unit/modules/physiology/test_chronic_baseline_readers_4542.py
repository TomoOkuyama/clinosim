"""Readers of the axes with a chronic baseline and their classes (Issues #4542, #4543).

Every read of an axis listed in ``CHRONIC_BASELINE_AXES`` in ``clinosim/`` is in
the table "Axes with a chronic baseline" of ``clinosim/modules/physiology/SPEC.md``
with its class; the table lists no reader the code does not have.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from clinosim.modules.clinical_course.complication_risk_conditions import STATE_ALIASES
from clinosim.modules.physiology.engine import CHRONIC_BASELINE_AXES

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
_SPEC = _ROOT / "clinosim" / "modules" / "physiology" / "SPEC.md"
_ALIASES = "clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES"
# An acute decision reads the drop below the baseline; no reader does yet, so an
# acute decision on the level is listed as ``acute_pending`` (a follow-up).
_ALLOWED_READS = {
    "chronic": {"level"},
    "coupling": {"level"},
    "state": {"level"},
    "acute_pending": {"level"},
}


def _spec_rows() -> dict[tuple[str, str, str], str]:
    text = _SPEC.read_text(encoding="utf-8")
    section = text.split("### Axes with a chronic baseline", 1)[1].split("\n### ", 1)[0]
    rows: dict[tuple[str, str, str], str] = {}
    for m in re.finditer(r"^\| `([^`]+::[^`]+)` \| (\w+) \| (\w+) \| (\w+) \|", section, re.M):
        rows[(m.group(1), m.group(2), m.group(3))] = m.group(4)
    return rows


def _code_readers() -> set[tuple[str, str, str]]:
    found: set[tuple[str, str, str]] = set()
    for path in sorted((_ROOT / "clinosim").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(_ROOT).as_posix()
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if (
                    isinstance(node, ast.Attribute)
                    and node.attr in CHRONIC_BASELINE_AXES
                    and isinstance(node.ctx, ast.Load)
                ):
                    found.add((f"{rel}::{fn.name}", node.attr, "level"))
    for var, _op, _value in STATE_ALIASES.values():
        if var in CHRONIC_BASELINE_AXES:
            found.add((_ALIASES, var, "level"))
    return found


def test_every_reader_is_classified_in_the_spec() -> None:
    rows, code = _spec_rows(), _code_readers()
    assert code - set(rows) == set(), "unlisted readers: add them to the physiology SPEC table"
    assert set(rows) - code == set(), "SPEC rows with no such reader in the code"


def test_each_class_reads_what_it_is_allowed_to() -> None:
    for (reader, axis, reads), cls in _spec_rows().items():
        assert reads in _ALLOWED_READS[cls], (reader, axis, reads, cls)


def test_every_axis_with_a_baseline_has_readers_listed() -> None:
    axes = {axis for (_reader, axis, _reads) in _spec_rows()}
    assert axes == set(CHRONIC_BASELINE_AXES)
