"""The list of decision points equals its specification, every owner exists, and a ``risk_factors`` list is
compiled only for a decision point that reads one (``docs/design-guides/decision-points-spec.md``, Issue #5361)."""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest

import clinosim
from clinosim.modules.clinical_course.decision_points import (
    CONDITIONS,
    DECISION_POINTS,
    OWN_TABLES,
    RISK_FACTORS,
    decision_point,
)

pytestmark = pytest.mark.unit

_PKG = Path(clinosim.__file__).parent
_ROOT = _PKG.parent
_SPECS = ("docs/design-guides/decision-points-spec.md", "docs/design-guides/decision-points-spec.ja.md")


def _rows(rel: str) -> list[list[str]]:
    text = (_ROOT / rel).read_text(encoding="utf-8")
    block = text.split("<!-- BEGIN DECISION POINTS -->", 1)[1].split("<!-- END DECISION POINTS -->", 1)[0]
    lines = [line for line in block.strip().splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines[2:]]


def test_names_are_unique_snake_case_and_reads_is_one_of_three() -> None:
    names = [point.name for point in DECISION_POINTS]
    assert len(names) == len(set(names))
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in names)
    assert {point.reads for point in DECISION_POINTS} <= {RISK_FACTORS, CONDITIONS, OWN_TABLES}
    assert decision_point("acute_incidence").reads == RISK_FACTORS


def test_every_owner_exists() -> None:
    for point in DECISION_POINTS:
        module_name, _, function = point.owner.partition(":")
        assert callable(getattr(importlib.import_module(module_name), function)), point.owner


def test_every_written_at_file_exists() -> None:
    for point in DECISION_POINTS:
        for part in point.written_at.split("; "):
            pattern = re.sub(r"<[a-z]+>", "*", part.split(": ")[0])
            assert list(_ROOT.glob(pattern)), f"{point.name}: no file matches {pattern}"


@pytest.mark.parametrize("rel", _SPECS)
def test_the_specification_lists_the_same_decision_points(rel: str) -> None:
    rows = _rows(rel)
    listed = [(row[0].strip("`"), row[2].strip("`"), row[4].strip("`"), row[5].strip("`")) for row in rows]
    assert listed == [(p.name, p.owner, p.written_at, p.reads) for p in DECISION_POINTS]


def test_the_english_specification_states_each_decision_point_as_the_list_does() -> None:
    assert [(row[1], row[3], row[6]) for row in _rows(_SPECS[0])] == [
        (p.decides, p.facts, p.normalization) for p in DECISION_POINTS
    ]


def _compile_calls() -> list[tuple[str, str]]:
    """(module, decision point) of every ``compile_risk_factors(...)`` call under ``clinosim/``."""
    found: list[tuple[str, str]] = []
    for path in sorted(_PKG.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        constants = {
            target.id: node.value.value
            for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
            for target in node.targets
            if isinstance(target, ast.Name) and isinstance(node.value.value, str)
        }
        module = "clinosim." + ".".join(path.relative_to(_PKG).with_suffix("").parts)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "compile_risk_factors"):
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant):
                found.append((module, str(first.value)))
            elif isinstance(first, ast.Name) and first.id in constants:
                found.append((module, constants[first.id]))
            else:
                found.append((module, f"<not a constant: {ast.unparse(first)}>"))
    return found


def test_a_list_is_compiled_only_for_a_registered_decision_point_that_reads_one() -> None:
    calls = _compile_calls()
    assert calls, "no decision point compiles a risk_factors list"
    for module, name in calls:
        assert decision_point(name).reads == RISK_FACTORS, f"{module} compiles a list for {name!r}"
    for point in DECISION_POINTS:
        if point.reads == RISK_FACTORS:
            owner_module = point.owner.partition(":")[0]
            assert (owner_module, point.name) in calls, f"{point.name}: {owner_module} compiles no list"
