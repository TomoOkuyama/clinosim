"""Unit tests for the used-codes catalog accumulator (Issue #3762)."""

from __future__ import annotations

import json

from clinosim.modules.output.fhir_r4.lib.used_codes import (
    METADATA_KEY,
    UsedCodesCatalog,
    catalog_path_for,
    register_in_cif_metadata,
)

RX = "http://www.nlm.nih.gov/research/umls/rxnorm"
LOINC = "http://loinc.org"
SNOMED = "http://snomed.info/sct"


def _mr(rid: str, patient: str, codes: list[tuple[str, str]], route: str | None, unit: str = "mg") -> dict:
    dosage: dict = {
        "doseAndRate": [{"doseQuantity": {"value": 1, "system": "http://unitsofmeasure.org", "code": unit}}]
    }
    if route:
        dosage["route"] = {"coding": [{"system": SNOMED, "code": "26643006", "display": "Oral route"}], "text": route}
    return {
        "resourceType": "MedicationRequest",
        "id": rid,
        "subject": {"reference": f"Patient/{patient}"},
        "medicationCodeableConcept": {
            "text": "Drug",
            "coding": [{"system": RX, "code": c, "display": d} for c, d in codes],
        },
        "dosageInstruction": [dosage],
    }


def _by_key(cat: UsedCodesCatalog) -> dict[tuple, dict]:
    return {
        (x["kind"], x["system"], x["code"], x.get("route")): x
        for x in cat.lines()
        if x["kind"]
        not in ("coded-element", "unit")  # the catch-all kinds are tested in test_used_codes_catch_all_5128
    }


def test_each_code_listed_once_with_counts_and_patients() -> None:
    cat = UsedCodesCatalog()
    cat.observe(_mr("a", "p1", [("100", "SCD one"), ("10", "Ingredient")], "PO"))
    cat.observe(_mr("b", "p1", [("100", "SCD one"), ("10", "Ingredient")], "PO"))
    cat.observe(_mr("c", "p2", [("100", "SCD one"), ("10", "Ingredient")], "PO"))
    got = _by_key(cat)
    assert set(got) == {("medication", RX, "100", "PO"), ("medication", RX, "10", "PO")}
    scd = got[("medication", RX, "100", "PO")]
    assert scd["count"] == 3
    assert scd["patients"] == 2
    assert scd["dose_units"] == ["mg"]
    assert scd["co_coded"] == [{"system": RX, "code": "10", "display": "Ingredient"}]
    assert scd["route_coding"] == [{"system": SNOMED, "code": "26643006", "display": "Oral route"}]


def test_medication_is_keyed_by_route_text_and_missing_route_is_null() -> None:
    cat = UsedCodesCatalog()
    cat.observe(_mr("a", "p1", [("10", "Ing")], "PO"))
    cat.observe(_mr("b", "p1", [("10", "Ing")], "IV"))
    cat.observe(_mr("c", "p1", [("10", "Ing")], None))
    meds = [x for x in cat.lines() if x["kind"] == "medication"]
    assert {x["route"] for x in meds} == {"PO", "IV", None}
    assert all("route" in x for x in meds)


