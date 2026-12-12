"""Generates the pre-operative assessment visit that precedes an elective admission: one outpatient visit a few days
(`min_lead_days` to `max_lead_days` of the protocol) before the admission, on the latest clinic day not after the
drawn day.

When the forward loop has dispatched an elective admission (a disease whose
protocol has ``admission_route: elective``), one outpatient
``preoperative_assessment`` visit is held ``min_lead_days`` to
``max_lead_days`` before the admission day (the protocol's
``preadmission_schedule``), on the latest clinic day not after the drawn day.
The visit is dispatched like any calendar visit (its own workup, the
inpatient-stay and population checks), so it is a deterministic consequence of
an admission that was actually made. It is not held when it would fall before
the start of the window, or when a stay or a day off keeps the patient from the
clinic on a day before the admission.

Background: see Issue #4681 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import numpy as np

from clinosim.fired_counters import count
from clinosim.locale.clinic_calendar import is_clinic_day
from clinosim.modules.encounter.protocol import preadmission_schedule
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.types.encounter import EncounterType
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


def elective_admission_day(record: CIFPatientRecord, ctx: ForwardContext) -> date | None:
    """The admission day of ``record`` when it is an elective inpatient stay."""
    if not record.encounters or record.encounters[0].encounter_type != EncounterType.INPATIENT:
        return None
    diseases = record.condition_event.ground_truth_diseases
    protocol = ctx.protocols.get(diseases[0]) if diseases else None
    if protocol is None or getattr(protocol, "admission_route", "emergency") != "elective":
        return None
    return record.encounters[0].admission_datetime.date()


def dispatch_preoperative_visit(record: CIFPatientRecord, ctx: ForwardContext) -> None:
    """Hold the pre-operative visit of the elective admission ``record``, if any."""
    from clinosim.simulator.phases._healthcare_calendar import dispatch_calendar_event

    admission_day = elective_admission_day(record, ctx)
    if admission_day is None:
        return
    count("encounter.preoperative.elective_admission")
    person_id = record.patient.patient_id
    rng = derive_phase_rng(
        ctx.master_seed, PHASE_OUTPATIENT_CAL, f"{person_id}|{admission_day.isoformat()}|preoperative"
    )
    day = preoperative_visit_day(rng, admission_day, ctx.config.country)
    if day is None or day < ctx.window[0]:
        return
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
    if dispatch_calendar_event(event, ctx) is None and len(ctx.patient_records) > n_before:
        count("encounter.preoperative.visit")
