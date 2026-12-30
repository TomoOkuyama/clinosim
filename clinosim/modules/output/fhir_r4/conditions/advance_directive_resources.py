"""FHIR resources of a patient's advance directives, preferences and portable medical orders.

In plain terms: for a US patient this writes the documents and notes that say what
care the patient wants. A patient may have a living will or health care power of
attorney (a US Core ADI DocumentReference), a POLST form or a do-not-resuscitate order
(also an ADI DocumentReference, plus a portable-medical-order ServiceRequest in the stay
the order applies to), a recorded treatment preference, a recorded care experience
preference, and a note that says whether the patient has an advance directive (the US
Core ADI documentation Observation). Which of them exist, when, and what they say comes
from ``advance_directive.py``; this module only builds the resources. US output only.

The DocumentReferences and Observations are patient-level: every record of a patient
builds the same resource with the same id, so the export keeps one. The ServiceRequest
belongs to the stay it orders.

No-drop and reference invariants:
  patient + kind               -> DocumentReference.id (``adi-`` + hash) and identifier
  the documents of the patient -> ADI Observation ``workflow-supportingInfo``, preference ``derivedFrom``
  the order document           -> ServiceRequest.reasonReference
  attending of the stay        -> DocumentReference.author / ServiceRequest.requester
  the stay of the order        -> DocumentReference.context.encounter / ServiceRequest.encounter
"""

from __future__ import annotations

import base64
from typing import Any

from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.conditions.advance_directive import (
    DirectiveFacts,
    DirectivePlan,
    GeneralDirective,
    OrderDirective,
    load_advance_directives,
    plan_for_patient,
    record_stance_class,
)
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import tz_suffix_for_country
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.next_change import report

__all__ = [
    "ADI_DOCUMENT_ID_PREFIX",
    "ATTESTER_EXTENSION_URL",
    "SUPPORTING_INFO_EXTENSION_URL",
    "_bb_advance_directives",
    "_bb_portable_medical_orders",
    "adi_document_id",
    "plan_of",
]

ADI_DOCUMENT_ID_PREFIX = "adi-"
ADI_OBSERVATION_ID_PREFIX = "adiobs-"
TREATMENT_PREFERENCE_ID_PREFIX = "txpref-"
CARE_EXPERIENCE_ID_PREFIX = "careexp-"
PMO_ID_PREFIX = "pmo-"
ADI_DOCUMENT_KEY_SYSTEM = structural_key_system("advance-directive-document-key")
ADI_OBSERVATION_KEY_SYSTEM = structural_key_system("advance-directive-observation-key")
TREATMENT_PREFERENCE_KEY_SYSTEM = structural_key_system("treatment-intervention-preference-key")
CARE_EXPERIENCE_KEY_SYSTEM = structural_key_system("care-experience-preference-key")
PMO_KEY_SYSTEM = structural_key_system("portable-medical-order-key")

# URLs quoted from the hl7.fhir.us.core#9.0.0 examples and StructureDefinitions.
ATTESTER_EXTENSION_URL = "http://hl7.org/fhir/5.0/StructureDefinition/extension-DocumentReference.attester"
SUPPORTING_INFO_EXTENSION_URL = "http://hl7.org/fhir/StructureDefinition/workflow-supportingInfo"
_ATTESTATION_MODE_SYSTEM = "http://hl7.org/fhir/composition-attestation-mode"

# LOINC codes the builders name (all registered in codes/data/loinc.yaml).
_ADI_CATEGORY_LOINC = "42348-3"
_ADI_COMPLETED_LOINC = "45473-6"
_TREATMENT_PREFERENCE_LOINC = "75773-2"
_CARE_EXPERIENCE_LOINC = "95541-9"
_PMO_CATEGORY_LOINC = "100822-6"
# The Yes / No answers of the ADI documentation Observation (SNOMED CT).
_ADI_ANSWER_SNOMED = {"yes": "373066001", "no": "373067005"}


def _is_us_core(ctx: BundleContext) -> bool:
    return country_profile(ctx.country).uses("us_core")


