"""A specimen collected on the snapshot day and reported after it holds no result at the snapshot (AD-32)."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.simulator.encounter_setup import withhold_results_after_snapshot
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_SNAPSHOT = datetime(2024, 6, 18, 23, 59, 59)


def _lab(order_id: str, resulted: datetime) -> Order:
    return Order(
        order_id=order_id,
        patient_id="P",
        order_type=OrderType.LAB,
        display_name="CRP",
        status=OrderStatus.RESULTED,
        ordered_datetime=datetime(2024, 6, 18, 23, 0),
        result=OrderResult(result_datetime=resulted),
    )


def test_a_result_after_the_snapshot_is_withheld_and_the_order_stays_in_progress() -> None:
    late = _lab("L1", datetime(2024, 6, 19, 8, 30))
    withhold_results_after_snapshot([late], _SNAPSHOT)
    assert late.result is None
    assert late.status == OrderStatus.IN_PROGRESS


def test_a_result_by_the_snapshot_is_kept() -> None:
    kept = _lab("L2", datetime(2024, 6, 18, 23, 30))
    withhold_results_after_snapshot([kept], _SNAPSHOT)
    assert kept.result is not None
    assert kept.status == OrderStatus.RESULTED
