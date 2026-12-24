"""A record's content must not depend on how far the run extends past it.

Two runs with the same seed and start but different end dates must give the
same record for every encounter admitted on or before the earlier end date.
"""

from datetime import datetime

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.engine import simulate_forward
from clinosim.types.config import SimulatorConfig

# (country, earlier end date, population). The population is raised where a smaller cohort has no stay spanning
# the earlier end date, which is what the test needs in order to exercise the end-of-run handling.
CASES = [
    ("US", "2025-06-17", 2000),
    ("US", "2025-06-30", 500),
    ("US", "2025-12-31", 500),
    ("JP", "2025-06-17", 500),
    ("JP", "2025-12-31", 1000),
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


def _spans(record_dict: dict, last: datetime) -> bool:
    """Whether some encounter of the record was admitted by ``last`` and discharged after it."""
    for e in record_dict["encounters"]:
        d = e.get("discharge_datetime")
        if datetime.fromisoformat(str(e["admission_datetime"])) <= last and d and datetime.fromisoformat(str(d)) > last:
            return True
    return False


@pytest.mark.integration
@pytest.mark.xfail(strict=False, reason="made to pass by Tasks 3-6 of the end-date independence plan")
@pytest.mark.parametrize("country,e1,population", CASES)
def test_records_up_to_e1_do_not_depend_on_the_end_date(country, e1, population):
    cfg1 = config(country=country, population=population, seed=42, start="2025-01-01", end=e1)
    cfg2 = config(country=country, population=population, seed=42, start="2025-01-01", end=E2)
    last = datetime.fromisoformat(e1).replace(hour=23, minute=59, second=59)
    full = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg2).ctx.patient_records}
    assert any(_spans(v, last) for v in full.values()), f"no stay spans {e1} at population {population}"
    r1 = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg1).ctx.patient_records}
    r2 = {k: v for k, v in full.items() if r2_start(v) <= last}
    assert r1.keys() == r2.keys()
    for k in r1:
        assert r1[k] == r2[k], k
