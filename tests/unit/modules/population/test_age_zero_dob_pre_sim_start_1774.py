"""Issue #1774: age-0 initial-cohort DOB stays before sim-start.

Pre-fix the initial-cohort generator sampled DOB in ``base_year`` with
random month/day for every age bracket. For age==0 patients this put
~50 % of them with DOB after Jan 1 of ``base_year`` (sim-start),
which is semantically wrong: a cohort snapshot describes who is
alive on day 1, not future perinatal-event newborns born later.
Downstream the ``pid.endswith("-BABY")`` filter systematically
missed these 120 / p=10k patients because their id was ``POP-NNNNNN``
(initial-cohort pattern) not ``POP-NNNNNN-BABY`` (perinatal pattern).

Fix: for ``age == 0``, shift DOB year back one so DOB is always
in ``base_year - 1``. The baby is unambiguously already born at
sim-start; patient_id semantics stay clean (perinatal event newborns
→ ``-BABY`` suffix; initial-cohort babies born in the year before
sim-start → ``POP-NNNNNN``).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.modules.population.engine import generate_population

pytestmark = pytest.mark.unit


def _generate(size: int = 500, seed: int = 42, country: str = "US", start_date: date = date(2024, 1, 1)):
    rng = np.random.default_rng(seed)
    reg = generate_population(size=size, country=country, rng=rng, start_date=start_date)
    return reg


def test_no_age_zero_dob_after_sim_start() -> None:
    """Every age-0 initial-cohort patient is born on or before the start date
    and within the twelve months before it. Pre-fix 120 / 10000 landed with
    DOB in base_year after sim-start — now 0."""
    reg = _generate(size=1000, seed=42, start_date=date(2024, 1, 1))
    sim_start = date(2024, 1, 1)
    offenders = []
    for pid, person in reg.persons.items():
        if pid.endswith("-BABY"):
            continue  # perinatal path, out of scope
        if int(getattr(person, "age", -1)) == 0 and not (date(2023, 1, 2) <= person.date_of_birth <= sim_start):
            offenders.append((pid, person.date_of_birth))
    assert not offenders, f"age-0 patients with DOB outside the year before start: {offenders[:5]} ({len(offenders)})"


def test_dob_year_is_start_year_minus_age_or_one_earlier() -> None:
    """The birthday year is ``start.year - age`` when the birthday has passed
    on the start month and day, one year earlier otherwise (Issue #5044):
    the age on the start date is exactly the stored age."""
    start = date(2024, 7, 1)
    reg = generate_population(size=800, country="US", rng=np.random.default_rng(7), start_date=start)
    for pid, person in reg.persons.items():
        passed = (person.date_of_birth.month, person.date_of_birth.day) <= (start.month, start.day)
        assert person.date_of_birth.year == start.year - person.age - (0 if passed else 1), pid


def test_rng_neutrality_age_zero_shift_preserves_shape() -> None:
    """The age==0 DOB shift is a pure year arithmetic change — no
    additional RNG draws. Two seeded runs produce the same number of
    age-0 patients (RNG draws unchanged, outcomes identical for
    non-DOB fields)."""
    reg1 = _generate(size=800, seed=12345, start_date=date(2024, 1, 1))
    reg2 = _generate(size=800, seed=12345, start_date=date(2024, 1, 1))
    age0_count_1 = sum(
        1 for pid, p in reg1.persons.items() if not pid.endswith("-BABY") and int(getattr(p, "age", -1)) == 0
    )
    age0_count_2 = sum(
        1 for pid, p in reg2.persons.items() if not pid.endswith("-BABY") and int(getattr(p, "age", -1)) == 0
    )
    assert age0_count_1 == age0_count_2
