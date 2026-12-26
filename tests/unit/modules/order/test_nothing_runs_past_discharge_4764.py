"""A finished stay holds no medication order that starts or runs past its discharge, and the later phase of
a phased regimen is on the discharge prescription (Issue #4764)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.dose_text import split_phases
from clinosim.modules.order.supersede import close_orders_at_discharge
from clinosim.simulator.discharge_rx import pending_phase_doses
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_ADM = datetime(2025, 10, 1, 9, 0)
_DISCHARGE = _ADM + timedelta(days=3)
_SWITCH = datetime(2025, 10, 22)


def _order(order_id: str, **fields: object) -> Order:
    """A rivaroxaban order of stay E1."""
    values: dict = {
        "order_id": order_id,
        "patient_id": "P1",
        "encounter_id": "E1",
        "order_type": OrderType.MEDICATION,
        "display_name": "Rivaroxaban",
        "ordered_datetime": _ADM,
        "status": OrderStatus.PLACED,
        "dose_quantity": 15.0,
        "dose_unit": "mg",
        "route": "PO",
        "frequency": "BID",
    }
    values.update(fields)
    return Order(**values)


def _phases() -> tuple[Order, Order]:
    """15 mg twice daily until the switch day, then 20 mg daily."""
    first = _order("O1", administer_until=_SWITCH)
    later = _order("O1-PHASE2", administer_from=_SWITCH, prior_order_id="O1", dose_quantity=20.0, frequency="DAILY")
    return first, later


def _stay() -> SimpleNamespace:
    """A completed inpatient stay E1."""
    return SimpleNamespace(
        encounter_id="E1", encounter_type="inpatient", status="completed", discharge_datetime=_DISCHARGE
    )


def test_the_later_phase_is_removed_and_the_running_one_ends_at_discharge() -> None:
    first, later = _phases()
    orders = [first, later]
    given = SimpleNamespace(order_id="O1", actual_datetime=_DISCHARGE - timedelta(hours=1), scheduled_datetime=None)
    close_orders_at_discharge([_stay()], orders, [given])
    assert orders == [first]
    assert first.administer_until == _DISCHARGE and first.end_datetime == _DISCHARGE


def test_an_order_written_after_the_discharge_is_removed() -> None:
    late = _order("O2", ordered_datetime=_DISCHARGE + timedelta(hours=2))
    orders = [late]
    close_orders_at_discharge([_stay()], orders, [])
    assert orders == []


def test_the_prescription_states_what_is_left_of_both_phases() -> None:
    text = pending_phase_doses(list(_phases()), _DISCHARGE)["rivaroxaban"]
    assert text == "15mg PO BID x18 days, then 20mg PO daily"
    assert [p.text for p in split_phases(text) or []] == ["15mg PO BID", "20mg PO daily"]


def test_a_phase_already_reached_adds_nothing() -> None:
    assert pending_phase_doses(list(_phases()), _SWITCH + timedelta(days=1)) == {}


def test_a_stopped_order_states_no_end_after_it_stopped() -> None:
    stopped_at = _ADM + timedelta(days=1)
    order = _order("O3", status=OrderStatus.STOPPED, administer_until=_SWITCH, end_datetime=stopped_at)
    close_orders_at_discharge([_stay()], [order], [])
    assert order.administer_until == stopped_at
