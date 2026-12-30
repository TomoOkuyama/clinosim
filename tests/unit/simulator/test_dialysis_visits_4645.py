"""Issue #4645: the outpatient hemodialysis visits of a patient on maintenance dialysis."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.encounter.protocol import recurring_schedule
from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.simulator.dialysis_visits import (
    DIALYSIS_PROTOCOL,
    DIALYSIS_VISIT_EVENT,
    dialysis_visit_events,
    session_days,
    session_overlaps_stay,
    weekday_pattern,
)
from clinosim.simulator.phases._healthcare_calendar import dispatch_calendar_event
from clinosim.types.population import LifeEvent
from tests.unit.simulator.test_no_visit_during_stay_2996 import _stay

pytestmark = pytest.mark.unit


class _Person:
    """A person with a CKD stage history; ``stage`` is the stage of every year."""

    def __init__(self, pid: str, stage: str = "CKD G5", dob: date = date(1950, 3, 1), marked: bool = False) -> None:
        self.person_id = pid
        self.age = 70
        self.date_of_birth = dob
        self.chronic_conditions = ["N18.5"] if stage else []
        self.maintenance_dialysis = marked
        self.longitudinal_history = [SimpleNamespace(year=y, chronic_stages={"N18": stage}) for y in (2023, 2024)]

    def is_in_population_during(self, start: date, end: date) -> bool:
        return True


@pytest.fixture(autouse=True)
def _everyone_drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("clinosim.modules.patient.dialysis_marker.is_drawn_for_dialysis", lambda pid, country: True)


def test_the_protocol_states_three_visits_a_week() -> None:
    schedule = recurring_schedule(DIALYSIS_PROTOCOL)
    assert schedule.visits_per_week == 3
    assert all(len(p) == 3 for p in schedule.weekday_patterns)


def test_every_week_has_three_sessions_on_the_persons_weekdays() -> None:
    days = session_days("P-1", 2024)
    pattern = set(weekday_pattern("P-1"))
    assert all(d.year == 2024 and d.weekday() in pattern for d in days)
    # 2024 has 366 days = 52 weeks + 2 days (Mon, Tue): 156 sessions + those in the extra days.
    assert len(days) in (156, 157, 158)
    by_week: dict[tuple[int, int], int] = {}
    for d in days:
        by_week[d.isocalendar()[:2]] = by_week.get(d.isocalendar()[:2], 0) + 1
    full_weeks = [n for (y, w), n in by_week.items() if 1 < w < 52]
    assert set(full_weeks) == {3}


def test_the_pattern_is_the_persons_own_and_stable() -> None:
    assert weekday_pattern("P-1") == weekday_pattern("P-1")
    assert {tuple(weekday_pattern(f"P-{i}")) for i in range(40)} == {
        tuple(p) for p in recurring_schedule(DIALYSIS_PROTOCOL).weekday_patterns
    }


def test_a_g5_person_gets_the_years_sessions_and_is_marked() -> None:
    person = _Person("P-1")
    events = dialysis_visit_events([person], 2024, "US")
    assert person.maintenance_dialysis is True
    assert {e.event_type for e in events} == {DIALYSIS_VISIT_EVENT}
    assert [e.event_date for e in events] == session_days("P-1", 2024)
    assert {(e.disease_id, e.protocol_source, e.encounter_type) for e in events} == {
        (DIALYSIS_PROTOCOL, DIALYSIS_PROTOCOL, "outpatient")
    }


def test_a_person_not_on_dialysis_has_no_sessions() -> None:
    not_g5 = _Person("P-2", stage="CKD G3")
    no_ckd = _Person("P-3", stage="")
    assert dialysis_visit_events([not_g5, no_ckd], 2024, "US") == []
    assert not_g5.maintenance_dialysis is False


def test_an_unselected_g5_person_has_no_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("clinosim.modules.patient.dialysis_marker.is_drawn_for_dialysis", lambda pid, country: False)
    assert dialysis_visit_events([_Person("P-4")], 2024, "US") == []


def test_a_minor_has_no_sessions() -> None:
    assert dialysis_visit_events([_Person("P-5", dob=date(2015, 1, 1))], 2024, "US") == []


def test_the_marker_is_sticky_across_a_later_stage() -> None:
    person = _Person("P-6", stage="CKD G4", marked=True)
    assert dialysis_visit_events([person], 2024, "US")


def test_a_stay_covering_the_session_start_or_end_replaces_it() -> None:
    records = [_stay("P1", datetime(2024, 5, 6, 8, 0), datetime(2024, 5, 9, 11, 0))]
    index = InpatientStayIndex()
    assert session_overlaps_stay(index, records, "P1", datetime(2024, 5, 7, 9, 30), "US")
    assert not session_overlaps_stay(index, records, "P1", datetime(2024, 5, 10, 9, 30), "US")
    # Admitted during the longest session (5 hours from 09:30, to 14:30).
    later = [_stay("P1", datetime(2024, 5, 10, 13, 0), datetime(2024, 5, 14, 11, 0))]
    assert session_overlaps_stay(InpatientStayIndex(), later, "P1", datetime(2024, 5, 10, 9, 30), "US")


class _CtxPerson:
    person_id = "P1"

    def is_in_population_at(self, when) -> bool:
        return True


def test_dispatch_holds_no_session_during_a_stay() -> None:
    records = [_stay("P1", datetime(2024, 6, 10, 9, 0), datetime(2024, 6, 15, 10, 0))]
    ctx = SimpleNamespace(
        population=SimpleNamespace(get_person=lambda pid: _CtxPerson()),
        patient_records=records,
        inpatient_stays=InpatientStayIndex(),
        visit_day_spans={},
        master_seed=42,
        config=SimpleNamespace(country="US"),
    )
    event = LifeEvent(
        person_id="P1", event_type=DIALYSIS_VISIT_EVENT, event_date=date(2024, 6, 12), disease_id=DIALYSIS_PROTOCOL
    )
    assert dispatch_calendar_event(event, ctx) is None
    assert len(records) == 1
