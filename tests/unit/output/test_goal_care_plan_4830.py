"""Issue #4830: US Core Goal and CarePlan are emitted from the chronic-care facts of the CIF record."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from clinosim.codes.valuesets import concept_group
from clinosim.modules.output.fhir_r4 import builder as fhir_builder
from clinosim.modules.output.fhir_r4.conditions.care_goals import (
    check_target,
    established_at,
    goals_for,
    load_care_goals,
    measurement,
)
from clinosim.modules.output.fhir_r4.conditions.goal import _bb_goals, goal_id
from clinosim.modules.output.fhir_r4.encounters.care_plan import _bb_care_plans, care_plan_id
from clinosim.modules.output.fhir_r4.post_process.profile import _apply_us_core_profile

pytestmark = pytest.mark.unit

_START = "2026-03-02T09:00:00"


def _encounter(**over: Any) -> dict[str, Any]:
    enc = {
        "encounter_id": "ENC-P1-0001",
        "patient_id": "P1",
        "encounter_type": "outpatient",
        "status": "completed",
        "attending_physician_id": "DR-PC-001",
        "admission_datetime": _START,
        "discharge_datetime": "2026-03-02T09:30:00",
    }
    enc.update(over)
    return enc


def _visit_record(chronic: list[str], *, enc: dict[str, Any] | None = None, **over: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "patient": {
            "patient_id": "P1",
            "age": 58,
            "sex": "M",
            "chronic_conditions": [{"code": c, "onset_date": "2015-01-01"} for c in chronic],
            "current_medications": [
                {"drug_name": "Metformin", "dose": "500mg", "route": "PO", "frequency": "bid"},
            ],
        },
        "encounters": [enc or _encounter()],
        "condition_event": {"condition_type": "chronic_followup"},
        "clinical_diagnosis": {},
        "lab_results": [
            {"lab_name": "HbA1c", "value": 8.0, "unit": "%", "result_datetime": "2026-03-02T11:00:00"},
            {"lab_name": "LDL", "value": 92.0, "unit": "mg/dL", "result_datetime": "2026-03-02T11:00:00"},
        ],
        "vital_signs": [{"recorded_datetime": "2026-03-02T09:05:00", "systolic_bp": 118, "diastolic_bp": 84}],
    }
    rec.update(over)
    return rec


def _ctx(rec: dict[str, Any], country: str = "US", **over: Any) -> SimpleNamespace:
    base = {"record": rec, "country": country, "patient_id": "P1", "roster_map": {}, "first_seen": {}}
    base.update(over)
    return SimpleNamespace(**base)


# --- the rules -------------------------------------------------------------------------------


def test_every_goal_cites_a_source_or_is_a_modelling_choice() -> None:
    rules = load_care_goals().rules
    assert {r.key for r in rules} >= {"diabetes", "hypertension", "ldl_primary", "ldl_secondary_prevention"}
    for rule in rules:
        assert rule.basis, rule.key
        for target in rule.targets:
            assert (target.limit is None) != (target.state_code == ""), rule.key


def test_goals_follow_the_chronic_conditions_and_age() -> None:
    keys = lambda codes, age=58: [r.key for r in goals_for(codes, age)]  # noqa: E731
    assert keys(["E11.9", "I10"]) == ["diabetes", "hypertension"]
    assert keys(["E78"]) == ["ldl_primary"]
    # clinical ASCVD replaces the primary-prevention LDL goal by the secondary-prevention one
    assert keys(["E78", "I25"]) == ["ldl_secondary_prevention"]
    assert keys(["K76.0", "M17"]) == []
    assert keys(["E11.9"], age=12) == []
    assert keys(["E11.9"], age=None) == ["diabetes"]
    assert keys(["F17.210"]) == ["tobacco_cessation"]


def test_new_value_set_groups_cover_their_codes() -> None:
    assert concept_group("hypertension").contains("I10")
    assert concept_group("tobacco_use").contains("F17.210")
    assert not concept_group("tobacco_use").contains("F10.20")


def test_target_is_met_only_strictly_below_the_limit() -> None:
    diabetes = next(r for r in load_care_goals().rules if r.key == "diabetes")
    target = diabetes.targets[0]

    def result(value: float) -> bool | None:
        rec = {
            "lab_results": [{"lab_name": "HbA1c", "value": value, "unit": "%", "result_datetime": "2026-01-01T08:00"}]
        }
        found = check_target(target, rec)
        return None if found is None else found[1]

    assert result(6.9) is True
    assert result(7.0) is False
    # a value in another unit cannot be compared with the limit
    other = {
        "lab_results": [{"lab_name": "HbA1c", "value": 53, "unit": "mmol/mol", "result_datetime": "2026-01-01T08:00"}]
    }
    assert check_target(target, other) is None
    assert check_target(target, {}) is None


def test_measurement_takes_the_latest_value() -> None:
    rec = {
        "vital_signs": [
            {"recorded_datetime": "2026-01-01T08:00", "systolic_bp": 150},
            {"recorded_datetime": "2026-01-01T09:00", "systolic_bp": 128},
            {"recorded_datetime": "2026-01-01T10:00", "systolic_bp": None},
        ]
    }
    found = measurement(rec, "vital", "systolic_bp")
    assert found is not None and found.value == 128 and found.date == "2026-01-01"


def test_established_at_is_the_latest_of_the_earliest_starts_of_each_group() -> None:
    rule = next(r for r in load_care_goals().rules if r.key == "ldl_secondary_prevention")
    seen = {"": "2026-01-01T09:00:00", "E78": "2026-01-10T09:00:00", "I25": "2026-02-01T09:00:00"}
    assert established_at(rule, seen) == "2026-02-01T09:00:00"
    assert established_at(rule, {"E78": "2026-01-10T09:00:00"}) == ""


# --- Goal ------------------------------------------------------------------------------------


def test_goal_states_the_target_and_links_the_problem() -> None:
    goals = _bb_goals(_ctx(_visit_record(["E11.9", "I10"])))
    by_id = {g["id"]: g for g in goals}
    assert set(by_id) == {goal_id("P1", "diabetes"), goal_id("P1", "hypertension")}
    diabetes = by_id[goal_id("P1", "diabetes")]
    assert diabetes["lifecycleStatus"] == "active"
    assert diabetes["description"] == {"text": "Keep HbA1c below 7%"}
    assert diabetes["subject"]["reference"].startswith("Patient/")
    assert diabetes["startDate"] == "2026-03-02"
    assert diabetes["expressedBy"] == {"reference": "Practitioner/DR-PC-001"}
    [target] = diabetes["target"]
    assert target["measure"]["coding"][0]["code"] == "4548-4"
    assert target["detailQuantity"] == {
        "value": 7,
        "comparator": "<",
        "unit": "%",
        "system": "http://unitsofmeasure.org",
        "code": "%",
    }
    assert diabetes["addresses"][0]["reference"].startswith("Condition/cond-")
    # blood pressure: one target per part of the pair
    bp = by_id[goal_id("P1", "hypertension")]
    assert [t["measure"]["coding"][0]["code"] for t in bp["target"]] == ["8480-6", "8462-4"]
    assert bp["target"][0]["detailQuantity"]["code"] == "mm[Hg]"


def test_goal_with_a_desired_state_names_the_state() -> None:
    [goal] = _bb_goals(_ctx(_visit_record(["F17.210"])))
    detail = goal["target"][0]["detailCodeableConcept"]["coding"][0]
    assert (detail["system"], detail["code"]) == ("http://snomed.info/sct", "8517006")


def test_goal_is_written_by_the_record_that_establishes_it_only() -> None:
    first_seen = {"": _START, "E11.9": _START}
    here = _bb_goals(_ctx(_visit_record(["E11.9"]), first_seen=first_seen))
    assert [g["id"] for g in here] == [goal_id("P1", "diabetes")]
    later_enc = _encounter(encounter_id="ENC-P1-0002", admission_datetime="2026-06-01T09:00:00")
    later = _bb_goals(_ctx(_visit_record(["E11.9"], enc=later_enc), first_seen=first_seen))
    assert later == []


def test_goal_has_no_resource_for_jp_or_without_chronic_goals() -> None:
    assert _bb_goals(_ctx(_visit_record(["E11.9"]), country="JP")) == []
    assert _bb_goals(_ctx(_visit_record(["K76.0"]))) == []
    assert _bb_goals(_ctx(_visit_record([], encounters=[]))) == []


# --- CarePlan --------------------------------------------------------------------------------


def test_chronic_visit_plan_assesses_the_goals_and_lists_the_plan() -> None:
    ctx = _ctx(_visit_record(["E11.9", "I10"]))
    [plan] = _bb_care_plans(ctx)
    assert plan["id"] == care_plan_id("ENC-P1-0001")
    assert (plan["status"], plan["intent"]) == ("completed", "plan")
    assert plan["category"][0]["coding"][0]["code"] == "736271009"
    assert plan["period"]["start"].startswith("2026-03-02T09:00:00")
    assert plan["period"]["end"].startswith("2026-03-02T09:30:00")
    assert plan["author"] == {"reference": "Practitioner/DR-PC-001"}
    assert plan["encounter"]["reference"].startswith("Encounter/")
    assert plan["careTeam"][0]["reference"].startswith("CareTeam/careteam-")
    goal_ids = {g["id"] for g in _bb_goals(ctx)}
    assert {g["reference"] for g in plan["goal"]} == {f"Goal/{i}" for i in goal_ids}
    assert len(plan["addresses"]) == 2
    div = plan["text"]["div"]
    assert plan["text"]["status"] == "generated" and div.startswith('<div xmlns="http://www.w3.org/1999/xhtml">')
    assert "HbA1c 8 % on 2026-03-02: above goal" in div
    assert "Systolic blood pressure 118 mmHg on 2026-03-02: at goal" in div
    descriptions = [a["detail"]["description"] for a in plan["activity"]]
    assert "Metformin 500mg PO bid" in descriptions
    assert any(d.startswith("Follow-up visit in ") for d in descriptions)
    # every activity states a status, and none has both a reference and a detail (cpl-3)
    assert all("reference" not in a and a["detail"]["status"] for a in plan["activity"])


def test_assessment_says_when_a_value_was_not_measured() -> None:
    rec = _visit_record(["E11.9"], lab_results=[])
    [plan] = _bb_care_plans(_ctx(rec))
    assert "HbA1c: not measured at this visit" in plan["text"]["div"]


def test_plan_without_a_goal_still_lists_the_problems_and_medicines() -> None:
    [plan] = _bb_care_plans(_ctx(_visit_record(["K76.0"])))
    assert "goal" not in plan and len(plan["addresses"]) == 1
    assert plan["activity"]


def test_acute_emergency_and_open_visits_get_no_plan() -> None:
    assert _bb_care_plans(_ctx(_visit_record(["E11.9"], condition_event={"condition_type": "known_disease"}))) == []
    assert _bb_care_plans(_ctx(_visit_record(["E11.9"], enc=_encounter(encounter_type="emergency")))) == []
    assert _bb_care_plans(_ctx(_visit_record(["E11.9"]), country="JP")) == []


def test_discharge_plan_lists_the_prescription_and_the_destination() -> None:
    enc = _encounter(
        encounter_type="inpatient",
        admission_datetime="2026-03-01T10:00:00",
        discharge_datetime="2026-03-06T10:00:00",
        discharge_disposition="snf",
    )
    rec = _visit_record(
        ["I10"],
        enc=enc,
        condition_event={"condition_type": "known_disease"},
        discharge_prescription={
            "items": [{"drug_name": "Oseltamivir", "dose": "40mg PO BID", "route": "PO", "frequency": ""}]
        },
    )
    [plan] = _bb_care_plans(_ctx(rec, snapshot_date="2026-06-30"))
    assert plan["title"] == "Discharge plan (2026-03-01)"
    assert plan["category"][0]["coding"][0]["code"] == "736372004"
    assert plan["created"].startswith("2026-03-06T10:00:00")
    assert plan["description"] == "Discharged to: Skilled nursing facility"
    texts = [a["detail"]["description"] for a in plan["activity"]]
    assert "Oseltamivir 40mg PO BID" in texts and not any("PO BID PO" in t for t in texts)
    # a stay that ended with the patient's death, or is still open, has no plan
    assert _bb_care_plans(_ctx({**rec, "deceased": True})) == []
    assert _bb_care_plans(_ctx(rec, snapshot_date="2026-03-03")) == []


def test_output_is_deterministic_and_escaped() -> None:
    rec = _visit_record(["E11.9"])
    rec["patient"]["current_medications"] = [{"drug_name": "A<b>&", "dose": "1mg", "route": "", "frequency": ""}]
    first = json.dumps(_bb_care_plans(_ctx(rec)), sort_keys=True)
    assert first == json.dumps(_bb_care_plans(_ctx(rec)), sort_keys=True)
    assert "A&lt;b&gt;&amp; 1mg" in first


# --- registration and profile ----------------------------------------------------------------


def test_builders_are_registered_and_profiles_declared() -> None:
    names = fhir_builder.available_builders()
    assert "_bb_goals" in names and "_bb_care_plans" in names
    # a Goal is written before the CarePlan that points at it
    assert names.index("_bb_goals") < names.index("_bb_care_plans")
    for rt, tail in (("Goal", "us-core-goal"), ("CarePlan", "us-core-careplan")):
        resource: dict[str, Any] = {"resourceType": rt}
        _apply_us_core_profile(resource)
        assert resource["meta"]["profile"] == [f"http://hl7.org/fhir/us/core/StructureDefinition/{tail}"]


def test_goal_of_a_deceased_patient_is_cancelled_at_the_date_of_death() -> None:
    """A goal is no longer pursued after the patient dies (R4 ``cancelled``: the goal has been abandoned)."""
    rec = _visit_record(["E11.9"])
    rec["patient"]["date_of_death"] = "2026-05-01"
    [dead] = _bb_goals(_ctx(rec))
    assert dead["lifecycleStatus"] == "cancelled"
    assert dead["statusDate"] == "2026-05-01"
    assert dead["statusReason"] == "Patient died"
    [alive] = _bb_goals(_ctx(_visit_record(["E11.9"])))
    assert alive["lifecycleStatus"] == "active"
    assert "statusDate" not in alive
    assert "statusReason" not in alive
