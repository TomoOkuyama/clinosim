"""The subcutaneous basal-insulin order of a resolved ketoacidosis stay
(Issues #3450, #4186): the protocol's ``transition_to_subcutaneous`` basal
entry at the home dose, else the weight-based start dose, ordered at the start
of the day. Draws nothing."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.locale.i18n import t
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.metabolic.ketoacidosis_transition import ketoacidosis_subcutaneous_orders
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.order.insulin_initiation import basal_insulin_start_dose
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

DAY_START = datetime(2026, 1, 3, 0, 0)


def _orders(country_key: str, home_meds, weight_kg):  # type: ignore[no-untyped-def]
    return ketoacidosis_subcutaneous_orders(
        load_disease_protocol("diabetic_ketoacidosis").drugs or {},
        country_key=country_key,
        encounter_id="ENC-1",
        patient_id="P-1",
        attending_id="PR-1",
        day=2,
        day_start=DAY_START,
        home_meds=home_meds,
        weight_kg=weight_kg,
    )


@pytest.mark.parametrize(("country_key", "country"), [("us", "US"), ("japan", "JP")])
def test_insulin_naive_stay_gets_the_weight_based_basal_order(country_key: str, country: str) -> None:
    orders = _orders(country_key, [], lambda: 70.0)
    assert orders is not None and len(orders) == 1
    order = orders[0]
    regimen = basal_insulin_start_dose(70.0)
    entry = next(
        e
        for e in load_disease_protocol("diabetic_ketoacidosis").drugs["transition_to_subcutaneous"][country_key]
        if e["drug_id"] == "insulin_glargine"
    )
    expected = protocol_medication_orders(
        {**entry, "dose": f"{regimen['dose']} {regimen['route']} {regimen['frequency']}"},
        order_id="ORD-ENC-1-DKA-SC-D2",
        encounter_id="ENC-1",
        patient_id="P-1",
        country=country,
        ordered_datetime=DAY_START,
        ordered_by="PR-1",
        urgency="urgent",
        order_set="",
    )[0]
    expected.drug_id = "insulin_glargine"
    expected.clinical_intent = t("order_intent.ketoacidosis_sc_transition", "en", day=2)
    expected.clinical_intent_ja = t("order_intent.ketoacidosis_sc_transition", "ja", day=2)
    # Issue #4402: first given at the order time, before the infusions end.
    expected.administration_start = DAY_START
    expected.first_dose_at_start = True
    assert order == expected
    assert order.order_id == "ORD-ENC-1-DKA-SC-D2"
    assert order.ordered_datetime == DAY_START
    assert (order.ordered_by, order.urgency, order.drug_id) == ("PR-1", "urgent", "insulin_glargine")


def test_home_basal_insulin_is_resumed_without_reading_the_weight() -> None:
    def no_weight() -> float:
        raise AssertionError("weight read although the home dose is resumed")

    home = [HomeMedication(drug_name="Insulin glargine", route="SC", dose="18U", frequency="daily")]
    orders = _orders("us", home, no_weight)
    assert orders is not None and len(orders) == 1
    assert (orders[0].dose_quantity, orders[0].dose_unit, orders[0].route) == (18.0, "U", "SC")


def test_protocol_without_a_basal_entry_gives_no_orders() -> None:
    assert (
        ketoacidosis_subcutaneous_orders(
            {},
            country_key="us",
            encounter_id="ENC-1",
            patient_id="P-1",
            attending_id="PR-1",
            day=2,
            day_start=DAY_START,
            home_meds=[],
            weight_kg=lambda: 70.0,
        )
        is None
    )


def test_daily_loop_has_no_private_dose_resolver_import() -> None:
    import inspect

    from clinosim.simulator import daily_loop

    source = inspect.getsource(daily_loop._transition_ketoacidosis_to_subcutaneous)
    assert "discharge_rx" not in source
    assert "protocol_medication_orders" not in source
