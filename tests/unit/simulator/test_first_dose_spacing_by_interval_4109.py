"""Issue #4109: the next scheduled dose after a first dose is spaced by the order's dosing interval.

A STAT once-daily azithromycin ordered in the ED got its first dose at 06:36
and the regular 08:00 slot at 07:58: a once-daily drug given twice within an
hour and a half. The duplicate-avoidance window of a first dose given off the
schedule (a STAT first dose, the first dose of an order placed after every slot
of its day, the first dose at the start of an oral switch) was a fixed 90
minutes, which suits a drug given every few hours, not a once-daily drug. A
scheduled slot that falls within half the dosing interval after the first dose
is now not given (the retiming convention after an off-schedule dose: the
schedule resumes at the following slot); 90 minutes stays the floor for
intervals shorter than three hours. The window is measured on the scheduled
times (the first dose's time and the slot's grid time). Slots draw no random
number, so no stream moves.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.order._mar_thresholds import (
    MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL,
    MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC,
)
from clinosim.modules.order.mar_schedule import first_dose_spacing_sec
from clinosim.simulator.medication_pipeline import _generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADM = datetime(2024, 6, 15, 9, 30)
_DAY = 3  # orders are written on hospital day 3 (2024-06-18)


def _order(ordered: datetime, *, drug: str, drug_id: str, frequency: str, per_day: int, route: str = "IV") -> Order:
    return Order(
        order_id=f"ORD-E1-STAT-{drug_id}",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        drug_id=drug_id,
        urgency="stat",
        ordered_datetime=ordered,
        status=OrderStatus.PLACED,
        route=route,
        frequency=frequency,
        frequency_per_day=per_day,
    )


def _azithromycin(ordered: datetime) -> Order:
    return _order(ordered, drug="Azithromycin 500mg IV daily", drug_id="azithromycin", frequency="daily", per_day=1)


def _q6h(ordered: datetime) -> Order:
    # A catalog interval (``scheduled_interval_hours: 6``): slots 00/06/12/18.
    return _order(
        ordered,
        drug="Ampicillin/Sulbactam 3g IV q6h",
        drug_id="ampicillin_sulbactam_injectable_product",
        frequency="q6h",
        per_day=4,
    )


def _q2h(ordered: datetime) -> Order:
    return _order(ordered, drug="Ondansetron 4mg IV q2h", drug_id="ondansetron", frequency="q2h", per_day=12)


def _doses(order: Order, days: range) -> list[datetime]:
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=70, baseline_vitals=None)
    out: list = []
    for day in days:
        out += _generate_mar(patient, [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    return sorted(m.scheduled_datetime for m in out)


def test_the_spacing_is_half_the_interval_with_the_90_minute_floor() -> None:
    assert MAR_FIRST_DOSE_SPACING_FRACTION_OF_INTERVAL == 0.5
    assert first_dose_spacing_sec(24.0) == 12 * 3600
    assert first_dose_spacing_sec(6.0) == 3 * 3600
    assert first_dose_spacing_sec(3.0) == MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC
    assert first_dose_spacing_sec(2.0) == MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC


def test_once_daily_stat_first_dose_shortly_before_the_daily_slot_skips_that_slot() -> None:
    # The corpus case: ordered early in the morning, the STAT first dose comes
    # 30-60 minutes later, more than 90 minutes but far less than a day before
    # the 08:00 slot. The once-daily drug is given once that day.
    ordered = datetime(2024, 6, 18, 5, 0)
    doses = _doses(_azithromycin(ordered), range(_DAY, _DAY + 3))
    first = doses[0]
    assert timedelta(minutes=30) <= first - ordered <= timedelta(minutes=60)
    assert datetime(2024, 6, 18, 8, 0) - first > timedelta(seconds=MAR_STAT_DUPLICATE_AVOIDANCE_WINDOW_SEC)
    assert doses[1:] == [datetime(2024, 6, 19, 8, 0), datetime(2024, 6, 20, 8, 0)]


def test_q6h_first_dose_two_hours_before_a_slot_skips_it() -> None:
    ordered = datetime(2024, 6, 18, 9, 15)  # first dose 09:45-10:15, about 2 h before 12:00
    doses = _doses(_q6h(ordered), range(_DAY, _DAY + 1))
    assert datetime(2024, 6, 18, 12, 0) - doses[0] < timedelta(hours=3)
    assert doses[1:] == [datetime(2024, 6, 18, 18, 0)]


def test_q6h_first_dose_four_hours_before_a_slot_keeps_it() -> None:
    ordered = datetime(2024, 6, 18, 7, 15)  # first dose 07:45-08:15, about 4 h before 12:00
    doses = _doses(_q6h(ordered), range(_DAY, _DAY + 1))
    assert datetime(2024, 6, 18, 12, 0) - doses[0] >= timedelta(hours=3)
    assert doses[1:] == [datetime(2024, 6, 18, 12, 0), datetime(2024, 6, 18, 18, 0)]


def test_q2h_keeps_the_90_minute_floor() -> None:
    # Half of two hours is shorter than the floor: a slot more than 90 minutes
    # after the first dose is given, one within 90 minutes is not.
    kept = _doses(_q2h(datetime(2024, 6, 18, 9, 15)), range(_DAY, _DAY + 1))  # first 09:45-10:15
    assert datetime(2024, 6, 18, 12, 0) in kept
    skipped = _doses(_q2h(datetime(2024, 6, 18, 10, 10)), range(_DAY, _DAY + 1))  # first 10:40-11:10
    assert datetime(2024, 6, 18, 12, 0) not in skipped
    assert datetime(2024, 6, 18, 16, 0) in skipped


def test_a_late_evening_first_dose_of_a_daily_order_skips_the_next_morning_slot() -> None:
    # The next-day window of Issue #4106 uses the same spacing: an order placed
    # after the 08:00 slot gets one first dose 30-60 minutes after the order;
    # the next morning's slot about ten hours later is within half a day.
    ordered = datetime(2024, 6, 18, 21, 30)
    order = _azithromycin(ordered)
    order.urgency = "urgent"
    doses = _doses(order, range(_DAY, _DAY + 3))
    assert doses == [doses[0], datetime(2024, 6, 20, 8, 0)]
    assert timedelta(minutes=30) <= doses[0] - ordered <= timedelta(minutes=60)