def plan_of(ctx: BundleContext) -> DirectivePlan | None:
    """The plan of the patient of ``ctx``: from the export's per-patient facts, or from this
    record alone when the bundle is built without them (a single-record caller)."""
    facts = ctx.directive_facts
    if facts is None:
        facts = DirectiveFacts()
        facts.add_record(ctx.record)
    return plan_for_patient(facts)


def adi_document_id(patient_id: str, which: str) -> str:
    """Opaque ``DocumentReference.id`` of the patient's ``which`` document (``general`` or
    ``order``): ``adi-`` and 12 hex characters of the SHA-256 of ``adi-{patient_id}-{which}``."""
    return derive_opaque_id(ADI_DOCUMENT_ID_PREFIX, _document_key(patient_id, which))


def _document_key(patient_id: str, which: str) -> str:
    return f"adi-{patient_id}-{which}"


def _patient_key(prefix: str, patient_id: str) -> str:
    return f"{prefix}-{patient_id}"


def _stamp(value: str, ctx: BundleContext) -> str:
    """A CIF date-time (naive local time) as a FHIR ``dateTime`` / ``instant`` with the
    country's time-zone suffix; the seconds are always present."""
    naive = str(value).replace(" ", "T")[:19]
    if naive.count(":") == 1:
        naive += ":00"
    return naive + tz_suffix_for_country(ctx.country)


def _render(template: str, plan: DirectivePlan, date_text: str) -> str:
    patient = plan.name or "the patient"
    agent = plan.agent or "the person named as emergency contact"
    return " ".join(template.format(patient=patient, agent=agent, date=date_text).split())


def _attestation(mode: str, party: dict[str, str], when: str) -> dict[str, Any]:
    return {
        "url": ATTESTER_EXTENSION_URL,
        "extension": [
            {"url": "mode", "valueCodeableConcept": {"coding": [{"system": _ATTESTATION_MODE_SYSTEM, "code": mode}]}},
            {"url": "time", "valueDateTime": when},
            {"url": "party", "valueReference": party},
        ],
    }


def _practitioner(staff_id: str) -> dict[str, str]:
    return {"reference": f"Practitioner/{staff_id}"}


def _document(
    plan: DirectivePlan, which: str, loinc: str, text: str, date_value: str, ctx: BundleContext
) -> dict[str, Any]:
    lang = lang_for(ctx.country)
    when = _stamp(date_value, ctx)
    key = _document_key(plan.patient_id, which)
    resource: dict[str, Any] = {
        "resourceType": "DocumentReference",
        "id": derive_opaque_id(ADI_DOCUMENT_ID_PREFIX, key),
        **profile_meta("DocumentReference/AdvanceDirective", ctx.country, "us_core"),
        "identifier": [wrap_as_identifier(key, ADI_DOCUMENT_KEY_SYSTEM)],
        "status": "current",
        "docStatus": "final",
        "type": dual_slot_concept("loinc", loinc, lang),
        "category": [dual_slot_concept("loinc", _ADI_CATEGORY_LOINC, lang)],
        "subject": patient_ref(plan.patient_id),
        "date": when,
        "content": [
            {
                "attachment": {
                    "contentType": "text/plain",
                    "language": lang,
                    "data": base64.b64encode(text.encode("utf-8")).decode("ascii"),
                    "title": dual_slot_concept("loinc", loinc, lang).get("text", ""),
                    "size": len(text.encode("utf-8")),
                }
            }
        ],
    }
    return resource


def _general_document(plan: DirectivePlan, general: GeneralDirective, ctx: BundleContext) -> dict[str, Any]:
    texts = load_advance_directives().texts
    template = {"living_will": texts.living_will, "hcpoa": texts.hcpoa, "general": texts.general}[general.text_key]
    resource = _document(plan, "general", general.loinc, _render(template, plan, general.date[:10]), general.date, ctx)
    # Written and signed by the adult patient.
    resource["author"] = [patient_ref(plan.patient_id)]
    resource["extension"] = [_attestation("personal", patient_ref(plan.patient_id), _stamp(general.date, ctx))]
    return resource


