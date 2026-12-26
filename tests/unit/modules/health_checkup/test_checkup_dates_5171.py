"""Issue #5171: a checkup date belongs to the person and the fiscal year, not to the run's end date."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.locale.clinic_calendar import is_clinic_day
from clinosim.modules.health_checkup.engine import enrich_health_checkup
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.enricher import EnricherContext
from tests.factories import build_record

pytestmark = pytest.mark.unit


def _visit(pid: str, day: date, until: date | None = None, kind: EncounterType = EncounterType.OUTPATIENT) -> Encounter:
    """An encounter of ``pid`` from ``day`` to ``until`` (the same day when not given)."""
    return Encounter(
        encounter_id=f"ENC-{pid}-{day.isoformat()}",
        patient_id=pid,
        encounter_type=kind,
        admission_datetime=datetime.combine(day, datetime.min.time().replace(hour=8)),
        discharge_datetime=datetime.combine(until or day, datetime.min.time().replace(hour=12)),
    )


def _records(n: int = 40, first_visit: date = date(2024, 1, 10)) -> list:
    """``n`` adults aged 55, each with one visit on ``first_visit``."""
    ids = [f"POP-{i:06d}" for i in range(n)]
    return [build_record(pid, age=55, encounters=[_visit(pid, first_visit)]) for pid in ids]


def _checkups(records: list, end: str, start: str = "2024-01-01") -> list[tuple[str, str, date]]:
    """Run the enricher over ``records`` for ``start``..``end``; (patient, encounter id, date) of each checkup."""
    config = SimulatorConfig(country="JP", time_range=(start, end), snapshot_date=end, modules={"health_checkup": True})
    ctx = EnricherContext(config=config, master_seed=42, records=records)
    enrich_health_checkup(ctx)
    return [
        (r.patient.patient_id, e.encounter_id, e.admission_datetime.date())
        for r in records
        for e in r.encounters
        if e.encounter_type == EncounterType.CHECKUP
    ]


def test_a_later_end_date_only_adds_checkups_after_the_earlier_one(select_all):
    short = _checkups(_records(), "2025-08-31")
    long = _checkups(_records(), "2027-03-31")
    assert short
    assert sorted(c for c in long if c[2] <= date(2025, 8, 31)) == sorted(short)


def test_one_checkup_per_person_and_fiscal_year_on_spread_clinic_days(select_all):
    checkups = _checkups(_records(), "2027-03-31")
    days = [day for _, _, day in checkups]
    per_person_year = {(pid, day.year if day.month >= 4 else day.year - 1) for pid, _, day in checkups}
    assert len(checkups) == len(per_person_year) == 40 * 3  # fiscal years 2024, 2025, 2026
    assert len({eid for _, eid, _ in checkups}) == len(checkups)
    assert all(is_clinic_day(day, "JP") for day in days)
    assert len(set(days)) > 60


def test_attendance_is_decided_each_year_at_the_subset_rate():
    checkups = _checkups(_records(600), "2027-03-31")
    per_year = [
        sum(1 for _, _, day in checkups if date(y, 4, 1) <= day <= date(y + 1, 3, 31)) for y in (2024, 2025, 2026)
    ]
    assert all(0.24 <= n / 600 <= 0.36 for n in per_year), per_year
    who = {y: {p for p, _, day in checkups if day.year == y} for y in (2024, 2025)}
    assert who[2024] != who[2025]


def test_no_checkup_before_the_first_visit_of_the_patient(select_all):
    first = date(2024, 9, 2)
    checkups = _checkups(_records(first_visit=first), "2025-03-31")
    assert checkups and all(day > first for _, _, day in checkups)


def test_no_checkup_during_an_inpatient_stay(select_all):
    admitted, discharged = date(2024, 2, 1), date(2024, 11, 29)
    records = _records()
    for r in records:
        pid = r.patient.patient_id
        r.encounters.append(_visit(pid, admitted, discharged, EncounterType.INPATIENT))
    checkups = _checkups(records, "2025-03-31")
    assert checkups and all(day > discharged for _, _, day in checkups)


def test_age_is_the_age_on_the_checkup_date(select_all):
    records = _records(30)
    for r in records:
        r.patient.date_of_birth = date(1960, 7, 1)  # turns 65 on 1 July 2025
        r.patient.age = 63
    _checkups(records, "2027-03-31")
    made = [r for r in records if r.encounters[0].encounter_type == EncounterType.CHECKUP]
    assert made
    for r in made:
        day = r.encounters[0].admission_datetime.date()
        assert r.patient.age == day.year - 1960 - ((day.month, day.day) < (7, 1))
        assert r.documents[0].checkup_type == ("specific" if r.patient.age >= 65 else "occupational")


def test_no_checkup_after_death_in_any_year(select_all):
    from clinosim.types.population import PersonRecord

    records = _records(10)
    persons = {}
    for r in records:
        pid = r.patient.patient_id
        person = PersonRecord(person_id=pid, household_id="H", age=55, sex="M", date_of_birth=date(1969, 1, 1))
        person.record_death(date(2025, 3, 1), "community")
        persons[pid] = person
    config = SimulatorConfig(
        country="JP",
        time_range=("2024-01-01", "2027-03-31"),
        snapshot_date="2027-03-31",
        modules={"health_checkup": True},
    )
    enrich_health_checkup(
        EnricherContext(config=config, master_seed=42, records=records, population=SimpleNamespace(persons=persons))
    )
    days = [e.admission_datetime.date() for r in records[10:] for e in r.encounters]
    assert days and max(days) < date(2025, 3, 1)


def test_a_visit_added_to_a_record_does_not_count_as_the_first_visit(select_all):
    plain = _checkups(_records(first_visit=date(2024, 9, 2)), "2025-03-31")
    records = _records(first_visit=date(2024, 9, 2))
    for r in records:
        r.encounters.append(_visit(r.patient.patient_id, date(2024, 1, 5)))
    assert _checkups(records, "2025-03-31") == plain
