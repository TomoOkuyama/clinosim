"""Issue #4099: a specimen collected in the ED is not deferred to the morning run.

The laboratory that serves the ED works around the clock, so a routine
specimen collected at night in the ED phase of a stay admitted through the ED
(``ed_collected``) is resulted with the turnaround cap from its collection.
A ward specimen collected at night still waits for the 06:30 run (Issue #4082).
Both timing models draw the same numbers in the same order with or without the
flag, so the later draws of the specimen's stream (value, technician, flags)
do not move.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.modules.facility.hospital_state import HospitalState, load_hospital_operations
from clinosim.modules.order._lab_result_timing import LAB_RESULT_MIN_DELAY_MINUTES
from clinosim.modules.order.engine import calculate_result_time_from_state, lab_result_time, morning_run_start
from clinosim.types.encounter import Order, OrderType

pytestmark = pytest.mark.unit

_SEEDS = range(300)
# Saturday 00:34 (the corpus case) and Friday 23:10: night collections.
_NIGHT = [datetime(2024, 6, 15, 0, 34), datetime(2024, 6, 14, 23, 10)]
# Saturday 11:00, Tuesday 18:30, Wednesday 10:00.
_DAYTIME = [datetime(2026, 1, 10, 11, 0), datetime(2026, 1, 13, 18, 30), datetime(2026, 1, 14, 10, 0)]


def _routine_cap() -> float:
    return float(load_hospital_operations()["delay_limits"]["lab"]["max_delay_minutes"]["routine"])


def _order(at: datetime, urgency: str = "routine") -> Order:
    return Order(
        order_id="ORD-ENC-1-ADM-L12",
        order_type=OrderType.LAB,
        display_name="LDL",
        urgency=urgency,
        ordered_datetime=at,
    )


def _minutes(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60.0


def _state(at: datetime, ops: dict) -> HospitalState:
    state = HospitalState()
    state.update_for_time(at, ops)
    return state


@pytest.mark.parametrize("at", _NIGHT)
def test_rule_does_not_defer_an_ed_collected_night_order(at: datetime) -> None:
    order = _order(at)
    run = morning_run_start(order)
    assert run is not None
    assert lab_result_time(order, 40.0, 120.0) >= run
    assert lab_result_time(order, 40.0, 120.0, ed_collected=True) == at + timedelta(minutes=40)
    assert lab_result_time(order, 500.0, 120.0, ed_collected=True) == at + timedelta(minutes=120)


@pytest.mark.parametrize("at", _NIGHT)
def test_stand_alone_ed_night_order_is_resulted_within_the_cap_of_its_collection(at: datetime) -> None:
    cap = _routine_cap()
    run = morning_run_start(_order(at))
    assert run is not None
    for s in _SEEDS:
        result = calculate_result_time_from_state(_order(at), None, {}, determinism.default_rng(s), ed_collected=True)
        assert LAB_RESULT_MIN_DELAY_MINUTES <= _minutes(at, result) <= cap
        assert result < run


@pytest.mark.parametrize("at", _NIGHT)
def test_state_model_ed_night_order_is_resulted_within_the_cap_of_its_collection(at: datetime) -> None:
    ops = load_hospital_operations()
    cap = _routine_cap()
    run = morning_run_start(_order(at))
    assert run is not None
    for s in range(50):
        result = calculate_result_time_from_state(
            _order(at), _state(at, ops), ops, determinism.default_rng(s), ed_collected=True
        )
        assert 0.0 < _minutes(at, result) <= cap
        assert result < run


@pytest.mark.parametrize("at", _NIGHT)
def test_ward_night_order_still_waits_for_the_morning_run(at: datetime) -> None:
    ops = load_hospital_operations()
    run = morning_run_start(_order(at))
    assert run is not None
    for s in range(50):
        assert calculate_result_time_from_state(_order(at), None, {}, determinism.default_rng(s)) >= run
        assert calculate_result_time_from_state(_order(at), _state(at, ops), ops, determinism.default_rng(s)) >= run


@pytest.mark.parametrize("urgency", ["routine", "stat"])
@pytest.mark.parametrize("at", _DAYTIME)
def test_daytime_and_stat_orders_are_unchanged_by_the_flag(urgency: str, at: datetime) -> None:
    ops = load_hospital_operations()
    for s in range(50):
        for with_state in (False, True):
            plain = calculate_result_time_from_state(
                _order(at, urgency), _state(at, ops) if with_state else None, ops, determinism.default_rng(s)
            )
            flagged = calculate_result_time_from_state(
                _order(at, urgency),
                _state(at, ops) if with_state else None,
                ops,
                determinism.default_rng(s),
                ed_collected=True,
            )
            assert flagged == plain


# --- the flag changes no draw ------------------------------------------------


def _next_draw_after(at: datetime, state: HospitalState | None, ops: dict, seed: int, ed: bool) -> float:
    rng = determinism.default_rng(seed)
    calculate_result_time_from_state(_order(at), state, ops, rng, ed_collected=ed)
    return float(rng.random())


@pytest.mark.parametrize("at", _NIGHT + _DAYTIME)
def test_stand_alone_path_draws_the_same_sequence_with_and_without_the_flag(at: datetime) -> None:
    for s in range(100):
        assert _next_draw_after(at, None, {}, s, ed=True) == _next_draw_after(at, None, {}, s, ed=False)


@pytest.mark.parametrize("at", _NIGHT)
def test_state_path_draws_the_same_sequence_with_and_without_the_flag(at: datetime) -> None:
    ops = load_hospital_operations()
    for s in range(100):
        assert _next_draw_after(at, _state(at, ops), ops, s, ed=True) == _next_draw_after(
            at, _state(at, ops), ops, s, ed=False
        )
