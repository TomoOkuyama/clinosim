"""The visit before an elective admission (Issue #4681)."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.locale.clinic_calendar import is_clinic_day
from clinosim.modules.encounter.protocol import preadmission_schedule
from clinosim.simulator.phases import _preoperative as pre
from clinosim.types.encounter import EncounterType

pytestmark = pytest.mark.unit


def test_visit_lead_time_is_in_the_window_on_a_clinic_day() -> None:
    sched = preadmission_schedule("preoperative_assessment")
    for i in range(500):
        admission = date(2024, 1, 1 + i % 28)
        day = pre.preoperative_visit_day(np.random.default_rng(i), admission, "US")
        assert day is not None and is_clinic_day(day, "US")
        lead = (admission - day).days
        # a closed day moves the visit back, at most a few days
        assert sched.min_lead_days - 4 <= lead <= sched.max_lead_days + 4 and lead >= 1


def test_visit_day_is_deterministic() -> None:
    first = pre.preoperative_visit_day(np.random.default_rng(7), date(2024, 5, 20), "US")
    assert first == pre.preoperative_visit_day(np.random.default_rng(7), date(2024, 5, 20), "US")


def _make(disease: str, inpatient: bool = True):
    enc = SimpleNamespace(
        encounter_type=EncounterType.INPATIENT if inpatient else EncounterType.OUTPATIENT,
        admission_datetime=datetime(2024, 3, 10, 9),
    )
    return SimpleNamespace(encounters=[enc], condition_event=SimpleNamespace(ground_truth_diseases=[disease]))


def test_only_an_elective_inpatient_stay_has_a_visit() -> None:
    ctx = SimpleNamespace(
        protocols={
            "elective_knee_arthroplasty": SimpleNamespace(admission_route="elective"),
            "pneumonia": SimpleNamespace(admission_route="emergency"),
        }
    )
    assert pre.elective_admission_day(_make("elective_knee_arthroplasty"), ctx) == date(2024, 3, 10)
    assert pre.elective_admission_day(_make("pneumonia"), ctx) is None
    assert pre.elective_admission_day(_make("elective_knee_arthroplasty", inpatient=False), ctx) is None


def test_visit_before_the_window_start_is_not_held() -> None:
    ctx = SimpleNamespace(
        protocols={"elective_knee_arthroplasty": SimpleNamespace(admission_route="elective")},
        config=SimpleNamespace(country="US"),
        window=(date(2024, 3, 1), date(2025, 1, 1)),
        master_seed=42,
        patient_records=[],
    )
    rec = _make("elective_knee_arthroplasty")
    rec.patient = SimpleNamespace(patient_id="p1")
    pre.dispatch_preoperative_visit(rec, ctx)
    assert ctx.patient_records == []  # admission 10 March, window opens 1 March: 14+ days back is before it
