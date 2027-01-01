"""A ``by`` line of a yearly onset that says ``keeps_overall_rate: true`` moves the onsets towards the levels
it lists and leaves the yearly rate of the country where the base rate puts it: the rate is divided by the
multiplier expected from the country's table of the attribute for the person's sex and age
(``docs/design-guides/decision-points-spec.md`` section 3, Issue #5406)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.clinical_course.person_attributes import level_probabilities
from clinosim.modules.longitudinal.engine import _country_event_body, _level_probabilities_of
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.patterns.event import EventSpec, step
from clinosim.modules.population._chronic import _expected_lifestyle_multiplier

pytestmark = pytest.mark.unit

_SHARES = {"none": 0.5, "social": 0.4, "heavy": 0.1}
_ALCOHOL_ONSETS = {"i10_onset": "I10", "c16_onset": "C16", "c18_onset": "C18", "c22_onset": "C22", "c25_onset": "C25"}
_ALCOHOL_ONSETS["c50_onset"] = "C50"


class _FixedDraw:
    """A generator whose next uniform draw is the number given."""

    def __init__(self, value: float) -> None:
        self._value = value

    def random(self) -> float:
        return self._value


def _spec(**line: object) -> EventSpec:
    entry = {"by": "alcohol_use", "multipliers": {"heavy": 2.0}, "keeps_overall_rate": True, **line}
    return EventSpec(event_name="x", emits_icd="I10", base_annual_rate=0.1, risk_factors=[entry])


def _fires(spec: EventSpec, alcohol_use: str, draw: float, *, probabilities: object = "shares") -> bool:
    context: dict = {"age": 50, "chronic_conditions": [], "person": SimpleNamespace(alcohol_use=alcohol_use)}
    if probabilities == "shares":
        context["level_probabilities"] = lambda attribute_id: _SHARES
    return step([], [], _FixedDraw(draw), spec, context=context).fired  # type: ignore[arg-type]


def test_the_expected_multiplier_is_the_mean_over_the_levels() -> None:
    assert _spec().expected_multiplier(lambda attribute_id: _SHARES) == pytest.approx(0.9 * 1.0 + 0.1 * 2.0)
    assert _spec(otherwise=0.5).expected_multiplier(lambda attribute_id: _SHARES) == pytest.approx(0.9 * 0.5 + 0.2)


def test_a_line_that_raises_the_overall_rate_expects_nothing() -> None:
    spec = _spec(keeps_overall_rate=False)
    assert spec.expected_multiplier(None) == 1.0
    assert _fires(spec, "heavy", 0.199, probabilities=None)
    assert not _fires(spec, "none", 0.1001, probabilities=None)


def test_the_rate_of_each_level_is_divided_by_the_expected_multiplier() -> None:
    """0.1 x 2.0 / 1.1 for a heavy drinker and 0.1 / 1.1 for everyone else."""
    spec = _spec()
    assert _fires(spec, "heavy", 0.1818) and not _fires(spec, "heavy", 0.1819)
    assert _fires(spec, "none", 0.0909) and not _fires(spec, "none", 0.0910)
    assert 0.1 * 0.1818181 + 0.9 * 0.0909090 == pytest.approx(0.1, rel=1e-5)  # the mean is the base rate


def test_a_caller_without_the_level_probabilities_is_told() -> None:
    with pytest.raises(ValueError, match="gave no level probabilities"):
        _fires(_spec(), "heavy", 0.5, probabilities=None)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_engine_gives_the_shares_the_population_is_drawn_with(country: str) -> None:
    demo = load_demographics(country)
    table = demo["lifestyle_distribution"]["alcohol"]["M"]
    shares = _level_probabilities_of(country, "M", 45)("alcohol_use")
    assert shares["heavy"] == pytest.approx(table["heavy"] / sum(table.values()))
    assert _level_probabilities_of(country, "M", 12)("alcohol_use") == {"none": 1.0, "social": 0.0, "heavy": 0.0}
    assert shares == level_probabilities("alcohol_use", demo, "M", 45)


def test_an_attribute_without_a_table_by_sex_has_no_level_probabilities() -> None:
    with pytest.raises(ValueError, match="not drawn from a table by sex"):
        level_probabilities("occupation", {}, "M", 45)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_shipped_alcohol_lines_take_the_number_of_the_prevalence(country: str) -> None:
    """Each yearly onset line names the country's table for the starting population, so one number serves
    both, and keeps the overall rate."""
    specs = load_attribute_specs()
    table = load_demographics(country)["lifestyle_risk_multipliers"]["alcohol"]["heavy"]
    assert set(table) == set(_ALCOHOL_ONSETS.values())
    for attribute_id, code in _ALCOHOL_ONSETS.items():
        body = specs[attribute_id].body
        assert isinstance(body, EventSpec)
        lines = [line for line in body.risk_factors if line.by == "alcohol_use"]
        assert len(lines) == 1 and lines[0].keeps_overall_rate
        assert lines[0].multipliers_from == "lifestyle_risk_multipliers.alcohol" and lines[0].multipliers is None
        drawn = _country_event_body(body, country)
        assert drawn.expected_multiplier(lambda attribute_id: _SHARES) == pytest.approx(0.9 + 0.1 * table[code])


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_prevalence_divides_by_the_expected_alcohol_multiplier(country: str) -> None:
    demo = load_demographics(country)
    without = {**demo, "lifestyle_risk_multipliers": {**demo["lifestyle_risk_multipliers"], "alcohol": {}}}
    heavy = level_probabilities("alcohol_use", demo, "M", 45)["heavy"]
    multiplier = demo["lifestyle_risk_multipliers"]["alcohol"]["heavy"]["I10"]
    ratio = _expected_lifestyle_multiplier(demo, "I10", "M", 45) / _expected_lifestyle_multiplier(
        without, "I10", "M", 45
    )
    assert ratio == pytest.approx(1.0 + heavy * (multiplier - 1.0))
    assert _expected_lifestyle_multiplier(demo, "I10", "M", 12) == _expected_lifestyle_multiplier(
        without, "I10", "M", 12
    )