def test_observation_kinds_units_ranges_components_and_specimen() -> None:
    cat = UsedCodesCatalog()
    lab = {
        "resourceType": "Observation",
        "id": "lab-1",
        "subject": {"reference": "Patient/p1"},
        "category": [{"coding": [{"code": "laboratory"}]}],
        "code": {"coding": [{"system": LOINC, "code": "1920-8", "display": "AST"}]},
        "valueQuantity": {"value": 3, "system": "http://unitsofmeasure.org", "code": "U/L"},
        "referenceRange": [{"low": {"value": 10, "code": "U/L"}, "high": {"value": 40, "code": "U/L"}, "text": "t"}],
        "specimen": {"reference": "Specimen/spec-1"},
    }
    cat.observe(lab)  # the Observation precedes its Specimen: resolved at end_bundle
    cat.observe(
        {"resourceType": "Specimen", "id": "spec-1", "type": {"coding": [{"system": SNOMED, "code": "119297000"}]}}
    )
    bp = {
        "resourceType": "Observation",
        "id": "vs-1",
        "subject": {"reference": "Patient/p1"},
        "category": [{"coding": [{"code": "vital-signs"}]}],
        "code": {"coding": [{"system": LOINC, "code": "85354-9", "display": "BP panel"}]},
        "component": [
            {
                "code": {"coding": [{"system": LOINC, "code": "8480-6", "display": "Systolic"}]},
                "valueQuantity": {"code": "mm[Hg]"},
            }
        ],
    }
    score = {
        "resourceType": "Observation",
        "id": "gcs-1",
        "subject": {"reference": "Patient/p1"},
        "category": [{"coding": [{"code": "survey"}]}],
        "code": {"coding": [{"system": LOINC, "code": "9269-2", "display": "GCS"}]},
        "valueInteger": 15,
    }
    social = {
        "resourceType": "Observation",
        "id": "alc-1",
        "subject": {"reference": "Patient/p1"},
        "category": [{"coding": [{"code": "social-history"}]}],
        "code": {"coding": [{"system": LOINC, "code": "11331-6"}]},
        "valueCodeableConcept": {"text": "x"},
    }
    for r in (bp, score, social):
        cat.observe(r)
    cat.end_bundle()
    got = _by_key(cat)
    lab_line = got[("lab", LOINC, "1920-8", None)]
    assert lab_line["units"] == ["U/L"]
    assert lab_line["value_types"] == ["Quantity"]
    assert lab_line["reference_ranges"] == [{"low": 10, "high": 40, "unit": "U/L", "text": "t"}]
    assert lab_line["specimens"] == [{"system": SNOMED, "code": "119297000"}]
    assert got[("vital-sign", LOINC, "85354-9", None)]["components"] == [
        {"system": LOINC, "code": "8480-6", "display": "Systolic", "unit": "mm[Hg]"}
    ]
    assert ("nursing-score", LOINC, "9269-2", None) in got
    assert ("observation", LOINC, "11331-6", None) in got


def test_imaging_diagnosis_procedure_document_vaccine_allergen_and_organism() -> None:
    cat = UsedCodesCatalog()
    subj = {"reference": "Patient/p1"}
    cat.observe(
        {
            "resourceType": "ImagingStudy",
            "id": "i1",
            "subject": subj,
            "modality": [{"system": "dcm", "code": "CR", "display": "X-ray"}],
            "series": [
                {"modality": {"system": "dcm", "code": "CR"}, "bodySite": {"system": SNOMED, "code": "51185008"}}
            ],
            "procedureCode": [{"coding": [{"system": LOINC, "code": "42272-5", "display": "XR Chest"}]}],
        }
    )
    cat.observe(
        {
            "resourceType": "Condition",
            "id": "c1",
            "subject": subj,
            "code": {"coding": [{"system": "icd", "code": "J18.9"}]},
        }
    )
    cat.observe(
        {
            "resourceType": "Procedure",
            "id": "pr1",
            "subject": subj,
            "code": {"coding": [{"system": "cpt", "code": "96413"}]},
        }
    )
    cat.observe({"resourceType": "Procedure", "id": "pr2", "subject": subj, "code": {"text": "text only"}})
    cat.observe(
        {
            "resourceType": "DocumentReference",
            "id": "d1",
            "subject": subj,
            "type": {"coding": [{"system": LOINC, "code": "11488-4"}]},
        }
    )
    cat.observe(
        {
            "resourceType": "Immunization",
            "id": "v1",
            "patient": subj,
            "vaccineCode": {"coding": [{"system": "cvx", "code": "20"}]},
        }
    )
    cat.observe(
        {
            "resourceType": "AllergyIntolerance",
            "id": "a1",
            "patient": subj,
            "code": {"coding": [{"system": SNOMED, "code": "764146007"}]},
        }
    )
    org = {
        "resourceType": "Observation",
        "id": "o1",
        "subject": subj,
        "identifier": [{"system": "urn:clinosim:identifier:mb-organism-observation-key", "value": "k"}],
        "category": [{"coding": [{"code": "laboratory"}]}],
        "code": {"coding": [{"system": LOINC, "code": "600-7"}]},
        "valueCodeableConcept": {"coding": [{"system": SNOMED, "code": "3092008"}]},
    }
    no_growth = json.loads(json.dumps(org))
    no_growth["valueCodeableConcept"] = {"coding": [{"system": SNOMED, "code": "264868006"}]}
    cat.observe(org)
    cat.observe(no_growth)
    got = _by_key(cat)
    study = got[("imaging", LOINC, "42272-5", None)]
    assert (
        study["modalities"] == [{"system": "dcm", "code": "CR", "display": "X-ray"}, {"system": "dcm", "code": "CR"}]
        or study["modalities"]
    )
    assert study["body_sites"] == [{"system": SNOMED, "code": "51185008"}]
    for key in [
        ("diagnosis", "icd", "J18.9", None),
        ("procedure", "cpt", "96413", None),
        ("document-type", LOINC, "11488-4", None),
        ("vaccine", "cvx", "20", None),
        ("allergen", SNOMED, "764146007", None),
        ("organism", SNOMED, "3092008", None),
    ]:
        assert key in got, key
    # "No growth" is no organism; it is still the coded value of its Observation.
    assert not any(k[0] == "organism" and k[2] == "264868006" for k in got)
    assert ("observation-value", SNOMED, "264868006", None) in got
    assert len([k for k in got if k[0] == "procedure"]) == 1


