"""Issue #2648: the 24-hour fluid output counts more than urine."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.simulator.vitals_pipeline import _generate_daily_io

pytestmark = pytest.mark.unit


def _io(day: int, seed: int = 7):
    state = SimpleNamespace(
        volume_status=1.0, inflammation_level=0.0, renal_function=1.0, cardiac_function=1.0, perfusion_status=1.0
    )
    patient = SimpleNamespace(patient_id="POP-000123", weight_kg=70.0)
    return _generate_daily_io(state, patient, day, datetime(2025, 3, 1, 9, 0), determinism.default_rng(seed))


def test_some_days_record_stool_output() -> None:
    days = [_io(d, seed=d) for d in range(1, 15)]
    # "other" output = stool (some days) + the estimated insensible loss (every day, Issue #3271)
    insensible = min(r.output_other_ml for r in days)
    assert insensible >= 800
    assert any(r.output_other_ml > insensible for r in days)
    for r in days:
        assert r.net_balance_ml == r.intake_iv_ml + r.intake_oral_ml - (
            r.output_urine_ml + r.output_drain_ml + r.output_other_ml
        )
