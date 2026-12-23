"""Issue #4928: no MEDIS master text is bundled; YJ names and strengths come from the ministry's price list.

The 薬価基準収載品目リスト (source ``yj-mhlw-price-list``) is bundled as the ministry published it. ``yj.yaml``
holds the YJ codes and clinosim's own English wording and no Japanese name; the Japanese display of a code is the 品名
of its row of the list, read at run time. The MEDIS 医薬品HOTコードマスター files and the extracts of them are gone.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from clinosim.codes import mhlw_price_list, sources
from clinosim.codes.loader import lookup

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CODES = _ROOT / "clinosim" / "codes"


def _registry() -> dict[str, dict[str, str]]:
    return yaml.safe_load((_CODES / "data" / "yj.yaml").read_text(encoding="utf-8"))["codes"]


def test_yj_registry_carries_no_japanese_name() -> None:
    registry = _registry()
    assert registry
    assert not [code for code, entry in registry.items() if "ja" in entry]
    assert all(entry.get("en") for entry in registry.values())


@pytest.mark.parametrize(
    "path",
    [
        "authoritative/yj_medis_hot_20261031.json",
        "authoritative/yj_medis_hot_used.json",
        "authoritative/yj_mhlw_snapshot.json",
        "authoritative/JP_MedicationCodeYJ_CS_full.json",
    ],
)
def test_the_files_that_held_medis_names_are_gone(path: str) -> None:
    assert not (_CODES / path).exists()
    assert not (_ROOT / "scripts" / "refresh_authoritative_yj_used.py").exists()


def test_no_source_points_at_a_medis_hot_file() -> None:
    ids = {s.id for s in sources.load_sources().sources}
    assert "medis-hot" not in ids
    for s in sources.load_sources().sources:
        for entry in s.upstream_files:
            assert "medis" not in entry.file.lower() and "hot" not in entry.file.lower(), (s.id, entry.file)
    assert not [n for n in sources.load_sources().internal_files if "medis_hot" in n]
    assert not sources.source("medis-disease").upstream_files


def test_the_price_list_is_bundled_as_the_owner_published_it() -> None:
    entry = sources.source(mhlw_price_list.SOURCE)
    assert entry.handling == "bundled-upstream" and entry.distribution == "bundled"
    assert len(entry.upstream_files) == 4
    for f in entry.upstream_files:
        data = (_CODES / "upstream" / f.file).read_bytes()
        assert hashlib.sha256(data).hexdigest() == f.sha256, f.file
        assert f.format == "xlsx" and f.url.startswith("https://www.mhlw.go.jp/")


def test_every_yj_display_is_the_name_in_the_list() -> None:
    rows = mhlw_price_list.listed()
    assert set(rows) == set(_registry())
    wrong = {c: lookup("yj", c, "ja") for c in rows if lookup("yj", c, "ja") != rows[c]["品名"]}
    assert not wrong


def test_every_registry_code_is_in_the_list() -> None:
    assert not sorted(set(_registry()) - set(mhlw_price_list.listed()))


def test_every_strength_equals_the_spec_of_its_row() -> None:
    table = yaml.safe_load((_CODES / "data" / "yj_strengths.yaml").read_text(encoding="utf-8"))["drugs"]
    rows = mhlw_price_list.listed()
    checked = 0
    for drug, classes in table.items():
        for route, products in classes.items():
            for p in products:
                row = rows.get(p["yj"])
                assert row is not None, (drug, route, p["yj"])
                expected = mhlw_price_list.strength_mg(row["規格"])
                assert expected is not None and abs(expected - p["strength"]) <= 1e-9 * max(1.0, expected), (
                    drug,
                    p,
                    row["規格"],
                )
                checked += 1
    assert checked > 100


@pytest.mark.parametrize(
    ("spec", "mg"),
    [
        ("２５ｍｇ１錠", 25.0),
        ("０．２５ｍｇ１錠", 0.25),
        ("５０μｇ１錠", 0.05),
        ("０．５ｇ１包", 500.0),
        ("１,０００ｍｇ１錠", 1000.0),
    ],
)
def test_strength_mg_reads_the_leading_amount(spec: str, mg: float) -> None:
    assert mhlw_price_list.strength_mg(spec) == pytest.approx(mg)


@pytest.mark.parametrize("spec", ["１％１ｇ", "１０ｍＬ１瓶", "", "錠"])
def test_strength_mg_is_none_for_a_cell_that_is_not_a_mass(spec: str) -> None:
    assert mhlw_price_list.strength_mg(spec) is None


def test_the_strength_refresh_check_passes() -> None:
    r = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "refresh_yj_strengths.py"), "--check"],
        capture_output=True,
        text=True,
        env={**__import__("os").environ, "PYTHONPATH": str(_ROOT)},
        timeout=300,
    )
    assert r.returncode == 0, r.stdout + r.stderr
