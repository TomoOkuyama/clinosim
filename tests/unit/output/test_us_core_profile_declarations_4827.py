"""Every US resource that meets a US Core 9.0.0 profile declares it (Issue #4827).

The registry is ``clinosim/codes/data/fhir-profiles-us-core.yaml``: single
profiles (``profiles``), category / code dispatch (``dispatch``), builder-declared
variants (``variants``), Condition categories, and the documented
``exclusions``. The profile was declared only after the HL7 validator 7.0.9
(``-ig hl7.fhir.us.core#9.0.0``) reported no error on a sample of each group.
"""

from __future__ import annotations

import pytest

from clinosim.codes import data_table
from clinosim.modules.output.fhir_r4.post_process import _apply_us_core_profile

_US = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-"

# Resource types that have a profile in the hl7.fhir.us.core#9.0.0 package
# (`StructureDefinition-us-core-*.json`, `type`), minus the Extensions.
_US_CORE_RESOURCE_TYPES = {
    "AllergyIntolerance",
    "CarePlan",
    "CareTeam",
    "Condition",
    "Coverage",
    "Device",
    "DiagnosticReport",
    "DocumentReference",
    "Encounter",
    "FamilyMemberHistory",
    "Goal",
    "Immunization",
    "Location",
    "Medication",
    "MedicationDispense",
    "MedicationRequest",
    "Observation",
    "Organization",
    "Patient",
    "Practitioner",
    "PractitionerRole",
    "Procedure",
    "Provenance",
    "QuestionnaireResponse",
    "RelatedPerson",
    "ServiceRequest",
    "Specimen",
}


def _concept(system: str, code: str) -> dict:
    return {"coding": [{"system": system, "code": code}]}


def _profiles(resource: dict) -> list[str]:
    _apply_us_core_profile(resource)
    return resource.get("meta", {}).get("profile", [])


def test_every_us_core_resource_type_is_declared_or_excluded_with_a_reason() -> None:
    table = data_table("fhir-profiles-us-core")
    declared = set(table["profiles"]) | set(table["dispatch"]) | {"Condition"}
    declared |= {key.split("/")[0] for key in table["variants"]}
    excluded = table["exclusions"]
    for resource_type in sorted(_US_CORE_RESOURCE_TYPES):
        assert resource_type in declared or resource_type in excluded, (
            f"{resource_type} has a US Core 9.0.0 profile: declare it or list it under `exclusions` with the reason"
        )
    for resource_type, reason in excluded.items():
        assert resource_type in _US_CORE_RESOURCE_TYPES, f"exclusions: {resource_type} has no US Core profile"
        assert str(reason).strip(), f"exclusions: {resource_type} has no reason"
    # Device is partly declared (the implantable variant): the exclusion is for the rest.
    assert not (set(table["profiles"]) & set(excluded)) and not (set(table["dispatch"]) & set(excluded))


@pytest.mark.parametrize(
    "resource_type",
    ["CareTeam", "FamilyMemberHistory", "PractitionerRole", "ServiceRequest", "Specimen"],
)
def test_single_profile_types_declare_their_profile(resource_type: str) -> None:
    assert _profiles({"resourceType": resource_type}) == [_US + resource_type.lower()]


@pytest.mark.parametrize(
    ("resource_type", "category", "code", "profile"),
    [
        ("Observation", "laboratory", "2160-0", "observation-lab"),
        ("Observation", "social-history", "72166-2", "smokingstatus"),
        ("Observation", "social-history", "11341-5", "observation-occupation"),
        ("Observation", "social-history", "11331-6", "simple-observation"),
        ("Observation", "procedure", "69990-0", "simple-observation"),
        ("Observation", "survey", "9269-2", "observation-screening-assessment"),
        ("Observation", "survey", "9108-2", "simple-observation"),
        ("Observation", "survey", "304251008", "simple-observation"),
        ("DiagnosticReport", "LAB", "2160-0", "diagnosticreport-lab"),
        ("DiagnosticReport", "RAD", "30746-2", "diagnosticreport-note"),
        ("DiagnosticReport", "386053000", "x", "diagnosticreport-note"),
        ("DocumentReference", "clinical-note", "11506-3", "documentreference"),
    ],
)
def test_dispatch_by_category_and_code(resource_type: str, category: str, code: str, profile: str) -> None:
    resource = {
        "resourceType": resource_type,
        "category": [_concept("http://example.org/cs", category)],
        "code": _concept("http://example.org/cs", code),
    }
    assert _profiles(resource) == [_US + profile]


def test_a_microbiology_report_stating_lab_and_mb_is_a_lab_report() -> None:
    category = {"coding": [{"code": "LAB"}, {"code": "MB"}]}
    assert _profiles({"resourceType": "DiagnosticReport", "category": [category]}) == [_US + "diagnosticreport-lab"]


@pytest.mark.parametrize(
    "resource",
    [
        {"resourceType": "Observation", "category": [_concept("s", "exam")]},
        {"resourceType": "Observation"},
        {"resourceType": "DiagnosticReport", "category": [_concept("s", "CP")]},
        {"resourceType": "DocumentReference", "category": [_concept("s", "other")]},
        {"resourceType": "Device"},
        {"resourceType": "Composition"},
    ],
)
def test_no_rule_holds_declares_nothing(resource: dict) -> None:
    assert _profiles(resource) == []


def test_a_builders_own_us_core_variant_is_kept() -> None:
    own = _US + "observation-pregnancystatus"
    resource = {
        "resourceType": "Observation",
        "meta": {"profile": [own]},
        "category": [_concept("s", "social-history")],
        "code": _concept("s", "82810-3"),
    }
    assert _profiles(resource) == [own]
    document = {
        "resourceType": "DocumentReference",
        "meta": {"profile": [_US + "adi-documentreference"]},
        "category": [_concept("s", "clinical-note")],
    }
    assert _profiles(document) == [_US + "adi-documentreference"]


def test_applying_twice_declares_once() -> None:
    resource = {"resourceType": "Observation", "category": [_concept("s", "laboratory")]}
    _apply_us_core_profile(resource)
    _apply_us_core_profile(resource)
    assert resource["meta"]["profile"] == [_US + "observation-lab"]
