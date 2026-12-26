"""A record's content must not depend on how far the run extends past it.

Two runs with the same seed and start but different end dates must give the
same record for every encounter admitted on or before the earlier end date.

The comparison excludes the shared patient profile (``_raw`` drops it), so profile-level end-date dependence is not
detected here; the guard test of the source reads covers that.
"""

from datetime import datetime

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.engine import simulate_forward
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterType

# (country, earlier end date, population). The test needs an inpatient stay spanning the earlier end date. The US
# cases use 4000 because such stays are rare there, and one or two of them vanish with a small change to the
# simulator. Each JP population is the smallest tried (500, 1000, 2000, 4000) that has one.
CASES = [
    ("US", "2025-06-17", 4000),
    ("US", "2025-06-30", 4000),
    ("US", "2025-12-31", 4000),
    ("JP", "2025-06-17", 1000),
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


def _first_admission(record_dict: dict) -> datetime:
    """The earliest admission datetime among the record's encounters."""
    return min(datetime.fromisoformat(str(e["admission_datetime"])) for e in record_dict["encounters"])


def _spans(record_dict: dict, last: datetime) -> bool:
    """Whether some inpatient encounter of the record was admitted by ``last`` and discharged after it."""
    for e in record_dict["encounters"]:
        if e.get("encounter_type") != EncounterType.INPATIENT:
            continue
        d = e.get("discharge_datetime")
        if datetime.fromisoformat(str(e["admission_datetime"])) <= last and d and datetime.fromisoformat(str(d)) > last:
            return True
    return False


# The case with a pre-operative visit dated by the earlier end date whose admission is after it (Issue #5211).
_PREOPERATIVE_CASE = ("US", "2025-06-17")


def _visits_before_a_later_stay(short_run: dict, long_run: dict, last: datetime) -> list[str]:
    """The pre-operative visits of the shorter run whose patient has a stay in the longer run admitted after it."""
    later = {
        record["encounters"][0]["patient_id"]
        for record in long_run.values()
        if record["encounters"][0]["encounter_type"] == EncounterType.INPATIENT and _first_admission(record) > last
    }
    return [
        key
        for key, record in short_run.items()
        if record["condition_event"]["visit_condition_id"] == "preoperative_assessment"
        and record["encounters"][0]["patient_id"] in later
    ]


@pytest.mark.integration
@pytest.mark.parametrize("country,e1,population", CASES)
def test_records_up_to_e1_do_not_depend_on_the_end_date(country, e1, population):
    cfg1 = config(country=country, population=population, seed=42, start="2025-01-01", end=e1)
    cfg2 = config(country=country, population=population, seed=42, start="2025-01-01", end=E2)
    last = datetime.fromisoformat(e1).replace(hour=23, minute=59, second=59)
    full = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg2).ctx.patient_records}
    if not any(_spans(v, last) for v in full.values()):
        pytest.fail(f"no inpatient stay spans {e1} at population {population}; raise the case's population")
    r1 = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg1).ctx.patient_records}
    r2 = {k: v for k, v in full.items() if _first_admission(v) <= last}
    assert r1.keys() == r2.keys()
    if (country, e1) == _PREOPERATIVE_CASE:
        assert _visits_before_a_later_stay(r1, full, last), "the case no longer has a visit whose stay is later (#5211)"
    for k in r1:
        assert r1[k] == r2[k], k
