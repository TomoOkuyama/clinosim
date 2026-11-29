"""List the module-to-module import edges of ``clinosim/modules`` (Issue #4010).

The edges are what the ``## Dependencies`` section of a module README must declare
(``tests/unit/docs/test_module_dependencies_declared.py``) and what the generated tables of
``MODULES.md`` and ``docs/architecture/module-dependency-graph.md`` list. The import walk is the one of
the boundary ratchet (``tests/unit/module_boundaries.py``): every import statement of every Python file
of ``clinosim/modules/<m>/``, relative imports resolved to absolute names, one edge per
``<importing module> -> <imported module>``. ``modules/_shared`` (foundation, L0) and a module's own
package are not edges. Each edge carries its kind:

* ``eager`` — at least one import statement of the pair runs at import time (module level, not under ``TYPE_CHECKING``);
* ``lazy`` — every import of the pair is inside a function or class body;
* ``typing`` — every import of the pair is under ``if TYPE_CHECKING:``.

Print the edges (``--other`` also lists the imports of ``clinosim.simulator``, ``audit``, ``eval``,
``output``-independent country packages and the rest of the foundation)::

    python -m tests.unit.module_edges
    python -m tests.unit.module_edges --json
    python -m tests.unit.module_edges --tree       # the block of MODULES.md "Dependency tree"
    python -m tests.unit.module_edges --markdown   # the table of docs/architecture/module-dependency-graph.md

The two documents are regenerated with ``--tree`` and ``--markdown`` when a module gains or loses an
import of another module; the guard of the READMEs is ``tests/unit/docs/test_module_dependencies_declared.py``.
"""

from __future__ import annotations

import argparse
import ast
import json
from collections import defaultdict
from pathlib import Path

from tests.unit.module_boundaries import ROOT, _imports, is_foundation, package_of
from tests.unit.ratchet_baseline import walk_qualified

MODULES_DIR = ROOT / "modules"
KIND_ORDER = {"eager": 0, "lazy": 1, "typing": 2}


def module_names() -> list[str]:
    """Names of the packages under ``clinosim/modules/`` (``_shared`` and other private entries excluded)."""
    return sorted(
        p.name
        for p in MODULES_DIR.iterdir()
        if p.is_dir() and not p.name.startswith(("_", ".")) and (p / "__init__.py").is_file()
    )


