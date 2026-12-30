"""Issues #4656 and #4657, end to end: a forced two-week stay of a patient on maintenance dialysis
(the marker forced on, a pneumonia stay on piperacillin/tazobactam) records a hemodialysis
Procedure on each day of its stay that is a session day of the patient's schedule, performed by the
stay's attending and inside the stay, and charts the label's 0.75 g after each session the
antibiotic is running at; a patient not on dialysis has neither."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim import fired_counters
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
    # a seed whose stay is treated with piperacillin/tazobactam, the drug with the supplemental dose
    return run_forced(scenario, SimulatorConfig(country="US", random_seed=2)).patients[0]


def test_the_stay_has_a_session_on_each_schedule_day_and_the_supplemental_dose(monkeypatch) -> None:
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
    # The label's 0.75 g after each session the piperacillin/tazobactam order is running at.
    ends = {p.end_datetime for p in sessions}
    supplemental = [a for a in record.medication_administrations if a.scheduled_datetime in ends]
    assert supplemental
    assert {(a.drug_id, a.dose, a.status) for a in supplemental} == {("piperacillin_tazobactam", "0.75g", "given")}
    assert all(a.administered_by for a in supplemental)


def test_a_patient_not_on_dialysis_has_no_session_and_no_supplemental_dose(monkeypatch) -> None:
    fired_counters.reset()
    record = _forced_stay(False, monkeypatch)
    fired = fired_counters.snapshot()
    # No session of a maintenance schedule. The stay may still have a session for the hyperkalemia
    # or acidosis of an acute kidney injury (response.renal_replacement.session), which is not one.
    assert not fired.get("inpatient_dialysis.session.placed")
    sessions = [p for p in record.procedures if p.procedure_type == "dialysis_acute"]
    assert len(sessions) == fired.get("response.renal_replacement.session", 0)
    ends = {p.end_datetime for p in sessions}
    assert not [a for a in record.medication_administrations if a.dose == "0.75g" and a.scheduled_datetime not in ends]
