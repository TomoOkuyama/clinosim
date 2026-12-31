"""A risk factor of an event names a condition of the person vocabulary (Issue #5361): the value set
decides which codes of the problem list count (``malignancy`` is every code that starts with ``C``)."""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.modules.longitudinal.patterns.event import EventSpec, OnsetFacts, step

pytestmark = pytest.mark.unit


def _spec() -> EventSpec:
    return EventSpec(
        event_name="depression_onset",
        emits_icd="F32",
        base_annual_rate=0.01,
        risk_factors=[{"condition": "malignancy", "multiplier": 2.5}],
    )


def _step(seed: int, chronic: list[str]):
    context = {"continuous": {}, "chronic_conditions": chronic}
    return step(person_chronic=chronic, prev_history=[], rng=np.random.default_rng(seed), spec=_spec(), context=context)


def test_the_multiplier_applies_to_a_person_the_condition_holds_for() -> None:
    # seed=34 draws 0.0040 < base x 2.5 = 0.025: fires.
    assert _step(34, ["C18"]).fired is True


def test_the_base_rate_stays_for_a_person_it_does_not_hold_for() -> None:
    # seed=53 draws 0.0111 > base 0.01: no fire.
    assert _step(53, ["I10"]).fired is False


def test_the_rate_is_the_base_rate_times_every_multiplier_that_holds() -> None:
    spec = EventSpec(
        event_name="x",
        emits_icd="F32",
        base_annual_rate=0.01,
        risk_factors=[
            {"condition": "diabetes", "multiplier": 2.0},
            {"condition": "hba1c > 9.0", "multiplier": 4.0},
            {"condition": "hba1c > 7.5", "multiplier": 2.0},
            {"condition": "age >= 75", "multiplier": 3.0},
        ],
    )
    facts = OnsetFacts({"continuous": {"hba1c": 9.5}, "chronic_conditions": ["E11.9"], "age": 60})
    assert spec.multiplied_rate(0.01, facts) == 0.01 * 2.0 * 4.0 * 2.0
    older = OnsetFacts({"continuous": {}, "chronic_conditions": [], "age": 80})
    assert spec.multiplied_rate(0.01, older) == 0.01 * 3.0


def test_the_age_of_the_year_is_read_and_the_rest_comes_from_the_person_record() -> None:
    from types import SimpleNamespace

    person = SimpleNamespace(age=40, bmi=33.0, smoking_status="current", chronic_conditions=[])
    facts = OnsetFacts({"continuous": {}, "chronic_conditions": ["J44"], "age": 76, "person": person})
    assert (facts.age, facts.bmi, facts.smoking_status, facts.chronic_conditions) == (76, 33.0, "current", ["J44"])
    spec = EventSpec(
        event_name="x",
        emits_icd="F32",
        base_annual_rate=0.01,
        risk_factors=[{"condition": "obesity", "multiplier": 2.0}, {"condition": "age >= 75", "multiplier": 3.0}],
    )
    assert spec.multiplied_rate(1.0, facts) == 6.0
