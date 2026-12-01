"""The heel-stick Procedure states no outcome while the screen result is pending (Issue #4387, AD-32).

``Procedure.outcome`` of the screen is the screening verdict (pass: Successful, refer: Unsuccessful), drawn
from the same stream as the result. It is not known before the result is reported, so a screen that is
pending at the snapshot leaves it out; the collection itself stays ``completed``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.newborn import enrich_newborn
from clinosim.modules.newborn.engine import build_metabolic_screen_procedure, reset_perinatal_baseline_tracker
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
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


def _screen_procedure(snapshot: str | None) -> tuple[dict, dict]:
    """The CIF procedure dict (as written) and the FHIR Procedure of the heel-stick for one snapshot."""
    reset_perinatal_baseline_tracker()
    rec = _birth_record()
    enrich_newborn(SimpleNamespace(records=[rec], config=SimpleNamespace(country="JP", snapshot_date=snapshot)))
    cif = [p for p in cif_record_dict(rec)["procedures"] if p["procedure_type"] == "metabolic_screen_tandem_ms"][0]
    return cif, _build_procedure(cif, PID, 0, "JP")


def test_pending_screen_procedure_states_no_outcome() -> None:
    cif, fhir = _screen_procedure("2026-06-30")
    assert cif["outcome_code"] == ""
    assert cif["outcome_pending"] is True
    assert fhir["status"] == "completed"
    assert "outcome" not in fhir
    assert fhir["performedPeriod"]["start"].startswith("2026-06-29T10:00")


def test_resulted_screen_procedure_keeps_its_outcome() -> None:
    cif, fhir = _screen_procedure("2026-12-31")
    assert cif["outcome_code"] in ("385669000", "385671000")
    assert "outcome_pending" not in cif
    assert fhir["outcome"]["coding"][0]["code"] == cif["outcome_code"]


def test_no_snapshot_keeps_the_outcome() -> None:
    cif, fhir = _screen_procedure(None)
    assert cif["outcome_code"] and "outcome" in fhir


def test_procedure_and_workflow_agree_on_the_outcome() -> None:
    """The draw is kept: a resulted screen's Procedure outcome is the workflow's outcome."""
    reset_perinatal_baseline_tracker()
    rec = _birth_record()
    enrich_newborn(SimpleNamespace(records=[rec], config=SimpleNamespace(country="JP", snapshot_date="2026-12-31")))
    assert (
        rec.extensions["newborn"]["metabolic_screen"]["outcome_code"]
        == [p for p in rec.procedures if p.procedure_type == "metabolic_screen_tandem_ms"][0].outcome_code
    )


def test_engine_takes_the_snapshot_directly() -> None:
    pending = build_metabolic_screen_procedure(_birth_record(), "JP", snapshot_dt=datetime(2026, 6, 30, 23, 59, 59))
    resulted = build_metabolic_screen_procedure(_birth_record(), "JP")
    assert pending is not None and resulted is not None
    assert pending.outcome_pending and not pending.outcome_code
    assert not resulted.outcome_pending and resulted.outcome_code
