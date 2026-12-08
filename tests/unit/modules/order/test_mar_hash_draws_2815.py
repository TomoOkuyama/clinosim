"""Issue #2815: MAR refusal and timing jitter come from hashes of the administration."""

from __future__ import annotations

import statistics

import pytest

from clinosim import determinism

pytestmark = pytest.mark.unit


def test_sha_normal_is_deterministic() -> None:
    assert determinism.sha_normal("a|b", 5.0, 10.0) == determinism.sha_normal("a|b", 5.0, 10.0)
    assert determinism.sha_normal("a|b", 5.0, 10.0) != determinism.sha_normal("a|c", 5.0, 10.0)


def test_sha_normal_has_the_stated_mean_and_sd() -> None:
    xs = [determinism.sha_normal(f"salt-{i}", 5.0, 10.0) for i in range(20000)]
    assert abs(statistics.fmean(xs) - 5.0) < 0.3
    assert abs(statistics.pstdev(xs) - 10.0) < 0.3


def test_dose_times_and_status_do_not_depend_on_the_stream() -> None:
    """Refusal and jitter are hashes of the administration: charting an order on
    any stream gives the same times and statuses, which the renal dose review
    (``renal_placement._doses_at``, charting the order alone on a fresh stream)
    relies on to read the times of the stay's own MAR."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    import numpy as np

    from clinosim.modules.order.engine import enrich_medication_order
    from clinosim.modules.order.mar import generate_mar
    from clinosim.types.encounter import Order, OrderStatus, OrderType
    from clinosim.types.staff import StaffRoster

    admission = datetime(2024, 4, 5, 13, 30)
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=60, baseline_vitals=None)
    order = enrich_medication_order(
        Order(
            order_id="ORD-E1-HM-01",
            encounter_id="E1",
            patient_id="P1",
            order_type=OrderType.MEDICATION,
            display_name="Metoprolol",
            ordered_datetime=admission + timedelta(minutes=60),
            status=OrderStatus.PLACED,
            route="PO",
            frequency="BID",
        ),
        "25mg",
    )

    def charted(seed: int) -> list[tuple]:
        mars = [
            m
            for day in range(6)
            for m in generate_mar(
                patient, [order], day, admission, roster=StaffRoster(), rng=np.random.default_rng(seed + day)
            )
        ]
        return [(m.scheduled_datetime, m.actual_datetime, m.status) for m in mars]

    assert charted(0) == charted(1000) and len(charted(0)) > 5
