"""Japan's own chronic follow-up intervals (Issue #5057).

``locale/jp/chronic_followup_interval.yaml`` sets the months between a patient's
routine visits for the conditions the Patient Survey 2023 rates per disease; a
country without the file keeps the shared ``chronic_followup.yaml`` values.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import numpy as np
import pytest

from clinosim.locale.loader import (
    chronic_followup_interval_months,
    chronic_visits_max_per_year,
    load_chronic_followup,
    load_chronic_followup_interval_overrides,
)
from clinosim.modules.population.engine import PopulationRegistry, generate_healthcare_calendar
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def test_japan_sets_its_own_intervals_and_the_us_does_not() -> None:
    jp = load_chronic_followup_interval_overrides("JP")
    assert jp["I10"] == 1  # Issue #5062: diagnosed patients are seen about monthly
    assert jp["E11.9"] == 1
    assert jp["E78"] == 1 and jp["J44"] == 1
    assert set(load_chronic_followup_interval_overrides("US")) == {"E11.9"}  # Issue #5074: only the sourced code
    assert load_chronic_followup_interval_overrides("US")["E11.9"] == 6
    assert load_chronic_followup_interval_overrides("DE") == {}


def test_every_japanese_code_has_a_shared_schedule() -> None:
    shared = load_chronic_followup()
    assert set(load_chronic_followup_interval_overrides("JP")) <= set(shared)


def test_interval_reads_the_country_value_and_otherwise_the_shared_one() -> None:
    shared = load_chronic_followup()
    assert chronic_followup_interval_months(["I10"], "US") == shared["I10"]["follow_up_interval_months"]
    assert chronic_followup_interval_months(["E11.9"], "US") == 6  # the US guideline value, shared is 3
    assert chronic_followup_interval_months(["E11.9"], "DE") == shared["E11.9"]["follow_up_interval_months"]
    assert chronic_followup_interval_months(["I10"], "JP") == 1
    # a code the country does not list keeps the shared value; the shortest of the patient's codes wins
    assert chronic_followup_interval_months(["M81"], "JP") == shared["M81"]["follow_up_interval_months"]
    assert chronic_followup_interval_months(["M81", "I10"], "JP") == 1


def _chronic_visits(country: str, conditions: list[str], n: int = 60) -> Counter:
    reg = PopulationRegistry()
    for i in range(n):
        p = PersonRecord(
            person_id=f"POP-{i:06d}",
            household_id="HH-000001",
            age=60,
            sex="M",
            date_of_birth=date(1964, 1, 1),
            chronic_conditions=list(conditions),
        )
        reg.persons[p.person_id] = p
    events = generate_healthcare_calendar(reg, year=2024, country=country, rng=np.random.default_rng(11))
    return Counter(e.person_id for e in events if e.event_type == "chronic_visit")


def test_the_yearly_visit_cap_is_japan_only() -> None:
    assert chronic_visits_max_per_year("JP", 6) == 12
    assert chronic_visits_max_per_year("US", 6) == 6


def test_japanese_hypertension_patients_are_seen_more_often_than_us_ones() -> None:
    jp = _chronic_visits("JP", ["I10"])
    us = _chronic_visits("US", ["I10"])
    assert set(jp.values()) == {12}  # 1-month interval: 12 visits a year, the Japanese yearly cap
    assert set(us.values()) == {3}  # shared 4-month interval