def _order_document(plan: DirectivePlan, order: OrderDirective, ctx: BundleContext) -> dict[str, Any]:
    texts = load_advance_directives().texts
    template = (texts.polst if order.kind == "polst" else texts.dnr_order)[order.stance]
    resource = _document(plan, "order", order.loinc, _render(template, plan, order.date[:10]), order.date, ctx)
    resource["context"] = {"encounter": [encounter_ref(order.encounter_id)]}
    extensions: list[dict[str, Any]] = []
    if order.attending:
        resource["author"] = [_practitioner(order.attending)]
        extensions.append(_attestation("legal", _practitioner(order.attending), _stamp(order.date, ctx)))
    if plan.adult:
        extensions.append(_attestation("personal", patient_ref(plan.patient_id), _stamp(order.date, ctx)))
    if extensions:
        resource["extension"] = extensions
    return resource


def _author_ref(plan: DirectivePlan) -> dict[str, str] | None:
    """Who states a preference: the adult patient; for a child, the attending who records it."""
    if plan.adult:
        return patient_ref(plan.patient_id)
    return _practitioner(plan.first_attending) if plan.first_attending else None


def _preference_observation(
    plan: DirectivePlan,
    kind: str,
    prefix: str,
    key_system: str,
    category_code: str,
    loinc: str,
    value: str,
    date_value: str,
    ctx: BundleContext,
) -> dict[str, Any]:
    lang = lang_for(ctx.country)
    key = _patient_key(kind, plan.patient_id)
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": derive_opaque_id(prefix, key),
        **profile_meta(f"Observation/{kind}", ctx.country, "us_core"),
        "identifier": [wrap_as_identifier(key, key_system)],
        "status": "final",
        "category": [dual_slot_concept("us-core-category", category_code, lang)],
        "code": dual_slot_concept("loinc", loinc, lang),
        "subject": patient_ref(plan.patient_id),
        "effectiveDateTime": _stamp(date_value, ctx),
        "valueString": value,
    }
    author = _author_ref(plan)
    if author:
        resource["performer"] = [author]
    return resource


def _treatment_preference(plan: DirectivePlan, ctx: BundleContext) -> dict[str, Any] | None:
    if plan.preference_key is None:
        return None
    text = load_advance_directives().texts.treatment_preference[plan.preference_key]
    resource = _preference_observation(
        plan,
        "TreatmentInterventionPreference",
        TREATMENT_PREFERENCE_ID_PREFIX,
        TREATMENT_PREFERENCE_KEY_SYSTEM,
        "treatment-intervention-preference",
        _TREATMENT_PREFERENCE_LOINC,
        text,
        plan.preference_date,
        ctx,
    )
    # The preference states what the document of the same patient and date says.
    which = "order" if plan.order is not None else "general"
    if plan.order is not None or plan.general is not None:
        resource["derivedFrom"] = [{"reference": f"DocumentReference/{adi_document_id(plan.patient_id, which)}"}]
    return resource


def _care_experience(plan: DirectivePlan, ctx: BundleContext) -> dict[str, Any] | None:
    if plan.care_experience is None:
        return None
    return _preference_observation(
        plan,
        "CareExperiencePreference",
        CARE_EXPERIENCE_ID_PREFIX,
        CARE_EXPERIENCE_KEY_SYSTEM,
        "care-experience-preference",
        _CARE_EXPERIENCE_LOINC,
        plan.care_experience,
        plan.first_contact,
        ctx,
    )


