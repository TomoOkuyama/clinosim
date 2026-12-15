"""Build the FHIR FamilyMemberHistory resources: the illnesses recorded for the patient's relatives.

It is registered in the builder registry like every other resource builder (decision AD-56).
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri, system_key_for
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import map_family_history_code
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.lib.common import build_diagnosis_codeable_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)

# === Issue #854 Bucket C (PR-family-member-history): opaque FMH.id ===
# Structural key = pre-#854 id body `{patient_id}-{i:02d}` (`fmh-`
# prefix stripped); post-#854 every `.id` is `fmh-<12hex>` (16 chars,
# fixed). Stand-alone (no cross-ref cascade). Compound key round-trips
# on `.identifier[]` under FAMILY_MEMBER_HISTORY_KEY_SYSTEM.
FAMILY_MEMBER_HISTORY_ID_PREFIX = "fmh-"
FAMILY_MEMBER_HISTORY_KEY_SYSTEM = structural_key_system("family-member-history-key")


# SNOMED CT 160266009, situation "No relevant family history" (registered in
# codes/data/snomed-ct.yaml, verified via tx.fhir.org $lookup).
NO_FAMILY_HISTORY_SNOMED = "160266009"


def _resolve_family_member_history_id(structural_key: str) -> str:
    """Return the opaque FHIR FamilyMemberHistory.id from a structural key.

    Shape: ``fmh-{sha256(structural_key)[:12]}`` = 16 chars, fixed.
    """
    return derive_opaque_id(FAMILY_MEMBER_HISTORY_ID_PREFIX, structural_key)


def _build_relationship_codeable(rel: str, lang: str) -> dict[str, Any]:
    """Build FamilyMemberHistory.relationship as a fully-populated CodeableConcept.

    Issue #360 G2 (iris4h-ai feedback 2026-07-22): the previous emission had
    ``coding[0].display`` set to the target-language string (e.g. "父" for
    JP). On JP output that Japanese display was subsequently stripped by
    ``_strip_japanese_display_on_english_only_systems`` (v3-RoleCode is
    listed under ``http://terminology.hl7.org/`` prefix, which is treated
    as an English-only CS), leaving both ``display`` and ``text`` empty —
    the UI had no human-readable label to render.

    This helper emits the FHIR-canonical two-slot pattern:

    * ``coding[0].display`` = English canonical (survives the strip walker
      because "Father"/"Mother"/"Sibling" contain no CJK characters).
    * ``text`` = target-language string ("父"/"母"/"兄弟姉妹" for JP;
      identical to the English display for US, so it is omitted there to
      avoid duplication).

    v3-RoleCode publishes English labels only, so this pattern is the
    only way to give a JP UI a JP label without violating the
    English-only-CS invariant. Sibling helpers should follow the same
    pattern for other English-only-CS CodeableConcepts (Issue #360
    tracking).
    """
    # Issue #2764: displays come from the v3-RoleCode registry.
    en_display = registry_display("hl7-v3-rolecode", rel, "en") or rel
    target_display = registry_display("hl7-v3-rolecode", rel, lang) or en_display
    result: dict[str, Any] = {
        "coding": [
            {
                "system": get_system_uri("hl7-v3-rolecode"),
                "code": rel,
                "display": en_display,
            }
        ]
    }
    # Only emit `text` when it adds information beyond the English display
    # (i.e. on non-English locales). US output keeps the leaner shape.
    if target_display and target_display != en_display:
        result["text"] = target_display
    return result


def _resolve_family_history_code(code: str, country: str) -> str:
    """Family-history-context-aware code translation
    (``locale.loader.map_family_history_code``, shared with the narrative
    family history — Issue #2994): keeps E11 → E11.9 and I64 → I63.9
    corrections while preserving I63 (relative's cerebral infarction)."""
    return map_family_history_code(code, country)


def _build_no_known_condition_codeable(lang: str) -> dict[str, Any]:
    """CodeableConcept stating "no significant family history" (Issue #3356).

    SNOMED CT is English-only here, so the English display stays in
    ``coding[0].display`` and the target-language label goes in ``text``
    (same dual-slot pattern as the relationship, Issue #360).
    """
    en_display = registry_display("snomed-ct", NO_FAMILY_HISTORY_SNOMED, "en") or NO_FAMILY_HISTORY_SNOMED
    target_display = snomed_text(NO_FAMILY_HISTORY_SNOMED, lang) or en_display
    result: dict[str, Any] = {
        "coding": [
            {
                "system": get_system_uri("snomed-ct"),
                "code": NO_FAMILY_HISTORY_SNOMED,
                "display": en_display,
            }
        ]
    }
    if target_display != en_display:
        result["text"] = target_display
    return result


def _bb_family_history(ctx: BundleContext) -> list[dict]:
    """Build FHIR FamilyMemberHistory from CIF family_history (v3-RoleCode + ICD).

    One resource per relative; patient-scoped id so the write-time de-dup keeps a
    single copy across the patient's encounters. FamilyMemberHistory.sex is omitted
    (optional) to avoid a hardcoded gender system URI.
    """
    fams = ctx.record.get("family_history") or []
    if not fams:
        return []
    lang = lang_for(ctx.country)
    icd_system_key = system_key_for("diagnosis", ctx.country)
    out: list[dict] = []
    for i, fam in enumerate(fams):
        rel = _get(fam, "relationship", "")
        _fmh_structural_key = f"{ctx.patient_id}-{i:02d}"
        res: dict[str, Any] = {
            "resourceType": "FamilyMemberHistory",
            "id": _resolve_family_member_history_id(_fmh_structural_key),
            "identifier": [wrap_as_identifier(_fmh_structural_key, FAMILY_MEMBER_HISTORY_KEY_SYSTEM)],
            "status": "completed",
            "patient": patient_ref(ctx.patient_id),
            "relationship": _build_relationship_codeable(rel, lang),
            "deceasedBoolean": bool(_get(fam, "deceased", False)),
        }
        # Apply the locale diagnosis map (fix): family_history condition
        # codes are internal WHO / category codes (e.g. E11 = "Type 2 diabetes mellitus"
        # header, I64 = WHO-only Stroke NOS). For US, non-billable / WHO-only codes
        # must fold to a billable CM leaf (E11 → E11.9, I64 → I63.9); for JP, the map
        # is identity for WHO codes. Sibling of _fhir_conditions which already applies
        # this pattern. Without the map, code_lookup's prefix-child fallback silently
        # returns the wrong display (e.g. E11 → "with ketoacidosis without coma").
        #
        # Personal-history Z-code targets in the map (e.g. I63 → Z86.73 "Personal
        # history of TIA/cerebral infarction") are semantically wrong for a family
        # member — FamilyMemberHistory.condition.code means "the condition in the
        # relative," not the patient's personal history. Fall back to the original
        # code when the map target is a Z-code so the display resolves to the
        # actual disease (I63 → "Cerebral infarction").
        # C5-15: FamilyMemberHistory.condition[].onsetString.
        # CIF family_history has no per-condition onset data (relatives are
        # patient-reported). Emit an "詳細不明" / "unknown" onsetString so the
        # field is populated per JP Core FamilyMemberHistory recommendation.
        _onset_unknown = t("family_history_fhir.onset_unknown", lang)
        conditions = [
            {
                "code": build_diagnosis_codeable_concept(
                    _resolve_family_history_code(code, ctx.country),
                    icd_system_key,
                    ctx.country,
                ),
                "onsetString": _onset_unknown,
            }
            for code in _get(fam, "condition_codes", []) or []
        ]
        if conditions:
            res["condition"] = conditions
        else:
            # Issue #3356: a relative with no sampled condition means the
            # history was taken and nothing notable was found (the narrative
            # family-history section says the same). FHIR R4 has no "none"
            # element: condition.code is 1..1 and dataAbsentReason means "not
            # available", so state it as a coded situation concept.
            res["condition"] = [{"code": _build_no_known_condition_codeable(lang)}]
        out.append(res)
    return out
