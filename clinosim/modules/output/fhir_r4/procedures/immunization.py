"""FHIR R4 Immunization builder (CVX-coded vaccine history (YJ-coded in JP)).

Builds FHIR Immunization resources (not Observation; resource type
distinct) from CIF ImmunizationRecord entries. Extracted from
fhir_r4/labs/observations.py in PR3 (AD-55 Module Foundation Refactor final
piece). The ctx-taking builder imports the shared BundleContext from
_fhir_common, so this module never imports back through the adapter
(no cycle).
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import get_system_uri
from clinosim.codes import lookup as code_lookup
from clinosim.codes.snomed import snomed_for
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.immunization.engine import (
    records_vaccines_with_yj,
    vaccine_administration,
    vaccine_program,
    vaccine_yj,
)
from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, system_coding
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    immunization_occurrences,
    immunization_structural_key,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

# === Issue #854 Bucket C (PR-immunization): opaque Immunization.id ===
# Structural key = `{patient_id}-{vaccine}-{date}` (Issue #4391);
# post-#854 every `.id` is `imm-<12hex>` (16 chars, fixed).
# Immunization is stand-alone (no cross-ref cascade). The compound key
# round-trips on `.identifier[]` under IMMUNIZATION_KEY_SYSTEM.
IMMUNIZATION_ID_PREFIX = "imm-"
IMMUNIZATION_KEY_SYSTEM = structural_key_system("immunization-key")


# Issue #3660: the reason text of a dose by its program (``engine.vaccine_program``).
_PROGRAM_PHRASE = {
    "routine": "immunization_fhir.vaccination_routine",
    "voluntary": "immunization_fhir.vaccination_voluntary",
}


def _resolve_immunization_id(structural_key: str) -> str:
    """Return the opaque FHIR Immunization.id from a structural key.

    Shape: ``imm-{sha256(structural_key)[:12]}`` = 16 chars, fixed.
    """
    return derive_opaque_id(IMMUNIZATION_ID_PREFIX, structural_key)


def _match_immunization_encounter(imm: Any, encounters: list) -> str:
    """Best-effort match of an immunization to its administering encounter.

    Issue #1184 F4 / #1186 F6: 100% of `Immunization.encounter` slots were
    blank because ``ImmunizationRecord`` has no ``encounter_id`` field.
    The immunization scheduler runs independently of the encounter loop,
    so wire the link at emit time by matching:
      1. ``occurrence_date`` == encounter admission date, AND
      2. the encounter is a vaccination-purpose visit (chief_complaint
         mentions vaccination / immunization / 予防接種, or the encounter
         type is pediatric_visit).

    Returns the CIF encounter_id of the first match, or an empty string
    when no encounter on that day plausibly administered the vaccine.
    """
    if not encounters:
        return ""
    occ = get_attr_or_key(imm, "occurrence_date", None)
    if occ is None:
        return ""
    # Normalize to date for comparison.
    occ_date = occ if hasattr(occ, "day") else None
    if occ_date is None:
        return ""
    # #1184 F4 / #1186 F6 follow-up (S104 verify): the original hint set
    # missed common US EN chief_complaint variants like "Kindergarten
    # booster" / "Well-child visit" / "Booster shot". Broaden the hint
    # list to cover both locales' typical scheduler emissions.
    _vaccine_cc_hints = (
        "予防接種",
        "vaccination",
        "vaccine",
        "immunization",
        "well-child",
        "well child",
        "kindergarten booster",
        "kindergarten entry",
        "booster shot",
        "booster:",
    )
    _same_day: list = []
    for enc in encounters:
        adm = get_attr_or_key(enc, "admission_datetime", None)
        if adm is None:
            continue
        adm_date = adm.date() if hasattr(adm, "date") else adm
        if adm_date != occ_date:
            continue
        _same_day.append(enc)
        cc = get_attr_or_key(enc, "chief_complaint_ja", "") or get_attr_or_key(enc, "chief_complaint", "") or ""
        cc_l = str(cc).lower()
        if any(h in cc_l or h in cc for h in _vaccine_cc_hints):
            return get_attr_or_key(enc, "encounter_id", "") or ""
    # Broader fallback: when a same-day pediatric_visit exists but no
    # keyword matched (chief_complaint may be a specific vaccination-day
    # phrase like the CVX display), route to the pediatric encounter
    # rather than emit a blank Immunization.encounter. Adult vaccinations
    # keep the strict keyword gate above.
    for enc in _same_day:
        enc_type = str(get_attr_or_key(enc, "encounter_type", "") or "").lower()
        if enc_type == "outpatient":
            # Only bind when the encounter is a pediatric well-child /
            # vaccination category — infer from service_line or the
            # presence of "小児" / "pediatric" in the chief_complaint.
            cc = get_attr_or_key(enc, "chief_complaint_ja", "") or get_attr_or_key(enc, "chief_complaint", "") or ""
            cc_l = str(cc).lower()
            if "小児" in cc or "pediatric" in cc_l or "kindergarten" in cc_l or "well-child" in cc_l:
                return get_attr_or_key(enc, "encounter_id", "") or ""
    return ""


def _bb_immunizations(ctx: BundleContext) -> list[dict]:
    """Build FHIR Immunization resources from CIF immunizations (CVX codes, AD-30/AD-56).

    Each ImmunizationRecord in ctx.record["immunizations"] maps to one FHIR Immunization.
    Display text is resolved via lookup("cvx", code, lang); never emitted as display == code.
    US output contains no Japanese characters; JP output uses Japanese display when available.
    """
    lang = lang_for(ctx.country)
    out: list[dict] = []
    birth_date = (ctx.patient_data or {}).get("date_of_birth")
    encounters = ctx.record.get("encounters", []) or []

    immunizations = ctx.record.get("immunizations") or []
    ranks = immunization_occurrences(immunizations)
    for i, imm in enumerate(immunizations):
        cvx = get_attr_or_key(imm, "vaccine_cvx", "")
        occurrence = get_attr_or_key(imm, "occurrence_date", "")
        status = get_attr_or_key(imm, "status", "completed")
        primary_source = get_attr_or_key(imm, "primary_source", True)

        if not cvx:
            continue

        display = code_lookup("cvx", cvx, lang)
        # Issue #4978: a country that records its vaccines with YJ drug codes (JP) emits only the YJ coding
        # (display = the official Japanese name) with the vaccine's Japanese name in ``text``; a vaccine
        # without a YJ code there is text only. Every other country keeps the CVX coding.
        yj = vaccine_yj(ctx.country, cvx)
        vaccine_code: dict[str, Any]
        if yj:
            vaccine_code = dual_slot_concept("yj", yj, lang, text=display if display and display != cvx else None)
        elif records_vaccines_with_yj(ctx.country):
            vaccine_code = {"text": display} if display and display != cvx else {}
        else:
            coding: dict[str, Any] = {"system": get_system_uri("cvx"), "code": cvx}
            # Issue #3026: CVX is English-only; the coding keeps the English
            # display and the localized name goes in ``text``.
            display_en = code_lookup("cvx", cvx, "en")
            if display_en and display_en != cvx:
                coding["display"] = display_en
            vaccine_code = {"coding": [coding]}
            if display and display != cvx:
                vaccine_code["text"] = display

        # occurrence_date may be a date object or ISO string; normalize via FP-UNIFY-2 helper
        occ_str = to_fhir_datetime(occurrence)

        _imm_structural_key = immunization_structural_key(imm, ctx.patient_id, i, occurrence=ranks[i])
        resource: dict[str, Any] = {
            "resourceType": "Immunization",
            "id": _resolve_immunization_id(_imm_structural_key),
            "identifier": [wrap_as_identifier(_imm_structural_key, IMMUNIZATION_KEY_SYSTEM)],
            # Chain #2: JP Core Immunization profile.
            **profile_meta("Immunization", ctx.country),
            "status": status,
            "vaccineCode": vaccine_code,
            "patient": patient_ref(ctx.patient_id),
            "occurrenceDateTime": occ_str,
            # C5-13: Immunization.recorded (0..1) —
            # timestamp of registry entry. Defaults to occurrence_date for
            # historical entries (JP 予防接種台帳 practice: recorded on the
            # day of administration for real-time entry). Distinct from
            # occurrenceDateTime for future workflow support where recorded
            # differs from performed (e.g. late data entry).
            "recorded": occ_str,
            "primarySource": primary_source,
        }
        # Issue #1184 F4 / #1186 F6: link Immunization to the vaccination
        # encounter that administered it. Emit only when a source ID is
        # found — silence beats a fabricated reference (AD-30).
        # CIF-level align (#1197 verify 2nd pass): `ImmunizationRecord.
        # encounter_id` is now populated by the immunization enricher's
        # `_align_to_encounters` post-generation pass. Prefer that
        # explicit id; the emit-time keyword bridge remains as fallback
        # for CIFs where the alignment couldn't find a nearby encounter.
        matched_enc = get_attr_or_key(imm, "encounter_id", "") or ""
        if not matched_enc:
            matched_enc = _match_immunization_encounter(imm, encounters)
        if matched_enc:
            resource["encounter"] = encounter_ref(matched_enc)
        # C1-19: FHIR R4 requires statusReason when
        # Immunization.status is "not-done". Use v3-ActReason PATOBJ
        # ("patient objection") since clinosim samples refusals rather than
        # medical contraindications; expand YAML → statusReason mapping when
        # the CIF gains an authored reason.
        if status == "not-done":
            # C2-28: display resolved via codes/data/
            # hl7-v3-actreason.yaml — was en-only hardcoded string.
            lang = lang_for(ctx.country)
            resource["statusReason"] = {
                "coding": [system_coding("hl7-v3-actreason", "PATOBJ", lang)],
                "text": t("immunization_fhir.patient_refused", lang),
            }
        # C3-05: reasonCode is universal — vaccination
        # is always the reason. text-only per AD-30 (no fabricated coding).
        # Issue #3660: the JP program (定期接種 / 任意接種) of the vaccine at the
        # age given; every other country keeps "routine".
        _age_months = age_in_completed_months(birth_date, occurrence)
        _program = vaccine_program(ctx.country, cvx, None if _age_months is None else _age_months // 12)
        resource["reasonCode"] = [
            {
                "text": t(_PROGRAM_PHRASE[_program], lang),
            }
        ]
        # Issue #917: pediatric-series entries carry a dose_number (1..N).
        # Emit as Immunization.protocolApplied[0].doseNumberPositiveInt so
        # consumers can distinguish dose 3 of DTaP-IPV from dose 1 of MR
        # without inferring from the CVX code alone. Adult vaccines
        # (dose_number=None) omit the field, preserving the existing
        # single-dose emit shape.
        dose_num = get_attr_or_key(imm, "dose_number", None)
        if isinstance(dose_num, int) and dose_num > 0:
            resource["protocolApplied"] = [{"doseNumberPositiveInt": dose_num}]
        # RM-3: lot_number + administered_by now populated in CIF
        # (nurse roster-based). Emit only when present — no fabrication.
        lot = get_attr_or_key(imm, "lot_number", "") or ""
        if lot:
            resource["lotNumber"] = lot
        admin_by = get_attr_or_key(imm, "administered_by", "") or ""
        # Issue #2628: only a dose given at this hospital has one of its staff
        # as performer; a reported dose states where the record came from.
        if not primary_source:
            resource["reportOrigin"] = dual_slot_concept("hl7-immunization-origin", "record", lang)
        elif admin_by:
            resource["performer"] = [
                {
                    "actor": {"reference": f"Practitioner/{admin_by}"},
                }
            ]
        # Issue #3005: the vaccine's own route, site and dose from the
        # country's schedule (`administration` / `administration_sites`):
        # e.g. rotavirus oral with no site, BCG percutaneous on the upper arm,
        # infant IM doses in the thigh. Omitted for not-done entries and for a
        # vaccine the schedule does not list (no fabricated mechanics).
        given = (
            vaccine_administration(ctx.country, cvx, age_in_completed_months(birth_date, occurrence))
            if status != "not-done"
            else None
        )
        if given is not None:
            route_code = snomed_for("route", given.route)
            if route_code:
                resource["route"] = dual_slot_concept("snomed-ct", route_code, lang)
            if given.site:
                resource["site"] = dual_slot_concept("snomed-ct", given.site, lang)
            if given.dose_ml is not None:
                resource["doseQuantity"] = ucum_quantity(given.dose_ml, "mL")
        out.append(resource)

    return out
