"""Places the hemodialysis sessions of a maintenance-dialysis patient during an inpatient stay: on each full day of the
stay that is a session day of the patient's weekday pattern, a session is recorded as an inpatient Procedure
performed by the attending, because the stay replaces the outpatient session of that day.

An inpatient stay replaces the outpatient sessions it covers
(``dialysis_visits.session_overlaps_stay``, Issue #4645); the stay itself records
them. On each full day of the stay that is a session day of the patient's
weekday pattern (``dialysis_visits.session_days``) a hemodialysis session is
placed as an inpatient Procedure through the builder of the acute-kidney-injury
path (``renal_replacement.procedure_type``, ``build_dialysis_session_procedure``),
at its session hour, performed by the stay's attending. The admission day holds a
session only when the outpatient session of that day (its own start minute, up
to the longest session) would have been replaced by the stay. A day on which the
stay already places an acute session gets no second one. The discharge day is not
a loop day: its date is known once the discharge hour is drawn, so
``discharge_day_session`` decides it there (Issue #4662): when the stay is still
admitted at the outpatient session's start the session is replaced, and an
inpatient session ending before the discharge is placed in the morning; a patient
discharged before that start attends the outpatient session. Every schedule day
of the span therefore has exactly one session. No random draw.

After each session the supplemental dose some labels state is charted
(``order.post_dialysis_dose``, Issue #4657); the staff draw is made on the
stay's stream.

Background: see Issue #4656 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

import numpy as np

from clinosim.fired_counters import count
from clinosim.locale.loader import load_ambulatory_visit_length
from clinosim.modules.order.post_dialysis_dose import post_dialysis_administrations
from clinosim.modules.procedure.engine import build_dialysis_session_procedure
from clinosim.modules.renal.renal_antibiotic_dose import is_on_maintenance_dialysis
from clinosim.modules.renal.renal_replacement import load_renal_replacement_rules
from clinosim.modules.staff.engine import FALLBACK_NURSE_ID, StaffRoster, assign_staff
from clinosim.simulator.dialysis_visits import DIALYSIS_PROTOCOL, outpatient_session_start, session_days
from clinosim.simulator.vasoactive_support import hospital_day_start
from clinosim.types.encounter import MedicationAdministration, Order
from clinosim.types.procedure import ProcedureRecord


@lru_cache(maxsize=256)
def _session_dates(person_id: str, year: int) -> frozenset[date]:
    return frozenset(session_days(person_id, year))


def _is_outpatient_session_replaced(
    admission_datetime: datetime, country: str, person_id: str, master_seed: int
) -> bool:
    """Whether the stay surely covers the outpatient session of its admission
    day (it starts at the event's own minute, ``outpatient_session_start``; the
    stay covers it when admitted before the longest session's end)."""
    longest = int(load_ambulatory_visit_length(country)["visit_types"][DIALYSIS_PROTOCOL]["max"])
    first_start = outpatient_session_start(master_seed, person_id, admission_datetime.date())
    return admission_datetime <= first_start + timedelta(minutes=longest)


def maintenance_session(
    patient: Any,
    *,
    day: int,
    admission_datetime: datetime,
    encounter_id: str,
    country: str,
    performer_id: str,
    acute_session: ProcedureRecord | None,
    master_seed: int,
) -> ProcedureRecord | None:
    """The hemodialysis session of loop ``day`` for a patient on maintenance
    dialysis, or ``None`` (not on dialysis, not a session day, the admission
    day's outpatient session not replaced, or an acute session already placed
    that day)."""
    if not is_on_maintenance_dialysis(patient):
        return None
    day_start = hospital_day_start(admission_datetime, day)
    if day_start.date() not in _session_dates(patient.patient_id, day_start.year):
        return None
    if acute_session is not None:
        count("inpatient_dialysis.session.skipped_acute_session_that_day")
        return None
    start = day_start + timedelta(hours=load_renal_replacement_rules().session_hour)
    if day == 0:
        if not _is_outpatient_session_replaced(admission_datetime, country, patient.patient_id, master_seed):
            return None
        start = max(start, admission_datetime + timedelta(hours=1))
    count("inpatient_dialysis.session.placed")
    return build_dialysis_session_procedure(
        patient.patient_id,
        encounter_id,
        start,
        country,
        f"PROC-{encounter_id}-HD{day:02d}",
        load_renal_replacement_rules().procedure_type,
        performer_id=performer_id,
    )


def discharge_day_session(
    patient: Any,
    *,
    admission_datetime: datetime,
    discharge_datetime: datetime,
    encounter_id: str,
    country: str,
    performer_id: str,
    master_seed: int,
) -> ProcedureRecord | None:
    """The hemodialysis session of the discharge day of a patient on maintenance
    dialysis (Issue #4662), or ``None`` (not on dialysis, the discharge day is
    not a schedule day or is the admission day, or the patient goes home before
    the outpatient session starts and attends it). The stay replaces the
    outpatient session when it is still running at its start, so the session is
    then an inpatient one: it starts at ``discharge_day_session_hour`` or earlier
    when it would not end ``discharge_day_session_gap_minutes`` before
    ``discharge_datetime``, so the patient is discharged after it. No random draw."""
    if not is_on_maintenance_dialysis(patient):
        return None
    day = discharge_datetime.date()
    if day == admission_datetime.date() or day not in _session_dates(patient.patient_id, day.year):
        return None
    if discharge_datetime <= outpatient_session_start(master_seed, patient.patient_id, day):
        return None
    rules = load_renal_replacement_rules()
    session = build_dialysis_session_procedure(
        patient.patient_id,
        encounter_id,
        datetime.combine(day, datetime.min.time()).replace(hour=rules.discharge_day_session_hour),
        country,
        f"PROC-{encounter_id}-HD{(day - admission_datetime.date()).days:02d}",
        rules.procedure_type,
        performer_id=performer_id,
    )
    latest_end = discharge_datetime - timedelta(minutes=rules.discharge_day_session_gap_minutes)
    if session.end_datetime > latest_end:
        session.start_datetime = max(
            datetime.combine(day, datetime.min.time()), latest_end - timedelta(minutes=session.duration_minutes)
        )
        session.end_datetime = session.start_datetime + timedelta(minutes=session.duration_minutes)
    count("inpatient_dialysis.session.discharge_day")
    return session


def discharge_day_records(
    patient: Any,
    *,
    admission_datetime: datetime,
    discharge_datetime: datetime | None,
    encounter_id: str,
    country: str,
    department: str,
    performer_id: str,
    orders: list[Order],
    roster: StaffRoster,
    rng: np.random.Generator,
    master_seed: int,
    dose_floor: datetime | None = None,
) -> tuple[list[ProcedureRecord], list[MedicationAdministration]]:
    """The discharge-day session of a completed stay and the supplemental doses
    charted after it (Issue #4662); both empty without a discharge time (a death
    or a stay still open at the snapshot has none) or without a session."""
    if discharge_datetime is None:
        return [], []
    session = discharge_day_session(
        patient,
        admission_datetime=admission_datetime,
        discharge_datetime=discharge_datetime,
        encounter_id=encounter_id,
        country=country,
        performer_id=performer_id,
        master_seed=master_seed,
    )
    if session is None:
        return [], []
    doses = post_dialysis_doses(
        session,
        orders,
        admission_datetime=admission_datetime,
        department=department,
        roster=roster,
        rng=rng,
        dose_floor=dose_floor,
    )
    return [session], doses


def post_dialysis_doses(
    session: ProcedureRecord | None,
    orders: list[Order],
    *,
    admission_datetime: datetime,
    department: str,
    roster: StaffRoster,
    rng: np.random.Generator,
    dose_floor: datetime | None = None,
) -> list[MedicationAdministration]:
    """The supplemental doses charted after ``session`` (``[]`` without one or
    when no running order carries a supplemental dose); the staff draw is on ``rng``."""
    if session is None or not any(o.hemodialysis_supplemental_dose_mg is not None for o in orders):
        return []
    nurse_id = assign_staff("medication_administration", department, roster, rng).get(
        "administering_nurse", FALLBACK_NURSE_ID
    )
    return post_dialysis_administrations(
        orders, session.end_datetime, admission_datetime, nurse_id=nurse_id, dose_floor=dose_floor
    )
