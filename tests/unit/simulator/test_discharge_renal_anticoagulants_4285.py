"""Every discharge oral anticoagulant passes the country's renal rule (Issue #4285).

``_dose_for_renal`` runs over the final item list, whatever added an item: a
continued home medication, the stroke plan's anticoagulant or the protocol's
``discharge_oral`` entry. In Japan the package inserts contraindicate apixaban
below a creatinine clearance of 15 mL/min and warfarin in severe renal
impairment, so either leaves the prescription with the documented hold of
Issue #4266 (``DISCHARGE_RENAL_WITHHOLD_RULE``); no other anticoagulant is
substituted. The US labels and the 2023 ACC/AHA/ACCP/HRS guideline (6.8.4,
class 2b) keep warfarin or apixaban below 15 mL/min, so the US prescription
keeps them.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.antithrombotic_plan import chosen_anticoagulant
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)
_ANTICOAGULANTS = {"apixaban", "warfarin", "edoxaban", "rivaroxaban", "dabigatran"}


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """70 kg charted on the encounter."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 70.0,
    )


def _results(final_creatinine: float) -> list[OrderResult]:
    return [
        OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")
        for at, value in ((ADMISSION + timedelta(hours=1), 0.9), (DISCHARGE - timedelta(days=1), final_creatinine))
    ]


def _rx(patient, disease_id: str, country_key: str, final_creatinine: float):
    # An 80-year-old man of 70 kg: a creatinine of 5.0 mg/dL gives
    # (140 - 80) x 70 / (72 x 5.0) = 11.7 mL/min, 1.3 mg/dL gives 44.9.
    return build_discharge_rx(
        patient,
        disease_id,
        load_disease_protocol(disease_id),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key=country_key,
        discharge_datetime=DISCHARGE,
        renal=RenalDoseContext(_results(final_creatinine), country_key),
    )


def _home(patient_factory, drug: str, dose: str, frequency: str, **kwargs):
    home = HomeMedication(drug_name=drug, route="PO", dose=dose, frequency=frequency)
    patient = patient_factory(age=80, sex="M", baseline_chronic_medications=[home], **kwargs)
    patient.current_medications = [home]
    return patient


def _anticoagulants(rx) -> list[str]:
    return [drug_key(it["drug_name"]) for it in rx.items if drug_key(it["drug_name"]) in _ANTICOAGULANTS]


def _renal_holds(patient) -> list[str]:
    return [
        drug_key(e.candidate_drug)
        for e in patient.safety_skip_log
        if e.event_type == "hold" and e.verdict.rule_id == DISCHARGE_RENAL_WITHHOLD_RULE
    ]


HOME = [("Apixaban", "5mg", "bid"), ("Warfarin", "3mg", "daily")]


@pytest.mark.parametrize(("drug", "dose", "frequency"), HOME)
def test_jp_home_anticoagulant_withheld_below_15(patient_factory, drug, dose, frequency) -> None:
    patient = _home(patient_factory, drug, dose, frequency)
    fired_counters.reset()
    rx = _rx(patient, "bacterial_pneumonia", "japan", 5.0)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert fired.get("renal.discharge_dose.withheld_home_medication") == 1
    assert fired.get("renal.discharge_dose.withheld_without_band") == 1
    assert _anticoagulants(rx) == [], "no other anticoagulant is substituted"
    assert _renal_holds(patient) == [drug_key(drug)]


@pytest.mark.parametrize(("drug", "dose", "frequency"), HOME)
def test_jp_home_anticoagulant_kept_above_15(patient_factory, drug, dose, frequency) -> None:
    patient = _home(patient_factory, drug, dose, frequency)
    rx = _rx(patient, "bacterial_pneumonia", "japan", 1.3)
    assert _anticoagulants(rx) == [drug_key(drug)]
    item = next(it for it in rx.items if drug_key(it["drug_name"]) == drug_key(drug))
    assert item["renal_crcl_ml_per_minute"] == 44.9
    assert item["dose"] == dose and not item.get("renal_dose_adjusted")
    assert _renal_holds(patient) == []


@pytest.mark.parametrize(("drug", "dose", "frequency"), HOME)
def test_us_home_anticoagulant_kept_below_15(patient_factory, drug, dose, frequency) -> None:
    patient = _home(patient_factory, drug, dose, frequency)
    rx = _rx(patient, "bacterial_pneumonia", "us", 5.0)
    assert _anticoagulants(rx) == [drug_key(drug)]
    assert _renal_holds(patient) == []


def _stroke_patient(patient_factory, country_key: str, drug: str):
    """A patient with atrial fibrillation whose stroke plan picks ``drug``."""
    protocol = load_disease_protocol("cerebral_infarction")
    plan = protocol.antithrombotic_plan
    for n in range(1, 200):
        pid = f"POP-{n:06d}"
        chosen = chosen_anticoagulant(protocol, plan, country_key, pid, "ENC-1")
        if chosen and str(chosen.get("drug_id")) == drug:
            return patient_factory(patient_id=pid, age=80, sex="M", chronic_icds=["I48.91"])
    raise AssertionError(f"no patient id picks {drug}")


def test_jp_stroke_plan_warfarin_withheld_below_15(patient_factory) -> None:
    patient = _stroke_patient(patient_factory, "japan", "warfarin")
    assert _anticoagulants(_rx(patient, "cerebral_infarction", "japan", 1.3)) == ["warfarin"]
    patient = _stroke_patient(patient_factory, "japan", "warfarin")
    fired_counters.reset()
    rx = _rx(patient, "cerebral_infarction", "japan", 5.0)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert "renal.discharge_dose.withheld_home_medication" not in fired, "the plan's drug, not a home one"
    assert _anticoagulants(rx) == []
    assert _renal_holds(patient) == ["warfarin"]


@pytest.mark.parametrize("drug", ["apixaban", "warfarin"])
def test_us_stroke_plan_anticoagulant_kept_below_15(patient_factory, drug) -> None:
    patient = _stroke_patient(patient_factory, "us", drug)
    rx = _rx(patient, "cerebral_infarction", "us", 5.0)
    assert _anticoagulants(rx) == [drug]
    assert _renal_holds(patient) == []
