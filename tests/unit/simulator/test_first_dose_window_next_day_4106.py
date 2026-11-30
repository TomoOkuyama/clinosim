"""Issue #4106: no scheduled slot of the next day inside the window of a first dose.

An order written late in the evening, after every slot of its day (an
escalation antibiotic at 23:31, a vasopressor infusion at 22:17), gets one
first dose 30-60 minutes after the order. That dose can fall just before or
after midnight, and the 00:00 slot of the next day was given as well: the same
order twice within minutes (meropenem at 00:10 and 00:14). The
duplicate-avoidance window of the STAT first dose applied only to the slots of
the order's own day. A scheduled slot within that window of the order's first
dose (STAT, or the first dose of an order placed after every slot of its day)
is now not given on the next day either. Slots draw no random number, so no
stream moves.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.order._mar_thresholds import MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC
from clinosim.simulator.medication_pipeline import _generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADM = datetime(2024, 6, 15, 9, 30)


def _order(ordered: datetime, *, urgency: str = "urgent", drug: str = "Meropenem 1g IV q8h") -> Order:
    return Order(
        order_id="ORD-E1-ESC-D3-Meropene",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        drug_id="meropenem",
        urgency=urgency,
        ordered_datetime=ordered,
        status=OrderStatus.PLACED,
        route="IV",
        frequency="Q8H",
        frequency_per_day=3,
    )


def _doses(order: Order, days: range) -> list:
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=70, baseline_vitals=None)
    out: list = []
    for day in days:
        out += _generate_mar(patient, [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    return sorted(out, key=lambda m: m.scheduled_datetime)


def _gaps_sec(doses: list) -> list[float]:
    times = [m.scheduled_datetime for m in doses]
    return [(b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)]


@pytest.mark.parametrize("ordered_hm", [(23, 31), (23, 0), (22, 40)])
def test_late_order_gets_no_next_day_slot_inside_the_first_dose_window(ordered_hm: tuple[int, int]) -> None:
    ordered = datetime(2024, 6, 18, *ordered_hm)
    doses = _doses(_order(ordered), range(3, 6))
    first = doses[0].scheduled_datetime
    assert timedelta(minutes=30) <= first - ordered <= timedelta(minutes=60)
    assert min(_gaps_sec(doses)) >= MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC
    # The regular schedule follows from the next slot.
    assert doses[1].scheduled_datetime == datetime(2024, 6, 19, 8, 0)


def test_late_stat_order_gets_no_next_day_slot_inside_the_first_dose_window() -> None:
    ordered = datetime(2024, 6, 18, 23, 20)
    doses = _doses(_order(ordered, urgency="stat"), range(3, 6))
    assert min(_gaps_sec(doses)) >= MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC
    assert doses[1].scheduled_datetime == datetime(2024, 6, 19, 8, 0)


def test_a_next_day_slot_outside_the_window_is_still_given() -> None:
    # Ordered 19:00 after the 16:00 slot: first dose 19:30-20:00, at least
    # half the 8-hour interval (Issue #4109: the window of a q8h order is
    # 4 hours) before the 00:00 slot, which is given.
    ordered = datetime(2024, 6, 18, 19, 0)
    doses = _doses(_order(ordered), range(3, 5))
    assert doses[1].scheduled_datetime == datetime(2024, 6, 19, 0, 0)


def test_an_order_with_an_on_time_first_slot_is_unchanged() -> None:
    ordered = datetime(2024, 6, 18, 14, 0)
    doses = _doses(_order(ordered), range(3, 5))
    assert [m.scheduled_datetime for m in doses][:3] == [
        datetime(2024, 6, 18, 16, 0),
        datetime(2024, 6, 19, 0, 0),
        datetime(2024, 6, 19, 8, 0),
    ]
