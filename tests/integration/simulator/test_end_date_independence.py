"""A record's content must not depend on how far the run extends past it.

Two runs with the same seed and start but different end dates must give the
same record for every encounter admitted on or before the earlier end date.

The comparison excludes the shared patient profile (``_raw`` drops it), so profile-level end-date dependence is not
detected here; the guard test of the source reads covers that.
"""

from datetime import datetime

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator.engine import simulate_forward
from clinosim.simulator.phases._preoperative import preoperative_visit_day
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterType

# (country, earlier end date, population). US 06-17 needs 2000 because inpatient stays spanning that date are rare.
# Each population is the smallest tried that has an inpatient stay spanning the earlier end date, which the test needs.
CASES = [
    ("US", "2025-06-17", 2000),
    ("US", "2025-06-30", 500),
    ("US", "2025-12-31", 500),
    ("JP", "2025-06-17", 1000),
    ("JP", "2025-12-31", 1000),
]
E2 = "2026-03-31"
_PREOPERATIVE_COMPLAINT = "Pre-operative assessment visit"  # the US reason of a preoperative_assessment visit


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


def _preoperative_visits_of_later_stays(records: dict, last: datetime, *, seed: int, country: str) -> dict[str, str]:
    """``{visit encounter id: stay encounter id}`` for the pre-operative visits dated by ``last`` whose own stay is
    admitted after it. A run that ends before the admission does not hold such a visit yet: a known defect (Issue
    #5211), left out of the comparison. A visit belongs to an elective stay when it is on the day the simulator
    draws for that patient and admission day (``hold_preoperative_visit``); neither the date nor the visit type
    alone leaves a visit out."""
    visits = {
        (r.patient.patient_id, r.encounters[0].admission_datetime.date()): key
        for key, r in records.items()
        if r.encounters[0].admission_datetime <= last and r.encounters[0].chief_complaint == _PREOPERATIVE_COMPLAINT
    }
    linked = {}
    for key, rec in records.items():
        stay = rec.encounters[0]
        diseases = rec.condition_event.ground_truth_diseases
        if stay.encounter_type != EncounterType.INPATIENT or stay.admission_datetime <= last or not diseases:
            continue
        try:
            protocol = load_disease_protocol(diseases[0])
        except FileNotFoundError:  # a delivery stay names an ICD code, not a disease protocol
            continue
        if protocol.admission_route != "elective":
            continue
        patient_id, admission_day = rec.patient.patient_id, stay.admission_datetime.date()
        rng = derive_phase_rng(seed, PHASE_OUTPATIENT_CAL, f"{patient_id}|{admission_day.isoformat()}|preoperative")
        visit = visits.get((patient_id, preoperative_visit_day(rng, admission_day, country)))
        if visit is not None:
            linked[visit] = key
    return linked


@pytest.mark.integration
@pytest.mark.parametrize("country,e1,population", CASES)
def test_records_up_to_e1_do_not_depend_on_the_end_date(country, e1, population):
    cfg1 = config(country=country, population=population, seed=42, start="2025-01-01", end=e1)
    cfg2 = config(country=country, population=population, seed=42, start="2025-01-01", end=E2)
    last = datetime.fromisoformat(e1).replace(hour=23, minute=59, second=59)
    long_run = {r.encounters[0].encounter_id: r for r in simulate_forward(cfg2).ctx.patient_records}
    full = {k: _raw(r) for k, r in long_run.items()}
    if not any(_spans(v, last) for v in full.values()):
        pytest.fail(f"no inpatient stay spans {e1} at population {population}; raise the case's population")
    r1 = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg1).ctx.patient_records}
    unheld = _preoperative_visits_of_later_stays(long_run, last, seed=42, country=country)
    # the later run does hold the stay of every visit left out, and the shorter run holds neither
    for visit, stay in unheld.items():
        assert long_run[stay].encounters[0].admission_datetime > last, (visit, stay)
        assert visit not in r1 and stay not in r1, (visit, stay)
    r2 = {k: v for k, v in full.items() if _first_admission(v) <= last and k not in unheld}
    assert r1.keys() == r2.keys()
    for k in r1:
        assert r1[k] == r2[k], k
