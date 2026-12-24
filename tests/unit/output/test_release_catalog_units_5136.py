"""The release catalog lists the unit of every Quantity the export writes (Issue #5136)."""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog
from clinosim.modules.output.fhir_r4.release_catalog_units import providers


@pytest.fixture(scope="module")
def unit_lines() -> set[tuple[str, str, str]]:
    """``(resource, element, UCUM code)`` of the lines the unit providers add."""
    catalog = UsedCodesCatalog(release=True)

    def emit(resource: dict) -> None:
        catalog.observe(resource)
        catalog.end_bundle()

    for provider in providers():
        provider(emit, "US", "en")
    return {(x["resource"], x["element"], x["code"]) for x in catalog.lines() if x["kind"] == "unit"}


@pytest.mark.parametrize(
    ("resource", "element", "code"),
    [
        ("Observation", "Observation.valueQuantity", "Cel"),
        ("Observation", "Observation.valueQuantity", "mg/dL"),
        ("Observation", "Observation.valueQuantity", "{events}/h"),
        ("Observation", "Observation.referenceRange.high", "/min"),
        ("Observation", "Observation.component.valueQuantity", "mm[Hg]"),
        ("Observation", "Observation.valueRange.low", "{score}"),
        ("MedicationRequest", "MedicationRequest.dosageInstruction.doseAndRate.rateQuantity", "mL/h"),
        ("MedicationAdministration", "MedicationAdministration.dosage.dose", "ug"),
        ("MedicationDispense", "MedicationDispense.quantity", "mg"),
        ("MedicationDispense", "MedicationDispense.daysSupply", "d"),
        ("Encounter", "Encounter.length", "min"),
        ("Immunization", "Immunization.doseQuantity", "mL"),
        ("Goal", "Goal.target.detailQuantity", "mm[Hg]"),
        ("Coverage", "Coverage.costToBeneficiary.valueQuantity", "%"),
    ],
)
def test_unit_is_listed_at_its_element(unit_lines, resource: str, element: str, code: str) -> None:
    assert (resource, element, code) in unit_lines
