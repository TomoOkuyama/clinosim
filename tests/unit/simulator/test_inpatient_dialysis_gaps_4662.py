"""Issue #4662: every schedule day inside the span of a maintenance-dialysis patient's stay has exactly
one session. The admission day uses the outpatient visit's own start minute (not a 15:00 bound) to
decide whether the stay replaces that day's outpatient session; the discharge day, whose date is known
only once the discharge time is, gets an inpatient session ending before the discharge when the stay
replaces the outpatient one."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.renal.renal_replacement import load_renal_replacement_rules
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator._scheduling_thresholds import (
    MIN_OUTPATIENT_MINUTE_JITTER,
    OUTPATIENT_CALENDAR_VISIT_HOUR,
    OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE,
)
from clinosim.simulator.dialysis_visits import (
    DIALYSIS_PROTOCOL,
    DIALYSIS_VISIT_EVENT,
    outpatient_session_start,
    session_days,
)
from clinosim.simulator.inpatient_dialysis import discharge_day_records, discharge_day_session, maintenance_session

pytestmark = pytest.mark.unit

_PID = "POP-4662"
_SEED = 42
_LONGEST = 300  # the longest dialysis visit, load_ambulatory_visit_length


def _dialysis_patient(pid: str = _PID, dialysis: bool = True) -> SimpleNamespace:
    return SimpleNamespace(patient_id=pid, maintenance_dialysis=dialysis)


def _schedule_day(minute_at_least: int = 0) -> date:
    return next(
        d
        for d in session_days(_PID, 2024)
        if d.month == 5 and outpatient_session_start(_SEED, _PID, d).minute >= minute_at_least
    )


def test_the_outpatient_start_is_the_calendars_own_draw() -> None:
    day = _schedule_day()
    # The calendar (phases/_healthcare_calendar.dispatch_calendar_event) takes the first draw of the event's stream.
    key = f"{_PID}|{day.isoformat()}|{DIALYSIS_VISIT_EVENT}|{DIALYSIS_PROTOCOL}"
    minute = int(
        derive_phase_rng(_SEED, PHASE_OUTPATIENT_CAL, key).integers(
            MIN_OUTPATIENT_MINUTE_JITTER, OUTPATIENT_MINUTE_JITTER_MAX_EXCLUSIVE
        )
    )
    assert outpatient_session_start(_SEED, _PID, day) == datetime(
        day.year, day.month, day.day, OUTPATIENT_CALENDAR_VISIT_HOUR, minute
    )


def _admission_session(admission: datetime):
    return maintenance_session(
        _dialysis_patient(),
        day=0,
        admission_datetime=admission,
        encounter_id="ENC-4662",
        country="US",
        performer_id="DR-1",
        acute_session=None,
        master_seed=_SEED,
    )


def test_the_admission_day_is_decided_by_the_outpatient_visits_own_minute() -> None:
    day = _schedule_day(minute_at_least=10)
    start = outpatient_session_start(_SEED, _PID, day)
    # Between the old 15:00 bound and the visit's longest end: the stay replaces the outpatient session.
    just_covered = start + timedelta(minutes=_LONGEST - 1)
    assert just_covered.hour == 15 and just_covered.minute >= 9
    assert _admission_session(just_covered) is not None
    # After the longest end the outpatient session was over before the admission.
    assert _admission_session(start + timedelta(minutes=_LONGEST + 1)) is None


def _discharge(discharge: datetime, admission: datetime | None = None, patient=None):
    return discharge_day_session(
        patient or _dialysis_patient(),
        admission_datetime=admission or discharge - timedelta(days=9, hours=2),
        discharge_datetime=discharge,
        encounter_id="ENC-4662",
        country="US",
        performer_id="DR-1",
        master_seed=_SEED,
    )


def test_a_discharge_after_the_outpatient_start_gets_an_inpatient_session_ending_before_it() -> None:
    day = _schedule_day()
    start = outpatient_session_start(_SEED, _PID, day)
    rules = load_renal_replacement_rules()
    gap = timedelta(minutes=rules.discharge_day_session_gap_minutes)
    for hour in range(9, 17):
        discharge = datetime(day.year, day.month, day.day, hour, 37)
        session = _discharge(discharge)
        if discharge <= start:
            assert session is None
            continue
        assert session is not None
        assert session.start_datetime.date() == day
        assert session.end_datetime <= discharge - gap
        assert session.end_datetime == session.start_datetime + timedelta(minutes=session.duration_minutes)
        assert session.primary_surgeon_id == "DR-1"
        assert session.encounter_id == "ENC-4662"


def test_the_discharge_day_session_starts_at_the_morning_hour_when_it_ends_before_the_discharge() -> None:
    day = _schedule_day()
    session = _discharge(datetime(day.year, day.month, day.day, 16, 5))
    assert session is not None
    assert session.start_datetime == datetime(
        day.year, day.month, day.day, load_renal_replacement_rules().discharge_day_session_hour
    )


def test_a_discharge_before_the_outpatient_start_leaves_the_session_to_the_outpatient_visit() -> None:
    day = _schedule_day(minute_at_least=5)
    start = outpatient_session_start(_SEED, _PID, day)
    assert _discharge(start) is None
    assert _discharge(start - timedelta(minutes=1)) is None
    assert _discharge(start + timedelta(minutes=1)) is not None


def test_no_discharge_day_session_off_the_schedule_without_dialysis_or_on_the_admission_day() -> None:
    day = _schedule_day()
    off = next(d for d in (day + timedelta(days=i) for i in range(1, 7)) if d not in set(session_days(_PID, 2024)))
    assert _discharge(datetime(off.year, off.month, off.day, 15, 0)) is None
    assert _discharge(datetime(day.year, day.month, day.day, 15, 0), patient=_dialysis_patient(dialysis=False)) is None
    same_day = datetime(day.year, day.month, day.day, 8, 0)
    assert _discharge(datetime(day.year, day.month, day.day, 15, 0), admission=same_day) is None


def _records(discharge: datetime | None):
    return discharge_day_records(
        _dialysis_patient(),
        admission_datetime=(discharge or datetime(2024, 5, 1, 8)) - timedelta(days=9, hours=2),
        discharge_datetime=discharge,
        encounter_id="ENC-4662",
        country="US",
        department="internal_medicine",
        performer_id="DR-1",
        orders=[],
        roster=None,  # type: ignore[arg-type]  # no supplemental dose is charted without an order that carries one
        rng=np.random.default_rng(4662),
        master_seed=_SEED,
    )


def test_the_discharge_day_records_are_the_session_without_doses_when_no_order_carries_one() -> None:
    day = _schedule_day()
    procedures, doses = _records(datetime(day.year, day.month, day.day, 15, 20))
    assert len(procedures) == 1 and doses == []
    assert _records(None) == ([], [])
