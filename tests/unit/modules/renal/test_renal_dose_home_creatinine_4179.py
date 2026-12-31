"""Issue #4179: the renal dose of an antibiotic is decided when the order is
placed, from what is known then: the latest creatinine resulted by the order's
first dose, else the patient's home (chronic baseline) creatinine. A creatinine
resulted after the first dose is not read. The label-fixed first dose (US
vancomycin) is decided at placement too."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.fired_counters import reset, snapshot
from clinosim.modules.order.engine import enrich_medication_order
from clinosim.modules.renal.clearance import cockcroft_gault
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,
    _load_rules,
    apply_renal_dose_at_placement,
)
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _charted_weight,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit


def _placed(drug: str, dose: str, country: str):
    order = _order(drug, dose, country)
    enrich_medication_order(order)
    return order


def _crcl(creatinine: float) -> float:
    cg = _load_rules().cockcroft_gault
    return round(
        cockcroft_gault(
            70,
            66.7,
            creatinine,
            "M",
            age_base=cg.age_base,
            denominator=cg.denominator,
            female_factor=cg.female_factor,
            guard=True,
        ),
        1,
    )


def _place(order, results, country: str, home: float | None) -> bool:
    return apply_renal_dose_at_placement(
        order, _patient(), _ADM, order.ordered_datetime, RenalDoseContext(results, country, home)
    )


def test_a_creatinine_resulted_by_the_first_dose_wins_over_the_home_value() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    assert _place(order, [_creatinine(3.96)], "JP", home=1.0)
    assert order.renal_crcl_ml_per_minute == _crcl(3.96)
    assert (order.dose_quantity, order.frequency) == (500.0, "Q12H")


def test_without_a_result_the_home_creatinine_decides_not_a_later_result() -> None:
    """The admission panel resulted two hours after the order is not known at
    placement: the patient's home creatinine (1.0 mg/dL, CrCl above every band)
    decides, and the order keeps its written regimen."""
    order = _placed("meropenem", "1g IV q8h", "JP")
    reset()
    later = [_creatinine(3.96, _ADM + timedelta(hours=3))]
    assert _place(order, later, "JP", home=1.0)
    assert order.renal_crcl_ml_per_minute == _crcl(1.0)
    assert not order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (1.0, "Q8H")
    assert snapshot().get("renal.antibiotic_dose.placement.home_creatinine") == 1
    assert not snapshot().get("renal.antibiotic_dose.placement.decided")


def test_a_low_home_creatinine_clearance_adjusts_at_placement() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    assert _place(order, [], "JP", home=3.96)
    assert order.renal_dose_adjusted and order.renal_crcl_ml_per_minute == _crcl(3.96)


def test_nothing_known_leaves_the_order_as_written() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    reset()
    assert not _place(order, [_creatinine(3.96, _ADM + timedelta(hours=3))], "JP", home=None)
    assert order.renal_crcl_ml_per_minute is None and (order.dose_quantity, order.frequency) == (1.0, "Q8H")
    assert snapshot().get("renal.antibiotic_dose.placement.no_creatinine") == 1


def test_the_label_fixed_first_dose_drug_is_decided_at_placement() -> None:
    """US vancomycin: the maintenance regimen is decided when the order is
    placed (the written first dose is recorded by the order module)."""
    order = _placed("vancomycin", "15mg/kg IV q8-12h", "US")
    reset()
    assert _place(order, [_creatinine(3.0)], "US", home=None)
    assert order.renal_dose_adjusted and order.dose_unit == "mg"
    assert snapshot().get("renal.antibiotic_dose.placement.first_dose_label") == 1


def test_an_order_already_decided_is_not_decided_again() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    assert _place(order, [_creatinine(3.96)], "JP", home=None)
    assert not _place(order, [_creatinine(1.0)], "JP", home=None)
    assert order.renal_crcl_ml_per_minute == _crcl(3.96)
