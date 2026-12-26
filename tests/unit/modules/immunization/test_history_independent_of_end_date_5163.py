"""The vaccination history up to a day does not depend on how much later the run ends (Issue #5163).

Each patient has a fixed timeline of encounters, a pregnancy and a death date. The enricher runs on the view of
that timeline at two end dates, as a run ending there sees it, and the doses dated up to the earlier one must be
identical: vaccine, date, lot, status, dose number, encounter and administering person.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.encounter.protocol import load_encounter_condition
from clinosim.modules.immunization.enricher import enrich_immunizations
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import ChronicCondition, PatientProfile, TemporalStatePeriod

pytestmark = pytest.mark.unit

SIM_START = date(2024, 1, 1)
LAST_END = date(2025, 12, 31)
EARLIER_ENDS = (
    date(2024, 3, 10),
    date(2024, 6, 30),
    date(2024, 10, 5),
    date(2024, 11, 20),
    date(2024, 12, 29),
    date(2025, 1, 1),
    date(2025, 5, 3),
    date(2025, 10, 31),
)
KINDS = ("infant", "child", "adolescent", "adult", "elderly", "pregnant", "deceased", "open_stay")
PATIENTS_PER_KIND = 12


class _Member(SimpleNamespace):
    """A staff member of the test roster."""


class _Roster:
    """Two nurses and a physician per ward and clinic, enough for the enricher's picks."""

    def __init__(self) -> None:
        self.members = [
            _Member(staff_id=f"NS-{dept}-{n}", role="nurse", department=dept, ward=ward)
            for dept, ward in (("primary_care", "OPD"), ("internal_medicine", "4E"))
            for n in range(5)
        ] + [_Member(staff_id=f"DR-{n}", role="physician", department="primary_care", ward="OPD") for n in range(3)]

    def get_by_role(self, role: str, department: str = "") -> list[_Member]:
        return [m for m in self.members if m.role == role and (not department or m.department == department)]


def _flu_visit_reason() -> str:
    chief = load_encounter_condition("flu_vaccination")["chief_complaint"]
    return str(next(iter(chief.values())) if isinstance(chief, dict) else chief)


def _visit(eid: str, day: date, *, reason: str = "follow-up", code: str = "I10") -> Encounter:
    start = datetime(day.year, day.month, day.day, 9, 0)
    return Encounter(
        encounter_id=eid,
        encounter_type=EncounterType.OUTPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=start,
        discharge_datetime=start + timedelta(minutes=30),
        chief_complaint=reason,
        admission_diagnosis_code=code,
    )


def _timeline(kind: str, number: int) -> dict:
    """The whole course of one patient, independent of any end date."""
    rnd = random.Random(f"{kind}-{number}")
    pid = f"POP-{kind}-{number:03d}"

    def day_between(lo: date, hi: date) -> date:
        return lo + timedelta(days=rnd.randrange((hi - lo).days + 1))

    born = {
        "infant": day_between(date(2023, 9, 1), date(2024, 9, 30)),
        "child": day_between(date(2018, 1, 1), date(2022, 12, 31)),
        "adolescent": day_between(date(2011, 1, 1), date(2014, 12, 31)),
        "adult": day_between(date(1962, 1, 1), date(1990, 12, 31)),
        "pregnant": day_between(date(1986, 1, 1), date(1999, 12, 31)),
    }.get(kind) or day_between(date(1935, 1, 1), date(1960, 12, 31))
    first = max(SIM_START, born)
    encounters = [_visit(f"ENC-{pid}-{n}", day_between(first, LAST_END)) for n in range(rnd.randrange(3, 14))]
    if kind in ("infant", "child", "adolescent"):
        encounters += [
            _visit(f"ENC-{pid}-V{n}", day_between(first, LAST_END), reason="vaccination", code="Z23")
            for n in range(rnd.randrange(2, 9))
        ]
    if born.year < 1980:
        encounters += [
            _visit(f"ENC-{pid}-F{year}", date(year, rnd.randrange(10, 13), 15), reason=_flu_visit_reason(), code="Z23")
            for year in (2024, 2025)
            if rnd.random() < 0.6
        ]
    stays = 3 if kind == "open_stay" else (1 if rnd.random() < 0.2 else 0)
    for n in range(stays):
        admitted = day_between(max(first, date(2024, 2, 1)), date(2025, 9, 1))
        stay = _visit(f"ENC-{pid}-S{n}", admitted, reason="pneumonia", code="J18.9")
        stay.encounter_type = EncounterType.INPATIENT
        stay.ward_id, stay.department_id = "4E", "internal_medicine"
        stay.discharge_datetime = stay.admission_datetime + timedelta(days=rnd.randrange(3, 120))
        encounters.append(stay)
    lmp = day_between(date(2023, 8, 1), date(2025, 6, 1)) if kind == "pregnant" else None
    death = day_between(date(2024, 4, 1), LAST_END) if kind == "deceased" else None
    conditions = [ChronicCondition(code="I10", onset_date=date(2015, 1, 1))]
    if rnd.random() < 0.5:
        conditions.append(ChronicCondition(code="E11.9", onset_date=day_between(date(2015, 1, 1), LAST_END)))
    return {
        "pid": pid,
        "born": born,
        "sex": "F" if kind == "pregnant" else rnd.choice("MF"),
        "encounters": sorted(encounters, key=lambda e: e.admission_datetime),
        "lmp": lmp,
        "death": death,
        "conditions": conditions,
    }


