"""A bleed hold of the planned VTE prophylaxis names the order it stops (Issue #4299).

A bleeding complication holds the planned prophylaxis with a stop marker written
during the stay's loop, before the POST_ENCOUNTER prophylaxis enricher places
the prophylaxis order, so the marker is written with an empty
``stops_order_id``. When the enricher places its orders it names, on every
marker of the prophylaxis drug that names no order, the prophylaxis order the
marker ends: the order of the drug's course running at the marker's time, read
in time order (the course the post-encounter stop flip ends).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.stop_marker import (
    STOP_REASON_ADMISSION_HOLD,
    STOP_REASON_COMPLICATION_HOLD,
    is_stop_marker,
    stop_marker_order,
)
from clinosim.modules.prophylaxis.enricher import enrich_prophylaxis
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.enricher import EnricherContext

ADMIT = datetime(2026, 1, 1, 9, 0)
ENC = "ENC-4299"


def _hold(drug: str, at: datetime, *, reason: str = STOP_REASON_COMPLICATION_HOLD, stops: str = "") -> Order:
    return stop_marker_order(
        drug,
        stops_order_id=stops,
        stop_reason=reason,
        encounter_id=ENC,
        day=(at - ADMIT).days,
        label="0",
        patient_id="PT-4299",
        ordered_datetime=at,
        urgency="urgent",
        clinical_intent="hold",
        clinical_intent_ja="保留",
    )


def _enrich(orders: list[Order], country: str = "US", los_hours: float = 24 * 7) -> list[Order]:
    encounter = SimpleNamespace(
        encounter_id=ENC,
        encounter_type="inpatient",
        admission_datetime=ADMIT,
        discharge_datetime=ADMIT + timedelta(hours=los_hours),
        attending_physician_id="DR-1",
    )
    rec = SimpleNamespace(
        patient=SimpleNamespace(patient_id="PT-4299", current_medications=[]),
        encounters=[encounter],
        orders=orders,
        clinical_diagnosis=SimpleNamespace(discharge_diagnosis_code="N17.9", admission_diagnosis_code="N17.9"),
    )
    enrich_prophylaxis(EnricherContext(config=SimpleNamespace(country=country), master_seed=0, records=[rec]))
    return rec.orders


@pytest.mark.parametrize(("country", "drug"), [("US", "Enoxaparin"), ("JP", "Heparin")])
def test_a_bleed_hold_of_the_planned_prophylaxis_names_the_prophylaxis_order(country: str, drug: str) -> None:
    hold = _hold(drug, ADMIT + timedelta(days=3, hours=4))
    orders = _enrich([hold], country)
    assert hold.stops_order_id == f"ORD-{ENC}-DVT-01"
    assert hold.stops_order_id in {o.order_id for o in orders if not is_stop_marker(o)}


def test_a_hold_of_another_drug_is_left_as_written() -> None:
    other = _hold("Apixaban", ADMIT + timedelta(days=3))
    _enrich([other])
    assert other.stops_order_id == ""


def test_a_marker_that_already_names_its_order_is_left_as_written() -> None:
    hold = _hold("Enoxaparin", ADMIT + timedelta(days=3), stops="ORD-ENC-4299-ADM-M01")
    _enrich([hold])
    assert hold.stops_order_id == "ORD-ENC-4299-ADM-M01"


def test_a_marker_placed_before_the_prophylaxis_order_names_no_order() -> None:
    # The prophylaxis is ordered six hours after admission: an admission hold
    # at the admission time ends no prophylaxis order.
    hold = _hold("Enoxaparin", ADMIT, reason=STOP_REASON_ADMISSION_HOLD)
    _enrich([hold])
    assert hold.stops_order_id == ""


def test_the_link_names_the_order_the_stop_flip_ends() -> None:
    # The order the marker names is the prophylaxis order the stop flip stops.
    from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip

    hold = _hold("Enoxaparin", ADMIT + timedelta(days=3, hours=4))
    orders = _enrich([hold])
    encounter = SimpleNamespace(encounter_id=ENC, admission_datetime=ADMIT)
    rec = SimpleNamespace(orders=orders, encounter=encounter, encounters=[encounter])
    enrich_discontinue_flip(EnricherContext(config=SimpleNamespace(country="US"), master_seed=0, records=[rec]))
    stopped = [o.order_id for o in orders if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.STOPPED]
    assert stopped == [hold.stops_order_id]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_stop_marker_of_a_forced_bleed_stay_names_the_stopped_prophylaxis(country: str) -> None:
    from clinosim.simulator.engine import run_forced
    from clinosim.types.config import ForcedScenario, SimulatorConfig

    dataset = run_forced(
        ForcedScenario(
            disease_id="acute_kidney_injury",
            severity="moderate",
            patient_overrides={"age": 71, "sex": "M"},
            force_complications=[{"name": "bleeding_uremic_platelet_dysfunction", "day": 3}],
            # the stay includes the hospital day the bleed is forced on, whatever length is sampled
            force_alive_through_day=6,
        ),
        SimulatorConfig(random_seed=42, country=country),
    )
    (record,) = dataset.patients
    by_id = {o.order_id: o for o in record.orders}
    markers = [o for o in record.orders if is_stop_marker(o)]
    assert markers, "the forced bleed writes the hold of the planned prophylaxis"
    for marker in markers:
        stopped = by_id.get(marker.stops_order_id)
        assert stopped is not None, marker.order_id
        assert stopped.order_id.endswith("-DVT-01")
        assert (stopped.status, stopped.end_datetime) == (OrderStatus.STOPPED, marker.ordered_datetime)
