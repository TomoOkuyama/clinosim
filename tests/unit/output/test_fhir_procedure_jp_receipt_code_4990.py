"""The remaining JP procedures that have a line in the medical practice master carry its 9-digit code (Issue #4990)."""

from __future__ import annotations

import pytest

from clinosim.codes import display, get_system_uri
from clinosim.codes.fetched import FetchedContentMissingError
from clinosim.locale.procedure_receipt import jp_receipt_code, load_receipt_code_rows
from clinosim.modules.output.fhir_r4.post_process.snomed_policy import apply_country_snomed_policy
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
from tests.owner_names import ssk_name

pytestmark = pytest.mark.unit

_MEDICAL = get_system_uri("jp-procedure-medical")


def _proc(code_jp: str, proc_type: str, minutes: int, code_us: str) -> dict:
    return {
        "procedure_id": "proc-4990",
        "patient_id": "pt",
        "encounter_id": "enc",
        "procedure_type": proc_type,
        "procedure_code": code_jp,
        "procedure_code_us": code_us,
        "procedure_code_jp": code_jp,
        "start_datetime": "2026-06-15T09:00:00",
        "duration_minutes": minutes,
    }


@pytest.mark.parametrize(
    ("section", "proc_type", "minutes", "expected"),
    [
        ("D208", "ecg_12lead", 10, "160068410"),
        ("D215", "echocardiography", 30, "160072510"),
        ("D215", "unknown", 30, ""),
        ("D225", "arterial_line", 15, "160074010"),
        ("D225", "arterial_line", 60, "160074010"),
        ("D225", "arterial_line", 61, "160074210"),
        ("D302", "bronchoscopy", 25, "160092810"),
        ("D403", "lumbar_puncture", 25, "160096610"),
        ("G003-2", "bladder_instillation", 10, ""),
        ("K546", "coronary_pci", 60, "150374910"),
        ("K597", "pacemaker_implant", 75, "150140210"),
        ("K920", "blood_transfusion", 120, "150224910"),
        ("K636", "exploratory laparotomy", 60, "150160010"),
        ("", "Abdominal ultrasound", 20, "160072210"),
        ("", "abdominal ultrasound", 20, "160072210"),
        ("", "Esophagogastroduodenoscopy", 20, "160093810"),
        # Sections the master splits by something that is not recorded stay without a row.
        ("K898", "delivery", 60, ""),
        ("K909", "pregnancy_termination", 90, ""),
        ("M001", "radiation_therapy", 30, ""),
        ("K002", "wound_debridement", 30, ""),
        ("", "CT of chest", 15, ""),
        ("", "Colonoscopy", 30, ""),
        ("", "CPAP therapy", 480, ""),
        ("", "iv_line", 5, ""),
    ],
)
def test_resolver(section: str, proc_type: str, minutes: int, expected: str) -> None:
    assert jp_receipt_code("JP", section, proc_type, minutes) == expected


def test_a_section_row_wins_over_the_type_row() -> None:
    assert jp_receipt_code("JP", "J063", "Abdominal ultrasound", 7) == "140013810"


def test_every_table_code_is_in_the_master_with_a_japanese_name() -> None:
    try:
        for key, rows in load_receipt_code_rows("JP").items():
            for row in rows:
                assert display("jp-procedure-medical", row.code, "ja"), (key, row.code)
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")


def test_an_examination_with_only_a_cpt_code_carries_the_receipt_code() -> None:
    try:
        res = _build_procedure(_proc("", "Abdominal ultrasound", 20, "76700"), "pt", 0, "JP")
        apply_country_snomed_policy(res, "JP")
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")
    coding = res["code"]["coding"]
    assert [(c["system"], c["code"]) for c in coding] == [(_MEDICAL, "160072210")]
    assert coding[0]["display"] == ssk_name("160072210")  # the master's name, read from the installed file
    assert res["code"]["text"]


def test_an_examination_without_a_line_stays_text_only() -> None:
    res = _build_procedure(_proc("", "CPAP therapy", 480, "94660"), "pt", 0, "JP")
    apply_country_snomed_policy(res, "JP")
    assert "coding" not in res["code"]
    assert res["code"]["text"]


def test_a_section_procedure_carries_the_master_name() -> None:
    try:
        res = _build_procedure(_proc("D208", "ecg_12lead", 10, "93000"), "pt", 0, "JP")
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")
    coding = res["code"]["coding"]
    assert [(c["system"], c["code"]) for c in coding] == [(_MEDICAL, "160068410")]
    assert coding[0]["display"] == ssk_name("160068410")


def test_us_is_unchanged() -> None:
    for code_jp, proc_type, code_us in (("D208", "ecg_12lead", "93000"), ("", "Abdominal ultrasound", "76700")):
        proc = {**_proc(code_jp, proc_type, 10, code_us), "procedure_code": code_us}
        res = _build_procedure(proc, "pt", 0, "US")
        assert _MEDICAL not in [c["system"] for c in res["code"]["coding"]]
        assert res["code"]["coding"][0]["code"] == code_us
