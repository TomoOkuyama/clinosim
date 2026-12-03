"""Issue #4346: the Japanese venous thromboembolism protocols state the targets of the Japanese VTE guideline.

The JCS/JPCPHS 2025 guideline on pulmonary thromboembolism, deep venous
thrombosis and pulmonary hypertension (推奨表 9 for acute PTE and 推奨表 10 for
DVT) recommends 「ワルファリンの治療域は，PT-INR が 1.5〜2.5 となるように調節
することを考慮する」 (class IIa) with no age split, and footnote ＊1 of both
tables 「未分画ヘパリンは APTT が対照値の 1.5〜2.5 倍を治療目標とする」. The
pulmonary embolism protocol stated "INR 2.0-3.0 (1.5-2.5 if age >= 70)" and an
aPTT of "60-80 s"; the deep vein thrombosis alternative stated "INR 1.5-2.5 or
2.0-3.0". The US entries keep the US warfarin label's VTE target (INR 2.0-3.0).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

_DISEASES = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "disease" / "reference_data"
_VTE_PROTOCOLS = ("pulmonary_embolism", "deep_vein_thrombosis")

_JP_WARFARIN = {"en": "Titrate to INR 1.5-2.5", "ja": "INR 1.5-2.5 に調整"}
_US_WARFARIN = {"en": "Titrate to INR 2.0-3.0", "ja": "INR 2.0-3.0 に調整"}
_APTT_TARGET = "1.5-2.5x control"


def _drugs(disease: str) -> dict[str, Any]:
    return yaml.safe_load((_DISEASES / f"{disease}.yaml").read_text(encoding="utf-8"))["drugs"]


def _entries(disease: str, country_key: str, drug_id: str) -> list[dict[str, Any]]:
    found = []
    for block in _drugs(disease).values():
        if isinstance(block, dict):
            found += [e for e in block.get(country_key) or [] if e.get("drug_id") == drug_id]
    return found


@pytest.mark.parametrize("disease", _VTE_PROTOCOLS)
def test_jp_warfarin_targets_the_japanese_vte_range(disease: str) -> None:
    entries = _entries(disease, "japan", "warfarin")
    assert entries, disease
    assert [e["instruction"] for e in entries] == [_JP_WARFARIN] * len(entries)


@pytest.mark.parametrize("disease", _VTE_PROTOCOLS)
def test_us_warfarin_keeps_the_label_target(disease: str) -> None:
    assert all(e["instruction"] == _US_WARFARIN for e in _entries(disease, "us", "warfarin"))


@pytest.mark.parametrize("disease", _VTE_PROTOCOLS)
def test_jp_heparin_states_the_guideline_aptt_ratio(disease: str) -> None:
    notes = [e["note"] for e in _entries(disease, "japan", "heparin")]
    assert notes and all(_APTT_TARGET in n for n in notes), notes
    assert not any("60-80" in n for n in notes), notes


def test_jp_pe_discharge_criterion_states_the_same_inr_range() -> None:
    # The free-text discharge criteria are under ``planned:`` (Issue #4484).
    criteria = yaml.safe_load((_DISEASES / "pulmonary_embolism.yaml").read_text(encoding="utf-8"))["planned"][
        "order_protocols"
    ]["discharge_criteria"]
    inr = [c for c in criteria["japan"] if "INR" in c]
    assert inr == ["Therapeutic anticoagulation established (INR 1.5-2.5 or DOAC started)"]
