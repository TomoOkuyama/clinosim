"""Issue #4891: a visit diagnosed with a code more specific than a bare-category problem-list
entry of its family keeps its own Condition, and the stay's diagnosis references point at it.

Rules (one place, ``conditions/primary_ref.py``, with ``specific_problem_code`` of Issue #4879 as
its mirror): a generic visit code (bare category or ``.9``) is the problem-list entry of its family;
a specific visit code is a Condition of its own. The family table
``clinosim/modules/diagnosis/reference_data/visit_diagnosis_refinement.yaml`` says whether that
Condition is an episode (resolved at discharge) or a refinement of the problem (stays active).
"""

from __future__ import annotations

import pytest

from clinosim.modules.diagnosis.visit_diagnosis_refinement import visit_code_refines_problem
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    chronic_condition_id,
    encounter_primary_condition_id,
    is_chronic_primary,
    needs_admission_diagnosis_condition,
    primary_condition_ref,
    primary_condition_ref_from_codes,
)

pytestmark = pytest.mark.unit

FAMILIES = [("J44.1", "J44"), ("F32.2", "F32"), ("E11.10", "E11"), ("N18.3", "N18")]


def _case(visit: str, chronic: str, enc_type: str = "inpatient") -> dict:
    return {
        "clinical_diagnosis": {"admission_diagnosis_code": visit, "discharge_diagnosis_code": visit},
        "encounters": [
            {
                "encounter_id": "enc-1",
                "encounter_type": enc_type,
                "status": "completed",
                "admission_datetime": "2026-05-01T10:00:00",
                "discharge_datetime": "2026-05-04T11:00:00",
            }
        ],
        "patient": {"chronic_conditions": [{"code": chronic, "onset_date": "2015-01-01"}]},
    }


@pytest.mark.parametrize(("visit", "chronic"), FAMILIES)
def test_specific_visit_code_is_not_merged_into_the_bare_category_entry(visit: str, chronic: str) -> None:
    record = _case(visit, chronic)
    assert not is_chronic_primary(record)
    assert primary_condition_ref(record, "PAT", "enc-1") == encounter_primary_condition_id("PAT", "enc-1")
    assert primary_condition_ref_from_codes(visit, [chronic], "PAT", "enc-1") == encounter_primary_condition_id(
        "PAT", "enc-1"
    )
    assert primary_condition_ref(record, "PAT", "enc-1") != chronic_condition_id("PAT", chronic)


@pytest.mark.parametrize(("visit", "chronic"), FAMILIES)
def test_discharge_reference_resolves_to_a_condition_with_the_visit_code(visit: str, chronic: str) -> None:
    record = _case(visit, chronic)
    conds = _build_conditions(record, "PAT", "US")
    ref = primary_condition_ref(record, "PAT", "enc-1")
    target = next(c for c in conds if c["id"] == ref)
    assert target["code"]["coding"][0]["code"] == visit
    # the problem-list entry stays beside it, and no extra admitting Condition is needed
    assert not needs_admission_diagnosis_condition(visit, visit, [chronic])
    assert sum(1 for c in conds if c["code"]["coding"][0]["code"] == visit) == 1


def test_generic_visit_code_still_merges_into_the_problem_list_entry() -> None:
    assert is_chronic_primary(_case("I50.9", "I50"))
    assert is_chronic_primary(_case("I50", "I50.9"))
    assert is_chronic_primary(_case("F32.9", "F32.2"))
    assert is_chronic_primary(_case("J44.1", "J44.1"))


def test_family_table_decides_episode_or_refinement() -> None:
    assert not visit_code_refines_problem("J44.1")  # exacerbation: an episode
    assert not visit_code_refines_problem("F32.2")  # severe depressive episode: an episode
    assert not visit_code_refines_problem("E11.10")  # ketoacidosis: an episode
    assert visit_code_refines_problem("N18.3")  # CKD stage: the problem stated more precisely
    assert visit_code_refines_problem("E11.42")  # chronic complication of diabetes
    assert not visit_code_refines_problem("")


def test_episode_resolves_at_discharge_and_refinement_stays_active() -> None:
    by_code = {c["code"]["coding"][0]["code"]: c for c in _build_conditions(_case("J44.1", "J44"), "PAT", "US")}
    assert by_code["J44.1"]["clinicalStatus"]["coding"][0]["code"] == "resolved"
    assert "abatementDateTime" in by_code["J44.1"]
    refine = {c["code"]["coding"][0]["code"]: c for c in _build_conditions(_case("N18.3", "N18"), "PAT", "US")}
    assert refine["N18.3"]["clinicalStatus"]["coding"][0]["code"] == "active"
    assert "abatementDateTime" not in refine["N18.3"]
