"""A usual blood pressure keeps a pulse pressure of a quarter of the systolic value (Issue #5332).

The systolic and diastolic baselines are drawn independently; 3.8 % of the
adults had a usual pulse pressure below 25 mmHg (105/94 at the extreme).
"""

from __future__ import annotations

import pytest

from clinosim.modules.patient._patient_activator_thresholds import BASELINE_MIN_PULSE_PRESSURE_RATIO
from clinosim.modules.patient.activator import _highest_diastolic

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("systolic", [68, 85, 93, 105, 120, 136, 160, 200])
def test_the_pulse_pressure_is_at_least_the_set_share_of_the_systolic_pressure(systolic: int) -> None:
    diastolic = _highest_diastolic(systolic)
    assert systolic - diastolic >= systolic * BASELINE_MIN_PULSE_PRESSURE_RATIO
    assert systolic - (diastolic + 1) < systolic * BASELINE_MIN_PULSE_PRESSURE_RATIO


def test_the_reported_extremes_are_lowered_and_a_usual_pressure_is_not() -> None:
    assert min(94, _highest_diastolic(105)) == 78
    assert min(62, _highest_diastolic(83)) == 62
    assert min(75, _highest_diastolic(120)) == 75