def _type_checking_lines(tree: ast.AST) -> set[int]:
    """Line numbers of every statement nested in an ``if TYPE_CHECKING:`` block."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            test = node.test
            name = test.id if isinstance(test, ast.Name) else test.attr if isinstance(test, ast.Attribute) else ""
            if name == "TYPE_CHECKING":
                for stmt in node.body:
                    lines.update(range(stmt.lineno, (stmt.end_lineno or stmt.lineno) + 1))
    return lines


def import_edges(other: bool = False) -> dict[tuple[str, str], dict[str, set[str]]]:
    """``{(importing module, imported package): {kind: {imported names}}}``.

    The imported package is ``package_of`` of the import target (``modules/<b>`` -> ``<b>``); with
    ``other`` the non-module targets (``simulator``, ``audit``, ``codes``, ...) are listed too, under
    their package name. ``names`` are the imported submodules or names (``engine``, ``Foo``)."""
    edges: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for path in sorted(MODULES_DIR.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        owner = package_of(tuple(rel[: -len(".py")].split("/")))
        if not owner.startswith("modules/") or owner == "modules/_shared":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        typing_lines = _type_checking_lines(tree)
        for node, qual in walk_qualified(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            # the boundary walk of this one statement (it resolves relative imports and submodule names)
            for _qual, target, name, _text in _imports(ast.Module(body=[node], type_ignores=[]), rel, ROOT):
                pkg = package_of(target)
                if pkg == owner:
                    continue
                if pkg.startswith("modules/"):
                    pkg = pkg.split("/", 1)[1]
                    if pkg == "_shared":
                        continue
                elif not other or pkg in ("modules", ""):
                    continue
                kind = "typing" if node.lineno in typing_lines else "eager" if qual == "<module>" else "lazy"
                imported = name or (target[-1] if len(target) > 2 else "")
                edges[(owner.split("/", 1)[1], pkg)][kind].add(imported)
    return edges


def edge_kinds(edges: dict[tuple[str, str], dict[str, set[str]]]) -> dict[tuple[str, str], str]:
    """The strongest kind of each edge (``eager`` over ``lazy`` over ``typing``)."""
    return {e: min(kinds, key=KIND_ORDER.__getitem__) for e, kinds in edges.items()}


# top-level foundation (L0) packages of ``tests/unit/module_boundaries.py::FOUNDATION``, by name
L0 = frozenset(
    "datafiles determinism seeding age_bands timeutil reference_data log countries country_profile "
    "codes locale types".split()
)


def _by_module(edges: dict[tuple[str, str], dict[str, set[str]]]) -> dict[str, dict[str, list[str]]]:
    """``{module: {"eager": [...], "lazy": [...], "L0": [...], "other": [...]}}`` of the edges (``other=True`` list)."""
    mods = set(module_names())
    out: dict[str, dict[str, list[str]]] = {m: {"eager": [], "lazy": [], "L0": [], "other": []} for m in sorted(mods)}
    kinds = edge_kinds(edges)
    for (a, b), kind in sorted(kinds.items()):
        if b in mods:
            out[a]["eager" if kind == "eager" else "lazy"].append(b)
        else:
            out[a]["L0" if b in L0 else "other"].append(b)
    return out


def foundation_edges() -> dict[str, set[str]]:
    """``{foundation package: foundation / other packages it imports}`` (the L0 files of the boundary ratchet).

    ``countries`` stands for ``countries/__init__.py`` (the country-code predicates); ``countries/<cc>`` are L4."""
    out: dict[str, set[str]] = {}
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if not is_foundation(rel):
            continue
        parts = tuple(rel[: -len(".py")].split("/"))
        own = package_of(parts)
        for _qual, target, _name, _text in _imports(ast.parse(path.read_text(encoding="utf-8")), rel, ROOT):
            pkg = package_of(target)
            if pkg != own and pkg != "modules/_shared":
                out.setdefault(own, set()).add(pkg)
    return out


def tree() -> str:
    """The dependency tree of ``MODULES.md``: per module, the modules (eager, then lazy), L0 and other packages."""
    rows = _by_module(import_edges(other=True))
    width = max(map(len, rows)) + 1
    lines = []
    for m, r in rows.items():
        parts = []
        if r["eager"]:
            parts.append("modules: " + ", ".join(r["eager"]))
        if r["lazy"]:
            parts.append("lazy: " + ", ".join(r["lazy"]))
        head = f"{m + '/':<{width + 1}}"
        lines.append(f"{head}└── " + ("; ".join(parts) if parts else "(no other module)"))
        extra = [f"L0: {', '.join(r['L0'])}"] if r["L0"] else []
        if r["other"]:
            extra.append(f"also: {', '.join(r['other'])}")
        if extra:
            lines.append(f"{'':<{width + 1}}    {'; '.join(extra)}")
    lines.append("")
    lines.append("foundation packages (the L0 files of the boundary ratchet):")
    for pkg, deps in sorted(foundation_edges().items()):
        lines.append(f"{pkg + '/':<{width + 1}}└── {', '.join(sorted(deps))}")
    return "\n".join(lines)


def markdown() -> str:
    """A table of the module-to-module edges: eager imports, lazy (in-function) imports, and the count."""
    rows = _by_module(import_edges())
    out = ["| Module | Imports (module level) | Imports (in a function) |", "|---|---|---|"]
    for m, r in rows.items():
        eager = ", ".join(f"`{x}`" for x in r["eager"]) or "—"
        lazy = ", ".join(f"`{x}`" for x in r["lazy"]) or "—"
        out.append(f"| `{m}` | {eager} | {lazy} |")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--other", action="store_true", help="also list imports of non-module packages")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--tree", action="store_true", help="print the MODULES.md dependency tree")
    ap.add_argument("--markdown", action="store_true", help="print the module-dependency-graph.md table")
    args = ap.parse_args()
    if args.tree or args.markdown:
        print(tree() if args.tree else markdown())
        return
    edges = import_edges(args.other)
    kinds = edge_kinds(edges)
    if args.json:
        print(
            json.dumps(
                {f"{a} -> {b}": {k: sorted(v) for k, v in d.items()} for (a, b), d in sorted(edges.items())}, indent=1
            )
        )
        return
    for (a, b), kind in sorted(kinds.items()):
        print(f"{a} -> {b}\t{kind}\t{', '.join(sorted(n for ns in edges[(a, b)].values() for n in ns if n))}")
    count = {k: sum(1 for v in kinds.values() if v == k) for k in KIND_ORDER}
    print(f"# {len(kinds)} edges: {count}", Path(__file__).name)


if __name__ == "__main__":
    main()
