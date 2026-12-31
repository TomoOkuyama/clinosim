"""The ``risk_factors`` list of a decision point: its two forms, what stops the load, and how it is applied
(``docs/design-guides/decision-points-spec.md`` section 3, Issue #5361)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim import fired_counters
from clinosim.modules.clinical_course.risk_factors import (
    PERSON_CATEGORIES,
    compile_risk_factors,
    resolve_person_risk_condition,
)

pytestmark = pytest.mark.unit

_WHERE = "demographics.yaml (US): disease_incidence.x.risk_factors"


def _person(**fields: object) -> SimpleNamespace:
    base = {"chronic_conditions": [], "occupation": "office", "smoking_status": "never", "bmi": 22.0, "age": 50}
    return SimpleNamespace(**{**base, **fields})


def _compile(entries: object, **kwargs: object):
    return compile_risk_factors("acute_incidence", entries, _WHERE, **kwargs)


def test_a_condition_entry_multiplies_for_the_people_it_holds_for() -> None:
    factors = _compile([{"condition": "ckd", "multiplier": 2.5}, {"condition": "age >= 75", "multiplier": 3.0}])
    assert factors.apply(1.0, _person(), {}) == 1.0
    assert factors.apply(1.0, _person(chronic_conditions=["N18"]), {}) == 2.5
    assert factors.apply(1.0, _person(chronic_conditions=["N18"], age=80), {}) == 7.5


def test_a_by_entry_takes_the_multiplier_of_the_persons_level_and_otherwise_for_the_rest() -> None:
    factors = _compile([{"by": "occupation", "multipliers": {"construction": 10.0}, "otherwise": 0.2}])
    assert factors.apply(1.0, _person(occupation="construction"), {}) == 10.0
    assert factors.apply(1.0, _person(occupation="office"), {}) == 0.2
    unlisted = _compile([{"by": "smoking_status", "multipliers": {"current": 2.0}}])
    assert unlisted.apply(1.0, _person(smoking_status="former"), {}) == 1.0  # otherwise is 1.0 when absent


def test_the_multipliers_are_applied_in_the_order_written() -> None:
    entries = [
        {"condition": "copd", "multiplier": 1.1},
        {"by": "smoking_status", "multipliers": {"current": 1.3}},
        {"condition": "obesity", "multiplier": 1.7},
    ]
    person = _person(chronic_conditions=["J44"], smoking_status="current", bmi=31.0)
    start = 0.1 / 3.0
    assert _compile(entries).apply(start, person, {}) == ((start * 1.1) * 1.3) * 1.7
    assert _compile(entries[::-1]).apply(start, person, {}) == ((start * 1.7) * 1.3) * 1.1


def test_a_condition_is_evaluated_once_per_person_and_moment() -> None:
    first = _compile([{"condition": "ckd", "multiplier": 2.0}])
    second = _compile([{"condition": "ckd", "multiplier": 3.0}])
    holds: dict[str, bool] = {}
    fired_counters.reset()
    person = _person(chronic_conditions=["N18"])
    assert first.apply(1.0, person, holds) == 2.0 and second.apply(1.0, person, holds) == 3.0
    assert holds == {"ckd": True}
    counts = fired_counters.snapshot()
    assert counts["acute_incidence.risk_factor.patient_condition"] == 1
    assert counts["acute_incidence.risk_factor.patient_condition.holds"] == 1
    fired_counters.reset()


def test_the_rescaled_product_is_the_product_of_the_lines_that_keep_the_overall_rate() -> None:
    factors = _compile(
        [
            {"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True},
            {"condition": "copd", "multiplier": 5.0},
            {"by": "smoking_status", "multipliers": {"current": 2.0}, "otherwise": 0.5, "keeps_overall_rate": True},
        ]
    )
    assert factors.has_rescaled_entries
    person = _person(chronic_conditions=["N18", "J44"], smoking_status="current")
    assert factors.rescaled_product(person, {}) == 6.0
    assert factors.rescaled_product(_person(), {}) == 0.5
    assert factors.apply(1.0, person, {}) == 30.0  # apply multiplies every line; the caller divides by the mean
    fired_counters.reset()
    factors.rescaled_product(person, {})
    assert fired_counters.snapshot() == {}  # the mean is not an application of the line
    assert not _compile([{"condition": "ckd", "multiplier": 3.0}]).has_rescaled_entries


def test_an_empty_or_absent_list_changes_nothing() -> None:
    for entries in (None, []):
        factors = _compile(entries)
        assert not factors and factors.apply(0.25, _person(), {}) == 0.25


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"condition": "no_such_condition", "multiplier": 2.0}, "is not a condition acute_incidence evaluates"),
        ({"condition": "CKD", "multiplier": 2.0}, "write 'ckd'"),
        ({"condition": "N18", "multiplier": 2.0}, "write 'ckd'"),
        ({"condition": "sepsis", "multiplier": 2.0}, "is not evaluated yet"),
        ({"condition": "ckd"}, "takes 'multiplier'"),
        ({"condition": "ckd", "multiplier": 2.0, "otherwise": 0.5}, "takes 'multiplier'"),
        ({"condition": "ckd", "multiplier": -1.0}, "greater than or equal to 0"),
        ({"condition": "ckd", "by": "occupation", "multiplier": 2.0}, "write either"),
        ({"multiplier": 2.0}, "write either"),
        ({"by": "sex", "multipliers": {"F": 2.0}}, "is not one of"),
        ({"by": "occupation", "multipliers": {}}, "non-empty 'multipliers'"),
        ({"by": "occupation", "multipliers": {"office": 2.0}, "multiplier": 2.0}, "non-empty 'multipliers'"),
        ({"condition": "ckd", "multiplier": 2.0, "factor": 2.0}, "Extra inputs"),
    ],
)
def test_a_wrong_entry_stops_the_load_with_the_file_and_the_key(entry: dict, message: str) -> None:
    with pytest.raises(ValueError, match="disease_incidence") as caught:
        _compile([{"condition": "copd", "multiplier": 1.5}, entry])
    assert f"{_WHERE}[1]" in str(caught.value) and message in str(caught.value)


def test_a_level_the_country_does_not_have_stops_the_load() -> None:
    entry = {"by": "occupation", "multipliers": {"astronaut": 2.0}}
    with pytest.raises(ValueError, match=r"\['astronaut'\] are not levels of 'occupation'"):
        _compile([entry], levels={"occupation": ["office", "construction"]})
    assert _compile([entry])  # an attribute whose levels are not given is not checked


def test_a_list_is_compiled_for_a_decision_point_that_reads_one() -> None:
    with pytest.raises(ValueError, match="does not read a risk_factors list"):
        compile_risk_factors("severity", [], _WHERE)
    with pytest.raises(KeyError, match="not a registered decision point"):
        compile_risk_factors("no_such_point", [], _WHERE)
    with pytest.raises(ValueError, match="a list of risk factors is expected"):
        _compile({"condition": "ckd", "multiplier": 2.0})


def test_a_planned_name_is_not_a_risk_condition_and_the_categories_read_one_level() -> None:
    assert resolve_person_risk_condition("sepsis") is None
    assert resolve_person_risk_condition("ckd") is not None
    person = _person(occupation="construction", smoking_status="former")
    assert {name: read(person) for name, read in PERSON_CATEGORIES.items()} == {
        "alcohol_use": "",
        "marital_status": "",
        "occupation": "construction",
        "smoking_status": "former",
    }
