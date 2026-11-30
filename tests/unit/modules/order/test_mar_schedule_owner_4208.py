"""The MAR schedule helpers live in ``order``, not in the simulator (Issue #4208)."""

from __future__ import annotations

import pytest

from clinosim.modules.order import mar_schedule
from clinosim.simulator import medication_pipeline

pytestmark = pytest.mark.unit

_MOVED = (
    "admin_hours_from_frequency",
    "first_dose_delay_min",
    "first_dose_spacing_sec",
    "first_dose_time",
    "given_dose_text",
    "is_triggered_prn",
    "prn_category",
    "start_day",
)


@pytest.mark.parametrize("name", _MOVED)
def test_the_helper_is_defined_in_order(name: str) -> None:
    assert name in mar_schedule.__all__
    assert getattr(mar_schedule, name).__module__ == "clinosim.modules.order.mar_schedule"


@pytest.mark.parametrize("name", _MOVED)
def test_the_simulator_does_not_define_it(name: str) -> None:
    for old in (name, f"_{name}"):
        fn = getattr(medication_pipeline, old, None)
        assert fn is None or fn.__module__ == "clinosim.modules.order.mar_schedule"


def test_the_ratchet_keyed_slots_are_unchanged() -> None:
    assert mar_schedule.admin_hours_from_frequency(3) == [8, 14, 20]
    assert mar_schedule.admin_hours_from_frequency(24) == [0, 4, 8, 12, 16, 20]
