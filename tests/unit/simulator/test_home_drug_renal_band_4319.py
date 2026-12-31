"""Issue #4319: the admission order of a continued home drug is dosed by the
oral renal band its discharge item reads.

The discharge prescription doses an item of a drug listed under
``oral_bands`` of ``renal_antibiotic_dosing.yaml`` (edoxaban US and JP,
acamprosate US, the Japanese apixaban and warfarin withholds) for the
creatinine clearance, but the in-hospital order of the same home drug had no
renal dose step: one stay ordered the home dose in hospital and the band's dose
at discharge, and a new band for a home drug needed a core edit. The admission
order now reads the same band through the renal module, decided when it is
placed from the patient's usual creatinine: a band below the dose orders the
band's dose, a clearance the label rules out withholds the drug (logged), and a
drug without a band keeps the home dose. A new band is a data change only (the
temporary-band test below).
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from clinosim.age_bands import age_in_years
from clinosim.codes.drugs import drug_key
from clinosim.locale.loader import hold_reason_display
from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal import renal_antibiotic_dose
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, oral_withhold_reason
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
from clinosim.types.encounter import OrderResult, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)
DISCHARGE = ADMIT + timedelta(days=5)
_PNEUMONIA = "bacterial_pneumonia"
# A man aged 60 charted at 70 kg: Cockcroft-Gault clearance 77.8 / creatinine.
_AGE, _KG = 60, 70.0


@pytest.fixture
def home_cr(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The charted weight (fixed) and the usual creatinine the order reads."""
    values = {"cr": 1.0}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg", lambda *args, **kwargs: _KG
    )
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda patient: values["cr"])
    return values


def _patient_on_home_drug(patient_factory, drug: str, dose: str, frequency: str):
    p = patient_factory(age=_AGE, sex="M", date_of_birth=date(ADMIT.year - _AGE, 1, 1), chronic_icds=["N18.4"])
    p.current_medications = [HomeMedication(drug_name=drug, dose=dose, route="PO", frequency=frequency)]
    return p


def _home_orders(patient, country_key: str):
    orders, _ = _generate_home_medication_orders(
        patient, "ENC-1", ADMIT, "PR-1", np.random.default_rng(0), disease_id=_PNEUMONIA, country_key=country_key
    )
    return [o for o in orders if o.order_type == OrderType.MEDICATION and not o.display_name.startswith("DISCONTINUE")]


def _discharge_items(patient, country_key: str, creatinine: float):
    results = [
        OrderResult(
            result_datetime=DISCHARGE - timedelta(days=1),
            performed_by="T",
            lab_name="Creatinine",
            value=creatinine,
            unit="mg/dL",
            flag="",
        )
    ]
    rx = build_discharge_rx(
        patient,
        _PNEUMONIA,
        load_disease_protocol(_PNEUMONIA),
        "DR1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key=country_key,
        severity="moderate",
        discharge_datetime=DISCHARGE,
        renal=RenalDoseContext(results, country_key),
    )
    return rx.items


