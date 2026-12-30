"""Issue #5319: the CKD and creatinine pairing of ``clinosim eval`` is judged by the eGFR, not one creatinine."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.eval.axes.clinical import _CONDITION_LAB_PAIRINGS, _as_egfr, _is_value_in_band

pytestmark = pytest.mark.unit

_DAY = date(2026, 6, 19)


def _fits(creatinine: float, birth: date, sex: str, country: str) -> bool:
    pairing = next(p for p in _CONDITION_LAB_PAIRINGS if p.name == "ckd_stage_creatinine")
    assert pairing.judge_by == "egfr"
    ((_, egfr),) = _as_egfr([(_DAY, creatinine)], birth, sex, country)
    return _is_value_in_band(egfr, pairing.expected_band, pairing.direction)


def test_older_woman_with_low_filtration_and_a_small_creatinine_fits() -> None:
    assert _fits(1.26, date(1949, 5, 12), "female", "JP")


def test_normal_filtration_beside_a_stage_is_still_a_violation() -> None:
    assert not _fits(0.80, date(1960, 2, 3), "female", "US")
    assert not _fits(1.35, date(1996, 1, 1), "male", "US")  # above the former 1.3 mg/dL bound, eGFR about 72


def test_reading_that_gives_no_egfr_is_left_out() -> None:
    assert _as_egfr([(None, 2.0)], date(1950, 1, 1), "male", "US") == []
    assert _as_egfr([(_DAY, 2.0)], None, "male", "US") == []
    assert _as_egfr([(_DAY, 2.0)], date(1950, 1, 1), "", "US") == []
    assert _as_egfr([(_DAY, 2.0)], date(2020, 1, 1), "male", "US") == []
