"""Issue #4071: no dose is charted before the time an order says administration starts.

An order's ``administration_start`` carries a clock time: the oral anticoagulant of a
complication is given from the end of the heparin lead-in, the oral step-down
of a gastrointestinal bleed from the end of the IV course, both at the onset
order time (13:00) some days later. The MAR compared ``administration_start`` as a
date, so the 08:00 slot of that day was charted before the stated start. The
first dose is now the first scheduled slot at or after the full timestamp, and
the early side of the timing jitter stops there. A maintenance order written
with a loading dose starts at midnight and is unchanged.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 26, 9, 30)
_ONSET = datetime(2026, 3, 28, 13, 0)  # complication order time, hospital day 2
_FREQ = {1: "DAILY", 2: "BID", 4: "QID"}


def _order(
    *,
    freq_per_day: int,
    administration_start: datetime,
    order_id: str = "ORD-E1-CTX-D2-dvt-1",
    ordered: datetime = _ONSET,
) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="Omeprazole 20mg",
        ordered_datetime=ordered,
        status=OrderStatus.PLACED,
        route="PO",
        frequency=_FREQ[freq_per_day],
        frequency_per_day=freq_per_day,
        administration_start=administration_start,
    )


def _mar(order: Order, days: int) -> list:
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=70, baseline_vitals=None)
    out: list = []
    for day in range(days):
        out += generate_mar(patient, [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    return out


@pytest.mark.parametrize("freq_per_day", [1, 2, 4])
def test_no_dose_before_a_timed_administer_from(freq_per_day: int) -> None:
    start = _ONSET + timedelta(days=3)
    doses = _mar(_order(freq_per_day=freq_per_day, administration_start=start), 8)
    assert doses
    assert all(m.scheduled_datetime >= start for m in doses)
    assert all(m.actual_datetime is None or m.actual_datetime >= start for m in doses)


def test_daily_order_whose_only_slot_precedes_the_start_is_first_given_next_day() -> None:
    start = _ONSET + timedelta(days=3)  # 13:00, after the 08:00 slot of that day
    doses = sorted(m.scheduled_datetime for m in _mar(_order(freq_per_day=1, administration_start=start), 8))
    assert doses[0] == datetime(2026, 4, 1, 8, 0)


def test_twice_daily_order_is_first_given_at_the_first_slot_after_the_start() -> None:
    start = _ONSET + timedelta(days=3)
    doses = sorted(m.scheduled_datetime for m in _mar(_order(freq_per_day=2, administration_start=start), 8))
    assert doses[0] == datetime(2026, 3, 31, 20, 0)


def test_midnight_start_of_a_loading_dose_maintenance_keeps_its_first_slot() -> None:
    start = datetime(2026, 3, 27)
    order = _order(freq_per_day=2, administration_start=start, ordered=_ADM + timedelta(hours=1))
    doses = sorted(m.scheduled_datetime for m in _mar(order, 4))
    assert doses[0] == datetime(2026, 3, 27, 8, 0)


def test_early_jitter_does_not_move_a_dose_before_a_midnight_start() -> None:
    # q6h slots 00/06/12/18: the 00:00 slot of the start day is at the start,
    # and the early side of the jitter must stop there.
    start = datetime(2026, 3, 27)
    for n in range(40):
        order = _order(
            freq_per_day=4,
            administration_start=start,
            order_id=f"ORD-E1-ADM-M{n:02d}-MAINT",
            ordered=_ADM + timedelta(hours=1),
        )
        doses = _mar(order, 3)
        assert all(m.actual_datetime is None or m.actual_datetime >= start for m in doses), n
