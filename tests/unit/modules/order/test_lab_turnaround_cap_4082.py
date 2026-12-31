"""Issue #4082: one turnaround rule for lab results, with or without a hospital state.

The documented cap is ``delay_limits.lab.max_delay_minutes.<stat|routine>`` of the
hospital configuration. It bounds the analytic turnaround of a lab result: from
the collection, or, for a routine specimen collected at night and deferred to
the morning run, from the start of that run. The stand-alone timing model (no
``HospitalState``: forced scenarios, unknown-condition admissions) reads the
same key through the same loader as the state model, and the multiplicative
jitter of the state model never carries a result past the cap. The cap clamps
values only: every path draws the same numbers, in the same order, as before.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.modules.facility.hospital_state import HospitalState, load_hospital_operations
from clinosim.modules.order._lab_result_timing import (
    CONGESTION_EXTRA_MEAN_MINUTES,
    CONGESTION_PROBABILITY,
    NIGHT_MORNING_START_HOUR,
    NIGHT_MORNING_START_MINUTE,
    POST_NIGHT_ADDITIONAL_MEAN_MINUTES,
    POST_NIGHT_ADDITIONAL_STD_MINUTES,
    ROUTINE_LAB_BASE_MEAN_MINUTES,
    ROUTINE_LAB_BASE_STD_MINUTES,
    STAT_LAB_BASE_MEAN_MINUTES,
    STAT_LAB_BASE_STD_MINUTES,
)
from clinosim.modules.order._state_delay_thresholds import STATE_DELAY_JITTER_MEAN, STATE_DELAY_JITTER_STD
from clinosim.modules.order.engine import calculate_result_time_from_state
from clinosim.types.encounter import Order, OrderType

pytestmark = pytest.mark.unit

_SEEDS = range(600)
# Saturday 11:00 (weekend), Tuesday 18:30 (evening), Wednesday 10:00 (weekday day shift).
_DAYTIME = [datetime(2026, 1, 10, 11, 0), datetime(2026, 1, 13, 18, 30), datetime(2026, 1, 14, 10, 0)]
# Saturday 00:34 and Friday 23:10: night collections deferred to the morning run.
_NIGHT = [datetime(2026, 1, 10, 0, 34), datetime(2026, 1, 9, 23, 10)]


def _cap(urgency: str, ops: dict | None = None) -> float:
    ops = load_hospital_operations() if ops is None else ops
    return float(ops["delay_limits"]["lab"]["max_delay_minutes"][urgency])


def _order(urgency: str, at: datetime) -> Order:
    return Order(
        order_id="ORD-ENC-1-ADM-L12",
        order_type=OrderType.LAB,
        display_name="TSH",
        urgency=urgency,
        ordered_datetime=at,
    )


def _minutes(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60.0


def _morning_run(at: datetime) -> datetime:
    run = at.replace(hour=NIGHT_MORNING_START_HOUR, minute=NIGHT_MORNING_START_MINUTE, second=0)
    return run + timedelta(days=1) if at.hour >= NIGHT_MORNING_START_HOUR else run


@pytest.mark.parametrize("urgency", ["routine", "stat"])
@pytest.mark.parametrize("at", _DAYTIME)
def test_stand_alone_turnaround_never_exceeds_the_configured_cap(urgency: str, at: datetime) -> None:
    cap = _cap(urgency)
    worst = max(
        _minutes(at, calculate_result_time_from_state(_order(urgency, at), None, {}, determinism.default_rng(s)))
        for s in _SEEDS
    )
    assert worst <= cap


def test_stand_alone_cap_is_read_from_the_given_hospital_configuration() -> None:
    at = _DAYTIME[0]
    ops = {"delay_limits": {"lab": {"max_delay_minutes": {"stat": 30, "routine": 90}}}}
    worst = max(
        _minutes(at, calculate_result_time_from_state(_order("routine", at), None, ops, determinism.default_rng(s)))
        for s in _SEEDS
    )
    assert worst <= 90.0


@pytest.mark.parametrize("at", _NIGHT)
def test_stand_alone_night_collection_waits_for_the_morning_run_and_is_capped_from_it(at: datetime) -> None:
    run = _morning_run(at)
    cap = _cap("routine")
    for s in _SEEDS:
        result = calculate_result_time_from_state(_order("routine", at), None, {}, determinism.default_rng(s))
        assert result >= run
        assert _minutes(run, result) <= cap


_LOW_CAPS = {"stat": 30, "routine": 80}


def _saturated_state(at: datetime, ops: dict) -> HospitalState:
    state = HospitalState()
    state.update_for_time(at, ops)
    for _ in range(40):
        state.add_to_queue("lab", ops, until=at + timedelta(hours=6))
    return state


@pytest.mark.parametrize("urgency", ["routine", "stat"])
def test_state_model_jitter_never_carries_a_result_past_the_cap(urgency: str) -> None:
    # A configuration whose cap the saturated delay reaches, so the jitter acts on the cap itself.
    ops = {
        **load_hospital_operations(),
        "delay_limits": {"lab": {"max_load_factor": 1.5, "max_delay_minutes": _LOW_CAPS}},
    }
    at = _DAYTIME[0]
    cap = _cap(urgency, ops)
    assert _saturated_state(at, ops).calculate_delay("lab", urgency, ops) == cap
    worst = max(
        _minutes(
            at,
            calculate_result_time_from_state(
                _order(urgency, at), _saturated_state(at, ops), ops, determinism.default_rng(s)
            ),
        )
        for s in _SEEDS
    )
    assert worst <= cap


def test_state_model_night_deferral_is_kept() -> None:
    ops = load_hospital_operations()
    at = _NIGHT[1]
    for s in range(50):
        result = calculate_result_time_from_state(
            _order("routine", at), _saturated_state(at, ops), ops, determinism.default_rng(s)
        )
        assert result >= _morning_run(at)


# --- the draws are the ones the model made before the cap ---------------------


def _next_draw_after(order: Order, state: HospitalState | None, ops: dict, seed: int) -> float:
    rng = determinism.default_rng(seed)
    calculate_result_time_from_state(order, state, ops, rng)
    return float(rng.random())


@pytest.mark.parametrize("urgency", ["routine", "stat"])
@pytest.mark.parametrize("at", _DAYTIME + _NIGHT)
def test_stand_alone_path_draws_the_documented_sequence(urgency: str, at: datetime) -> None:
    for s in range(100):
        ref = determinism.default_rng(s)
        if urgency == "stat":
            ref.normal(STAT_LAB_BASE_MEAN_MINUTES, STAT_LAB_BASE_STD_MINUTES)
        else:
            ref.normal(ROUTINE_LAB_BASE_MEAN_MINUTES, ROUTINE_LAB_BASE_STD_MINUTES)
        if at in _NIGHT and urgency == "routine":
            ref.normal(POST_NIGHT_ADDITIONAL_MEAN_MINUTES, POST_NIGHT_ADDITIONAL_STD_MINUTES)
        elif ref.random() < CONGESTION_PROBABILITY:
            ref.exponential(CONGESTION_EXTRA_MEAN_MINUTES)
        assert _next_draw_after(_order(urgency, at), None, {}, s) == float(ref.random())


def test_state_path_draws_one_jitter_normal() -> None:
    ops = load_hospital_operations()
    at = _DAYTIME[0]
    for s in range(100):
        ref = determinism.default_rng(s)
        ref.normal(STATE_DELAY_JITTER_MEAN, STATE_DELAY_JITTER_STD)
        assert _next_draw_after(_order("routine", at), _saturated_state(at, ops), ops, s) == float(ref.random())
