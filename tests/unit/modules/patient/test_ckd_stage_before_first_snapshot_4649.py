"""Issues #4649, #4668: a staged problem states its stage in the records before the first longitudinal snapshot.

The snapshot of a run is seeded at the population's base year; a window that starts earlier has records in
years the history does not cover. A person who already carried the problem takes the stage of the first
snapshot there (the forward clamp), instead of the empty stage that read as "stage unavailable".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pytest

from clinosim.modules.patient.activator import _stage_at_year

pytestmark = pytest.mark.unit


@dataclass
class _Snap:
    year: int
    chronic_stages: dict[str, str] = field(default_factory=dict)


@dataclass
class _Person:
    longitudinal_history: list[_Snap]
    chronic_conditions: list[str] = field(default_factory=list)
    date_of_birth: date = date(1960, 1, 1)
    person_id: str = "P-4649"


def test_ckd_carried_takes_the_first_snapshot_stage():
    person = _Person([_Snap(2024, {"N18": "CKD G5"})], chronic_conditions=["N18"])
    assert _stage_at_year(person, "N18", 2023) == "CKD G5"
    assert _stage_at_year(person, "N18", 2024) == "CKD G5"


def test_ckd_not_carried_stays_unstaged_before_the_first_snapshot():
    """A person who does not carry the problem has no stage before the history."""
    person = _Person([_Snap(2024, {"N18": "CKD G3a"})], chronic_conditions=["I10"])
    assert _stage_at_year(person, "N18", 2023) == ""


def test_person_without_a_problem_list_is_unchanged():
    person = _Person([_Snap(2024, {"N18": "CKD G3a"})])
    assert _stage_at_year(person, "N18", 2023) == ""
