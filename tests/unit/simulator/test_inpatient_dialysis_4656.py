"""Issue #4656: a stay of a patient on maintenance dialysis records the hemodialysis sessions of its
days on the patient's schedule as inpatient procedures."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.renal.renal_replacement import renal_replacement_rules
from clinosim.simulator.dialysis_visits import session_days, weekday_pattern
from clinosim.simulator.inpatient_dialysis import maintenance_session

pytestmark = pytest.mark.unit

_PID = "POP-4656"


def _dialysed(pid: str = _PID) -> SimpleNamespace:
    return SimpleNamespace(patient_id=pid, maintenance_dialysis=True)


def _stay_start(pid: str = _PID) -> datetime:
    """08:00 on a session day of the patient (the admission day is itself a schedule day)."""
    first = next(d for d in session_days(pid, 2024) if d.month == 5)
    return datetime(first.year, first.month, first.day, 8, 0)


def _sessions(patient, admission: datetime, days: int, **kw):
    out = []
    for day in range(days):
        s = maintenance_session(
            patient,
            day=day,
            admission_time=admission,
            encounter_id="ENC-4656",
            country="US",
            performer_id="DR-1",
            acute_session=kw.get("acute"),
        )
        if s is not None:
            out.append((day, s))
    return out


def test_a_stay_has_a_session_on_each_schedule_day_it_covers() -> None:
    admission = _stay_start()
    got = _sessions(_dialysed(), admission, 14)
    schedule = set(session_days(_PID, admission.year))
    expected = [d for d in range(14) if (admission.date() + timedelta(days=d)) in schedule]
    assert [day for day, _ in got] == expected
    assert len(expected) >= 5  # two weeks of a three-a-week schedule
    weekdays = set(weekday_pattern(_PID))
    for day, session in got:
        assert session.start_datetime.date() == admission.date() + timedelta(days=day)
        assert session.start_datetime.date().weekday() in weekdays


def test_the_session_is_the_catalogue_hemodialysis_by_the_stays_attending() -> None:
    (_, session) = _sessions(_dialysed(), _stay_start(), 1)[0]
    assert session.procedure_type == renal_replacement_rules().procedure_type == "dialysis_acute"
    assert session.primary_surgeon_id == "DR-1"
    assert session.encounter_id == "ENC-4656"
    assert session.end_datetime == session.start_datetime + timedelta(minutes=session.duration_minutes)
    assert session.procedure_id.startswith("PROC-ENC-4656-HD")
    assert session.start_datetime >= _stay_start() + timedelta(hours=1)  # after the admission


def test_a_patient_not_on_dialysis_has_no_session() -> None:
    assert _sessions(SimpleNamespace(patient_id=_PID, maintenance_dialysis=False), _stay_start(), 14) == []
    assert _sessions(SimpleNamespace(patient_id=_PID), _stay_start(), 14) == []


def test_no_second_session_on_a_day_the_stay_places_an_acute_one() -> None:
    acute = SimpleNamespace(procedure_type="dialysis_acute")
    assert _sessions(_dialysed(), _stay_start(), 14, acute=acute) == []


def test_the_admission_day_holds_a_session_only_when_the_stay_replaces_the_outpatient_one() -> None:
    early = _stay_start()  # 08:00: the outpatient session (10:00, up to 5 h) is replaced
    late = early.replace(hour=16)  # the outpatient session was over before admission
    assert [d for d, _ in _sessions(_dialysed(), early, 1)] == [0]
    assert _sessions(_dialysed(), late, 1) == []
    # The following days are wholly inpatient.
    assert [d for d, _ in _sessions(_dialysed(), late, 14)][0] > 0


def test_a_day_off_the_schedule_has_no_session() -> None:
    admission = _stay_start() + timedelta(days=1)  # the day after a session day: off the schedule or the next session
    schedule = set(session_days(_PID, admission.year))
    for day, _ in _sessions(_dialysed(), admission, 7):
        assert admission.date() + timedelta(days=day) in schedule
    off = [d for d in range(7) if admission.date() + timedelta(days=d) not in schedule]
    assert off  # the week has days without a session
    assert not {d for d, _ in _sessions(_dialysed(), admission, 7)} & set(off)
