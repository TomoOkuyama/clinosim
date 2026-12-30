"""Issue #3409: the maintenance IV-fluid order ends once the patient eats."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.modules.order.maintenance_iv_fluid import (
    is_maintenance_iv_fluid,
    is_maintenance_iv_fluid_stopped,
    load_maintenance_iv_fluid_rules,
    stop_maintenance_iv_fluid,
)
from clinosim.simulator.vitals_pipeline import _generate_daily_io
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 3, 1, 9, 0)


def _order(
    detail: str = "NS 125 mL/h", order_type: OrderType = OrderType.MEDICATION, regimen: str = "maintenance"
) -> Order:
    return Order(
        order_id="ORD-E1-ADM-S00",
        encounter_id="E1",
        patient_id="P1",
        order_type=order_type,
        display_name=detail,
        fluid_regimen=regimen,
        ordered_datetime=ADMIT,
        status=OrderStatus.PLACED,
    )


def _day_start(day: int) -> datetime:
    return datetime(2025, 3, 1 + day)


def test_stops_after_grace_once_the_diet_is_oral() -> None:
    o = _order()
    grace = load_maintenance_iv_fluid_rules().grace_days
    assert stop_maintenance_iv_fluid([o], 3, 3 - grace + 1, _day_start(3)) == []
    assert o.status == OrderStatus.PLACED
    assert stop_maintenance_iv_fluid([o], 3, 3 - grace, _day_start(3)) == [o]
    assert o.status == OrderStatus.STOPPED
    assert o.end_datetime == _day_start(3)


def _diet(name: str, at: datetime) -> Order:
    return Order(
        order_id=f"ORD-E1-DIET-{at:%d%H}",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.DIET,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def test_waits_until_the_oral_diet_is_in_force() -> None:
    """Issue #5345: an evening admission's first diet is ordered after the next hospital day has
    begun, so the fluid is not stopped at that day's start, before the patient has the diet."""
    grace = load_maintenance_iv_fluid_rules().grace_days
    o = _order()
    soft = _diet("soft_diet", datetime(2025, 3, 2, 6, 30))  # the diet of day 0, placed on 2 March
    assert stop_maintenance_iv_fluid([o, soft], grace, 0, _day_start(1)) == []
    assert o.status == OrderStatus.PLACED
    assert stop_maintenance_iv_fluid([o, soft], grace + 1, 0, _day_start(2)) == [o]
    assert o.end_datetime == _day_start(2)


def test_not_stopped_while_the_diet_in_force_is_not_oral() -> None:
    o = _order()
    diets = [_diet("soft_diet", datetime(2025, 3, 2, 8)), _diet("NPO", datetime(2025, 3, 3, 20))]
    assert stop_maintenance_iv_fluid([o, *diets], 3, 1, _day_start(3)) == []


def test_not_stopped_without_oral_diet_before_the_cap() -> None:
    o = _order()
    assert stop_maintenance_iv_fluid([o], 3, None, _day_start(3)) == []
    assert o.status == OrderStatus.PLACED


def test_cap_stops_without_oral_diet() -> None:
    o = _order()
    day = load_maintenance_iv_fluid_rules().max_days
    assert stop_maintenance_iv_fluid([o], day, None, _day_start(day)) == [o]
    assert o.status == OrderStatus.STOPPED


@pytest.mark.parametrize(
    ("detail", "regimen"),
    [
        ("NS or LR 500-1000mL bolus, then 125-250mL/h", "bolus"),
        ("NS or LR wide open, titrate to MAP > 65", "titrated"),
        ("Parkland formula: LR 4mL × kg × %TBSA over 24h", "resuscitation"),
        ("Lactated Ringer 30 mL/kg bolus within 3 hours", "bolus"),
    ],
)
def test_bolus_and_titrated_fluids_are_not_maintenance(detail: str, regimen: str) -> None:
    o = _order(detail, regimen=regimen)
    assert not is_maintenance_iv_fluid(o)
    assert stop_maintenance_iv_fluid([o], 30, 1, _day_start(30)) == []
    assert o.status == OrderStatus.PLACED


def test_other_orders_are_untouched() -> None:
    other = _order("NS 125 mL/h")
    other.display_name = "Ceftriaxone 2 g IV daily"
    other.fluid_regimen = ""
    assert not is_maintenance_iv_fluid(other)
    assert stop_maintenance_iv_fluid([other], 30, 1, _day_start(30)) == []


def test_stopped_query_follows_end_time() -> None:
    o = _order()
    assert not is_maintenance_iv_fluid_stopped([o], _day_start(5))
    stop_maintenance_iv_fluid([o], 3, 1, _day_start(3))
    assert not is_maintenance_iv_fluid_stopped([o], _day_start(2))
    assert is_maintenance_iv_fluid_stopped([o], _day_start(3))


def _state():
    return SimpleNamespace(
        volume_status=0.0, inflammation_level=0.1, renal_function=1.0, cardiac_function=1.0, perfusion_status=1.0
    )


def test_io_has_no_iv_after_the_stop() -> None:
    patient = SimpleNamespace(patient_id="POP-000777", weight_kg=70.0)
    rng_a, rng_b = determinism.default_rng(3), determinism.default_rng(3)
    running = [_generate_daily_io(_state(), patient, d, ADMIT, rng_a) for d in range(8)]
    stopped = [_generate_daily_io(_state(), patient, d, ADMIT, rng_b, maintenance_iv_stopped=d >= 4) for d in range(8)]
    assert all(r.intake_iv_ml > 0 for r in running[4:])
    assert all(r.intake_iv_ml == 0 for r in stopped[4:])
    assert [r.intake_iv_ml for r in stopped[:4]] == [r.intake_iv_ml for r in running[:4]]
    assert [r.intake_oral_ml for r in stopped[:4]] == [r.intake_oral_ml for r in running[:4]]
    # the patient drinks to cover the stopped IV volume
    assert min(r.intake_oral_ml for r in stopped[4:]) > 800


def test_a_perioperative_fluid_is_stopped_at_oral_intake_like_a_maintenance_one() -> None:
    """Issue #4896: the ``other`` regimen ("until oral intake") stops when the patient eats."""
    o = _order("Lactated Ringer's 75-100 mL/h until oral intake", regimen="other")
    assert is_maintenance_iv_fluid(o)
    assert stop_maintenance_iv_fluid([o], 3, 2, _day_start(3)) == [o]
    assert o.status == OrderStatus.STOPPED
