"""Generates the pre-operative assessment visit that precedes an elective admission: one outpatient visit a few days
(`min_lead_days` to `max_lead_days` of the protocol) before the admission, on the latest clinic day not after the
drawn day.

A scheduled admission (a disease whose protocol has ``admission_route: elective``) is booked months ahead by the
forward loop, which queues the visit on its own day beside the admission, so the visit does not depend on the run
reaching the admission (Issue #5211). The visit is dispatched like any calendar visit (its own workup, the
inpatient-stay and population checks). The admission then orders only the tests the visit has not resulted (the
protocol's ``preoperative_result_reuse``). The visit is not held when it would fall before the start of the window,
or when a stay or a day off keeps the patient from the clinic on a day before the admission; it stays held when the
admission later does not take place.

Background: see Issue #4681 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import numpy as np

from clinosim.fired_counters import count
from clinosim.locale.clinic_calendar import is_clinic_day
from clinosim.modules.encounter.protocol import preadmission_schedule
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.types.encounter import OrderType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.population import LifeEvent

if TYPE_CHECKING:
    from clinosim.simulator.phases._forward_loop import ForwardContext

PREOPERATIVE_PROTOCOL = "preoperative_assessment"
_MAX_BACK_DAYS = 14


def preoperative_visit_day(rng: np.random.Generator, admission_day: date, country: str) -> date | None:
    """The clinic day of the visit before an admission on ``admission_day``,
    ``None`` when the person does not attend. The day is at least one day
    before the admission; ``rng`` is the visit's outpatient-calendar stream."""
    schedule = preadmission_schedule(PREOPERATIVE_PROTOCOL)
    if rng.random() >= schedule.attendance:
        return None
    lead = int(rng.integers(schedule.min_lead_days, schedule.max_lead_days + 1))
    day = admission_day - timedelta(days=lead)
    for _ in range(_MAX_BACK_DAYS):
        if is_clinic_day(day, country):
            return day
        day -= timedelta(days=1)
    return None


def reusable_tests(records: list[CIFPatientRecord], protocol: Any, admission_day: date) -> frozenset[str]:
    """The admission tests of ``protocol`` that the visit ``records`` resulted within the
    protocol's ``preoperative_result_reuse`` window before ``admission_day``. A lab order
    needs a result; an imaging order is the study itself (its report is written
    later by the imaging enricher, the order carries no result)."""
    reuse = getattr(protocol, "preoperative_result_reuse", None)
    if reuse is None:
        return frozenset()
    resulted = {
        order.display_name
        for record in records
        for order in record.orders
        if (order.result is not None or order.order_type == OrderType.IMAGING)
        and (admission_day - order.ordered_datetime.date()).days <= reuse.valid_days
    }
    return frozenset(name for name, visit_name in reuse.tests.items() if visit_name in resulted)


def booked_visit_day(person_id: str, admission_day: date, *, master_seed: int, country: str) -> date | None:
    """The day of the visit before the scheduled admission of ``person_id`` on ``admission_day``, ``None`` when none is
    made. A function of the booking alone, so it is the same whenever it is asked."""
    rng = derive_phase_rng(master_seed, PHASE_OUTPATIENT_CAL, f"{person_id}|{admission_day.isoformat()}|preoperative")
    return preoperative_visit_day(rng, admission_day, country)


def hold_preoperative_visit(event: LifeEvent, ctx: ForwardContext) -> None:
    """Hold, on its own day, the visit before the booked admission ``event`` (queued with the booking)."""
    from clinosim.simulator.phases._healthcare_calendar import dispatch_calendar_event

    day = booked_visit_day(event.person_id, event.event_date, master_seed=ctx.master_seed, country=ctx.config.country)
    if day is None:
        return
    visit = LifeEvent(
        person_id=event.person_id,
        event_type="protocol_visit",
        event_date=day,
        severity=0.0,
        condition_type="chronic_followup",
        disease_id=PREOPERATIVE_PROTOCOL,
        encounter_type="outpatient",
        protocol_source=f"encounter:{PREOPERATIVE_PROTOCOL}",
    )
    n_before = len(ctx.patient_records)
    # A visit the dispatch moves (a stay covers the day) is dropped: a moved
    # visit would fall after the stay, not before the admission.
    if dispatch_calendar_event(visit, ctx) is None and len(ctx.patient_records) > n_before:
        count("encounter.preoperative.visit")


def resulted_before_admission(
    person_id: str, admission_day: date, protocol: Any, *, ctx: ForwardContext
) -> frozenset[str]:
    """The admission tests of ``protocol`` that the visit before the stay of ``person_id`` starting on ``admission_day``
    already resulted; empty for an admission that is not elective or had no visit."""
    if getattr(protocol, "admission_route", "emergency") != "elective":
        return frozenset()
    count("encounter.preoperative.elective_admission")
    day = booked_visit_day(person_id, admission_day, master_seed=ctx.master_seed, country=ctx.config.country)
    visits = [
        record
        for record in ctx.patient_records
        if record.patient.patient_id == person_id
        and record.condition_event.visit_condition_id == PREOPERATIVE_PROTOCOL
        and record.encounters[0].admission_datetime.date() == day
    ]
    reused = reusable_tests(visits, protocol, admission_day)
    if visits:
        count("order.preoperative.reused", len(reused))
    return reused
