"""A vaccination visit records a dose or a refusal, or is not in the output (Issue #5185)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.immunization.enricher import enrich_immunizations
from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType, ImmunizationRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

SIM_START = date(2024, 1, 1)


def _outpatient_visit(eid: str, day: date, code: str) -> CIFPatientRecord:
    start = datetime(day.year, day.month, day.day, 9)
    encounter = Encounter(
        encounter_id=eid,
        patient_id="P1",
        encounter_type=EncounterType.OUTPATIENT,
        status=EncounterStatus.COMPLETED,
        admission_datetime=start,
        discharge_datetime=start + timedelta(minutes=30),
        admission_diagnosis_code=code,
    )
    patient = PatientProfile(patient_id="P1", age=11, sex="F", date_of_birth=date(2013, 1, 1))
    return CIFPatientRecord(patient=patient, encounters=[encounter])


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_vaccination_visit_whose_dose_was_already_given_is_left_out(
    country: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = date(2024, 2, 1)
    module = "clinosim.modules.immunization.enricher."
    monkeypatch.setattr(
        module + "generate_immunizations_for_country",
        lambda *_a, **_k: [ImmunizationRecord(vaccine_cvx="115", occurrence_date=given)],
    )
    monkeypatch.setattr(module + "generate_pregnancy_tdap", lambda *_a, **_k: [])
    monkeypatch.setattr(module + "load_schedule", lambda country: {})
    monkeypatch.setattr("clinosim.modules.document.engine.document_enricher", lambda ctx: None)
    records = [_outpatient_visit("ENC-CHECK", given, "Z00.129"), _outpatient_visit("ENC-SHOT", date(2024, 6, 3), "Z23")]
    config = SimpleNamespace(country=country, snapshot_date="2024-12-31", time_range=("2024-01-01", "2024-12-31"))
    ctx = SimpleNamespace(config=config, master_seed=7, records=records, roster=None)

    enrich_immunizations(ctx)

    # The dose was given at the earlier visit; the later visit gives nothing and is not there.
    assert [r.encounters[0].encounter_id for r in ctx.records] == ["ENC-CHECK"]
    assert [i.encounter_id for i in ctx.records[0].immunizations] == ["ENC-CHECK"]
