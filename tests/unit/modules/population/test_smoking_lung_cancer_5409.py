"""Lung cancer (C34) follows smoking status: the country's table gives how many times as often a current
or a former smoker has it, the starting population and the yearly onset read the same numbers, and the
number of people with lung cancer per age and sex stays where the prevalence and the onset rate put it
(Issue #5409)."""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.locale.loaders.demographics import load_demographics
from clinosim.modules.clinical_course.person_attributes import level_probabilities
from clinosim.modules.longitudinal.engine import _country_event_body
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.patterns.event import EventSpec
from clinosim.modules.population._chronic import _expected_lifestyle_multiplier
from clinosim.modules.population.engine import generate_population

pytestmark = pytest.mark.unit

_COUNTRIES = ["US", "JP"]


@pytest.mark.parametrize("country", _COUNTRIES)
def test_a_current_smoker_has_lung_cancer_more_often_than_a_former_one(country: str) -> None:
    smoking = load_demographics(country)["lifestyle_risk_multipliers"]["smoking"]
    assert smoking["current"]["C34"] > smoking["former"]["C34"] > 1.0
    assert "never" not in smoking


def test_the_relative_risk_is_lower_in_japan() -> None:
    """The published figures differ between the countries, which is why each country writes its own."""
    us = load_demographics("US")["lifestyle_risk_multipliers"]["smoking"]
    jp = load_demographics("JP")["lifestyle_risk_multipliers"]["smoking"]
    assert (us["current"]["C34"], us["former"]["C34"]) == (11.68, 5.44)
    assert (jp["current"]["C34"], jp["former"]["C34"]) == (3.59, 2.26)


@pytest.mark.parametrize("country", _COUNTRIES)
@pytest.mark.parametrize(("attribute_id", "code"), [("c34_onset", "C34"), ("j44_onset", "J44")])
def test_the_yearly_onset_reads_the_numbers_of_the_prevalence(country: str, attribute_id: str, code: str) -> None:
    body = load_attribute_specs()[attribute_id].body
    assert isinstance(body, EventSpec)
    lines = [line for line in body.risk_factors if line.by == "smoking_status"]
    assert len(lines) == 1 and lines[0].keeps_overall_rate
    assert lines[0].multipliers_from == "lifestyle_risk_multipliers.smoking"
    demo = load_demographics(country)
    smoking = demo["lifestyle_risk_multipliers"]["smoking"]
    shares = level_probabilities("smoking_status", demo, "M", 60)
    expected = sum(share * smoking.get(level, {}).get(code, 1.0) for level, share in shares.items())
    drawn = _country_event_body(body, country)
    assert drawn.expected_multiplier(lambda attribute: shares) == pytest.approx(expected)
    # The prevalence divides by the same expectation (the BMI and alcohol classes list neither code).
    assert _expected_lifestyle_multiplier(demo, code, "M", 60) == pytest.approx(expected)


@pytest.mark.parametrize("country", _COUNTRIES)
def test_people_with_lung_cancer_are_less_often_never_smokers(country: str) -> None:
    demo = load_demographics(country)
    registry = generate_population(size=60000, country=country, rng=np.random.default_rng(5409), demo=demo)
    adults = [p for p in registry.persons.values() if p.age >= 50]
    cancer = [p for p in adults if "C34" in p.chronic_conditions]
    assert len(cancer) >= 60
    never_all = sum(p.smoking_status == "never" for p in adults) / len(adults)
    never_cancer = sum(p.smoking_status == "never" for p in cancer) / len(cancer)
    assert never_cancer < never_all - 0.10
