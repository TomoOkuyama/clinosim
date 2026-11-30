"""Issue #4179: the renal dose of an intravenous antibiotic is decided when the
order is placed, from the creatinine resulted by its first dose, so the order
states the dose that is given; the MAR only charts it. An order whose first
dose comes before any creatinine, and an order whose label fixes the first
dose, are still decided at the first dose."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from clinosim.modules.order.engine import enrich_medication_order
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,
    apply_renal_dose_at_placement,
    has_renal_dose_rule,
)
from clinosim.types.staff import StaffRoster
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


def _place(order, results, country: str) -> None:
    apply_renal_dose_at_placement(order, _patient(), _ADM, order.ordered_datetime, RenalDoseContext(results, country))


def _chart(order, results, country: str):
    return generate_mar(
        _patient(),
        [order],
        0,
        _ADM,
        roster=StaffRoster(),
        rng=np.random.default_rng(0),
        renal=RenalDoseContext(results, country),
    )


def test_an_order_placed_after_a_creatinine_result_is_decided_at_placement() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    results = [_creatinine(3.96)]  # resulted 30 minutes before the order
    _place(order, results, "JP")
    assert (order.dose_quantity, order.dose_unit, order.frequency) == (500.0, "mg", "Q12H")
    assert order.renal_dose_adjusted and order.renal_crcl_ml_min == pytest.approx(16.4, abs=0.1)
    decided = replace(order)
    given = _chart(order, results, "JP")
    # The MAR charts the order as it was decided and does not change it again.
    assert order == decided
    assert given and all(m.drug_name == order.display_name and m.dose.startswith("500") for m in given)


def test_no_creatinine_resulted_by_the_first_dose_leaves_the_decision_to_the_first_dose() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    later = [_creatinine(3.96, _ADM + timedelta(hours=2))]  # resulted after the order
    _place(order, later, "JP")
    assert order.renal_crcl_ml_min is None and (order.dose_quantity, order.frequency) == (1.0, "Q8H")
    _chart(order, later, "JP")
    assert order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (500.0, "Q12H")


def test_a_label_fixed_first_dose_is_decided_at_the_first_dose() -> None:
    """US vancomycin: the order as placed states the written 15 mg/kg, which is
    the first dose given; the table dose follows from the first dose on."""
    order = _placed("vancomycin", "15mg/kg IV q8-12h", "US")
    results = [_creatinine(3.0)]
    _place(order, results, "US")
    assert order.renal_crcl_ml_min is None and (order.dose_quantity, order.dose_unit) == (15.0, "mg/kg")
    written_name = order.display_name
    given = _chart(order, results, "US")
    assert order.renal_dose_adjusted and order.dose_unit == "mg"
    assert given[0].drug_name == written_name


def test_has_renal_dose_rule_reads_the_drug_and_country() -> None:
    assert has_renal_dose_rule(_order("meropenem", "1g IV q8h", "JP"), "JP")
    assert not has_renal_dose_rule(_order("piperacillin_tazobactam", "4.5g IV q8h", "JP"), "JP")
    assert not has_renal_dose_rule(_order("ceftriaxone", "1g IV daily", "US"), "US")