@pytest.mark.parametrize(
    ("country_key", "drug", "dose", "frequency", "creatinine", "ordered"),
    [
        # Acamprosate (US): 333 mg three times daily at 30-50 mL/min, withheld at 30 or below.
        ("us", "Acamprosate", "666mg", "tid", 2.0, "333mg"),
        ("us", "Acamprosate", "666mg", "tid", 3.0, None),
        ("us", "Acamprosate", "666mg", "tid", 1.0, "666mg"),
        # Edoxaban (US and JP): 30 mg once daily at 15-50 mL/min, withheld below 15.
        ("us", "Edoxaban", "60mg", "daily", 2.0, "30mg"),
        ("jp", "Edoxaban", "60mg", "daily", 3.0, "30mg"),
        ("jp", "Edoxaban", "60mg", "daily", 6.0, None),
        # Apixaban and warfarin (JP): withheld below 15 mL/min, no dose band.
        ("jp", "Apixaban", "5mg", "bid", 6.0, None),
        ("jp", "Apixaban", "5mg", "bid", 2.0, "5mg"),
        ("jp", "Warfarin", "3mg", "daily", 6.0, None),
        ("jp", "Warfarin", "3mg", "daily", 2.0, "3mg"),
    ],
)
def test_admission_order_and_discharge_item_carry_one_renal_dose(
    patient_factory, home_cr, country_key, drug, dose, frequency, creatinine, ordered
) -> None:
    home_cr["cr"] = creatinine
    patient = _patient_on_home_drug(patient_factory, drug, dose, frequency)
    orders = [o for o in _home_orders(patient, country_key) if drug_key(o.display_name) == drug.lower()]
    items = [
        it for it in _discharge_items(patient, country_key, creatinine) if drug_key(it["drug_name"]) == drug.lower()
    ]
    # The Cockcroft-Gault clearance of the fixed age (in completed years) at admission and weight.
    age_years = age_in_years(patient.date_of_birth, ADMIT)  # completed years (Issue #4557)
    crcl = round((140 - age_years) * _KG / (72 * creatinine), 1)
    if ordered is None:
        assert orders == [] and items == []
        holds = [e for e in patient.safety_skip_log if e.event_type == "hold" and e.candidate_drug == drug]
        # The admission withhold, logged like a renal admission hold, and the discharge withhold.
        assert sorted(e.verdict.rule_id for e in holds) == [
            DISCHARGE_RENAL_WITHHOLD_RULE,
            "medication-hold:renal_impairment",
        ]
        (hold,) = [e for e in holds if e.verdict.rule_id != DISCHARGE_RENAL_WITHHOLD_RULE]
        assert hold.active_conflict == hold_reason_display(oral_withhold_reason(), "en")
        assert hold.active_conflict_ja == hold_reason_display(oral_withhold_reason(), "ja")
        return
    (order,) = orders
    (item,) = items
    assert f"{order.dose_quantity:g}{order.dose_unit}" == ordered == item["dose"]
    assert order.renal_crcl_ml_per_minute == crcl == item["renal_crcl_ml_per_minute"]
    assert order.renal_dose_adjusted is (ordered != dose)
    if ordered != dose:
        assert order.clinical_intent == (
            f"Home medication (continue): {drug} {ordered} "
            f"[label dose for creatinine clearance {crcl:.0f} mL/min; home dose {dose}]"
        )
        assert f"CCr {crcl:.0f} mL/分" in order.clinical_intent_ja and dose in order.clinical_intent_ja
        assert "reduced" not in order.clinical_intent.lower() and "減量" not in order.clinical_intent_ja
    else:
        assert order.clinical_intent == f"Home medication (continue): {drug} {dose}"
    # The home regimen record itself is not rewritten.
    assert [(m.drug_name, m.dose) for m in patient.current_medications] == [(drug, dose)]


def test_drug_without_a_band_keeps_the_home_dose(patient_factory, home_cr) -> None:
    home_cr["cr"] = 6.0
    patient = _patient_on_home_drug(patient_factory, "Amlodipine", "5mg", "daily")
    (order,) = _home_orders(patient, "us")
    assert (order.dose_quantity, order.renal_crcl_ml_per_minute, order.renal_dose_adjusted) == (5.0, None, False)


def test_a_band_of_another_country_does_not_apply(patient_factory, home_cr) -> None:
    """The Japanese warfarin withhold is not a US rule (the US label states no renal dose)."""
    home_cr["cr"] = 6.0
    (order,) = _home_orders(_patient_on_home_drug(patient_factory, "Warfarin", "3mg", "daily"), "us")
    assert (order.dose_quantity, order.renal_crcl_ml_per_minute) == (3.0, None)


