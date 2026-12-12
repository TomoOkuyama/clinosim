"""Builds the FHIR social-history Observation of a patient's long-term-care need level (要介護度) for Japan.

The level comes from the patient record (set by the care-level module) and uses the Japanese long-term-care code
system of the Ministry of Health, Labour and Welfare.

Extracted from the former _fhir_sdoh.py (PR2 G2 SDOH integrity refactor,
2026-06-24) for single-responsibility separation. care_level uses a
custom JP code system (jp-care-level, MHLW 介護保険 区分) and has a
different shape from the LOINC-keyed smoking/alcohol observations, so
it deserves its own file.

Data source: ctx.record.care_level (set by clinosim/modules/care_level/
enricher during post-records pass for JP patients only).
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import get_system_uri
from clinosim.codes import lookup as code_lookup
from clinosim.codes.loinc import loinc_for
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import _sdoh_effective_datetime
from clinosim.modules.output.fhir_r4.lib.common import _social_category, display_entry, dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

# === Issue #854 Bucket A row 4 (PR-obs-standalone): opaque care-level id ===
# Structural key = pre-#854 id body (patient id).
# Issue #909: salt hash input with observation-key kind so ``.id`` diverges
# from ``Patient.id`` (which hashes ``patient_id`` unsalted).
_CARE_LEVEL_KEY_KIND = "care-level-observation-key"
CARE_LEVEL_ID_PREFIX = "carelevel-"
CARE_LEVEL_KEY_SYSTEM = structural_key_system(_CARE_LEVEL_KEY_KIND)


def _resolve_care_level_id(structural_key: str) -> str:
    return derive_opaque_id(CARE_LEVEL_ID_PREFIX, f"{_CARE_LEVEL_KEY_KIND}:{structural_key}")


# Issue #733: LOINC observation-identifier for the care-level Observation.
# Selection rationale is in clinosim/codes/data/loinc.yaml (entry 80391-6).
_CARE_LEVEL_LOINC = loinc_for("care_level", "level_of_care")


def _bb_care_level(ctx: BundleContext) -> list[dict]:
    """JP 要介護度 (long-term-care need level) social-history Observation."""
    code = ctx.record.get("care_level") or ""
    if not code:
        return []
    lang = lang_for(ctx.country)
    text = t("fhir_emit_text.long_term_care_need_level", lang_for(ctx.country))
    # C2-10: derive effectiveDateTime from earliest
    # encounter admission (mirrors _fhir_smoking_alcohol._sdoh_effective_datetime
    # pattern from C1-12). Care-level is patient-level SDOH, so tying it to the
    # first encounter is appropriate as a proxy for when the level was recorded.
    effective_dt = _sdoh_effective_datetime(ctx)
    _cl_structural_key = ctx.patient_id
    o: dict[str, Any] = {
        "resourceType": "Observation",
        "id": _resolve_care_level_id(_cl_structural_key),
        "identifier": [wrap_as_identifier(_cl_structural_key, CARE_LEVEL_KEY_SYSTEM)],
        # chain #2: JP Core Observation_Common profile.
        **profile_meta("Observation", ctx.country),
        "status": "final",
        "category": _social_category(ctx.country),
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": _CARE_LEVEL_LOINC,
                    **display_entry(code_lookup("loinc", _CARE_LEVEL_LOINC, "en")),
                }
            ],
            "text": text,
        },
        "subject": patient_ref(ctx.patient_id),
        "valueCodeableConcept": dual_slot_concept("jp-care-level", code, lang),
    }
    if effective_dt:
        o["effectiveDateTime"] = effective_dt
    return [o]
