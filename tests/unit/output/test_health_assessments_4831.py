"""Issue #4831: US Core health status assessments (screening forms, disability, exercise, pregnancy)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from clinosim.modules.output.fhir_r4 import builder as fhir_builder
from clinosim.modules.output.fhir_r4.assessments.data import load_assessments
from clinosim.modules.output.fhir_r4.assessments.pregnancy import _bb_pregnancy_assessments, is_pregnant_on
from clinosim.modules.output.fhir_r4.assessments.screening import (
    _bb_screening_assessments,
    _phq9_item_scores,
    questionnaire_response_id,
)

pytestmark = pytest.mark.unit

_START = "2026-03-02T09:00:00"
_SCREEN = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-observation-screening-assessment"


def _wellness(
    *,
    sex: str = "F",
    age: int = 34,
    visit: str = "annual_health_screening",
    enc_type: str = "outpatient",
    chronic: list[dict[str, Any]] | None = None,
    periods: list[dict[str, Any]] | None = None,
    insurance: str = "medicaid",
    pid: str = "P1",
    enc_id: str = "ENC-P1-1",
    **over: Any,
) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "patient": {
            "patient_id": pid,
            "age": age,
            "sex": sex,
            "date_of_birth": f"{2026 - age - 1}-01-01",
            "insurance_type": insurance,
            "chronic_conditions": chronic or [],
            "state_periods": periods or [],
        },
        "encounters": [
            {
                "encounter_id": enc_id,
                "encounter_type": enc_type,
                "attending_physician_id": "DR-1",
                "admission_datetime": _START,
            }
        ],
        "condition_event": {"visit_condition_id": visit},
        "adl_assessments": [],
    }
    rec.update(over)
    return rec


def _ctx(rec: dict[str, Any], country: str = "US") -> SimpleNamespace:
    return SimpleNamespace(
        record=rec, country=country, patient_id=rec["patient"]["patient_id"], patient_sex=rec["patient"]["sex"]
    )


def _codes(resources: list[dict[str, Any]]) -> list[str]:
    return [r["code"]["coding"][0]["code"] for r in resources if r["resourceType"] == "Observation"]


def _all_forms(**kw: Any) -> list[dict[str, Any]]:
    """Every form of a wellness visit: the uptake hash is made certain by 100 probes of other ids."""
    out: list[dict[str, Any]] = []
    for i in range(60):
        out += _bb_screening_assessments(_ctx(_wellness(pid=f"P{i}", enc_id=f"ENC-{i}", **kw)))
    return out


# --- the data file ---------------------------------------------------------------------------


def test_the_data_file_loads_and_every_rate_cites_a_source_or_a_modelling_choice() -> None:
    table = load_assessments()
    assert table.hrsn.any_need_probability["public"].basis == "cms-ahc-2020"
    assert table.disability.rate_basis == "cdc-dhds-disability"
    assert table.disability.questions["mobility"].rate == pytest.approx(0.122)
    assert table.phq9.positive_rate.basis == "nchs-db527"


# --- which visits ------------------------------------------------------------------------------


def test_forms_are_written_at_wellness_visits_only() -> None:
    assert _all_forms(visit="annual_health_screening")
    assert _all_forms(visit="chronic_followup") == []
    assert _all_forms(enc_type="emergency", visit="") == []


def test_jp_output_gets_no_assessment() -> None:
    rec = _wellness()
    assert _bb_screening_assessments(_ctx(rec, "JP")) == []
    assert _bb_pregnancy_assessments(_ctx(rec, "JP")) == []


def test_age_gates_follow_the_questionnaires() -> None:
    child = {r["code"]["coding"][0]["code"] for r in _all_forms(age=14, sex="M") if r["resourceType"] == "Observation"}
    assert child == {"44261-6"}  # only the PHQ-9 is asked from age 12
    toddler = _all_forms(age=7, sex="M", visit="well_child_school")
    assert toddler == []


# --- QuestionnaireResponse and Observations ----------------------------------------------------


def test_each_form_is_a_questionnaire_response_with_observations_pointing_at_it() -> None:
    out = _all_forms()
    forms = {r["questionnaire"] for r in out if r["resourceType"] == "QuestionnaireResponse"}
    assert forms == {"http://loinc.org/q/96777-8", "http://loinc.org/q/44249-1", "http://loinc.org/q/89574-8"}
    ids = {r["id"] for r in out if r["resourceType"] == "QuestionnaireResponse"}
    for qr in (r for r in out if r["resourceType"] == "QuestionnaireResponse"):
        assert qr["status"] == "completed"
        assert qr["subject"]["reference"].startswith("Patient/")
        assert qr["authored"].startswith("2026-03-02T09:00")
        assert all(i["answer"] for i in qr["item"])
    derived = [r for r in out if r["resourceType"] == "Observation" and "derivedFrom" in r]
    assert derived
    assert all(r["derivedFrom"][0]["reference"].split("/")[1] in ids for r in derived)
    assert all(r["meta"]["profile"] == [_SCREEN] for r in out if r["resourceType"] == "Observation")


def test_the_questionnaire_response_id_is_stable() -> None:
    assert questionnaire_response_id("ENC-1", "hrsn") == questionnaire_response_id("ENC-1", "hrsn")
    assert questionnaire_response_id("ENC-1", "hrsn") != questionnaire_response_id("ENC-1", "phq9")
    assert questionnaire_response_id("ENC-1", "hrsn").startswith("qr-")


def test_the_screening_categories_are_the_us_core_ones() -> None:
    out = [r for r in _all_forms() if r["resourceType"] == "Observation"]
    by_code = {r["code"]["coding"][0]["code"]: [c["coding"][0]["code"] for c in r["category"]] for r in out}
    assert by_code["88122-7"] == ["sdoh", "survey"]
    assert by_code["44261-6"] == ["survey"]
    assert by_code["89555-7"] == ["survey", "activity"]
    assert by_code["69859-7"] == ["survey", "disability-status"]


def test_building_twice_gives_the_same_resources() -> None:
    assert _all_forms() == _all_forms()


# --- agreement with the record -----------------------------------------------------------------


def _phq_total(rec: dict[str, Any]) -> int | None:
    for i in range(1, 40):
        rec["encounters"][0]["encounter_id"] = f"ENC-X{i}"
        out = _bb_screening_assessments(_ctx(rec))
        totals = [r for r in out if r["resourceType"] == "Observation" and r["code"]["coding"][0]["code"] == "44261-6"]
        if totals:
            return int(totals[0]["valueInteger"])
    return None


def test_phq9_total_follows_the_severity_of_recorded_depression() -> None:
    for stage, (low, high) in {"PHQ-9 none": (0, 4), "PHQ-9 moderate": (10, 14), "PHQ-9 severe": (20, 27)}.items():
        chronic = [{"code": "F33", "stage": stage}]
        total = _phq_total(_wellness(age=40, chronic=chronic))
        assert total is not None and low <= total <= high, stage


def test_phq9_item_answers_add_up_to_the_total() -> None:
    visit = SimpleNamespace(patient_id="P9")
    for total in (0, 5, 13, 27):
        scores = _phq9_item_scores(visit, total)  # type: ignore[arg-type]
        assert sum(scores) == total and max(scores) <= 3 and len(scores) == 9


def test_exercise_answers_agree_with_the_guideline_arithmetic() -> None:
    qty: dict[str, dict[str, float]] = {}
    for i in range(80):
        out = _bb_screening_assessments(_ctx(_wellness(pid=f"E{i}", enc_id=f"ENC-E{i}", age=40, sex="M")))
        panel = [r for r in out if r["resourceType"] == "Observation" and r["code"]["coding"][0]["code"] == "89574-8"]
        if not panel:
            continue
        items = {
            r["code"]["coding"][0]["code"]: r["valueQuantity"]["value"]
            for r in out
            if r["resourceType"] == "Observation"
            and r["id"] in {m["reference"].split("/")[1] for m in panel[0]["hasMember"]}
        }
        qty[f"E{i}"] = items
    assert qty
    for items in qty.values():
        days, minutes = items["89555-7"], items["68516-4"]
        assert 0 <= days <= 7 and minutes >= 0 and (days > 0 or minutes == 0)


def test_dressing_difficulty_is_read_from_the_barthel_assessment() -> None:
    def answer(adl: list[dict[str, Any]]) -> str:
        for i in range(60):
            out = _bb_screening_assessments(
                _ctx(_wellness(pid=f"D{i}", enc_id=f"ENC-D{i}", age=70, adl_assessments=adl))
            )
            for r in out:
                if r["resourceType"] == "Observation" and r["code"]["coding"][0]["code"] == "69860-5":
                    return str(r["valueCodeableConcept"]["coding"][0]["code"])
        raise AssertionError("no disability form drawn")

    assert answer([{"dressing": 5, "bathing": 5}]) == "LA33-6"
    assert answer([{"dressing": 10, "bathing": 0}]) == "LA33-6"
    assert answer([{"dressing": 10, "bathing": 5}]) == "LA32-8"


def test_a_condition_that_limits_walking_raises_the_mobility_answer() -> None:
    def share(chronic: list[dict[str, Any]]) -> float:
        yes = total = 0
        for i in range(200):
            out = _bb_screening_assessments(_ctx(_wellness(pid=f"M{i}", enc_id=f"ENC-M{i}", age=60, chronic=chronic)))
            for r in out:
                if r["resourceType"] == "Observation" and r["code"]["coding"][0]["code"] == "69859-7":
                    total += 1
                    yes += r["valueCodeableConcept"]["coding"][0]["code"] == "LA33-6"
        return yes / total

    assert share([{"code": "G20"}]) > share([]) + 0.2


# --- pregnancy -----------------------------------------------------------------------------------

_PERIOD = {"state_type": "pregnancy", "start_date": "2025-09-01", "end_date": "2026-05-20", "outcome": "delivered"}


def test_pregnancy_status_follows_the_pregnancy_periods() -> None:
    patient = {"state_periods": [_PERIOD, {"state_type": "pregnancy", "start_date": "2026-08-01"}]}
    assert is_pregnant_on(patient, "2026-03-02")
    assert is_pregnant_on(patient, "2026-05-20")  # the delivery day is still pregnant
    assert not is_pregnant_on(patient, "2026-05-21")
    assert is_pregnant_on(patient, "2026-09-30")  # an open period is still going on
    assert not is_pregnant_on({"state_periods": []}, "2026-03-02")


def _status(rec: dict[str, Any]) -> list[str]:
    return [
        r["valueCodeableConcept"]["coding"][0]["code"]
        for r in _bb_pregnancy_assessments(_ctx(rec))
        if r["code"]["coding"][0]["code"] == "82810-3"
    ]


def test_pregnancy_status_is_recorded_for_women_in_the_age_range() -> None:
    assert _status(_wellness(periods=[_PERIOD], visit="chronic_followup")) == ["77386006"]  # pregnant: any visit
    assert _status(_wellness(visit="chronic_followup")) == []  # not pregnant, plain visit: not asked
    assert _status(_wellness()) == ["60001007"]  # wellness visit
    assert _status(_wellness(enc_type="emergency", visit="")) == ["60001007"]
    assert _status(_wellness(sex="M")) == []
    assert _status(_wellness(age=12, visit="well_child_school")) == []
    assert _status(_wellness(age=55)) == []


def test_pregnancy_status_resource_conforms_to_the_profile_shape() -> None:
    obs = _bb_pregnancy_assessments(_ctx(_wellness()))[0]
    assert obs["meta"]["profile"] == [
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-observation-pregnancystatus"
    ]
    assert obs["category"][0]["coding"][0]["code"] == "social-history"
    assert obs["code"]["coding"][0]["code"] == "82810-3"
    assert obs["effectiveDateTime"].startswith("2026-03-02")
    assert obs["subject"]["reference"].startswith("Patient/")


def test_pregnancy_intent_is_asked_of_non_pregnant_women_at_wellness_visits() -> None:
    def intents(**kw: Any) -> list[str]:
        out: list[str] = []
        for i in range(40):
            for r in _bb_pregnancy_assessments(_ctx(_wellness(pid=f"I{i}", enc_id=f"ENC-I{i}", **kw))):
                if r["code"]["coding"][0]["code"] == "86645-9":
                    assert r["meta"]["profile"] == [
                        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-observation-pregnancyintent"
                    ]
                    out.append(r["valueCodeableConcept"]["coding"][0]["code"])
        return out

    assert set(intents()) <= {"454411000124108", "454401000124105", "454381000124105"}
    assert intents()
    # the three concepts exist only in the SNOMED CT US Edition, which the coding names
    sample = next(
        r
        for i in range(40)
        for r in _bb_pregnancy_assessments(_ctx(_wellness(pid=f"V{i}", enc_id=f"ENC-V{i}")))
        if r["code"]["coding"][0]["code"] == "86645-9"
    )
    assert sample["valueCodeableConcept"]["coding"][0]["version"] == "http://snomed.info/sct/731000124108"
    assert intents(periods=[_PERIOD]) == []
    assert intents(age=50) == []
    assert intents(visit="chronic_followup") == []
    assert intents(sex="M") == []


# --- the export ---------------------------------------------------------------------------------


def test_the_builders_are_registered() -> None:
    names = fhir_builder.available_builders()
    assert "_bb_screening_assessments" in names and "_bb_pregnancy_assessments" in names
