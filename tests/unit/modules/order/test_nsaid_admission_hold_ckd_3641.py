"""A home NSAID is held at admission when the kidneys are already impaired,
whatever the static renal reserve (Issue #3641). Issue #4548: "impaired" is the
patient's clearance of the usual creatinine at or below the severe renal
impairment the label names, not a CKD code or the unitless renal state."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, is_stop_marker
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg", lambda *args, **kwargs: 70.0
    )


def _orders(patient, monkeypatch, *, usual_creatinine: float, reserve: float):
    patient.physiological_profile.renal_reserve = reserve
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda p: usual_creatinine)
    return _generate_home_medication_orders(
        patient,
        encounter_id="ENC-1",
        admission_datetime=datetime(2026, 1, 1, 8, 0),
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        state=SimpleNamespace(renal_function=0.9),
        country_key="us",
    )[0]


def test_severe_impairment_with_reserve_above_half_holds_the_nsaid_and_logs_it(patient_factory, monkeypatch):
    # 65 years, 70 kg, creatinine 4.0: (140 - 65) x 70 / (72 x 4.0) = 18 mL/min.
    p = patient_factory(current_meds=["Celecoxib 200mg"], chronic_icds=["N18.4"])
    orders = _orders(p, monkeypatch, usual_creatinine=4.0, reserve=0.6)
    assert not any("Celecoxib" in o.display_name for o in orders if not is_stop_marker(o))
    # Issue #4270: the hold ends the home course with an admission stop marker.
    assert [o.stop_reason for o in orders if is_stop_marker(o)] == [STOP_REASON_ADMISSION_HOLD]
    holds = [e for e in p.safety_skip_log if e.event_type == "hold"]
    assert [h.candidate_drug.split()[0] for h in holds] == ["Celecoxib"]
    assert "renal" in holds[0].active_conflict.lower()


def test_normal_renal_function_keeps_the_nsaid(patient_factory, monkeypatch):
    p = patient_factory(current_meds=["Celecoxib 200mg"], chronic_icds=["M17"])
    orders = _orders(p, monkeypatch, usual_creatinine=0.9, reserve=0.9)
    assert any("Celecoxib" in o.display_name for o in orders)
    assert not [e for e in p.safety_skip_log if e.event_type == "hold"]


def test_reduce_drug_keeps_the_reserve_guard(patient_factory, monkeypatch):
    """An ACE inhibitor is not annotated as reduced (Issue #4307)."""
    p = patient_factory(current_meds=["Enalapril 5mg"], chronic_icds=["N18.3"])
    orders = _orders(p, monkeypatch, usual_creatinine=2.0, reserve=0.6)
    (order,) = [o for o in orders if "Enalapril" in o.display_name]
    assert "reduced" not in order.clinical_intent.lower()
