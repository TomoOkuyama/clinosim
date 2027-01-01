"""A ``by`` line of a yearly onset may take its multipliers from a table of the country
(``multipliers_from: lifestyle_risk_multipliers.<attribute>``) in place of writing them: each country writes
the number once, and the starting population and the yearly onset read the same one
(``docs/design-guides/decision-points-spec.md`` section 3, Issue #5409)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.clinical_course.risk_factors import RiskFactor, compile_risk_factors, country_multipliers
from clinosim.modules.longitudinal import engine
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.patterns.event import EventSpec, step
from clinosim.simulator.attribute_check import check_person_attributes

pytestmark = pytest.mark.unit

_KEY = "lifestyle_risk_multipliers.alcohol"
_DEMO = {"lifestyle_risk_multipliers": {"alcohol": {"heavy": {"I10": 2.0, "C22": 3.0}, "social": {"C22": 1.5}}}}
_SHARES = {"none": 0.5, "social": 0.4, "heavy": 0.1}


class _FixedDraw:
    def __init__(self, value: float) -> None:
        self._value = value

    def random(self) -> float:
        return self._value


def _spec(code: str = "I10", **line: object) -> EventSpec:
    entry = {"by": "alcohol_use", "multipliers_from": _KEY, "keeps_overall_rate": True, **line}
    return EventSpec(event_name="x", emits_icd=code, base_annual_rate=0.1, risk_factors=[entry])


def _of(demo: dict) -> object:
    return lambda key, code: country_multipliers(demo, key, code)


def _fires(spec: EventSpec, alcohol_use: str, draw: float) -> bool:
    context = {
        "age": 50,
        "chronic_conditions": [],
        "person": SimpleNamespace(alcohol_use=alcohol_use),
        "level_probabilities": lambda attribute_id: _SHARES,
    }
    return step([], [], _FixedDraw(draw), spec, context=context).fired  # type: ignore[arg-type]


def test_the_table_of_a_code_holds_the_levels_that_list_it() -> None:
    assert country_multipliers(_DEMO, _KEY, "I10") == {"heavy": 2.0}
    assert country_multipliers(_DEMO, _KEY, "C22") == {"heavy": 3.0, "social": 1.5}
    assert country_multipliers(_DEMO, _KEY, "J44") == {}
    assert country_multipliers(_DEMO, "lifestyle_risk_multipliers.smoking", "I10") == {}
    assert country_multipliers({}, _KEY, "I10") == {}


def test_a_by_line_takes_one_of_the_two_tables() -> None:
    with pytest.raises(ValueError, match="either a non-empty 'multipliers' table or 'multipliers_from'"):
        RiskFactor(by="alcohol_use", multipliers={"heavy": 2.0}, multipliers_from=_KEY)
    with pytest.raises(ValueError, match="either a non-empty 'multipliers' table or 'multipliers_from'"):
        RiskFactor(by="alcohol_use")
    with pytest.raises(ValueError, match="'condition' entry takes 'multiplier'"):
        RiskFactor(condition="copd", multiplier=2.0, multipliers_from=_KEY)
    with pytest.raises(ValueError):
        RiskFactor(by="alcohol_use", multipliers_from="alcohol")  # a key path has a table and a part of it


def test_a_decision_point_that_reads_no_country_table_stops_the_load() -> None:
    line = {"by": "alcohol_use", "multipliers_from": _KEY}
    with pytest.raises(ValueError, match="'multipliers_from' is not read at acute_incidence; write 'multipliers'"):
        compile_risk_factors("acute_incidence", [line], "demographics.yaml: disease_incidence.x.risk_factors")


def test_the_event_is_drawn_with_the_numbers_of_the_country() -> None:
    """0.1 x 2.0 / 1.1 for a heavy drinker and 0.1 / 1.1 for everyone else, as with a written table."""
    spec = _spec().of_country(_of(_DEMO))  # type: ignore[arg-type]
    assert spec.expected_multiplier(lambda attribute_id: _SHARES) == pytest.approx(1.1)
    assert _fires(spec, "heavy", 0.1818) and not _fires(spec, "heavy", 0.1819)
    assert _fires(spec, "none", 0.0909) and not _fires(spec, "none", 0.0910)
    liver = _spec("C22").of_country(_of(_DEMO))  # type: ignore[arg-type]
    assert liver.expected_multiplier(lambda attribute_id: _SHARES) == pytest.approx(0.5 + 0.4 * 1.5 + 0.1 * 3.0)


def test_a_country_that_lists_no_number_leaves_the_rate_as_it_is() -> None:
    spec = _spec("J44").of_country(_of(_DEMO))  # type: ignore[arg-type]
    assert spec.expected_multiplier(None) == 1.0
    assert _fires(spec, "heavy", 0.0999) and not _fires(spec, "heavy", 0.1001)


def test_an_event_not_compiled_for_a_country_is_not_drawn() -> None:
    with pytest.raises(ValueError, match="the event is drawn after 'of_country'"):
        _fires(_spec(), "heavy", 0.5)


def test_an_event_without_such_a_line_is_its_own_country_form() -> None:
    spec = EventSpec(event_name="x", emits_icd="I10", base_annual_rate=0.1)
    assert spec.of_country(_of(_DEMO)) is spec  # type: ignore[arg-type]


def test_a_level_the_attribute_does_not_declare_stops_the_load() -> None:
    demo = {"lifestyle_risk_multipliers": {"alcohol": {"binge": {"I10": 2.0}}}}
    with pytest.raises(
        ValueError, match=r"lifestyle_risk_multipliers.alcohol: \['binge'\] are not levels of 'alcohol_use'"
    ):
        _spec().of_country(_of(demo))  # type: ignore[arg-type]


def test_a_line_that_reads_a_country_table_needs_the_code_of_the_event() -> None:
    entry = {"by": "alcohol_use", "multipliers_from": _KEY}
    with pytest.raises(ValueError, match="'multipliers_from' needs emits_icd"):
        EventSpec(event_name="x", emits_icd="", emits_meds=["metformin"], base_annual_rate=0.1, risk_factors=[entry])


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_engine_makes_the_country_form_once(country: str) -> None:
    body = load_attribute_specs()["i10_onset"].body
    assert isinstance(body, EventSpec) and body.has_country_multipliers
    drawn = engine._country_event_body(body, country)
    assert drawn is not body and drawn is engine._country_event_body(body, country)
    assert drawn.base_rate_by_age_band == body.base_rate_by_age_band
    other = _spec()
    other.event_name = "i10_onset"
    assert engine._country_event_body(other, country) is not drawn  # another event object is made again


def test_every_shipped_line_finds_a_number_in_a_country() -> None:
    assert check_person_attributes() == []
