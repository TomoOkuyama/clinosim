"""``run_beta`` is ``finish_run(simulate_forward(...))``; the forward state keeps its queue and ED sampler."""

from __future__ import annotations

from dataclasses import asdict

import pytest

from clinosim.simulator.engine import finish_run, run_beta, simulate_forward
from clinosim.types.config import SimulatorConfig


def small_config(*, country: str, population: int, seed: int, start: str, end: str) -> SimulatorConfig:
    """A small cohort config over ``start``..``end`` with the snapshot at the end."""
    return SimulatorConfig(
        catchment_population=population,
        time_range=(start, end),
        random_seed=seed,
        country=country,
        snapshot_date=end,
    )


@pytest.mark.unit
def test_run_beta_equals_finish_of_forward():
    cfg = small_config(country="US", population=60, seed=7, start="2025-01-01", end="2025-03-31")
    a = run_beta(cfg)
    b = finish_run(simulate_forward(cfg))
    assert [asdict(r) for r in a.patients] == [asdict(r) for r in b.patients]
    assert {**asdict(a.metadata), "generation_timestamp": None} == {**asdict(b.metadata), "generation_timestamp": None}


@pytest.mark.unit
def test_forward_keeps_queue_and_sampler_on_ctx():
    fwd = simulate_forward(small_config(country="US", population=60, seed=7, start="2025-01-01", end="2025-03-31"))
    assert fwd.ctx.queue is not None and fwd.ctx.ed_sampler is not None
