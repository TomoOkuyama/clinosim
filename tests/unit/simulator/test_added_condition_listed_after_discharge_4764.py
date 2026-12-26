"""A chronic condition a stay adds is on the problem list of the person's later records of the same year
(Issue #4764), from the discharge on and not on the records made before it."""

from __future__ import annotations

from datetime import date, datetime

from clinosim.modules.longitudinal.snapshot import YearSnapshot
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import ChronicCondition, PatientProfile
from clinosim.types.population import PersonRecord

_PID = "PT-4764"


def _person(conditions: list[str]) -> PersonRecord:
    person = PersonRecord(
        person_id=_PID,
        household_id="HH-1",
        age=70,
        sex="M",
        date_of_birth=date(1956, 1, 1),
        chronic_conditions=list(conditions),
    )
    person.longitudinal_history.append(YearSnapshot(year=2025))
    return person


def _stroke_admission(patient: PatientProfile, *, deceased: bool = False) -> CIFPatientRecord:
    encounter = Encounter(
        encounter_id="ENC-1",
        patient_id=_PID,
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=datetime(2025, 3, 1, 10),
        discharge_datetime=datetime(2025, 3, 20, 10),
    )
    record = CIFPatientRecord(patient=patient, encounters=[encounter])
    record.deceased = deceased
    return record


def _deactivate(person: PersonRecord, disease_id: str, *, deceased: bool = False):
    before = PatientProfile(
        patient_id=_PID,
        chronic_conditions=[ChronicCondition(code="I10")],
        longitudinal_history=person.longitudinal_history,
    )
    cache = {(_PID, 2025): before}
    record = _stroke_admission(before, deceased=deceased)
    _deactivate_to_layer1(person, record, disease_id, patient_cache=cache)
    return record, cache[(_PID, 2025)]


def test_stroke_sequela_is_listed_from_the_discharge_on() -> None:
    person = _person(["I10"])
    record, later = _deactivate(person, "cerebral_infarction")
    assert [c.code for c in record.patient.chronic_conditions] == ["I10"]
    codes = [c.code for c in later.chronic_conditions]
    assert codes[0] == "I10"
    assert codes.count("I69.3") == 1
    sequela = later.chronic_conditions[codes.index("I69.3")]
    assert sequela.onset_date == date(2025, 3, 20)
    assert sequela.stage.startswith("mRS")
    assert person.chronic_onset["I69.3"] == date(2025, 3, 20)
    assert person.chronic_first_year["I69.3"] == 2025


def test_a_condition_already_listed_is_not_doubled() -> None:
    person = _person(["I10", "I69.3"])
    record, later = _deactivate(person, "cerebral_infarction")
    codes = [c.code for c in later.chronic_conditions]
    assert len(codes) == len(set(codes))
    assert "I69.3" not in codes  # the person had it before the stay, so the stay did not add it


def test_no_condition_after_a_death() -> None:
    person = _person(["I10"])
    record, later = _deactivate(person, "cerebral_infarction", deceased=True)
    assert later is record.patient
