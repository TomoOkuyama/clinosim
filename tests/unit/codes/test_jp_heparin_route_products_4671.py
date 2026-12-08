"""Issue #4671: JP heparin is coded by route.

The catalog coded every route of ``heparin`` as ヘパリンＣａ皮下注２万単位／０．８ｍＬ「サワイ」
(a subcutaneous calcium product). An intravenous administration (acute coronary
syndrome, pulmonary embolism, the dialysis circuit bolus) is a heparin sodium
injection; the calcium product is kept for the subcutaneous route.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from clinosim.codes.drugs import jp_drug_code, jp_drug_code_for_name, resolve_drug

pytestmark = pytest.mark.unit

_CODES = Path(__file__).resolve().parents[3] / "clinosim" / "codes"
_IV = "3334401A6140"  # ヘパリンナトリウム注１万単位／１０ｍＬ「ニプロ」
_SC = "3334400A3049"  # ヘパリンＣａ皮下注２万単位／０．８ｍＬ「サワイ」


@pytest.mark.parametrize("route", ["IV", "IV push", "IV infusion", "IVPB", "静注", "点滴静注"])
def test_intravenous_heparin_is_the_sodium_injection(route: str) -> None:
    assert jp_drug_code("heparin", route) == _IV
    assert jp_drug_code("Unfractionated Heparin", route) == _IV


@pytest.mark.parametrize("route", ["SC", "SQ", "subcutaneous", "皮下注"])
def test_subcutaneous_heparin_is_the_calcium_product(route: str) -> None:
    assert jp_drug_code("heparin", route) == _SC
    assert jp_drug_code_for_name("Heparin", route) == _SC


@pytest.mark.parametrize("route", ["", "unknown route"])
def test_heparin_without_a_known_route_keeps_its_previous_code(route: str) -> None:
    # On master the only product (the calcium one) served an empty or unknown route.
    assert jp_drug_code("heparin", route) == _SC
    assert jp_drug_code_for_name("Heparin", route) == _SC
    assert resolve_drug("heparin").codes["yj"] == _SC


def test_other_subcutaneous_drug_keeps_its_injection_product() -> None:
    # A drug with only an `injection` product is coded the same by SC and IV.
    rec = resolve_drug("enoxaparin")
    assert set(rec.yj_by_route) == {"injection"}
    assert jp_drug_code("enoxaparin", "SC") == jp_drug_code("enoxaparin", "IV") == rec.yj_by_route["injection"]


def test_both_heparin_products_are_registered_and_named() -> None:
    yj = yaml.safe_load((_CODES / "data" / "yj.yaml").read_text(encoding="utf-8"))["codes"]
    assert yj[_IV]["ja"] == "ヘパリンナトリウム注１万単位／１０ｍＬ「ニプロ」"
    used = {
        c["code"]: c["name"]
        for c in json.loads((_CODES / "authoritative" / "yj_medis_hot_used.json").read_text())["concept"]
    }
    assert used[_IV] == yj[_IV]["ja"] and _SC in used
