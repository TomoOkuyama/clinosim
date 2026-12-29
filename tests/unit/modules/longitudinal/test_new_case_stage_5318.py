"""Issue #5318: a chronic kidney disease that begins during the run does not start at kidney failure.

The starting stage mix of a country describes people who have carried the diagnosis for years and includes those on
dialysis. A new case starts in one of the ``new_case_states`` of the stage file.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import numpy as np
import pytest

from clinosim.modules.longitudinal.engine import advance_one_year, initial_snapshot, seed_missing_stages
from clinosim.modules.longitudinal.patterns.markov import MarkovSpec, initial
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

_MILD = {"CKD G1", "CKD G2", "CKD G3a"}


def _person(i: int, codes: list[str]) -> PersonRecord:
    return PersonRecord(
        person_id=f"P-{i}", household_id="HH", age=70, sex="F", date_of_birth=date(1954, 6, 1), chronic_conditions=codes
    )


def _spec(**extra: object) -> MarkovSpec:
    mix = {"A": 0.1, "B": 0.3, "C": 0.6}
    return MarkovSpec(state_name="s", icd_base="X", states=["A", "B", "C"], initial_distribution=mix, **extra)


def test_new_case_keeps_the_proportions_of_the_allowed_stages() -> None:
    rng = np.random.default_rng(1)
    spec = _spec(new_case_states=["A", "B"])
    counts = Counter(initial(rng, spec, new_case=True) for _ in range(8000))
    assert set(counts) == {"A", "B"}
    assert abs(counts["B"] / 8000 - 0.75) < 0.02
    assert "C" in {initial(rng, spec) for _ in range(50)}  # a disease the person already has


def test_new_case_draws_one_number_like_any_first_stage() -> None:
    a, b = np.random.default_rng(3), np.random.default_rng(3)
    initial(a, _spec(new_case_states=["A"]), new_case=True)
    initial(b, _spec())
    assert a.random() == b.random()


@pytest.mark.parametrize("states", [["D"], ["A", "D"]])
def test_new_case_states_must_be_stages(states: list[str]) -> None:
    with pytest.raises(ValueError, match="unknown stages"):
        _spec(new_case_states=states)


@pytest.mark.parametrize("country", ["JP", "US"])
def test_ckd_that_begins_during_the_run_starts_mild(country: str) -> None:
    stages = Counter()
    for i in range(300):
        person = _person(i, [])
        initial_snapshot(person, 2024, np.random.default_rng(i), country=country)
        person.chronic_conditions.append("N18")
        stages[advance_one_year(person, 2025, np.random.default_rng(i), country=country).chronic_stages["N18"]] += 1
    assert set(stages) == _MILD


@pytest.mark.parametrize("country", ["JP", "US"])
def test_ckd_that_joins_with_an_admission_starts_mild(country: str) -> None:
    stages = Counter()
    for i in range(300):
        written = seed_missing_stages(
            [YearSnapshot(year=2024)],
            person_id=f"P-{i}",
            sex="F",
            date_of_birth=date(1954, 6, 1),
            age=70,
            codes=["N18"],
            year=2024,
            country=country,
        )
        stages[written["N18"]] += 1
    assert set(stages) == _MILD


def test_ckd_present_at_the_start_keeps_the_mix_of_the_country() -> None:
    stages = Counter()
    for i in range(400):
        person = _person(i, ["N18"])
        stages[initial_snapshot(person, 2024, np.random.default_rng(i), country="JP").chronic_stages["N18"]] += 1
    assert abs(stages["CKD G5"] / 400 - 0.60) < 0.08