def test_a_new_band_for_a_home_drug_is_a_data_change(patient_factory, home_cr, monkeypatch, tmp_path: Path) -> None:
    """The contributor scenario "add a renal rule": an entry under
    ``oral_bands`` (here a temporary amlodipine band, not a real label
    rule) doses the admission order and the discharge item of the home drug,
    with no code change."""
    real = Path(renal_antibiotic_dose._REF)
    text = real.read_text(encoding="utf-8")
    assert text.rstrip().splitlines()[-1].startswith("      "), "oral_bands is the last block of the file"
    temporary = tmp_path / real.name
    temporary.write_text(
        text.rstrip("\n")
        + "\n  amlodipine:\n    US:\n      bands:\n        - {max_crcl: 50, dose_mg: 2.5, interval_hours: 24}\n",
        encoding="utf-8",
    )
    renal_antibiotic_dose._load_rules.cache_clear()
    monkeypatch.setattr(renal_antibiotic_dose, "_REF", temporary)
    try:
        home_cr["cr"] = 2.0
        patient = _patient_on_home_drug(patient_factory, "Amlodipine", "5mg", "daily")
        (order,) = _home_orders(patient, "us")
        (item,) = [it for it in _discharge_items(patient, "us", 2.0) if drug_key(it["drug_name"]) == "amlodipine"]
        assert (order.dose_quantity, order.dose_unit, order.renal_dose_adjusted) == (2.5, "mg", True)
        assert item["dose"] == "2.5mg"
    finally:
        monkeypatch.undo()
        renal_antibiotic_dose._load_rules.cache_clear()


def test_one_admission_renal_rule_per_drug() -> None:
    """A drug has one admission renal rule in a country: the clearance band of
    the renal module (``oral_bands``) or the withhold limit of ``drug_safety``
    (``renal_medication_rules.yaml``), never both (Issue #4432: a drug may be
    banded in one country and withheld in the other, enoxaparin)."""
    from clinosim.modules.drug_safety.admission_holds import renal_hold_limit

    banded = renal_antibiotic_dose._load_rules().oral_bands
    assert banded, "the oral bands are loaded"
    for drug, by_country in banded.items():
        for country in by_country:
            assert renal_hold_limit(drug, country) is None, f"{drug} {country}: a band and a withhold limit"
    assert renal_hold_limit("enoxaparin", "JP") is not None
    assert "US" in banded["enoxaparin"] and renal_hold_limit("enoxaparin", "US") is None


# --- Issue #4432: US enoxaparin, the label's 30 mg once daily below 30 mL/min ---


def _home_enoxaparin(patient_factory, dose: str = "40mg", frequency: str = "daily"):
    patient = _patient_on_home_drug(patient_factory, "Enoxaparin", dose, frequency)
    patient.current_medications[0] = dataclasses.replace(patient.current_medications[0], route="SC")
    return patient


@pytest.mark.parametrize(
    ("creatinine", "dose"),
    [
        (4.0, "30mg"),  # clearance 19.4: the Lovenox label's 30 mg once daily below 30 mL/min
        (2.7, "30mg"),  # 28.8
        (2.5, "40mg"),  # 31.1: no adjustment at 30 to < 50 mL/min
        (1.0, "40mg"),
    ],
)
def test_us_enoxaparin_is_dosed_down_below_30_not_held(patient_factory, home_cr, creatinine, dose) -> None:
    home_cr["cr"] = creatinine
    patient = _home_enoxaparin(patient_factory)
    (order,) = _home_orders(patient, "us")
    (item,) = [it for it in _discharge_items(patient, "us", creatinine) if it["drug_name"] == "Enoxaparin"]
    assert f"{order.dose_quantity:g}{order.dose_unit}" == dose == item["dose"]
    assert order.renal_dose_adjusted is (dose == "30mg")
    assert not [e for e in patient.safety_skip_log if e.event_type == "hold" and e.candidate_drug == "Enoxaparin"]


def test_us_enoxaparin_with_another_cadence_keeps_its_dose(patient_factory, home_cr) -> None:
    """The 30 mg every 12 hours of the label's 2.2 (hip or knee replacement) is not Table 1's regimen."""
    home_cr["cr"] = 4.0
    (order,) = _home_orders(_home_enoxaparin(patient_factory, "30mg", "q12h"), "us")
    assert (order.dose_quantity, order.renal_dose_adjusted) == (30.0, False)


def test_jp_enoxaparin_is_still_withheld_below_30(patient_factory, home_cr) -> None:
    """クレキサン: contraindicated below 30 mL/min (2.4), no dose band."""
    home_cr["cr"] = 4.0
    patient = _home_enoxaparin(patient_factory)
    assert _home_orders(patient, "jp") == []
    assert [e for e in patient.safety_skip_log if e.event_type == "hold" and e.candidate_drug == "Enoxaparin"]
