"""Issue #4179: the renal dose of an intravenous antibiotic is decided when the
order is placed, from the creatinine resulted by its first dose, so the order
states the dose that is given; the MAR only charts it. An order whose first
dose comes before any creatinine is decided on the home creatinine (see
``test_renal_dose_home_creatinine_4179``), and given as written when none is
known; the MAR never decides it."""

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


def _chart(order):
    return generate_mar(_patient(), [order], 0, _ADM, roster=StaffRoster(), rng=np.random.default_rng(0))


def test_an_order_placed_after_a_creatinine_result_is_decided_at_placement() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    results = [_creatinine(3.96)]  # resulted 30 minutes before the order
    _place(order, results, "JP")
    assert (order.dose_quantity, order.dose_unit, order.frequency) == (500.0, "mg", "Q12H")
    assert order.renal_dose_adjusted and order.renal_crcl_ml_per_minute == pytest.approx(16.4, abs=0.1)
    decided = replace(order)
    given = _chart(order)
    # The MAR charts the order as it was decided and does not change it again.
    assert order == decided
    assert given and all(m.drug_name == order.display_name and m.dose.startswith("500") for m in given)


def test_a_creatinine_resulted_after_the_first_dose_is_not_read_and_the_mar_does_not_decide() -> None:
    order = _placed("meropenem", "1g IV q8h", "JP")
    later = [_creatinine(3.96, _ADM + timedelta(hours=2))]  # resulted after the order
    _place(order, later, "JP")
    assert order.renal_crcl_ml_per_minute is None and (order.dose_quantity, order.frequency) == (1.0, "Q8H")
    _chart(order)
    assert order.renal_crcl_ml_per_minute is None and (order.dose_quantity, order.frequency) == (1.0, "Q8H")


def test_a_label_fixed_first_dose_drug_is_decided_at_placement() -> None:
    """US vancomycin: the order is placed with the table dose; the written
    15 mg/kg first dose is recorded by the order module (see
    ``tests/unit/modules/order/test_renal_dose_placement_4179.py``)."""
    order = _placed("vancomycin", "15mg/kg IV q8-12h", "US")
    _place(order, [_creatinine(3.0)], "US")
    assert order.renal_dose_adjusted and order.dose_unit == "mg"


def test_has_renal_dose_rule_reads_the_drug_and_country() -> None:
    assert has_renal_dose_rule(_order("meropenem", "1g IV q8h", "JP"), "JP")
    assert not has_renal_dose_rule(_order("piperacillin_tazobactam", "4.5g IV q8h", "JP"), "JP")
    assert not has_renal_dose_rule(_order("ceftriaxone", "1g IV daily", "US"), "US")
