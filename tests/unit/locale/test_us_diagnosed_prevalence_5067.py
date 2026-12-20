"""US hypertension and diabetes follow diagnosed prevalence (Issue #5067).

NCHS Data Brief 511 gives hypertension prevalence 23.4 / 52.5 / 71.6 % with awareness 27.2 / 56.7 / 73.7 % at
ages 18-39 / 40-59 / 60+, and NCHS Data Brief 516 gives diagnosed diabetes 12.1 % at 40-59 and 20.5 % at 60+.
"""

from __future__ import annotations

import pytest

from clinosim.locale.loaders.demographics import load_demographics

pytestmark = pytest.mark.unit


def _bands(code: str) -> dict[str, float]:
    return load_demographics("US")["chronic_prevalence"][code]


def test_hypertension_is_below_the_total_prevalence_and_rises_with_age() -> None:
    bands = _bands("I10")
    total = {"18-39": 0.234, "40-59": 0.525, "60-79": 0.716, "80-99": 0.716}
    for age_band, value in bands.items():
        assert value < total[age_band]
    assert bands["18-39"] < bands["40-59"] < bands["60-79"] < bands["80-99"]


def test_diabetes_follows_the_diagnosed_figure_by_age() -> None:
    bands = _bands("E11.9")
    assert bands["40-59"] == pytest.approx(0.12, abs=0.01)
    assert bands["60-99"] == pytest.approx(0.205, abs=0.01)
