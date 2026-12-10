"""FHIR R4 CareTeam resource builder (Tier 1 #3 α-min-2 Task 11).

Emits 1 CareTeam per encounter. participant[] always starts with the
attending physician, followed by the primary nurse (when set), then the
multi-disciplinary members picked deterministically from the hospital
roster by encounter-id hash:
- a pharmacist on inpatient / emergency encounters;
- allied-health members (physical / occupational / speech therapist,
  dietitian, medical social worker, rehabilitation physician) on
  inpatient / icu / rehab_inpatient encounters, one per role present in
  the roster.

Fields sourced from Encounter (α-min-2 additions):
- attending_physician_id (existing, set by simulators)
- primary_nurse_id (set by nursing_enricher POST_ENCOUNTER order=94, "")

No-drop invariant (CIF → FHIR):
  encounter_id              -> CareTeam.id (CARE_TEAM_ID_PREFIX + enc_id)
  attending_physician_id    -> CareTeam.participant[0].member (Practitioner ref)
                               "UNKNOWN" placeholder when empty (surfaces via
                               reference integrity audit; mirrors Composition
                               α-min-1 adv-1 fix pattern)
  primary_nurse_id          -> CareTeam.participant[1].member (only when non-empty)
  admission_datetime        -> CareTeam.period.start
  discharge_datetime        -> CareTeam.period.end (omitted when None)
  patient_id                -> CareTeam.subject (Patient ref)
  encounter_id              -> CareTeam.encounter (Encounter ref)

CareTeam.status:
  "active"   — discharge_datetime is None (encounter in-progress)
  "inactive" — discharge_datetime present (encounter completed)

Canonical constant ownership:
- CARE_TEAM_ID_PREFIX: this module (writer-owner, per spec §5.1 pattern)
"""

from __future__ import annotations

from typing import Any

from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_addresses
from clinosim.locale.localized import localized_field
from clinosim.locale.patterns import format_hash_pattern
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules._shared import pick_allied_staff_id
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)

__all__ = [
    "CARE_TEAM_ID_PREFIX",
    "CARE_TEAM_KEY_SYSTEM",
    "_bb_care_teams",
    "_resolve_care_team_id",
]

CARE_TEAM_ID_PREFIX = "careteam-"

# === Issue #854 Bucket B (PR-care-team): opaque CareTeam.id ===
# Same pattern as PR #357 / #863 / #867 / #868 / #869 / #878-#888.
# Structural key = pre-#854 id body (encounter_id).
CARE_TEAM_KEY_SYSTEM = structural_key_system("care-team-key")


def _resolve_care_team_id(structural_key: str) -> str:
    """Return the opaque FHIR CareTeam.id from a structural key.

    Shape: ``careteam-{sha256(structural_key)[:12]}`` = 21 chars, fixed.
    """
    return derive_opaque_id(CARE_TEAM_ID_PREFIX, structural_key)


# CareTeam.category — text-only CodeableConcept.
#
# History of coded attempts (all rejected by successive validator loadouts):
# - SNOMED 424535000 "Clinical team" flagged inactive by HL7 fhirserver.
# - 2026-07-16 v1 feedback: LOINC LA27976-8 is unknown in LOINC 2.82 (1,913 rejections).
# - 2026-07-17 v2 feedback: SNOMED 735320007 unknown in fhirserver's SNOMED
#   International 2026-06-01 (3,788 rejections).
# - 2026-07-18 v3 feedback: SNOMED 407484005 (v2 feedback's own suggestion)
#   is ALSO unknown in the same loadout (3,786 rejections).
#
# The pattern is validator terminology coverage, not an IG bug: the tx server's
# SNOMED International subset simply does not include CareTeam-category
# concepts. `CareTeam.category` has a `preferred` binding (advisory, not
# required) and `CodeableConcept` allows `text` alone (`coding 0..*`,
# `text 0..1`), so emitting text alone is spec-compliant and validator-clean.
# When a validator loadout eventually gains one of the SNOMED concepts,
# re-introduce a coding — but until then, text-only is the correct answer.
# CareTeam.category display lives in `narrative_phrases.yaml` under
# `care_team_fhir.category_display` — resolved via `t()` at emit time.


