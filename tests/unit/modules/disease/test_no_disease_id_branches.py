"""Core code does not branch on a disease id (Issues #4499, #4500, #4501).

Modular-hooks design section 8.1 scenario (c): after the disease-trait pull
requests, adding a disease needs data only. A behavior that depends on the
disease reads a trait of its protocol (``disease/traits.py``), a block of its
protocol YAML, or a module's reference YAML that lists disease ids — never a
comparison of a disease id with a string written in core code, nor a set of
disease ids written in Python.

The guard walks the simulator and the modules the trait issues changed with the
AST and fails on

- a comparison (``==``, ``!=``, ``in``, ``not in``) between an expression that
  names a disease id (a name, attribute or call containing ``disease_id``, or
  ``getattr(x, "disease_id", ...)`` / ``x.get("disease_id")``) and a string
  literal, a literal collection of strings, or a module-level name bound to one;
- a module-level literal collection whose strings include a shipped disease id.

``_ALLOWED`` lists what legitimately remains, keyed by the file and the literal
(or the name of the module-level collection), each with the reason.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from clinosim.modules.disease import known_disease_ids

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
_SCANNED = (
    "clinosim/simulator",
    "clinosim/modules/disease",
    "clinosim/modules/observation",
    "clinosim/modules/critical_care",
    "clinosim/modules/procedure",
    "clinosim/modules/population",
    "clinosim/modules/document",
    "clinosim/modules/imaging",
)

# (file, literal or module-level name) -> why it stays.
_ALLOWED: dict[tuple[str, str], str] = {
    ("clinosim/simulator/enumerate.py", "disease_id"): (
        "not a disease: skips a template YAML whose disease_id is the placeholder text 'disease_id'"
    ),
    ("clinosim/simulator/helpers.py", "bacterial_pneumonia"): (
        "the secondary disease of a mixed-condition stay prefers pneumonia among the protocols; a new disease "
        "needs no edit here (it is drawn like any other), and the preference is not one of the trait issues"
    ),
    ("clinosim/modules/imaging/engine.py", "SUPPORTED_IMAGING_DISEASES"): (
        "the diseases with imaging orders; impression_templates.yaml must name the same diseases (checked at "
        "load), so a new disease with imaging edits both (AGENTS.md); moving the set to data is not one of the "
        "trait issues (modular-hooks design section 3.2 lists it with them)"
    ),
}


def _names_disease_id(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return "disease_id" in node.id
    if isinstance(node, ast.Attribute):
        return "disease_id" in node.attr
    if isinstance(node, ast.Call):
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        if "disease_id" in name:
            return True
        keys = [a.value for a in node.args[:2] if isinstance(a, ast.Constant)]
        return name in ("getattr", "get") and "disease_id" in keys
    if isinstance(node, ast.BoolOp):
        return any(_names_disease_id(v) for v in node.values)
    return False


def _literal_strings(node: ast.AST | None, constants: dict[str, list[str]]) -> list[str] | None:
    """The strings of a string literal, of a literal collection of strings
    (``frozenset({...})`` included) or of a module-level name bound to one."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)) and node.elts:
        values = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return values if len(values) == len(node.elts) else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("frozenset", "set", "tuple"):
        return _literal_strings(node.args[0], constants) if node.args else None
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _module_constants(tree: ast.Module) -> dict[str, tuple[int, list[str]]]:
    found: dict[str, tuple[int, list[str]]] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            targets, value = stmt.targets, stmt.value
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets, value = [stmt.target], stmt.value
        else:
            continue
        strings = _literal_strings(value, {})
        for target in targets:
            if isinstance(target, ast.Name) and strings is not None:
                found[target.id] = (stmt.lineno, strings)
    return found


def _findings() -> list[tuple[str, int, str, str]]:
    """``(file, line, literal, code)`` of every disease-id branch and disease-id set."""
    diseases = set(known_disease_ids())
    out: list[tuple[str, int, str, str]] = []
    for scanned in _SCANNED:
        for path in sorted((_ROOT / scanned).rglob("*.py")):
            rel = path.relative_to(_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            module_constants = _module_constants(tree)
            constants = {name: strings for name, (_line, strings) in module_constants.items()}
            for name, (line, strings) in module_constants.items():
                if set(strings) & diseases:
                    out.append((rel, line, name, f"{name} = <{len(strings)} strings>"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Compare):
                    continue
                operands = [node.left, *node.comparators]
                if not any(_names_disease_id(o) for o in operands):
                    continue
                for operand in operands:
                    if isinstance(operand, ast.Name) and operand.id in constants:
                        out.append((rel, node.lineno, operand.id, ast.unparse(node)))
                        continue
                    for literal in _literal_strings(operand, constants) or []:
                        out.append((rel, node.lineno, literal, ast.unparse(node)))
    return out


def test_core_code_does_not_branch_on_a_disease_id() -> None:
    offenders = [f for f in _findings() if (f[0], f[2]) not in _ALLOWED]
    assert not offenders, (
        "a disease-id branch in core code: give the disease a trait (clinosim/modules/disease/traits.py) or "
        "put the data in its protocol / the module's reference YAML (Issues #4499-#4501):\n"
        + "\n".join(f"  {path}:{line}: {literal!r} in {code}" for path, line, literal, code in offenders)
    )


def test_every_allowed_branch_still_exists() -> None:
    """A stale allow-list entry is removed, so the list stays the list of what remains."""
    found = {(f[0], f[2]) for f in _findings()}
    assert set(_ALLOWED) <= found, sorted(set(_ALLOWED) - found)


def test_the_guard_finds_the_patterns_it_names(tmp_path: Path) -> None:
    source = (
        "SETS = frozenset({'sepsis', 'x'})\n"
        "def f(disease_id, h, stay):\n"
        "    a = disease_id == 'copd_exacerbation'\n"
        "    b = getattr(h, 'disease_id', '') == 'hip_fracture'\n"
        "    c = stay.disease_id in SETS\n"
        "    d = disease_id in ('a', 'b')\n"
        "    e = disease_id == other\n"
    )
    tree = ast.parse(source)
    constants = {n: s for n, (_l, s) in _module_constants(tree).items()}
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and any(_names_disease_id(o) for o in [node.left, *node.comparators]):
            for operand in [node.left, *node.comparators]:
                hits += _literal_strings(operand, constants) or []
    assert hits == ["copd_exacerbation", "hip_fracture", "sepsis", "x", "a", "b"]
    assert "sepsis" in _module_constants(tree)["SETS"][1]
