"""Issues #4026, #4928: a YJ code is verified when the ministry's price list, bundled unmodified, holds it.

``clinosim.codes.yj.is_verified_yj`` used to read the codes of the MEDIS 医薬品HOTコードマスター that clinosim
used. It now reads the 薬価基準収載品目リスト (source ``yj-mhlw-price-list``, the workbooks under
``clinosim/codes/upstream/``) through ``clinosim.codes.mhlw_price_list``: every YJ code the drug catalog or the
registry (``codes/data/yj.yaml``) can emit is a row of the list, and a code the list does not hold stays unverified.
To use a new code, find it in the list (薬価基準収載医薬品コード) and add it to ``yj.yaml``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from clinosim.codes import mhlw_price_list
from clinosim.codes.drugs import all_drug_ids, resolve_drug
from clinosim.codes.yj import _verified_yj_codes, is_verified_yj

pytestmark = pytest.mark.unit

_CODES_DIR = Path(__file__).resolve().parents[3] / "clinosim" / "codes"

# YJ codes that clinosim used before Issue #4928 and the list does not hold (the product is no longer listed, or it has
# no price under the insurance, as a vaccine has none): none is verified, none is in the registry.
_NOT_IN_THE_LIST = (
    "1147002F1650",
    "2115001X1104",
    "2431004F1021",
    "2451400A1030",
    "3160001F2083",
    "3332001F2020",
    "6313402A1073",
    "631340FA1101",
    "631341DA1025",
    "6322400X2099",
)


def _registry() -> dict[str, dict[str, str]]:
    return yaml.safe_load((_CODES_DIR / "data" / "yj.yaml").read_text(encoding="utf-8"))["codes"]


def _catalog_yj_codes() -> set[str]:
    return {code for drug_id in all_drug_ids() for code in resolve_drug(drug_id).yj_by_route.values()}


def test_full_code_system_is_not_shipped() -> None:
    assert not (_CODES_DIR / "authoritative" / "JP_MedicationCodeYJ_CS_full.json").exists()


def test_every_catalog_and_registry_code_is_a_row_of_the_list() -> None:
    missing = sorted((_catalog_yj_codes() | set(_registry())) - set(mhlw_price_list.listed()))
    assert not missing, (
        f"YJ codes the bundled price list does not hold: {missing}. Find the product in the list "
        "(薬価基準収載医薬品コード) and use its code (code-mapping-and-localization-spec.md, JP drug codes)."
    )


def test_gate_answers_follow_the_list() -> None:
    """Every registry code is verified; a code the list does not hold, or a malformed one, is not."""
    assert _verified_yj_codes() == frozenset(_registry())
    assert all(is_verified_yj(c) for c in _registry())
    assert not any(is_verified_yj(c) for c in _NOT_IN_THE_LIST)
    assert not is_verified_yj("")


def test_the_codes_that_left_the_registry_are_not_in_it() -> None:
    assert not set(_NOT_IN_THE_LIST) & set(_registry())
    assert not set(_NOT_IN_THE_LIST) & _catalog_yj_codes()
