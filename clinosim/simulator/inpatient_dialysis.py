"""Hemodialysis of a maintenance-dialysis patient during an inpatient stay (Issue #4656).

An inpatient stay replaces the outpatient sessions it covers
(``dialysis_visits.session_overlaps_stay``, Issue #4645); the stay itself records
them. On each full day of the stay that is a session day of the patient's
weekday pattern (``dialysis_visits.session_days``) a hemodialysis session is
placed as an inpatient Procedure through the builder of the acute-kidney-injury
path (``renal_replacement.procedure_type``, ``build_dialysis_session_procedure``),
at its session hour, performed by the stay's attending. The admission day holds a
session only when the outpatient session of that day (10:00, up to the longest
session) would have been replaced by the stay. A day on which the stay already
places an acute session gets no second one. The discharge day is not a loop day:
its session is left to the outpatient visit, which the stay does not cover after
the patient has gone home. No random draw.
"""

from __future__ import annotations

import functools
from datetime import date, datetime, timedelta
from typing import Any

from clinosim.fired_counters import count
from clinosim.locale.loader import load_ambulatory_visit_length
from clinosim.modules.procedure.engine import build_dialysis_session_procedure
from clinosim.modules.renal.renal_antibiotic_dose import on_maintenance_dialysis
from clinosim.modules.renal.renal_replacement import renal_replacement_rules
from clinosim.simulator._scheduling_thresholds import OUTPATIENT_CALENDAR_VISIT_HOUR
from clinosim.simulator.dialysis_visits import DIALYSIS_PROTOCOL, session_days
from clinosim.simulator.vasoactive_support import hospital_day_start
from clinosim.types.procedure import ProcedureRecord


@functools.lru_cache(maxsize=256)
def _session_dates(person_id: str, year: int) -> frozenset[date]:
    return frozenset(session_days(person_id, year))


def _outpatient_session_replaced(admission_time: datetime, country: str) -> bool:
    """Whether the stay surely covers the outpatient session of its admission
    day (it starts at ``OUTPATIENT_CALENDAR_VISIT_HOUR``; the stay covers it
    when admitted before the longest session's end)."""
    longest = int(load_ambulatory_visit_length(country)["visit_types"][DIALYSIS_PROTOCOL]["max"])
    first_start = datetime.combine(admission_time.date(), datetime.min.time()).replace(
        hour=OUTPATIENT_CALENDAR_VISIT_HOUR
    )
    return admission_time <= first_start + timedelta(minutes=longest)


def maintenance_session(
    patient: Any,
    *,
    day: int,
    admission_time: datetime,
    encounter_id: str,
    country: str,
    performer_id: str,
    acute_session: ProcedureRecord | None,
) -> ProcedureRecord | None:
    """The hemodialysis session of loop ``day`` for a patient on maintenance
    dialysis, or ``None`` (not on dialysis, not a session day, the admission
    day's outpatient session not replaced, or an acute session already placed
    that day)."""
    if not on_maintenance_dialysis(patient):
        return None
    day_start = hospital_day_start(admission_time, day)
    if day_start.date() not in _session_dates(patient.patient_id, day_start.year):
        return None
    if acute_session is not None:
        count("inpatient_dialysis.session.skipped_acute_session_that_day")
        return None
    start = day_start + timedelta(hours=renal_replacement_rules().session_hour)
    if day == 0:
        if not _outpatient_session_replaced(admission_time, country):
            return None
        start = max(start, admission_time + timedelta(hours=1))
    count("inpatient_dialysis.session.placed")
    return build_dialysis_session_procedure(
        patient.patient_id,
        encounter_id,
        start,
        country,
        f"PROC-{encounter_id}-HD{day:02d}",
        renal_replacement_rules().procedure_type,
        performer_id=performer_id,
    )
