"""Issue #4686: an implied hypertension or diabetes problem states its stage in every later record.

A chronic code added to the problem list during a run (an implied comorbidity of an admission) has no entry in the
yearly snapshots drawn before. ``seed_missing_stages`` also seeds the two staged problems that are not a Markov
ladder: the HbA1c latent of a diabetes problem (the year it joins the list) and the stage of an implied ``I10``
(the same ``_generate_stage`` distribution the activation draws from). Both come from the generator the seed already
makes for the person and the code.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.modules.longitudinal.engine import seed_missing_stages
from clinosim.modules.patient.activator import _derive_chronic_conditions, _stage_at_year, chronic_stage_at_year
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _person(codes: list[str], history: list[YearSnapshot], *, pid: str = "P-4686", age: int = 70) -> PersonRecord:
    return PersonRecord(
        person_id=pid,
        household_id="HH",
        age=age,
        sex="M",
        date_of_birth=date(2024 - age, 6, 1),
        chronic_conditions=codes,
        longitudinal_history=history,
    )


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


def test_diabetes_added_after_the_first_snapshot_has_an_hba1c_stage_in_every_record() -> None:
    person = _person(["E11.9"], [YearSnapshot(year=2023), YearSnapshot(year=2024)])
    written = _seed(person, 2024)
    assert "hba1c" in written
    assert "hba1c" not in person.longitudinal_history[0].continuous
    seeded = person.longitudinal_history[1].continuous["hba1c"]
    assert 4.5 <= seeded <= 14.0
    for year in (2024, 2025):
        out = _derive_chronic_conditions(person, np.random.default_rng(0), as_of_year=year)
        assert out[0].stage == f"HbA1c {seeded:.1f}%"
        assert chronic_stage_at_year(person, "E11", year) == out[0].stage


def test_diabetes_in_a_child_gets_no_hba1c() -> None:
    person = _person(["E10.9"], [YearSnapshot(year=2024)], age=10)
    assert "hba1c" not in _seed(person, 2024)
    assert "hba1c" not in person.longitudinal_history[0].continuous


def test_an_existing_hba1c_is_left_alone() -> None:
    person = _person(["E11.9"], [YearSnapshot(year=2024, continuous={"hba1c": 7.3})])
    assert _seed(person, 2024) == {}
    assert person.longitudinal_history[0].continuous["hba1c"] == 7.3


def test_implied_hypertension_states_a_stage_from_the_activation_distribution() -> None:
    person = _person(["I10"], [YearSnapshot(year=2024)])
    written = _seed(person, 2024)
    assert written["I10"] in {"Stage 1", "Stage 2"}
    assert _stage_at_year(person, "I10", 2024) == written["I10"]
    assert _stage_at_year(person, "I10", 2025) == written["I10"]
    out = _derive_chronic_conditions(person, np.random.default_rng(0), as_of_year=2025)
    assert out[0].stage == written["I10"]


def test_hypertension_stage_covers_both_stages_across_people() -> None:
    stages = set()
    for i in range(60):
        person = _person(["I10"], [YearSnapshot(year=2024)], pid=f"P-{i}")
        stages.add(_seed(person, 2024)["I10"])
    assert stages == {"Stage 1", "Stage 2"}


def test_the_seed_is_deterministic_for_the_same_person() -> None:
    first = _person(["I10", "E11.9"], [YearSnapshot(year=2024)])
    again = _person(["I10", "E11.9"], [YearSnapshot(year=2024)])
    assert _seed(first, 2024) == _seed(again, 2024)
    assert first.longitudinal_history[0].continuous == again.longitudinal_history[0].continuous


def test_a_hypertension_stage_already_in_a_snapshot_is_left_alone() -> None:
    person = _person(["I10"], [YearSnapshot(year=2024, chronic_stages={"I10": "Stage 2"})])
    assert _seed(person, 2024) == {}
    assert person.longitudinal_history[0].chronic_stages["I10"] == "Stage 2"


def test_hba1c_lab_follows_one_series_across_the_years_of_a_person_with_diabetes() -> None:
    from clinosim.modules.physiology.engine import hba1c_latent_at

    person = _person(["E11.9"], [YearSnapshot(year=2024, continuous={"hba1c": 7.3})])
    assert hba1c_latent_at(person, date(2023, 6, 1)) == 7.3
    assert hba1c_latent_at(person, date(2024, 6, 1)) == 7.3


def test_hba1c_latent_is_not_read_for_a_record_without_diabetes() -> None:
    from clinosim.modules.physiology.engine import HBA1C_NONDM_BASE, _add_hba1c
    from clinosim.types.clinical import PhysiologicalState

    state = PhysiologicalState(patient_id="P")
    labs: dict[str, float] = {}
    _add_hba1c(labs, state, 40, False, None, 9.5)
    assert labs["HbA1c"] < 6.0 and labs["HbA1c"] >= HBA1C_NONDM_BASE
    labs = {}
    _add_hba1c(labs, state, 40, True, None, 9.5)
    assert labs["HbA1c"] == 9.5
