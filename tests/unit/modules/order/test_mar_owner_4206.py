"""The daily MAR generator lives in ``order``, not in the simulator (Issue #4206)."""

from __future__ import annotations

import pytest

from clinosim.modules.order import mar
from clinosim.simulator import daily_loop, medication_pipeline

pytestmark = pytest.mark.unit


def test_generate_mar_is_defined_in_order() -> None:
    assert mar.__all__ == ["earliest_dose_time", "generate_mar"]
    assert mar.generate_mar.__module__ == "clinosim.modules.order.mar"


def test_the_medication_pipeline_has_no_mar_generator() -> None:
    assert not hasattr(medication_pipeline, "_generate_mar")
    assert not hasattr(medication_pipeline, "generate_mar")


def test_the_daily_loop_reads_the_order_binding() -> None:
    # The tests that replace the MAR of the daily loop patch ``daily_loop.generate_mar``:
    # the name the loop and ``chart_new_orders`` look up at call time.
    assert daily_loop.generate_mar is mar.generate_mar