def _bb_care_teams(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: emit 1 CareTeam per encounter.

    Handles both dict (production CIF) and dataclass (test fixture) encounter
    objects via _o() dual-access helper (PR-90 lesson).
    """
    encounters = _o(ctx.record, "encounters", []) or []
    if not encounters:
        return []
    lang = lang_for(ctx.country)
    patient_id = _o(_o(ctx.record, "patient", {}) or {}, "patient_id", "") or ctx.patient_id
    # C1-15: pharmacist ids from the hospital roster for
    # multi-disciplinary CareTeam participation. Selected deterministically per
    # encounter (id hash) so re-generation is byte-identical (AD-16).
    pharmacist_ids = sorted(
        sid for sid, staff in (ctx.roster_map or {}).items() if (staff.get("role", "") or "") == "pharmacist"
    )
    # Issue #915: allied-health participants (PT / OT / ST / RD / MSW +
    # rehabilitation MD consult) — multi-disciplinary CareTeam expansion.
    # Pre-fix, these staff appeared in Practitioner.ndjson but were never
    # referenced by any clinical resource. Real inpatient wards routinely
    # include rehab (PT/OT/ST), dietitian, social-work, and rehab-MD
    # consult — especially for LOS > 7d, orthopedic / neurology
    # admissions, and discharge planning. Selection uses the same
    # encounter-id hash pattern as pharmacist_ids so re-generation is
    # byte-identical (a pure function of the ids, no random stream). Attendance is deterministic
    # per-role using a role-name salt so different roles don't co-vary
    # on the same encounter.
    #
    # Rehabilitation physicians (DR-RE-*) are physicians by role but
    # participate as a consult member of the inpatient team — the ward
    # attending is still the disease-specialty MD (orthopedics for hip
    # fracture, neurology for stroke); the rehab MD signs off on the
    # rehab plan. Filtering the physician list to
    # ``department == 'rehabilitation'`` isolates them from the general
    # attending pool.
    allied_ids_by_role: dict[str, list[str]] = {}
    for role_name in (
        "physical_therapist",
        "occupational_therapist",
        "speech_therapist",
        "dietitian",
        "medical_social_worker",
    ):
        allied_ids_by_role[role_name] = sorted(
            sid for sid, staff in (ctx.roster_map or {}).items() if (staff.get("role", "") or "") == role_name
        )
    allied_ids_by_role["rehab_physician"] = sorted(
        sid
        for sid, staff in (ctx.roster_map or {}).items()
        if (staff.get("role", "") or "") == "physician" and (staff.get("department", "") or "") == "rehabilitation"
    )
    return [
        _build_care_team(enc, patient_id, lang, pharmacist_ids, ctx.country, allied_ids_by_role) for enc in encounters
    ]


def _build_care_team(
    encounter: Any,
    patient_id: str,
    lang: str,
    pharmacist_ids: list[str] | None,
    country: str,
    allied_ids_by_role: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Build one FHIR R4 CareTeam resource from an Encounter (dataclass or dict)."""
    encounter_id = _o(encounter, "encounter_id", "") or ""
    attending_id = _o(encounter, "attending_physician_id", "") or ""
    primary_nurse_id = _o(encounter, "primary_nurse_id", "") or ""
    admission_dt = _o(encounter, "admission_datetime", None)
    discharge_dt = _o(encounter, "discharge_datetime", None)
    ward_id = _o(encounter, "ward_id", "") or ""

    # CareTeam.status: active = in-progress, inactive = completed.
    status = "active" if discharge_dt is None else "inactive"

    # Category display — locale-aware. v3 feedback:
    # SNOMED 407484005 (this session's replacement for the unknown 735320007)
    # was ALSO Unknown in fhirserver's SNOMED International Edition 2026-06-01
    # loadout (3,786 rejections). This is validator terminology coverage, not
    # an IG bug — the SNOMED International subset shipped with the tx server
    # simply does not include either concept. Emitting a text-only
    # CodeableConcept satisfies the FHIR R4 CodeableConcept cardinality
    # (coding 0..*, text 0..1 — either satisfies the datatype) AND the
    # `preferred` binding on CareTeam.category (no strict code required).
    category_display = t("care_team_fhir.category_display", lang)

    # attending_physician_id — UNKNOWN placeholder when missing (mirrors α-min-1 Composition
    # adv-1 fix). Surfaces for reference integrity audit; does not silently drop the resource.
    attending_ref = attending_id if attending_id else "UNKNOWN"

    # CY2-A: CareTeam.participant.role = SNOMED role
    # code. Verified SNOMED CT concepts:
    #   309343006 = "Physician"
    #   224535009 = "Registered nurse"
    #   46255001  = "Pharmacist"
    # Build participant list: attending always first; nurse only when non-empty.
    # Role codes and their en/ja displays are registered in
    # codes/data/snomed-ct.yaml (Issue #2258); the concept is dual-slot.
    def _role_coding(code: str) -> list[dict]:
        return [dual_slot_concept("snomed-ct", code, lang)]

    participants: list[dict[str, Any]] = [
        {
            "role": _role_coding("309343006"),
            "member": {"reference": f"Practitioner/{attending_ref}"},
        },
    ]
    if primary_nurse_id:
        participants.append(
            {
                "role": _role_coding("224535009"),
                "member": {"reference": f"Practitioner/{primary_nurse_id}"},
            }
        )
    # C1-15: pharmacist participant for encounters that
    # actually had medication activity — inpatient/emergency where a clinical
    # pharmacist is standard-of-care in JP multi-disciplinary teams
    # (病棟薬剤師). Deterministic selection from roster by encounter-id hash so
    # regeneration is byte-identical (AD-16). Outpatient AMB visits typically
    # don't invoke a bedside pharmacist so we skip them.
    enc_type = _o(encounter, "encounter_type", "") or ""
    if pharmacist_ids and enc_type in ("inpatient", "emergency"):
        idx = sum(ord(c) for c in encounter_id) % len(pharmacist_ids)
        participants.append(
            {
                "role": _role_coding("46255001"),
                "member": {"reference": f"Practitioner/{pharmacist_ids[idx]}"},
            }
        )

    # Issue #915: allied-health participants for inpatient encounters —
    # physical therapist, occupational therapist, speech-language therapist,
    # dietitian, medical social worker. Pre-fix, these staff were generated
    # in Practitioner.ndjson (via `_bb_practitioners` allied-health block)
    # but never referenced by any clinical resource — the whole allied-
    # health slice of the hospital roster was dead weight to any FHIR
    # consumer. Real inpatient encounters routinely involve rehab (PT/OT/
    # ST), dietary, and social-work interventions; JP multi-disciplinary
    # care (多職種連携) is spec-mandated for long-stay admissions. Selection
    # uses encounter-id hash salted by role name so different roles pick
    # different allied-health staff on the same encounter (AD-16 byte-
    # deterministic, master RNG un-consumed).
    #
    # SNOMED role codes verified against tx.fhir.org SNOMED International
    # 2026-06-01 loadout (see care_team.py L74 header for the tx
    # provenance): 36682004 = "Physiotherapist", 80546007 =
    # "Occupational therapist", 159026005 = "Speech and language
    # therapist", 159033005 = "Dietitian", 106328005 = "Social worker".
    # Role JA/EN displays live in
    # `narrative_labels.yaml/care_team_role_display:` keyed by SNOMED
    # code — the spec here only names the (allied_role_name, SNOMED
    # code) pair. Rehabilitation physician (SNOMED 309360001) is a
    # consult member, not primary attending; verified via tx.fhir.org
    # 2026-06-01 loadout alongside the other 5 allied codes.
    _allied_role_specs = (
        ("physical_therapist", "36682004"),
        ("occupational_therapist", "80546007"),
        ("speech_therapist", "159026005"),
        ("dietitian", "159033005"),
        ("medical_social_worker", "106328005"),
        ("rehab_physician", "309360001"),
    )
    if allied_ids_by_role and enc_type in ("inpatient", "icu", "rehab_inpatient"):
        for role_name, snomed_code in _allied_role_specs:
            pool = allied_ids_by_role.get(role_name, [])
            if not pool:
                continue
            # Salt the hash with role name so distinct roles pick distinct
            # staff on the same encounter — otherwise two roles with equal
            # pool size would always co-select the same index.
            participants.append(
                {
                    "role": _role_coding(snomed_code),
                    "member": {"reference": f"Practitioner/{pick_allied_staff_id(pool, role_name, encounter_id)}"},
                }
            )

    # Issue #854 Bucket B (PR-care-team): opaque CareTeam.id.
    # Structural key = pre-#854 id body = encounter_id.
    care_team: dict[str, Any] = {
        "resourceType": "CareTeam",
        "id": _resolve_care_team_id(encounter_id),
        "identifier": [wrap_as_identifier(encounter_id, CARE_TEAM_KEY_SYSTEM)],
        "status": status,
        # v3 fix: text-only CodeableConcept — see the category
        # display resolution above for the rationale (both 735320007 and
        # 407484005 unknown in fhirserver's SNOMED loadout).
        "category": [{"text": category_display}],
        # Issue #4760: a localized label; the encounter key is in ``identifier``.
        "name": _care_team_name(category_display, admission_dt, lang),
        "subject": patient_ref(patient_id),
        "encounter": encounter_ref(encounter_id),
        "participant": participants,
        # CY7-24 (Chain-7): CareTeam.managingOrganization — the hospital
        # coordinating this care team. 100% clinosim CareTeams are hospital-
        # coordinated (no cross-facility care coordination modeled).
        "managingOrganization": [{"reference": "Organization/hospital-main"}],
        # CY7-25 (Chain-7): CareTeam.reasonCode — link to the encounter
        # primary diagnosis. Emit the chief_complaint as text when available;
        # the encounter's Condition already carries the ICD code so we don't
        # duplicate the coding. Issue #3029: the chief complaint in the output
        # language (``chief_complaint_ja`` for JP), as on Encounter.reasonCode.
        "reasonCode": [
            {
                "text": localized_field(encounter, "chief_complaint", lang)
                or t("care_team_fhir.reason_inpatient_care", lang)
            }
        ],
    }

    # period — only when admission_datetime is present.
    if admission_dt is not None:
        period: dict[str, str] = {"start": _fmt_dt(admission_dt)}
        if discharge_dt is not None:
            period["end"] = _fmt_dt(discharge_dt)
        care_team["period"] = period

    # C5-29 (Chain 1 close-out): CareTeam.telecom — synthetic ward extension
    # phone number for team contact. Deterministic per (encounter_id, ward_id).
    # Structural placeholder (mirrors C3-03 lot_number pattern): no
    # authoritative phone directory; format follows locale telephone
    # conventions so the field is spec-compliant ContactPoint.
    _telecom = _ward_telecom(encounter_id, ward_id, country)
    if _telecom:
        care_team["telecom"] = _telecom

    return care_team


def _care_team_name(category_display: str, admission_dt: Any, lang: str) -> str:
    """CareTeam.name: the localized category plus the encounter start date (the
    category alone when the encounter has no admission time)."""
    if admission_dt is None:
        return category_display
    return t("care_team_fhir.name_dated", lang, category=category_display, date=_fmt_dt(admission_dt)[:10])


def _ward_telecom(encounter_id: str, ward_id: str, country: str) -> list[dict[str, str]]:
    """Deterministic synthetic ward phone as FHIR ContactPoint.

    Structural placeholder — same category as C3-03 immunization lot_number
    (synthetic-but-deterministic). Format from addresses.yaml ``phone.ward``:
      JP: 03-XXXX-YYYY (Tokyo area code, ward-derived extension)
      US: (555) XXX-YYYY (555 reserved-for-fiction area code)
    Uses (encounter_id, ward_id) hash so the same encounter regenerates the
    same phone across runs (AD-16 byte-determinism).
    """
    if not encounter_id:
        return []
    seed_str = f"{encounter_id}:{ward_id}"
    h = sum(ord(c) * (i + 1) for i, c in enumerate(seed_str))
    # Issue #3141: the format is country data (addresses.yaml ``phone.ward``).
    value = format_hash_pattern(load_addresses(country)["phone"]["ward"], h)
    return [{"system": "phone", "value": value, "use": "work"}]


def _fmt_dt(dt: Any) -> str:
    """Format datetime-like value as ISO 8601 string (FP-UNIFY-2 helper delegation)."""
    return to_fhir_datetime(dt)
