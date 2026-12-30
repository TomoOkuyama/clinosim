"""The physiological state of an unknown-condition stay is timed at its hospital day (Issue #4419).

The daily walk of the unknown-condition stay appended a copy of the state without
stepping its clock, so every state carried the admission time. The snapshot cut of
the clinical course (which drops a state by its time) and the document engine (which
counts the states of an open stay as its elapsed days) then read a wrong clock.
State ``i`` is now at the admission time plus ``i`` days, as for a known disease.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.simulator.unknown_condition import _simulate_unknown_condition
from clinosim.types.config import SimulatorConfig
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile
from clinosim.types.population import LifeEvent

pytestmark = pytest.mark.unit

ADMITTED = date(2026, 5, 1)
SNAPSHOT_END = datetime(2026, 5, 4, 23, 59, 59)


def stay(snapshot_date: str | None) -> CIFPatientRecord:
    patient = PatientProfile(patient_id="pt-unk")
    patient.age, patient.sex, patient.chronic_conditions, patient.current_medications = 70, "F", [], []
    event = LifeEvent(
        person_id="pt-unk",
        event_type="unknown_condition",
        event_date=ADMITTED,
        condition_type="unknown",
        disease_id="unknown_fever_unknown",
    )
    record = _simulate_unknown_condition(
        patient,
        event,
        np.random.default_rng(0),
        load_healthcare_config("US"),
        StaffRoster(),
        config=SimulatorConfig(random_seed=0, catchment_population=10, country="US", snapshot_date=snapshot_date),
    )
    assert record is not None
    cutoff = snapshot_end_of_day(snapshot_date)
    if cutoff is not None:
        view_records_at([record], cutoff)  # the stay is simulated whole; the view cuts it at the end date
    return record


def test_the_states_of_a_stay_are_one_day_apart_from_the_admission_time() -> None:
    rec = stay(None)
    admitted = rec.encounters[0].admission_datetime
    times = [s.state_datetime for s in rec.physiological_states]
    assert len(times) > 2
    assert times == [admitted + timedelta(days=i) for i in range(len(times))]


def test_an_open_stay_keeps_no_state_after_the_snapshot_day() -> None:
    rec = stay(None)
    cut = stay("2026-05-04")
    assert len(rec.physiological_states) > 5
    # The stay is cut at the snapshot day: its states are those of days 0..3 (admission day to the snapshot day).
    assert all(s.state_datetime <= SNAPSHOT_END for s in cut.physiological_states)
    assert 1 < len(cut.physiological_states) < len(rec.physiological_states)
