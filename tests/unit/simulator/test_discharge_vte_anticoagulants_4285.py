"""A discharge anticoagulant for venous thromboembolism meets the VTE limit (Issue #4285).

The Japanese apixaban (エリキュース錠 2.5 / 9.2.3) and rivaroxaban
(イグザレルト錠 2.13 / 9.2.2) inserts contraindicate the venous thromboembolism
indication below a creatinine clearance of 30 mL/min, and the US rivaroxaban
label (XARELTO 2.1, 8.6) says to avoid it for DVT and/or PE below 15 mL/min.
The discharge item of such a drug is left off with the documented renal hold
(``DISCHARGE_RENAL_WITHHOLD_RULE``) when it treats venous thromboembolism: the
patient carries a VTE condition, or the stay is a VTE stay. No other
anticoagulant is substituted.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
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


def _rx(patient, disease_id: str, country_key: str, final_creatinine: float):
    # An 80-year-old man of 70 kg: (140 - 80) x 70 / (72 x Cr): 2.9 mg/dL gives
    # 20.1 mL/min, 1.9 gives 30.7, 5.0 gives 11.7.
    results = [
        OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")
        for at, value in ((ADMISSION + timedelta(hours=1), 0.9), (DISCHARGE - timedelta(days=1), final_creatinine))
    ]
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
        renal=RenalDoseContext(results, country_key),
    )


def _home(patient_factory, drug: str, dose: str, frequency: str, chronic: list[str]):
    home = HomeMedication(drug_name=drug, route="PO", dose=dose, frequency=frequency)
    patient = patient_factory(age=80, sex="M", baseline_chronic_medications=[home], chronic_icds=chronic)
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


JP_HOME = [("Apixaban", "5mg", "bid"), ("Rivaroxaban", "15mg", "daily")]


@pytest.mark.parametrize(("drug", "dose", "frequency"), JP_HOME)
def test_jp_home_vte_anticoagulant_withheld_below_30(patient_factory, drug, dose, frequency) -> None:
    patient = _home(patient_factory, drug, dose, frequency, ["I82.41"])
    rx = _rx(patient, "bacterial_pneumonia", "japan", 2.9)
    assert _anticoagulants(rx) == [], "no other anticoagulant is substituted"
    assert _renal_holds(patient) == [drug_key(drug)]


@pytest.mark.parametrize(("drug", "dose", "frequency"), JP_HOME)
def test_jp_home_vte_anticoagulant_kept_from_30(patient_factory, drug, dose, frequency) -> None:
    patient = _home(patient_factory, drug, dose, frequency, ["I82.41"])
    rx = _rx(patient, "bacterial_pneumonia", "japan", 1.9)
    assert _anticoagulants(rx) == [drug_key(drug)]
    assert _renal_holds(patient) == []


@pytest.mark.parametrize(("drug", "dose", "frequency"), JP_HOME)
def test_jp_home_af_anticoagulant_kept_at_20(patient_factory, drug, dose, frequency) -> None:
    """Without a VTE indication the limit is 15 mL/min (2.4 / 2.12)."""
    patient = _home(patient_factory, drug, dose, frequency, ["I48.91"])
    rx = _rx(patient, "bacterial_pneumonia", "japan", 2.9)
    assert _anticoagulants(rx) == [drug_key(drug)]
    assert _renal_holds(patient) == []


def test_jp_home_rivaroxaban_withheld_below_15_whatever_the_indication(patient_factory) -> None:
    patient = _home(patient_factory, "Rivaroxaban", "15mg", "daily", ["I48.91"])
    rx = _rx(patient, "bacterial_pneumonia", "japan", 5.0)
    assert _anticoagulants(rx) == []
    assert _renal_holds(patient) == ["rivaroxaban"]


def test_jp_vte_stay_applies_the_vte_limit_to_a_home_apixaban(patient_factory) -> None:
    """The stay's pulmonary embolism is the drug's indication too."""
    patient = _home(patient_factory, "Apixaban", "5mg", "bid", ["I48.91"])
    rx = _rx(patient, "pulmonary_embolism", "japan", 2.9)
    assert "apixaban" not in _anticoagulants(rx)
    assert "apixaban" in _renal_holds(patient)


def test_us_home_vte_rivaroxaban_withheld_below_15(patient_factory) -> None:
    patient = _home(patient_factory, "Rivaroxaban", "20mg", "daily", ["I26.99"])
    rx = _rx(patient, "bacterial_pneumonia", "us", 5.0)
    assert _anticoagulants(rx) == []
    assert _renal_holds(patient) == ["rivaroxaban"]


@pytest.mark.parametrize("creatinine", [2.9, 1.9])
def test_us_home_vte_rivaroxaban_kept_from_15(patient_factory, creatinine) -> None:
    patient = _home(patient_factory, "Rivaroxaban", "20mg", "daily", ["I26.99"])
    rx = _rx(patient, "bacterial_pneumonia", "us", creatinine)
    assert _anticoagulants(rx) == ["rivaroxaban"]
    assert _renal_holds(patient) == []


def test_us_home_vte_apixaban_kept_below_15(patient_factory) -> None:
    patient = _home(patient_factory, "Apixaban", "5mg", "bid", ["I26.99"])
    rx = _rx(patient, "bacterial_pneumonia", "us", 5.0)
    assert _anticoagulants(rx) == ["apixaban"]
    assert _renal_holds(patient) == []


@pytest.mark.parametrize(("disease_id", "ordered"), [("bacterial_pneumonia", True), ("pulmonary_embolism", False)])
def test_admission_order_reads_the_stay_indication(patient_factory, monkeypatch, disease_id, ordered) -> None:
    """The admission order of the home drug reads the same rule (Issue #4319):
    a pulmonary embolism stay applies the VTE limit to a home apixaban. The
    usual creatinine 2.9 mg/dL gives 20.1 mL/min."""
    from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
    from clinosim.types.encounter import OrderType

    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda patient: 2.9)
    patient = _home(patient_factory, "Apixaban", "5mg", "bid", ["I48.91"])
    orders, _ = _generate_home_medication_orders(
        patient, "ENC-1", ADMISSION, "PR-1", np.random.default_rng(0), disease_id=disease_id, country_key="japan"
    )
    names = [
        drug_key(o.display_name)
        for o in orders
        if o.order_type == OrderType.MEDICATION and not o.display_name.startswith("DISCONTINUE")
    ]
    assert ("apixaban" in names) is ordered
