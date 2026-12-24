"""A record's content must not depend on how far the run extends past it.

Two runs with the same seed and start but different end dates must give the
same record for every encounter admitted on or before the earlier end date.
"""

from datetime import datetime

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.engine import simulate_forward
from clinosim.types.config import SimulatorConfig

CASES = [
    ("US", "2025-06-17"),
    ("US", "2025-06-30"),
    ("US", "2025-12-31"),
    ("JP", "2025-06-17"),
    ("JP", "2025-12-31"),
]
E2 = "2026-03-31"


def config(*, country: str, population: int, seed: int, start: str, end: str) -> SimulatorConfig:
    """A cohort config over ``start``..``end`` with the snapshot at the end (as the CLI sets it)."""
    return SimulatorConfig(
        catchment_population=population,
        time_range=(start, end),
        random_seed=seed,
        country=country,
        snapshot_date=end,
    )


def _raw(rec) -> dict:
    """The record's CIF dict without the shared profile, which holds end-of-run state by design."""
    d = cif_record_dict(rec)
    d.pop("patient")
    return d


def r2_start(record_dict: dict) -> datetime:
    """The earliest admission datetime among the record's encounters."""
    return min(datetime.fromisoformat(str(e["admission_datetime"])) for e in record_dict["encounters"])


@pytest.mark.integration
@pytest.mark.xfail(strict=True, reason="made to pass by Tasks 3-6 of the end-date independence plan")
@pytest.mark.parametrize("country,e1", CASES)
def test_records_up_to_e1_do_not_depend_on_the_end_date(country, e1):
    cfg1 = config(country=country, population=200, seed=42, start="2025-01-01", end=e1)
    cfg2 = config(country=country, population=200, seed=42, start="2025-01-01", end=E2)
    last = datetime.fromisoformat(e1).replace(hour=23, minute=59, second=59)
    r1 = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg1).ctx.patient_records}
    r2 = {
        k: v
        for k, v in ((r.encounters[0].encounter_id, _raw(r)) for r in simulate_forward(cfg2).ctx.patient_records)
        if r2_start(v) <= last
    }
    assert r1.keys() == r2.keys()
    for k in r1:
        assert r1[k] == r2[k], k
