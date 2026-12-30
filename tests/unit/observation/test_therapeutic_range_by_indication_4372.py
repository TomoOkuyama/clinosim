"""The therapeutic INR range is chosen by the indication the patient is
anticoagulated for (Issue #4372).

The Japanese guidelines give warfarin different targets by indication: the
venous thromboembolism guideline 1.5-2.5 for every age, the atrial fibrillation
guideline 2.0-3.0 under 70 and 1.6-2.6 from 70. A result is judged against the
row of the indication known for the stay (its protocol) or, outside such a
stay, for the patient (the chronic condition the drug is taken for); the
simulator's flag and the FHIR reference range read the same row, and every
protocol that states an INR target states the range of its indication's row.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.locale.loader import load_reference_ranges
from clinosim.modules.observation.engine import (
    anticoagulation_indication,
    determine_flag,
    load_anticoagulation_indications,
    record_anticoagulation_indication,
    therapeutic_range,
)
from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_DISEASE_DIR = _ROOT / "clinosim" / "modules" / "disease" / "reference_data"
_ENCOUNTER_DIR = _ROOT / "clinosim" / "modules" / "encounter" / "reference_data"
_WARFARIN = ["warfarin"]
_VTE = "venous_thromboembolism"
_AF = "atrial_fibrillation"


def _range(country: str, age: int, indication: str | None) -> tuple[float, float]:
    rng = therapeutic_range("PT_INR", country, medications=_WARFARIN, age=age, indication=indication)
    assert rng is not None
    return rng[0], rng[1]


@pytest.mark.parametrize("age", [45, 60, 69, 70, 75, 90])
def test_jp_venous_thromboembolism_is_judged_against_1_5_to_2_5_at_every_age(age: int) -> None:
    assert _range("JP", age, _VTE) == (1.5, 2.5)


@pytest.mark.parametrize(("age", "expected"), [(60, (2.0, 3.0)), (69, (2.0, 3.0)), (70, (1.6, 2.6)), (75, (1.6, 2.6))])
def test_jp_atrial_fibrillation_and_an_unknown_indication_keep_the_age_rows(age: int, expected: tuple) -> None:
    assert _range("JP", age, _AF) == expected
    assert _range("JP", age, None) == expected


@pytest.mark.parametrize("indication", [_VTE, _AF, None])
def test_us_warfarin_range_is_2_to_3_for_every_indication(indication: str | None) -> None:
    assert _range("US", 60, indication) == (2.0, 3.0)
    assert _range("US", 75, indication) == (2.0, 3.0)


def test_the_flag_follows_the_indication_row() -> None:
    # 2.7 at 60: inside the atrial fibrillation range, above the VTE range.
    assert determine_flag("PT_INR", 2.7, sex="F", country="JP", medications=_WARFARIN, age=60, indication=_VTE) == "H"
    assert determine_flag("PT_INR", 2.7, sex="F", country="JP", medications=_WARFARIN, age=60, indication=_AF) is None
    # 1.7 at 60: below the atrial fibrillation range, inside the VTE range.
    assert determine_flag("PT_INR", 1.7, sex="F", country="JP", medications=_WARFARIN, age=60, indication=_VTE) is None
    assert determine_flag("PT_INR", 1.7, sex="F", country="JP", medications=_WARFARIN, age=60) == "L"


def test_no_indication_row_without_warfarin() -> None:
    assert therapeutic_range("PT_INR", "JP", medications=[], age=60, indication=_VTE) is None


# --- where the indication comes from -------------------------------------------


@pytest.mark.parametrize(
    ("disease", "expected"),
    [
        ("pulmonary_embolism", _VTE),
        ("deep_vein_thrombosis", _VTE),
        ("cerebral_infarction", _AF),
        ("atrial_fibrillation_rvr", _AF),
        ("pneumonia", None),
    ],
)
def test_the_stays_protocol_names_the_indication(disease: str, expected: str | None) -> None:
    assert anticoagulation_indication([disease]) == expected


def test_the_chronic_condition_names_it_outside_such_a_stay() -> None:
    assert anticoagulation_indication(chronic_conditions=[ChronicCondition(code="I26.99")]) == _VTE
    assert anticoagulation_indication(chronic_conditions=[{"code": "I82.4"}]) == _VTE
    assert anticoagulation_indication(chronic_conditions=["I48.91"]) == _AF
    assert anticoagulation_indication(chronic_conditions=["I63.9"]) == _AF
    assert anticoagulation_indication(chronic_conditions=["E11.9", "I10"]) is None
    assert anticoagulation_indication() is None


def test_the_stays_protocol_wins_over_a_chronic_condition() -> None:
    assert anticoagulation_indication(["pulmonary_embolism"], ["I48.91"]) == _VTE
    assert anticoagulation_indication(["cerebral_infarction"], ["I26.99"]) == _AF
    # A stay whose protocol is no indication falls back to the patient's condition.
    assert anticoagulation_indication(["pneumonia"], ["I26.99"]) == _VTE


def test_atrial_fibrillation_wins_among_chronic_conditions() -> None:
    # The first listed indication wins: atrial fibrillation, whose rows are the
    # rows that applied before indications existed.
    assert anticoagulation_indication(chronic_conditions=["I26.99", "I48.91"]) == _AF


def test_a_record_reads_its_admission_disease_then_the_patients_conditions() -> None:
    record = {
        "condition_event": {"ground_truth_diseases": ["pulmonary_embolism", "pneumonia"]},
        "patient": {"chronic_conditions": [{"code": "I48.91"}]},
    }
    assert record_anticoagulation_indication(record) == _VTE
    # An outpatient record names an ICD-10 code, not a protocol: the condition decides.
    outpatient = {
        "condition_event": {"ground_truth_diseases": ["I48"]},
        "patient": {"chronic_conditions": [{"code": "I26.99"}]},
    }
    assert record_anticoagulation_indication(outpatient) == _VTE
    assert record_anticoagulation_indication({}) is None


# --- table and protocol guards -----------------------------------------------


def test_every_indication_disease_is_a_disease_protocol_and_no_encounter_condition() -> None:
    # A record's first ground-truth disease is a protocol id only for an
    # inpatient stay; an encounter condition of the same name would let an ED
    # visit's record pick the stay rule the simulator did not apply.
    for indication in load_anticoagulation_indications():
        for disease in indication["diseases"]:
            assert (_DISEASE_DIR / f"{disease}.yaml").exists(), disease
            assert not (_ENCOUNTER_DIR / f"{disease}.yaml").exists(), disease


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_therapeutic_row_indication_is_a_known_indication(country: str) -> None:
    known = {i["id"] for i in load_anticoagulation_indications()}
    for rows in (load_reference_ranges(country).get("therapeutic_ranges") or {}).values():
        for row in rows:
            if "indication" in row:
                assert row["indication"] in known, row


_TARGET_EN = re.compile(r"INR (\d\.\d)-(\d\.\d)(?: \((\d\.\d)-(\d\.\d) if age >= (\d+)\))?")
_COUNTRY_KEYS = {"japan": "JP", "us": "US"}


def _warfarin_instructions(node: Any, country: str | None = None) -> list[tuple[str, dict]]:
    found: list[tuple[str, dict]] = []
    if isinstance(node, dict):
        if node.get("drug_id") == "warfarin" and isinstance(node.get("instruction"), dict) and country:
            found.append((country, node["instruction"]))
        for key, value in node.items():
            found.extend(_warfarin_instructions(value, _COUNTRY_KEYS.get(str(key), country)))
    elif isinstance(node, list):
        for value in node:
            found.extend(_warfarin_instructions(value, country))
    return found


def _stated_targets() -> list[tuple[str, str, dict]]:
    out = []
    for path in sorted(_DISEASE_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for country, instruction in _warfarin_instructions(data):
            if "INR" in str(instruction.get("en", "")):
                out.append((path.stem, country, instruction))
    return out


def test_the_guard_finds_the_protocols_that_state_a_target() -> None:
    stated = {(disease, country) for disease, country, _ in _stated_targets()}
    assert {
        ("pulmonary_embolism", "JP"),
        ("deep_vein_thrombosis", "JP"),
        ("deep_vein_thrombosis", "US"),
        ("cerebral_infarction", "JP"),
        ("cerebral_infarction", "US"),
    } <= stated


@pytest.mark.parametrize(("disease", "country", "instruction"), _stated_targets())
def test_every_protocol_target_is_the_row_of_its_indication(disease: str, country: str, instruction: dict) -> None:
    indication = anticoagulation_indication([disease])
    assert indication is not None, f"{disease} states an INR target but names no indication"
    match = _TARGET_EN.search(instruction["en"])
    assert match, instruction
    low, high, old_low, old_high, age_cut = match.groups()
    young, old = (float(low), float(high)), (float(low), float(high))
    if age_cut:
        old = (float(old_low), float(old_high))
        assert _range(country, int(age_cut) - 1, indication) == young
        assert _range(country, int(age_cut), indication) == old
    for age in (40, 69, 70, 90):
        expected = old if age_cut and age >= int(age_cut) else young
        assert _range(country, age, indication) == expected, (disease, country, age)
    # The Japanese text states the same numbers.
    for value in {low, high, old_low, old_high} - {None}:
        assert value in instruction.get("ja", ""), (disease, instruction)


# --- the FHIR reference range reads the same row ------------------------------


def _ctx(country: str, disease: str, chronic: list[str], age: int) -> BundleContext:
    patient = {
        "patient_id": "POP-4372",
        "age": age,
        "current_medications": [{"drug_name": "Warfarin"}],
        "chronic_conditions": [{"code": c} for c in chronic],
    }
    order = {
        "order_type": "lab",
        "order_id": "ORD-ENC-4372-L00",
        "order_code": "PT_INR",
        "display_name": "PT_INR",
        "encounter_id": "ENC-4372",
        "ordered_datetime": "2025-11-25T08:00:00",
        "result": {
            "lab_name": "PT_INR",
            "value": 2.7,
            "unit": "",
            "flag": "",
            "result_datetime": "2025-11-25T09:00:00",
        },
    }
    return BundleContext(
        record={
            "patient": patient,
            "orders": [order],
            "condition_event": {"ground_truth_diseases": [disease]},
        },
        country=country,
        roster_map={},
        hospital_config={},
        patient_data=patient,
        patient_id="POP-4372",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="ENC-4372",
        patient_sex="F",
    )


def _therapeutic(obs: dict) -> dict:
    (rng,) = [r for r in obs["referenceRange"] if r.get("type", {}).get("coding", [{}])[0].get("code") == "therapeutic"]
    return rng


@pytest.mark.parametrize(
    ("disease", "chronic", "low", "high", "interpretation"),
    [
        ("pulmonary_embolism", ["I48.91"], 1.5, 2.5, "H"),
        ("pneumonia", ["I26.99"], 1.5, 2.5, "H"),
        ("pneumonia", ["I48.91"], 2.0, 3.0, "N"),
        ("pneumonia", [], 2.0, 3.0, "N"),
    ],
)
def test_jp_fhir_range_and_interpretation_follow_the_indication(
    disease: str, chronic: list[str], low: float, high: float, interpretation: str
) -> None:
    (obs,) = _bb_labs(_ctx("JP", disease, chronic, 60))
    rng = _therapeutic(obs)
    assert (rng["low"]["value"], rng["high"]["value"]) == (low, high)
    assert obs["interpretation"][0]["coding"][0]["code"] == interpretation


# --- the outpatient atrial fibrillation note states the judged range ----------


def _af_note(locale: str, age: int, inr: float, chronic: tuple[str, ...] = ("I48.91",)) -> str:
    from datetime import date, datetime
    from types import SimpleNamespace

    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
    from clinosim.types.document import DocumentType, NarrativeContext
    from clinosim.types.patient import HomeMedication, PatientProfile

    patient = PatientProfile(patient_id="pt-4372")
    patient.chronic_conditions = [ChronicCondition(code=c) for c in chronic]
    patient.current_medications = [HomeMedication(drug_name="Warfarin", route="PO")]
    patient.age = age
    patient.sex = "F"
    patient.date_of_birth = date(2026 - age, 1, 1)
    ctx = NarrativeContext(
        patient=patient,
        encounter=SimpleNamespace(encounter_id="enc-4372", admission_datetime=datetime(2026, 8, 1, 10)),
        encounter_type=None,
        disease_protocol=None,
        encounter_protocol=None,
        clinical_course_archetype="uncomplicated_improvement",
        severity="moderate",
        day_index=0,
        los_days=1,
        vitals=[],
        lab_results=[SimpleNamespace(lab_name="PT-INR", value=inr, unit="")],
        medications=[],
        diagnoses=[],
        procedures=[],
        allergies=[],
        document_type=DocumentType.OUTPATIENT_SOAP,
        target_lang="ja" if locale == "jp" else "en",
        locale=locale,
    )
    return TemplateNarrativeGenerator()._compose_chronic_assessment_integrated(ctx)


def test_jp_af_note_aged_75_states_1_6_to_2_6_and_judges_by_it() -> None:
    text = _af_note("jp", 75, 2.8)
    assert "目標 1.6-2.6" in text and "2.0-3.0" not in text
    assert determine_flag("PT_INR", 2.8, sex="F", country="JP", medications=_WARFARIN, age=75) == "H"
    assert "PT-INR 2.8 — 目標 1.6-2.6 — " in text


def test_jp_af_note_under_70_and_us_note_state_2_to_3() -> None:
    assert "目標 2.0-3.0" in _af_note("jp", 60, 2.4)
    assert "target 2.0-3.0" in _af_note("us", 75, 2.4)


def test_the_note_judges_control_against_the_stated_range() -> None:
    from clinosim.locale.i18n import t

    assert t("control_status.inr_therapeutic", "ja") in _af_note("jp", 75, 2.2)
    assert t("control_status.inr_supratherapeutic", "ja") in _af_note("jp", 75, 2.8)
    assert t("control_status.inr_subtherapeutic", "ja") in _af_note("jp", 60, 1.8)
