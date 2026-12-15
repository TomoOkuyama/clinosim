"""The US Core patient demographic elements (individual sex, gender identity, sexual orientation,
tribal affiliation, interpreter needed, middle name, email): structure, shares and determinism."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri
from clinosim.locale.loader import load_us_core_demographics
from clinosim.modules.output.fhir_r4.demographics.patient import _build_patient
from clinosim.modules.output.fhir_r4.demographics.sexual_orientation import _bb_sexual_orientation
from clinosim.modules.output.fhir_r4.demographics.us_core_demographics import (
    email_address,
    gender_identity_answer,
    interpreter_language,
    middle_name,
    sexual_orientation_answer,
    tribal_affiliation_extension,
)

pytestmark = pytest.mark.unit

_EXT = "http://hl7.org/fhir/us/core/StructureDefinition/"


def _us_record(n: int, *, age: int = 40, sex: str = "F", race: str = "white", given: str = "Anna") -> dict:
    return {
        "patient_id": f"POP-{n:06d}",
        "sex": sex,
        "age": age,
        "race": race,
        "ethnicity": "not_hispanic",
        "date_of_birth": "1985-05-01",
        "preferred_language": "en-US",
        "name": {"family_name": "Smith", "given_name": given},
    }


def _ext(resource: dict, name: str) -> dict | None:
    return next((e for e in resource.get("extension", []) if e["url"] == _EXT + name), None)


def _share(values: list[bool]) -> float:
    return sum(values) / len(values)


def test_same_patient_same_answers() -> None:
    p = _us_record(17)
    assert _build_patient(p, "US") == _build_patient(dict(p), "US")


@pytest.mark.needs_snomed
def test_individual_sex_is_stated_from_the_recorded_sex() -> None:
    female = _ext(_build_patient(_us_record(1, sex="F"), "US"), "us-core-individual-sex")
    male = _ext(_build_patient(_us_record(1, sex="M"), "US"), "us-core-individual-sex")
    assert female["valueCoding"] == {"system": "http://snomed.info/sct", "code": "248152002", "display": "Female"}
    assert male["valueCoding"]["code"] == "248153007"


def test_interpreter_needed_is_always_present_and_agrees_with_the_preferred_language() -> None:
    needed = 0
    for n in range(1500):
        p = _us_record(n)
        r = _build_patient(p, "US")
        coding = _ext(r, "us-core-interpreter-needed")["valueCoding"]
        language = r["communication"][0]["language"]["coding"][0]["code"]
        if interpreter_language(p, "US"):
            needed += 1
            assert coding["code"] == "373066001"
            assert language == interpreter_language(p, "US") != "en-US"
        else:
            assert coding["code"] == "373067005"
            assert language == "en-US"
    assert 0.03 < needed / 1500 < 0.08


def test_interpreter_share_follows_the_age_bands() -> None:
    cfg = load_us_core_demographics("US")["language"]["interpreter_needed_share_by_age"]
    for age, band in ((10, cfg[0]), (40, cfg[1]), (80, cfg[2])):
        share = _share([bool(interpreter_language(_us_record(n, age=age), "US")) for n in range(6000)])
        assert abs(share - band["share"]) < 0.012


def test_sexual_orientation_and_gender_identity_shares() -> None:
    so_cfg = load_us_core_demographics("US")["sexual_orientation"]
    answers = [sexual_orientation_answer(_us_record(n, age=22), "US") for n in range(8000)]
    recorded = [a for a in answers if a]
    assert abs(len(recorded) / 8000 - so_cfg["recorded_share"]) < 0.02
    assert abs(recorded.count("declined") / len(recorded) - so_cfg["declined_share"]) < 0.02
    answered = [a for a in recorded if a != "declined"]
    non_straight = 1 - answered.count("heterosexual") / len(answered)
    assert abs(non_straight - 0.227) < 0.03
    gi = [gender_identity_answer(_us_record(n, age=40, sex="M"), "US") for n in range(8000)]
    assert abs(sum(1 for a in gi if a) / 8000 - 0.37) < 0.02
    assert {a for a in gi if a} <= {"male", "declined", "transgender_to_female", "nonbinary"}


def test_children_have_no_sexual_orientation_or_gender_identity() -> None:
    for n in range(300):
        r = _build_patient(_us_record(n, age=12), "US")
        assert _ext(r, "us-core-genderIdentity") is None
        assert sexual_orientation_answer(_us_record(n, age=12), "US") == ""


def test_tribal_affiliation_only_for_american_indian_patients() -> None:
    assert all(tribal_affiliation_extension(_us_record(n, race="white"), "US") is None for n in range(300))
    exts = [tribal_affiliation_extension(_us_record(n, race="native_american"), "US") for n in range(600)]
    given = [e for e in exts if e]
    assert abs(len(given) / 600 - 0.70) < 0.08
    for e in given:
        assert e["url"] == _EXT + "us-core-tribal-affiliation"
        sub = {s["url"]: s for s in e["extension"]}
        coding = sub["tribalAffiliation"]["valueCodeableConcept"]["coding"][0]
        assert coding["system"] == "http://terminology.hl7.org/CodeSystem/v3-TribalEntityUS"
        assert coding["display"]
        assert isinstance(sub["isEnrolled"]["valueBoolean"], bool)


def test_middle_name_is_a_second_given_name_and_differs_from_the_first() -> None:
    names = [_build_patient(_us_record(n), "US")["name"][0] for n in range(1000)]
    with_middle = [x for x in names if len(x["given"]) == 2]
    assert abs(len(with_middle) / 1000 - 0.70) < 0.05
    assert all(x["given"][0] == "Anna" != x["given"][1] for x in with_middle)
    assert middle_name({**_us_record(1), "name": {"family_name": "Smith"}}, "US") == ""


def test_email_uses_a_reserved_domain_and_is_not_given_to_young_children() -> None:
    emails = [email_address(_us_record(n), "US") for n in range(1000)]
    on_file = [e for e in emails if e]
    assert abs(len(on_file) / 1000 - 0.957) < 0.03
    assert all(e.endswith(("@example.com", "@example.org", "@example.net")) for e in on_file)
    assert all(e.startswith("anna.smith") for e in on_file)
    assert all(email_address(_us_record(n, age=8), "US") == "" for n in range(200))
    telecom = [
        t for n in range(200) for t in _build_patient(_us_record(n), "US").get("telecom", []) if t["system"] == "email"
    ]
    assert telecom and all(t["use"] == "home" for t in telecom)


def test_japan_patient_has_none_of_the_new_elements() -> None:
    r = _build_patient({**_us_record(5), "preferred_language": "ja-JP"}, "JP")
    assert not [e for e in r.get("extension", []) if e["url"].startswith(_EXT)]
    assert all(len(n.get("given", [])) <= 1 for n in r["name"])
    assert not [t for t in r.get("telecom", []) if t["system"] == "email"]


def _ctx(patient: dict, country: str = "US") -> SimpleNamespace:
    return SimpleNamespace(
        patient_data=patient,
        country=country,
        patient_id=patient["patient_id"],
        record={"encounters": [{"admission_datetime": "2026-02-01T09:00:00", "attending_physician_id": "dr1"}]},
    )


@pytest.mark.needs_snomed
def test_sexual_orientation_observation_structure() -> None:
    observations = [o for n in range(400) for o in _bb_sexual_orientation(_ctx(_us_record(n, age=30)))]
    assert 60 < len(observations) < 130
    for o in observations:
        assert o["meta"]["profile"] == [_EXT + "us-core-observation-sexual-orientation"]
        assert o["code"]["coding"][0]["code"] == "76690-7"
        assert o["category"][0]["coding"][0]["code"] == "social-history"
        coding = o["valueCodeableConcept"]["coding"][0]
        assert coding["display"]
        assert coding["system"] in {
            "http://snomed.info/sct",
            get_system_uri("hl7-v3-nullflavor"),
            get_system_uri("hl7-data-absent-reason"),
        }
        assert o["effectiveDateTime"].startswith("2026-02-01")
        assert o["subject"]["reference"].startswith("Patient/pt-")


def test_no_sexual_orientation_observation_for_japan_or_children() -> None:
    assert all(not _bb_sexual_orientation(_ctx(_us_record(n, age=30), "JP")) for n in range(100))
    assert all(not _bb_sexual_orientation(_ctx(_us_record(n, age=10))) for n in range(100))


@pytest.mark.needs_snomed
def test_every_code_in_the_data_file_has_an_english_display() -> None:
    cfg = load_us_core_demographics("US")
    entries = [
        *cfg["individual_sex"]["codes"].values(),
        *cfg["sexual_orientation"]["codes"].values(),
        *cfg["gender_identity"]["codes"].values(),
        *cfg["language"]["interpreter_codes"].values(),
    ]
    for e in entries:
        assert registry_display(e["system"], e["code"], "en"), e
    for e in cfg["tribal_affiliation"]["entities"]:
        assert registry_display("hl7-v3-tribalentityus", e["code"], "en"), e
    for tag in cfg["language"]["home_language_weights"]:
        assert registry_display("bcp-47-language", tag, "en"), tag
