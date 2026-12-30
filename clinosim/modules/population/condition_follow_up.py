"""The return visit of a calendar visit: a protocol whose ``condition_schedule`` has a ``follow_up``
(smoking cessation) brings the person back once, a few weeks after a visit that was held.

Issue #4692."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from clinosim import determinism
from clinosim.fired_counters import count
from clinosim.locale.clinic_calendar import clinic_visit_day
from clinosim.modules.encounter.protocol import condition_schedule, load_encounter_condition
from clinosim.types.population import LifeEvent

_SALT = "clinosim:condition-visit-follow-up:v1"

FOLLOW_UP_CONDITION_TYPE = "protocol_followup"
"""``condition_type`` of the return visit of a calendar visit: it runs the protocol's visit without the
prescription of the first visit."""


def condition_follow_up_event(visit: LifeEvent, visit_day: date, country: str) -> LifeEvent | None:
    """The return visit of the calendar visit ``visit`` held on ``visit_day``, on a clinic day of ``country``.
    ``None`` when the protocol has none, when ``visit`` is itself a return visit, or when the person does not
    attend. Called after the visit is held, so there is no return from a visit that did not happen; the draws
    are hashes of the person, protocol and visit day, so no random stream moves."""
    if visit.condition_type == FOLLOW_UP_CONDITION_TYPE:
        return None
    if not load_encounter_condition(visit.disease_id).get("condition_schedule"):
        return None
    follow_up = condition_schedule(visit.disease_id).follow_up
    if follow_up is None:
        return None
    salt = f"{_SALT}|{visit.disease_id}|{visit.person_id}|{visit_day.isoformat()}"
    if determinism.sha_quantile(salt) >= follow_up.attendance:
        return None
    span = follow_up.max_days - follow_up.min_days + 1
    due = visit_day + timedelta(days=follow_up.min_days + int(determinism.sha_quantile(salt, byte_offset=8) * span))
    count(f"population.condition_visit.{visit.disease_id}.follow_up")
    return replace(
        visit,
        event_date=clinic_visit_day(due, country, keep_year=False),
        condition_type=FOLLOW_UP_CONDITION_TYPE,
    )
