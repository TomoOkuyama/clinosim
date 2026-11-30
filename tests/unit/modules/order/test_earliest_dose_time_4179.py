"""Issue #4179: the earliest time a dose of an order is given, the first dose
whose renal dose is decided at placement and in the MAR alike."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.order.mar import earliest_dose_time
from clinosim.types.encounter import Order

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 28, 15, 0)


def test_the_order_time_not_before_the_admission_or_the_ed_arrival() -> None:
    later = Order(ordered_datetime=_ADM + timedelta(hours=2))
    assert earliest_dose_time(later, _ADM) == _ADM + timedelta(hours=2)
    early = Order(ordered_datetime=_ADM - timedelta(hours=3))
    assert earliest_dose_time(early, _ADM) == _ADM
    ed_arrival = _ADM - timedelta(hours=2)
    assert earliest_dose_time(early, _ADM, ed_arrival) == ed_arrival
