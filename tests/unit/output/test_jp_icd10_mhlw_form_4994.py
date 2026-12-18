"""Japanese output writes ICD-10 codes as the MHLW ICD-10 (2013) code system lists them (Issue #4994)."""

from __future__ import annotations

import json

import pytest

from clinosim.codes import code_system, display, get_system_uri
from clinosim.codes.fetched import content_dir
from clinosim.codes.medis import medis_disease_keyno
from clinosim.locale.icd10_form import icd10_emit_code, mhlw_icd10_code
from clinosim.modules.output.fhir_r4.lib.common import build_diagnosis_codeable_concept, dual_slot_concept

pytestmark = pytest.mark.unit

_MHLW = "icd-10-mhlw"


def test_the_decimal_point_is_dropped() -> None:
    assert mhlw_icd10_code("I50.9") == "I509"
    assert mhlw_icd10_code("I10") == "I10"
    assert mhlw_icd10_code("") == ""


@pytest.mark.parametrize(
    ("who", "mhlw"),
    [("E11.2", "E112†"), ("M51.1", "M511†"), ("F00", "F00*"), ("J91", "J91*")],
)
def test_dagger_and_asterisk_codes_keep_their_mark(who: str, mhlw: str) -> None:
    assert mhlw_icd10_code(who) == mhlw


def test_injury_codes_are_closed_unless_an_open_wound_is_stated() -> None:
    assert mhlw_icd10_code("S72.0") == "S7200"
    assert mhlw_icd10_code("S72.0", open_wound=False) == "S7200"
    assert mhlw_icd10_code("S72.0", open_wound=True) == "S7201"
    assert mhlw_icd10_code("S06.9", open_wound=True) == "S0691"
    # An injury code the MHLW system does not split is only de-dotted.
    assert mhlw_icd10_code("S01.8") == "S018"


def test_only_the_mhlw_system_is_converted() -> None:
    assert icd10_emit_code(_MHLW, "I50.9") == "I509"
    assert icd10_emit_code("icd-10-cm", "I50.9") == "I50.9"
    assert icd10_emit_code("icd-10", "I50.9") == "I50.9"


def test_the_japanese_display_is_looked_up_with_the_who_code() -> None:
    concept = build_diagnosis_codeable_concept("I50.9", _MHLW, "JP")
    coding = concept["coding"][0]
    assert coding["system"] == get_system_uri(_MHLW)
    assert coding["code"] == "I509"
    assert coding["display"] == display(_MHLW, "I50.9", "ja")
    assert coding["display"]
    dual = dual_slot_concept(_MHLW, "E11.2", "ja")["coding"][0]
    assert dual["code"] == "E112†"
    assert dual["display"] == display(_MHLW, "E11.2", "ja")


def test_us_output_keeps_the_dotted_code() -> None:
    coding = build_diagnosis_codeable_concept("I50.9", "icd-10-cm", "US")["coding"][0]
    assert coding["code"] == "I50.9"


def test_the_medis_crosswalk_reads_the_mhlw_form() -> None:
    assert medis_disease_keyno("E11.9") == medis_disease_keyno("E119")
    assert medis_disease_keyno("I509") == medis_disease_keyno("I50.9")


@pytest.mark.needs_fetched("jpfhir-terminology")
def test_every_icd10_code_resolves_to_a_code_of_the_mhlw_code_system() -> None:
    path = content_dir("jpfhir-terminology") / "CodeSystem-mhlw-codesystem-icd10-2013-jp.json"
    listed: set[str] = set()
    stack = list(json.loads(path.read_text(encoding="utf-8"))["concept"])
    while stack:
        concept = stack.pop()
        listed.add(concept["code"])
        stack.extend(concept.get("concept", []))
    system = code_system("icd-10")
    assert system is not None
    missing = [c for c in system.codes if mhlw_icd10_code(c) not in listed]
    assert missing == []
    # The open code of every split injury exists too.
    open_missing = [c for c in system.codes if mhlw_icd10_code(c, open_wound=True) not in listed]
    assert open_missing == []


def test_the_condition_lab_pairing_matches_a_japanese_code_without_the_point() -> None:
    from clinosim.eval.axes.clinical import _condition_lab_pairings_from_yaml, _condition_matches_pairing

    pairing = next(p for p in _condition_lab_pairings_from_yaml() if "E11.9" in p.icd_prefixes)
    for code in ("E11.9", "E119"):
        assert _condition_matches_pairing({"code": {"coding": [{"code": code}]}}, pairing)
