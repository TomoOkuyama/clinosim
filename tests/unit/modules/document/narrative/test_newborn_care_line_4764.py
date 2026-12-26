"""Issue #4764: the newborn item of a nursing shift note states the day of life and nothing the record lacks."""

from __future__ import annotations

import pytest

from clinosim.locale.i18n import t

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("lang", "expected"), [("en", "Day of life 2."), ("ja", "日齢2。")])
def test_the_line_states_only_the_day_of_life(lang: str, expected: str) -> None:
    assert t("nursing_shift_items.newborn.care", lang, day=2) == expected
