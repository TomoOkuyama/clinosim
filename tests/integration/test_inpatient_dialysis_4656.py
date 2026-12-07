"""Issue #4656, end to end: a forced two-week stay of a patient on maintenance dialysis (the marker
forced on) records a hemodialysis Procedure on each day of its stay that is a session day of the
patient's schedule, performed by the stay's attending and inside the stay; a patient not on
dialysis has none."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.simulator.dialysis_visits import session_days
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


def _forced_stay(on_dialysis: bool, monkeypatch: pytest.MonkeyPatch):
    def _mark(person, conditions, country):
        person.maintenance_dialysis = on_dialysis
        return on_dialysis

    monkeypatch.setattr("clinosim.modules.patient.dialysis_marker.mark_maintenance_dialysis", _mark)
    scenario = ForcedScenario(
        disease_id="bacterial_pneumonia",
        severity="severe",
        patient_overrides={"age": 70, "chronic_conditions": ["N18.5"]},
        force_alive_through_day=14,
    )
    return run_forced(scenario, SimulatorConfig(country="US", random_seed=42)).patients[0]


def test_the_stay_has_a_session_on_each_schedule_day(monkeypatch) -> None:
    record = _forced_stay(True, monkeypatch)
    enc = record.encounters[0]
    pid = record.patient.patient_id
    schedule = set(session_days(pid, enc.admission_datetime.year))
    # The discharge day is not a loop day: its session is left to the outpatient visit.
    stay_dates = [
        enc.admission_datetime.date() + timedelta(days=i)
        for i in range((enc.discharge_datetime.date() - enc.admission_datetime.date()).days)
    ]
    expected = [d for d in stay_dates if d in schedule]
    sessions = [p for p in record.procedures if p.procedure_type == "dialysis_acute"]
    assert len(expected) >= 5
    # An acute-kidney-injury session may also fall on a day off the schedule; none doubles a schedule day.
    on_schedule = sorted(p.start_datetime.date() for p in sessions if p.start_datetime.date() in schedule)
    assert on_schedule == expected
    assert len({p.start_datetime.date() for p in sessions}) == len(sessions)
    for p in sessions:
        assert enc.admission_datetime <= p.start_datetime < p.end_datetime <= enc.discharge_datetime
        assert p.primary_surgeon_id == enc.attending_physician_id


def test_a_patient_not_on_dialysis_has_no_session(monkeypatch) -> None:
    record = _forced_stay(False, monkeypatch)
    assert not [p for p in record.procedures if p.procedure_type == "dialysis_acute"]
