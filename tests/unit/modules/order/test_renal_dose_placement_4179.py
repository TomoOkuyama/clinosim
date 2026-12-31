"""Issue #4179: an antibiotic order is placed with its renal dose decided
(``order.renal_placement.decide_renal_dose_at_placement``), the label-fixed
first dose of US vancomycin recorded on the order, and the MAR generator only
charts the order: it no longer decides or rewrites a dose."""

from __future__ import annotations

import inspect
from dataclasses import replace

import numpy as np
import pytest

from clinosim.modules.order import mar
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.types.staff import StaffRoster
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _charted_weight,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit


def _chart(order, day: int = 0):
    return mar.generate_mar(_patient(), [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))


def test_the_mar_generator_takes_no_renal_context() -> None:
    assert "renal" not in inspect.signature(mar.generate_mar).parameters


def test_an_undecided_order_is_charted_as_written() -> None:
    """The MAR does not decide a renal dose: an order nobody decided keeps its
    written regimen in the MAR (it used to be re-dosed at its first dose)."""
    order = _order("meropenem", "1g IV q8h", "JP")
    given = _chart(order)
    assert order.renal_crcl_ml_per_minute is None and (order.dose_quantity, order.frequency) == (1.0, "q8h")
    assert given and all(m.dose.startswith("1") for m in given)


def test_a_placed_order_is_decided_and_the_mar_does_not_change_it() -> None:
    order = _order("meropenem", "1g IV q8h", "JP")
    decide_renal_dose_at_placement(order, _patient(), _ADM, RenalDoseContext([_creatinine(3.96)], "JP"))
    assert order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (500.0, "q12h")
    assert (order.renal_first_dose, order.renal_first_dose_name) == ("", "")
    decided = replace(order)
    given = _chart(order)
    assert order == decided
    assert given and all(m.drug_name == order.display_name and m.dose.startswith("500") for m in given)


def test_the_label_fixed_first_dose_is_recorded_at_placement_and_charted() -> None:
    """US vancomycin 15 mg/kg at a low clearance: the order states the
    maintenance regimen from placement and records the written first dose,
    which the MAR gives first (Issue #3961) without changing the order."""
    order = _order("vancomycin", "15mg/kg IV q8-12h", "US")
    written_name = order.display_name
    decide_renal_dose_at_placement(order, _patient(), _ADM, RenalDoseContext([_creatinine(3.0)], "US"))
    assert order.renal_dose_adjusted and order.dose_unit == "mg"
    assert order.renal_first_dose == "1000mg" and order.renal_first_dose_name == written_name
    decided = replace(order)
    given = _chart(order)
    assert order == decided
    assert (given[0].dose, given[0].drug_name) == ("1000mg", written_name)
    assert all(m.drug_name == order.display_name for m in given[1:])
    later = _chart(order, day=1)
    assert later and all(m.drug_name == order.display_name for m in later)


def test_a_drug_without_a_rule_or_a_one_time_dose_is_left_alone() -> None:
    order = _order("ceftriaxone", "1g IV daily", "US")
    before = replace(order)
    decide_renal_dose_at_placement(order, _patient(), _ADM, RenalDoseContext([_creatinine(4.0)], "US"))
    assert order == before