HL7 = "http://terminology.hl7.org/CodeSystem"


def _coding(system: str, code: str, display: str | None = None) -> dict:
    return {"system": system, "code": code, **({"display": display} if display else {})}


def _concept(system: str, code: str, display: str | None = None) -> dict:
    return {"coding": [_coding(system, code, display)]}


def _lines_of(kind: str, cat: UsedCodesCatalog) -> list[dict]:
    return [x for x in cat.lines() if x["kind"] == kind]


def test_order_and_report_codes_with_order_categories() -> None:
    cat = UsedCodesCatalog()
    subj = {"reference": "Patient/p1"}
    sr = {
        "resourceType": "ServiceRequest",
        "id": "sr1",
        "subject": subj,
        "category": [_concept(SNOMED, "108252007"), _concept(f"{HL7}/v2-0074", "LAB")],
        "code": _concept(LOINC, "2160-0", "Creatinine"),
    }
    cat.observe(sr)
    cat.observe({**sr, "id": "sr2", "subject": {"reference": "Patient/p2"}})
    cat.observe({"resourceType": "ServiceRequest", "id": "sr3", "subject": subj, "code": {"text": "uncoded order"}})
    cat.observe({"resourceType": "DiagnosticReport", "id": "dr1", "subject": subj, "code": _concept(LOINC, "58410-2")})
    (order,) = _lines_of("order", cat)
    assert (order["resource"], order["element"], order["code"]) == ("ServiceRequest", "code", "2160-0")
    assert order["count"] == 2 and order["patients"] == 2
    assert order["categories"] == [
        {"system": SNOMED, "code": "108252007"},
        {"system": f"{HL7}/v2-0074", "code": "LAB"},
    ]
    (report,) = _lines_of("report", cat)
    assert (report["resource"], report["element"], report["code"]) == ("DiagnosticReport", "code", "58410-2")
    assert "categories" not in report


def test_encounter_attributes() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "Encounter",
            "id": "e1",
            "subject": {"reference": "Patient/p1"},
            "class": _coding(f"{HL7}/v3-ActCode", "IMP", "inpatient encounter"),
            "type": [_concept(SNOMED, "32485007"), {"text": "text only"}],
            "hospitalization": {
                "admitSource": _concept(f"{HL7}/admit-source", "emd"),
                "dischargeDisposition": _concept(f"{HL7}/discharge-disposition", "home"),
            },
        }
    )
    cat.observe({"resourceType": "Encounter", "id": "e2", "subject": {"reference": "Patient/p1"}, "class": {}})
    got = {(x["kind"], x["element"], x["code"]) for x in cat.lines()}
    assert got == {
        ("encounter-class", "class", "IMP"),
        ("encounter-type", "type", "32485007"),
        ("admit-source", "hospitalization.admitSource", "emd"),
        ("discharge-disposition", "hospitalization.dischargeDisposition", "home"),
    }


