"""The longitudinal history states the hypertension stage of the chronic
condition in every year, and a later activation keeps it (Issue #4764)."""

from __future__ import annotations

from datetime import date

import pytest
from numpy.random import default_rng

from clinosim.locale.loader import load_demographics
from clinosim.modules.longitudinal import advance_one_year, initial_snapshot
from clinosim.modules.patient.activator import activate_patient
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _person(i: int) -> PersonRecord:
    person = PersonRecord(
        person_id=f"POP-{i:06d}",
        household_id="HH-1",
        age=60,
        sex="M",
        date_of_birth=date(1965, 4, 1),
        chronic_conditions=["I10"],
    )
    initial_snapshot(person, 2025, default_rng(i), country="US")
    advance_one_year(person, 2026, default_rng(i + 1), country="US")
    return person


def _stage(patient) -> str:
    return next(c.stage for c in patient.chronic_conditions if c.code == "I10")


def test_history_and_later_activations_state_the_condition_stage() -> None:
    demo = load_demographics("US")
    for i in range(10):
        person = _person(i)
        first = _stage(activate_patient(person, default_rng(i), demo, as_of_year=2025))
        assert [s.chronic_stages.get("I10") for s in person.longitudinal_history] == [first, first]
        assert _stage(activate_patient(person, default_rng(i + 100), demo, as_of_year=2026)) == first
        advance_one_year(person, 2027, default_rng(i + 2), country="US")
        assert person.longitudinal_history[-1].chronic_stages.get("I10") == first
