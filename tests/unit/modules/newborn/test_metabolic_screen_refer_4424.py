"""A metabolic screen that refers is not an unsuccessful procedure (Issue #4424).

The heel-stick collection succeeded whatever the screen finds, so its ``Procedure.outcome`` is Successful
(385669000) for both verdicts; the verdict is stated on the result Observation and the report conclusion
with the SNOMED result concepts Negative (260385009) and Positive (10828004), not a procedure-outcome code.
A pending screen still states no outcome (Issue #4387).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.newborn import enrich_newborn
from clinosim.modules.newborn import enricher as newborn_enricher
from clinosim.modules.newborn.engine import (
    MetabolicScreenDraw,
    load_newborn_config,
    reset_perinatal_baseline_tracker,
)
from clinosim.modules.newborn.fhir_emit import (
    _bb_newborn_metabolic_screen_diagnostic_report,
    _bb_newborn_metabolic_screen_observation,
)
from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.clinical import ConditionEvent
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 25, 10, 0)


def _birth_record(pid: str) -> CIFPatientRecord:
    enc = Encounter(
        encounter_id=f"ENC-{pid}-01",
        patient_id=pid,
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=ADMIT,
        discharge_datetime=ADMIT + timedelta(days=5),
    )
    return CIFPatientRecord(
        patient=PatientProfile(patient_id=pid, sex="M", age=0),
        encounters=[enc],
        condition_event=ConditionEvent(
            condition_id="C", condition_type="newborn_birth", ground_truth_diseases=["Z38.0"]
        ),
    )


@pytest.fixture
def force_verdict(monkeypatch: pytest.MonkeyPatch):
    """Make the enricher's metabolic-screen draw carry the given verdict uniform
    (0.0 = pass, 0.9999 = refer), so a path is reached by construction."""

    def _force(verdict: float) -> None:
        monkeypatch.setattr(
            newborn_enricher, "sample_metabolic_screen", lambda rng: MetabolicScreenDraw(verdict, 0.5, 0.5)
        )

    return _force


def _run(pid: str, snapshot: str | None, country: str = "JP"):
    reset_perinatal_baseline_tracker()
    rec = _birth_record(pid)
    cfg = SimpleNamespace(country=country, snapshot_date=snapshot)
    enrich_newborn(SimpleNamespace(records=[rec], config=cfg))
    cutoff = snapshot_end_of_day(snapshot)
    if cutoff is not None:
        view_records_at([rec], cutoff)  # the enricher always produces the result; the view withholds it
    ctx = SimpleNamespace(
        record=rec,
        patient_id=pid,
        country=country.lower(),
        primary_enc_id=rec.encounters[0].encounter_id,
    )
    return rec, ctx


_REFER_PID = "POP-000001-BABY"


def test_refer_screen_collection_is_successful_and_result_states_refer(force_verdict) -> None:
    force_verdict(0.9999)
    pid = _REFER_PID
    rec, ctx = _run(pid, "2026-12-31")
    cif = [p for p in cif_record_dict(rec)["procedures"] if p["procedure_type"] == "metabolic_screen_tandem_ms"][0]
    proc = _build_procedure(cif, pid, 0, "JP")
    assert proc["outcome"]["coding"][0]["code"] == "385669000"
    obs = _bb_newborn_metabolic_screen_observation(ctx)[0]
    value = obs["valueCodeableConcept"]
    assert value["coding"][0]["code"] == "10828004"
    assert value["coding"][0]["display"] == "Positive"
    dr = _bb_newborn_metabolic_screen_diagnostic_report(ctx)[0]
    assert dr["conclusionCode"][0]["coding"][0]["code"] == "10828004"
    assert "385671000" not in str([proc, obs, dr])


def test_pass_screen_result_is_negative(force_verdict) -> None:
    force_verdict(0.0)
    rec, ctx = _run("POP-000001-BABY", "2026-12-31")
    ext = rec.extensions["newborn"]["metabolic_screen"]
    assert ext["outcome_key"] == "pass"
    obs = _bb_newborn_metabolic_screen_observation(ctx)[0]
    assert obs["valueCodeableConcept"]["coding"][0]["code"] == "260385009"


def test_pending_screen_still_states_no_outcome(force_verdict) -> None:
    force_verdict(0.9999)
    pid = _REFER_PID
    rec, _ = _run(pid, "2026-06-30")
    cif = [p for p in cif_record_dict(rec)["procedures"] if p["procedure_type"] == "metabolic_screen_tandem_ms"][0]
    assert cif["outcome_code"] == "" and cif["outcome_pending"] is True
    assert "outcome" not in _build_procedure(cif, pid, 0, "JP")


def test_config_names_completion_and_result_concepts() -> None:
    cfg = load_newborn_config()["metabolic_screen"]
    assert cfg["procedure_outcome"] == "385669000"
    assert (cfg["result_pass"], cfg["result_refer"]) == ("260385009", "10828004")
    assert "outcome_refer" not in cfg and "outcome_pass" not in cfg
