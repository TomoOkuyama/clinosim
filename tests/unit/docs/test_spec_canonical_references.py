"""Canonical references in the binding specs name a file and a symbol that exist.

The area specifications point each rule at the code that owns it, written
``path/to/file.py::symbol`` (``symbol`` is a function, a class, a module-level
name, or ``Class.member``) or ``path/to/file.py`` followed by backticked symbols
in parentheses (``file.py`` (`Foo`, `bar`)). A helper that moves to another
module or is renamed leaves such a reference pointing at nothing, and a
contributor following it finds no rule owner. :mod:`tests.unit.docs.test_doc_path_references`
checks that the file exists; this guard checks that the symbol is defined in it.

The path is read as written, then under ``clinosim/`` (the specs drop that
prefix in most tables). A shortened path (``renderers/_composers.py``) or a bare file
name (``discharge_rx.py``) is matched against the end of every path under ``clinosim/``,
``tests/`` and ``scripts/``; when several files match, the symbol must be defined in at
least one of them. A symbol
counts as defined when the file binds it at module level (``def``, ``class``,
an assignment, an import) or, for ``Class.member``, in the body of the class.

Not checked, because the form cannot be read reliably: a symbol whose reference is an
expression (``build_discharge_rx(complication_effects=)``, ``a / b``), a symbol list that
follows a file name outside parentheses and not after a ``::`` reference, and a prose
mention of a name without its file. A reference with a line number (``config.py:101``)
goes stale at the next edit, so :func:`test_no_reference_carries_a_line_number` rejects it.
"""

from __future__ import annotations

import ast
import re
from functools import cache
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_GUIDES = _ROOT / "docs" / "design-guides"

_DOCS = sorted(
    [
        *_GUIDES.glob("*-spec.md"),
        _GUIDES / "data-model-and-completeness-conventions.md",
        _GUIDES / "code-display-authoritative-sync.md",
    ]
)

_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
# ``Class.member`` -- but not a file name (``plan.py``, ``rules.yaml``).
_DOTTED = rf"{_IDENT}(?:\.(?!(?:py|md|ya?ml|json|ndjson|csv|txt)\b){_IDENT})?"
_PATH = r"[A-Za-z0-9_./\-]+\.py"
# ``path.py::Symbol`` / ``path.py::Class.member`` (the closing backtick or any non-name character ends it).
_DOUBLE_COLON = re.compile(rf"(?<![\w/.\-])({_PATH})::({_DOTTED})")
# ``path.py`` (`A`, `B.c`) -- the backticked symbols in the parenthesis that follows the file name.
_PAREN_LIST = re.compile(rf"(?<![\w/.\-])({_PATH})`? \((`[^)]*)\)")
# ``path.py::a`, `b`, `c`` -- plain backticked names after the first one, up to a `;`, a path or other text.
_TRAILING = re.compile(rf"(?:, `{_DOTTED}`)+")
_BACKTICKED = re.compile(rf"`({_DOTTED})`")


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


@cache
def _py_files() -> dict[str, list[Path]]:
    by_name: dict[str, list[Path]] = {}
    for top in ("clinosim", "tests", "scripts"):
        for p in (_ROOT / top).rglob("*.py"):
            by_name.setdefault(p.name, []).append(p)
    return by_name


def _resolve(written: str) -> list[Path]:
    """The files a written path can name: the exact path, else every file whose path ends with it."""
    for prefix in ("", "clinosim/"):
        p = _ROOT / (prefix + written)
        if p.is_file():
            return [p]
    suffix = "/" + written
    return [
        p
        for p in _py_files().get(Path(written).name, [])
        if p.relative_to(_ROOT).as_posix().endswith(suffix) or "/" not in written
    ]


