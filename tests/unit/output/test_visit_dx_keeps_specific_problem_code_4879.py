"""Issue #4879: a visit does not repeat the generic code beside the specific code of the problem list.

A dialysis patient's problem list holds the end-stage CKD code (N18.6, JP N18.5) and Z99.2. The chronic
follow-up visit names the disease by the generic family code (N18, US N18.9); that is the same problem,
not a new, less specific diagnosis. The visit carries the problem-list code in ``Encounter.reasonCode``
and ``Encounter.diagnosis[]``, and no extra admitting Condition is emitted.
"""

from __future__ import annotations

import pytest

from clinosim.codes.icd10 import icd10_system
from clinosim.locale.icd10_form import icd10_emit_code
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.output.fhir_r4.encounters.encounter import _build_encounter

pytestmark = pytest.mark.unit

_ENC = {
    "encounter_id": "E-1",
    "encounter_type": "outpatient",
    "admission_datetime": "2026-01-21T10:12:00",
    "discharge_datetime": "2026-01-21T10:24:00",
    "status": "finished",
    "chief_complaint": "Renal function monitoring",
}


def _chronic(code: str, stage: str = "") -> dict:
    return {"code": code, "onset_date": "2015-03-04", "severity": "", "stage": stage}


def _cif_with_dx(chronic: list[dict], dx: str) -> dict:
    return {
        "patient": {"sex": "M", "chronic_conditions": chronic},
        "encounters": [_ENC],
        "clinical_diagnosis": {"admission_diagnosis_code": dx, "discharge_diagnosis_code": dx},
    }


@pytest.mark.parametrize(("country", "staged"), [("US", "N18.6"), ("JP", "N18.5")])
def test_dialysis_visit_carries_the_staged_code(country: str, staged: str) -> None:
    rec = _cif_with_dx([_chronic("N18", "CKD G5"), _chronic("Z99.2")], "N18")
    conds = _build_conditions(rec, "P-1", country, {})
    enc_dx = [c for c in conds if c["category"][0]["coding"][0]["code"] == "encounter-diagnosis"]
    assert [c["code"]["coding"][0]["code"] for c in enc_dx] == []
    staged = icd10_emit_code(icd10_system(country), staged)
    problem = next(c for c in conds if c["code"]["coding"][0]["code"] == staged)
    enc = _build_encounter(
        _ENC,
        "P-1",
        primary_dx_code="N18",
        admit_dx_code="N18",
        country=country,
        chronic_condition_codes=["N18", "Z99.2"],
    )
    assert enc["reasonCode"][0]["coding"][0]["code"] == staged
    assert [d["condition"]["reference"] for d in enc["diagnosis"] if d["use"]["coding"][0]["code"] == "AD"] == []
    assert any(d["condition"]["reference"] == f"Condition/{problem['id']}" for d in enc["diagnosis"])


def test_ckd_patient_without_a_stage_keeps_n18_9() -> None:
    rec = _cif_with_dx([_chronic("N18", "CKD G3")], "N18")
    conds = _build_conditions(rec, "P-1", "US", {})
    assert [c["code"]["coding"][0]["code"] for c in conds] == ["N18.9"]
    enc = _build_encounter(
        _ENC, "P-1", primary_dx_code="N18", admit_dx_code="N18", country="US", chronic_condition_codes=["N18"]
    )
    assert enc["reasonCode"][0]["coding"][0]["code"] == "N18.9"


def test_generic_visit_code_next_to_a_specific_problem_is_not_repeated() -> None:
    """The same rule for any family: depression F32.9 on the visit, F32.2 on the problem list."""
    rec = _cif_with_dx([_chronic("F32.2")], "F32.9")
    conds = _build_conditions(rec, "P-1", "US", {})
    assert [c["code"]["coding"][0]["code"] for c in conds] == ["F32.2"]
    enc = _build_encounter(
        _ENC, "P-1", primary_dx_code="F32.9", admit_dx_code="F32.9", country="US", chronic_condition_codes=["F32.2"]
    )
    assert enc["reasonCode"][0]["coding"][0]["code"] == "F32.2"


def test_specific_visit_code_beside_a_generic_problem_keeps_its_own_condition() -> None:
    """A visit that is more specific than the problem list is a refinement and stays (COPD exacerbation)."""
    rec = _cif_with_dx([_chronic("J44")], "J44.1")
    conds = _build_conditions(rec, "P-1", "US", {})
    assert {c["code"]["coding"][0]["code"] for c in conds} >= {"J44.1"}