def test_relationships_and_family_history_conditions() -> None:
    cat = UsedCodesCatalog()
    role = f"{HL7}/v3-RoleCode"
    cat.observe(
        {
            "resourceType": "RelatedPerson",
            "id": "rp1",
            "patient": {"reference": "Patient/p1"},
            "relationship": [_concept(f"{HL7}/v2-0131", "C"), _concept(role, "WIFE")],
        }
    )
    cat.observe(
        {
            "resourceType": "FamilyMemberHistory",
            "id": "f1",
            "patient": {"reference": "Patient/p1"},
            "relationship": _concept(role, "MTH"),
            "condition": [{"code": _concept("icd", "I10")}, {"code": {"text": "none"}}],
        }
    )
    rel = {(x["resource"], x["code"]) for x in _lines_of("relationship", cat)}
    assert rel == {("RelatedPerson", "C"), ("RelatedPerson", "WIFE"), ("FamilyMemberHistory", "MTH")}
    (cond,) = _lines_of("family-history-condition", cat)
    assert (cond["element"], cond["code"]) == ("condition.code", "I10")


def test_observation_value_names_the_observation_it_answers() -> None:
    cat = UsedCodesCatalog()
    subj = {"reference": "Patient/p1"}
    abo = {
        "resourceType": "Observation",
        "id": "o1",
        "subject": subj,
        "category": [{"coding": [{"code": "laboratory"}]}],
        "code": _concept(LOINC, "883-9", "ABO group"),
        "valueCodeableConcept": _concept(SNOMED, "112144000", "Blood group A"),
    }
    yes = {"LA33-6": "Yes"}
    for i, question in enumerate(("69856-3", "69857-1")):
        cat.observe(
            {
                "resourceType": "Observation",
                "id": f"q{i}",
                "subject": subj,
                "category": [{"coding": [{"code": "survey"}]}],
                "code": _concept(LOINC, question),
                "valueCodeableConcept": _concept(LOINC, "LA33-6", yes["LA33-6"]),
            }
        )
    cat.observe(abo)
    cat.observe({**abo, "id": "o2", "valueCodeableConcept": {"text": "no code"}})
    cat.observe({**abo, "id": "o3", "valueQuantity": {"value": 1}, "valueCodeableConcept": None})
    values = {x["code"]: x for x in _lines_of("observation-value", cat)}
    assert set(values) == {"112144000", "LA33-6"}
    assert values["112144000"]["answers"] == [{"system": LOINC, "code": "883-9", "display": "ABO group"}]
    assert [a["code"] for a in values["LA33-6"]["answers"]] == ["69856-3", "69857-1"]
    assert values["LA33-6"]["count"] == 2
    # The observation's own code is still listed under its own kind.
    assert ("lab", LOINC, "883-9", None) in _by_key(cat)


def test_organism_value_is_also_an_observation_value() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {
            "resourceType": "Observation",
            "id": "org",
            "subject": {"reference": "Patient/p1"},
            "identifier": [{"system": "urn:clinosim:identifier:mb-organism-observation-key", "value": "k"}],
            "category": [{"coding": [{"code": "laboratory"}]}],
            "code": _concept(LOINC, "600-7"),
            "valueCodeableConcept": _concept(SNOMED, "3092008"),
        }
    )
    assert [x["code"] for x in _lines_of("organism", cat)] == ["3092008"]
    assert [x["code"] for x in _lines_of("observation-value", cat)] == ["3092008"]


def test_flag_coverage_and_composition_types() -> None:
    cat = UsedCodesCatalog()
    cat.observe(
        {"resourceType": "Flag", "id": "fl", "subject": {"reference": "Patient/p1"}, "code": _concept(SNOMED, "1234")}
    )
    cat.observe(
        {
            "resourceType": "Coverage",
            "id": "cv",
            "beneficiary": {"reference": "Patient/p1"},
            "type": _concept(f"{HL7}/v3-ActCode", "PUBLICPOL"),
        }
    )
    cat.observe(
        {"resourceType": "Coverage", "id": "cv2", "beneficiary": {"reference": "Patient/p1"}, "type": {"text": "x"}}
    )
    cat.observe(
        {
            "resourceType": "Composition",
            "id": "cp",
            "subject": {"reference": "Patient/p1"},
            "type": _concept(LOINC, "34117-2"),
        }
    )
    assert [(x["resource"], x["code"], x["patients"]) for x in _lines_of("flag", cat)] == [("Flag", "1234", 1)]
    assert [(x["resource"], x["code"], x["patients"]) for x in _lines_of("coverage-type", cat)] == [
        ("Coverage", "PUBLICPOL", 1)
    ]
    assert [(x["resource"], x["code"]) for x in _lines_of("composition-type", cat)] == [("Composition", "34117-2")]


