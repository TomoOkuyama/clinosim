"""The Japanese name table is built from Wikidata (CC0): shape, readings, no duplicates, header."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from clinosim.locale.loader import load_names

pytestmark = pytest.mark.unit

_KATAKANA = re.compile(r"^[ァ-ヺー]+$")
_LISTS = ("surnames", "given_names_male", "given_names_female")
_YAML = Path(__file__).resolve().parents[3] / "clinosim" / "locale" / "jp" / "names.yaml"


@pytest.fixture(scope="module")
def names() -> dict:
    """The JP name table as the population module loads it."""
    return load_names("jp")


@pytest.mark.parametrize("key", _LISTS)
def test_entries_have_kanji_katakana_and_positive_weight(names: dict, key: str) -> None:
    """Every entry carries kanji, a katakana reading and a positive weight."""
    assert len(names[key]) >= 300
    for e in names[key]:
        assert e["kanji"] and _KATAKANA.match(e["kana"]), e
        assert float(e["weight"]) > 0, e


@pytest.mark.parametrize("key", _LISTS)
def test_no_duplicate_entries(names: dict, key: str) -> None:
    """A (kanji, reading) pair appears once."""
    pairs = [(e["kanji"], e["kana"]) for e in names[key]]
    assert len(pairs) == len(set(pairs))


def test_top_surnames_are_the_common_ones(names: dict) -> None:
    """The most frequent surnames of Japan are at the top by weight."""
    top = {e["kanji"] for e in sorted(names["surnames"], key=lambda e: -e["weight"])[:15]}
    assert {"佐藤", "鈴木", "高橋", "田中"} <= top


def test_given_names_pools_are_per_sex(names: dict) -> None:
    """The two given-name pools are different lists with both a common male and a common female name."""
    male = {e["kanji"] for e in names["given_names_male"]}
    female = {e["kanji"] for e in names["given_names_female"]}
    assert male != female
    assert "健" in male or "健一" in male
    assert "美咲" in female or "恵子" in female


def test_header_names_wikidata() -> None:
    """The file header states the source, its licence and a query date."""
    head = "\n".join(line for line in _YAML.read_text(encoding="utf-8").splitlines() if line.startswith("#"))
    assert "Wikidata" in head and "CC0" in head
    assert re.search(r"queried on\s+#?\s*\d{4}-\d{2}-\d{2}", head)
