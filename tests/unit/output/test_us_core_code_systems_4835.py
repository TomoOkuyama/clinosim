"""Issue #4835: US output uses code systems and value-set codes US Core 9.0.0 accepts.

CPT codings carry no ``display`` (its text is licensed) and the procedure name
is clinosim's own wording in ``code.text``; an operating-room Location, a
PractitionerRole and a DocumentReference format are coded in the systems the
US Core value sets use; a 24-hour fluid volume is a rate.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml

from clinosim.codes import code_system, get_system_uri, withholds_coding_display
from clinosim.modules.output.fhir_r4.demographics.practitioner import _build_practitioner_role
from clinosim.modules.output.fhir_r4.documents.documents import _build_dref_from_clinical_doc
from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle
from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
from clinosim.modules.staff.engine import generate_roster

pytestmark = pytest.mark.unit

_CONFIG = Path(__file__).resolve().parents[3] / "clinosim" / "config"


def _proc(code: str, proc_type: str = "Echocardiography") -> dict[str, Any]:
    return {
        "procedure_id": "p1",
        "patient_id": "pt1",
        "encounter_id": "enc1",
        "procedure_type": proc_type,
        "procedure_code": code,
        "procedure_code_us": code,
        "start_datetime": "2026-06-15T09:00:00",
        "end_datetime": "2026-06-15T09:15:00",
    }


def test_the_cpt_registry_withholds_the_coding_display() -> None:
    assert withholds_coding_display("cpt") is True
    assert withholds_coding_display(get_system_uri("cpt")) is True
    assert withholds_coding_display("loinc") is False
    assert withholds_coding_display("snomed-ct") is False


@pytest.mark.parametrize("code", ["93306", "45378", "77067", "92920", "51702"])
def test_a_us_cpt_coding_has_no_display_and_the_name_is_in_text(code: str) -> None:
    res = _build_procedure(_proc(code), "pt1", 0, "US")
    cpt = [c for c in res["code"]["coding"] if c["system"] == get_system_uri("cpt")]
    assert [c["code"] for c in cpt] == [code]
    assert "display" not in cpt[0]
    assert res["code"]["text"]


def test_cpt_labels_are_not_the_ama_descriptors() -> None:
    """Descriptors are written as 'noun, qualifier; sub-qualifier'; clinosim's own names carry no ';'."""
    cpt = code_system("cpt")
    assert cpt is not None
    assert len(cpt.codes) >= 90
    for code, entry in cpt.codes.items():
        assert ";" not in entry["en"], code
        assert entry["ja"], code


def _locations(country: str) -> dict[str, dict]:
    cfg = {
        "available_departments": ["general_surgery"],
        "wards": {},
        "ward_capacity": {},
        "resource_capacity": {"operating_rooms": 1},
    }
    return {
        e["resource"]["id"]: e["resource"]
        for e in _build_facility_bundle(cfg, country)["entry"]
        if e["resource"]["resourceType"] == "Location"
    }


def test_us_operating_room_location_has_a_coded_type():
    """us-core-location requires Location.type.coding (min 1)."""
    [typ] = _locations("US")["loc-or-1"]["type"]
    [coding] = typ["coding"]
    assert coding["system"] == get_system_uri("cdc-hsloc")
    assert (coding["code"], coding["display"]) == ("1096-7", "Operating Room/Suite")


def test_jp_operating_room_location_stays_text_only() -> None:
    [typ] = _locations("JP")["loc-or-1"]["type"]
    assert "coding" not in typ and typ["text"]


def _roles(country: str) -> list[tuple[dict, dict]]:
    cfg = yaml.safe_load((_CONFIG / "hospital_small.yaml").read_text(encoding="utf-8"))
    roster = {
        m.staff_id: dataclasses.asdict(m)
        for m in generate_roster("small", country, np.random.default_rng(1), cfg).members
    }
    return [(s, _build_practitioner_role(sid, roster, country)) for sid, s in roster.items()]


_FUNCTION = {"physician": "309343006", "nurse": "106292003", "pharmacist": "46255001"}


def test_us_practitioner_role_adds_the_snomed_care_team_function() -> None:
    seen = set()
    for staff, res in _roles("US"):
        want = _FUNCTION.get(staff["role"])
        if want is None:
            continue
        codings = res["code"][0]["coding"]
        assert (get_system_uri("snomed-ct"), want) in {(c["system"], c["code"]) for c in codings}, staff["role"]
        assert any(c["system"] == get_system_uri("hl7-practitioner-role") for c in codings)
        seen.add(staff["role"])
    assert seen == set(_FUNCTION)


def test_jp_practitioner_role_has_no_added_snomed_function() -> None:
    for staff, res in _roles("JP"):
        if staff["role"] in _FUNCTION:
            assert [c["system"] for c in res["code"][0]["coding"]] == [get_system_uri("hl7-practitioner-role")]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_document_format_uses_the_ihe_format_code_system(country: str) -> None:
    doc = {
        "document_id": "doc-enc-1-11506-3",
        "loinc_code": "11506-3",
        "task_type": "progress_note",
        "encounter_id": "enc-1",
        "language": "",
        "content_type": "text/plain",
        "author_practitioner_id": "dr-1",
        "period_start": "2026-06-15T09:00:00",
        "period_end": "2026-06-15T09:00:00",
        "authored_datetime": "2026-06-15T09:00:00",
    }
    res = _build_dref_from_clinical_doc(doc, {"text": "A note."}, patient_id="pt-1", country=country)
    assert res is not None
    fmt = res["content"][0]["format"]
    assert fmt["system"] == "http://ihe.net/fhir/ihe.formatcode.fhir/CodeSystem/formatcode"
    assert fmt["code"] == "urn:ihe:iti:xds:2017:mimeTypeSufficient"
    assert fmt["display"] == "mimeType Sufficient"


def test_a_24_hour_fluid_volume_is_a_rate() -> None:
    ctx = SimpleNamespace(
        record={
            "nursing_risk_assessments": [],
            "adl_assessments": [],
            "intake_output_records": [
                {
                    "date": "2026-05-01",
                    "intake_iv_ml": 1000,
                    "intake_oral_ml": 500,
                    "intake_other_ml": 0,
                    "output_urine_ml": 1200,
                    "output_drain_ml": 50,
                    "output_other_ml": 0,
                }
            ],
            "encounters": [{"encounter_id": "ENC-1", "encounter_type": "inpatient", "primary_nurse_id": "N1"}],
        },
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"patient_id": "P1"},
        patient_id="P1",
        primary_enc_id="ENC-1",
    )
    by_loinc = {o["code"]["coding"][0]["code"]: o["valueQuantity"] for o in _bb_nursing_observations(ctx)}
    for loinc in ("9108-2", "9192-6", "9262-7"):
        assert by_loinc[loinc]["code"] == "mL/(24.h)", loinc
        assert by_loinc[loinc]["unit"] == "mL/24h", loinc
