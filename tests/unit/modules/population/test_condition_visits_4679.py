"""Smoking-cessation and knee-injection calendar visits (Issue #4679)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.codes.drugs import all_drug_ids
from clinosim.modules.encounter.protocol import condition_schedule
from clinosim.modules.population._condition_visits import condition_visit_date, condition_visit_events
from clinosim.modules.population.condition_follow_up import FOLLOW_UP_CONDITION_TYPE, condition_follow_up_event
from clinosim.simulator.screening_visit import screening_visit_spec

pytestmark = pytest.mark.unit


def _person(i: int, *, smoking: str = "never", conditions: tuple[str, ...] = ()) -> SimpleNamespace:
    return SimpleNamespace(person_id=f"p4679-{i}", smoking_status=smoking, chronic_conditions=list(conditions))


def _ids(events) -> set[str]:
    return {e.disease_id for e in events}


def test_only_a_current_smoker_gets_the_cessation_visit_at_the_configured_rate() -> None:
    rate = condition_schedule("smoking_cessation").annual_probability
    n = 20000
    smokers = sum(
        "smoking_cessation" in _ids(condition_visit_events(_person(i, smoking="current"), 2024, 40, "US"))
        for i in range(n)
    )
    assert abs(smokers / n - rate) < 0.01
    for status in ("never", "former"):
        assert not any(condition_visit_events(_person(i, smoking=status), 2024, 40, "US") for i in range(2000))


def test_a_minor_gets_no_visit() -> None:
    assert not any(
        condition_visit_events(_person(i, smoking="current", conditions=("M17",)), 2024, 17, "US") for i in range(2000)
    )


def test_only_m17_gets_the_injection_visit_at_the_configured_rate() -> None:
    rate = condition_schedule("orthopedic_injection").annual_probability
    n = 20000
    hits = sum(
        "orthopedic_injection" in _ids(condition_visit_events(_person(i, conditions=("M17",)), 2024, 60, "US"))
        for i in range(n)
    )
    assert abs(hits / n - rate) < 0.01
    assert not any(condition_visit_events(_person(i, conditions=("I10",)), 2024, 60, "US") for i in range(2000))


def test_two_injections_are_never_closer_than_the_interval() -> None:
    gap = condition_schedule("orthopedic_injection").min_interval_days
    assert gap == 90
    seen = 0
    for i in range(5000):
        days = [condition_visit_date("orthopedic_injection", f"p4679-{i}", y, 60, "US") for y in range(2020, 2030)]
        held = [d for d in days if d is not None]
        for a, b in zip(held, held[1:], strict=False):
            assert (b - a).days >= gap
            seen += 1
        assert all(d.year == y for d, y in zip(days, range(2020, 2030), strict=True) if d)
    assert seen > 100


def test_the_draw_is_a_function_of_the_person_alone() -> None:
    a = condition_visit_events(_person(1, smoking="current"), 2024, 40, "US")
    assert a == condition_visit_events(_person(1, smoking="current"), 2024, 40, "US")
    assert all(isinstance(e.timestamp, date) and e.timestamp.year == 2024 for e in a)


def test_each_country_reads_its_own_yearly_chance() -> None:
    schedule = condition_schedule("smoking_cessation")
    assert (schedule.probability_for("US", 40), schedule.probability_for("JP", 40)) == (0.0726, 0.01)
    injection = condition_schedule("orthopedic_injection")
    # Issue #4694: the Japanese chance is that of its source's population (50 and older).
    assert (injection.probability_for("JP", 49), injection.probability_for("JP", 50)) == (0.098, 0.573)
    assert (injection.probability_for("US", 49), injection.probability_for("US", 50)) == (0.098, 0.098)
    n = 40000
    people = [_person(i, smoking="current") for i in range(n)]
    jp = sum(bool(condition_visit_events(p, 2024, 40, "JP")) for p in people)
    assert abs(jp / n - 0.01) < 0.002


def test_a_held_cessation_visit_has_a_return_visit_two_to_four_weeks_later() -> None:
    held = date(2024, 3, 4)
    returns = []
    for i in range(3000):
        events = condition_visit_events(_person(i, smoking="current"), 2024, 40, "US")
        if not events:
            continue
        follow = condition_follow_up_event(events[0], held, "US")
        returns.append(follow is not None)
        if follow is None:
            continue
        # 14 to 28 days, then moved on to a clinic day.
        assert 14 <= (follow.event_date - held).days <= 31
        assert follow.condition_type == FOLLOW_UP_CONDITION_TYPE
        assert follow.disease_id == "smoking_cessation"
        assert condition_follow_up_event(follow, follow.event_date, "US") is None
    assert abs(sum(returns) / len(returns) - 0.7) < 0.1


def test_the_injection_visit_has_no_return_visit() -> None:
    events = [e for i in range(500) for e in condition_visit_events(_person(i, conditions=("M17",)), 2024, 60, "US")]
    assert events
    assert all(condition_follow_up_event(e, e.event_date, "US") is None for e in events)


@pytest.mark.parametrize(
    ("country", "expected"),
    [
        ("US", {("lidocaine", "1% 2 mL"), ("triamcinolone", "5 mg")}),
        ("JP", {("lidocaine", "1% 2 mL"), ("sodium_hyaluronate", "25 mg")}),
    ],
)
def test_each_country_gives_its_own_injected_drug(country: str, expected: set, patient_factory) -> None:
    patient = patient_factory(patient_id="p4694", age=70, sex="F")
    spec = screening_visit_spec("orthopedic_injection", patient, country, np.random.default_rng(1))
    given = {(d["drug_id"], d["dose"]) for d in [*spec["treatment_drugs"], *spec["procedural_sedation"]]}
    assert given == expected
    assert all(drug_id in all_drug_ids() for drug_id, _ in given)
