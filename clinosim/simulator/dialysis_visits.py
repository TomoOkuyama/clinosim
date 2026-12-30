"""Schedules the outpatient hemodialysis sessions of a person on maintenance dialysis: three visits a week on one of
the weekday patterns, chosen from the person id.

Each session is a `dialysis_visit` calendar event dispatched like the chemotherapy cycle visits; a session that
falls in an inpatient stay is not held. The schedule draws no random numbers.

A person marked as on maintenance dialysis (``modules/patient/dialysis_marker``)
attends the ``dialysis_session`` protocol on its weekly schedule
(``recurring_schedule`` of ``modules/encounter/reference_data/dialysis_session.yaml``:
three visits a week on one of the weekday patterns, the pattern chosen from the
person id). The schedule is a calendar of ``dialysis_visit`` events, one per
session, in the same form as the chemotherapy cycle visits; each is dispatched
by ``phases/_healthcare_calendar.py``. A session that falls in an inpatient
stay is not held (the stay replaces it). The schedule draws no randomness.

Background: see Issue #4645 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from clinosim.determinism import sha_index
from clinosim.locale.loader import load_ambulatory_visit_length
from clinosim.modules.encounter.protocol import load_encounter_condition, protocol_min_age, recurring_schedule
from clinosim.modules.patient.dialysis_marker import mark_from_stage_history
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator._scheduling_thresholds import (
    MIN_OUTPATIENT_MINUTE_JITTER,
    OUTPATIENT_CALENDAR_VISIT_HOUR,
    OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE,
)
from clinosim.types.population import LifeEvent

if TYPE_CHECKING:
    from clinosim.simulator._dispatch import InpatientStayIndex

DIALYSIS_VISIT_EVENT = "dialysis_visit"
DIALYSIS_PROTOCOL = "dialysis_session"
_PATTERN_SALT = "simulator.dialysis_visits.weekday_pattern.v1"


def weekday_pattern(person_id: str) -> list[int]:
    """The weekdays (Monday 0) the person's sessions fall on: one of the
    protocol's patterns, chosen from the person id."""
    patterns = recurring_schedule(DIALYSIS_PROTOCOL).weekday_patterns
    return patterns[sha_index(f"{_PATTERN_SALT}|{person_id}", len(patterns))]


def session_days(person_id: str, year: int) -> list[date]:
    """Every session day of ``year`` on the person's weekday pattern."""
    pattern = set(weekday_pattern(person_id))
    first = date(year, 1, 1)
    return [d for i in range(366) if (d := first + timedelta(days=i)).year == year and d.weekday() in pattern]


def dialysis_visit_events(persons: Any, year: int, country: str) -> list[LifeEvent]:
    """The ``dialysis_visit`` events of ``year`` for every person on maintenance
    dialysis in it. A person whose CKD stage history reaches G5 and whose own
    draw selects them is marked here, at the year's calendar, so the year's
    sessions exist before any encounter activates the patient; the sessions
    run the whole calendar year (the stage is a yearly state)."""
    min_age = protocol_min_age(load_encounter_condition(DIALYSIS_PROTOCOL)) or 0
    events: list[LifeEvent] = []
    for person in persons:
        dob = getattr(person, "date_of_birth", None)
        age = year - dob.year if dob is not None and hasattr(dob, "year") else int(person.age)
        if age < min_age or not person.is_in_population_during(date(year, 1, 1), date(year, 12, 31)):
            continue
        if not mark_from_stage_history(person, year, country):
            continue
        events.extend(
            LifeEvent(
                person_id=person.person_id,
                event_type=DIALYSIS_VISIT_EVENT,
                event_date=day,
                severity=0.0,
                condition_type="chronic_followup",
                disease_id=DIALYSIS_PROTOCOL,
                encounter_type="outpatient",
                protocol_source=DIALYSIS_PROTOCOL,
            )
            for day in session_days(person.person_id, year)
        )
    return events


def outpatient_session_start(master_seed: int, person_id: str, day: date) -> datetime:
    """The start of the outpatient session of ``day``: ``OUTPATIENT_CALENDAR_VISIT_HOUR``
    plus the minute the calendar draws for the ``dialysis_visit`` event of that
    day (``phases/_healthcare_calendar.dispatch_calendar_event`` takes the first
    draw of the event's own stream; Issue #4662). Read by the inpatient stay, which
    decides from it whether the stay replaces that day's session. Draws from a
    stream of its own, so no stream moves."""
    key = f"{person_id}|{day.isoformat()}|{DIALYSIS_VISIT_EVENT}|{DIALYSIS_PROTOCOL}"
    rng = derive_phase_rng(master_seed, PHASE_OUTPATIENT_CAL, key)
    minute = int(rng.integers(MIN_OUTPATIENT_MINUTE_JITTER, OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE))
    return datetime(day.year, day.month, day.day, OUTPATIENT_CALENDAR_VISIT_HOUR, minute)


def session_overlaps_stay(
    stays: InpatientStayIndex, patient_records: list, person_id: str, start: datetime, country: str
) -> bool:
    """Whether an inpatient stay covers the session starting at ``start``,
    at its start or at the longest session's end. No RNG."""
    longest = int(load_ambulatory_visit_length(country)["visit_types"][DIALYSIS_PROTOCOL]["max"])
    return any(
        stays.active_at(patient_records, person_id, when) is not None
        for when in (start, start + timedelta(minutes=longest))
    )
