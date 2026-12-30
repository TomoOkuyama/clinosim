"""Issue #4873: the discharge prescription and the outpatient ledger read the
stay's last potassium. At or above the hyperkalemia treatment threshold the
ACE inhibitors, ARBs and potassium-sparing diuretics are left off the discharge
prescription (logged as a hold), and the last potassium is noted on the visit
ledger so the first outpatient renewal holds them too."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.drug_safety.hyperkalemia import note_discharge_potassium
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 12, 13, 30)


def _k(value: float, at: datetime, flag: str = "") -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="K", value=value, unit="mmol/L", flag=flag)


def _prescribed(patient, potassium: float | None) -> set[str]:
    results = [] if potassium is None else [_k(potassium, DISCHARGE - timedelta(hours=3))]
    rx = build_discharge_rx(
        patient,
        "bacterial_pneumonia",
        load_disease_protocol("bacterial_pneumonia"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        country_key="jp",
        renal=RenalDoseContext(results, "jp"),
        discharge_datetime=DISCHARGE,
    )
    return {drug_key(it["drug_name"]) for it in rx.items}


def test_a_high_last_potassium_leaves_the_held_classes_off_the_discharge_prescription(patient_factory) -> None:
    patient = patient_factory(current_meds=["Candesartan", "Amlodipine"], chronic_icds=["I10"])
    prescribed = _prescribed(patient, 6.3)
    assert "candesartan" not in prescribed
    assert "amlodipine" in prescribed
    holds = [
        e for e in patient.safety_skip_log if e.event_type == "hold" and drug_key(e.candidate_drug) == "candesartan"
    ]
    assert [e.active_conflict for e in holds] == ["K 6.3 mmol/L"]
    assert "candesartan" in {drug_key(m.drug_name) for m in patient.current_medications}


def test_a_potassium_below_the_threshold_or_none_changes_nothing(patient_factory) -> None:
    for value in (5.9, None):
        patient = patient_factory(current_meds=["Candesartan", "Amlodipine"], chronic_icds=["I10"])
        assert {"candesartan", "amlodipine"} <= _prescribed(patient, value)


def test_the_last_stay_potassium_is_noted_on_the_ledger_at_discharge(patient_factory) -> None:
    patient = patient_factory(current_meds=["Candesartan"], chronic_icds=["I10"])
    results = [
        _k(6.3, DISCHARGE - timedelta(days=3)),
        _k(7.4, DISCHARGE - timedelta(hours=1), flag="H*"),
        _k(5.0, DISCHARGE + timedelta(hours=1)),
    ]
    assert note_discharge_potassium(patient, results, DISCHARGE) == 6.3
    assert patient.visit_ledger.last_potassium == (DISCHARGE - timedelta(days=3), 6.3)


def test_no_potassium_leaves_the_ledger_alone(patient_factory) -> None:
    patient = patient_factory(current_meds=["Candesartan"], chronic_icds=["I10"])
    assert note_discharge_potassium(patient, [], DISCHARGE) is None
    assert patient.visit_ledger.last_potassium is None
