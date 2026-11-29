"""Issue #4160: a dose duration reads as Japanese whether or not a space follows ``x``.

``x10 days`` and ``x 10 days`` (and the singular ``x1 day``) are the same duration
suffix; the Japanese dose text carries ``10日間`` for each, never a leftover ``x10``.
English output is unchanged.
"""

from __future__ import annotations

import pytest

from clinosim.locale.free_text import localize_dose_text, localize_drug_name

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("dose", "ja"),
    [
        ("125mg PO QID x10 days", "125mg 経口 1日4回 10日間"),
        ("125mg PO QID x 10 days", "125mg 経口 1日4回 10日間"),
        ("200mg PO BID x10 days", "200mg 経口 1日2回 10日間"),
        ("500mg PO TID x10 days", "500mg 経口 1日3回 10日間"),
        ("1g IV daily x1 day", "1g 静注 1日1回 1日間"),
        ("1g IV daily x 1 day", "1g 静注 1日1回 1日間"),
        ("1g IV daily x 7 days", "1g 静注 1日1回 7日間"),
    ],
)
def test_duration_suffix_is_japanese_in_both_spellings(dose: str, ja: str) -> None:
    assert localize_dose_text(dose, "ja") == ja


def test_duration_after_a_drug_name_is_japanese() -> None:
    assert localize_drug_name("Vancomycin 125mg PO QID x10 days", "ja").endswith("125mg 経口 1日4回 10日間")


@pytest.mark.parametrize("dose", ["125mg PO QID x10 days", "125mg PO QID x 10 days", "1g IV daily x1 day"])
def test_english_output_is_unchanged(dose: str) -> None:
    assert localize_dose_text(dose, "en") == dose


def test_a_word_ending_in_x_is_not_a_duration() -> None:
    assert localize_dose_text("Box 5 days", "ja") == "Box 5 日間"


def test_a_whole_schedule_key_of_the_term_table_still_wins() -> None:
    # The table key "150mg/m2 PO daily x 5 days" carries "m²"; the duration rule must not pre-empt it.
    assert localize_dose_text("150mg/m2 PO daily x 5 days", "ja") == "150mg/m² 経口 1日1回 5日間"
