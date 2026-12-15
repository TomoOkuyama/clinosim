"""The JP name table is read from the Faker package at run time, not bundled (Issue #4936)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from clinosim.locale.loader import load_names
from clinosim.locale.loaders.runtime_names import faker_version
from clinosim.modules.population.person_identity import _sample_surname, sample_given_name

_LOCALE = Path(__file__).resolve().parents[3] / "clinosim" / "locale"


def test_no_bundled_jp_name_table() -> None:
    """No Japanese name table file ships in the locale directory."""
    assert not (_LOCALE / "jp" / "names.yaml").exists()
    assert not [p for p in (_LOCALE / "jp").glob("*name*") if p.suffix in {".yaml", ".yml", ".json", ".csv"}]


def test_jp_names_are_a_non_empty_weighted_list_from_faker() -> None:
    """Surnames and both given-name lists have kanji, katakana reading, romaji and a positive weight."""
    data = load_names("JP")
    for key in ("surnames", "given_names_male", "given_names_female"):
        rows = data[key]
        assert rows, key
        assert sum(r["weight"] for r in rows) > 0
        for r in rows:
            assert r["kanji"] and r["kana"] and r["romaji"] and r["weight"] > 0
            assert all("ァ" <= c <= "ヶ" or c == "ー" for c in r["kana"]), r
    assert len({r["weight"] for r in data["surnames"]}) > 1  # surnames are weighted
    assert {r["weight"] for r in data["given_names_male"]} == {1.0}  # given names: uniform
    assert faker_version()


def test_same_seed_gives_same_names_twice() -> None:
    """Names are drawn with clinosim's own seeded generator, so a seed repeats."""

    def draw() -> list[str]:
        rng = np.random.default_rng(42)
        data = load_names("JP")
        return [_sample_surname(data, rng)["kanji"] + sample_given_name(data, sex, rng)["kanji"] for sex in "MFMFMF"]

    assert draw() == draw()


def test_us_names_still_read_from_the_yaml() -> None:
    """The US table (Census / SSA) is unchanged."""
    assert (_LOCALE / "us" / "names.yaml").exists()
    assert load_names("US")["surnames"]
