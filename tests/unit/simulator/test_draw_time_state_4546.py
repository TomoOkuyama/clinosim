"""The daily loop derives labs and vital signs from the state at their own time
(Issue #4546).

Before, every lab and vital sign of a hospital day read the state after the
whole day's update; only DKA's admission labs read the state before it (the
disease trait ``admission_labs_from_pre_update_state``, Issue #1988). Now the
admission labs of every disease read the presenting state, the morning labs the
state early in the day, and each vital-sign reading the state at its time.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.critical_care.oxygen_course import OxygenCourse
from clinosim.simulator import run_forced
from clinosim.simulator.vitals_pipeline import _generate_vitals
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 5, 1, 0, 30)


def test_each_reading_reads_the_state_at_its_time() -> None:
    """A febrile morning and an afebrile evening: the readings follow the state
    at their own hour, not one state for the whole day."""
    febrile = PhysiologicalState(inflammation_level=0.9)
    settled = PhysiologicalState(inflammation_level=0.0)

    def state_at_time(when: datetime) -> PhysiologicalState:
        return febrile if when.hour < 12 else settled

    vitals = _generate_vitals(
        settled,
        PatientProfile(patient_id="p-4546", age=60),
        0,
        ADMIT,
        np.random.default_rng(7),
        "bacterial_pneumonia",
        "N1",
        None,
        OxygenCourse(),
        state_at_time=state_at_time,
    )
    full = [v for v in vitals if v.systolic_bp is not None]
    morning = [v.temperature_celsius for v in full if v.recorded_datetime.hour < 11]
    evening = [v.temperature_celsius for v in full if v.recorded_datetime.hour >= 13]
    assert morning and evening
    assert min(morning) > max(evening) + 1.0


def _first(dataset, lab: str) -> list[float]:
    out = []
    for rec in dataset.patients:
        values = sorted((r.result_datetime, r.value) for r in rec.lab_results if r.lab_name == lab)
        if values:
            out.append(float(values[0][1]))
    return out


def test_dka_admission_bicarbonate_meets_the_ada_bound_without_the_trait() -> None:
    """The DKA admission HCO3 is below 18 mEq/L (ADA) from the general rule:
    the admission labs read the presenting state."""
    scenario = ForcedScenario(disease_id="diabetic_ketoacidosis", count=6, severity="moderate")
    dataset = run_forced(scenario, SimulatorConfig(random_seed=4546, country="US", catchment_population=6))
    first = _first(dataset, "HCO3")
    assert first, "no HCO3 drawn"
    assert all(v < 18.0 for v in first), first


def test_the_loop_reads_today_between_the_day_start_and_the_current_state() -> None:
    """``_state_at_time``: the admission reads the state before day 0's update,
    a later time of today moves toward the current state, and an earlier day
    reads that day's start and end."""
    from types import SimpleNamespace

    from clinosim.simulator.daily_loop import _state_at_time

    stay = SimpleNamespace(admission_datetime=ADMIT)
    day0, day1 = PhysiologicalState(inflammation_level=0.8), PhysiologicalState(inflammation_level=0.6)
    run = SimpleNamespace(day_start_states=[day0, day1], state=PhysiologicalState(inflammation_level=0.2))
    assert _state_at_time(stay, run, 1, ADMIT).inflammation_level == pytest.approx(0.8)
    assert _state_at_time(stay, run, 1, ADMIT + timedelta(hours=-5)).inflammation_level == pytest.approx(0.8)
    # 06:00 on day 1 = a quarter of the day from 0.6 toward the current 0.2.
    assert _state_at_time(stay, run, 1, datetime(2026, 5, 2, 6, 0)).inflammation_level == pytest.approx(0.5)
    # Day 0 (00:30 to midnight) ends at the start of day 1.
    assert _state_at_time(stay, run, 1, datetime(2026, 5, 1, 23, 59, 59)).inflammation_level == pytest.approx(
        0.6, abs=1e-3
    )
    # Without recorded day starts the current state is read.
    bare = SimpleNamespace(day_start_states=[], state=run.state)
    assert _state_at_time(stay, bare, 0, ADMIT) is run.state
