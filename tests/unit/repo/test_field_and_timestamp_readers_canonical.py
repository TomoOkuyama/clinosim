"""Dict-or-attribute reads and ISO timestamp parsing go through the shared
helpers, not local copies.

``clinosim.modules._shared.get_attr_or_key`` is the one dict-or-attribute
reader and ``clinosim.timeutil.parse_iso_datetime`` / ``parse_iso_date`` are
the ISO readers. This ratchet fails when an inline
``X.get(k) if isinstance(X, dict) else getattr(X, k)`` expression or a local
helper named like the retired copies reappears.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import clinosim

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent
# ``X.get(k) if isinstance(X, dict) else getattr(..)``, its ``else lambda ..`` form, and the reversed layout.
_INLINE = re.compile(
    r"isinstance\(\w+, (dict|Mapping)\)\s+else\s+(getattr\(|lambda\b)"
    r"|getattr\([^()\n]*\)[ \t]+if[ \t]+not[ \t]+isinstance\(\w+, (dict|Mapping)\)"  # the reversed layout
)
_RETIRED_NAMES = {"_get", "_parse_dt", "_as_datetime", "_parse_iso_date", "_parse_date"}

# Paths relative to clinosim/ -> reason. Keep empty unless a site cannot use the helper.
_INLINE_ALLOWLIST: dict[str, str] = {
    "modules/_shared.py": "canonical definition of get_attr_or_key",
}
_NAME_ALLOWLIST: dict[tuple[str, str], str] = {}


def _py_files() -> list[Path]:
    return sorted(p for p in _ROOT.rglob("*.py") if "__pycache__" not in p.parts)


def test_no_inline_dict_or_getattr_reads() -> None:
    offenders = []
    for path in _py_files():
        rel = path.relative_to(_ROOT).as_posix()
        if rel in _INLINE_ALLOWLIST:
            continue
        text = path.read_text(encoding="utf-8")
        for m in _INLINE.finditer(text):  # also matches the multi-line layout
            offenders.append(f"{rel}:{text.count(chr(10), 0, m.start()) + 1}")
    assert not offenders, "use clinosim.modules._shared.get_attr_or_key instead:\n" + "\n".join(offenders)


def test_no_local_copies_of_retired_helpers() -> None:
    offenders = []
    for path in _py_files():
        rel = path.relative_to(_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name in _RETIRED_NAMES
                and (rel, node.name) not in _NAME_ALLOWLIST
            ):
                offenders.append(f"{rel}:{node.lineno} {node.name}")
    assert not offenders, (
        "use get_attr_or_key / parse_iso_datetime / parse_iso_date instead of local helpers:\n" + "\n".join(offenders)
    )
