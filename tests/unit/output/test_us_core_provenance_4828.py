"""US Core Provenance: who authored a record, when, for which organization (Issue #4828).

Checks the Provenance pass of the FHIR export on small synthetic bundles: the
shape US Core 9.0.0 (``us-core-provenance``) requires, the author and time
derivation, the batching and the stable ids.
"""

from __future__ import annotations

import copy

import pytest

from clinosim.modules.output.fhir_r4.provenance import build_provenance_resources

PROVENANCE_PROFILE_URL = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-provenance"

pytestmark = pytest.mark.unit

_ROSTER = {
    "DR-IM-001": {"staff_id": "DR-IM-001", "name": "A Doc", "role": "physician", "department": "internal_medicine"},
    "NS-IM-001": {"staff_id": "NS-IM-001", "name": "A Nurse", "role": "nurse", "department": "internal_medicine"},
    "TECH-LAB-001": {
        "staff_id": "TECH-LAB-001",
        "name": "A Tech",
        "role": "lab_technician",
        "department": "laboratory",
    },
}


def _entry(resource: dict) -> dict:
    return {"resource": resource}


def _enc(enc_id: str = "enc-1", start: str = "2026-03-01T09:00:00Z") -> dict:
    return {
        "resourceType": "Encounter",
        "id": enc_id,
        "participant": [{"individual": {"reference": "Practitioner/DR-IM-001"}}],
        "period": {"start": start, "end": "2026-03-01T10:00:00Z"},
    }


def _mr(rid: str, authored: str = "2026-03-01T09:30:00Z", who: str = "DR-IM-001") -> dict:
    return {
        "resourceType": "MedicationRequest",
        "id": rid,
        "encounter": {"reference": "Encounter/enc-1"},
        "authoredOn": authored,
        "requester": {"reference": f"Practitioner/{who}"},
    }


def _build(resources: list[dict], **kw):
    entries = [_entry(r) for r in resources]
    return build_provenance_resources(
        entries, country="US", roster_map=_ROSTER, snapshot_date=kw.pop("snapshot_date", "2026-06-30"), **kw
    )


def test_medication_request_gets_author_time_role_and_organization():
    [prov] = [p for p in _build([_enc(), _mr("mr-1")]) if p["target"][0]["reference"] == "MedicationRequest/mr-1"]
    assert prov["resourceType"] == "Provenance"
    assert prov["meta"]["profile"] == [PROVENANCE_PROFILE_URL]
    assert prov["target"] == [{"reference": "MedicationRequest/mr-1"}]
    assert prov["recorded"] == "2026-03-01T09:30:00Z"
    author = next(a for a in prov["agent"] if a["type"]["coding"][0]["code"] == "author")
    assert author["type"]["coding"][0]["system"] == "http://terminology.hl7.org/CodeSystem/provenance-participant-type"
    assert author["who"] == {"reference": "Practitioner/DR-IM-001", "display": "A Doc"}
    # provenance-1: onBehalfOf is required when the author is a Practitioner.
    assert author["onBehalfOf"] == {"reference": "Organization/dept-internal-medicine"}
    assert author["role"][0]["coding"][0]["code"] == "doctor"
    transmitter = next(a for a in prov["agent"] if a["type"]["coding"][0]["code"] == "transmitter")
    assert transmitter["who"] == {"reference": "Organization/hospital-main"}


def test_encounter_target_is_covered_through_its_attender():
    provs = _build([_enc()])
    assert [p["target"] for p in provs] == [[{"reference": "Encounter/enc-1"}]]
    assert provs[0]["recorded"] == "2026-03-01T09:00:00Z"


def test_one_authoring_act_is_one_provenance_with_every_target():
    provs = _build([_enc(), _mr("mr-1"), _mr("mr-2")])
    mr = [p for p in provs if p["target"][0]["reference"].startswith("MedicationRequest/")]
    assert len(mr) == 1
    assert [t["reference"] for t in mr[0]["target"]] == ["MedicationRequest/mr-1", "MedicationRequest/mr-2"]


def test_other_author_or_time_is_another_provenance():
    provs = _build([_enc(), _mr("mr-1"), _mr("mr-2", authored="2026-03-01T09:45:00Z"), _mr("mr-3", who="NS-IM-001")])
    assert len([p for p in provs if p["target"][0]["reference"].startswith("MedicationRequest/")]) == 3


def test_id_is_stable_when_another_item_is_added_or_removed():
    base = {p["target"][0]["reference"]: p["id"] for p in _build([_enc(), _mr("mr-1")])}
    more = {
        p["target"][0]["reference"]: p["id"] for p in _build([_enc(), _mr("mr-0", "2026-03-01T09:10:00Z"), _mr("mr-1")])
    }
    assert base["MedicationRequest/mr-1"] == more["MedicationRequest/mr-1"]
    assert all(len(i) <= 64 for i in more.values())


def test_deterministic_and_does_not_mutate_the_entries():
    resources = [_enc(), _mr("mr-1")]
    before = copy.deepcopy(resources)
    assert _build(resources) == _build(resources)
    assert resources == before


