"""The contributor docs state the public API rule the boundary ratchet enforces.

Design section 3.3 of ``docs/superpowers/specs/2026-11-28-modular-hooks-design.md``:
a module's public API is the non-underscore names of its non-underscore
submodules, listed in the README ``## Public API``; ``__init__.py`` may
re-export a subset but mass re-export is not required; external code uses
``clinosim.api``. The older rule ("public API = what ``__init__.py`` exports via
``__all__``, never leave it empty") must not reappear in the guides.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]

_GUIDES = (
    "AGENTS.md",
    "docs/CONTRIBUTING-modules.md",
    "docs/CONTRIBUTING-modules.ja.md",
    "docs/design-guides/implementation-rules.md",
    "docs/design-guides/implementation-rules.ja.md",
)

# Whitespace-normalised phrases of the old rule.
_OLD_RULE = (
    "re-export the public API via `__all__`",
    "Public API = only what a module's `__init__.py` exports",
    "public API = `__init__.py` exports",
    "Do not leave a new module's `__init__.py` empty",
    "re-export the public surface from `__init__.py` via `__all__`",
    "public API を __all__ で re-export",
    "Public API = module `__init__.py` で export したものだけ",
    "`__init__.py` を空のままにせず",
    "`__init__.py` に public surface を `__all__` で re-export",
)

# Each guide that states the rule names the README section and the external surface.
_RULE_MARKERS = (
    "docs/CONTRIBUTING-modules.md",
    "docs/CONTRIBUTING-modules.ja.md",
    "docs/design-guides/implementation-rules.md",
    "docs/design-guides/implementation-rules.ja.md",
)


def _text(rel: str) -> str:
    return re.sub(r"\s+", " ", (_ROOT / rel).read_text(encoding="utf-8"))


@pytest.mark.parametrize("rel", _GUIDES)
def test_old_public_api_rule_is_gone(rel: str) -> None:
    text = _text(rel)
    found = [p for p in _OLD_RULE if re.sub(r"\s+", " ", p) in text]
    assert not found, f"{rel} still states the old public API rule: {found}"


@pytest.mark.parametrize("rel", _RULE_MARKERS)
def test_new_public_api_rule_is_stated(rel: str) -> None:
    text = _text(rel)
    assert "## Public API" in text, f"{rel} must say the public API is listed under `## Public API`"
    assert "`clinosim.api`" in text, f"{rel} must say external code uses `clinosim.api`"
    assert "`__init__.py`" in text
