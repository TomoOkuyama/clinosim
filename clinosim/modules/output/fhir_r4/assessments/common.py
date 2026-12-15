"""What the assessment builders share: the visit being assessed and the resource shells.

In plain terms: every questionnaire and every pregnancy question is asked at one
encounter, of one patient, by that encounter's physician. :class:`Visit` gathers
those facts from the CIF record; :func:`observation` and :func:`coded` write the
FHIR pieces the same way for every assessment, so the Observations of a form all
carry the same patient, encounter, performer, time and form reference.

No random number is drawn here; the builders that need a choice use the
``sha_*`` hash draws of ``clinosim.determinism``, keyed by patient or encounter id.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from clinosim.age_bands import age_in_years
from clinosim.codes import display as registry_display
from clinosim.codes import system_key_for_uri
from clinosim.codes.valuesets import iter_chronic_codes
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.assessments.data import load_assessments
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import display_entry, dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

__all__ = [
    "ASSESSMENT_KEY_SYSTEM",
    "Visit",
    "coded",
    "is_us_core",
    "observation",
    "visits_of",
]

ASSESSMENT_KEY_SYSTEM = structural_key_system("health-assessment-key")


def is_us_core(ctx: BundleContext) -> bool:
    """True when the country's output applies US Core (the assessments are US only)."""
    return country_profile(ctx.country).uses("us_core")


@dataclass(frozen=True)
class Visit:
    """One encounter of the record, with the patient facts the assessments read."""

    patient_id: str
    encounter_id: str
    encounter_type: str
    start: str
    performer: str
    age: int | None
    sex: str
    insurance_type: str
    chronic_codes: tuple[str, ...]
    chronic: tuple[Any, ...]
    visit_condition_id: str
    record: dict[str, Any]

    def is_wellness(self) -> bool:
        """True when the visit is a wellness visit (the yearly checkup or a school-age well-child visit)."""
        return self.visit_condition_id in load_assessments().visits.wellness_visit_condition_ids


def visits_of(ctx: BundleContext) -> list[Visit]:
    """The encounters of the record that have an id and a start, as :class:`Visit` objects."""
    record = ctx.record
    patient = _o(record, "patient", {}) or {}
    patient_id = str(_o(patient, "patient_id", "") or ctx.patient_id)
    chronic = tuple(_o(patient, "chronic_conditions", []) or [])
    event = _o(record, "condition_event", {}) or {}
    out: list[Visit] = []
    for enc in _o(record, "encounters", []) or []:
        encounter_id = str(_o(enc, "encounter_id", "") or "")
        start = _o(enc, "admission_datetime", None)
        if not encounter_id or not start:
            continue
        started = to_fhir_datetime(start)
        age = age_in_years(_o(patient, "date_of_birth", None), started[:10])
        if age is None:
            raw = _o(patient, "age", None)
            age = int(raw) if isinstance(raw, (int, float)) else None
        out.append(
            Visit(
                patient_id=patient_id,
                encounter_id=encounter_id,
                encounter_type=str(_o(enc, "encounter_type", "") or ""),
                start=started,
                performer=str(_o(enc, "attending_physician_id", "") or ""),
                age=age,
                sex=str(_o(patient, "sex", "") or ctx.patient_sex or ""),
                insurance_type=str(_o(patient, "insurance_type", "") or ""),
                chronic_codes=tuple(iter_chronic_codes(chronic)),
                chronic=chronic,
                visit_condition_id=str(_o(event, "visit_condition_id", "") or ""),
                record=record,
            )
        )
    return out


def coded(ctx: BundleContext, system: str, code: str, *, text: str | None = None) -> dict[str, Any]:
    """A CodeableConcept for ``code`` of the registry system ``system``, labelled in the country's language."""
    return dual_slot_concept(system, code, lang_for(ctx.country), text=text)


def category(key: str) -> dict[str, Any]:
    """The Observation.category entry called ``key`` in the YAML ``categories`` block."""
    entry = load_assessments().categories[key]
    system_key = system_key_for_uri(entry.system)
    shown = entry.display or (registry_display(system_key, entry.code) if system_key else "") or ""
    return {"coding": [{"system": entry.system, "code": entry.code, **display_entry(shown)}]}


def observation(
    visit: Visit,
    ctx: BundleContext,
    *,
    key: str,
    profile: str,
    categories: list[str],
    code: dict[str, Any],
    value: dict[str, Any],
    derived_from: str = "",
    members: list[str] | None = None,
) -> dict[str, Any]:
    """An Observation of ``visit``: id, identifier, profile, categories, code, value and links.

    Args:
        key: stable key of this Observation (``<kind>|<encounter id>|<item>``); the id is its hash.
        profile: the variant name in ``fhir-profiles-us-core.yaml`` (for example ``Observation/PregnancyStatus``).
        categories: keys of the YAML ``categories`` block, in the order written.
        code: the Observation.code CodeableConcept.
        value: the ``value[x]`` entry, for example ``{"valueInteger": 7}``.
        derived_from: id of the QuestionnaireResponse the answer was read from, when there is one.
        members: ids of Observations this one groups (a panel).
    """
    obs: dict[str, Any] = {
        "resourceType": "Observation",
        "id": derive_opaque_id("sa-", key),
        **profile_meta(profile, ctx.country, "us_core"),
        "identifier": [wrap_as_identifier(key, ASSESSMENT_KEY_SYSTEM)],
        "status": "final",
        "category": [category(c) for c in categories],
        "code": code,
        "subject": patient_ref(visit.patient_id),
        "encounter": encounter_ref(visit.encounter_id),
        "effectiveDateTime": visit.start,
    }
    if visit.performer:
        obs["performer"] = [{"reference": f"Practitioner/{visit.performer}"}]
    obs.update(value)
    if members:
        obs["hasMember"] = [{"reference": f"Observation/{m}"} for m in members]
    if derived_from:
        obs["derivedFrom"] = [{"reference": f"QuestionnaireResponse/{derived_from}"}]
    return obs
