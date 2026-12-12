"""US FHIR export: every resource a US Core 9.0.0 profile covers declares it (Issue #4827)."""

from __future__ import annotations

import json
import os
from collections import Counter

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.fhir_r4 import convert_cif_to_fhir
from clinosim.simulator import run_beta
from clinosim.types.config import SimulatorConfig

pytestmark = pytest.mark.integration

_US_CORE = "http://hl7.org/fhir/us/core/StructureDefinition/"

# Resource types whose every resource declares a US Core profile. Device declares it
# on the implantable ones only (fhir-profiles-us-core.yaml `exclusions`); Medication
# is not emitted.
_ALWAYS_DECLARED = {
    "AllergyIntolerance",
    "CarePlan",
    "CareTeam",
    "Condition",
    "Coverage",
    "DiagnosticReport",
    "DocumentReference",
    "Encounter",
    "FamilyMemberHistory",
    "Goal",
    "Immunization",
    "Location",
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


@pytest.fixture(scope="module")
def us_resources(tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    config = SimulatorConfig(catchment_population=400, time_range=("2026-01-01", "2026-06-30"), random_seed=42)
    root = tmp_path_factory.mktemp("us_core_declarations")
    cif_dir = str(root / "cif")
    write_cif(run_beta(config), cif_dir)
    fhir_dir = str(root / "fhir")
    convert_cif_to_fhir(cif_dir, fhir_dir, country="US")
    out: list[dict] = []
    for name in sorted(os.listdir(fhir_dir)):
        if name.endswith(".ndjson"):
            with open(os.path.join(fhir_dir, name), encoding="utf-8") as f:
                out.extend(json.loads(line) for line in f if line.strip())
    return out


def test_every_resource_with_a_us_core_profile_declares_one(us_resources: list[dict]) -> None:
    undeclared = Counter(
        r["resourceType"]
        for r in us_resources
        if r["resourceType"] in _ALWAYS_DECLARED
        and not any(p.startswith(_US_CORE) for p in r.get("meta", {}).get("profile", []))
    )
    assert not undeclared, f"US Core resources without a US Core meta.profile: {dict(undeclared)}"


def test_the_types_checked_are_present_in_the_cohort(us_resources: list[dict]) -> None:
    present = {r["resourceType"] for r in us_resources}
    assert {"Observation", "DiagnosticReport", "ServiceRequest", "Specimen", "CareTeam", "PractitionerRole"} <= present
