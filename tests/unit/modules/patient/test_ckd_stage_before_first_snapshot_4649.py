"""Issue #4649: a CKD problem states its stage in the records of the years before the first longitudinal snapshot.

The snapshot of a run is seeded at the population's base year; a window that starts earlier has records in
years the history does not cover. A person who already carried the CKD (``N18``) problem takes the stage of the
first snapshot there (the forward clamp), instead of the empty stage that read as "stage unavailable".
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
    chronic_first_year: dict[str, int] = field(default_factory=dict)
    date_of_birth: date = date(1960, 1, 1)
    person_id: str = "P-4649"


def test_ckd_on_list_in_an_earlier_year_takes_the_first_snapshot_stage():
    person = _Person([_Snap(2024, {"N18": "CKD G5"})], chronic_first_year={"N18": 2023})
    assert _stage_at_year(person, "N18", 2023) == "CKD G5"
    assert _stage_at_year(person, "N18", 2024) == "CKD G5"


def test_ckd_first_on_the_list_after_the_year_stays_unstaged():
    """An incident CKD of 2024 is not on the list in 2023: no stage then."""
    person = _Person([_Snap(2024, {"N18": "CKD G3a"})], chronic_first_year={"N18": 2024})
    assert _stage_at_year(person, "N18", 2023) == ""


def test_person_without_a_tracked_list_is_unchanged():
    person = _Person([_Snap(2024, {"N18": "CKD G3a"})])
    assert _stage_at_year(person, "N18", 2023) == ""


def test_other_staged_codes_keep_the_pre_scope_guard():
    person = _Person([_Snap(2024, {"J44": "GOLD 2"})], chronic_first_year={"J44": 2023})
    assert _stage_at_year(person, "J44", 2023) == ""
