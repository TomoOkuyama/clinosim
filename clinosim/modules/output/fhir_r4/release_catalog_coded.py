"""Release-catalog providers for the coded elements beyond the six core locations: orders and reports, encounter
attributes, relationships, family-history conditions, coded observation values, composition types, body sites, routes
and allergy reactions.

``release_catalog.py`` lists every code a version can emit. This module holds the providers of the elements added in
Issue #5127. Each provider walks the reference data the builders resolve with (the lab and imaging order resolvers, the
encounter code tables, the code-system registries) and emits a minimal resource of the shape the builder writes, so
the shared ``UsedCodesCatalog`` reads it the same way as a real resource. The result is an upper bound.

Two elements have no provider because the generator emits no code there: ``Flag.code`` (no Flag resource is written)
and ``Coverage.type`` (a text-only concept, the label of the insurance category).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from clinosim.country_profile import country_profile

Emit = Callable[[dict[str, Any]], None]


def _concept(system_key: str, code: str, lang: str) -> dict[str, Any]:
    from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept

    return dual_slot_concept(system_key, code, lang)


# ---- orders and reports ---------------------------------------------------------------------------------------


def _lab_order_names() -> list[str]:
    """Every lab-path order name: the lab analytes of the country mappings and the evaluation procedures."""
    from clinosim.modules.output.fhir_r4.labs.service_request import _load_evaluation_orders
    from clinosim.modules.output.fhir_r4.release_catalog import _lab_names

    return sorted({*_lab_names(), *_load_evaluation_orders()["lab_orders"]})


def _imaging_procedure_codes() -> list[str]:
    from clinosim.modules.imaging.engine import load_body_sites

    codes: dict[str, None] = {}
    for body_site in load_body_sites().values():
        for proc in (body_site.get("procedure_codes") or {}).values():
            if proc.get("loinc"):
                codes[str(proc["loinc"])] = None
    return list(codes)


def _orders_and_reports(emit: Emit, country: str, lang: str) -> None:
    """ServiceRequest.code and DiagnosticReport.code of the lab panels, the stand-alone lab tests and the
    imaging procedures, resolved by the builders' own functions."""
    from clinosim.modules.order.panel_grouping import load_panel_definitions
    from clinosim.modules.output.fhir_r4.labs.diagnostic_report import _single_test_report_code
    from clinosim.modules.output.fhir_r4.labs.service_request import (
        _build_imaging_sr,
        _build_panel_sr,
        _build_standalone_sr,
        build_panel_counter,
    )

    anchor_base = {
        "patient_id": "pt-release",
        "encounter_id": "enc-release",
        "urgency": "routine",
        "status": "completed",
    }
    for key, panel in load_panel_definitions().items():
        anchor = {**anchor_base, "order_id": f"release-{key}", "display_name": key, "order_code": key, "panel_key": key}
        sr = _build_panel_sr(
            f"sr-release-{key}", anchor, [anchor], panel, lang, country.lower(), build_panel_counter([anchor])
        )
        emit(sr)
        emit(_lab_report(_single_test_report_code(anchor, country)[0], country, lang))
    for name in _lab_order_names():
        order = {
            **anchor_base,
            "order_id": f"release-{name}",
            "display_name": name,
            "order_code": name,
            "result": {"lab_name": name, "value": 1.0, "unit": ""},
        }
        emit(_build_standalone_sr(order, lang, country.lower()))
        emit(_lab_report(_single_test_report_code(order, country)[0], country, lang))
    # Imaging: the procedure LOINC of every study the body-site tables define, ordered and reported.
    for loinc in _imaging_procedure_codes():
        order = {**anchor_base, "order_id": f"release-{loinc}", "display_name": "", "order_code": loinc}
        emit(_build_imaging_sr(order, lang, country.lower()))
        emit({"resourceType": "DiagnosticReport", "code": {"coding": [_concept("loinc", loinc, lang)["coding"][0]]}})


