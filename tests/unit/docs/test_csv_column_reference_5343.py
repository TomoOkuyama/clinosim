"""Issue #5343: the CSV column reference of the output-formats page names exactly the columns
the CSV adapter writes, in both languages."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_ADAPTER = _ROOT / "clinosim" / "modules" / "output" / "csv_adapter.py"
_PAGES = ("docs/reference/output-formats.md", "docs/reference/output-formats.ja.md")
# Row lists that are filled through another name in the adapter.
_ALIASES = {"base": "microbiology_rows", "rows": "fh_rows"}


def _written_columns() -> dict[str, list[str]]:
    """File name -> the columns of its rows, read from the adapter's source."""
    tree = ast.parse(_ADAPTER.read_text(encoding="utf-8"))
    keys: dict[str, list[str]] = {}
    files: dict[str, str] = {}

    def add(target: str, node: ast.Dict) -> None:
        cols = keys.setdefault(_ALIASES.get(target, target), [])
        for key in node.keys:
            if isinstance(key, ast.Constant) and key.value not in cols:
                cols.append(str(key.value))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append":
            owner = node.func.value
            if isinstance(owner, ast.Name) and node.args and isinstance(node.args[0], ast.Dict):
                add(owner.id, node.args[0])
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in _ALIASES:
                add(target.id, node.value)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_write_csv":
            path, rows = node.args
            name = next(
                a.value
                for a in ast.walk(path)
                if isinstance(a, ast.Constant) and str(a.value).endswith(".csv") and not str(a.value).startswith("_")
            )
            assert isinstance(rows, ast.Name)
            files[str(name)] = rows.id
    return {name: keys[rows] for name, rows in files.items()}


def _documented_columns(page: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in (_ROOT / page).read_text(encoding="utf-8").splitlines():
        heading = re.match(r"\*\*`([a-z_]+\.csv)`\*\*", line)
        if heading:
            current = out.setdefault(heading.group(1), [])
        elif current is not None and (cell := re.match(r"\| `([a-z0-9_]+)` \|", line)):
            current.append(cell.group(1))
        elif line.startswith("#"):
            current = None
    return out


@pytest.mark.parametrize("page", _PAGES)
def test_the_page_names_the_columns_the_adapter_writes(page: str) -> None:
    written = _written_columns()
    assert len(written) == 18
    assert _documented_columns(page) == written
