"""An intracranial bleed holds the planned VTE prophylaxis for the rest of the stay (Issue #4384).

The hemorrhagic transformation of a cerebral infarction declares ``hold_antithrombotics``. With
``planned_prophylaxis`` the action also writes a ``DISCONTINUE`` marker for the planned
prophylaxis drug (US enoxaparin, JP subcutaneous heparin) at the onset order time; the
prophylaxis enricher names the prophylaxis order on it (Issue #4299) and the doses charted from
the marker on are cut. No prophylaxis is ordered again in the stay (a modelling choice: no
source read gives a restart time for a hemorrhagic transformation).

The hold is written only for a prophylaxis that still runs at the onset: one that a
complication's therapeutic anticoagulant already ended (``build_dvt_prophylaxis_orders`` ends
it at that order's time) gets no marker, so no marker names no order.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules
from clinosim.modules.clinical_course.complication_handlers.stop_orders import complication_stop_orders
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD, is_stop_marker, stopped_drug
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.modules.clinical_course.test_complication_stop_orders_4184 import _FakeContext

pytestmark = pytest.mark.unit

_ONSET = datetime(2026, 6, 22, 12, 0)
_DAY = 1


def _order(name: str, drug_id: str, order_id: str, at: datetime, frequency: str = "") -> Order:
    return Order(
        order_id=order_id,
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        status=OrderStatus.PLACED,
        ordered_datetime=at,
        frequency=frequency,
    )


def test_the_intracranial_bleed_hold_covers_the_planned_prophylaxis() -> None:
    assert load_complication_action_rules().stop_actions["hold_antithrombotics"].planned_prophylaxis is True


@pytest.mark.parametrize(("country", "drug"), [("us", "Enoxaparin"), ("japan", "Heparin")])
def test_a_day_one_bleed_holds_the_planned_prophylaxis(country: str, drug: str) -> None:
    aspirin = _order("Aspirin", "aspirin", "ORD-E1-ANTITHR-D1-Aspirin-MAINT", _ONSET.replace(hour=8))
    ctx = _FakeContext(orders=[aspirin], country=country, is_dvt_prophylaxis_planned=True)
    markers = complication_stop_orders(ctx, _DAY, "hemorrhagic_transformation", "hold_antithrombotics", _ONSET)
    assert [stopped_drug(m) for m in markers] == ["Aspirin", drug]
    held = markers[-1]
    assert held.stop_reason == STOP_REASON_COMPLICATION_HOLD
    assert held.ordered_datetime == _ONSET.replace(hour=load_complication_action_rules().order_hour)
    # The prophylaxis order is placed after the loop: the enricher names it (Issue #4299).
    assert held.stops_order_id == ""


@pytest.mark.parametrize("action", ["hold_antithrombotics", "hold_anticoagulation"])
def test_a_prophylaxis_ended_by_a_complication_anticoagulant_gets_no_hold(action: str) -> None:
    # A DVT on day 3 started rivaroxaban: the prophylaxis ended at its order time
    # (build_dvt_prophylaxis_orders), so the bleed of day 6 has no prophylaxis to hold.
    onset = _ONSET + timedelta(days=5)
    doac = _order("Rivaroxaban", "rivaroxaban", "ORD-E1-COMPTX-D3-dvt-0", _ONSET + timedelta(days=2, hours=1))
    ctx = _FakeContext(orders=[doac], country="us", is_dvt_prophylaxis_planned=True)
    markers = complication_stop_orders(ctx, 6, "hemorrhagic_transformation", action, onset)
    assert [stopped_drug(m) for m in markers] == ["Rivaroxaban"]


def test_a_complication_anticoagulant_ordered_after_the_onset_does_not_end_the_prophylaxis() -> None:
    later = _order("Rivaroxaban", "rivaroxaban", "ORD-E1-COMPTX-D2-dvt-0", _ONSET + timedelta(days=1))
    ctx = _FakeContext(orders=[later], country="us", is_dvt_prophylaxis_planned=True)
    markers = complication_stop_orders(ctx, _DAY, "hemorrhagic_transformation", "hold_antithrombotics", _ONSET)
    assert "Enoxaparin" in [stopped_drug(m) for m in markers]


def _forced(country: str, force: list[dict], seed: int = 42):
    from clinosim.simulator.engine import run_forced
    from clinosim.types.config import ForcedScenario, SimulatorConfig

    return run_forced(
        ForcedScenario(
            disease_id="cerebral_infarction",
            severity="moderate",
            archetype="gradual_deterioration",
            patient_overrides={"age": 74, "sex": "M", "chronic_conditions": ["I10"]},
            force_complications=force,
        ),
        SimulatorConfig(random_seed=seed, country=country),
    )


@pytest.mark.parametrize(("country", "drug"), [("US", "enoxaparin"), ("JP", "heparin")])
def test_no_prophylaxis_dose_is_charted_after_a_bleed_on_the_second_day(country: str, drug: str) -> None:
    # The bleed is on day 2, so a whole day of the prophylaxis, ordered at admission, precedes it whatever hour the
    # patient arrived at (a day-1 bleed leaves no dose due before it when the arrival is late in the evening).
    # Whether a stay is planned the prophylaxis differs from run to run, so the stays are pooled and some must have it.
    planned = 0
    for seed in range(42, 50):
        (record,) = _forced(country, [{"name": "hemorrhagic_transformation", "day": 2}], seed).patients
        dvt = {o.order_id: o for o in record.orders if "-DVT-" in o.order_id}
        if not dvt:
            continue
        planned += 1
        (hold,) = [o for o in record.orders if is_stop_marker(o) and stopped_drug(o).lower() == drug]
        assert hold.stop_reason == STOP_REASON_COMPLICATION_HOLD
        assert hold.stops_order_id in dvt
        assert all(o.ordered_datetime < hold.ordered_datetime for o in dvt.values()), "no prophylaxis after the hold"
        stopped = dvt[hold.stops_order_id]
        assert (stopped.status, stopped.end_datetime) == (OrderStatus.STOPPED, hold.ordered_datetime)
        given = [a for a in record.medication_administrations if a.order_id in dvt]
        assert given, "doses before the bleed stay on the record"
        assert all((a.actual_datetime or a.scheduled_datetime) < hold.ordered_datetime for a in given)
    assert planned, "no stay is given the planned prophylaxis"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_prophylaxis_hold_of_a_bleed_after_a_dvt_names_an_order(country: str) -> None:
    # DVT on day 3 (therapeutic anticoagulation ends the prophylaxis), bleed on day 6.
    force = [{"name": "dvt", "day": 3}, {"name": "hemorrhagic_transformation", "day": 6}]
    (record,) = _forced(country, force).patients
    for marker in record.orders:
        if is_stop_marker(marker) and marker.stop_reason == STOP_REASON_COMPLICATION_HOLD:
            assert marker.stops_order_id, marker.display_name
