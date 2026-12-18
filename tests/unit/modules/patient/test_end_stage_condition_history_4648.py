"""Issue #4648: the CKD Condition of a record states the stage the patient had then.

A patient who reaches CKD stage G5 on maintenance dialysis in a later year has the end-stage problem
(``N18.6``, JP ``N18.5``) as a Condition of its own that begins with the dialysis dependence; the records
before keep the staged ``N18`` Condition, and encounter references follow the record's own problem list.
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.codes.icd10 import icd10_system
from clinosim.locale.icd10_form import icd10_emit_code
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.output.fhir_r4.conditions.primary_ref import chronic_condition_ids
from clinosim.modules.patient.dialysis_marker import dialysis_onset, dialysis_status_conditions
from clinosim.types.longitudinal import YearSnapshot
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit

_FIRST_SEEN = {"N18": "2024-03-01T10:00:00", "N18.6": "2025-02-01T10:00:00", "Z99.2": "2025-02-01T10:00:00"}


def _chronic(code: str, stage: str = "", onset: str = "2015-03-04") -> dict:
    return {"code": code, "onset_date": onset, "severity": "", "stage": stage}


def _cif_record(dialysis: bool) -> dict:
    chronic = [_chronic("N18", "CKD G5" if dialysis else "CKD G4")]
    if dialysis:
        chronic.append(_chronic("Z99.2", onset="2025-01-01"))
    start = "2025-02-01T10:00:00" if dialysis else "2024-03-01T10:00:00"
    encounter = {"encounter_id": "E-1", "encounter_type": "outpatient", "admission_datetime": start}
    return {"patient": {"sex": "M", "chronic_conditions": chronic}, "encounters": [encounter]}


def _by_code(conds: list[dict]) -> dict[str, dict]:
    return {c["code"]["coding"][0]["code"]: c for c in conds}


@pytest.mark.parametrize(("country", "end_stage"), [("US", "N18.6"), ("JP", "N18.5")])
def test_record_before_dialysis_has_no_end_stage_code(country: str, end_stage: str) -> None:
    end_stage = icd10_emit_code(icd10_system(country), end_stage)  # JP writes the MHLW form (Issue #4994)
    z992 = icd10_emit_code(icd10_system(country), "Z99.2")
    before = _by_code(_build_conditions(_cif_record(False), "P-1", country, _FIRST_SEEN))
    assert end_stage not in before and z992 not in before
    after = _by_code(_build_conditions(_cif_record(True), "P-1", country, _FIRST_SEEN))
    assert end_stage in after and z992 in after


def test_end_stage_condition_is_its_own_condition_with_its_own_onset() -> None:
    before = _build_conditions(_cif_record(False), "P-1", "US", _FIRST_SEEN)
    after = _by_code(_build_conditions(_cif_record(True), "P-1", "US", _FIRST_SEEN))
    (staged,) = before
    end_stage = after["N18.6"]
    assert staged["id"] != end_stage["id"]
    assert end_stage["onsetDateTime"].startswith("2025-01-01")
    assert end_stage["recordedDate"].startswith("2025-02-01")
    # the staged problem is superseded from the first record that carries the end-stage one
    assert staged["clinicalStatus"]["coding"][0]["code"] == "inactive"
    assert staged["abatementDateTime"].startswith("2025-02-01")
    assert end_stage["clinicalStatus"]["coding"][0]["code"] == "active"


def test_encounter_references_follow_the_records_problem_list() -> None:
    before_ids = chronic_condition_ids("P-1", ["N18"])
    after_ids = chronic_condition_ids("P-1", ["N18", "Z99.2"])
    emitted = _by_code(_build_conditions(_cif_record(True), "P-1", "US", _FIRST_SEEN))
    assert after_ids[0] == emitted["N18.6"]["id"]
    assert after_ids[1] == emitted["Z99.2"]["id"]
    assert before_ids[0] != after_ids[0]
    assert before_ids[0] == _build_conditions(_cif_record(False), "P-1", "US", _FIRST_SEEN)[0]["id"]


def test_dialysis_onset_is_the_year_the_stage_reached_g5() -> None:
    ckd = [ChronicCondition(code="N18", stage="CKD G5", onset_date=date(2015, 3, 4))]
    progressed = type(
        "P",
        (),
        {
            "longitudinal_history": [
                YearSnapshot(2024, chronic_stages={"N18": "CKD G4"}),
                YearSnapshot(2025, chronic_stages={"N18": "CKD G5"}),
            ]
        },
    )()
    (z,) = dialysis_status_conditions(ckd, True, progressed)
    assert z.onset_date == date(2025, 1, 1)
    at_g5_from_start = type("P", (), {"longitudinal_history": [YearSnapshot(2024, chronic_stages={"N18": "CKD G5"})]})()
    assert dialysis_onset(at_g5_from_start, date(2015, 3, 4)) == date(2015, 3, 4)