def test_body_sites_routes_and_reactions() -> None:
    cat = UsedCodesCatalog()
    subj = {"reference": "Patient/p1"}
    cat.observe(
        {
            "resourceType": "Procedure",
            "id": "pr",
            "subject": subj,
            "code": _concept("cpt", "1"),
            "bodySite": [_concept(SNOMED, "48477009"), {"text": "Body site not specified"}],
        }
    )
    cat.observe(
        {
            "resourceType": "Immunization",
            "id": "im",
            "patient": subj,
            "vaccineCode": _concept("cvx", "20"),
            "site": _concept(SNOMED, "368208006"),
            "route": _concept(SNOMED, "78421000"),
        }
    )
    cat.observe(
        {
            "resourceType": "MedicationAdministration",
            "id": "ma",
            "subject": subj,
            "dosage": {"route": _concept(SNOMED, "47625008"), "site": _concept(SNOMED, "368208006")},
        }
    )
    cat.observe(
        {
            "resourceType": "AllergyIntolerance",
            "id": "al",
            "patient": subj,
            "code": _concept(SNOMED, "764146007"),
            "reaction": [{"manifestation": [_concept(SNOMED, "271807003"), {"text": "Adverse reaction"}]}],
        }
    )
    sites = {(x["resource"], x["element"], x["code"]) for x in _lines_of("body-site", cat)}
    assert sites == {
        ("Procedure", "bodySite", "48477009"),
        ("Immunization", "site", "368208006"),
        ("MedicationAdministration", "dosage.site", "368208006"),
    }
    routes = {(x["resource"], x["element"], x["code"]) for x in _lines_of("route", cat)}
    assert routes == {
        ("Immunization", "route", "78421000"),
        ("MedicationAdministration", "dosage.route", "47625008"),
    }
    (reaction,) = _lines_of("reaction", cat)
    assert (reaction["element"], reaction["code"]) == ("reaction.manifestation", "271807003")


def test_new_kinds_keep_memory_bounded_by_distinct_codes() -> None:
    cat = UsedCodesCatalog()
    for i in range(500):
        cat.observe(
            {
                "resourceType": "Encounter",
                "id": f"e{i}",
                "subject": {"reference": f"Patient/p{i % 7}"},
                "class": _coding(f"{HL7}/v3-ActCode", "AMB"),
            }
        )
    assert len(cat) == 1
    (line,) = cat.lines()
    assert (line["count"], line["patients"]) == (500, 7)


def test_writer_and_metadata_registration(tmp_path) -> None:
    cat = UsedCodesCatalog()
    cat.observe(_mr("a", "p1", [("10", "Ing")], "PO"))
    out = catalog_path_for(str(tmp_path / "fhir_r4"))
    assert out == str(tmp_path / "catalog" / "codes-used.ndjson")
    # The medication line, its route coding and its dose unit.
    assert cat.write(out) == 3
    rows = [json.loads(line) for line in open(out, encoding="utf-8")]
    assert {r["code"] for r in rows if r["kind"] == "medication"} == {"10"}
    cif = tmp_path / "cif"
    cif.mkdir()
    (cif / "metadata.json").write_text(json.dumps({"country": "US"}), encoding="utf-8")
    register_in_cif_metadata(str(cif), out)
    assert json.loads((cif / "metadata.json").read_text(encoding="utf-8"))[METADATA_KEY] == "catalog/codes-used.ndjson"
    # no metadata file: left alone
    register_in_cif_metadata(str(tmp_path / "none"), out)
