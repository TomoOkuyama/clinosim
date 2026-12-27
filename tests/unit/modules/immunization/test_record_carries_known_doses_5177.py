"""A CIF record of an earlier date does not change because a later dose was given (Issue #5177)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.immunization.enricher import _sim_window_start, enrich_immunizations
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType, ImmunizationRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

SIM_START = date(2024, 1, 1)
HISTORY, AT_VISIT, LATER = date(2020, 10, 1), date(2024, 3, 5), date(2025, 2, 10)


def _visit(eid: str, day: date) -> Encounter:
    start = datetime(day.year, day.month, day.day, 9)
    return Encounter(
        encounter_id=eid,
        patient_id="P1",
        encounter_type=EncounterType.OUTPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=start,
        discharge_datetime=start + timedelta(minutes=30),
        admission_diagnosis_code="I10",
    )


def _run(country: str, end: date, monkeypatch: pytest.MonkeyPatch) -> list[CIFPatientRecord]:
    """The records after the enricher of a run ending on ``end``: visits in March and September 2024; a dose
    before the run, one at the first visit, one in February 2025."""

    def doses(*_args: object, **_kwargs: object) -> list[ImmunizationRecord]:
        return [ImmunizationRecord(vaccine_cvx="33", occurrence_date=day) for day in (HISTORY, AT_VISIT, LATER)]

    module = "clinosim.modules.immunization.enricher."
    monkeypatch.setattr(module + "generate_immunizations_for_country", doses)
    monkeypatch.setattr(module + "generate_pregnancy_tdap", lambda *_a, **_k: [])
    monkeypatch.setattr(module + "load_schedule", lambda country: {})
    monkeypatch.setattr("clinosim.modules.document.engine.document_enricher", lambda ctx: None)
    patient = PatientProfile(patient_id="P1", age=70, sex="F", date_of_birth=date(1954, 1, 1))
    visits = [_visit("ENC-A", AT_VISIT), _visit("ENC-B", date(2024, 9, 20))]
    records = [CIFPatientRecord(patient=patient, encounters=[v]) for v in visits if v.admission_datetime.date() <= end]
    config = SimpleNamespace(
        country=country, snapshot_date=end.isoformat(), time_range=(SIM_START.isoformat(), end.isoformat())
    )
    ctx = SimpleNamespace(config=config, master_seed=7, records=records, roster=None)
    enrich_immunizations(ctx)
    return ctx.records


def _days(record: CIFPatientRecord) -> list[date]:
    return [i.occurrence_date for i in record.immunizations]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_later_dose_leaves_the_earlier_records_as_they_are(country: str, monkeypatch: pytest.MonkeyPatch) -> None:
    first = _run(country, date(2025, 1, 31), monkeypatch)
    later = _run(country, date(2025, 2, 28), monkeypatch)

    assert [asdict(r) for r in later[: len(first)]] == [asdict(r) for r in first]
    [visit] = later[len(first) :]
    assert visit.encounters[0].encounter_id.startswith("ENC-VAX-P1-")


def test_a_window_given_in_months_has_a_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dose before a ``YYYY-MM`` window is history, not a visit of its own."""
    config = SimpleNamespace(time_range=("2024-01", "2025-02"))
    assert _sim_window_start(SimpleNamespace(config=config)) == SIM_START


@pytest.mark.parametrize("country", ["US", "JP"])
def test_each_record_carries_the_doses_known_by_its_date(country: str, monkeypatch: pytest.MonkeyPatch) -> None:
    records = _run(country, date(2025, 2, 28), monkeypatch)
    march, september, vaccination = records

    assert len(_days(march)) == 2 and _days(march)[0] == HISTORY
    assert _days(september) == _days(march)
    assert len(_days(vaccination)) == 3
    # Every dose is in a record, and the dose of a visit is in the record of that visit.
    at_vaccination = vaccination.immunizations[-1]
    assert at_vaccination.encounter_id == vaccination.encounters[0].encounter_id
    assert march.immunizations[-1].encounter_id == "ENC-A"


def test_a_vaccination_visit_is_not_labelled_as_a_disease(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hidden label of the visit record names the kind of visit, not ``known_disease`` without a disease."""
    records = _run("US", date(2025, 6, 30), monkeypatch)
    added = [r for r in records if r.encounters[0].encounter_id not in {"ENC-A", "ENC-B"}]
    assert added
    assert {r.condition_event.condition_type for r in added} == {"vaccination_visit"}
    assert all(r.condition_event.ground_truth_diseases == [] for r in added)
