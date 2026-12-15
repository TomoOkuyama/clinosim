"""US vital-sign Observations conform to US Core 9.0.0 (Issue #4825)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.codes import display
from clinosim.codes.snomed import snomed_for
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.labs.anthropometrics import (
    LOINC_HEAD_CIRCUMFERENCE,
    _bb_anthropometrics,
)
from clinosim.modules.output.fhir_r4.labs.observations import _build_vital_observations
from clinosim.modules.output.fhir_r4.lib.profile_meta import vital_sign_profile_meta

pytestmark = pytest.mark.unit

_US = "http://hl7.org/fhir/us/core/StructureDefinition/"
_VS = {
    "timestamp": "2026-02-03T10:00:00",
    "heart_rate": 80,
    "respiratory_rate": 16,
    "systolic_bp": 120,
    "diastolic_bp": 75,
    "spo2": 97,
    "temperature_celsius": 36.8,
    "consciousness_level": "A",
    "pain_score": 2,
    "measured_by": "RN-1",
}


def _build(country: str, **extra: object) -> list[dict]:
    entries = _build_vital_observations({**_VS, **extra}, "P1", 0, country, "ENC-1")
    return [e["resource"] for e in entries]


def _by_code(observations: list[dict]) -> dict[str, dict]:
    return {o["code"]["coding"][0]["code"]: o for o in observations}


def _codes(obs: dict) -> list[str]:
    return [c["code"] for c in obs["code"]["coding"]]


def test_us_spo2_carries_both_loinc_codes() -> None:
    spo2 = _by_code(_build("US"))["2708-6"]
    assert _codes(spo2) == ["2708-6", "59408-5"]
    assert spo2["code"]["coding"][1]["display"] == display("loinc", "59408-5", "en")


def test_jp_spo2_is_unchanged() -> None:
    assert _codes(_by_code(_build("JP"))["2708-6"]) == ["2708-6"]


def test_us_spo2_carries_the_oxygen_flow_component() -> None:
    spo2 = _by_code(_build("US", on_supplemental_oxygen=True, oxygen_flow_rate_lpm=2.0))["2708-6"]
    (flow,) = spo2["component"]
    assert flow["code"]["coding"][0]["code"] == "3151-8"
    assert flow["valueQuantity"]["value"] == 2.0
    assert flow["valueQuantity"]["code"] == "L/min"


def test_us_spo2_without_flow_has_no_component() -> None:
    assert "component" not in _by_code(_build("US"))["2708-6"]
    on_o2 = _by_code(_build("US", on_supplemental_oxygen=True, oxygen_flow_rate_lpm=None))["2708-6"]
    assert "component" not in on_o2


def test_jp_spo2_has_no_flow_component() -> None:
    spo2 = _by_code(_build("JP", on_supplemental_oxygen=True, oxygen_flow_rate_lpm=2.0))["2708-6"]
    assert "component" not in spo2


@pytest.mark.parametrize(
    ("loinc", "profile"),
    [
        ("8867-4", "us-core-heart-rate"),
        ("9279-1", "us-core-respiratory-rate"),
        ("8310-5", "us-core-body-temperature"),
        ("2708-6", "us-core-pulse-oximetry"),
        ("85354-9", "us-core-blood-pressure"),
        ("39156-5", "us-core-bmi"),
        ("8302-2", "us-core-body-height"),
        ("29463-7", "us-core-body-weight"),
        ("9843-4", "us-core-head-circumference"),
        ("72514-3", "us-core-vital-signs"),
        ("80288-4", "us-core-vital-signs"),
        ("3151-8", "us-core-vital-signs"),
    ],
)
def test_us_profile_by_vital_sign(loinc: str, profile: str) -> None:
    assert vital_sign_profile_meta(loinc, "US") == {"meta": {"profile": [_US + profile]}}


def test_every_us_vital_sign_observation_declares_a_us_core_profile() -> None:
    observations = _build("US", on_supplemental_oxygen=True, oxygen_flow_rate_lpm=2.0)
    assert len(observations) >= 8
    for obs in observations:
        assert any(p.startswith(_US) for p in obs["meta"]["profile"]), obs["code"]


def test_jp_vital_sign_profiles_are_jp_core_only() -> None:
    for obs in _build("JP"):
        assert all("us/core" not in p for p in obs["meta"]["profile"])


@pytest.mark.needs_snomed
def test_consciousness_displays_are_the_current_snomed_terms() -> None:
    expected = {
        "A": ("248234008", "Mentally alert"),
        "V": ("300202002", "Responds to voice"),
        "P": ("450847001", "Responds to pain"),
        "U": ("422768004", "Unresponsive"),
    }
    for level, (code, shown) in expected.items():
        assert snomed_for("consciousness_level", level) == code
        obs = _by_code(_build("US", consciousness_level=level))["80288-4"]
        coding = obs["valueCodeableConcept"]["coding"][0]
        assert (coding["code"], coding["display"]) == (code, shown)


def test_head_circumference_is_loinc_9843_4() -> None:
    assert LOINC_HEAD_CIRCUMFERENCE == "9843-4"


def _ctx(country: str) -> SimpleNamespace:
    return SimpleNamespace(
        record={
            "encounters": [
                {
                    "encounter_id": "ENC-1",
                    "admission_datetime": "2026-02-03T09:30:00",
                    "discharge_datetime": "2026-02-03T11:00:00",
                    "attending_physician_id": "DR-1",
                },
                {
                    "encounter_id": "ENC-2",
                    "admission_datetime": "2026-03-03T09:30:00",
                    "attending_physician_id": "DR-2",
                },
            ],
            "vital_signs": [{**_VS, "timestamp": "2026-02-03T10:00:00"}],
        },
        patient_data={"patient_id": "P1", "date_of_birth": "1980-01-01", "sex": "M", "age": 46},
        patient_id="P1",
        country=country,
        primary_enc_id="ENC-1",
    )


@pytest.mark.parametrize("country", ["US", "JP"])
def test_anthropometrics_carry_a_performer(country: str) -> None:
    observations = _bb_anthropometrics(_ctx(country))
    by_enc: dict[str, set[str]] = {}
    for obs in observations:
        (performer,) = obs["performer"]
        by_enc.setdefault(obs["encounter"]["reference"], set()).add(performer["reference"])
    # the nurse who took the encounter's vital signs; else the attending physician
    assert by_enc[encounter_ref("ENC-1")["reference"]] == {"Practitioner/RN-1"}
    assert by_enc[encounter_ref("ENC-2")["reference"]] == {"Practitioner/DR-2"}