def _portable_medical_orders(emit: Emit, country: str, lang: str) -> None:
    """The portable medical order of a US patient with an advance directive: its code is the CPR answer of the
    patient's stance."""
    if not country_profile(country).uses("us_core"):
        return
    from clinosim.modules.output.fhir_r4.conditions.advance_directive import load_advance_directives

    category = [_concept("us-core-category", "PMO", lang)]
    for stance in load_advance_directives().stances.values():
        emit(
            {
                "resourceType": "ServiceRequest",
                "category": category,
                "code": _concept("loinc", stance.cpr_order_loinc_answer, lang),
            }
        )


def _lab_report(code: dict[str, Any], country: str, lang: str) -> dict[str, Any]:
    """A laboratory DiagnosticReport as the builder states it: a JP report carries the laboratory report category,
    which the country's code policy turns into the laboratory report code."""
    from clinosim.modules.output.fhir_r4.labs.diagnostic_report import JP_LAB_DR_CATEGORY_LOINC

    report: dict[str, Any] = {"resourceType": "DiagnosticReport", "code": code}
    if country_profile(country).uses("jp_core"):
        report["category"] = [_concept("loinc", JP_LAB_DR_CATEGORY_LOINC, lang)]
    return report


def _imaging_and_microbiology_reports(emit: Emit, country: str, lang: str) -> None:
    """The radiology report and the culture report: a JP report states its Japanese report code beside the test."""
    from clinosim.modules.observation.microbiology import culture_test_loincs
    from clinosim.modules.output.fhir_r4.labs.diagnostic_report import (
        _JP_DOCUMENT_CODES_CS,
        _JP_DR_RADIOLOGY_REPORT_CODE,
    )
    from clinosim.modules.output.fhir_r4.labs.microbiology import (
        JP_MB_DR_CODE_CS,
        JP_MB_DR_CODE_VALUE,
        resolve_culture_code,
    )

    jp_core = country_profile(country).uses("jp_core")
    if jp_core:
        for loinc in _imaging_procedure_codes():
            coding = [{"system": _JP_DOCUMENT_CODES_CS, "code": _JP_DR_RADIOLOGY_REPORT_CODE}]
            emit(
                {
                    "resourceType": "DiagnosticReport",
                    "code": {"coding": [*coding, _concept("loinc", loinc, lang)["coding"][0]]},
                }
            )
    for spec, loinc in culture_test_loincs().items():
        code, key = resolve_culture_code(spec, loinc, country)
        culture = _concept(key, code, lang)
        coding = [{"system": JP_MB_DR_CODE_CS, "code": JP_MB_DR_CODE_VALUE}] if jp_core else []
        emit({"resourceType": "DiagnosticReport", "code": {**culture, "coding": [*coding, *culture["coding"]]}})


def _newborn_and_procedure_reports(emit: Emit, country: str, lang: str) -> None:
    """The newborn screening order and report, and the report of a procedure result (a polysomnography)."""
    from clinosim.codes.loinc import load_loinc_map
    from clinosim.modules.output.fhir_r4.lib.common import PROCEDURE_RESULT_ANALYTES

    panel = load_loinc_map("newborn_screen")["panel"]
    emit({"resourceType": "ServiceRequest", "code": {"coding": [_concept("loinc", panel, lang)["coding"][0]]}})
    emit({"resourceType": "DiagnosticReport", "code": {"coding": [_concept("loinc", panel, lang)["coding"][0]]}})
    for loinc in PROCEDURE_RESULT_ANALYTES.values():
        emit({"resourceType": "DiagnosticReport", "code": {"coding": [_concept("loinc", loinc, lang)["coding"][0]]}})


# ---- encounters -----------------------------------------------------------------------------------------------


