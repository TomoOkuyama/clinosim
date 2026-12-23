"""Regression tests for YJ-code `ja` displays (session 58 Chain #5, Issue #4928).

The tx-server backing fhir-jp-validator registers each YJ code with its full
製剤名 (product name + dosage form + strength, full-width digits) in the
`http://capstandard.jp/iyaku.info/CodeSystem/YJ-code` CodeSystem. clinosim's
previously-emitted generic-name-with-brand form (e.g. `セレコキシブ（セレコックス）`)
was not a registered synonym → 445 v4 fullset errors.

This test locks YJ codes clinosim emits against that product name. Since Issue #4928 the name is the
品名 of the row of the code in the 薬価基準収載品目リスト that clinosim bundles unmodified (the registry
holds no Japanese name), and the test states which code it is written for, not the name.
"""

from __future__ import annotations

import pytest

from clinosim.codes import lookup, mhlw_price_list

pytestmark = pytest.mark.unit


# YJ 12-character codes the tx-server registers with their 製剤名 (jpfhir-terminology 2.2606.0,
# `CodeSystem-jp-medicationcode-yj-cs.json`, checked 2026-07-18): each display is the 品名 of its row in the list.
_TX_REGISTERED_YJ_CODES: tuple[str, ...] = (
    "1149037F1020",  # celecoxib 100 mg tablet
    "1169101F1120",  # levodopa/benserazide combination tablet
    "1124031Q1024",  # midazolam syrup
    "1119400A1031",  # ketamine injection
    "1139010F1024",  # levetiracetam 250 mg tablet
    "1149019C1149",  # loxoprofen fine granules
    "1119402A1022",  # propofol injection 1 %
    "1139403A1020",  # lorazepam injection
)


@pytest.mark.parametrize("code", sorted(_TX_REGISTERED_YJ_CODES))
def test_yj_code_ja_display_is_the_price_list_name(code: str) -> None:
    expected_ja = mhlw_price_list.listed()[code]["品名"]
    actual = lookup("yj", code, "ja")
    assert actual == expected_ja, (
        f"YJ code {code!r}: clinosim emits ja display {actual!r} but the "
        f"product name of the price list (and of the tx-server's CodeSystem) is {expected_ja!r}."
    )
