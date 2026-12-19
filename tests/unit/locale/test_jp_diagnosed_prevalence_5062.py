"""Japan's dyslipidemia and COPD prevalence is diagnosed prevalence (Issue #5062).

The MHLW Patient Survey 2023 counts about 4.6 million dyslipidemia and 0.38 million COPD patients under
continuing care, a few percent and under one percent of adults; the screening figures (laboratory
thresholds, spirometry) are several times higher and must not drive the record.
"""

from __future__ import annotations

import pytest

from clinosim.locale.loaders.demographics import load_demographics

pytestmark = pytest.mark.unit


def test_japanese_dyslipidemia_is_below_ten_percent_in_every_band() -> None:
    bands = load_demographics("JP")["chronic_prevalence"]["E78"]
    assert max(v for k, v in bands.items() if k != "sex") < 0.10


def test_japanese_copd_is_below_one_and_a_half_percent_in_every_band() -> None:
    bands = load_demographics("JP")["chronic_prevalence"]["J44"]
    assert max(v for k, v in bands.items() if k != "sex") < 0.015


def test_the_us_values_are_not_touched() -> None:
    us = load_demographics("US")["chronic_prevalence"]
    assert max(v for k, v in us["J44"].items() if k != "sex") >= 0.10
