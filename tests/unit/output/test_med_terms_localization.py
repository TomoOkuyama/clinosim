"""Characterization tests for JP medication-term localization (DUP-2).

`localize_dosage_terms` translates dose/route/frequency abbreviations and
category prefixes to Japanese. The translation tables were moved from inline
Python dicts to locale/shared/med_terms_ja.yaml; these tests pin the observed
output so the move is proven behavior-preserving (golden-safe), and guard the
order-sensitive substitution semantics.
"""

import pytest

from clinosim.modules.output.fhir_r4.lib.localization import (
    _load_med_terms_ja,
    localize_dosage_terms,
)

# (input, expected output) — captured from the pre-refactor implementation.
CASES = [
    ("PRN PO", "頓用 経口"),
    ("bid", "1日2回"),
    ("IV bolus", "静注 ボーラス"),
    ("DVT prophylaxis", "DVT予防"),
    ("antipyretic PRN q6h", "解熱剤 頓用 6時間毎"),
    ("Nebulized bronchodilator", "ネブライザー 気管支拡張薬"),
    ("hold if hemodynamically unstable", "保留 場合 血行動態 unstable"),
    ("Pneumatic compression devices", "間欠的空気圧迫装置"),
    ("titrate to MAP", "調節 まで MAP（平均動脈圧）"),
]


@pytest.mark.unit
@pytest.mark.parametrize("text,expected", CASES)
def test_localize_dosage_terms_pinned(text, expected):
    assert localize_dosage_terms(text) == expected


@pytest.mark.unit
def test_med_terms_tables_loaded():
    tables = _load_med_terms_ja()
    # Representative entries from each table.
    assert tables["categories"]["antipyretic"] == "解熱剤"
    assert tables["terms"]["PRN"] == "頓用"
    assert tables["terms"]["q6h"] == "6時間毎"
    # Issue #469 additions — pinned by value, not just by count, so a later edit
    # cannot silently swap a translation while keeping the total.
    assert tables["terms"]["q6months"] == "6ヶ月毎"
    assert tables["terms"]["tablet"] == "錠"
    assert tables["terms"]["as prescribed"] == "指示どおり"
    # Sizes match the current YAML. Update these counts intentionally when
    # editing med_terms_ja.yaml — a diff here is the load-bearing signal
    # that the localization table changed.
    # Issue #2650: k_replacement; Issue #2627: iv_access; Issue #3025: 7 procedure slugs;
    # Issue #3033: 6 regimen / conditional dose phrases; Issue #3106: controlled o2;
    # Issue #3107: 49 supportive-order categories; Issue #3266: 25 annotation phrases.
    assert len(tables["categories"]) == 114
    # Phase 1c-7 (2026-09-23): count bumped from 158 → 206 after
    # extending the terms table with the ed_workup composite vocabulary
    # (Ice pack / Wound irrigation / Elastic bandage / Suture closure /
    # Tissue adhesive / Foley catheter / CRRT / etc.) and Category F
    # dosage-descriptor phrases (once daily / every 4 hours / as needed
    # / before meals / at bedtime / …). Duplicate `Nasal cannula` /
    # `nasal cannula` / `cannula` keys were intentionally not
    # re-added — the pre-existing FHIR-emit convention (経鼻カニューラ)
    # is asserted by test_fhir_procedure_jp_text.
    # Issue #2446: 206 → 196 — the five procedure names (both cases) the
    # procedure-phrase table defines were removed.
    # Issue #3106: 12 Japanese chart-notation phrases (nasal spray, IV drip,
    # q4-6h, the IV DRIP route + cadence term, ...); `once` reads 1回.
    # Issue #3266: 214 → 208 — seven words that cannot be translated out of
    # context (avoid, under, may, not, tolerate, volume, JP) removed; nasal drops added.
    # Issue #3025 / #3033 / #3034 / #3106 / #3266 / #3428 / #3562; #4395: q24h, q48h
    assert len(tables["terms"]) == 219
    assert tables["terms"]["once"] == "1回"
