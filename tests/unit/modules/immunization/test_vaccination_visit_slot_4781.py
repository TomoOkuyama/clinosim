"""A synthesised vaccination visit keeps clear of the patient's other visits (Issue #4781)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from clinosim.modules.immunization.enricher import _synthesize_vaccination_encounter
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType, ImmunizationRecord

_DAY = date(2026, 3, 9)


def _other(start: datetime, minutes: int, enc_id: str = "ENC-X") -> Encounter:
    return Encounter(
        encounter_id=enc_id,
        patient_id="p",
        encounter_type=EncounterType.OUTPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=start,
        discharge_datetime=start + timedelta(minutes=minutes),
    )


def _vax(others: list[Encounter]) -> Encounter:
    imm = ImmunizationRecord(vaccine_cvx="140", occurrence_date=_DAY)
    return _synthesize_vaccination_encounter(imm, "p", "US", other_encounters=others)


def test_no_other_encounter_keeps_ten_o_clock() -> None:
    assert _vax([]).admission_datetime == datetime(2026, 3, 9, 10, 0)
    far = _other(datetime(2026, 3, 8, 10, 10), 15)
    assert _vax([far]).admission_datetime == datetime(2026, 3, 9, 10, 0)


def test_overlapping_visit_pushes_start_after_it_ends() -> None:
    visit = _other(datetime(2026, 3, 9, 10, 10), 15)
    enc = _vax([visit])
    assert enc.admission_datetime == datetime(2026, 3, 9, 10, 25)
    assert enc.admission_datetime >= visit.discharge_datetime


def test_chain_of_visits_and_touching_visit() -> None:
    a = _other(datetime(2026, 3, 9, 9, 50), 15, "A")  # ends 10:05
    b = _other(datetime(2026, 3, 9, 10, 5), 30, "B")  # ends 10:35
    assert _vax([a, b]).admission_datetime == datetime(2026, 3, 9, 10, 35)
    before = _other(datetime(2026, 3, 9, 9, 45), 15, "C")  # ends 10:00, only touches
    assert _vax([before]).admission_datetime == datetime(2026, 3, 9, 10, 0)


def test_late_day_falls_back_to_morning_slot() -> None:
    long_visit = _other(datetime(2026, 3, 9, 9, 0), 480)  # until 17:00
    enc = _vax([long_visit])
    assert enc.admission_datetime == datetime(2026, 3, 9, 17, 0) or enc.admission_datetime.hour < 10
    assert not (
        enc.admission_datetime < long_visit.discharge_datetime
        and long_visit.admission_datetime < enc.discharge_datetime
    )


def test_stay_spanning_the_day_is_avoided() -> None:
    stay = Encounter(
        encounter_id="IMP",
        patient_id="p",
        encounter_type=EncounterType.INPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=datetime(2026, 3, 7, 12, 0),
        discharge_datetime=datetime(2026, 3, 9, 11, 0),
    )
    assert _vax([stay]).admission_datetime == datetime(2026, 3, 9, 11, 0)
