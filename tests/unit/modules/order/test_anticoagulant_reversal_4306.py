"""Issue #4306: a bleed protocol orders the reversal of a held home anticoagulant.

The hemorrhagic stroke protocol authors a per-country ``drugs.anticoagulant_reversal``
block. On the admission day, once the day's results are drawn, the entries that
reverse a home anticoagulant the protocol held are ordered as one-time doses:
warfarin gets vitamin K and, from a pre-treatment PT-INR of 2, the prothrombin
complex concentrate dosed by the INR band and the weight (KCENTRA Table 1, the
ケイセントラ insert); apixaban / rivaroxaban (and edoxaban in Japan) get the
andexanet alfa bolus and two-hour infusion of the label's low or high dose;
dabigatran gets idarucizumab 5 g.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.anticoagulant_reversal import (
    anticoagulant_reversal_orders,
    factor_xa_reversal_regimen,
    load_anticoagulant_reversal_rules,
    prothrombin_complex_units_per_kg,
)
from clinosim.types.encounter import Order, OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 3, 1, 14, 30)
INR_AT = datetime(2026, 3, 1, 13, 5)


def _block() -> dict:
    return load_disease_protocol("hemorrhagic_stroke").drugs["anticoagulant_reversal"]


def _inr(value: float, at: datetime = INR_AT) -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="PT_INR", value=value)


def _orders(
    home: list[HomeMedication], country: str, results: list[OrderResult] | None = None, weight: float = 70.0
) -> list[Order]:
    return anticoagulant_reversal_orders(
        _block(),
        home,
        results if results is not None else [_inr(2.6)],
        country=country,
        weight_kg=weight,
        admission_datetime=ADMISSION,
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR1",
    )


def _summary(orders: list[Order]) -> list[tuple[str, float | None, str]]:
    return [(o.drug_id, o.dose_quantity, o.dose_unit) for o in orders]


@pytest.mark.parametrize(
    ("inr", "units"),
    [(1.9, None), (2.0, 25), (3.9, 25), (4.0, 35), (6.0, 35), (6.1, 50), (9.0, 50)],
)
def test_pcc_dose_per_kg_follows_the_label_inr_bands(inr: float, units: int | None) -> None:
    # KCENTRA Table 1 and the ケイセントラ insert give the same table.
    assert prothrombin_complex_units_per_kg(inr) == units


@pytest.mark.parametrize("country", ["US", "JP"])
def test_warfarin_gets_vitamin_k_and_pcc_dosed_by_inr_and_weight(country: str) -> None:
    orders = _orders([HomeMedication(drug_name="Warfarin", dose="3mg")], country)
    assert _summary(orders) == [("vitamin_k", 10.0, "mg"), ("prothrombin_complex_concentrate", 1750.0, "IU")]
    for o in orders:
        assert o.single_dose and o.frequency_per_day == 1 and o.route == "IV"
        assert o.ordered_datetime == INR_AT + timedelta(minutes=load_anticoagulant_reversal_rules().order_delay_minutes)
        assert o.encounter_id == "E1" and o.order_id.startswith("ORD-E1-REV-")
    (pcc,) = [o for o in orders if o.drug_id == "prothrombin_complex_concentrate"]
    assert "2.6" in pcc.clinical_intent and "25 IU/kg" in pcc.clinical_intent
    assert "ワルファリン" in pcc.clinical_intent_ja and "2.6" in pcc.clinical_intent_ja


def test_pcc_weight_is_capped_at_100_kg() -> None:
    orders = _orders([HomeMedication(drug_name="Warfarin", dose="3mg")], "US", [_inr(4.5)], weight=130.0)
    assert ("prothrombin_complex_concentrate", 3500.0, "IU") in _summary(orders)


@pytest.mark.parametrize("results", [[], [_inr(1.8)]])
def test_warfarin_without_a_dosable_inr_gets_vitamin_k_only(results: list[OrderResult]) -> None:
    orders = _orders([HomeMedication(drug_name="Warfarin", dose="3mg")], "US", results)
    assert _summary(orders) == [("vitamin_k", 10.0, "mg")]
    if not results:
        assert orders[0].ordered_datetime == ADMISSION + timedelta(
            minutes=load_anticoagulant_reversal_rules().order_delay_minutes
        )


def test_the_latest_inr_before_the_order_doses_the_pcc() -> None:
    results = [_inr(2.4, INR_AT - timedelta(hours=1)), _inr(4.2, INR_AT)]
    orders = _orders([HomeMedication(drug_name="Warfarin", dose="3mg")], "JP", results)
    assert ("prothrombin_complex_concentrate", 2450.0, "IU") in _summary(orders)


@pytest.mark.parametrize(
    ("country", "drug", "dose", "regimen"),
    [
        ("US", "apixaban", "5mg", "low"),
        ("US", "apixaban", "2.5mg", "low"),
        ("US", "rivaroxaban", "20mg", "high"),
        ("US", "rivaroxaban", "10mg", "low"),
        ("JP", "apixaban", "5mg", "low"),
        ("JP", "rivaroxaban", "15mg", "high"),
        ("JP", "rivaroxaban", "10mg", "high"),
        ("JP", "edoxaban", "60mg", "high"),
        ("JP", "edoxaban", "30mg", "high"),
    ],
)
def test_factor_xa_reversal_regimen_follows_the_label(country: str, drug: str, dose: str, regimen: str) -> None:
    assert factor_xa_reversal_regimen(drug, dose, country) == regimen


@pytest.mark.parametrize(("country", "drug", "dose"), [("US", "Apixaban", "5mg"), ("JP", "Apixaban", "5mg")])
def test_apixaban_gets_the_andexanet_bolus_then_its_two_hour_infusion(country: str, drug: str, dose: str) -> None:
    bolus, infusion = _orders([HomeMedication(drug_name=drug, dose=dose)], country)
    assert _summary([bolus, infusion]) == [("andexanet_alfa", 400.0, "mg"), ("andexanet_alfa", 480.0, "mg")]
    assert bolus.single_dose and infusion.single_dose
    assert infusion.prior_order_id == bolus.order_id
    assert "120 minutes" in infusion.clinical_intent and "120分" in infusion.clinical_intent_ja


def test_rivaroxaban_20mg_gets_the_high_dose() -> None:
    orders = _orders([HomeMedication(drug_name="Rivaroxaban", dose="20mg")], "US")
    assert _summary(orders) == [("andexanet_alfa", 800.0, "mg"), ("andexanet_alfa", 960.0, "mg")]


def test_edoxaban_is_reversed_in_japan_only() -> None:
    home = [HomeMedication(drug_name="Edoxaban", dose="60mg")]
    assert _orders(home, "US") == []
    assert _summary(_orders(home, "JP")) == [("andexanet_alfa", 800.0, "mg"), ("andexanet_alfa", 960.0, "mg")]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_dabigatran_gets_idarucizumab_5g(country: str) -> None:
    orders = _orders([HomeMedication(drug_name="Dabigatran", dose="150mg")], country)
    assert _summary(orders) == [("idarucizumab", 5.0, "g")]
    assert orders[0].single_dose


@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_reversal_without_a_held_anticoagulant(country: str) -> None:
    assert _orders([HomeMedication(drug_name="Amlodipine", dose="5mg")], country) == []
    assert _orders([], country) == []


def test_no_reversal_without_a_protocol_block() -> None:
    orders = anticoagulant_reversal_orders(
        None,
        [HomeMedication(drug_name="Warfarin", dose="3mg")],
        [_inr(2.6)],
        country="US",
        weight_kg=70.0,
        admission_datetime=ADMISSION,
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR1",
    )
    assert orders == []


def test_every_reversal_class_has_an_entry_in_each_country_it_lists() -> None:
    # The protocol block carries an entry for every class the rules reverse in
    # that country (the JP factor Xa entry is the オンデキサ insert's).
    from clinosim.codes.drugs import drug_classes

    block = _block()
    for drug, rule in load_anticoagulant_reversal_rules().reversals.items():
        for country in rule.countries:
            entries = block["japan" if country == "JP" else "us"]
            assert any(rule.antidote_class in drug_classes(e["drug_id"]) for e in entries), (drug, country)


def test_the_andexanet_infusion_dose_is_charted_after_its_bolus() -> None:
    # Every first-dose delay of the bolus ends before the infusion's earliest dose.
    from clinosim.modules.order._mar_thresholds import (
        MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE,
        MAR_STAT_FIRST_DOSE_DELAY_MINUTES,
    )

    bolus, infusion = _orders([HomeMedication(drug_name="Apixaban", dose="5mg")], "US")
    latest_bolus = bolus.ordered_datetime + timedelta(minutes=MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE)
    earliest_infusion = infusion.ordered_datetime + timedelta(minutes=MAR_STAT_FIRST_DOSE_DELAY_MINUTES)
    assert earliest_infusion >= latest_bolus
