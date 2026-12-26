"""Issue #5171: a CIF record holds the longitudinal history up to the date of that record."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.patient import PatientProfile
from tests.factories import build_record

pytestmark = pytest.mark.unit


def _inpatient(profile: PatientProfile, admitted: datetime, discharged: datetime | None = None):
    """A record of ``profile`` with one inpatient encounter."""
    encounter = Encounter(
        encounter_id="E1",
        patient_id=profile.patient_id,
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=admitted,
        discharge_datetime=discharged,
    )
    return build_record(patient=profile, encounters=[encounter])


def _years(record) -> list[int]:
    return [s["year"] for s in cif_record_dict(record)["patient"]["longitudinal_history"]]


def test_a_later_year_does_not_change_an_earlier_record():
    profile = PatientProfile(patient_id="P1", longitudinal_history=[YearSnapshot(year=2024)])
    record = _inpatient(profile, datetime(2024, 5, 1), datetime(2024, 5, 9))
    before = cif_record_dict(record)
    profile.longitudinal_history.append(YearSnapshot(year=2025))
    assert cif_record_dict(record) == before
    assert [s.year for s in profile.longitudinal_history] == [2024, 2025]  # the shared list is not cut


def test_a_stay_across_new_year_holds_the_year_of_its_discharge():
    profile = PatientProfile(patient_id="P1", longitudinal_history=[YearSnapshot(y) for y in (2024, 2025, 2026)])
    assert _years(_inpatient(profile, datetime(2024, 12, 30), datetime(2025, 1, 4))) == [2024, 2025]
    assert _years(_inpatient(profile, datetime(2024, 12, 30))) == [2024]


def test_a_record_before_the_first_snapshot_keeps_the_first_one():
    profile = PatientProfile(patient_id="P1", longitudinal_history=[YearSnapshot(y) for y in (2025, 2026)])
    assert _years(_inpatient(profile, datetime(2024, 3, 1), datetime(2024, 3, 1))) == [2025]


def test_a_record_without_an_encounter_keeps_the_history():
    profile = PatientProfile(patient_id="P1", longitudinal_history=[YearSnapshot(y) for y in (2024, 2025)])
    assert _years(build_record(patient=profile)) == [2024, 2025]


def test_a_visit_added_to_a_record_later_does_not_move_its_date():
    profile = PatientProfile(patient_id="P1", longitudinal_history=[YearSnapshot(y) for y in (2024, 2025)])
    record = _inpatient(profile, datetime(2024, 5, 1), datetime(2024, 5, 9))
    added = Encounter(
        encounter_id="VAX",
        patient_id="P1",
        encounter_type=EncounterType.OUTPATIENT,
        admission_datetime=datetime(2025, 10, 1, 10),
        discharge_datetime=datetime(2025, 10, 1, 11),
    )
    record.encounters.append(added)
    assert _years(record) == [2024]
