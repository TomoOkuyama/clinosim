"""The variation of BNP is drawn on the log scale (Issue #5337).

BNP varies by about 40% within a person. Added as plain noise, that variation
reported 0.0 pg/mL in some results of a heart failure patient and swung a
constant value more than three-fold between consecutive draws. An analyte named
in ``log_scale_variation`` of ``lab_constants.yaml`` turns the same two normal
draws into one log-normal factor with the same mean and CV.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from clinosim.modules.observation import engine
from clinosim.modules.observation.engine import (
    ANALYTICAL_CV,
    BIOLOGICAL_CV,
    LOG_SCALE_VARIATION,
    apply_realistic_variability,
)

pytestmark = pytest.mark.unit


def _draws(lab: str, true: float, n: int = 20000, seed: int = 5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.array([apply_realistic_variability(lab, true, rng) for _ in range(n)], dtype=float)


def test_bnp_is_the_analyte_drawn_on_the_log_scale() -> None:
    assert LOG_SCALE_VARIATION == {"BNP"}


def test_no_bnp_result_of_a_positive_value_is_zero() -> None:
    x = _draws("BNP", 235.0)
    assert float(x.min()) > 0.0
    assert round(float(x.min()), 1) > 0.0  # at the reported precision too


def test_the_mean_and_the_spread_of_bnp_are_those_of_the_data_file() -> None:
    x = _draws("BNP", 235.0)
    cv = math.hypot(BIOLOGICAL_CV["BNP"], ANALYTICAL_CV["BNP"])
    assert abs(float(x.mean()) - 235.0) < 235.0 * 0.01
    assert abs(float(x.std() / x.mean()) - cv) < 0.02


def test_a_constant_bnp_seldom_differs_three_fold_between_draws() -> None:
    x = _draws("BNP", 235.0)
    ratio = x[1:] / x[:-1]
    assert float(np.mean((ratio > 3) | (ratio < 1 / 3))) < 0.06


def test_plain_noise_gave_zero_results(monkeypatch) -> None:
    """The defect: without the log scale the same draws reach zero."""
    monkeypatch.setattr(engine, "LOG_SCALE_VARIATION", frozenset())
    assert float(_draws("BNP", 235.0).min()) == 0.0


def test_the_log_scale_takes_the_same_two_draws() -> None:
    a = np.random.default_rng(11)
    b = np.random.default_rng(11)
    apply_realistic_variability("BNP", 400.0, a)
    apply_realistic_variability("Creatinine", 1.2, b)
    assert a.bit_generator.state == b.bit_generator.state


@pytest.mark.parametrize(("lab", "true"), [("CRP", 80.0), ("PCT", 3.0), ("Creatinine", 1.2), ("Na", 140.0)])
def test_an_analyte_not_named_keeps_its_result(lab: str, true: float) -> None:
    rng = np.random.default_rng(3)
    expected = np.random.default_rng(3)
    bio = expected.normal(0, true * BIOLOGICAL_CV[lab])
    ana = expected.normal(0, true * ANALYTICAL_CV.get(lab, engine.DEFAULT_ANALYTICAL_CV))
    assert apply_realistic_variability(lab, true, rng) == engine.clamp_to_physiologic_limits(lab, true + bio + ana)


def test_the_result_stays_inside_the_reporting_limits() -> None:
    low, high = engine.PHYSIOLOGIC_LIMITS["BNP"]
    x = _draws("BNP", 4800.0, n=2000)
    assert low <= float(x.min()) and float(x.max()) <= high
