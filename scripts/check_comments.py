#!/usr/bin/env python3
"""One command for the comment standard: YAML headers and Python docstrings.

The rules are in ``docs/design-guides/documentation-and-code-quality-policy.md``
(section "Comment rules for YAML data files and Python code"). This script runs

* the YAML header check (``scripts/check_yaml_headers.py``): the seven labelled
  header lines on every YAML under ``clinosim/`` and ``datasets/*/spec.yaml``;
* the Python docstring check (below), with ``ast``, on every module under
  ``clinosim/`` and on the test modules:

  - every module has a docstring (an ``__init__.py`` that only re-exports needs none);
  - the first paragraph of a ``clinosim/`` module docstring carries no maintainer-internal
    label (issue numbers, decision ids, session labels, pull-request numbers);
  - every public function, method and class of ``clinosim/`` has a docstring. Exempt: names
    starting with ``_``, properties and their setters, ``typing.overload`` stubs, and
    functions of at most two statements (a trivial accessor or wrapper).
  - every test module has a docstring (one line stating its purpose).

Usage::

    python scripts/check_comments.py            # release check: every file conforms, nothing on an allow-list
    python scripts/check_comments.py --ratchet  # development check: only the allow-listed items may fail
    python scripts/check_comments.py --measure  # counts by package, for sizing the work
"""

from __future__ import annotations

import argparse
import ast
import collections
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY_ALLOWLIST = ROOT / "tests" / "unit" / "repo" / "python_docstring_allowlist.txt"

_spec = importlib.util.spec_from_file_location("check_yaml_headers", HERE / "check_yaml_headers.py")
assert _spec is not None and _spec.loader is not None
yaml_headers = importlib.util.module_from_spec(_spec)
sys.modules["check_yaml_headers"] = yaml_headers
_spec.loader.exec_module(yaml_headers)

# A maintainer-internal label in a docstring's first paragraph.
INTERNAL = re.compile(r"#\s?\d{2,}|\bIssues?\s+#?\d|\bAD-\d+|\b[Ss]ession\s*\d|\bs\d{2,3}\b|\bPR[ -]?#?\d+")
_EXEMPT_DECORATORS = ("property", "overload", ".setter", ".getter", ".deleter", "cached_property")


def python_files(root: Path = ROOT) -> list[Path]:
    return sorted([*(root / "clinosim").rglob("*.py"), *(root / "tests").rglob("test_*.py")])


def _is_reexport_only(tree: ast.Module) -> bool:
    return not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in tree.body)


def _public_defs(body: list[ast.stmt], prefix: str = "") -> list[tuple[str, ast.AST]]:
    out: list[tuple[str, ast.AST]] = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                continue
            decorators = [ast.unparse(d) for d in node.decorator_list]
            if any(d.endswith(_EXEMPT_DECORATORS) or d.startswith(_EXEMPT_DECORATORS) for d in decorators):
                continue
            if len(node.body) <= 2:
                continue
            out.append((prefix + node.name, node))
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            out.append((prefix + node.name, node))
            out.extend(_public_defs(node.body, prefix + node.name + "."))
    return out


def python_problems(path: Path) -> list[str]:
    """Problems of one Python file, each as ``<item>: <reason>`` where item is ``module`` or a qualified name."""
    rel = path.resolve().relative_to(ROOT).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    doc = ast.get_docstring(tree)
    is_test = rel.startswith("tests/")
    if not doc:
        if not (path.name == "__init__.py" and _is_reexport_only(tree)):
            found.append("module: no module docstring")
    elif not is_test:
        hit = INTERNAL.search(doc.split("\n\n")[0])
        if hit:
            found.append(f"module: first paragraph carries an internal label ({hit.group(0)!r})")
    if not is_test:
        for qual, node in _public_defs(tree.body):
            assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            if ast.get_docstring(node) is None:
                found.append(
                    f"{qual}: public {'class' if isinstance(node, ast.ClassDef) else 'function'} has no docstring"
                )
    return found


def python_items(files: list[Path]) -> dict[str, str]:
    """``<path>::<item>`` -> reason, for every failing item."""
    items: dict[str, str] = {}
    for p in files:
        rel = p.resolve().relative_to(ROOT).as_posix()
        for problem in python_problems(p):
            item, reason = problem.split(": ", 1)
            items[f"{rel}::{item}"] = reason
    return items


def read_py_allowlist() -> list[str]:
    lines = PY_ALLOWLIST.read_text(encoding="utf-8").splitlines() if PY_ALLOWLIST.exists() else []
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def _bucket(item: str) -> str:
    parts = item.split("::")[0].split("/")
    if parts[0] == "tests":
        return "tests"
    return "/".join(parts[1:3]) if len(parts) > 3 else parts[1]


def measure() -> None:
    items = python_items(python_files())
    kinds = collections.defaultdict(collections.Counter)
    for item, reason in items.items():
        kind = (
            "module docstring missing"
            if reason.startswith("no module")
            else (
                "internal label in first paragraph"
                if reason.startswith("first paragraph")
                else "public def without docstring"
            )
        )
        kinds[_bucket(item)][kind] += 1
    total = collections.Counter()
    for pkg in sorted(kinds):
        print(f"{pkg}: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds[pkg].items())))
        total.update(kinds[pkg])
    print("TOTAL: " + ", ".join(f"{k}={v}" for k, v in sorted(total.items())))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ratchet", action="store_true", help="allow-listed items may fail")
    ap.add_argument("--measure", action="store_true", help="print the Python counts by package")
    ns = ap.parse_args(argv)
    if ns.measure:
        measure()
        return 0
    flags = ["--ratchet"] if ns.ratchet else []
    status = yaml_headers.main(flags)
    items = python_items(python_files())
    allowed = set(read_py_allowlist()) if ns.ratchet else set()
    failing = {k: v for k, v in items.items() if k not in allowed}
    print(
        f"Python docstring check: {len(items)} failing items, {len(allowed)} allow-listed, "
        f"{len(failing)} outside the allow-list"
    )
    for k, v in sorted(failing.items())[:200]:
        print(f"  {k}: {v}")
    return 1 if (status or failing) else 0


if __name__ == "__main__":
    sys.exit(main())
