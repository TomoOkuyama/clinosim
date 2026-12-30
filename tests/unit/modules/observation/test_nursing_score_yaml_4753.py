"""The nursing score ranges and item cut-points are read from nursing_scores.yaml (Issue #5169)."""

from __future__ import annotations

import copy

import numpy as np
import pytest
from pydantic import ValidationError

from clinosim.modules.observation import nursing
from clinosim.modules.observation._reference_models import NursingScores

pytestmark = pytest.mark.unit

_NEW_KEYS = [
    ("news2", "min_age_years"),
    ("news2", "score_range"),
    ("braden", "friction_by_barthel"),
    ("braden", "sensory_by_avpu"),
    ("braden", "score_range"),
    ("morse", "gait_impaired_below_barthel"),
    ("morse", "gait_weak_below_barthel"),
    ("morse", "history_age_without_stay_answer"),
    ("morse", "score_range"),
]


@pytest.mark.parametrize(("section", "key"), _NEW_KEYS)
def test_a_missing_key_fails(section: str, key: str) -> None:
    data = copy.deepcopy(nursing._load_scores())
    del data[section][key]
    with pytest.raises(ValidationError):
        NursingScores.model_validate(data)


@pytest.mark.parametrize(
    ("barthel", "friction", "gait"),
    [(24, 1, 20), (25, 2, 20), (59, 2, 20), (60, 3, 10), (89, 3, 10), (90, 3, 0)],
)
def test_barthel_cut_points(barthel: int, friction: int, gait: int) -> None:
    braden = nursing.compute_braden({"barthel_score": barthel}, "A", 0.0, np.random.default_rng(0))
    _, _, items = nursing.compute_morse_fall_risk(50, {"barthel_score": barthel}, "A", has_iv=False)
    assert braden["braden_friction"] == friction
    assert items["morse_gait"] == gait


@pytest.mark.parametrize(("level", "sensory"), [("A", 4), ("V", 3), ("P", 2), ("U", 1), ("?", 4)])
def test_sensory_by_avpu(level: str, sensory: int) -> None:
    braden = nursing.compute_braden({}, level, 0.0, np.random.default_rng(0))
    assert braden["braden_sensory"] == sensory


@pytest.mark.parametrize(("age", "points"), [(74, 0), (75, 25)])
def test_history_age_proxy(age: int, points: int) -> None:
    _, _, items = nursing.compute_morse_fall_risk(age, {}, "A", has_iv=False)
    assert items["morse_history"] == points
