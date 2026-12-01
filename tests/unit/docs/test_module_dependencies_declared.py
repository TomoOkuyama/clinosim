"""A module README declares every module its code imports (Issue #4010).

The ``## Dependencies`` section of ``clinosim/modules/<m>/README.md`` and ``README.ja.md`` is the
contract that tells a contributor which other modules ``<m>`` may use (design section 3.1: a domain
module imports L0 and the public names of the modules declared there). This guard walks the imports of
every file of every module (``tests/unit/module_edges.py``, the AST walk of the boundary ratchet,
eager and lazy imports alike) and fails when a module imports another module that its section does not
name. A module is named by a backticked token whose leading dotted / slash-separated segments are
``clinosim.modules.<name>`` or ``<name>`` (``clinosim.modules.order.engine``, ``order``); a name only
inside prose, or in a token such as ``clinosim.types.order``, does not count. ``modules/_shared`` and
the foundation packages (``codes``, ``locale``, ``types``, ...) are L0 and need no declaration.

There is no allow-list: every edge is declared. Add the new module to the section when you add an
import, and list the imported names with it. The READMEs are read with their pending fragments
(``docs/design-guides/pending-rows/``, Issue #4357), so a line added as a fragment counts.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.docs.spec_documents import read_document
from tests.unit.module_edges import edge_kinds, import_edges, module_names

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_MODULES = _ROOT / "clinosim" / "modules"
# ``## Dependencies``, ``## 5. Dependencies``, ``## 依存``, ``## 5. 依存``, ``## 依存関係``
_HEADING = re.compile(r"^##\s+(?:\d+\.\s*)?(?:Dependencies|依存)", re.MULTILINE)
_TOKEN = re.compile(r"`([^`\n]+)`")
_FILES = ("README.md", "README.ja.md")
# a bullet that says a module is NOT used (``No dependency on ...``, ``Not depended on``, ``には依存しない``)
_NEGATIVE = re.compile(
    r"No dependency|No other|No import|Not depended|には依存しない|は import しない|依存なし|依存されない"
)


def _section(text: str) -> str | None:
    """The text from the Dependencies heading to the next ``## `` heading, or None when there is none."""
    m = _HEADING.search(text)
    if m is None:
        return None
    nxt = re.compile(r"^## ", re.MULTILINE).search(text, m.end())
    return text[m.start() : nxt.start() if nxt else len(text)]


def _declared(section: str, modules: set[str]) -> set[str]:
    """The module names a Dependencies section names in backticks."""
    declared: set[str] = set()
    for item in re.split(r"\n(?=- |\S)", section):
        if _NEGATIVE.search(item.split("\n", 1)[0]):
            continue
        declared |= _declared_in_item(item, modules)
    return declared


def _declared_in_item(item: str, modules: set[str]) -> set[str]:
    declared: set[str] = set()
    for token in _TOKEN.findall(item):
        parts = [p for p in re.split(r"[./\s(,]+", token.replace("/", ".").strip()) if p]
        if parts[:2] == ["clinosim", "modules"]:
            parts = parts[2:]
        elif parts[:1] == ["clinosim"]:
            continue
        if parts and parts[0] in modules:
            declared.add(parts[0])
    return declared


def _missing() -> dict[str, dict[str, list[str]]]:
    """``{file: {module: [imported modules the section does not name]}}``."""
    modules = set(module_names())
    kinds = edge_kinds(import_edges())
    imports: dict[str, set[str]] = {}
    for (a, b), _kind in kinds.items():
        if b in modules:
            imports.setdefault(a, set()).add(b)
    out: dict[str, dict[str, list[str]]] = {}
    for module in sorted(modules):
        for name in _FILES:
            text = read_document(_MODULES / module / name)
            section = _section(text)
            if section is None:
                gap = sorted(imports.get(module, set())) or ["(no Dependencies section)"]
            else:
                gap = sorted(imports.get(module, set()) - _declared(section, modules))
            if gap:
                out.setdefault(name, {})[module] = gap
    return out


def test_every_imported_module_is_declared() -> None:
    missing = _missing()
    lines = [f"{f}: {m} does not declare {', '.join(g)}" for f, mods in missing.items() for m, g in mods.items()]
    assert not lines, (
        f"{len(lines)} README Dependencies section(s) miss an imported module "
        "(list the edges with `python -m tests.unit.module_edges`):\n" + "\n".join(lines)
    )


def test_every_module_has_a_dependencies_section() -> None:
    """A module that imports nothing still says so (and the ``newborn`` gap of #4010 stays closed)."""
    absent = [
        f"{m}/{name}" for m in module_names() for name in _FILES if _section(read_document(_MODULES / m / name)) is None
    ]
    assert not absent, f"no Dependencies section in: {absent}"


def test_negative_statements_do_not_declare() -> None:
    """``No dependency on `clinosim.modules.x``` is not a declaration of ``x``; a plain bullet is."""
    modules = {"order", "population"}
    section = (
        "## Dependencies\n\n- `clinosim.modules.order` — `parse_dose_string`.\n"
        "- No dependency on `clinosim.modules.population`.\n- **Not depended on**: `clinosim.modules.population`.\n"
        "- 他の `clinosim.modules.population` には依存しない。\n- `clinosim.types.population` — `PersonRecord`.\n"
    )
    assert _declared(section, modules) == {"order"}
    assert _declared("- `clinosim/modules/population/` — x\n- `population.engine` — y\n", modules) == {"population"}
