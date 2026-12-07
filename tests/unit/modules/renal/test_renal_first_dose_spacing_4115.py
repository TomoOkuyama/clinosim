"""Issue #4115: after the written first dose of a renally adjusted antibiotic
(the label fixes the initial dose apart from the maintenance table), the next
dose follows the band's dosing interval from the first dose, as the labels
state it (aztreonam "the usual fixed interval of 6, 8, or 12 hours", cefazolin
"every 12 hours" after an initial loading dose), on the order day and after."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.types.staff import StaffRoster
from tests.unit.modules.renal.test_iv_antibiotic_renal_dose_3971 import (
    _ADM,
    _charted_weight,  # noqa: F401  (autouse fixture of the issue's helpers)
    _context,
    _mg,
    _order,
    _patient,
)
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import place_and_chart

pytestmark = pytest.mark.unit


def _given(drug: str, dose: str, country: str, crcl: float, days: int) -> list[tuple[datetime, float]]:
    """(scheduled time, mg) of every dose, in time order."""
    order = _order(drug, dose, country)
    ctx = _context(crcl, country)
    out: list[tuple[datetime, float]] = []
    for day in range(days):
        for m in place_and_chart(
            _patient(), [order], day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day), renal=ctx
        ):
            out.append((m.scheduled_datetime, _mg(m.dose)))
    return sorted(out)


def _gaps_hours(doses: list[tuple[datetime, float]]) -> list[float]:
    return [(b[0] - a[0]).total_seconds() / 3600 for a, b in zip(doses, doses[1:], strict=False)]


@pytest.mark.parametrize(
    ("drug", "dose", "country", "crcl", "interval", "first_mg", "maintenance_mg"),
    [
        ("aztreonam", "2g IV q8h", "US", 20, 8.0, 2000.0, 1000.0),  # 10-30: half the dose, usual interval
        ("cefazolin", "2g IV q8h", "US", 20, 12.0, 2000.0, 1000.0),  # 11-34: half the dose every 12 hours
        ("cefazolin", "2g IV q8h", "US", 8, 24.0, 2000.0, 1000.0),  # <= 10: half the dose every 24 hours
        ("levofloxacin", "750mg IV daily", "US", 15, 48.0, 750.0, 500.0),  # 750 mg, then 500 mg every 48 hours
        ("levofloxacin", "500mg IV daily", "JP", 30, 24.0, 500.0, 250.0),  # 500 mg on day 1, then 250 mg daily
    ],
)
def test_every_gap_after_the_written_first_dose_is_the_band_interval(
    drug: str, dose: str, country: str, crcl: float, interval: float, first_mg: float, maintenance_mg: float
) -> None:
    doses = _given(drug, dose, country, crcl, 6)
    assert doses[0][1] == first_mg
    assert {mg for _, mg in doses[1:]} == {maintenance_mg}
    assert len(doses) >= 3
    assert _gaps_hours(doses) == [interval] * (len(doses) - 1)


def test_aztreonam_first_maintenance_dose_is_eight_hours_after_the_initial_dose() -> None:
    """The case of the issue: 2 g first, then 1 g 8 hours later (not 3 hours
    12 minutes after, at the next slot of the day)."""
    doses = _given("aztreonam", "2g IV q8h", "US", 20, 2)
    (first, _), (second, mg) = doses[0], doses[1]
    assert mg == 1000.0
    assert second - first == timedelta(hours=8)


def test_a_dose_with_no_renal_first_dose_keeps_the_regular_slots() -> None:
    """Aztreonam above a clearance of 30 is not adjusted: no renal first dose,
    the regular 8-hourly slots (the rule of the first dose off the schedule)."""
    doses = _given("aztreonam", "2g IV q8h", "US", 60, 3)
    assert {mg for _, mg in doses} == {2000.0}
    assert {t.hour for t, _ in doses[1:]} <= {8, 14, 20}