def _encounters(emit: Emit, country: str, lang: str) -> None:
    """Encounter.class, type, admitSource and dischargeDisposition, from the builder's own tables."""
    from clinosim.codes.hl7_encounter import AdmitSource, DischargeDisposition
    from clinosim.codes.snomed import load_snomed_map
    from clinosim.locale.loader import load_encounter_type_profiles
    from clinosim.modules.output.fhir_r4.encounters.encounter import (
        _discharge_disposition_table,
        _encounter_disposition_defaults,
        _load_visit_type_table,
        discharge_disposition_concept,
    )
    from clinosim.modules.output.fhir_r4.lib.common import system_coding

    classes = [("hl7-v3-actcode", c) for c in ("IMP", "EMER", "AMB")]
    for rule in load_encounter_type_profiles(country).values():
        cls = rule.get("class") or {}
        if cls:
            classes.append((str(cls["system_key"]), str(cls["code"])))
    for key, code in dict.fromkeys(classes):
        emit({"resourceType": "Encounter", "class": system_coding(key, code, lang)})
    visit_types = _load_visit_type_table()["types"]
    type_codes = [*load_snomed_map("encounter_type").values(), *(str(v) for v in visit_types.values())]
    for code in dict.fromkeys(type_codes):
        emit({"resourceType": "Encounter", "type": [_concept("snomed-ct", str(code), lang)]})
    defaults = _encounter_disposition_defaults()
    admit_key = str(defaults["admit_source"]["system_key"])
    admit = [*(a.value for a in AdmitSource), str(defaults["admit_source"]["fallback_code"])]
    for code in dict.fromkeys(admit):
        emit({"resourceType": "Encounter", "hospitalization": {"admitSource": _concept(admit_key, code, lang)}})
    # The discharge destination: the HL7 value of each CIF disposition, or the country's outcome codes.
    for class_code in ("IMP", "EMER", "AMB"):
        entry = _discharge_disposition_table(class_code, country)
        if entry.get("concept") == "outcome":
            for code in (entry.get("codes") or {}).values():
                concept = _concept(str(entry["system_key"]), str(code), lang)
                emit({"resourceType": "Encounter", "hospitalization": {"dischargeDisposition": concept}})
            continue
        for disposition in dict.fromkeys([*(d.value for d in DischargeDisposition), ""]):
            for deceased in (False, True):
                destination = discharge_disposition_concept(
                    {"discharge_disposition": disposition}, class_code, country, deceased=deceased
                )
                if destination:
                    emit({"resourceType": "Encounter", "hospitalization": {"dischargeDisposition": destination}})


# ---- relatives --------------------------------------------------------------------------------------------------


def _relationships(emit: Emit, country: str, lang: str) -> None:
    """The emergency contact's relationship (RelatedPerson), the relatives of the family history and their
    conditions (FamilyMemberHistory)."""
    from clinosim.codes import code_system, load_slug_to_code, slug_sex_to_code, system_key_for
    from clinosim.locale.loader import map_family_history_code
    from clinosim.modules.family_history.engine import load_reference
    from clinosim.modules.output.fhir_r4.demographics.family_history import (
        _build_no_known_condition_codeable,
        _build_relationship_codeable,
    )
    from clinosim.modules.output.fhir_r4.lib.common import build_diagnosis_codeable_concept, english_display_concept

    role_codes = [str(v) for v in load_slug_to_code("hl7-v3-rolecode").values()]
    role_codes += [str(v) for by_sex in slug_sex_to_code("hl7-v3-rolecode").values() for v in by_sex.values()]
    for code in dict.fromkeys(role_codes):
        relationship = [
            english_display_concept("hl7-v2-0131", "C", lang),
            english_display_concept("hl7-v3-rolecode", code, lang),
        ]
        emit({"resourceType": "RelatedPerson", "relationship": relationship})
    # The relatives the family-history generator draws (mother, father, siblings).
    for rel in ("MTH", "FTH", "NSIB"):
        emit({"resourceType": "FamilyMemberHistory", "relationship": _build_relationship_codeable(rel, lang)})
    icd_key = system_key_for("diagnosis", country)
    system = code_system(icd_key)
    assert system is not None
    # A relative's condition is a prevalence-table code or, for a newborn's mother, a chronic condition of hers.
    codes = [*load_reference()["conditions"], *system.codes]
    conditions = [
        {"code": build_diagnosis_codeable_concept(map_family_history_code(str(c), country), icd_key, country)}
        for c in dict.fromkeys(codes)
    ]
    conditions.append({"code": _build_no_known_condition_codeable(lang)})
    for condition in conditions:
        emit({"resourceType": "FamilyMemberHistory", "condition": [condition]})


