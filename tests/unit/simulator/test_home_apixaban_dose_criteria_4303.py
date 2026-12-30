"""Issue #4303: a continued home apixaban is dosed by the label's counted criteria.

A home apixaban taken for atrial fibrillation was ordered in hospital at the
home 5 mg twice daily (and continued at 5 mg on the discharge prescription of a
stay of another protocol) although the patient met two of the label's criteria
for 2.5 mg twice daily (age 80 or more, body weight 60 kg or less, serum
creatinine 1.5 mg/dL or more). The one rule of ``dose_reductions`` now doses
the home medication's in-hospital order and its discharge continuation when the
patient carries the chronic diagnosis of the rule's indication
(``chronic_conditions``: I48). The in-hospital order is written before any
result of the stay, so it reads the home creatinine; the discharge reads the
stay's latest creatinine, else the home creatinine. The home regimen record is
not rewritten.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.locale.loader import load_chronic_medications
from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules, reduced_dose
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
from clinosim.types.encounter import OrderResult, OrderType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)
_PNEUMONIA = "bacterial_pneumonia"


@pytest.fixture
def body(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The charted weight and the home creatinine the rule reads."""
    values = {"kg": 70.0, "home_cr": 0.9}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: values["kg"],
    )
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda patient: values["home_cr"])
    return values


def _factory_patient_on_home_meds(patient_factory, age: int, icds=("I48.91",), meds=(("Apixaban", "5mg", "bid"),)):
    p = patient_factory(age=age, sex="F", date_of_birth=date(ADMIT.year - age, 1, 1), chronic_icds=list(icds))
    p.current_medications = [HomeMedication(drug_name=n, dose=d, route="PO", frequency=f) for n, d, f in meds]
    return p


def _home_order(patient, drug: str = "apixaban", disease_id: str = _PNEUMONIA):
    orders, _ = _generate_home_medication_orders(
        patient,
        "ENC-1",
        ADMIT,
        "PR-1",
        np.random.default_rng(0),
        disease_id=disease_id,
        country_key="us",
    )
    (order,) = [o for o in orders if o.order_type == OrderType.MEDICATION and drug_key(o.display_name) == drug]
    return order


def _discharge_item(patient, results=(), drug: str = "apixaban"):
    rx = build_discharge_rx(
        patient,
        _PNEUMONIA,
        load_disease_protocol(_PNEUMONIA),
        "DR1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key="us",
        severity="moderate",
        discharge_datetime=ADMIT + timedelta(days=5),
        renal=RenalDoseContext(list(results), "us"),
    )
    (item,) = [it for it in rx.items if drug_key(it["drug_name"]) == drug]
    return item


