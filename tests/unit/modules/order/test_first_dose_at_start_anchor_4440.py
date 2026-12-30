"""Issue #4440: after a first dose given at the start of an order
(``first_dose_at_start``), the following doses keep the first dose's clock
time, one dosing interval apart.

The basal insulin of a resolved diabetic ketoacidosis is first given at 00:00
of the switch day (Issue #4402). Its once-daily schedule skipped the same day's
08:00 slot (inside the spacing after the first dose) and gave the second dose
at 08:00 of the next day, 32 hours after the first. The same rule served the
other orders with a first dose at their start (the oral agent after a heparin
lead-in, the oral step-down of an IV course, the replacement of a renal dose
change), where the next regular slot could also come too early (12 hours after
a once-daily first dose at 20:00). Every gap is now the order's interval.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

import clinosim.modules.order.mar_schedule as mar_schedule
from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 1, 1, 14, 30)
_FREQ = {1: "DAILY", 2: "BID", 3: "TID", 4: "QID"}


def _order(*, freq_per_day: int, start: datetime, at_start: bool = True, ordered: datetime | None = None) -> Order:
    return Order(
        order_id="ORD-E1-DKA-SC-D2-glargine",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="Omeprazole 20mg",
        ordered_datetime=ordered or start,
        status=OrderStatus.PLACED,
        route="PO",
        frequency=_FREQ[freq_per_day],
        frequency_per_day=freq_per_day,
        administration_start=start,
        first_dose_at_start=at_start,
    )


def _scheduled(order: Order, days: range) -> list[datetime]:
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=34, baseline_vitals=None)
    out: list[datetime] = []
    for day in days:
        out += [
            m.scheduled_datetime
            for m in generate_mar(patient, [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
        ]
    return sorted(out)


def test_once_daily_first_dose_at_midnight_keeps_midnight() -> None:
    """The ketoacidosis case: first dose 00:00 of hospital day 2, then every 24 h."""
    start = datetime(2026, 1, 3, 0, 0)
    doses = _scheduled(_order(freq_per_day=1, start=start), range(0, 6))
    assert doses == [start + timedelta(days=k) for k in range(4)]


@pytest.mark.parametrize(
    ("freq_per_day", "start"),
    [
        (1, datetime(2026, 1, 3, 20, 0)),  # a renal change at the 20:00 slot to once daily
        (1, datetime(2026, 1, 3, 14, 37)),  # an oral step-down at the end of an infusion
        (2, datetime(2026, 1, 3, 15, 30)),
        (3, datetime(2026, 1, 3, 4, 0)),
        (4, datetime(2026, 1, 3, 23, 10)),
    ],
)
def test_every_gap_after_a_first_dose_at_the_start_is_the_interval(freq_per_day: int, start: datetime) -> None:
    doses = _scheduled(_order(freq_per_day=freq_per_day, start=start), range(0, 7))
    assert doses[0] == start
    interval = timedelta(hours=24 / freq_per_day)
    assert len(doses) > 3
    assert all(later - earlier == interval for earlier, later in zip(doses, doses[1:], strict=False))


def test_order_without_a_first_dose_at_its_start_keeps_the_regular_slots() -> None:
    """``administration_start`` alone (a maintenance order after a load) is unchanged:
    the first slot at or after it, then the regular slots."""
    start = datetime(2026, 1, 3, 0, 0)
    doses = _scheduled(_order(freq_per_day=1, start=start, at_start=False), range(0, 5))
    assert [d.hour for d in doses] == [8, 8, 8]


def test_anchored_times_of_a_day() -> None:
    start = datetime(2026, 1, 3, 15, 30)
    order = _order(freq_per_day=2, start=start)
    # Hospital day 2 is the start day: the dose after the first falls on day 3.
    assert mar_schedule.anchored_dose_times(order, 2, _ADM, 12.0, first_dose_at=start) == []
    assert mar_schedule.anchored_dose_times(order, 3, _ADM, 12.0, first_dose_at=start) == [
        datetime(2026, 1, 4, 3, 30),
        datetime(2026, 1, 4, 15, 30),
    ]
    assert mar_schedule.anchored_dose_times(_order(freq_per_day=2, start=start, at_start=False), 3, _ADM, 12.0) is None