# ---- composition types ------------------------------------------------------------------------------------------


def _composition_types(emit: Emit, country: str, lang: str) -> None:
    """Composition.type: the document types of the country, the imaging report and the death documents."""
    from clinosim.modules.document.engine import ONCOLOGY_OUTPATIENT_SOAP_LOINC
    from clinosim.modules.document.narrative.registry import document_loinc, specs_for_country
    from clinosim.modules.output.fhir_r4.documents.imaging_report import _IMAGING_REPORT_LOINC

    codes = [spec.loinc_code for spec in specs_for_country(country)]
    codes += [_IMAGING_REPORT_LOINC, document_loinc("death_certificate"), document_loinc("death_discharge_summary")]
    codes.append(ONCOLOGY_OUTPATIENT_SOAP_LOINC)
    for code in dict.fromkeys(codes):
        emit({"resourceType": "Composition", "type": _concept("loinc", code, lang)})
        if country_profile(country).uses("jp_clins"):
            emit({"resourceType": "Composition", "type": _concept("jpfhir-doc-typecodes", code, lang)})


# ---- body sites, routes, reactions ---------------------------------------------------------------------------------


def _body_sites_routes_reactions(emit: Emit, country: str, lang: str) -> None:
    """Procedure.bodySite, Immunization.site and route, MedicationAdministration route, allergy reactions."""
    from clinosim.codes import data_table
    from clinosim.codes.snomed import load_snomed_map, snomed_for
    from clinosim.countries import load_optional_country_yaml
    from clinosim.modules.allergy.engine import load_allergens
    from clinosim.modules.encounter.protocol import load_all_encounter_conditions
    from clinosim.modules.immunization.engine import load_schedule
    from clinosim.modules.output.fhir_r4.lib.dosage import build_route_concept
    from clinosim.modules.output.fhir_r4.release_catalog import _route_tokens

    procedures = data_table("procedure-snomed-metadata").get("procedures") or {}
    sites = [str(row["body_site"]) for row in procedures.values() if isinstance(row, dict) and row.get("body_site")]
    # The wound site of an ED visit whose diagnosis varies by site (a laceration, a burn).
    for condition in load_all_encounter_conditions().values():
        sites += [
            str(v["body_site_snomed"]) for v in condition.get("diagnosis_variants") or [] if v.get("body_site_snomed")
        ]
    for table in ("laterality", "coronary_vessel", "central_vein"):
        sites += list(load_snomed_map(table).values())
    for code in dict.fromkeys(sites):
        emit({"resourceType": "Procedure", "bodySite": [_concept("snomed-ct", str(code), lang)]})
    # Immunization: each vaccine's route and every site its route has.
    routes = dict.fromkeys(
        str(v["administration"]["route"])
        for v in load_schedule(country).values()
        if (v.get("administration") or {}).get("route")
    )
    for route in routes:
        route_code = snomed_for("route", route)
        concept = _concept("snomed-ct", route_code, lang) if route_code else None
        site_rows = load_optional_country_yaml(country, "immunization_schedule.yaml").get("administration_sites") or {}
        rows = site_rows.get(route) or [{}]
        for row in rows:
            imm: dict[str, Any] = {"resourceType": "Immunization"}
            if concept:
                imm["route"] = concept
            if row.get("site"):
                imm["site"] = _concept("snomed-ct", str(row["site"]), lang)
            emit(imm)
    # Medication administration: the order routes of the drug resolvers.
    for token in _route_tokens():
        route_concept = build_route_concept(token, country)
        if route_concept:
            emit({"resourceType": "MedicationAdministration", "dosage": {"route": route_concept}})
    manifestations = {
        str(r["manifestation_snomed"])
        for entries in load_allergens().values()
        for e in entries
        for r in e.get("common_reactions") or []
        if r.get("manifestation_snomed")
    }
    for code in sorted(manifestations):
        emit(
            {"resourceType": "AllergyIntolerance", "reaction": [{"manifestation": [_concept("snomed-ct", code, lang)]}]}
        )


