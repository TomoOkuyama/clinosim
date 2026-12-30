"""US chronic kidney disease follows diagnosed prevalence and keeps its dialysis population (Issue #5069).

The CDC page "Chronic Kidney Disease in the United States" (NHANES 2021-2023) reports 14 % of adults with CKD,
87 % of them unaware, and the NHIS 2018 FastStats page 2.4 % of adults with diagnosed kidney disease. The record
carries the diagnosed figure, and a US starting stage mix with a larger stage G5 share keeps the maintenance
dialysis population (about 0.2 % of adults) in step with the national count.
"""

from __future__ import annotations

import pytest

from clinosim.locale.loaders.clinical import (
    load_ckd_under60_prevalence,
    load_maintenance_dialysis_share,
    load_onset_rate_bands,
    load_stage_initial_mix,
)
from clinosim.locale.loaders.demographics import load_demographics
from clinosim.modules.longitudinal.engine import _country_stage_body
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.patterns.markov import MarkovSpec

pytestmark = pytest.mark.unit


def test_us_ckd_prevalence_is_the_diagnosed_figure_by_age() -> None:
    assert load_demographics("US")["chronic_prevalence"]["N18"]["60-99"] == pytest.approx(0.05)
    bands = {(b["min_age"], b["max_age"]): b["prevalence"] for b in load_ckd_under60_prevalence("US")}
    assert bands == {(18, 39): pytest.approx(0.010), (40, 59): pytest.approx(0.020)}


def test_us_stage_mix_sums_to_one_and_names_known_stages() -> None:
    mix = load_stage_initial_mix("US", "N18")
    assert mix is not None
    body = load_attribute_specs()["ckd_stage_n18"].body
    assert isinstance(body, MarkovSpec)
    assert sum(mix.initial_distribution.values()) == pytest.approx(1.0)
    assert set(mix.initial_distribution) <= set(body.states)
    assert _country_stage_body(body, "US") is not body


def test_us_dialysis_population_is_the_national_share_of_adults() -> None:
    """Adults on dialysis = diagnosed CKD (about 2.4 %) x G5 share x dialysis share, near 0.21 % of adults."""
    mix = load_stage_initial_mix("US", "N18")
    assert mix is not None
    on_dialysis = 0.024 * mix.initial_distribution["CKD G5"] * load_maintenance_dialysis_share("US")
    assert 0.0017 <= on_dialysis <= 0.0025


def test_us_has_its_own_ckd_onset_rate_below_the_shared_one() -> None:
    bands = load_onset_rate_bands("US", "n18_onset")
    assert bands is not None
    assert max(b.rate for b in bands) < 0.002
