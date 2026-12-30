"""Issue #5348: the departments and the community pharmacies have a telephone number and an address."""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle
from clinosim.modules.output.fhir_r4.medications.dispense import pharmacy_contacts, pharmacy_organizations

pytestmark = pytest.mark.unit

_CONFIG = {
    "available_departments": ["internal_medicine", "surgery"],
    "wards": {"internal_medicine": ["4E"]},
    "resource_capacity": {"inpatient_beds": 50},
}


def _organizations(country: str) -> dict[str, dict]:
    bundle = _build_facility_bundle(_CONFIG, country)
    return {
        e["resource"]["id"]: e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Organization"
    }


@pytest.mark.parametrize("country", ["us", "jp"])
def test_every_department_carries_the_hospital_contact(country: str) -> None:
    orgs = _organizations(country)
    hospital = orgs["hospital-main"]
    departments = [o for key, o in orgs.items() if key.startswith("dept-")]
    assert departments and hospital["telecom"] and hospital["address"]
    for dept in departments:
        assert dept["telecom"] == hospital["telecom"]
        assert dept["address"] == hospital["address"]
    # a copy, not the hospital's own list
    assert departments[0]["address"] is not hospital["address"]


def test_every_pharmacy_has_an_invented_contact() -> None:
    orgs = _organizations("us")
    contacts = pharmacy_contacts()
    for pharmacy_id, _ in pharmacy_organizations():
        org = orgs[pharmacy_id]
        phone = org["telecom"][0]["value"]
        # 555-0100 to 555-0199 is not assigned to subscribers
        assert phone.split("-")[1] == "555" and 100 <= int(phone.split("-")[2]) <= 199
        address = org["address"][0]
        assert address["line"] == [contacts[pharmacy_id]["address_line"]] and "Synthetic" in address["line"][0]
        assert address["city"] and address["state"] and address["postalCode"]
    assert len({orgs[p]["telecom"][0]["value"] for p, _ in pharmacy_organizations()}) == len(pharmacy_organizations())