# ---- coded observation values ---------------------------------------------------------------------------------


def _answered(
    emit: Emit,
    lang: str,
    code: dict[str, Any],
    values: Iterable[dict[str, Any]],
    category: list[dict[str, Any]] | None = None,
) -> None:
    """One Observation per coded value, the Observation named by ``code``."""
    for value in values:
        resource: dict[str, Any] = {"resourceType": "Observation", "code": code, "valueCodeableConcept": value}
        if category:
            resource["category"] = category
        emit(resource)


def _observation_values(emit: Emit, country: str, lang: str) -> None:
    """The coded value of every Observation the builders write with one: vital and social history, blood group,
    code status, assessments, newborn screening, long-term-care level, directive answer and checkup answers."""
    from clinosim.codes import code_system
    from clinosim.codes.snomed import load_snomed_map
    from clinosim.modules.output.fhir_r4.lib.common import _social_category

    profile = country_profile(country)
    social = _social_category(country)
    survey = [_concept("hl7-observation-category", "survey", lang)]
    lab = [_concept("hl7-observation-category", "laboratory", lang)]
    vital = [_concept("hl7-observation-category", "vital-signs", lang)]

    def loinc(code: str) -> dict[str, Any]:
        return _concept("loinc", code, lang)

    def snomed(code: str) -> dict[str, Any]:
        return _concept("snomed-ct", code, lang)

    # Level of consciousness (AVPU), a vital sign.
    _answered(emit, lang, loinc("80288-4"), [snomed(c) for c in load_snomed_map("consciousness_level").values()], vital)
    # Occupation: the working-age categories of the country, the life-stage categories the sampler names.
    from clinosim.locale.loader import load_demographics
    from clinosim.modules.output.fhir_r4.demographics.patient import _build_occupation_observation
    from clinosim.modules.population.person_identity import DEVELOPMENTAL_STAGES

    occupations = ["retired", "student", "high_school_student", "other"]
    occupations += list((load_demographics(country).get("occupation_distribution") or {}).get("working_age") or {})
    for occupation in dict.fromkeys(occupations):
        if occupation not in DEVELOPMENTAL_STAGES:
            obs = _build_occupation_observation(occupation, "pt-release", country)
            if obs:
                emit(obs)
    # Smoking and alcohol use.
    from clinosim.modules.sdoh import load_social_history

    for topic in ("smoking_status", "alcohol_use"):
        table = load_social_history()[topic]
        values = [snomed(str(v["snomed"])) for v in table["values"].values()]
        _answered(emit, lang, loinc(str(table["loinc"])), values, social)
    # Blood group: ABO and RhD, and the negative antibody screen of a type-and-screen order.
    from clinosim.modules.output.fhir_r4.labs.blood_type import (
        _ANTIBODY_SCREEN_NEGATIVE,
        _LOINC_ABO_GROUP,
        _LOINC_ANTIBODY_SCREEN,
        _LOINC_RH_GROUP,
    )

    _answered(emit, lang, loinc(_LOINC_ABO_GROUP), [snomed(c) for c in load_snomed_map("abo").values()], lab)
    _answered(
        emit, lang, loinc(_LOINC_RH_GROUP), [snomed(c) for c in dict.fromkeys(load_snomed_map("rh").values())], lab
    )
    _answered(emit, lang, loinc(_LOINC_ANTIBODY_SCREEN), [snomed(_ANTIBODY_SCREEN_NEGATIVE)], lab)
    # Resuscitation status.
    from clinosim.modules.code_status.engine import load_reference as load_code_status

    status = load_code_status()
    _answered(
        emit,
        lang,
        snomed(str(status["observable_snomed"])),
        [snomed(str(t["snomed"])) for t in status["tiers"]],
        survey,
    )
    # Long-term-care need level (JP) and the answer of the advance-directive documentation Observation (US).
    if profile.uses("jp_core"):
        care = code_system("jp-care-level")
        assert care is not None
        _answered(emit, lang, loinc("80391-6"), [_concept("jp-care-level", c, lang) for c in care.codes], social)
    if profile.uses("us_core"):
        from clinosim.modules.output.fhir_r4.conditions.advance_directive_resources import _ADI_ANSWER_SNOMED

        _answered(emit, lang, loinc("45473-6"), [snomed(c) for c in _ADI_ANSWER_SNOMED.values()])
        _us_assessment_values(emit, country, lang, social, survey)
    # Newborn screening: the verdict of the metabolic screen.
    from clinosim.modules.newborn.engine import load_newborn_config

    metabolic = load_newborn_config()["metabolic_screen"]
    _answered(emit, lang, loinc("57130-7"), [snomed(str(metabolic[k])) for k in ("result_pass", "result_refer")])
    # The interpretation of an antimicrobial susceptibility test.
    from clinosim.modules.observation.microbiology import SIR_INTERPRETATIONS, antibiotic_loinc_lookup
    from clinosim.modules.output.fhir_r4.labs.microbiology import resolve_susceptibility_code

    interpretations = [_concept("hl7-observation-interpretation", c, lang) for c in SIR_INTERPRETATIONS]
    for abx in dict.fromkeys(antibiotic_loinc_lookup().values()):
        code, key = resolve_susceptibility_code(abx, country)
        _answered(emit, lang, _concept(key, code, lang), interpretations, lab)
    _checkup_answers(emit, country, lang)


