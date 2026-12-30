"""A protocol drug stated ``only_if: fluid_overload`` (AKI furosemide, Issue #4887) is not ordered
at admission; the day loop orders it once, on the first day the patient is fluid overloaded, and
ends the course when the overload has resolved."""

from __future__ import annotations

from datetime import datetime

import numpy as np

from clinosim.modules.disease.protocol import load_disease_protocol as load_protocol
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.volume_gated_orders import (
    end_resolved_overload_courses,
    is_fluid_overloaded,
    volume_gated_order_ids,
    volume_gated_orders,
)
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import Order, OrderStatus, OrderType


def _state(volume: float) -> PhysiologicalState:
    s = PhysiologicalState()
    s.volume_status = volume
    return s


def test_fluid_overloaded_follows_the_state():
    assert is_fluid_overloaded(_state(0.30))
    assert not is_fluid_overloaded(_state(-0.30))
    assert not is_fluid_overloaded(_state(0.0))


def _admission(country: str) -> list[Order]:
    protocol = load_protocol("acute_kidney_injury")
    return place_admission_orders(
        protocol.model_dump(),
        "P1",
        "ENC1",
        datetime(2026, 1, 10, 9, 0),
        country=country,
        rng=np.random.default_rng(1),
    )


def test_admission_does_not_order_furosemide_for_aki():
    for country in ("us", "japan"):
        names = [o.display_name.lower() for o in _admission(country) if o.order_type == OrderType.MEDICATION]
        assert names and not any("furosemide" in n for n in names), (country, names)


def test_volume_gated_orders_only_for_an_overloaded_patient():
    protocol = load_protocol("acute_kidney_injury")
    kw = dict(
        encounter_id="ENC1",
        patient_id="P1",
        country_key="us",
        attending_id="A1",
        ordered_at=datetime(2026, 1, 12, 8),
        existing=[],
    )
    assert volume_gated_orders(protocol.drugs, state=_state(-0.2), **kw) == []
    orders = volume_gated_orders(protocol.drugs, state=_state(0.3), **kw)
    assert [o.drug_id for o in orders] == ["furosemide"]
    assert orders[0].ordered_datetime == datetime(2026, 1, 12, 8)
    # once ordered (or ended) in the stay, not ordered again
    assert volume_gated_orders(protocol.drugs, state=_state(0.3), **{**kw, "existing": orders}) == []


def test_course_ends_when_overload_has_resolved():
    protocol = load_protocol("acute_kidney_injury")
    orders = volume_gated_orders(
        protocol.drugs,
        state=_state(0.3),
        encounter_id="ENC1",
        patient_id="P1",
        country_key="japan",
        attending_id="A1",
        ordered_at=datetime(2026, 1, 11, 8),
        existing=[],
    )
    ids = volume_gated_order_ids(protocol.drugs, "japan", "ENC1")
    assert end_resolved_overload_courses(orders, _state(0.2), datetime(2026, 1, 12), ids) == []
    ended = end_resolved_overload_courses(orders, _state(-0.05), datetime(2026, 1, 12), ids)
    assert ended == orders
    assert orders[0].administration_end == datetime(2026, 1, 12)
    assert orders[0].status == OrderStatus.PLACED