def test_recorded_never_precedes_the_event_and_never_follows_the_snapshot():
    # A result issued after the snapshot day falls back to its effective time.
    obs = {
        "resourceType": "Observation",
        "id": "obs-1",
        "encounter": {"reference": "Encounter/enc-1"},
        "performer": [{"reference": "Practitioner/TECH-LAB-001"}],
        "effectiveDateTime": "2026-06-30T08:00:00Z",
        "issued": "2026-07-02T08:00:00Z",
    }
    [prov] = [p for p in _build([_enc(), obs]) if p["target"][0]["reference"] == "Observation/obs-1"]
    assert prov["recorded"] == "2026-06-30T08:00:00Z"
    assert prov["recorded"] <= "2026-06-30T23:59:59Z"


def test_issued_time_is_the_authoring_time_of_a_result():
    obs = {
        "resourceType": "Observation",
        "id": "obs-1",
        "encounter": {"reference": "Encounter/enc-1"},
        "performer": [{"reference": "Practitioner/TECH-LAB-001"}],
        "effectiveDateTime": "2026-03-01T09:10:00Z",
        "issued": "2026-03-01T09:50:00Z",
    }
    [prov] = [p for p in _build([_enc(), obs]) if p["target"][0]["reference"] == "Observation/obs-1"]
    assert prov["recorded"] == "2026-03-01T09:50:00Z"


def test_date_only_time_is_lifted_to_the_encounter_start_of_that_day():
    allergy = {
        "resourceType": "AllergyIntolerance",
        "id": "al-1",
        "encounter": {"reference": "Encounter/enc-1"},
        "recorder": {"reference": "Practitioner/DR-IM-001"},
        "recordedDate": "2026-03-01",
    }
    [prov] = [p for p in _build([_enc(), allergy]) if p["target"][0]["reference"] == "AllergyIntolerance/al-1"]
    assert prov["recorded"] == "2026-03-01T09:00:00Z"


def test_resource_without_a_known_author_has_no_provenance():
    obs = {"resourceType": "Observation", "id": "obs-1", "effectiveDateTime": "2026-03-01T09:10:00Z"}
    unknown = _mr("mr-9", who="DR-GONE-999")
    provs = _build([obs, unknown])
    assert provs == []


def test_patient_is_authored_by_the_organization_at_first_contact():
    patient = {"resourceType": "Patient", "id": "pt-1"}
    [prov] = _build([patient], first_contact="2026-02-10T08:15:00")
    assert prov["target"] == [{"reference": "Patient/pt-1"}]
    assert prov["recorded"] == "2026-02-10T08:15:00Z"
    [author] = [a for a in prov["agent"] if a["type"]["coding"][0]["code"] == "author"]
    assert author["who"] == {"reference": "Organization/hospital-main"}
    assert "onBehalfOf" not in author


def test_every_agent_reference_is_a_practitioner_or_the_organization():
    provs = _build([_enc(), _mr("mr-1")])
    for prov in provs:
        for agent in prov["agent"]:
            assert agent["who"]["reference"].split("/")[0] in {"Practitioner", "Organization"}


def _bundle_record() -> dict:
    return {
        "patient": {
            "patient_id": "POP-000002",
            "sex": "F",
            "date_of_birth": "1970-01-01",
            "name": {"family_name": "S", "given_name": "J"},
        },
        "clinical_diagnosis": {
            "admission_diagnosis_code": "I21.4",
            "admission_diagnosis_system": "icd-10-cm",
            "discharge_diagnosis_code": "I21.4",
        },
        "encounters": [
            {
                "encounter_id": "ENC-101",
                "encounter_type": "inpatient",
                "admission_datetime": "2026-01-15T09:00:00",
                "discharge_datetime": "2026-01-20T10:00:00",
                "attending_physician_id": "DR-IM-001",
            }
        ],
        "orders": [
            {
                "order_type": "medication",
                "display_name": "aspirin 100 MG oral tablet",
                "medication_code": "1191",
                "medication_system": "rxnorm",
                "ordered_datetime": "2026-01-15T10:00:00",
                "start_datetime": "2026-01-15T10:00:00",
                "encounter_id": "ENC-101",
                "ordered_by": "DR-IM-001",
            }
        ],
    }


def test_us_bundle_has_resolving_provenance_and_jp_bundle_has_none():
    from clinosim.modules.output.fhir_r4 import _build_bundle

    us = _build_bundle(_bundle_record(), "US", roster_map=_ROSTER, snapshot_date="2026-06-30")
    resources = [e["resource"] for e in us["entry"]]
    provenance = [r for r in resources if r["resourceType"] == "Provenance"]
    assert provenance
    present = {f"{r['resourceType']}/{r['id']}" for r in resources}
    for prov in provenance:
        assert all(t["reference"] in present for t in prov["target"])
        assert prov["recorded"] <= "2026-06-30T23:59:59Z"
    jp = _build_bundle(_bundle_record(), "JP", roster_map=_ROSTER, snapshot_date="2026-06-30")
    assert not [e for e in jp["entry"] if e["resource"]["resourceType"] == "Provenance"]
