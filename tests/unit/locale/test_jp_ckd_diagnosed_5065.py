"""Japanese chronic kidney disease follows diagnosed prevalence and keeps its dialysis population (Issue #5065).

The MHLW Patient Survey 2023 (table 159) counts 666 thousand CKD patients under continuing care, which also
holds the 343,508 dialysis patients of the JSDT annual report, so the Japanese starting stage mix has a large
stage G5 share; the US keeps the shared stage mix.
"""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.locale.loaders.clinical import load_maintenance_dialysis_share, load_stage_initial_mix
from clinosim.locale.loaders.demographics import load_demographics
from clinosim.modules.longitudinal.engine import _country_stage_body
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.patterns.markov import MarkovSpec, initial

pytestmark = pytest.mark.unit


def _ckd_body() -> MarkovSpec:
    body = load_attribute_specs()["ckd_stage_n18"].body
    assert isinstance(body, MarkovSpec)
    return body


def test_japanese_ckd_prevalence_is_the_table_159_figure_by_age() -> None:
    bands = load_demographics("JP")["chronic_prevalence"]["N18"]
    assert bands["40-59"] == pytest.approx(0.0034)
    assert bands["60-69"] == pytest.approx(0.0097)
    assert bands["70-99"] == pytest.approx(0.0135)


def test_the_us_ckd_prevalence_is_not_touched() -> None:
    us = load_demographics("US")["chronic_prevalence"]["N18"]
    assert max(v for k, v in us.items() if k != "sex") >= 0.10


def test_japanese_stage_mix_sums_to_one_and_names_known_stages() -> None:
    mix = load_stage_initial_mix("JP", "N18")
    assert mix is not None
    assert sum(mix.initial_distribution.values()) == pytest.approx(1.0)
    assert set(mix.initial_distribution) <= set(_ckd_body().states)


def test_japanese_dialysis_population_is_about_half_of_diagnosed_ckd() -> None:
    mix = load_stage_initial_mix("JP", "N18")
    assert mix is not None
    on_dialysis = mix.initial_distribution["CKD G5"] * load_maintenance_dialysis_share("JP")
    assert 0.4 <= on_dialysis <= 0.6


def test_the_us_has_no_own_stage_mix_and_keeps_the_shared_one() -> None:
    assert load_stage_initial_mix("US", "N18") is None
    body = _ckd_body()
    assert _country_stage_body(body, "US") is body


def test_japan_draws_stage_g5_far_more_often_than_the_shared_mix() -> None:
    body = _ckd_body()
    jp = _country_stage_body(body, "JP")
    assert jp is not body
    assert jp.transitions == body.transitions
    rng = np.random.default_rng(1)
    jp_share = np.mean([initial(rng, jp, age=70) == "CKD G5" for _ in range(2000)])
    us_share = np.mean([initial(rng, _country_stage_body(body, "US"), age=70) == "CKD G5" for _ in range(2000)])
    assert jp_share > 0.5 > 0.1 > us_share


def test_japan_has_its_own_ckd_onset_rate_and_the_us_keeps_the_shared_one() -> None:
    from clinosim.locale.loaders.clinical import load_onset_rate_bands
    from clinosim.modules.longitudinal.engine import _country_event_body

    body = load_attribute_specs()["n18_onset"].body
    jp = _country_event_body(body, "JP")  # type: ignore[arg-type]
    assert jp is not body
    assert max(b.rate for b in jp.base_rate_by_age_band) < 0.0005 < 0.002
    assert load_onset_rate_bands("US", "n18_onset") is None
    assert _country_event_body(body, "US") is body  # type: ignore[arg-type]
