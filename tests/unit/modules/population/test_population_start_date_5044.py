"""Issue #5044: the population is built for the first day of the window.

A person's stored age is their age on the start date, so the age-dependent
generation decisions agree with the age a FHIR consumer computes from
``birthDate`` and the event date."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.age_bands import age_in_years
from clinosim.modules.population.engine import generate_population

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("start", [date(2025, 7, 1), date(2024, 1, 1), date(2027, 12, 31), date(2026, 2, 28)])
def test_stored_age_is_the_age_on_the_start_date(start: date) -> None:
    """For a window starting on ``start`` every person's birthDate gives the stored age on that day."""
    reg = generate_population(size=400, country="US", rng=np.random.default_rng(42), start_date=start)
    wrong = [p.person_id for p in reg.persons.values() if age_in_years(p.date_of_birth, start) != p.age]
    assert not wrong, wrong[:5]


def test_another_start_year_shifts_the_birth_dates() -> None:
    """The same seed for a window one year later gives the same ages and birth months one year later."""
    early = generate_population(size=200, country="US", rng=np.random.default_rng(3), start_date=date(2024, 7, 1))
    late = generate_population(size=200, country="US", rng=np.random.default_rng(3), start_date=date(2025, 7, 1))
    for pid, a in early.persons.items():
        b = late.persons[pid]
        assert b.age == a.age
        assert b.date_of_birth.year == a.date_of_birth.year + 1
        assert b.date_of_birth.month == a.date_of_birth.month


def test_longitudinal_history_starts_in_the_start_year() -> None:
    """The initial snapshot carries the year of the start date."""
    reg = generate_population(size=30, country="US", rng=np.random.default_rng(1), start_date=date(2026, 3, 1))
    assert {p.longitudinal_history[0].year for p in reg.persons.values()} == {2026}


def test_default_start_is_the_default_window_start() -> None:
    """Without ``start_date`` the start of the default ``SimulatorConfig`` window is used."""
    from clinosim.types.config import SimulatorConfig

    start = date.fromisoformat(SimulatorConfig().time_range[0])
    reg = generate_population(size=100, country="US", rng=np.random.default_rng(5))
    assert all(age_in_years(p.date_of_birth, start) == p.age for p in reg.persons.values())