def _us_assessment_values(
    emit: Emit, country: str, lang: str, social: list[dict[str, Any]], survey: list[dict[str, Any]]
) -> None:
    """The coded answers of the US screening Observations: social needs, disability, pregnancy, sexual orientation."""
    from clinosim.locale.loader import load_us_core_demographics
    from clinosim.modules.output.fhir_r4.assessments.data import load_assessments

    cfg = load_assessments()
    for item in cfg.hrsn.items:
        answers = [item.no_need, *item.need_answers]
        _answered(
            emit, lang, _concept("loinc", item.loinc, lang), [_concept("loinc", a, lang) for a in answers], survey
        )
    for question in cfg.disability.questions.values():
        answers = [cfg.disability.answer_yes, cfg.disability.answer_no]
        _answered(
            emit, lang, _concept("loinc", question.loinc, lang), [_concept("loinc", a, lang) for a in answers], survey
        )
    pregnancy = cfg.pregnancy
    _answered(
        emit,
        lang,
        _concept("loinc", pregnancy.status_loinc, lang),
        [_concept("snomed-ct", c, lang) for c in pregnancy.status_values.values()],
        social,
    )
    _answered(
        emit,
        lang,
        _concept("loinc", pregnancy.intent_loinc, lang),
        [_concept("snomed-ct", c, lang) for c in pregnancy.intent_values.values()],
        social,
    )
    from clinosim.modules.output.fhir_r4.demographics.us_core_demographics import concept_of

    orientation = load_us_core_demographics(country)["sexual_orientation"]["codes"].values()
    _answered(emit, lang, _concept("loinc", "76690-7", lang), [concept_of(e, country) for e in orientation], social)


def _checkup_answers(emit: Emit, country: str, lang: str) -> None:
    """The answers of the health-checkup questionnaire items of the country."""
    from clinosim.countries import country_code
    from clinosim.locale.loader import load_checkup_questionnaire

    table = load_checkup_questionnaire(country_code(country))
    if not table:
        return
    category = [_concept("hl7-observation-category", table["category"], lang)]
    for rule in table["items"].values():
        values = [
            _concept(str(rule["answer_system"]), str(code), lang) for code in (rule.get("answers") or {}).values()
        ]
        item = _concept(str(table["item_code_system"]), str(rule["code"]), lang)
        _answered(emit, lang, item, values, category)


def providers() -> tuple[Callable[[Emit, str, str], None], ...]:
    """The providers of this module, in the order the release catalog runs them."""
    return (
        _orders_and_reports,
        _portable_medical_orders,
        _newborn_and_procedure_reports,
        _imaging_and_microbiology_reports,
        _encounters,
        _relationships,
        _composition_types,
        _body_sites_routes_reactions,
        _observation_values,
    )
