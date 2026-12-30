"""A metabolic screen resulted after the snapshot is pending at it (Issue #4344, AD-32)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.fired_counters import snapshot as fired
from clinosim.modules.newborn import enrich_newborn
from clinosim.modules.newborn.engine import (
    build_metabolic_screen_workflow_data,
    reset_perinatal_baseline_tracker,
    sample_metabolic_screen,
)
from clinosim.modules.newborn.fhir_emit import (
    _bb_newborn_metabolic_screen_diagnostic_report,
    _bb_newborn_metabolic_screen_observation,
    _bb_newborn_metabolic_screen_service_request,
    _bb_newborn_metabolic_screen_specimen,
)
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.clinical import ConditionEvent
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 25, 10, 0)
PID = "POP-000023-BABY"


def _birth_record() -> CIFPatientRecord:
    enc = Encounter(
        encounter_id=f"ENC-{PID}-01",
        patient_id=PID,
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=ADMIT,
        discharge_datetime=ADMIT + timedelta(days=5),
    )
    return CIFPatientRecord(
        patient=PatientProfile(patient_id=PID, sex="M", age=0),
        encounters=[enc],
        condition_event=ConditionEvent(
            condition_id="C", condition_type="newborn_birth", ground_truth_diseases=["Z38.0"]
        ),
    )


def _screen(snapshot: str | None) -> dict:
    reset_perinatal_baseline_tracker()  # the screen is once per baby id; each call is a fresh cohort
    rec = _birth_record()
    config = SimpleNamespace(country="JP", snapshot_date=snapshot)
    enrich_newborn(SimpleNamespace(records=[rec], config=config))
    cutoff = snapshot_end_of_day(snapshot)
    if cutoff is not None:
        view_records_at([rec], cutoff)  # the enricher always produces the result; the view withholds it
    return rec.extensions["newborn"]["metabolic_screen"]


def _ctx(ext: dict) -> SimpleNamespace:
    rec = SimpleNamespace(extensions={"newborn": {"metabolic_screen": ext}})
    return SimpleNamespace(record=rec, patient_id=PID, country="jp", primary_enc_id=f"ENC-{PID}-01")


def test_result_after_the_snapshot_is_left_out_of_the_cif() -> None:
    before = fired().get("newborn.metabolic_screen.result_pending", 0)
    ext = _screen("2026-06-30")
    assert ext["collected_datetime"] <= datetime(2026, 6, 30, 23, 59, 59)
    assert ext["ordered_datetime"] == ADMIT
    for key in ("result_datetime", "outcome_key", "outcome_code"):
        assert key not in ext
    assert ext["result_pending"] is True
    assert fired()["newborn.metabolic_screen.result_pending"] == before + 1


def test_result_before_the_snapshot_is_kept() -> None:
    ext = _screen("2026-12-31")
    assert ext["result_datetime"] > ext["collected_datetime"]
    assert ext["outcome_key"] in ("pass", "refer")
    assert "result_pending" not in ext


def test_no_snapshot_keeps_the_result() -> None:
    assert "result_datetime" in _screen(None)


def test_result_on_the_snapshot_day_end_is_kept() -> None:
    full = _screen(None)
    day = full["result_datetime"].date().isoformat()
    assert "result_datetime" in _screen(day)


def test_engine_always_produces_the_result() -> None:
    out = build_metabolic_screen_workflow_data(
        _birth_record(), "JP", draw=sample_metabolic_screen(determinism.default_rng(0))
    )
    assert out is not None and "result_pending" not in out and out["result_datetime"] > out["collected_datetime"]


def test_pending_screen_in_fhir() -> None:
    ctx = _ctx(_screen("2026-06-30"))
    dr = _bb_newborn_metabolic_screen_diagnostic_report(ctx)[0]
    assert dr["status"] == "registered"
    for key in ("result", "conclusion", "conclusionCode", "issued"):
        assert key not in dr
    assert dr["effectiveDateTime"].startswith("2026-06-29")
    assert _bb_newborn_metabolic_screen_observation(ctx) == []
    assert _bb_newborn_metabolic_screen_service_request(ctx)[0]["status"] == "active"
    assert _bb_newborn_metabolic_screen_specimen(ctx)[0]["collection"]["collectedDateTime"].startswith("2026-06-29")


def test_resulted_screen_in_fhir_is_unchanged() -> None:
    ctx = _ctx(_screen("2026-12-31"))
    dr = _bb_newborn_metabolic_screen_diagnostic_report(ctx)[0]
    assert dr["status"] == "final" and dr["result"] and dr["issued"]
    assert _bb_newborn_metabolic_screen_observation(ctx)
    assert _bb_newborn_metabolic_screen_service_request(ctx)[0]["status"] == "completed"


def test_resulted_report_keeps_its_field_order() -> None:
    dr = _bb_newborn_metabolic_screen_diagnostic_report(_ctx(_screen("2026-12-31")))[0]
    keys = list(dr)
    assert keys[:10] == [
        "resourceType",
        "id",
        "identifier",
        "status",
        "category",
        "code",
        "subject",
        "basedOn",
        "specimen",
        "conclusion",
    ]
    assert keys.index("performer") == 10
