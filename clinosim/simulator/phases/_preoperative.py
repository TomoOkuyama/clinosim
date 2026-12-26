"""Generates the pre-operative assessment visit that precedes an elective admission: one outpatient visit a few days
(`min_lead_days` to `max_lead_days` of the protocol) before the admission, on the latest clinic day not after the
drawn day.

When the forward loop is about to simulate an elective admission (a disease whose
protocol has ``admission_route: elective``), one outpatient
``preoperative_assessment`` visit is held ``min_lead_days`` to
``max_lead_days`` before the admission day (the protocol's
``preadmission_schedule``), on the latest clinic day not after the drawn day.
The visit is dispatched like any calendar visit (its own workup, the
inpatient-stay and population checks), so it is a deterministic consequence of
an admission that is being made. The admission then orders only the tests the
visit has not resulted (the protocol's ``preoperative_result_reuse``). The visit is not held when it would fall before
the start of the window, or when a stay or a day off keeps the patient from the
clinic on a day before the admission.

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


def hold_preoperative_visit(
    person_id: str, admission_day: date, protocol: Any, *, ctx: ForwardContext
) -> frozenset[str]:
    """Hold the pre-operative visit before the stay of ``protocol`` that starts on
    ``admission_day``, when that stay is elective. Returns the admission tests the
    visit already resulted (empty when no visit is held)."""
    from clinosim.simulator.phases._healthcare_calendar import dispatch_calendar_event

    if getattr(protocol, "admission_route", "emergency") != "elective":
        return frozenset()
    count("encounter.preoperative.elective_admission")
    rng = derive_phase_rng(
        ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{person_id}|{admission_day.isoformat()}|preoperative"
    )
    day = preoperative_visit_day(rng, admission_day, ctx.config.country)
    if day is None or day < ctx.window[0]:
        return frozenset()
    event = LifeEvent(
        person_id=person_id,
        event_type="protocol_visit",
        timestamp=day,
        severity=0.0,
        condition_type="chronic_followup",
        disease_id=PREOPERATIVE_PROTOCOL,
        encounter_type="outpatient",
        protocol_source=f"encounter:{PREOPERATIVE_PROTOCOL}",
    )
    n_before = len(ctx.patient_records)
    # A visit the dispatch moves (a stay covers the day) is dropped: a moved
    # visit would fall after the stay, not before the admission.
    if dispatch_calendar_event(event, ctx) is not None or len(ctx.patient_records) == n_before:
        return frozenset()
    count("encounter.preoperative.visit")
    reused = reusable_tests(ctx.patient_records[n_before:], protocol, admission_day)
    count("order.preoperative.reused", len(reused))
    return reused
