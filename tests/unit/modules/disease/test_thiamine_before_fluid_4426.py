"""A fluid said to follow thiamine is given where thiamine is ordered (Issue #4426).

The alcohol withdrawal saline line says the fluid is given after thiamine
(the line "NS", instruction "Give after thiamine", 「チアミン投与後に投与」). The US first-line
block orders thiamine; the JP block ordered none, so a JP stay stated the
instruction while no thiamine was ordered or given. The JP block now orders a
thiamine injection (チアミン塩化物塩酸塩, メタボリン注射液50mg: 「通常、成人1日
1～50mgを皮下、筋肉内又は静脈内注射する」, PMDA package insert section 6).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.codes.drugs import drug_ref, jp_drug_code
from clinosim.codes.yj import is_verified_yj
from clinosim.locale.localized import language_slot
from clinosim.modules.order.engine import place_admission_orders, supportive_detail_raw
from clinosim.types.encounter import OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_KEYS = {"JP": "japan", "US": "us"}


def _protocols() -> list[tuple[str, dict]]:
    return [
        (path.stem, yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        for path in sorted(_DISEASES.glob("*.yaml"))
        if not path.stem.startswith("_")
    ]


def _names_thiamine(sup: dict, country: str) -> bool:
    texts = [supportive_detail_raw(sup, country)]
    texts += [language_slot(sup.get("dose_text"), lang) or "" for lang in ("en", "ja")]
    return any("thiamine" in t.lower() or "チアミン" in t for t in texts)


def _first_line(protocol: dict, country: str) -> list[dict]:
    block = ((protocol.get("drugs") or {}).get("first_line") or {}).get(_KEYS[country]) or []
    return [block] if isinstance(block, dict) else list(block)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_line_that_names_thiamine_has_thiamine_in_the_first_line_block(country: str) -> None:
    lines = []
    missing = []
    for disease, protocol in _protocols():
        supportive = ((protocol.get("order_protocols") or {}).get("admission_orders") or {}).get("supportive") or []
        for sup in supportive:
            if not _names_thiamine(sup, country):
                continue
            lines.append(disease)
            if not any(drug_ref(str(m.get("drug_id") or "")) == "thiamine" for m in _first_line(protocol, country)):
                missing.append((disease, sup.get("detail")))
    assert lines, "no supportive line names thiamine: the guard checks nothing"
    assert missing == []


@pytest.mark.parametrize("country", ["US", "JP"])
def test_alcohol_withdrawal_orders_iv_thiamine_ahead_of_the_saline(country: str) -> None:
    protocol = yaml.safe_load((_DISEASES / "alcohol_withdrawal.yaml").read_text(encoding="utf-8"))
    orders = place_admission_orders(
        protocol,
        "P1",
        "E1",
        datetime(2025, 3, 1, 9),
        _KEYS[country],
        np.random.default_rng(0),
        patient_weight_kg=70.0,
    )
    meds = [o for o in orders if o.order_type == OrderType.MEDICATION]
    names = [o.display_name for o in meds]
    (thiamine,) = [o for o in meds if o.drug_id == "thiamine"]
    (saline,) = [o for o in meds if o.supportive_type == "IV_fluid"]
    assert thiamine.route == "IV"
    assert thiamine.frequency == "DAILY"
    # Placed in the first-line block, which precedes the supportive block.
    assert names.index(thiamine.display_name) < names.index(saline.display_name)


def test_jp_thiamine_is_the_insert_dose_of_a_thiamine_injection() -> None:
    protocol = yaml.safe_load((_DISEASES / "alcohol_withdrawal.yaml").read_text(encoding="utf-8"))
    (spec,) = [m for m in _first_line(protocol, "JP") if m.get("drug_id") == "thiamine"]
    # PMDA insert of a thiamine injection 50 mg, 6. 用法及び用量: 成人1日1～50mg (IV).
    assert spec["dose"].startswith("50mg IV daily")
    assert spec["route"] == "IV"
    code = jp_drug_code("thiamine", "IV")
    # The price list's 統一名収載 row: thiamine chloride hydrochloride injection 50 mg per ampoule.
    assert code == "3121400A4011"
    assert is_verified_yj(code)
