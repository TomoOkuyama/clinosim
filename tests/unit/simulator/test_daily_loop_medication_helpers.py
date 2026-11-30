"""The two medication helpers of the daily loop (Issue #4133).

``running_medication_names`` is the list of running medication names the
drug-safety gate of a complication or plan start receives, and
``chart_new_orders`` charts the doses of orders started during a hospital day
with the stay's arguments and an own generator.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.modules.order.stop_marker import make_stop_marker
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)


def _med(name: str, *, drug_id: str = "", status: OrderStatus = OrderStatus.PLACED) -> Order:
    return Order(order_type=OrderType.MEDICATION, display_name=name, drug_id=drug_id, status=status)


def test_running_names_are_the_medication_orders_still_running_in_order() -> None:
    orders = [
        _med("Aspirin 100mg PO daily", drug_id="aspirin"),
        _med("Heparin 5000 units SC q8h", drug_id="heparin"),
        Order(order_type=OrderType.LAB, display_name="CBC"),
        _med(""),
        _med("Ceftriaxone 1g IV q24h", drug_id="ceftriaxone"),
    ]
    run = SimpleNamespace(orders=orders)
    assert dl.running_medication_names(run) == [
        "Aspirin 100mg PO daily",
        "Heparin 5000 units SC q8h",
        "Ceftriaxone 1g IV q24h",
    ]


def test_a_later_stop_marker_removes_the_drug_and_the_marker_is_not_a_name() -> None:
    orders = [
        _med("Aspirin 100mg PO daily", drug_id="aspirin"),
        _med("Heparin 5000 units SC q8h", drug_id="heparin"),
        _med(make_stop_marker("Heparin")),
    ]
    assert dl.running_medication_names(SimpleNamespace(orders=orders)) == ["Aspirin 100mg PO daily"]


def test_a_drug_restarted_after_its_stop_runs_again_with_every_order_of_it() -> None:
    orders = [
        _med("Heparin 5000 units SC q8h", drug_id="heparin"),
        _med(make_stop_marker("Heparin")),
        _med("Heparin 5000 units SC q12h", drug_id="heparin"),
    ]
    assert dl.running_medication_names(SimpleNamespace(orders=orders)) == [
        "Heparin 5000 units SC q8h",
        "Heparin 5000 units SC q12h",
    ]


def test_an_order_of_a_drug_with_no_placed_order_is_not_running() -> None:
    orders = [_med("Aspirin 100mg PO daily", drug_id="aspirin", status=OrderStatus.CANCELLED)]
    assert dl.running_medication_names(SimpleNamespace(orders=orders)) == []


def _capture(monkeypatch) -> list[tuple[tuple, dict]]:
    calls: list[tuple[tuple, dict]] = []

    def fake_generate_mar(*args, **kwargs):
        calls.append((args, kwargs))
        return [f"dose:{o.display_name}" for o in args[1]]

    monkeypatch.setattr(dl, "generate_mar", fake_generate_mar)
    return calls


def _stay_inputs() -> SimpleNamespace:
    return SimpleNamespace(
        patient=object(), admission_time=ADMIT, department="neurology", roster=object(), child=object()
    )


def _run_inputs(mars: list) -> SimpleNamespace:
    """The stay's hold state, as sentinels: ``chart_new_orders`` passes it on unchanged (Issue #4174)."""
    return SimpleNamespace(mars=mars, potassium_hold=object(), aki=object(), lactate=object())


def test_chart_new_orders_passes_the_stay_arguments_and_its_own_generator(monkeypatch) -> None:
    calls = _capture(monkeypatch)
    stay = _stay_inputs()
    run = _run_inputs(["earlier"])
    orders = [_med("Norepinephrine 0.05 mcg/kg/min IV")]
    dl.chart_new_orders(stay, run, orders, 3, 12345)
    assert run.mars == ["earlier", "dose:Norepinephrine 0.05 mcg/kg/min IV"]
    (args, kwargs), *rest = calls
    assert not rest
    assert args == (stay.patient, orders, 3, ADMIT)
    assert set(kwargs) == {"department", "roster", "rng", "child", "potassium_hold", "aki", "lactate"}
    assert (kwargs["department"], kwargs["roster"], kwargs["child"]) == ("neurology", stay.roster, stay.child)
    # Issue #4174: the stay's holds, as the daily MAR pass passes them.
    assert (kwargs["potassium_hold"], kwargs["aki"], kwargs["lactate"]) == (run.potassium_hold, run.aki, run.lactate)
    assert kwargs["rng"].integers(0, 2**31, 8).tolist() == (
        determinism.default_rng(12345).integers(0, 2**31, 8).tolist()
    )


def test_chart_new_orders_passes_renal_only_when_given(monkeypatch) -> None:
    calls = _capture(monkeypatch)
    renal = RenalDoseContext([], "us")
    dl.chart_new_orders(_stay_inputs(), _run_inputs([]), [_med("Vancomycin 1g IV q12h")], 2, 7, renal=renal)
    (_, kwargs), *_ = calls
    assert set(kwargs) == {"department", "roster", "rng", "child", "potassium_hold", "aki", "lactate", "renal"}
    assert kwargs["renal"] is renal
