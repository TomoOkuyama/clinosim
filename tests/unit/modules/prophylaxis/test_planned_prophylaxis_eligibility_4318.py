"""The planned-prophylaxis decision and the enricher share one eligibility rule (Issue #4318).

A bleeding complication writes a hold marker only for a prophylaxis the
prophylaxis module will order. The decision made at the start of the stay reads
the same rule as the enricher, over the same medications: the patient's home
medications and the orders of the stay, so a stay that already runs a
therapeutic anticoagulation (a heparin infusion) plans no prophylaxis.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.prophylaxis.engine import dvt_prophylaxis_skip
from clinosim.simulator.daily_loop import _is_dvt_prophylaxis_planned
from clinosim.types.encounter import Order, OrderStatus, OrderType

ADMIT = datetime(2026, 1, 1, 9, 0)


def _med(name: str, frequency: str = "daily", status: OrderStatus = OrderStatus.PLACED) -> Order:
    return Order(
        order_id=f"ORD-4318-{name}",
        patient_id="PT-4318",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=ADMIT,
        status=status,
        frequency=frequency,
    )


def _protocol() -> SimpleNamespace:
    return SimpleNamespace(icd_codes={"primary": "I21.4"})


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_heparin_infusion_among_the_orders_plans_no_prophylaxis(country: str, patient_factory) -> None:
    patient = patient_factory(age=68)
    orders = [_med("Heparin", "CONTINUOUS")]
    assert not _is_dvt_prophylaxis_planned(patient, _protocol(), ADMIT, 7, orders=orders, country=country)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_anticoagulant_plans_the_prophylaxis(country: str, patient_factory) -> None:
    patient = patient_factory(age=68)
    assert _is_dvt_prophylaxis_planned(patient, _protocol(), ADMIT, 7, orders=[], country=country)
    assert _is_dvt_prophylaxis_planned(patient, _protocol(), ADMIT, 7, orders=[_med("Furosemide")], country=country)


def test_a_cancelled_anticoagulant_order_does_not_count(patient_factory) -> None:
    patient = patient_factory(age=68)
    orders = [_med("Heparin", "CONTINUOUS", OrderStatus.CANCELLED)]
    assert _is_dvt_prophylaxis_planned(patient, _protocol(), ADMIT, 7, orders=orders, country="US")


def test_the_planning_check_and_the_shared_rule_agree(patient_factory) -> None:
    patient = patient_factory(age=68)
    encounter = SimpleNamespace(admission_datetime=ADMIT, discharge_datetime=ADMIT + timedelta(days=7))
    for orders in ([], [_med("Heparin", "CONTINUOUS")], [_med("Heparin")]):
        skip, _reason = dvt_prophylaxis_skip(
            patient=patient, encounter=encounter, admission_dx_code="I21.4", orders=orders, country="US"
        )
        planned = _is_dvt_prophylaxis_planned(patient, _protocol(), ADMIT, 7, orders=orders, country="US")
        assert planned is (not skip)
