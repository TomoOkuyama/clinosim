"""Unit tests for the catch-all ``coded-element`` kind, the ``unit`` kind and the
medication and reason-code lines of the used-codes catalog (Issue #5128)."""

from __future__ import annotations

from clinosim.modules.output.fhir_r4.lib.used_codes import FIXED_VALUE_SET_ELEMENTS, UsedCodesCatalog

SNOMED = "http://snomed.info/sct"
RX = "http://www.nlm.nih.gov/research/umls/rxnorm"
ICD = "http://hl7.org/fhir/sid/icd-10-cm"
UCUM = "http://unitsofmeasure.org"
SUBJ = {"reference": "Patient/p1"}


def _lines(cat: UsedCodesCatalog, kind: str) -> dict[tuple, dict]:
    return {(x["resource"], x["element"], x["system"], x["code"]): x for x in cat.lines() if x["kind"] == kind}


def _cc(system: str, code: str, display: str = "") -> dict:
    return {"coding": [{"system": system, "code": code, "display": display}]}


def test_coded_element_lists_codings_no_specific_kind_covers() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "Condition",
            "subject": SUBJ,
            "code": _cc(ICD, "I10"),
            "severity": _cc(SNOMED, "255604002", "Mild"),
            "stage": [{"summary": _cc(SNOMED, "786005", "Stage 1")}],
            "bodySite": [_cc(SNOMED, "76752008")],
        }
    )
    got = _lines(cat, "coded-element")
    assert set(got) == {
        ("Condition", "Condition.severity", SNOMED, "255604002"),
        ("Condition", "Condition.stage.summary", SNOMED, "786005"),
        ("Condition", "Condition.bodySite", SNOMED, "76752008"),
    }
    assert got[("Condition", "Condition.severity", SNOMED, "255604002")]["display"] == "Mild"
    assert got[("Condition", "Condition.severity", SNOMED, "255604002")]["count"] == 1
    # Condition.code stays on its specific kind and is not repeated.
    assert ("Condition", "code", ICD, "I10") in _lines(cat, "diagnosis")


def test_a_new_coded_element_appears_without_a_code_change() -> None:
    cat = UsedCodesCatalog()
    cat.observe({"resourceType": "Goal", "subject": SUBJ, "futureElement": _cc("urn:x", "A")})
    assert ("Goal", "Goal.futureElement", "urn:x", "A") in _lines(cat, "coded-element")


def test_extension_codings_use_the_last_url_segment_in_brackets() -> None:
    cat = UsedCodesCatalog()
    race = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-race"
    cat.observe(
        {
            "resourceType": "Patient",
            "id": "p1",
            "extension": [
                {
                    "url": race,
                    "extension": [
                        {
                            "url": "ombCategory",
                            "valueCoding": {"system": "urn:oid:1", "code": "2106-3", "display": "White"},
                        },
                        {"url": "text", "valueString": "White"},
                    ],
                },
                {
                    "url": "http://hl7.org/fhir/us/core/StructureDefinition/us-core-individual-sex",
                    "valueCoding": {"system": SNOMED, "code": "248152002"},
                },
            ],
        }
    )
    got = _lines(cat, "coded-element")
    assert (
        "Patient",
        "Patient.extension[us-core-race].extension[ombCategory].valueCoding",
        "urn:oid:1",
        "2106-3",
    ) in got
    assert ("Patient", "Patient.extension[us-core-individual-sex].valueCoding", SNOMED, "248152002") in got
    # The Patient resource counts its own patient.
    assert (
        got[("Patient", "Patient.extension[us-core-individual-sex].valueCoding", SNOMED, "248152002")]["patients"] == 1
    )


def test_fixed_value_set_elements_are_left_out_in_one_place() -> None:
    assert {"status", "clinicalStatus", "verificationStatus", "intent", "priority", "use", "gender"} == set(
        FIXED_VALUE_SET_ELEMENTS
    )
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "Condition",
            "subject": SUBJ,
            "clinicalStatus": _cc("http://terminology.hl7.org/CodeSystem/condition-clinical", "active"),
            "verificationStatus": _cc("http://terminology.hl7.org/CodeSystem/condition-ver-status", "confirmed"),
        }
    )
    cat.observe(
        {
            "resourceType": "ServiceRequest",
            "subject": SUBJ,
            "priority": _cc("urn:p", "routine"),
            "category": [_cc("urn:c", "x")],
        }
    )
    assert set(_lines(cat, "coded-element")) == {("ServiceRequest", "ServiceRequest.category", "urn:c", "x")}


def test_plain_codes_and_text_only_concepts_are_not_codings() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "DocumentReference",
            "subject": SUBJ,
            "relatesTo": [{"code": "appends", "target": {"reference": "DocumentReference/x"}}],
            "securityLabel": [{"text": "only text"}],
        }
    )
    assert not _lines(cat, "coded-element")


def test_a_coding_is_counted_once_per_resource_and_per_patient() -> None:
    cat = UsedCodesCatalog()
    for i, pid in enumerate(["p1", "p1", "p2"]):
        cat.observe(
            {
                "resourceType": "Procedure",
                "id": str(i),
                "subject": {"reference": f"Patient/{pid}"},
                "category": _cc(SNOMED, "387713003"),
                "outcome": {
                    "coding": [{"system": SNOMED, "code": "385669000"}, {"system": SNOMED, "code": "385669000"}]
                },
            }
        )
    got = _lines(cat, "coded-element")
    category = got[("Procedure", "Procedure.category", SNOMED, "387713003")]
    assert (category["count"], category["patients"]) == (3, 2)
    assert got[("Procedure", "Procedure.outcome", SNOMED, "385669000")]["count"] == 3


