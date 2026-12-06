"""Counter and baseline for the loose-field ratchet (Issue #4481, design section 6.2 / 6.5).

Used by ``tests/unit/repo/test_loose_fields.py``. Reads every Python file under
``clinosim/`` with the AST and counts one rule:

* ``loose_field`` -- an annotated field of a Pydantic model (a class deriving
  transitively from ``BaseModel`` / ``RootModel``, the class walk of
  ``tests/unit/docs/test_configuration_spec_guards.py::_pydantic_model_names``) whose
  annotation contains ``Any``, ``object`` or a bare ``dict`` / ``list`` (also
  ``typing.Dict`` / ``typing.List``) -- that is, a container or value whose
  content the model does not type. ``dict[str, int]`` and ``list[Foo]`` are typed;
  ``dict[str, Any]`` is loose through its ``Any``. A string (forward-reference)
  annotation is parsed; ``Literal[...]`` arguments and ``Annotated`` metadata are
  not annotations. A ``ClassVar`` is not a field. One finding per field.
  The ``planned`` field (``clinosim.datafiles.PLANNED_KEY``) is not counted: it
  holds authored-but-unmodelled keys that no generator reads (design section 6.4),
  so it is open on purpose.

The content key is ``loose_field::<qualified class name>::<field name>`` (the
qualified name is the enclosing class chain without the module path), so a moved
model keeps its key. The committed baseline is ``loose_fields_baseline.json`` in
the rename-aware format of ``tests/unit/ratchet_baseline.py``: the total (the
only thing compared) and informational content-keyed entries. The test fails
only when the total exceeds the stored total; a decrease passes without editing
the baseline. Print the current total, or lower the stored one (never inside a
feature change), with::

    python -m tests.unit.loose_fields
    python -m tests.unit.loose_fields --write
"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import clinosim
from clinosim.datafiles import PLANNED_KEY
from tests.unit.docs.test_configuration_spec_guards import _pydantic_model_names
from tests.unit.ratchet_baseline import Ratchet, Scan, content_key, walk_qualified

ROOT = Path(clinosim.__file__).parent
BASELINE = Path(__file__).with_name("loose_fields_baseline.json")
REGENERATE = "python -m tests.unit.loose_fields --write"

KINDS = ("loose_field",)
RULES = {"loose_field": "A Pydantic model field is typed with Any, object or a bare dict / list"}

LOOSE_NAMES = frozenset({"Any", "object", "dict", "list", "Dict", "List"})


def is_loose(annotation: ast.expr | None) -> bool:
    """Whether ``annotation`` contains ``Any``, ``object`` or a bare ``dict`` / ``list``."""
    if annotation is None:
        return False
    if isinstance(annotation, ast.Constant):
        if not isinstance(annotation.value, str):
            return False
        try:
            return is_loose(ast.parse(annotation.value.strip(), mode="eval").body)
        except SyntaxError:
            return False
    if isinstance(annotation, ast.Name):
        return annotation.id in LOOSE_NAMES
    if isinstance(annotation, ast.Attribute):  # typing.Any, t.Dict
        return annotation.attr in LOOSE_NAMES
    if isinstance(annotation, ast.Subscript):
        head = annotation.value
        name = head.id if isinstance(head, ast.Name) else head.attr if isinstance(head, ast.Attribute) else ""
        if name == "Literal":
            return False
        args = annotation.slice
        items = list(args.elts) if isinstance(args, ast.Tuple) else [args]
        if name == "Annotated":
            items = items[:1]
        # the subscripted head (``dict`` in ``dict[str, int]``) is typed by its arguments, not bare
        return any(is_loose(a) for a in items) or (name not in LOOSE_NAMES and is_loose(head))
    if isinstance(annotation, ast.BinOp):  # X | Y
        return is_loose(annotation.left) or is_loose(annotation.right)
    if isinstance(annotation, (ast.Tuple, ast.List)):
        return any(is_loose(e) for e in annotation.elts)
    return False


def _is_class_var(annotation: ast.expr) -> bool:
    head = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    return (isinstance(head, ast.Name) and head.id == "ClassVar") or (
        isinstance(head, ast.Attribute) and head.attr == "ClassVar"
    )


Finding = tuple[str, str, str]  # (rule, qualified class name, field name)


def findings(tree: ast.AST, models: set[str]) -> Iterator[Finding]:
    """``(rule, qualified class name, field name)`` of every loose field of a model class in ``tree``."""
    for node, qual in walk_qualified(tree):
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        # a field is an annotated name directly in a class body; ``qual`` ends in the class name
        # (an annotated local of a method has the method name last, which is not a model)
        cls = qual.rsplit(".", 1)[-1]
        if cls not in models or _is_class_var(node.annotation) or not is_loose(node.annotation):
            continue
        if node.target.id == PLANNED_KEY:
            continue
        yield "loose_field", qual, node.target.id


def scan(root: Path) -> Scan:
    """Per rule, the count of each content key under ``root`` (a ``clinosim`` package directory)."""
    out: Scan = {k: Counter() for k in KINDS}
    trees = {p: ast.parse(p.read_text(encoding="utf-8")) for p in sorted(root.rglob("*.py"))}
    models = _pydantic_model_names(trees)
    for tree in trees.values():
        for kind, qual, name in findings(tree, models):
            out[kind][content_key(kind, qual, name)] += 1
    return out


@cache
def current_scan() -> Scan:
    return scan(ROOT)


def holders(root: Path = ROOT, top: int = 10) -> str:
    """The ``top`` files with most loose fields, as text (a report, not baselined)."""
    per_file: Counter[str] = Counter()
    trees = {p: ast.parse(p.read_text(encoding="utf-8")) for p in sorted(root.rglob("*.py"))}
    models = _pydantic_model_names(trees)
    for path, tree in trees.items():
        per_file[path.relative_to(root).as_posix()] = sum(1 for _ in findings(tree, models))
    return "\n".join(f"  {n:4d}  {f}" for f, n in per_file.most_common(top) if n)


RATCHET = Ratchet(kinds=KINDS, baseline=BASELINE, regenerate=REGENERATE)
totals = RATCHET.totals
baseline_from = RATCHET.baseline_from
load_baseline = RATCHET.load_baseline
compare = RATCHET.compare
lowered_baseline = RATCHET.lowered_baseline


def main(argv: list[str] | None = None) -> int:
    return RATCHET.main(argv, current_scan, __doc__.splitlines()[0], report=lambda n: holders(ROOT, n))


if __name__ == "__main__":
    raise SystemExit(main())