def _adi_documentation(plan: DirectivePlan, ctx: BundleContext) -> dict[str, Any] | None:
    if plan.adi_answer is None:
        return None
    lang = lang_for(ctx.country)
    key = _patient_key("AdiDocumentation", plan.patient_id)
    when = _stamp(plan.adi_date, ctx)
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": derive_opaque_id(ADI_OBSERVATION_ID_PREFIX, key),
        **profile_meta("Observation/AdiDocumentation", ctx.country, "us_core"),
        "identifier": [wrap_as_identifier(key, ADI_OBSERVATION_KEY_SYSTEM)],
        "status": "final",
        "category": [dual_slot_concept("us-core-category", "observation-adi-documentation", lang)],
        "code": dual_slot_concept("loinc", _ADI_COMPLETED_LOINC, lang),
        "subject": patient_ref(plan.patient_id),
        "effectiveDateTime": when,
        "issued": when,
        "valueCodeableConcept": dual_slot_concept("snomed-ct", _ADI_ANSWER_SNOMED[plan.adi_answer], lang),
    }
    if plan.first_attending:
        resource["performer"] = [_practitioner(plan.first_attending)]
    supporting = [
        {
            "url": SUPPORTING_INFO_EXTENSION_URL,
            "valueReference": {"reference": f"DocumentReference/{adi_document_id(plan.patient_id, which)}"},
        }
        for which, present in (("general", plan.general), ("order", plan.order))
        if present is not None
    ]
    if supporting:
        resource["extension"] = supporting
    return resource


def _bb_advance_directives(ctx: BundleContext) -> list[dict]:
    """Advance-directive DocumentReferences and the preference / documentation Observations
    of the patient (US output only; each is written once per patient)."""
    if not _is_us_core(ctx):
        return []
    plan = plan_of(ctx)
    if plan is None:
        return []
    out: list[dict | None] = []
    if plan.general is not None:
        out.append(_general_document(plan, plan.general, ctx))
    if plan.order is not None:
        out.append(_order_document(plan, plan.order, ctx))
    out += [_adi_documentation(plan, ctx), _treatment_preference(plan, ctx), _care_experience(plan, ctx)]
    return [r for r in out if r is not None]


def _bb_portable_medical_orders(ctx: BundleContext) -> list[dict]:
    """The portable-medical-order ServiceRequest of this record's stay (US output only).

    The order document of the patient (POLST or do-not-resuscitate order) gives the stay an
    actionable CPR order when the stay's code status is of the same class as the document
    and the stay starts on or after the document. US Core: the derived order is only
    relevant to the encounter it is written in."""
    if not _is_us_core(ctx):
        return []
    plan = plan_of(ctx)
    if plan is None or plan.order is None:
        return []
    encounters = _o(ctx.record, "encounters", []) or []
    if not encounters:
        return []
    stay_class = record_stance_class(str(_o(ctx.record, "code_status", "") or ""))
    order_class = "full_code" if plan.order.stance == "full_code" else "not_full"
    admission = str(_o(encounters[0], "admission_datetime", "") or "")
    if stay_class != order_class or not admission or admission < plan.order.date:
        return []
    table = load_advance_directives()
    lang = lang_for(ctx.country)
    encounter_id = str(_o(encounters[0], "encounter_id", "") or "")
    attending = str(_o(encounters[0], "attending_physician_id", "") or "")
    discharge = str(_o(encounters[0], "discharge_datetime", "") or "")
    key = f"pmo-{encounter_id}"
    finished = bool(discharge) and (not ctx.snapshot_date or discharge[:10] <= ctx.snapshot_date)
    if discharge and not finished:
        report(ctx.patient_id, discharge)
    answer = table.stances[plan.order.stance].cpr_order_loinc_answer
    resource: dict[str, Any] = {
        "resourceType": "ServiceRequest",
        "id": derive_opaque_id(PMO_ID_PREFIX, key),
        **profile_meta("ServiceRequest/PortableMedicalOrder", ctx.country, "us_core"),
        "identifier": [wrap_as_identifier(key, PMO_KEY_SYSTEM)],
        "status": "completed" if finished else "active",
        "intent": "directive",
        "category": [
            dual_slot_concept("us-core-category", "PMO", lang),
            dual_slot_concept("loinc", _PMO_CATEGORY_LOINC, lang),
        ],
        "code": dual_slot_concept("loinc", answer, lang),
        "subject": patient_ref(plan.patient_id),
        "encounter": encounter_ref(encounter_id),
        "occurrencePeriod": {"start": _stamp(admission, ctx)},
        "authoredOn": _stamp(admission, ctx),
        "reasonReference": [{"reference": f"DocumentReference/{adi_document_id(plan.patient_id, 'order')}"}],
    }
    if attending:
        resource["requester"] = _practitioner(attending)
    return [resource]
