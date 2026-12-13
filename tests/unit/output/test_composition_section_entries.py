"""Issue #925 — Composition.section[].entry[] population.

At v0.5.0, SOAP-note (34131-3) and JP-CLINS discharge-summary (18842-5)
Composition builders emitted section text but never populated
``section.entry[]`` with references to the encounter's
MedicationRequests / Observations / Procedures / Conditions. These
tests pin the fix: `_bb_compositions` builds an encounter → resource
index once per bundle and threads it through so the generic + JP-CLINS
section walkers can populate `entry[]` from the SAME walk that emits
`section.text.div` / `section.code`.

Absence-of-entry semantics also pinned: a section with no eligible
resources in the index MUST omit `entry` entirely (spec-clean under
Composition.section.entry 0..*) instead of emitting an empty array.
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.documents.composition import (
    _build_composition,
    _build_encounter_resource_index,
    _derive_section_entries,
)


def _make_entry(resource: dict) -> dict:
    return {"fullUrl": f"urn:uuid:{resource.get('id', 'x')}", "resource": resource}


def _soap_doc(encounter_id: str = "ENC-001") -> dict:
    return {
        "document_id": "doc-ENC-001-soap-01",
        "document_type": "OUTPATIENT_SOAP",
        "loinc_code": "34131-3",
        "format_type": "composition",
        "patient_id": "POP-000001",
        "encounter_id": encounter_id,
        "author_practitioner_id": "PRAC-EN-001",
        "authored_datetime": "2026-03-01T10:00:00",
        "language": "en",
        "narrative": {
            "sections": {
                "subjective": "Patient reports chest tightness.",
                "objective": "BP 148/92, HR 88.",
                "assessment": "Hypertension, uncontrolled.",
                "plan": "Increase amlodipine 5mg -> 10mg. F/U labs in 4wks.",
            }
        },
    }


def _jp_ds_doc(encounter_id: str = "ENC-002") -> dict:
    return {
        "document_id": "doc-ENC-002-ds-01",
        "document_type": "DISCHARGE_SUMMARY",
        "loinc_code": "18842-5",
        "format_type": "composition",
        "patient_id": "POP-000002",
        "encounter_id": encounter_id,
        "author_practitioner_id": "PRAC-JP-001",
        "authored_datetime": "2026-02-20T10:00:00",
        "language": "ja",
        "narrative": {
            "sections": {
                "admission_reason": "急性腎盂腎炎のため入院。",
                "admission_details": "2026-02-15、緊急入院。",
                "admission_diagnoses": "1. 急性腎盂腎炎（N10）",
                "chief_complaint": "発熱・腰痛",
                "present_illness": "3日前より発熱と背部痛。",
                "hospital_course": "抗菌薬治療で改善。",
                "discharge_details": "2026-02-20、自宅退院。",
                "discharge_diagnoses": "1. 急性腎盂腎炎（N10）",
                "discharge_medications": "レボフロキサシン 500mg 1日1回 × 7日間",
                "discharge_instructions": "十分な水分摂取。",
            }
        },
    }


# ------------------------------------------------------------------ #
# _build_encounter_resource_index
# ------------------------------------------------------------------ #


@pytest.mark.unit
def test_encounter_resource_index_buckets_by_encounter_and_type():
    entries = [
        _make_entry(
            {
                "resourceType": "MedicationRequest",
                "id": "mr-aaaa",
                "encounter": {"reference": "Encounter/enc-1"},
                "medicationCodeableConcept": {"text": "amlodipine 10mg"},
            }
        ),
        _make_entry(
            {
                "resourceType": "Observation",
                "id": "obs-bbbb",
                "encounter": {"reference": "Encounter/enc-1"},
                "code": {"text": "BP"},
            }
        ),
        _make_entry(
            {
                "resourceType": "Observation",
                "id": "obs-cccc",
                "encounter": {"reference": "Encounter/enc-2"},
                "code": {"text": "HR"},
            }
        ),
        # No encounter → skipped.
        _make_entry({"resourceType": "MedicationRequest", "id": "mr-orphan"}),
        # Untracked resource type → skipped.
        _make_entry(
            {
                "resourceType": "Patient",
                "id": "pat-1",
                "encounter": {"reference": "Encounter/enc-1"},
            }
        ),
    ]
    index = _build_encounter_resource_index(entries)
    assert set(index.keys()) == {"enc-1", "enc-2"}
    assert index["enc-1"]["MedicationRequest"] == [
        {"reference": "MedicationRequest/mr-aaaa", "display": "amlodipine 10mg"}
    ]
    assert index["enc-1"]["Observation"] == [{"reference": "Observation/obs-bbbb", "display": "BP"}]
    assert index["enc-2"]["Observation"] == [{"reference": "Observation/obs-cccc", "display": "HR"}]
    assert "MedicationRequest" not in index.get("enc-2", {})


# ------------------------------------------------------------------ #
# _derive_section_entries (generic)
# ------------------------------------------------------------------ #


@pytest.mark.unit
def test_derive_section_entries_returns_empty_when_no_index():
    assert _derive_section_entries("plan", "enc-1", None) == []


@pytest.mark.unit
def test_derive_section_entries_returns_empty_for_narrative_only_sections():
    index = {"enc-1": {"MedicationRequest": [{"reference": "MedicationRequest/mr-x"}]}}
    # subjective / chief_complaint / hpi are narrative-only.
    assert _derive_section_entries("subjective", "enc-1", index) == []
    assert _derive_section_entries("chief_complaint", "enc-1", index) == []
    assert _derive_section_entries("hpi", "enc-1", index) == []


@pytest.mark.unit
def test_derive_section_entries_plan_pulls_med_sr_procedure():
    index = {
        "enc-1": {
            "MedicationRequest": [{"reference": "MedicationRequest/mr-a"}],
            "ServiceRequest": [{"reference": "ServiceRequest/sr-b"}],
            "Procedure": [{"reference": "Procedure/proc-c"}],
            "Observation": [{"reference": "Observation/obs-d"}],  # NOT in plan bucket
        }
    }
    refs = _derive_section_entries("plan", "enc-1", index)
    assert {r["reference"] for r in refs} == {
        "MedicationRequest/mr-a",
        "ServiceRequest/sr-b",
        "Procedure/proc-c",
    }


# ------------------------------------------------------------------ #
# SOAP Composition — end-to-end via _build_composition (US path)
# ------------------------------------------------------------------ #


@pytest.mark.unit
def test_soap_composition_plan_section_has_medication_and_procedure_entries():
    index = {
        "ENC-001": {
            "MedicationRequest": [
                {"reference": "MedicationRequest/mr-a", "display": "amlodipine"},
                {"reference": "MedicationRequest/mr-b", "display": "aspirin"},
            ],
            "Observation@vital-signs": [
                {"reference": "Observation/obs-1"},
                {"reference": "Observation/obs-2"},
                {"reference": "Observation/obs-3"},
            ],
            "Condition@encounter-diagnosis": [{"reference": "Condition/cond-hypertension"}],
        }
    }
    doc = _soap_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    sections_by_title = {s["title"]: s for s in comp["section"]}
    # Issue #1037: US locale titles are humanized ("plan" → "Plan").
    # Plan (P) → 2 MedicationRequest entries.
    plan_entries = sections_by_title["Plan"].get("entry") or []
    assert {e["reference"] for e in plan_entries} == {"MedicationRequest/mr-a", "MedicationRequest/mr-b"}
    # Objective (O) → 3 Observation entries.
    obj_entries = sections_by_title["Objective"].get("entry") or []
    assert len(obj_entries) == 3
    assert all(r["reference"].startswith("Observation/") for r in obj_entries)
    # Assessment (A) → 1 Condition entry.
    assess_entries = sections_by_title["Assessment"].get("entry") or []
    assert assess_entries == [{"reference": "Condition/cond-hypertension"}]
    # Subjective (S) → narrative-only, no entry key.
    assert "entry" not in sections_by_title["Subjective"]


@pytest.mark.unit
def test_soap_composition_omits_entry_when_index_has_no_resources():
    """A section whose encounter carries zero eligible resources MUST
    omit `entry` (not emit `entry: []`) — Composition.section.entry
    is 0..* and the spec-clean shape is absent, not an empty array.
    """
    doc = _soap_doc(encounter_id="ENC-EMPTY")
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index={}, country="US")
    for section in comp["section"]:
        assert "entry" not in section, f"section {section.get('title')} should have no `entry` key"


@pytest.mark.unit
def test_soap_composition_without_index_is_unchanged():
    """The pre-#925 shape (no `encounter_index` kwarg) must still work
    for callers that only feed the builder its doc + sections — the
    change is additive.
    """
    doc = _soap_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", country="US")
    for section in comp["section"]:
        assert "entry" not in section


# ------------------------------------------------------------------ #
# JP-CLINS discharge summary — extra entries via encounter_index
# ------------------------------------------------------------------ #


@pytest.mark.unit
def test_jp_clins_ds_populates_admission_diagnoses_from_primary_when_no_index():
    """342 (入院時診断) mirrors 344 (退院時診断) when the index is not
    consulted — clinosim's `clinical_diagnosis` carries a single
    primary shared between admission and discharge.
    """
    doc = _jp_ds_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "ja", country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    assert "entry" in children["342"], "342 admission diagnoses should carry a Condition entry"
    assert children["342"]["entry"][0]["reference"].startswith("Condition/")


@pytest.mark.unit
def test_jp_clins_ds_444_populated_with_discharge_medication_requests():
    doc = _jp_ds_doc()
    rx = [
        {"reference": "MedicationRequest/rxdc-aaa", "display": "レボフロキサシン"},
        {"reference": "MedicationRequest/rxdc-bbb", "display": "ロキソプロフェン"},
    ]
    index = {"ENC-002": {"MedicationRequest": rx, "MedicationRequest@discharge": rx}}
    comp = _build_composition(doc, doc["narrative"]["sections"], "ja", encounter_index=index, country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    entries = children["444"].get("entry") or []
    assert {e["reference"] for e in entries} == {
        "MedicationRequest/rxdc-aaa",
        "MedicationRequest/rxdc-bbb",
    }


@pytest.mark.unit
def test_jp_clins_ds_344_extends_with_extra_conditions_from_index():
    """344 (退院時診断) keeps its templated primary Condition ref and
    appends any additional Conditions from the encounter index —
    de-duplicated so the primary is never doubled.
    """
    from clinosim.modules.output.fhir_r4.conditions.primary_ref import encounter_primary_condition_id

    doc = _jp_ds_doc()
    primary_ref = f"Condition/{encounter_primary_condition_id('POP-000002', 'ENC-002')}"
    index = {
        "ENC-002": {
            "Condition@encounter-diagnosis": [
                # Duplicate — must be de-duplicated.
                {"reference": primary_ref, "display": "急性腎盂腎炎"},
                {"reference": "Condition/cond-comorbid-hypertension", "display": "高血圧"},
            ],
        }
    }
    comp = _build_composition(doc, doc["narrative"]["sections"], "ja", encounter_index=index, country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    entries = children["344"].get("entry") or []
    refs = [e["reference"] for e in entries]
    # Primary appears exactly once, plus the comorbidity.
    assert refs.count(primary_ref) == 1
    assert "Condition/cond-comorbid-hypertension" in refs
    assert len(refs) == 2


@pytest.mark.unit
def test_jp_clins_ds_444_absent_entry_when_no_medication_index():
    """Encounter with no MRs → 444 discharge_medications MUST NOT emit
    entry: [] (spec-clean absent, not empty array)."""
    doc = _jp_ds_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "ja", encounter_index={}, country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    assert "entry" not in children["444"]


# ------------------------------------------------------------------ #
# Issue #4874: medication sections list the requests the text is about,
# and no section lists what was written after the document.
# ------------------------------------------------------------------ #


def _mr(rid: str, category: str, authored: str, drug: str) -> dict:
    return _make_entry(
        {
            "resourceType": "MedicationRequest",
            "id": rid,
            "encounter": {"reference": "Encounter/ENC-9"},
            "authoredOn": authored,
            "category": [{"coding": [{"code": category}]}],
            "medicationCodeableConcept": {"text": drug},
        }
    )


def _stay_entries() -> list[dict]:
    return [
        _mr("mr-home", "inpatient", "2026-01-25T02:30:00", "Amlodipine"),  # home drug continued in hospital
        _mr("mr-late-home", "inpatient", "2026-01-26T02:30:00", "Candesartan"),  # a home order written after the note
        _mr("mr-iv", "inpatient", "2026-01-25T02:24:00", "Famotidine"),
        _mr("mr-ins", "inpatient", "2026-01-29T07:38:00", "Insulin"),
        _mr("mr-dc", "discharge", "2026-02-17T12:30:00", "Amlodipine"),
    ]


def _hp_doc() -> dict:
    doc = _soap_doc("ENC-9")
    doc.update(
        {
            "document_id": "doc-ENC-9-hp-01",
            "loinc_code": "34117-2",
            "authored_datetime": "2026-01-25T04:30:00",
            "narrative": {"sections": {"medications_at_home": "Amlodipine", "assessment_and_plan": "Admit."}},
        }
    )
    return doc


def _refs(comp: dict, title: str) -> list[str]:
    section = next(s for s in comp["section"] if s["title"] == title)
    return [e["reference"] for e in section.get("entry", [])]


@pytest.mark.unit
def test_index_files_requests_by_category_and_home_with_their_moment():
    index = _build_encounter_resource_index(
        _stay_entries(), home_medication_ids=frozenset({"mr-home", "mr-late-home"})
    )["ENC-9"]
    assert [r["reference"] for r in index["MedicationRequest@home"]] == [
        "MedicationRequest/mr-home",
        "MedicationRequest/mr-late-home",
    ]
    assert [r["reference"] for r in index["MedicationRequest@discharge"]] == ["MedicationRequest/mr-dc"]
    assert index["MedicationRequest@home"][0].moment == "2026-01-25T02:30:00"
    assert len(index["MedicationRequest"]) == 5


@pytest.mark.unit
def test_admission_hp_medications_at_home_lists_only_home_requests_written_before_the_note():
    index = _build_encounter_resource_index(_stay_entries(), home_medication_ids=frozenset({"mr-home", "mr-late-home"}))
    doc = _hp_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    assert _refs(comp, "Medications at home") == ["MedicationRequest/mr-home"]


@pytest.mark.unit
def test_admission_hp_medications_at_home_has_no_entry_when_no_home_request_exists():
    index = _build_encounter_resource_index(_stay_entries())
    doc = _hp_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    assert _refs(comp, "Medications at home") == []


@pytest.mark.unit
def test_discharge_summary_discharge_medications_lists_only_take_home_prescriptions():
    index = _build_encounter_resource_index(_stay_entries())
    doc = _hp_doc()
    doc.update({"loinc_code": "18842-5", "authored_datetime": "2026-02-17T13:00:00"})
    doc["narrative"] = {"sections": {"discharge_medications": "Amlodipine"}}
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    assert _refs(comp, "Discharge medications") == ["MedicationRequest/mr-dc"]


@pytest.mark.unit
def test_jp_discharge_summary_444_lists_only_take_home_prescriptions():
    index = _build_encounter_resource_index(_stay_entries())
    doc = _jp_ds_doc("ENC-9")
    doc["authored_datetime"] = "2026-02-17T13:00:00"
    comp = _build_composition(doc, doc["narrative"]["sections"], "ja", encounter_index=index, country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    assert [e["reference"] for e in children["444"]["entry"]] == ["MedicationRequest/mr-dc"]


@pytest.mark.unit
def test_plan_section_leaves_out_requests_written_after_the_note():
    index = _build_encounter_resource_index(_stay_entries())
    doc = _hp_doc()
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    assert _refs(comp, "Assessment and plan") == ["MedicationRequest/mr-home", "MedicationRequest/mr-iv"]


@pytest.mark.unit
def test_physical_examination_lists_vitals_not_laboratory_results():
    def obs(rid: str, category: str) -> dict:
        return _make_entry(
            {
                "resourceType": "Observation",
                "id": rid,
                "encounter": {"reference": "Encounter/ENC-9"},
                "effectiveDateTime": "2026-01-25T03:00:00",
                "category": [{"coding": [{"code": category}]}],
                "code": {"text": rid},
            }
        )

    index = _build_encounter_resource_index([obs("hr", "vital-signs"), obs("k", "laboratory"), obs("gcs", "survey")])
    doc = _hp_doc()
    doc["narrative"] = {"sections": {"physical_examination": "BP 120/80", "admission_results": "K 4.1"}}
    comp = _build_composition(doc, doc["narrative"]["sections"], "en", encounter_index=index, country="US")
    assert _refs(comp, "Physical examination") == ["Observation/hr"]
    assert _refs(comp, "Results at admission") == ["Observation/k"]


# ------------------------------------------------------------------ #
# Sections list what their text describes (every document type)
# ------------------------------------------------------------------ #


def _obs(rid: str, category: str, at: str, interpretation: str = "", enc: str = "ENC-9") -> dict:
    res = {
        "resourceType": "Observation",
        "id": rid,
        "encounter": {"reference": f"Encounter/{enc}"},
        "effectiveDateTime": at,
        "category": [{"coding": [{"code": category}]}],
        "code": {"text": rid},
    }
    if interpretation:
        res["interpretation"] = [{"coding": [{"code": interpretation}]}]
    return _make_entry(res)


def _sr(rid: str, category: str, authored: str) -> dict:
    return _make_entry(
        {
            "resourceType": "ServiceRequest",
            "id": rid,
            "encounter": {"reference": "Encounter/ENC-9"},
            "authoredOn": authored,
            "category": [{"coding": [{"code": category}]}],
            "code": {"text": rid},
        }
    )


def _cond(rid: str, category: str, enc: str | None = "ENC-9") -> dict:
    res = {
        "resourceType": "Condition",
        "id": rid,
        "category": [{"coding": [{"code": category}]}],
        "code": {"text": rid},
        "recordedDate": "2020-01-01",
    }
    if enc:
        res["encounter"] = {"reference": f"Encounter/{enc}"}
    return _make_entry(res)


def _encounter(diagnoses: list[tuple[str, str]]) -> dict:
    return _make_entry(
        {
            "resourceType": "Encounter",
            "id": "ENC-9",
            "diagnosis": [
                {"condition": {"reference": f"Condition/{cid}"}, "use": {"coding": [{"code": use}]}}
                for cid, use in diagnoses
            ],
        }
    )


def _ds_doc(sections: dict, authored: str = "2026-02-17T13:00:00") -> dict:
    doc = _hp_doc()
    doc.update({"loinc_code": "18842-5", "authored_datetime": authored})
    doc["narrative"] = {"sections": sections}
    return doc


def _build(doc: dict, index: dict, lang: str = "en", country: str = "US") -> dict:
    return _build_composition(doc, doc["narrative"]["sections"], lang, encounter_index=index, country=country)


@pytest.mark.unit
def test_discharge_summary_follow_up_lists_no_laboratory_service_requests():
    entries = [_sr("lab-1", "108252007", "2026-02-10T08:00:00"), _sr("lab-2", "108252007", "2026-02-11T08:00:00")]
    doc = _ds_doc({"follow_up": "Follow up with PCP in 7-10 days."})
    comp = _build(doc, _build_encounter_resource_index(entries))
    assert _refs(comp, "Follow-up") == []


@pytest.mark.unit
def test_discharge_summary_hospital_course_lists_procedures_and_critical_results_only():
    proc = _make_entry(
        {
            "resourceType": "Procedure",
            "id": "proc-hd",
            "encounter": {"reference": "Encounter/ENC-9"},
            "performedDateTime": "2026-02-12T09:00:00",
            "code": {"text": "Hemodialysis"},
        }
    )
    entries = [
        proc,
        _obs("k-critical", "laboratory", "2026-02-12T06:00:00", "HH"),
        _obs("k-high", "laboratory", "2026-02-12T07:00:00", "H"),
        _obs("hr-1", "vital-signs", "2026-02-12T08:00:00"),
        _obs("spo2-critical", "vital-signs", "2026-02-12T08:00:00", "LL"),
        _obs("braden", "survey", "2026-02-12T08:30:00"),
    ]
    doc = _ds_doc({"hospital_course": "Hemodialysis; K 7.1 [critical]."})
    comp = _build(doc, _build_encounter_resource_index(entries))
    assert _refs(comp, "Hospital course") == ["Procedure/proc-hd", "Observation/k-critical"]


@pytest.mark.unit
def test_discharge_diagnoses_list_the_discharge_diagnosis_even_when_it_is_a_problem_list_entry():
    entries = [
        _cond("cond-primary-chronic", "problem-list-item", enc=None),
        _cond("cond-complication", "encounter-diagnosis"),
        _cond("cond-other-chronic", "problem-list-item", enc=None),
        _encounter([("cond-primary-chronic", "DD"), ("cond-other-chronic", "CM"), ("cond-complication", "CM")]),
    ]
    index = _build_encounter_resource_index(entries)
    doc = _ds_doc({"discharge_diagnoses": "COPD; complication."})
    comp = _build(doc, index)
    assert set(_refs(comp, "Discharge diagnoses")) == {"Condition/cond-primary-chronic", "Condition/cond-complication"}


@pytest.mark.unit
def test_admission_hp_past_medical_history_lists_problem_list_entries_not_the_stays_diagnoses():
    entries = [
        _cond("cond-htn", "problem-list-item", enc=None),
        _cond("cond-sepsis", "encounter-diagnosis"),
        _encounter([("cond-sepsis", "DD"), ("cond-htn", "CM")]),
    ]
    doc = _hp_doc()
    doc["narrative"] = {"sections": {"past_medical_history": "HTN"}}
    comp = _build(doc, _build_encounter_resource_index(entries))
    assert _refs(comp, "Past medical history") == ["Condition/cond-htn"]


@pytest.mark.unit
def test_jp_eds_admission_diagnoses_list_the_admitting_diagnosis_not_the_stays_complications():
    entries = [
        _cond("cond-ad", "encounter-diagnosis"),
        _cond("cond-dd", "encounter-diagnosis"),
        _encounter([("cond-dd", "DD"), ("cond-ad", "AD")]),
    ]
    doc = _jp_ds_doc("ENC-9")
    doc["authored_datetime"] = "2026-02-17T13:00:00"
    comp = _build(doc, _build_encounter_resource_index(entries), lang="ja", country="JP")
    children = {c["code"]["coding"][0]["code"]: c for c in comp["section"][0]["section"]}
    assert [e["reference"] for e in children["342"]["entry"]][-1] == "Condition/cond-ad"
    assert "Condition/cond-dd" not in [e["reference"] for e in children["342"]["entry"]]


@pytest.mark.unit
def test_ed_workup_does_not_list_vital_signs_and_triage_takes_the_first_set():
    entries = [
        _obs("hr-triage", "vital-signs", "2026-02-10T08:00:12"),
        _obs("bp-triage", "vital-signs", "2026-02-10T08:00:41"),
        _obs("hr-later", "vital-signs", "2026-02-10T09:00:00"),
        _obs("lactate", "laboratory", "2026-02-10T08:30:00"),
    ]
    doc = _soap_doc("ENC-9")
    doc.update({"loinc_code": "34878-9", "authored_datetime": "2026-02-10T10:00:00"})
    doc["narrative"] = {"sections": {"ed_workup": "Lactate", "triage_details": "ESI 3", "physical_exam": "BP"}}
    comp = _build(doc, _build_encounter_resource_index(entries))
    assert _refs(comp, "ED workup") == ["Observation/lactate"]
    assert _refs(comp, "Triage details") == ["Observation/hr-triage", "Observation/bp-triage"]
    assert _refs(comp, "Physical exam") == ["Observation/hr-later"]


@pytest.mark.unit
def test_nurse_discharge_summary_takes_admission_set_and_discharge_set_of_scales():
    entries = [
        _obs("braden-adm", "survey", "2026-02-10T08:00:00"),
        _obs("hr-adm", "vital-signs", "2026-02-10T08:00:00"),
        _obs("news-mid", "survey", "2026-02-12T08:00:00"),
        _obs("hr-mid", "vital-signs", "2026-02-12T08:00:00"),
        _obs("braden-dc", "survey", "2026-02-17T09:00:00"),
        _obs("hr-dc", "vital-signs", "2026-02-17T09:00:00"),
    ]
    doc = _ds_doc({"admission_status": "Admitted", "discharge_readiness": "Braden 22"})
    doc["loinc_code"] = "34745-0"
    comp = _build(doc, _build_encounter_resource_index(entries))
    assert _refs(comp, "Admission status") == ["Observation/hr-adm", "Observation/braden-adm"]
    assert _refs(comp, "Discharge readiness") == ["Observation/braden-dc"]
