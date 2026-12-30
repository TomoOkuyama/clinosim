"""A stay of an unknown condition still open at the end date is shown cut at it (Issue #4345, AD-32).

The unknown-condition simulator runs every day of its target length and completes the stay, whatever the end
date is. The output view (``snapshot_view``) shows the stay as a known disease's is shown.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.simulator.unknown_condition import _simulate_unknown_condition
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterStatus
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile
from clinosim.types.population import LifeEvent

pytestmark = pytest.mark.unit

ADMITTED = date(2026, 5, 1)
SNAPSHOT_DAY = "2026-05-04"
SNAPSHOT_END = datetime(2026, 5, 4, 23, 59, 59)


def stay(snapshot_date: str | None, *, view: bool = True) -> CIFPatientRecord:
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
    if view and cutoff is not None:
        view_records_at([record], cutoff)
    return record


def test_a_stay_open_at_the_snapshot_is_in_progress_without_a_discharge() -> None:
    enc = stay(SNAPSHOT_DAY).encounters[0]
    assert enc.status == EncounterStatus.IN_PROGRESS
    assert enc.discharge_datetime is None


def test_nothing_of_an_open_stay_is_dated_after_the_snapshot_day() -> None:
    rec = stay(SNAPSHOT_DAY)
    assert rec.orders and rec.vital_signs and rec.lab_results and rec.medication_administrations
    assert all(o.ordered_datetime <= SNAPSHOT_END for o in rec.orders)
    assert all(v.recorded_datetime <= SNAPSHOT_END for v in rec.vital_signs)
    assert all(r.result_datetime <= SNAPSHOT_END for r in rec.lab_results)
    assert all((m.actual_datetime or m.scheduled_datetime) <= SNAPSHOT_END for m in rec.medication_administrations)
    assert all(s.state_datetime <= SNAPSHOT_END for s in rec.physiological_states)


def test_the_open_stay_is_the_stay_cut_of_the_same_course() -> None:
    open_rec, full = stay(SNAPSHOT_DAY), stay(SNAPSHOT_DAY, view=False)
    kept = [o.order_id for o in full.orders if o.ordered_datetime <= SNAPSHOT_END]
    assert [o.order_id for o in open_rec.orders] == kept


def test_a_stay_that_ends_before_the_snapshot_is_completed_as_before() -> None:
    full = stay(SNAPSHOT_DAY, view=False)
    done = stay("2026-06-30")
    assert done.encounters[0].status == EncounterStatus.COMPLETED
    assert done.encounters[0].discharge_datetime == full.encounters[0].discharge_datetime
    assert len(done.orders) == len(full.orders)


def test_the_open_stay_is_counted() -> None:
    fired_counters.reset()
    stay(SNAPSHOT_DAY)
    assert fired_counters.snapshot().get("simulator.snapshot.open_stay") == 1
    fired_counters.reset()
    stay("2026-06-30")
    assert "simulator.snapshot.open_stay" not in fired_counters.snapshot()
