"""A delivery stay still open at the end date is shown cut at it (Issue #4631, AD-32).

The delivery builder simulates the mother's and the newborn's stay whole, whatever the end date is. The output
view (``snapshot_view``) shows the stay as a known disease's and an unknown condition's stay are shown: in
progress, with no discharge, and nothing after the end day.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

from clinosim import determinism, fired_counters
from clinosim.modules.population.engine import PopulationRegistry
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.enrichers import register_builtin_enrichers
from clinosim.simulator.perinatal import simulate_delivery_encounter
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterStatus
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _builtin_enrichers() -> None:
    """The stage writes the stay's documents and the newborn's screens (the conftest restores the registry)."""
    register_builtin_enrichers()


DELIVERY = datetime(2024, 7, 15, 10, 0)
SNAPSHOT_DAY = "2024-07-16"  # the length of stay (JP 5 days, US 2 to 3) ends after it
SNAPSHOT_END = datetime(2024, 7, 16, 23, 59, 59)


def _records(country: str, snapshot_date: str | None, *, view: bool = True) -> list[CIFPatientRecord]:
    path = Path(__file__).resolve().parents[3] / "clinosim" / "config" / "hospital_operations.yaml"
    ops = yaml.safe_load(path.read_text(encoding="utf-8"))
    roster = generate_roster(ops["hospital_scale"], country, determinism.default_rng(1), hospital_config=ops)
    records = simulate_delivery_encounter(
        patient=PatientProfile(patient_id="POP-000001", sex="F", age=28),
        visit_date=DELIVERY,
        roster=roster,
        rng=np.random.default_rng(42),
        country=country,
        config=SimulatorConfig(random_seed=0, catchment_population=10, country=country, snapshot_date=snapshot_date),
        hospital_ops=ops,
    )
    cutoff = snapshot_end_of_day(snapshot_date)
    if view and cutoff is not None:
        view_records_at(records, cutoff)
    return records


def _stamps(rec: CIFPatientRecord) -> list[datetime]:
    out = [o.ordered_datetime for o in rec.orders]
    out += [v.recorded_datetime for v in rec.vital_signs]
    out += [r.result_datetime for r in rec.lab_results]
    out += [m.actual_datetime or m.scheduled_datetime for m in rec.medication_administrations]
    out += [p.start_datetime for p in rec.procedures] + [p.end_datetime for p in rec.procedures]
    out += [datetime.combine(a.date, datetime.min.time()) for a in rec.adl_assessments]
    return out


@pytest.mark.parametrize("country", ["US", "JP"])
def test_both_encounters_of_an_open_delivery_stay_are_in_progress_without_a_discharge(country: str) -> None:
    mother, newborn = _records(country, SNAPSHOT_DAY)
    for enc in (mother.encounters[0], newborn.encounters[0]):
        assert enc.status == EncounterStatus.IN_PROGRESS
        assert enc.discharge_datetime is None
        assert enc.discharge_disposition == ""
        assert enc.discharging_physician_id == ""
    assert mother.discharge_prescription is None


@pytest.mark.parametrize("country", ["US", "JP"])
def test_nothing_of_an_open_delivery_stay_is_dated_after_the_snapshot_day(country: str) -> None:
    mother, newborn = _records(country, SNAPSHOT_DAY)
    assert mother.orders and mother.vital_signs
    # the stay as simulated does run past it, so the view is what removes the items
    assert any(t > SNAPSHOT_END for rec in _records(country, SNAPSHOT_DAY, view=False) for t in _stamps(rec))
    for rec in (mother, newborn):
        assert all(t <= SNAPSHOT_END for t in _stamps(rec))
        assert all(
            datetime.fromisoformat(d.authored_datetime) <= SNAPSHOT_END for d in rec.documents if d.authored_datetime
        )


def test_the_open_stay_keeps_what_the_full_stay_has_up_to_the_snapshot() -> None:
    open_mother = _records("JP", SNAPSHOT_DAY)[0]
    full_mother = _records("JP", SNAPSHOT_DAY, view=False)[0]
    assert [v.recorded_datetime for v in open_mother.vital_signs] == [
        v.recorded_datetime for v in full_mother.vital_signs if v.recorded_datetime <= SNAPSHOT_END
    ]
    assert len(open_mother.vital_signs) < len(full_mother.vital_signs)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_delivery_stay_that_ends_by_the_snapshot_is_completed_as_before(country: str) -> None:
    full = _records(country, SNAPSHOT_DAY, view=False)
    done = _records(country, "2024-12-31")
    for a, b in zip(full, done, strict=True):
        assert b.encounters[0].status == EncounterStatus.COMPLETED
        assert b.encounters[0].discharge_datetime == a.encounters[0].discharge_datetime
        assert len(b.orders) == len(a.orders) and len(b.vital_signs) == len(a.vital_signs)
    assert done[0].discharge_prescription is not None


def test_the_open_stay_is_counted() -> None:
    fired_counters.reset()
    _records("JP", SNAPSHOT_DAY)
    assert fired_counters.snapshot().get("simulator.snapshot.open_stay") == 2  # the mother's and the newborn's
    fired_counters.reset()
    _records("JP", "2024-12-31")
    assert "simulator.snapshot.open_stay" not in fired_counters.snapshot()


def _newborn_person(country: str, snapshot_date: str | None) -> PersonRecord:
    """The newborn's registry entry after a delivery run through a registry (Issue #4636)."""
    path = Path(__file__).resolve().parents[3] / "clinosim" / "config" / "hospital_operations.yaml"
    ops = yaml.safe_load(path.read_text(encoding="utf-8"))
    roster = generate_roster(ops["hospital_scale"], country, determinism.default_rng(1), hospital_config=ops)
    registry = PopulationRegistry()
    registry.persons["POP-000001"] = PersonRecord(
        person_id="POP-000001", household_id="HH-000001", age=28, sex="F", date_of_birth=date(1996, 1, 1)
    )
    records = simulate_delivery_encounter(
        patient=PatientProfile(patient_id="POP-000001", sex="F", age=28),
        visit_date=DELIVERY,
        roster=roster,
        rng=np.random.default_rng(42),
        country=country,
        config=SimulatorConfig(random_seed=0, catchment_population=10, country=country, snapshot_date=snapshot_date),
        hospital_ops=ops,
        population_registry=registry,
    )
    return registry.persons[records[1].patient.patient_id]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_newborns_registry_entry_holds_the_whole_stay_whatever_the_end_date_is(country: str) -> None:
    """The population state is end-date independent: the open stay's discharge is in it (a dated fact)."""
    person = _newborn_person(country, SNAPSHOT_DAY)
    (summary,) = person.hospitalization_history
    assert person.last_discharge_date == summary.discharge_date > summary.admission_date
    assert person.enrollment_start == summary.discharge_date + timedelta(days=1)
    assert _newborn_person(country, None).last_discharge_date == person.last_discharge_date


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_completed_delivery_stay_keeps_its_discharge_in_the_registry(country: str) -> None:
    person = _newborn_person(country, "2024-12-31")
    (summary,) = person.hospitalization_history
    assert person.last_discharge_date == summary.discharge_date > summary.admission_date
    assert person.enrollment_start == summary.discharge_date + timedelta(days=1)
