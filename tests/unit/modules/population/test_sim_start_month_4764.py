"""The window start may be given to the month ("YYYY-MM")."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.modules.population.mortality import sim_start

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("start", "expected"), [("2025-07", date(2025, 7, 1)), ("2025-07-15", date(2025, 7, 15))])
def test_sim_start_reads_month_and_day_starts(start: str, expected: date) -> None:
    assert sim_start(SimpleNamespace(time_range=(start, "2026-06"))) == expected
