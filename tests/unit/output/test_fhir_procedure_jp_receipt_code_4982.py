"""A JP Procedure carries the 9-digit receipt code of the medical practice master (Issue #4982)."""

from __future__ import annotations

import re

import pytest

from clinosim.codes import code_exists, display, get_system_uri
from clinosim.codes.fetched import FetchedContentMissingError
from clinosim.locale.procedure_receipt import jp_receipt_code, load_receipt_code_rows
from clinosim.modules.output.fhir_r4.post_process.snomed_policy import apply_country_snomed_policy
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
from tests.owner_names import ssk_name

pytestmark = pytest.mark.unit

_MEDICAL = get_system_uri("jp-procedure-medical")
_K = get_system_uri("k-codes")
_NINE = re.compile(r"^\d{9}$")


def _proc(code_jp: str, proc_type: str, minutes: int = 0, code_us: str = "") -> dict:
    return {
        "procedure_id": "proc-4982",
        "patient_id": "pt",
        "encounter_id": "enc",
        "procedure_type": proc_type,
        "procedure_code": code_jp,
        "procedure_code_us": code_us,
        "procedure_code_jp": code_jp,
        "start_datetime": "2026-06-15T09:00:00",
        "duration_minutes": minutes,
    }


def test_system_is_the_jp_core_slice_system() -> None:
    assert _MEDICAL == "http://jpfhir.jp/fhir/core/CodeSystem/JP_ProcedureCodesMedical_CS"


def test_every_table_code_is_a_nine_digit_master_code() -> None:
    rows = load_receipt_code_rows("JP")
    assert rows
    try:
        for section, section_rows in rows.items():
            for row in section_rows:
                assert _NINE.match(row.code), (section, row)
                assert code_exists("jp-procedure-medical", row.code), (section, row)
                assert display("jp-procedure-medical", row.code, "ja"), (section, row)
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")


@pytest.mark.parametrize(
    ("section", "proc_type", "minutes", "expected"),
    [
        ("J038", "dialysis_acute", 210, "140007710"),
        ("J038", "hemodialysis", 180, "140057810"),
        ("J038", "hemodialysis", 240, "140057910"),
        ("J038", "hemodialysis", 299, "140057910"),
        ("J038", "hemodialysis", 300, "140058010"),
        ("J024", "oxygen_therapy", 0, "140005610"),
        ("J063", "urinary_catheter", 7, "140013810"),
        ("K0004", "wound_care", 15, "150001010"),
        ("J122", "short_arm_splint", 15, "140041850"),
        ("J122", "other_cast", 15, ""),
        ("J038", "unknown", 240, ""),
        ("D898", "unknown", 10, ""),
    ],
)
def test_resolver(section: str, proc_type: str, minutes: int, expected: str) -> None:
    assert jp_receipt_code("JP", section, proc_type, minutes) == expected


def test_a_jp_procedure_carries_the_receipt_code_and_the_master_name() -> None:
    try:
        res = _build_procedure(_proc("J063", "urinary_catheter", 7, "51702"), "pt", 0, "JP")
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")
    coding = res["code"]["coding"]
    assert [(c["system"], c["code"]) for c in coding] == [(_MEDICAL, "140013810")]
    assert coding[0]["display"] == ssk_name("140013810")  # the master's name, read from the installed file
    assert res["code"]["text"] == coding[0]["display"]


def test_a_section_without_a_row_keeps_the_section_number() -> None:
    res = _build_procedure(_proc("K898", "Cesarean delivery", 60, "59510"), "pt", 0, "JP")
    assert [(c["system"], c["code"]) for c in res["code"]["coding"]] == [(_K, "K898")]


def test_us_is_unchanged() -> None:
    proc = {**_proc("J063", "urinary_catheter", 7, "51702"), "procedure_code": "51702"}
    res = _build_procedure(proc, "pt", 0, "US")
    assert _MEDICAL not in [c["system"] for c in res["code"]["coding"]]
    assert [c["code"] for c in res["code"]["coding"]][0] == "51702"


def test_a_snomed_only_jp_procedure_gets_the_receipt_code_and_us_keeps_snomed() -> None:
    sct = "http://snomed.info/sct"
    resource = {
        "resourceType": "Procedure",
        "code": {"coding": [{"system": sct, "code": "57485005", "display": "Oxygen therapy"}], "text": "酸素投与"},
    }
    us = {"resourceType": "Procedure", "code": dict(resource["code"])}
    try:
        apply_country_snomed_policy(resource, "JP")
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")
    assert [(c["system"], c["code"]) for c in resource["code"]["coding"]] == [(_MEDICAL, "140005610")]
    assert resource["code"]["coding"][0]["display"] == ssk_name("140005610")
    assert resource["code"]["text"] == "酸素投与"
    apply_country_snomed_policy(us, "US")
    assert us["code"]["coding"][0]["system"] == sct


def test_the_snomed_replacement_does_not_double_the_slice_system() -> None:
    sct = "http://snomed.info/sct"
    resource = {
        "resourceType": "Procedure",
        "code": {
            "coding": [
                {"system": _MEDICAL, "code": "150001010"},
                {"system": sct, "code": "225358003", "display": "Wound care"},
            ],
            "text": "創傷処理",
        },
    }
    try:
        apply_country_snomed_policy(resource, "JP")
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")
    assert [(c["system"], c["code"]) for c in resource["code"]["coding"]] == [(_MEDICAL, "150001010")]
