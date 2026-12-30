"""Yearly calendar visits of a person with a fixed attribute: a current smoker attends smoking
cessation and a person with knee osteoarthritis (M17) attends orthopedic injection, with the
probability of the protocol's schedule, drawn as a hash of the person, protocol and year so no
random stream moves. It adds those visits to the generated calendar.

A current smoker attends ``smoking_cessation`` and a person with knee
osteoarthritis (M17) attends ``orthopedic_injection`` with the probability of
the protocol's ``condition_schedule``. Both draws are hashes of the person, the
protocol and the year, so no random stream moves: a person without the
attribute, and every other event of the calendar, is unchanged.

See Issue #4679.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from clinosim import determinism
from clinosim.fired_counters import count
from clinosim.modules.encounter.protocol import ConditionSchedule, condition_schedule
from clinosim.types.population import LifeEvent

CONDITION_VISIT_PROTOCOLS: tuple[str, ...] = ("smoking_cessation", "orthopedic_injection")
"""Protocols the calendar schedules by a person's attribute, in emit order."""

_SALT = "clinosim:condition-visit:v1"


def _has_trigger(schedule: ConditionSchedule, person: Any) -> bool:
    if schedule.smoking_status is not None:
        return str(getattr(person, "smoking_status", "")) == schedule.smoking_status
    return schedule.chronic_condition in (getattr(person, "chronic_conditions", None) or [])


def _drawn_date(protocol_id: str, person_id: str, year: int, probability: float) -> date | None:
    """The day of ``year`` the person's own draw gives the visit, ``None`` when
    the draw does not select the year."""
    salt = f"{_SALT}|{protocol_id}|{person_id}|{year}"
    if determinism.sha_quantile(salt) >= probability:
        return None
    days = (date(year + 1, 1, 1) - date(year, 1, 1)).days
    return date(year, 1, 1) + timedelta(days=int(determinism.sha_quantile(salt, byte_offset=8) * days))


def condition_visit_date(protocol_id: str, person_id: str, year: int, age: int, country: str) -> date | None:
    """The visit day of ``year`` for a person aged ``age`` then who meets the protocol's trigger,
    ``None`` when none is held. A day closer than ``min_interval_days`` to the
    previous year's visit moves to the first allowed day; one that then leaves
    the year is not held."""
    schedule = condition_schedule(protocol_id)
    day = _drawn_date(protocol_id, person_id, year, schedule.probability_for(country, age))
    if day is None or not schedule.min_interval_days:
        return day
    previous = _drawn_date(protocol_id, person_id, year - 1, schedule.probability_for(country, age - 1))
    if previous is not None:
        day = max(day, previous + timedelta(days=schedule.min_interval_days))
    return day if day.year == year else None


def condition_visit_events(person: Any, year: int, age: int, country: str) -> list[LifeEvent]:
    """The attribute-triggered visits of ``person`` in ``year`` (``age`` is the
    age in that year; ``country`` picks the country's own yearly chance, Issue #4694)."""
    events: list[LifeEvent] = []
    for protocol_id in CONDITION_VISIT_PROTOCOLS:
        schedule = condition_schedule(protocol_id)
        if age < schedule.min_age or not _has_trigger(schedule, person):
            continue
        day = condition_visit_date(protocol_id, person.person_id, year, age, country)
        if day is None:
            continue
        count(f"population.condition_visit.{protocol_id}")
        events.append(
            LifeEvent(
                person_id=person.person_id,
                event_type="protocol_visit",
                event_date=day,
                severity=0.0,
                condition_type="chronic_followup",
                disease_id=protocol_id,
                encounter_type="outpatient",
                protocol_source=f"encounter:{protocol_id}",
            )
        )
    return events
