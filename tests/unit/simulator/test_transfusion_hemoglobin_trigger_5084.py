"""Issue #5084: a red-cell transfusion follows a hemoglobin result below the disease's trigger, never a draw."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.procedure import engine
from clinosim.modules.procedure.engine import generate_bedside_procedures, transfusion_hemoglobin_trigger
from clinosim.simulator.daily_loop import _transfuse_on_low_hemoglobin, _transfuse_on_shock
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import OrderResult, VitalSignRecord

T0 = datetime(2026, 2, 16, 6, 0)


def _stay_run(hb: float, disease: str = "sepsis"):
    stay = SimpleNamespace(
        disease_id=disease,
        patient=SimpleNamespace(patient_id="pt-1"),
        encounter_id="enc-1",
        country="US",
        attending_id="dr-1",
        admission_datetime=T0 - timedelta(hours=2),
    )
    state = PhysiologicalState()
    state.anemia_level = 0.8
    run = SimpleNamespace(
        lab_results=[OrderResult(result_datetime=T0, lab_name="Hb", value=hb, unit="g/dL")],
        escalation_procedures=[],
        state=state,
    )
    return stay, run


def test_sepsis_trigger_is_seven() -> None:
    assert transfusion_hemoglobin_trigger("sepsis") == 7.0
    assert transfusion_hemoglobin_trigger("cellulitis") is None


@pytest.mark.parametrize("hb", [13.0, 15.7, 7.0])
def test_no_transfusion_at_or_above_trigger(hb: float) -> None:
    stay, run = _stay_run(hb)
    _transfuse_on_low_hemoglobin(stay, run, 1, 0)
    assert run.escalation_procedures == []


def test_transfusion_after_low_hemoglobin_result() -> None:
    stay, run = _stay_run(6.5)
    _transfuse_on_low_hemoglobin(stay, run, 1, 0)
    (proc,) = run.escalation_procedures
    assert proc.procedure_type == "blood_transfusion"
    assert proc.start_datetime == T0 + timedelta(minutes=60)
    assert run.state.anemia_level < 0.8


def test_disease_without_rule_never_transfuses() -> None:
    stay, run = _stay_run(5.0, "cellulitis")
    _transfuse_on_low_hemoglobin(stay, run, 1, 0)
    assert run.escalation_procedures == []


def test_bedside_dispatch_never_draws_transfusion() -> None:
    import numpy as np

    for disease in ("sepsis", "gi_bleeding", "liver_cirrhosis_decompensated", "traffic_accident_severe"):
        for seed in range(40):
            procs = generate_bedside_procedures(
                "p", "e", disease, T0, "severe", np.random.default_rng(seed), "US", performer_id="d"
            )
            assert all(p.procedure_type != "blood_transfusion" for p in procs)
    assert engine._TRANSFUSION_TRIGGERS


def _vitals(hr: int, sbp: int) -> list[VitalSignRecord]:
    return [VitalSignRecord(recorded_datetime=T0, heart_rate=hr, systolic_bp=sbp)]


def test_shock_index_transfuses_a_bleeding_stay_whatever_the_hemoglobin() -> None:
    stay, run = _stay_run(12.0, "gi_bleeding")
    _transfuse_on_shock(stay, run, _vitals(120, 100))
    (proc,) = run.escalation_procedures
    assert proc.start_datetime == T0 + timedelta(minutes=60)


def test_no_shock_no_transfusion_and_sepsis_has_no_shock_rule() -> None:
    stay, run = _stay_run(12.0, "gi_bleeding")
    _transfuse_on_shock(stay, run, _vitals(80, 120))
    assert run.escalation_procedures == []
    stay, run = _stay_run(12.0, "sepsis")
    _transfuse_on_shock(stay, run, _vitals(140, 80))
    assert run.escalation_procedures == []


def test_shock_outside_the_acute_window_does_not_transfuse() -> None:
    stay, run = _stay_run(12.0, "gi_bleeding")
    stay.admission_datetime = T0 - timedelta(hours=30)
    _transfuse_on_shock(stay, run, _vitals(120, 100))
    assert run.escalation_procedures == []
