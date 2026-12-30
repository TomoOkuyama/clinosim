"""Issue #4251: one apixaban dose on every path that applies the label rule.

The US atrial fibrillation and stroke protocols prescribed the sentence "5mg
PO BID (2.5mg BID if age>=80, weight<=60kg, or Cr>=1.5)". The label rule (2.5
mg twice daily with at least two of age 80 or more, body weight 60 kg or less,
serum creatinine 1.5 mg/dL or more; ``dose_reductions`` ``at_least_of``) is
now applied by the discharge prescription (the stay's results, the latest
creatinine) and by the in-stay anticoagulant of a stroke's antithrombotic
plan (the creatinine resulted by the order time), so the item and the order
state one dose, and the FHIR dosage is generated from it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.antithrombotic_plan import chosen_anticoagulant
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult, OrderType
from clinosim.types.patient import ChronicCondition
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,  # autouse: the charted weight is the patient's weight_kg
)

pytestmark = pytest.mark.unit

_STROKE = "cerebral_infarction"
_AF = "atrial_fibrillation_rvr"
_REDUCED = "2.5mg PO BID"


@pytest.fixture
def charted(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    weight = {"kg": 70.0}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: weight["kg"],
    )
    return weight


def _creatinine(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


def _discharge_items(patient, disease: str, results, *, encounter_id: str = "ENC-1", renal: bool = True):
    rx = build_discharge_rx(
        patient,
        disease,
        load_disease_protocol(disease),
        "DR1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id=encounter_id,
        country_key="us",
        severity="moderate",
        discharge_datetime=ADMIT + timedelta(days=5),
        renal=RenalDoseContext(results, "us") if renal else None,
    )
    return [it for it in rx.items if drug_key(it["drug_name"]) == "apixaban"]


@pytest.mark.parametrize(
    ("age", "kg", "creatinine", "dose"),
    [
        (70, 55.0, 1.8, _REDUCED),
        (84, 55.0, 1.0, _REDUCED),
        (84, 70.0, 1.6, _REDUCED),
        (84, 70.0, 1.0, "5mg PO BID"),
        (70, 70.0, 1.0, "5mg PO BID"),
    ],
)
def test_af_discharge_apixaban_states_one_dose(patient_factory, charted, age, kg, creatinine, dose) -> None:
    charted["kg"] = kg
    items = _discharge_items(
        patient_factory(age=age, date_of_birth=date(ADMIT.year - age, 1, 1)),
        _AF,
        [_creatinine(creatinine, ADMIT + timedelta(hours=1))],
    )
    assert [it["dose"] for it in items] == [dose]
    assert (items[0]["dose_en"], items[0]["dose_ja"]) == ("", "")


def test_without_the_stays_results_the_creatinine_does_not_count(patient_factory, charted) -> None:
    items = _discharge_items(patient_factory(age=84, date_of_birth=date(ADMIT.year - 84, 1, 1)), _AF, [], renal=False)
    assert [it["dose"] for it in items] == ["5mg PO BID"]


def test_the_latest_creatinine_of_the_stay_decides_at_discharge(patient_factory, charted) -> None:
    results = [_creatinine(1.9, ADMIT + timedelta(hours=1)), _creatinine(1.2, ADMIT + timedelta(days=4))]
    items = _discharge_items(patient_factory(age=84, date_of_birth=date(ADMIT.year - 84, 1, 1)), _AF, results)
    assert [it["dose"] for it in items] == ["5mg PO BID"], "the admission value has resolved by discharge"


def test_pulmonary_embolism_apixaban_is_not_reduced(patient_factory, charted) -> None:
    """The label has no such reduction for the treatment of DVT and PE."""
    charted["kg"] = 50.0
    patient = patient_factory(age=88, date_of_birth=date(ADMIT.year - 88, 1, 1))
    for seed in range(30):
        rx = build_discharge_rx(
            patient,
            "pulmonary_embolism",
            load_disease_protocol("pulmonary_embolism"),
            "DR1",
            ADMIT,
            np.random.default_rng(seed),
            encounter_id=f"ENC-{seed}",
            country_key="us",
            renal=RenalDoseContext([_creatinine(2.0, ADMIT + timedelta(hours=1))], "us"),
        )
        found = [it["dose"] for it in rx.items if drug_key(it["drug_name"]) == "apixaban"]
        if found:
            # Issue #4762: the first-week dose is the item's instruction, not the dose.
            assert found == ["5mg PO BID"]
            return
    raise AssertionError("no apixaban discharge item for pulmonary embolism")


def _apixaban_encounter(protocol) -> str:
    """An encounter id whose hash-weighted US anticoagulant is apixaban."""
    for n in range(1, 50):
        if chosen_anticoagulant(protocol, protocol.antithrombotic_plan, "us", "P1", f"E{n}")["drug_id"] == "apixaban":
            return f"E{n}"
    raise AssertionError("no encounter id picks apixaban")


def _stroke(age: int, weight: float, creatinine: float):
    """A US moderate stroke stay of a patient with atrial fibrillation and no
    home anticoagulant, on the day the plan starts apixaban."""
    stay = _stay("us")
    stay.protocol = load_disease_protocol(_STROKE)
    stay.disease_id = _STROKE
    stay.encounter_id = _apixaban_encounter(stay.protocol)
    stay.patient.age = age
    stay.patient.date_of_birth = date(ADMIT.year - age, 1, 1)
    stay.patient.weight_kg = weight
    stay.patient.chronic_conditions = [ChronicCondition(code="I48.91")]
    run = _run(creatinine=creatinine)
    start_day = stay.protocol.antithrombotic_plan.by_country["us"].anticoagulant_start_day["moderate"]
    dl._apply_antithrombotic_plan(stay, run, start_day)
    (order,) = [o for o in run.orders if o.order_type == OrderType.MEDICATION and o.drug_id == "apixaban"]
    (item,) = [
        it
        for it in build_discharge_rx(
            stay.patient,
            _STROKE,
            stay.protocol,
            "DR1",
            ADMIT,
            np.random.default_rng(0),
            encounter_id=stay.encounter_id,
            country_key="us",
            severity="moderate",
            renal=RenalDoseContext(run.lab_results, "us"),
        ).items
        if drug_key(it["drug_name"]) == "apixaban"
    ]
    return order, item


@pytest.mark.parametrize(
    ("age", "weight", "creatinine", "mg", "dose"),
    [
        (84, 55.0, 1.0, 2.5, _REDUCED),
        (84, 70.0, 1.7, 2.5, _REDUCED),
        (70, 58.0, 1.5, 2.5, _REDUCED),
        (84, 70.0, 1.0, 5.0, "5mg PO BID"),
    ],
)
def test_stroke_plan_order_and_discharge_agree(age, weight, creatinine, mg, dose) -> None:
    order, item = _stroke(age, weight, creatinine)
    assert (order.dose_quantity, order.dose_unit, order.frequency_per_day) == (mg, "mg", 2)
    assert item["dose"] == dose


def test_the_reduced_item_is_rendered_from_the_structured_dose(patient_factory, charted) -> None:
    from clinosim.modules.output.fhir_r4.medications.medications import _build_discharge_rx_dosage

    charted["kg"] = 55.0
    (item,) = _discharge_items(patient_factory(age=84, date_of_birth=date(ADMIT.year - 84, 1, 1)), _AF, [])
    dosage = _build_discharge_rx_dosage(item, item["dose"], item["route"], "Apixaban", "", "US")
    assert dosage["doseAndRate"] == [
        {"doseQuantity": {"value": 2.5, "unit": "mg", "system": "http://unitsofmeasure.org", "code": "mg"}}
    ]
    assert "if" not in dosage["text"] and "2.5" in dosage["text"], dosage["text"]