def _creatinine(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


@pytest.mark.parametrize(
    ("age", "kg", "home_cr", "met"),
    [
        (70, 70.0, 0.9, 0),
        (84, 70.0, 0.9, 1),
        (70, 55.0, 0.9, 1),
        (84, 55.0, 0.9, 2),
        (84, 70.0, 1.6, 2),
        (70, 55.0, 1.6, 2),
    ],
)
def test_home_apixaban_order_and_discharge_follow_the_counted_criteria(
    patient_factory, body, age, kg, home_cr, met
) -> None:
    body["kg"], body["home_cr"] = kg, home_cr
    patient = _factory_patient_on_home_meds(patient_factory, age)
    order = _home_order(patient)
    item = _discharge_item(patient)
    if met >= 2:
        assert (order.dose_quantity, order.dose_unit, order.frequency_per_day) == (2.5, "mg", 2)
        assert order.clinical_intent.startswith("Home medication (continue): Apixaban 2.5mg [")
        assert "home dose 5mg" in order.clinical_intent
        assert "2.5mg" in order.clinical_intent_ja and "5mg" in order.clinical_intent_ja
        assert "reduced" not in order.clinical_intent.lower() and "減量" not in order.clinical_intent_ja
        assert item["dose"] == "2.5mg PO BID"
    else:
        assert (order.dose_quantity, order.dose_unit) == (5.0, "mg")
        assert order.clinical_intent == "Home medication (continue): Apixaban 5mg"
        assert (item["dose"], item["frequency"]) == ("5mg", "bid")
    # The home regimen record itself is not rewritten.
    assert [(m.drug_name, m.dose) for m in patient.current_medications] == [("Apixaban", "5mg")]


def test_discharge_reads_the_stays_latest_creatinine(patient_factory, body) -> None:
    patient = _factory_patient_on_home_meds(patient_factory, 84)
    late = [_creatinine(0.9, ADMIT + timedelta(hours=1)), _creatinine(1.7, ADMIT + timedelta(days=4))]
    assert _discharge_item(patient, late)["dose"] == "2.5mg PO BID"
    body["home_cr"] = 1.8
    resolved = [_creatinine(1.8, ADMIT + timedelta(hours=1)), _creatinine(1.1, ADMIT + timedelta(days=4))]
    assert (_discharge_item(patient, resolved)["dose"]) == "5mg"


def test_apixaban_for_a_venous_thromboembolism_is_unchanged(patient_factory, body) -> None:
    """The label has no counted reduction for the treatment of DVT and PE."""
    body["kg"] = 50.0
    patient = _factory_patient_on_home_meds(patient_factory, 88, icds=("I26.99",))
    assert (_home_order(patient).dose_quantity, _discharge_item(patient)["dose"]) == (5.0, "5mg")


def test_an_atrial_fibrillation_admission_is_the_indication(patient_factory, body) -> None:
    body["kg"] = 50.0
    patient = _factory_patient_on_home_meds(patient_factory, 88, icds=("I26.99",))
    assert _home_order(patient, disease_id="atrial_fibrillation_rvr").dose_quantity == 2.5


def test_a_home_dose_at_or_below_the_label_dose_is_kept(patient_factory, body) -> None:
    body["kg"] = 50.0
    patient = _factory_patient_on_home_meds(patient_factory, 88, meds=(("Apixaban", "2.5mg", "bid"),))
    order = _home_order(patient)
    assert order.dose_quantity == 2.5
    assert order.clinical_intent == "Home medication (continue): Apixaban 2.5mg"
    assert (_discharge_item(patient)["dose"]) == "2.5mg"


def test_home_edoxaban_is_dosed_by_weight(patient_factory, body) -> None:
    """Edoxaban's weight reduction (no indication scope) goes through the same rule."""
    meds = (("Edoxaban", "60mg", "daily"),)
    body["kg"] = 55.0
    order = _home_order(_factory_patient_on_home_meds(patient_factory, 70, icds=(), meds=meds), drug="edoxaban")
    assert (order.dose_quantity, order.dose_unit) == (30.0, "mg")
    assert (
        _discharge_item(_factory_patient_on_home_meds(patient_factory, 70, icds=(), meds=meds), drug="edoxaban")["dose"]
        == "30mg PO daily"
    )
    body["kg"] = 75.0
    order = _home_order(_factory_patient_on_home_meds(patient_factory, 70, icds=(), meds=meds), drug="edoxaban")
    assert order.dose_quantity == 60.0


def test_reduced_dose_scope_and_home_creatinine() -> None:
    from types import SimpleNamespace

    patient = SimpleNamespace(age=84, date_of_birth=date(1940, 1, 1))
    common = {"patient": patient, "admission_datetime": ADMIT}
    assert reduced_dose("apixaban", 70.0, [], home_creatinine=1.6, **common) is None, "no indication"
    assert reduced_dose("apixaban", 70.0, [], conditions=["I48.91"], home_creatinine=1.6, **common) == "2.5mg PO BID"
    assert reduced_dose("apixaban", 70.0, [], conditions=["I48.91"], home_creatinine=1.2, **common) is None
    # A creatinine resulted by the decision time wins over the home value.
    results = [_creatinine(1.0, ADMIT)]
    assert (
        reduced_dose("apixaban", 70.0, [], conditions=["I48"], results=results, home_creatinine=1.6, **common) is None
    )


def test_each_chronic_condition_of_a_rule_gives_the_drug_at_home() -> None:
    chronic = load_chronic_medications()
    for drug_id, rule in load_complication_action_rules().dose_reductions.items():
        for code in rule.chronic_conditions:
            block = chronic[code]
            assert drug_id in {m.get("drug_id") for m in block["medications"]}, (drug_id, code)
