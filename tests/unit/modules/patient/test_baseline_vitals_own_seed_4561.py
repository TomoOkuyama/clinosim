"""Issue #4561: a person's baseline vital signs come from a stream of their own.

The yearly profile of a person is activated from one per-person stream that draws
the height, the physiological profile, the chronic-condition expansion and then
the baseline vitals. A condition added between two years used to move every
baseline vital of the later profile; the vitals are now drawn from
``seeding.baseline_vitals_seed(master_seed, person_id)``, so only the age
formula and the lifts of the conditions change them.
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_demographics
from clinosim.modules.patient.activator import activate_patient
from clinosim.seeding import baseline_vitals_seed
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

_FIELDS = ("temperature", "heart_rate", "systolic_bp", "diastolic_bp", "respiratory_rate", "spo2")


def _vitals(conditions: list[str], *, person_id="P-4561", master_seed=42, stream_seed=1, country="US"):
    person = PersonRecord(
        person_id=person_id,
        household_id="H",
        age=52,
        sex="M",
        date_of_birth=date(1973, 1, 1),
        chronic_conditions=list(conditions),
    )
    profile = activate_patient(
        person, determinism.default_rng(stream_seed), load_demographics(country), master_seed=master_seed
    )
    return tuple(getattr(profile.baseline_vitals, f) for f in _FIELDS)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_condition_added_between_years_leaves_the_baseline_vitals(country: str) -> None:
    """Conditions with no vital lift (diabetes, then CKD and depression added)
    leave the vitals of the person untouched, whatever the draws of the condition
    expansion consumed from the activation stream."""
    for stream_seed in range(20):
        one = _vitals(["E11"], stream_seed=stream_seed, country=country)
        three = _vitals(["E11", "N18.3", "F32"], stream_seed=stream_seed, country=country)
        assert one == three


def test_the_vitals_do_not_depend_on_the_activation_stream() -> None:
    assert _vitals(["E11"], stream_seed=1) == _vitals(["E11"], stream_seed=2)


def test_the_vitals_follow_the_person_and_the_run_seed() -> None:
    base = _vitals([])
    assert _vitals([]) == base
    assert _vitals([], person_id="P-other") != base
    assert _vitals([], master_seed=43) != base


def test_the_condition_lift_still_applies_on_the_baseline() -> None:
    """Hypothyroidism lowers the heart rate by the lift of the yaml, on the
    same baseline."""
    plain = _vitals([])
    hypo = _vitals(["E03"])
    assert hypo[1] < plain[1]
    assert hypo[:1] + hypo[2:] == plain[:1] + plain[2:]


def test_the_seed_is_stable_and_in_range() -> None:
    seed = baseline_vitals_seed(42, "P-1")
    assert seed == baseline_vitals_seed(42, "P-1")
    assert 0 <= seed < 2**32
    assert seed != baseline_vitals_seed(42, "P-2")
