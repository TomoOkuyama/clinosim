"""Japanese lab, report, order and document elements carry no LOINC where no JP profile asks for it (Issue #4981).

Covers the rule file (``locale/jp/code_mapping_loinc.yaml``) and the rewrite pass of the FHIR export; US output has no
rule file and is untouched.
"""

from __future__ import annotations

import copy

import pytest

from clinosim.codes import code_exists
from clinosim.codes.fetched import FetchedContentMissingError
from clinosim.locale.loinc_policy import load_loinc_policy
from clinosim.modules.output.fhir_r4.post_process.loinc_policy import apply_country_loinc_policy

pytestmark = pytest.mark.unit

LOINC = "http://loinc.org"
JLAC10 = "http://jpfhir.jp/fhir/clins/CodeSystem/JLAC10/JP_CLINS_ObsLabResult_CoreLabo_CS"
DOC_CS = "http://jpfhir.jp/fhir/core/CodeSystem/JP_DocumentCodes_CS"


def _loinc(code: str) -> dict:
    return {"system": LOINC, "code": code, "display": "x"}


def test_us_has_no_rule_and_is_untouched() -> None:
    assert load_loinc_policy("US") is None
    resource = {"resourceType": "ServiceRequest", "code": {"coding": [_loinc("58410-2")], "text": "CBC"}}
    before = copy.deepcopy(resource)
    apply_country_loinc_policy(resource, "US")
    assert resource == before


def test_every_target_code_exists() -> None:
    policy = load_loinc_policy("JP")
    assert policy is not None
    targets = [t for table in policy.tables.values() for t in table.values()] + [r.to for r in policy.rules if r.to]
    try:
        for target in targets:
            assert code_exists(target.system, target.code), target
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")


def test_lab_observation_drops_loinc_beside_jlac10() -> None:
    obs = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "laboratory"}]}],
        "code": {"coding": [{"system": JLAC10, "code": "3B035000002399801"}, _loinc("1920-8")], "text": "AST"},
    }
    apply_country_loinc_policy(obs, "JP")
    assert [c["system"] for c in obs["code"]["coding"]] == [JLAC10]


def test_lab_observation_keeps_loinc_when_it_is_the_only_coding() -> None:
    obs = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "laboratory"}]}],
        "code": {"coding": [_loinc("883-9")], "text": "ABO"},
    }
    apply_country_loinc_policy(obs, "JP")
    assert obs["code"]["coding"][0]["system"] == LOINC


def test_survey_observations_are_not_touched() -> None:
    obs = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "survey"}]}],
        "code": {"coding": [{"system": "y", "code": "a"}, _loinc("72133-2")], "text": "score"},
    }
    before = copy.deepcopy(obs)
    apply_country_loinc_policy(obs, "JP")
    assert obs == before


def test_lab_report_takes_the_profile_slice_code_and_keeps_its_category() -> None:
    category = {"coding": [_loinc("LP29693-6")]}
    report = {
        "resourceType": "DiagnosticReport",
        "category": [category],
        "code": {"coding": [_loinc("58410-2")], "text": "血算"},
    }
    apply_country_loinc_policy(report, "JP")
    assert report["code"]["coding"] == [
        {"system": DOC_CS, "code": "11502-2", "display": report["code"]["coding"][0]["display"]}
    ]
    assert report["code"]["coding"][0]["display"] == "検体検査報告書"
    assert report["category"] == [category]
    assert report["code"]["text"] == "血算"


def test_imaging_report_loses_the_procedure_loinc_and_keeps_the_japanese_report_code() -> None:
    report = {
        "resourceType": "DiagnosticReport",
        "category": [{"coding": [_loinc("LP29684-5")]}],
        "code": {"coding": [{"system": DOC_CS, "code": "18748-4"}, _loinc("24627-2")], "text": "胸部CT"},
    }
    apply_country_loinc_policy(report, "JP")
    assert [c["code"] for c in report["code"]["coding"]] == ["18748-4"]


def test_service_request_code_loses_loinc_and_keeps_text() -> None:
    sr = {"resourceType": "ServiceRequest", "code": {"coding": [_loinc("58410-2")], "text": "血算"}}
    apply_country_loinc_policy(sr, "JP")
    assert sr["code"] == {"text": "血算"}


def test_composition_type_and_sections_map_to_the_japanese_document_codes() -> None:
    doc = {
        "resourceType": "Composition",
        "type": {"coding": [_loinc("34131-3")], "text": "外来経過記録"},
        "section": [
            {"code": {"coding": [_loinc("18776-5")], "text": "計画"}},
            {"code": {"coding": [_loinc("61150-9")], "text": "主観的所見"}},
        ],
    }
    apply_country_loinc_policy(doc, "JP")
    assert [(c["system"], c["code"]) for c in doc["type"]["coding"]] == [(DOC_CS, "34108-1")]
    assert doc["section"][0]["code"]["coding"][0]["code"] == "56447-6"
    assert doc["section"][1]["code"] == {"text": "主観的所見"}


def test_vital_signs_take_the_nursing_observation_code_and_the_rest_keep_loinc() -> None:
    vital = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "vital-signs"}]}],
        "code": {"coding": [_loinc("85354-9")], "text": "血圧"},
        "component": [
            {"code": {"coding": [_loinc("8480-6")], "text": "収縮期血圧"}},
            {"code": {"coding": [_loinc("8462-4")], "text": "拡張期血圧"}},
        ],
    }
    apply_country_loinc_policy(vital, "JP")
    nursing = "http://medis.or.jp/CodeSystem/master-nursingObservationKeyCode"
    assert [(c["system"], c["code"]) for c in vital["code"]["coding"]] == [(nursing, "31002365")]
    assert [c["code"]["coding"][0]["code"] for c in vital["component"]] == ["31001848", "31001849"]
    assert vital["code"]["coding"][0]["display"] == "血圧"
    height = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "vital-signs"}]}],
        "code": {"coding": [_loinc("8302-2")], "text": "身長"},
    }
    apply_country_loinc_policy(height, "JP")
    assert height["code"]["coding"][0]["system"] == LOINC


def test_social_history_takes_the_jp_core_code_and_an_unlisted_item_keeps_loinc() -> None:
    smoking = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "social-history"}]}],
        "code": {"coding": [_loinc("72166-2")], "text": "喫煙状況"},
    }
    apply_country_loinc_policy(smoking, "JP")
    assert [(c["system"], c["code"]) for c in smoking["code"]["coding"]] == [
        ("http://jpfhir.jp/fhir/core/CodeSystem/JP_ObservationSocialHistoryCode_CS", "MD0012880")
    ]
    care = {
        "resourceType": "Observation",
        "category": [{"coding": [{"system": "x", "code": "social-history"}]}],
        "code": {"coding": [_loinc("80391-6")], "text": "要介護度"},
    }
    apply_country_loinc_policy(care, "JP")
    assert care["code"]["coding"][0]["system"] == LOINC
