"""The newborn metabolic screen is resulted days after the heel-stick (Issue #3358)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.newborn import enrich_newborn
from clinosim.modules.newborn.engine import (
    MetabolicScreenDraw,
    build_metabolic_screen_workflow_data,
    load_newborn_config,
)
from clinosim.modules.newborn.fhir_emit import (
    _bb_newborn_metabolic_screen_diagnostic_report,
    _bb_newborn_metabolic_screen_observation,
)
from clinosim.types.clinical import ConditionEvent
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _record(pid: str, los_days: int = 5) -> CIFPatientRecord:
    admit = datetime(2026, 6, 1, 10, 0)
    enc = Encounter(
        encounter_id=f"ENC-{pid}-01",
        patient_id=pid,
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=admit,
        discharge_datetime=admit + timedelta(days=los_days),
    )
    return CIFPatientRecord(
        patient=PatientProfile(patient_id=pid, sex="M", age=0),
        encounters=[enc],
        condition_event=ConditionEvent(
            condition_id=f"COND-{pid}-BIRTH", condition_type="newborn_birth", ground_truth_diseases=["Z38.0"]
        ),
    )


def _ext(pid: str, country: str) -> tuple[CIFPatientRecord, dict]:
    rec = _record(pid)
    enrich_newborn(SimpleNamespace(records=[rec], config=SimpleNamespace(country=country)))
    return rec, rec.extensions["newborn"]["metabolic_screen"]


def _ctx(rec: CIFPatientRecord, country: str) -> SimpleNamespace:
    return SimpleNamespace(
        record=rec,
        patient_id=rec.patient.patient_id,
        country=country.lower(),
        primary_enc_id=rec.encounters[0].encounter_id,
    )


@pytest.mark.parametrize("country,low,high", [("US", 2, 7), ("JP", 7, 14)])
def test_result_time_is_days_after_collection(country: str, low: int, high: int) -> None:
    for i in range(40):
        _, ext = _ext(f"POP-{i:06d}-BABY", country)
        gap = ext["result_datetime"] - ext["collected_datetime"]
        assert timedelta(days=low - 1) <= gap <= timedelta(days=high + 1), (country, gap)


def test_the_verdict_and_the_result_time_read_separate_uniforms_of_the_draw() -> None:
    cfg = load_newborn_config()["metabolic_screen"]
    keys = list(cfg["result_weights"])
    rec = _record("POP-000007-BABY")
    early = build_metabolic_screen_workflow_data(rec, "US", draw=MetabolicScreenDraw(0.0, 0.0, 0.0))
    late = build_metabolic_screen_workflow_data(rec, "US", draw=MetabolicScreenDraw(0.0, 0.999, 0.999))
    assert early is not None and late is not None
    # Same verdict uniform: same outcome; a different turnaround uniform: a later report.
    assert early["outcome_key"] == late["outcome_key"] == keys[0]
    assert late["result_datetime"] > early["result_datetime"]
    refer = build_metabolic_screen_workflow_data(rec, "US", draw=MetabolicScreenDraw(0.9999, 0.0, 0.0))
    assert refer is not None and refer["outcome_key"] == keys[-1]
    assert refer["result_datetime"] == early["result_datetime"]


def test_fhir_issued_equals_cif_result_time_for_panel_and_observation() -> None:
    rec, ext = _ext("POP-000003-BABY", "US")
    dr = _bb_newborn_metabolic_screen_diagnostic_report(_ctx(rec, "US"))[0]
    obs = _bb_newborn_metabolic_screen_observation(_ctx(rec, "US"))[0]
    assert dr["issued"] == ext["result_datetime"].isoformat() == obs["issued"]
    assert dr["effectiveDateTime"] == ext["collected_datetime"].isoformat()
    assert datetime.fromisoformat(dr["issued"]) - datetime.fromisoformat(dr["effectiveDateTime"]) >= timedelta(hours=24)


def test_fhir_issued_after_json_round_trip() -> None:
    rec, ext = _ext("POP-000004-BABY", "JP")
    ext["collected_datetime"] = ext["collected_datetime"].isoformat()
    ext["result_datetime"] = ext["result_datetime"].isoformat()
    dr = _bb_newborn_metabolic_screen_diagnostic_report(_ctx(rec, "JP"))[0]
    assert dr["issued"] == ext["result_datetime"]
