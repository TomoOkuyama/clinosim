"""Issue #4651: the daily renal review does not write a new order of a drug a class switch
has replaced. The supersede pass runs after the stay and ends the replaced order, so the review in
the day loop used to see it as still running and re-ordered it beside its replacement."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.order.renal_placement import renal_dose_changes
from clinosim.modules.order.supersede import class_switch_replacement, supersede_orders
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.types.encounter import Order
from tests.invariants.cif import RecordView
from tests.invariants.rules import renal_change_after_class_switch as invariant
from tests.unit.modules.order.test_renal_dose_review_4316 import _HOME, _day_start, _placed
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _charted_weight,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit


def _review(orders: list[Order], results, day: int, country: str = "US") -> list[Order]:
    return renal_dose_changes(
        orders,
        _patient(),
        _ADM,
        RenalDoseContext(list(results), country, _HOME),
        day=day,
        not_before=_day_start(day),
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR",
    )


def _meropenem_switch(day: int) -> Order:
    switch = _order("meropenem", "1g IV q8h", "US")
    switch.order_id = "ORD-E1-ESC-D3-Meropene"
    switch.ordered_datetime = _day_start(day) + timedelta(hours=10)
    return switch


def test_the_replaced_drug_is_not_reviewed_after_the_switch() -> None:
    pip = _placed("piperacillin_tazobactam", "4.5g IV q6h", "US")
    switch = _meropenem_switch(3)
    results = [_creatinine(4.0, _day_start(5) + timedelta(hours=6))]  # a band change for the running pip-tazo
    assert [o.drug_id for o in _review([pip], results, 5)] != []  # reviewed when nothing replaced it
    assert class_switch_replacement(pip, [pip, switch]) is switch
    assert _review([pip, switch], results, 5) == []


def test_a_review_before_the_switch_stands() -> None:
    pip = _placed("piperacillin_tazobactam", "4.5g IV q6h", "US")
    switch = _meropenem_switch(5)
    switch.ordered_datetime = _day_start(5) + timedelta(hours=12)
    results = [_creatinine(4.0, _day_start(5) + timedelta(hours=6))]  # resulted before the switch
    assert class_switch_replacement(pip, [pip, switch], until=_day_start(5) + timedelta(hours=6)) is None
    marker, replacement = _review([pip, switch], results, 5)
    assert marker.stops_order_id == pip.order_id and replacement.prior_order_id == pip.order_id


def test_the_same_drug_and_an_unrelated_drug_do_not_replace() -> None:
    pip = _placed("piperacillin_tazobactam", "4.5g IV q6h", "US")
    same = _placed("piperacillin_tazobactam", "4.5g IV q6h", "US")
    same.order_id = "ORD-E1-ADM-M02"
    same.ordered_datetime = pip.ordered_datetime + timedelta(days=1)
    vanco = _order("vancomycin", "1g IV q12h", "US")
    vanco.order_id = "ORD-E1-ADM-M03"
    vanco.ordered_datetime = pip.ordered_datetime + timedelta(days=1)
    assert class_switch_replacement(pip, [pip, same, vanco]) is None


def test_the_invariant_reports_a_change_that_stops_an_order_the_switch_ended() -> None:
    def _o(order_id: str, **kw) -> dict:
        return {"order_id": order_id, "order_type": "medication", "encounter_id": "E1", "status": "placed", **kw}

    ended = _o("A", status="stopped", stop_reason="superseded")
    marker = _o(
        "STOP-A",
        display_name="DISCONTINUE: Piperacillin",
        stop_reason="renal_dose_change",
        stops_order_id="A",
        ordered_datetime="2025-03-01T07:00:00",
    )
    view = RecordView.of({"orders": [ended, marker], "encounters": [{"encounter_id": "E1"}]}, None, {})
    assert [v.item for v in invariant.violations(view)] == ["order A (superseded)"]
    before = _o("A", status="stopped", stop_reason="renal_dose_change")
    view = RecordView.of({"orders": [before, marker], "encounters": [{"encounter_id": "E1"}]}, None, {})
    assert list(invariant.violations(view)) == []


def test_supersede_still_ends_the_replaced_order() -> None:
    pip = _placed("piperacillin_tazobactam", "4.5g IV q6h", "US")
    switch = _meropenem_switch(3)
    supersede_orders([pip, switch], [])
    assert pip.stop_reason == "superseded"
