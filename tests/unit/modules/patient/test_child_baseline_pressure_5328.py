"""A child's usual blood pressure is drawn within the normal range for the age (Issue #5328).

The draw kept the adult spread (10 / 7 mmHg) around the child's median, wider
than the PALS 2020 normal range of the age band, so 12-20 % of the children
had a usual systolic pressure above the upper limit.
"""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.modules.observation.pediatric_ranges import pediatric_vital_range
from clinosim.modules.patient._patient_activator_thresholds import (
    BASELINE_DBP_SAMPLE_SD,
    BASELINE_SBP_SAMPLE_SD,
    PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z,
)
from clinosim.modules.patient.activator import _pediatric_pressure_sd

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("age_months", [0, 6, 18, 54, 90, 126, 174])
@pytest.mark.parametrize("vital", ["systolic_bp", "diastolic_bp"])
def test_the_upper_limit_of_the_age_band_is_the_95th_centile_of_the_draw(vital: str, age_months: int) -> None:
    band = pediatric_vital_range(vital, age_months)
    assert band is not None
    sd = _pediatric_pressure_sd(vital, age_months, 10.0)
    assert band.median + PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z * sd == pytest.approx(band.high)
    draws = np.random.default_rng(5328).normal(band.median, sd, 20_000)
    assert 0.04 < float((draws > band.high).mean()) < 0.06


def test_a_child_has_a_narrower_spread_than_an_adult() -> None:
    assert _pediatric_pressure_sd("systolic_bp", 90, float(BASELINE_SBP_SAMPLE_SD)) < BASELINE_SBP_SAMPLE_SD


def test_an_adult_keeps_the_adult_spread() -> None:
    assert _pediatric_pressure_sd("systolic_bp", 30 * 12 + 6, float(BASELINE_SBP_SAMPLE_SD)) == BASELINE_SBP_SAMPLE_SD
    assert _pediatric_pressure_sd("diastolic_bp", 16 * 12 + 6, float(BASELINE_DBP_SAMPLE_SD)) == BASELINE_DBP_SAMPLE_SD
