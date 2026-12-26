"""The drawn stay length averages the protocol's mean (Issue #5214)."""

import numpy as np

from clinosim.simulator.inpatient import sampled_stay_days


def test_the_drawn_stay_averages_the_stated_mean() -> None:
    cfg = {"mean": 14, "sd": 4, "min": 1, "max": 40}
    rng = np.random.default_rng(0)
    drawn = [sampled_stay_days(cfg, rng) for _ in range(20000)]
    assert abs(sum(drawn) / len(drawn) - 14) < 0.1


def test_the_drawn_stay_keeps_the_bounds() -> None:
    cfg = {"mean": 5, "sd": 20, "min": 3, "max": 8}
    rng = np.random.default_rng(0)
    drawn = {sampled_stay_days(cfg, rng) for _ in range(500)}
    assert min(drawn) == 3 and max(drawn) == 8