def _records_at(timeline: dict, end: date) -> list[CIFPatientRecord]:
    """The records a run ending on ``end`` holds: nothing later, an unfinished stay without a discharge."""
    death = timeline["death"] if timeline["death"] and timeline["death"] <= end else None
    lmp = timeline["lmp"] if timeline["lmp"] and timeline["lmp"] <= end else None
    patient = PatientProfile(
        patient_id=timeline["pid"],
        age=end.year - timeline["born"].year,
        sex=timeline["sex"],
        date_of_birth=timeline["born"],
        date_of_death=death,
        chronic_conditions=[c for c in timeline["conditions"] if c.onset_date <= end],
        state_periods=[TemporalStatePeriod(state_type="pregnancy", start_date=lmp, metadata={"lmp": lmp})]
        if lmp
        else [],
    )
    records = []
    for enc in timeline["encounters"]:
        day = enc.admission_datetime.date()
        if day > end or (timeline["death"] and day > timeline["death"]):
            continue
        seen = Encounter(**vars(enc))
        if seen.discharge_datetime.date() > end:
            seen.discharge_datetime = None
        records.append(CIFPatientRecord(patient=patient, encounters=[seen]))
    return records or [CIFPatientRecord(patient=patient, encounters=[])]


def _history(country: str, timelines: list[dict], end: date) -> dict[str, list]:
    records = [r for t in timelines for r in _records_at(t, end)]
    config = SimpleNamespace(
        country=country, snapshot_date=end.isoformat(), time_range=(SIM_START.isoformat(), end.isoformat())
    )
    enrich_immunizations(SimpleNamespace(config=config, master_seed=7, records=records, roster=_Roster()))
    # A record carries the doses known by its own date (Issue #5177): the history is their union.
    history: dict[str, dict] = {}
    for r in records:
        for d in r.immunizations:
            history.setdefault(r.patient.patient_id, {})[(d.vaccine_cvx, d.occurrence_date, d.dose_number)] = d
    return {r.patient.patient_id: list(history.get(r.patient.patient_id, {}).values()) for r in records}


def _doses_up_to(history: list, day: date) -> list[tuple]:
    return sorted(
        (
            d.occurrence_date,
            d.vaccine_cvx,
            d.lot_number,
            d.status,
            d.dose_number or 0,
            d.encounter_id,
            d.administered_by,
            d.primary_source,
        )
        for d in history
        if d.occurrence_date <= day
    )


@pytest.fixture(autouse=True)
def _no_document_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The document stubs of the companion visits need a whole run context and play no part here."""
    monkeypatch.setattr("clinosim.modules.document.engine.document_enricher", lambda ctx: None)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_doses_up_to_a_day_are_the_same_whenever_the_run_ends(country: str) -> None:
    timelines = [_timeline(kind, n) for kind in KINDS for n in range(PATIENTS_PER_KIND)]
    longest = _history(country, timelines, LAST_END)
    assert sum(len(v) for v in longest.values()) > len(timelines)
    changed = []
    for earlier in EARLIER_ENDS:
        short = _history(country, timelines, earlier)
        for pid, history in short.items():
            before, after = _doses_up_to(history, earlier), _doses_up_to(longest[pid], earlier)
            if before != after:
                changed.append((earlier, pid, sorted(set(before) - set(after)), sorted(set(after) - set(before))))
    assert not changed, f"{len(changed)} patient histories changed, e.g. {changed[:4]}"
