"""Deaths are drawn for whole years, so the end date never reaches the draw."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.population import aging, person_init
from clinosim.modules.population.aging import advance_population
from clinosim.modules.population.engine import PopulationRegistry
from clinosim.modules.population.vital_status import known_death_date
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _person(pid: str, dob: date) -> PersonRecord:
    return PersonRecord(person_id=pid, household_id=f"H-{pid}", age=60, sex="M", date_of_birth=dob)


def test_last_year_exposure_runs_to_december_31(monkeypatch) -> None:
    seen: list[tuple[date, date]] = []
    monkeypatch.setattr(aging, "sample_community_death", lambda *a, exposure, **k: seen.append(exposure))
    reg = PopulationRegistry()
    for i in range(5):
        reg.persons[f"P{i}"] = _person(f"P{i}", date(1965, 3, 1))
    reg.initial_person_ids = set(reg.persons)
    advance_population(reg, 2025, "US", window_start=date(2025, 1, 1), rng=np.random.default_rng(1))
    assert seen and all(hi == date(2025, 12, 31) for _, hi in seen)


def test_window_start_still_bounds_the_start_of_exposure(monkeypatch) -> None:
    seen: list[tuple[date, date]] = []
    monkeypatch.setattr(aging, "sample_community_death", lambda *a, exposure, **k: seen.append(exposure))
    reg = PopulationRegistry()
    reg.persons["P0"] = _person("P0", date(1965, 3, 1))
    reg.initial_person_ids = set(reg.persons)
    advance_population(reg, 2025, "US", window_start=date(2025, 10, 1), rng=np.random.default_rng(1))
    assert seen == [(date(2025, 10, 1), date(2025, 12, 31))]


def test_birth_year_death_exposure_runs_to_december_31(monkeypatch) -> None:
    seen: list[tuple[date, date]] = []
    monkeypatch.setattr(person_init, "sample_community_death", lambda *a, exposure, **k: seen.append(exposure))
    nb = _person("NB", date(2025, 4, 10))
    person_init._sample_birth_year_death(nb, "US", date(2025, 1, 1), np.random.default_rng(1))
    assert seen == [(date(2025, 4, 10), date(2025, 12, 31))]


def test_initialize_newborn_biology_passes_the_window_start_only(monkeypatch) -> None:
    seen: list[tuple[date, date]] = []
    monkeypatch.setattr(person_init, "sample_community_death", lambda *a, exposure, **k: seen.append(exposure))
    config = SimpleNamespace(random_seed=11, country="US", time_range=("2024-01-01", "2024-02-29"))
    nb = _person("NB", date(2024, 2, 20))
    person_init.initialize_newborn_biology(nb, config, rng=np.random.default_rng(1))
    assert seen == [(date(2024, 2, 20), date(2024, 12, 31))]


def test_known_death_date_has_no_cutoff() -> None:
    p = _person("P", date(1950, 1, 1))
    p.record_death(date(2025, 9, 1), "community")
    assert known_death_date(p) == date(2025, 9, 1)
    assert known_death_date(_person("Q", date(1950, 1, 1))) is None
