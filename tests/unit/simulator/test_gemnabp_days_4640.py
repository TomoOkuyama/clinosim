"""Issue #4640: a GemNabP cycle has chemotherapy visits on Days 1, 8 and 15. The
ABRAXANE label (openFDA set id 24d10449-2936-4cd3-b7db-a7683db721e4), 2.4: "125 mg/m 2
administered as an intravenous infusion over 30-40 minutes on Days 1, 8, and 15 of
each 28-day cycle. Administer gemcitabine immediately after ABRAXANE on Days 1, 8, and
15 of each 28-day cycle", and its 5.1 asks for a blood count "prior to dosing on ...
Days 1, 8, and 15 (for NSCLC and for pancreatic cancer)"."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from clinosim.locale.loader import chemo_orders_of_day, chemo_regimen_days, load_chemo_regimens
from clinosim.modules.population.engine import _chemo_cycle_events
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _gemnabp() -> dict:
    return load_chemo_regimens()["regimens"]["GemNabP"]


def test_each_of_the_three_days_gives_nab_paclitaxel_then_gemcitabine() -> None:
    reg = _gemnabp()
    assert chemo_regimen_days(reg) == [1, 8, 15]
    for day in (1, 8, 15):
        entries = chemo_orders_of_day(reg, day)
        assert [(e.get("drug_name") or e.get("drug_id"), e["dose"], e.get("starts")) for e in entries] == [
            ("Nab-paclitaxel", "125mg/m2", None),
            ("gemcitabine", "1000mg/m2", "after_previous"),
        ]


def test_the_blood_count_precedes_each_dose_day_and_other_regimens_keep_day_one_only() -> None:
    for day in (1, 8, 15):
        spec = chemo_visit_spec("chemo_regimens:GemNabP", 2, day)
        assert spec["labs"] == ["CBC", "ANC"] and "pretreatment" in spec and spec["chemo_day"] == day
    folfox = load_chemo_regimens()["regimens"]["FOLFOX"]
    assert "pretreatment_labs_days" not in folfox
    assert chemo_visit_spec("chemo_regimens:FOLFOX", 1, 2)["labs"] == []


def _person(pid: str) -> PersonRecord:
    return PersonRecord(
        person_id=pid,
        household_id="HH-000001",
        age=66,
        sex="M",
        date_of_birth=date(1958, 1, 1),
        chronic_conditions=["C25"],
    )


def _gemnabp_events(year: int):
    for i in range(300):
        events = _chemo_cycle_events(_person(f"POP-C25-{i:04d}"), year)
        if events and events[0].protocol_source == "chemo_regimens:GemNabP":
            return events
    pytest.fail("no GemNabP assignment in 300 patients")


def test_calendar_emits_days_1_8_15_seven_days_apart_within_the_year() -> None:
    events = _gemnabp_events(2024)
    by_cycle: dict[int, dict[int, date]] = {}
    for e in events:
        by_cycle.setdefault(e.chemo_cycle, {})[e.chemo_day] = e.event_date
    assert by_cycle and {d for c in by_cycle.values() for d in c} == {1, 8, 15}
    for days in by_cycle.values():
        assert days[1].year == 2024 and all(d.year == 2024 for d in days.values())
        if 8 in days:
            assert days[8] == days[1] + timedelta(days=7)
        if 15 in days:
            assert days[15] == days[1] + timedelta(days=14)
    # Only a cycle running into the next year loses its later days, and then its tail only.
    assert sum(1 for c in by_cycle.values() if len(c) < 3) <= 1
    assert max(by_cycle) <= 6  # course_cycles


def test_a_day_past_the_end_of_the_year_is_not_emitted() -> None:
    # A Day 1 on 2024-12-25 would have its Day 8 on 2025-01-01: left to the next year's calendar.
    events = _gemnabp_events(2024)
    assert all(e.event_date.year == 2024 for e in events)
