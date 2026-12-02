"""Issue #4395: a JP protocol dose text carries no English interval token.

``q24h`` and ``q48h`` (renal-adjusted intervals of the Japanese entries) had no
``med_terms`` entry, so a Japanese dose read "1g 静注 q24h"; the clause
"monitor levels" of the JP vancomycin renal adjustment stayed English as well.
"""

from __future__ import annotations

import glob
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.locale.free_text import _load_med_terms, localize_dose_text
from tests.unit.modules.document.narrative.test_jp_no_english_words_3034 import _english_words

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_INTERVAL = re.compile(r"\bq\d+(?:-\d+)?h\b", re.IGNORECASE)
_TREES = (
    "clinosim/simulator/reference_data/**/*.yaml",
    "clinosim/modules/**/reference_data/**/*.yaml",
)


def _jp_protocol_dose_texts() -> set[str]:
    """Every ``dose`` and ``renal_adjustment`` text written under a ``japan`` key."""
    found: set[str] = set()

    def strings(node: Any) -> None:
        if isinstance(node, str):
            found.add(node)
        elif isinstance(node, dict):
            for value in node.values():
                strings(value)
        elif isinstance(node, list):
            for value in node:
                strings(value)

    def walk(node: Any, jp: bool) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if jp and key in ("dose", "renal_adjustment"):
                    strings(value)
                else:
                    walk(value, jp or key == "japan")
        elif isinstance(node, list):
            for value in node:
                walk(value, jp)

    paths: set[str] = set()
    for pattern in _TREES:
        paths.update(glob.glob(str(_REPO / pattern), recursive=True))
    for path in sorted(paths):
        try:
            walk(yaml.safe_load(Path(path).read_text(encoding="utf-8")), False)
        except yaml.YAMLError:
            continue
    return found


def test_inventory_finds_the_renal_adjustment_texts() -> None:
    texts = _jp_protocol_dose_texts()
    assert "1g IV q24h" in texts
    assert "15mg/kg IV q48h, monitor levels" in texts


def test_every_interval_token_of_a_jp_protocol_text_has_a_japanese_term() -> None:
    terms = _load_med_terms()
    table = {k.lower(): v for section in terms.values() if isinstance(section, dict) for k, v in section.items()}
    tokens = {m.group(0).lower() for text in _jp_protocol_dose_texts() for m in _INTERVAL.finditer(text)}
    assert tokens
    missing = sorted(t for t in tokens if not (isinstance(table.get(t), dict) and table[t].get("ja")))
    assert not missing, f"interval tokens with no Japanese med_terms entry: {missing}"


def test_no_jp_protocol_text_keeps_an_interval_token() -> None:
    left = []
    for text in sorted(_jp_protocol_dose_texts()):
        ja = localize_dose_text(text, "ja")
        if _INTERVAL.search(ja):
            left.append(f"{text!r} -> {ja}")
    assert not left, "Interval token left in a JP protocol text:\n" + "\n".join(left)


@pytest.mark.parametrize(
    ("text", "ja"),
    [
        ("1g IV q24h", "1g 静注 24時間毎"),
        ("15mg/kg IV q24h", "15mg/kg 静注 24時間毎"),
        ("15mg/kg IV q48h, monitor levels", "15mg/kg 静注 48時間毎、血中濃度モニタリング"),
    ],
)
def test_renal_interval_texts_read_as_japanese(text: str, ja: str) -> None:
    assert localize_dose_text(text, "ja") == ja


def test_the_monitoring_clause_reads_as_japanese() -> None:
    assert not _english_words(localize_dose_text("15mg/kg IV q48h, monitor levels", "ja"))


def test_us_text_is_unchanged() -> None:
    assert localize_dose_text("15mg/kg IV q48h, monitor levels", "en") == "15mg/kg IV q48h, monitor levels"
