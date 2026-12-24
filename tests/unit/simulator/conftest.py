"""Shared helpers for the simulator unit tests."""

from __future__ import annotations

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
