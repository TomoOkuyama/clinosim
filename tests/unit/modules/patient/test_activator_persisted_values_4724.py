"""The yearly activation reads the values a person already holds and draws nothing for them."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.determinism import default_rng
from clinosim.locale.loader import load_demographics
from clinosim.modules.patient.activator import activate_patient
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _person(**kw) -> PersonRecord:
    return PersonRecord(
        person_id="POP-004724",
        household_id="HH-1",
        age=52,
        sex="F",
        date_of_birth=date(1974, 3, 14),
        family_name="Smith",
        given_name="Ann",
        phone_home="555-0100",
        **kw,
    )


def test_persisted_race_and_ethnicity_are_read_whatever_the_stream() -> None:
    demo = load_demographics("US")
    race = sorted(demo["race_distribution"])[0]
    ethnicity = sorted(demo["ethnicity_distribution"])[0]
    for seed in range(25):
        p = activate_patient(_person(race=race, ethnicity=ethnicity), default_rng(seed), demo)
        assert (p.race, p.ethnicity) == (race, ethnicity)


def test_persisted_race_costs_the_stream_no_draw() -> None:
    """With race, ethnicity, contact and marital status already on the person, the
    activation draws fewer values from its stream than for a person without them."""
    demo = load_demographics("US")
    held = _person(race=sorted(demo["race_distribution"])[0], ethnicity=sorted(demo["ethnicity_distribution"])[0])
    fresh = _person()
    a, b = default_rng(5), default_rng(5)
    activate_patient(held, a, demo)
    activate_patient(fresh, b, demo)
    # the person without a race draws race and ethnicity from the stream, so the
    # two streams end at different positions
    assert a.random() != b.random()
