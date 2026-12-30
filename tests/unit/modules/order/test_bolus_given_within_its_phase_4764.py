"""A bolus that is the first phase of an infusion is charted before the phase ends (Issue #4764)."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.order.mar import generate_mar
from clinosim.modules.staff.engine import generate_roster
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_ADM = datetime(2025, 10, 1, 9, 0)
_ORDERED = _ADM + timedelta(days=2, hours=1)


@pytest.mark.parametrize("order_id", [f"O-{i}" for i in range(5)])
def test_the_bolus_is_not_given_after_its_stated_end(order_id: str) -> None:
    end = _ORDERED + timedelta(minutes=10)
    bolus = Order(
        order_id=order_id,
        patient_id="P1",
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name="Amiodarone 150mg IV",
        ordered_datetime=_ORDERED,
        status=OrderStatus.PLACED,
        dose_quantity=150.0,
        dose_unit="mg",
        route="IV",
        frequency="once",
        frequency_per_day=1,
        single_dose=True,
        administration_end=end,
    )
    given = generate_mar(
        PatientProfile(patient_id="P1"),
        [bolus],
        2,
        _ADM,
        roster=generate_roster("medium", "US", np.random.default_rng(0)),
        rng=np.random.default_rng(0),
    )
    assert len(given) == 1 and _ORDERED <= given[0].actual_datetime < end
