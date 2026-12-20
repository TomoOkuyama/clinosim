"""Issues #4668, #4669: every staged chronic problem states the stage the longitudinal state holds.

#4668: a person who carries a staged problem takes the stage of the first snapshot in the records of the years
before it (every staged code, not only CKD), the HbA1c stage of a diabetes problem included.
#4669: a chronic code added during the run has its stage ladder started in the year it is first on the list, from
the code's own initial distribution, by a draw of the person and the code only.
"""

from __future__ import annotations

import dataclasses
from datetime import date

import numpy as np
import pytest

from clinosim.modules.longitudinal.engine import seed_missing_stages
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.patient.activator import _derive_chronic_conditions, _stage_at_year
from clinosim.seeding import longitudinal_stage_seed
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _person(codes: list[str], history: list[YearSnapshot], *, pid: str = "P-4668") -> PersonRecord:
    return PersonRecord(
        person_id=pid,
        household_id="HH",
        age=70,
        sex="M",
        date_of_birth=date(1954, 6, 1),
        chronic_conditions=codes,
        longitudinal_history=history,
    )


@pytest.mark.parametrize(
    ("code", "stage"),
    [("J44", "GOLD 2"), ("I48", "Permanent"), ("F00", "mild"), ("C34", "II"), ("I25", "CCS II"), ("N18", "CKD G3a")],
)
def test_every_staged_code_takes_the_first_snapshot_stage_before_the_history(code: str, stage: str) -> None:
    person = _person([code], [YearSnapshot(year=2024, chronic_stages={code: stage})])
    assert _stage_at_year(person, code, 2023) == stage
    out = _derive_chronic_conditions(person, np.random.default_rng(0), as_of_year=2023)
    assert out[0].stage == stage


def test_a_code_the_person_does_not_carry_has_no_stage_before_the_history() -> None:
    person = _person(["I10"], [YearSnapshot(year=2024, chronic_stages={"J44": "GOLD 2"})])
    assert _stage_at_year(person, "J44", 2023) == ""


def test_diabetes_hba1c_stage_takes_the_first_snapshot_before_the_history() -> None:
    person = _person(["E11.9"], [YearSnapshot(year=2024, continuous={"hba1c": 7.3})])
    out = _derive_chronic_conditions(person, np.random.default_rng(0), as_of_year=2023)
    assert out[0].stage == "HbA1c 7.3%"


def test_diabetes_stage_between_snapshots_is_the_latest_earlier_one() -> None:
    person = _person(
        ["E11.9"],
        [YearSnapshot(year=2024, continuous={"hba1c": 7.3}), YearSnapshot(year=2026, continuous={"hba1c": 8.1})],
    )
    out = _derive_chronic_conditions(person, np.random.default_rng(0), as_of_year=2025)
    assert out[0].stage == "HbA1c 7.3%"


def _seed(person: PersonRecord, year: int) -> dict[str, str]:
    return seed_missing_stages(
        person.longitudinal_history,
        person_id=person.person_id,
        sex=person.sex,
        date_of_birth=person.date_of_birth,
        age=person.age,
        codes=list(person.chronic_conditions),
        year=year,
        country="US",
    )


def test_a_code_added_during_the_run_gets_a_stage_from_the_year_it_is_first_on_the_list() -> None:
    load_attribute_specs.cache_clear()
    person = _person(["N18"], [YearSnapshot(year=2024, chronic_stages={"J44": "GOLD 2"})])
    written = _seed(person, 2023)
    assert set(written) == {"N18"}
    assert person.longitudinal_history[0].chronic_stages["N18"] == written["N18"]
    assert written["N18"] in load_attribute_specs()["ckd_stage_n18"].body.initial_distribution
    assert _stage_at_year(person, "N18", 2023) == written["N18"]
    assert _stage_at_year(person, "N18", 2024) == written["N18"]


def test_the_seed_is_written_in_the_snapshot_of_the_year_it_enters() -> None:
    person = _person(["J44"], [YearSnapshot(year=2024), YearSnapshot(year=2025)])
    _seed(person, 2025)
    assert "J44" not in person.longitudinal_history[0].chronic_stages
    assert "J44" in person.longitudinal_history[1].chronic_stages


def test_the_seed_depends_on_the_person_and_the_code_only() -> None:
    first = _person(["J44"], [YearSnapshot(year=2024)])
    again = _person(["J44", "I10"], [YearSnapshot(year=2024)])
    assert _seed(first, 2024)["J44"] == _seed(again, 2024)["J44"]
    assert longitudinal_stage_seed("A", "J44") != longitudinal_stage_seed("B", "J44")
    assert longitudinal_stage_seed("A", "J44") != longitudinal_stage_seed("A", "N18")


def test_a_code_that_already_has_a_stage_is_left_alone() -> None:
    person = _person(["J44"], [YearSnapshot(year=2024, chronic_stages={"J44": "GOLD 4"})])
    assert _seed(person, 2024) == {}
    assert person.longitudinal_history[0].chronic_stages["J44"] == "GOLD 4"


def test_an_unstaged_code_or_an_empty_history_writes_nothing() -> None:
    assert _seed(_person(["E66"], [YearSnapshot(year=2024)]), 2024) == {}
    assert _seed(_person(["J44"], []), 2024) == {}


def test_the_seed_draws_no_shared_stream() -> None:
    """Only the person-scoped generator is used: the same call twice leaves the result unchanged."""
    a = _person(["F00"], [YearSnapshot(year=2024)])
    b = dataclasses.replace(a, longitudinal_history=[YearSnapshot(year=2024)])
    assert _seed(a, 2024) == _seed(b, 2024)
