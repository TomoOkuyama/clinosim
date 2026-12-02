"""A bleed's hold of the prophylaxis drug holds the prophylaxis for the rest of the stay (Issue #4384).

The prophylaxis orders are placed after the stay's loop. A bleed (``complication_hold`` stop
marker of the regimen drug, written in the loop) ends the prophylaxis at its time; no prophylaxis
order starts at or after it, so a renal dose change after the bleed does not start the drug again
and a bleed before the prophylaxis would start leaves it unordered.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.order.stop_marker import (
    STOP_REASON_ADMISSION_HOLD,
    STOP_REASON_COMPLICATION_HOLD,
    stop_marker_order,
)
from clinosim.modules.prophylaxis.engine import bleed_hold_time, build_dvt_prophylaxis_orders
from clinosim.types.encounter import Order
from tests.unit.modules.renal.test_prophylaxis_renal_dose_3449 import ADM, _cr, _record

pytestmark = pytest.mark.unit


def _hold(drug: str, at: datetime, reason: str = STOP_REASON_COMPLICATION_HOLD) -> Order:
    return stop_marker_order(
        drug,
        stops_order_id="",
        stop_reason=reason,
        encounter_id="ENC-1",
        day=(at - ADM).days,
        label="0",
        patient_id="PT-1",
        ordered_datetime=at,
        urgency="urgent",
        clinical_intent="hold",
        clinical_intent_ja="保留",
    )


def _orders(holds: list[Order], creatinines: list | None = None, country: str = "US") -> list[Order]:
    record = _record(creatinines if creatinines is not None else [_cr(-1, 0.9), _cr(50, 2.6)], age=80, weight=60.0)
    record.orders = list(holds)
    return build_dvt_prophylaxis_orders(record=record, country=country)


def test_without_a_hold_the_renal_change_splits_the_order() -> None:
    assert [o.dose_quantity for o in _orders([])] == [40.0, 30.0]


def test_a_bleed_before_the_renal_change_leaves_only_the_first_order() -> None:
    hold = _hold("Enoxaparin", ADM + timedelta(hours=28))
    orders = _orders([hold])
    assert [o.order_id for o in orders] == ["ORD-ENC-1-DVT-01"]
    assert bleed_hold_time([hold], "Enoxaparin") == hold.ordered_datetime


def test_a_bleed_before_the_prophylaxis_starts_leaves_it_unordered() -> None:
    assert _orders([_hold("Enoxaparin", ADM + timedelta(hours=2))]) == []


@pytest.mark.parametrize(("country", "drug"), [("US", "Enoxaparin"), ("JP", "Heparin")])
def test_the_hold_of_the_country_drug_is_read(country: str, drug: str) -> None:
    assert _orders([_hold(drug, ADM + timedelta(hours=2))], [], country) == []


def test_an_admission_hold_or_another_drug_does_not_end_the_prophylaxis() -> None:
    other = _hold("Apixaban", ADM + timedelta(hours=28))
    admission = _hold("Enoxaparin", ADM, reason=STOP_REASON_ADMISSION_HOLD)
    assert [o.dose_quantity for o in _orders([other, admission])] == [40.0, 30.0]
    assert bleed_hold_time([other, admission], "Enoxaparin") is None
