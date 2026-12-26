"""The visit before an elective admission and the tests the admission reuses from it (Issues #4681, #4701)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.locale.clinic_calendar import is_clinic_day
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.encounter.protocol import preadmission_schedule
from clinosim.modules.order.engine import place_admission_orders
from clinosim.simulator.phases import _preoperative as pre
from clinosim.types.encounter import OrderType

pytestmark = pytest.mark.unit


def test_visit_lead_time_is_in_the_window_on_a_clinic_day() -> None:
    sched = preadmission_schedule("preoperative_assessment")
    for i in range(500):
        admission = date(2024, 1, 1 + i % 28)
        day = pre.preoperative_visit_day(np.random.default_rng(i), admission, "US")
        assert day is not None and is_clinic_day(day, "US")
        lead = (admission - day).days
        # a closed day moves the visit back, at most a few days
        assert sched.min_lead_days - 4 <= lead <= sched.max_lead_days + 4 and lead >= 1


def test_visit_day_is_deterministic() -> None:
    first = pre.preoperative_visit_day(np.random.default_rng(7), date(2024, 5, 20), "US")
    assert first == pre.preoperative_visit_day(np.random.default_rng(7), date(2024, 5, 20), "US")


ELECTIVE = load_disease_protocol("elective_knee_arthroplasty")


def _ctx(window_start: date) -> SimpleNamespace:
    return SimpleNamespace(
        config=SimpleNamespace(country="US"),
        window=(window_start, date(2025, 1, 1)),
        master_seed=42,
        patient_records=[],
    )


def test_an_emergency_stay_has_no_visit() -> None:
    protocol = SimpleNamespace(admission_route="emergency")
    ctx = _ctx(date(2023, 1, 1))
    assert pre.hold_preoperative_visit("p1", date(2024, 3, 10), protocol, ctx=ctx) == frozenset()
    assert ctx.patient_records == []


def test_visit_before_the_window_start_is_not_held_and_nothing_is_reused() -> None:
    ctx = _ctx(date(2024, 3, 1))  # admission 10 March: 14+ days back is before the window
    assert pre.hold_preoperative_visit("p1", date(2024, 3, 10), ELECTIVE, ctx=ctx) == frozenset()
    assert ctx.patient_records == []


def _visit(day: date, *tests: str, resulted: bool = True) -> SimpleNamespace:
    orders = [
        SimpleNamespace(
            display_name=t,
            order_type=OrderType.IMAGING if t == "Chest_Xray" else OrderType.LAB,
            result=object() if resulted else None,
            ordered_datetime=datetime(day.year, day.month, day.day, 9),
        )
        for t in tests
    ]
    return SimpleNamespace(orders=orders)


def test_only_valid_resulted_tests_are_reused() -> None:
    admission = date(2024, 6, 1)
    valid_days = ELECTIVE.preoperative_result_reuse.valid_days
    recent = _visit(date(2024, 5, 10), "WBC", "Chest_Xray", "ECG")
    assert pre.reusable_tests([recent], ELECTIVE, admission) == {"WBC", "Chest_Xray_preop"}
    assert pre.reusable_tests([_visit(date(2024, 5, 10), "WBC", resulted=False)], ELECTIVE, admission) == frozenset()
    film = _visit(date(2024, 5, 10), "Chest_Xray", resulted=False)
    assert pre.reusable_tests([film], ELECTIVE, admission) == {"Chest_Xray_preop"}
    stale = _visit(admission - timedelta(days=valid_days + 1), "WBC")
    assert pre.reusable_tests([stale], ELECTIVE, admission) == frozenset()


def test_reused_tests_are_not_ordered_at_admission() -> None:
    def place(reused: frozenset[str]) -> list:
        return place_admission_orders(
            ELECTIVE.model_dump(),
            "p1",
            "e1",
            datetime(2024, 6, 1, 8),
            country="US",
            rng=np.random.default_rng(1),
            reused_tests=reused,
        )

    full = place(frozenset())
    reduced = place(frozenset({"WBC", "Chest_Xray_preop"}))
    gone = {o.display_name for o in full} - {o.display_name for o in reduced}
    assert gone == {"WBC", "Chest_Xray_preop"}
    kept = {o.order_id: o.ordered_datetime for o in full if o.display_name not in gone}
    assert {o.order_id: o.ordered_datetime for o in reduced} == kept  # no draw moved
