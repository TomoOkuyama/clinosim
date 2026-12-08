"""Smoking-cessation and knee-injection calendar visits (Issue #4679)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.modules.encounter.protocol import condition_schedule
from clinosim.modules.population._condition_visits import condition_visit_date, condition_visit_events

pytestmark = pytest.mark.unit


def _person(i: int, *, smoking: str = "never", conditions: tuple[str, ...] = ()) -> SimpleNamespace:
    return SimpleNamespace(person_id=f"p4679-{i}", smoking_status=smoking, chronic_conditions=list(conditions))


def _ids(events) -> set[str]:
    return {e.disease_id for e in events}


def test_only_a_current_smoker_gets_the_cessation_visit_at_the_configured_rate() -> None:
    rate = condition_schedule("smoking_cessation").annual_probability
    n = 20000
    smokers = sum(
        "smoking_cessation" in _ids(condition_visit_events(_person(i, smoking="current"), 2024, 40)) for i in range(n)
    )
    assert abs(smokers / n - rate) < 0.01
    for status in ("never", "former"):
        assert not any(condition_visit_events(_person(i, smoking=status), 2024, 40) for i in range(2000))


def test_a_minor_gets_no_visit() -> None:
    assert not any(
        condition_visit_events(_person(i, smoking="current", conditions=("M17",)), 2024, 17) for i in range(2000)
    )


def test_only_m17_gets_the_injection_visit_at_the_configured_rate() -> None:
    rate = condition_schedule("orthopedic_injection").annual_probability
    n = 20000
    hits = sum(
        "orthopedic_injection" in _ids(condition_visit_events(_person(i, conditions=("M17",)), 2024, 60))
        for i in range(n)
    )
    assert abs(hits / n - rate) < 0.01
    assert not any(condition_visit_events(_person(i, conditions=("I10",)), 2024, 60) for i in range(2000))


def test_two_injections_are_never_closer_than_the_interval() -> None:
    gap = condition_schedule("orthopedic_injection").min_interval_days
    assert gap == 90
    seen = 0
    for i in range(5000):
        days = [condition_visit_date("orthopedic_injection", f"p4679-{i}", y) for y in range(2020, 2030)]
        held = [d for d in days if d is not None]
        for a, b in zip(held, held[1:], strict=False):
            assert (b - a).days >= gap
            seen += 1
        assert all(d.year == y for d, y in zip(days, range(2020, 2030), strict=True) if d)
    assert seen > 100


def test_the_draw_is_a_function_of_the_person_alone() -> None:
    a = condition_visit_events(_person(1, smoking="current"), 2024, 40)
    assert a == condition_visit_events(_person(1, smoking="current"), 2024, 40)
    assert all(isinstance(e.timestamp, date) and e.timestamp.year == 2024 for e in a)