def _target_names(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
    return out


def _bound_names(body: list[ast.stmt]) -> set[str]:
    """Names a statement list binds directly (descending into ``if`` / ``try`` / ``with`` blocks)."""
    names: set[str] = set()
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                names |= _target_names(t)
        elif isinstance(node, ast.AnnAssign | ast.AugAssign):
            names |= _target_names(node.target)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, ast.If | ast.With | ast.For | ast.While):
            names |= _bound_names(node.body) | _bound_names(getattr(node, "orelse", []))
        elif isinstance(node, ast.Try):
            names |= _bound_names(node.body) | _bound_names(node.orelse) | _bound_names(node.finalbody)
            for h in node.handlers:
                names |= _bound_names(h.body)
    return names


@cache
def _module(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _defines(path: Path, symbol: str) -> bool:
    tree = _module(path)
    head, _, member = symbol.partition(".")
    if head not in _bound_names(tree.body):
        return False
    if not member:
        return True
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == head:
            if member in _bound_names(node.body):
                return True
            # an attribute set in a method (``self.member = ...``) is a member too
            return any(
                isinstance(n, ast.Attribute) and n.attr == member and isinstance(n.ctx, ast.Store)
                for n in ast.walk(node)
            )
    return True  # ``head`` is an alias or an assigned name; its members cannot be checked statically


def _defined_anywhere(path: Path, symbol: str) -> bool:
    """``symbol`` is a name the file defines at any depth: a member, a method, a field, a nested function."""
    head = symbol.rpartition(".")[2]
    for n in ast.walk(_module(path)):
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and n.name == head:
            return True
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id == head:
            return True
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr == head:
            return True
    return False


def _references(text: str) -> list[tuple[int, str, str, bool]]:
    """(line, written path, symbol, exact) for every parseable canonical reference in ``text``.

    ``exact`` is True for ``file.py::symbol`` (the symbol is at module level or ``Class.member``) and
    False for a symbol listed in parentheses after a source file name (not a test file), which may
    also be a method or a field.
    """
    refs: list[tuple[int, str, str, bool]] = []
    for m in _DOUBLE_COLON.finditer(text):
        refs.append((_line_of(text, m.start()), m.group(1), m.group(2), True))
        trailing = _TRAILING.match(text, m.end() + 1) if text[m.end() : m.end() + 1] == "`" else None
        if trailing:
            for sym in _BACKTICKED.findall(trailing.group(0)):
                refs.append((_line_of(text, m.start()), m.group(1), sym, False))
    for m in _PAREN_LIST.finditer(text):
        if m.group(1).startswith("tests/"):
            continue  # the parenthesis after a test file describes what the test checks, not names it defines
        for sym in _BACKTICKED.findall(m.group(2)):
            refs.append((_line_of(text, m.start()), m.group(1), sym, False))
    return refs


def _all_references() -> list[tuple[str, int, str, str, bool]]:
    out = []
    for doc in _DOCS:
        for line, path, sym, exact in _references(doc.read_text(encoding="utf-8")):
            out.append((doc.name, line, path, sym, exact))
    return out


def test_the_reader_finds_the_references() -> None:
    """A broken regex must not turn the guard into a pass on zero references."""
    assert len(_DOCS) >= 10
    assert len(_all_references()) > 300


def test_canonical_references_name_an_existing_file_and_symbol() -> None:
    problems: list[str] = []
    for doc, line, written, symbol, exact in _all_references():
        paths = _resolve(written)
        if not paths:
            problems.append(f"{doc}:{line}: `{written}` names no file (symbol `{symbol}`)")
        elif not any((_defines if exact else _defined_anywhere)(p, symbol) for p in paths):
            problems.append(f"{doc}:{line}: `{symbol}` is not defined in `{written}`")
    assert not problems, "stale canonical references:\n" + "\n".join(sorted(set(problems)))


def test_no_reference_carries_a_line_number() -> None:
    """A canonical reference names a symbol, not a line (``file.py:101``)."""
    pattern = re.compile(rf"(?<![\w/.\-])({_PATH}):(\d+)")
    hits = [
        f"{doc.name}:{_line_of(text, m.start())}: {m.group(0)}"
        for doc in _DOCS
        for text in [doc.read_text(encoding="utf-8")]
        for m in pattern.finditer(text)
    ]
    message = "a canonical reference carries a line number, which goes stale; name the symbol:\n"
    assert not hits, message + "\n".join(hits)
