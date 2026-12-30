"""Issue #4936: the 47 prefecture rows keep the numbering of the 全国地方公共団体コード (JIS X 0401).

The Japan Post postal-code file is not bundled in the repository, so the rows cannot be compared with it
here. The test pins the structure that the numbering fixes: 47 rows, numbers 01 to 47 in order, names
that end in the prefecture suffix, and the fixed anchor points of the list.
"""

from __future__ import annotations

import pytest

from clinosim.codes.prefectures import _load_prefecture_codes, prefecture_code

pytestmark = pytest.mark.unit


def test_47_rows_numbered_01_to_47_in_order() -> None:
    """The rows run 01 to 47 in file order, one per prefecture, with no number used twice."""
    rows = list(_load_prefecture_codes().items())
    assert [code for _, code in rows] == [f"{i:02d}" for i in range(1, 48)]
    assert len({name for name, _ in rows}) == 47


def test_names_end_in_a_prefecture_suffix() -> None:
    """Every name is a 都道府県 name: 東京都, 北海道, 大阪府 / 京都府 and 県 for the rest."""
    for name, _ in _load_prefecture_codes().items():
        assert name.endswith(("都", "道", "府", "県")), name
    suffixes = [n[-1] for n in _load_prefecture_codes()]
    assert suffixes.count("都") == 1 and suffixes.count("道") == 1 and suffixes.count("府") == 2


def test_fixed_anchor_rows() -> None:
    """The numbers of well-known prefectures, which the 全国地方公共団体コード fixes."""
    anchors = {
        "北海道": "01",
        "東京都": "13",
        "愛知県": "23",
        "京都府": "26",
        "大阪府": "27",
        "福岡県": "40",
        "沖縄県": "47",
    }
    for name, code in anchors.items():
        assert prefecture_code(name) == code
