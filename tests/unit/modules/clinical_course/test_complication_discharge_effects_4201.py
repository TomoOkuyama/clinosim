"""Issue #4201: the discharge consequences of a stay's complications are one
``ComplicationDischargeEffects`` value, contributed by the complication action
handlers in registry order and passed to ``build_discharge_rx`` unchanged.
"""

from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import timedelta

import pytest

from clinosim.modules.clinical_course import complication_handlers
from clinosim.modules.clinical_course.complication_actions import (
    complication_discharge_specs,
    complication_stopped_antibiotic_classes,
    held_home_anticoagulants,
)
from clinosim.modules.clinical_course.complication_handlers import complication_discharge_effects
from clinosim.modules.clinical_course.complication_handlers.treatment import TREATMENT
from clinosim.types.complication_discharge import ComplicationDischargeEffects
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.simulator.test_complication_regimens_3896 import _hold_marker, _home_patient
from tests.unit.simulator.test_complication_treatment_3864 import ONSET_ORDER

pytestmark = pytest.mark.unit

DISCHARGE = ONSET_ORDER + timedelta(days=3)


def _vancomycin_course() -> Order:
    return Order(
        order_id="ORD-E1-COMPTX-D4-c_diff_colitis-0",
        order_type=OrderType.MEDICATION,
        display_name="Vancomycin",
        drug_id="vancomycin",
        ordered_datetime=ONSET_ORDER,
        status=OrderStatus.PLACED,
        dose_quantity=125.0,
        dose_unit="mg",
        frequency="QID",
        frequency_per_day=4,
        route="PO",
        duration_days=10,
    )


def _stay_orders() -> list[Order]:
    """A bleed held the home warfarin and a C. difficile colitis stopped the
    levofloxacin and started oral vancomycin."""
    return [_hold_marker("Warfarin"), _hold_marker("Levofloxacin"), _vancomycin_course()]


def test_the_effects_are_the_values_of_the_three_discharge_functions() -> None:
    orders, patient = _stay_orders(), _home_patient("Warfarin")
    effects = complication_discharge_effects(
        orders, patient, "us", discharge_datetime=DISCHARGE, weight_kg=70.0, active_drugs=["Warfarin"]
    )
    excluded, spared = complication_stopped_antibiotic_classes(orders)
    specs = complication_discharge_specs(
        orders, "us", discharge_datetime=DISCHARGE, weight_kg=70.0, active_drugs=["Warfarin"]
    )
    assert specs and excluded and spared  # every field carries a value in this stay
    assert effects == ComplicationDischargeEffects(
        extra_specs=tuple(specs),
        excluded_classes=excluded,
        spared_classes=spared,
        held_anticoagulants=tuple(held_home_anticoagulants(orders, patient)),
    )
    assert effects.held_anticoagulants == ("Warfarin",)


def test_a_stay_without_a_complication_drug_has_no_effects() -> None:
    effects = complication_discharge_effects(
        [], _home_patient("Warfarin"), "us", discharge_datetime=DISCHARGE, weight_kg=70.0, active_drugs=()
    )
    assert effects == ComplicationDischargeEffects()


def test_the_treatment_handler_is_the_contributor_today() -> None:
    contributors = [h.kind for h in complication_handlers.COMPLICATION_ACTION_HANDLERS if h.discharge_effects]
    assert contributors == [TREATMENT.kind]


def test_each_handler_contributes_in_registry_order(monkeypatch) -> None:
    first = ComplicationDischargeEffects(
        extra_specs=({"drug_id": "a"},),
        excluded_classes=frozenset({"antibiotic"}),
        held_anticoagulants=("Warfarin",),
    )
    second = ComplicationDischargeEffects(
        extra_specs=({"drug_id": "b"},),
        excluded_classes=frozenset({"ppi"}),
        spared_classes=frozenset({"antibiotic.nitroimidazole"}),
        held_anticoagulants=("Warfarin", "Apixaban"),
    )
    handlers = (
        replace(TREATMENT, kind="first", order=1, discharge_effects=lambda *a, **k: first),
        replace(TREATMENT, kind="none", order=2, discharge_effects=None),
        replace(TREATMENT, kind="second", order=3, discharge_effects=lambda *a, **k: second),
    )
    monkeypatch.setattr(complication_handlers, "COMPLICATION_ACTION_HANDLERS", handlers)
    effects = complication_discharge_effects(
        [], _home_patient(), "us", discharge_datetime=DISCHARGE, weight_kg=70.0, active_drugs=()
    )
    assert effects == ComplicationDischargeEffects(
        extra_specs=({"drug_id": "a"}, {"drug_id": "b"}),
        excluded_classes=frozenset({"antibiotic", "ppi"}),
        spared_classes=frozenset({"antibiotic.nitroimidazole"}),
        held_anticoagulants=("Warfarin", "Apixaban"),
    )


def test_build_discharge_rx_takes_the_one_value_instead_of_four_keywords() -> None:
    from clinosim.simulator.discharge_rx import build_discharge_rx

    params = inspect.signature(build_discharge_rx).parameters
    assert "complication_effects" in params
    assert not {"extra_specs", "excluded_classes", "spared_classes", "held_anticoagulants"} & set(params)