def test_unit_lines_per_element_with_the_unit_text() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "Observation",
            "subject": SUBJ,
            "code": _cc("http://loinc.org", "1920-8"),
            "valueQuantity": {"value": 3, "unit": "U/L", "system": UCUM, "code": "U/L"},
            "referenceRange": [
                {
                    "low": {"value": 1, "system": UCUM, "code": "U/L"},
                    "high": {"value": 9, "system": UCUM, "code": "U/L"},
                }
            ],
        }
    )
    cat.observe(
        {
            "resourceType": "MedicationDispense",
            "subject": SUBJ,
            "daysSupply": {"value": 30, "unit": "d", "system": UCUM, "code": "d"},
            "quantity": {"value": 5, "unit": "no code"},
        }
    )
    got = _lines(cat, "unit")
    assert set(got) == {
        ("Observation", "Observation.valueQuantity", UCUM, "U/L"),
        ("Observation", "Observation.referenceRange.low", UCUM, "U/L"),
        ("Observation", "Observation.referenceRange.high", UCUM, "U/L"),
        ("MedicationDispense", "MedicationDispense.daysSupply", UCUM, "d"),
    }
    assert got[("MedicationDispense", "MedicationDispense.daysSupply", UCUM, "d")]["display"] == "d"


def _administration(rid: str, route_text: str | None, unit: str) -> dict:
    dosage: dict = {"dose": {"value": 5, "system": UCUM, "unit": unit, "code": unit}}
    if route_text:
        dosage["route"] = {
            "coding": [{"system": SNOMED, "code": "47625008", "display": "Intravenous route"}],
            "text": route_text,
        }
    return {
        "resourceType": "MedicationAdministration",
        "id": rid,
        "subject": SUBJ,
        "medicationCodeableConcept": {"text": "Drug", "coding": [{"system": RX, "code": "40048"}]},
        "dosage": dosage,
        "reasonCode": [_cc(ICD, "C34.90", "Lung")],
    }


def test_medication_administration_and_dispense_give_medication_lines_with_route_and_unit() -> None:
    cat = UsedCodesCatalog()
    cat.observe(_administration("a", "IV", "mg"))
    cat.observe(_administration("b", "IV", "mg"))
    cat.observe(
        {
            "resourceType": "MedicationDispense",
            "id": "d",
            "subject": SUBJ,
            "medicationCodeableConcept": {
                "coding": [{"system": RX, "code": "312941"}, {"system": RX, "code": "36437"}]
            },
            "dosageInstruction": [
                {
                    "route": {"coding": [{"system": SNOMED, "code": "26643006"}], "text": "PO"},
                    "doseAndRate": [{"doseQuantity": {"value": 50, "system": UCUM, "code": "mg"}}],
                }
            ],
        }
    )
    meds = {(x["resource"], x["element"], x["code"], x["route"]): x for x in cat.lines() if x["kind"] == "medication"}
    ma = meds[("MedicationAdministration", "medicationCodeableConcept", "40048", "IV")]
    assert ma["count"] == 2
    assert ma["dose_units"] == ["mg"]
    assert ma["route_coding"] == [{"system": SNOMED, "code": "47625008", "display": "Intravenous route"}]
    md = meds[("MedicationDispense", "medicationCodeableConcept", "312941", "PO")]
    assert md["dose_units"] == ["mg"]
    assert md["co_coded"] == [{"system": RX, "code": "36437"}]
    # The route of an administration is still listed as a route, and the drug is not a coded-element.
    assert ("MedicationAdministration", "dosage.route", SNOMED, "47625008") in {
        (x["resource"], x["element"], x["system"], x["code"]) for x in cat.lines() if x["kind"] == "route"
    }
    assert not [x for x in _lines(cat, "coded-element") if "medicationCodeableConcept" in x[1]]


def test_reason_codes_of_encounter_procedure_and_administration_are_diagnoses() -> None:
    cat = UsedCodesCatalog()
    cat.observe({"resourceType": "Encounter", "id": "e", "subject": SUBJ, "reasonCode": [_cc(ICD, "I10")]})
    cat.observe({"resourceType": "Encounter", "id": "e2", "subject": SUBJ, "reasonCode": [_cc(ICD, "I10")]})
    cat.observe(
        {
            "resourceType": "Procedure",
            "id": "p",
            "subject": SUBJ,
            "reasonCode": [_cc(ICD, "I10"), {"text": "free text"}],
        }
    )
    cat.observe(_administration("m", None, "mg"))
    diagnoses = _lines(cat, "diagnosis")
    assert diagnoses[("Encounter", "reasonCode", ICD, "I10")]["count"] == 2
    assert ("Procedure", "reasonCode", ICD, "I10") in diagnoses
    assert ("MedicationAdministration", "reasonCode", ICD, "C34.90") in diagnoses
    # Other reason codes (an immunization's) have no specific kind and fall to the catch-all.
    cat.observe({"resourceType": "Immunization", "subject": SUBJ, "reasonCode": [_cc(SNOMED, "1")]})
    assert ("Immunization", "Immunization.reasonCode", SNOMED, "1") in _lines(cat, "coded-element")
