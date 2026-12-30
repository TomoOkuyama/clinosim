"""Issue #4758: a potassium supplement dose is held while the latest potassium
before the dose is at or above the hold level, and until a first potassium has
resulted; it is given again once the potassium falls below the level."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.drug_safety.hyperkalemia import (
    PotassiumHold,
    holds_potassium_supplement,
    load_hyperkalemia_rules,
    respond_to_hyperkalemia,
)
from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 1, 14, 0)


class _StubRoster:
    members: list = []

    def get_by_role(self, role: str, department: str | None = None) -> list:
        return []


def _kcl(order_id: str = "ORD-KCL") -> Order:
    return Order(
        order_id=order_id,
        encounter_id="ENC-4758",
        patient_id="POP-4758",
        order_type=OrderType.MEDICATION,
        display_name="Potassium Chloride 4 mEq/h IV continuous infusion",
        ordered_datetime=_ADMIT,
        status=OrderStatus.PLACED,
        route="IV",
        frequency="continuous",
        frequency_per_day=24,
    )


def _k(value: float, at: datetime, flag: str = "") -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="K", value=value, unit="mmol/L", flag=flag)


def _mar(day: int, hold: PotassiumHold | None) -> list:
    return generate_mar(
        PatientProfile(patient_id="POP-4758"),
        [_kcl()],
        day,
        _ADMIT,
        roster=_StubRoster(),  # type: ignore[arg-type]
        rng=np.random.default_rng(0),
        potassium_hold=hold,
    )


def _hold(*history: tuple[datetime, float]) -> PotassiumHold:
    return PotassiumHold(hold_start=None, value=history[-1][1] if history else 0.0, history=tuple(history))


def test_rules_name_the_supplement_class_and_a_cited_level() -> None:
    rule = load_hyperkalemia_rules().potassium_supplement_hold
    assert rule.classes == ["potassium_supplement"]
    assert rule.hold_at_or_above_mmol_l == 5.0
    assert holds_potassium_supplement("potassium_chloride")
    assert holds_potassium_supplement("Potassium Chloride 4 mEq/h IV continuous infusion")
    assert not holds_potassium_supplement("candesartan")


def test_a_high_potassium_holds_the_dose_with_the_value_as_the_reason() -> None:
    day1 = _mar(1, _hold((datetime(2026, 3, 1, 15, 0), 6.2)))
    assert day1
    for m in day1:
        assert m.status == "held"
        assert m.actual_datetime is None
        assert m.hold_reason == "K 6.2 mmol/L"


def test_the_level_itself_holds_and_just_below_gives() -> None:
    at = datetime(2026, 3, 1, 15, 0)
    assert all(m.status == "held" for m in _mar(1, _hold((at, 5.0))))
    assert all(m.status != "held" for m in _mar(1, _hold((at, 4.9))))


def test_the_dose_is_given_again_once_the_potassium_falls_below_the_level() -> None:
    hold = _hold((datetime(2026, 3, 1, 15, 0), 6.2), (datetime(2026, 3, 2, 12, 0), 4.6))
    by_time = {m.scheduled_datetime: m for m in _mar(1, hold)}
    before = [m for t, m in by_time.items() if t < datetime(2026, 3, 2, 12, 0)]
    after = [m for t, m in by_time.items() if t >= datetime(2026, 3, 2, 12, 0)]
    assert before and after
    assert all(m.status == "held" and m.hold_reason == "K 6.2 mmol/L" for m in before)
    assert all(m.status != "held" for m in after)


def test_no_potassium_result_yet_holds_the_dose() -> None:
    rule = load_hyperkalemia_rules().potassium_supplement_hold
    doses = _mar(0, _hold())
    assert doses
    assert all(m.status == "held" and m.hold_reason == rule.awaiting_result_reason for m in doses)
    # A dose after the first result, below the level, is given.
    hold = _hold((_ADMIT + timedelta(hours=3), 4.2))
    mars = _mar(0, hold)
    assert all(m.status == "held" for m in mars if m.scheduled_datetime < _ADMIT + timedelta(hours=3))
    assert any(m.status != "held" for m in mars)


def test_a_potassium_below_the_treatment_threshold_still_starts_the_hold_state() -> None:
    """K 5.4 is below the 6.0 order-set threshold: no orders, but the hold
    state carries the history so the supplement is held."""
    result = [_k(5.4, datetime(2026, 3, 1, 15, 0))]
    response = respond_to_hyperkalemia(
        result,
        result,
        hold=None,
        last_day=None,
        day=0,
        patient_id="POP-4758",
        encounter_id="ENC-4758",
        country="US",
        ordered_by="",
    )
    assert response.orders == ()
    assert response.last_day is None
    assert response.hold is not None
    assert response.hold.hold_start is None
    assert all(m.status == "held" for m in _mar(1, response.hold))


def test_a_hemolyzed_result_does_not_hold_the_supplement() -> None:
    """A hemolyzed (``H*``) specimen reads falsely high and is not a value of the history."""
    result = [_k(4.1, datetime(2026, 3, 1, 15, 0)), _k(6.4, datetime(2026, 3, 1, 16, 0), flag="H*")]
    response = respond_to_hyperkalemia(
        result,
        result,
        hold=None,
        last_day=None,
        day=0,
        patient_id="POP-4758",
        encounter_id="ENC-4758",
        country="US",
        ordered_by="",
    )
    assert response.hold is not None
    assert response.hold.hold_start is None  # the hemolyzed 6.4 is no trigger either
    assert response.orders == ()
    mars = [m for m in _mar(1, response.hold) if m.scheduled_datetime >= datetime(2026, 3, 1, 16, 0)]
    assert mars and all(m.status != "held" for m in mars)
