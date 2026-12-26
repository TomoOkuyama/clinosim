"""FHIR R4 blood-type Observation builder.

Emits two `Observation` resources per patient — ABO group and RhD factor —
representing the standard hospital blood-type panel.

## Design rationale

Blood type (ABO + Rh) is:

- **Stable per person** (does not change over time except in extreme
  cases like bone-marrow transplant).
- **Tested at every admission** in JP hospital practice as a safety check
  (`Type & Screen` protocol), but stored persistently once verified.
- **Represented as a separate Observation** in FHIR — neither FHIR core
  nor JP Core defines a `Patient.bloodType` Extension. `fhir_r4/demographics/patient.py`
  (2026-07-17) documents this and leaves the CIF `blood_type` field
  unemitted, deferring to a follow-up chain — this is that follow-up.

## FHIR shape

Two observations per patient (matches the way hospital lab systems
report ABO and RhD as separate rows):

- **ABO**: `code = LOINC 883-9 "ABO group [Type] in Blood"`,
  `valueCodeableConcept = SNOMED CT` (`112144000` A / `112149005` B /
  `58460004` O / `165743006` AB).
- **RhD**: `code = LOINC 10331-7 "Rh [Type] in Blood"`,
  `valueCodeableConcept = SNOMED CT` (`165747007` positive /
  `165746003` negative).

`effectiveDateTime` = the patient's earliest inpatient admission
datetime when one exists (Type & Screen is a routine admission order),
otherwise the earliest encounter — matches EHR reality where a blood
type record is anchored to the first known workup.

`category = laboratory` (from the canonical HL7 Observation Category
CodeSystem — Issue #2003) so consumers filter these alongside CBC / BMP
results, not alongside social-history observations.

The specimen (whole blood) is a fixed clinical reality — the emit
carries it via `specimen` reference only when the record already
holds a blood specimen (avoids fabricating specimen resources just
for the blood-type entry).
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri, tho
from clinosim.codes.loinc import loinc_for
from clinosim.codes.snomed import snomed_for
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.lib.common import display_entry, dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import attributed_encounter_id, encounter_attribution
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

# === Issue #854 Bucket A row 4 (PR-obs-standalone): opaque blood-type ids ===
# ABO / RhD blood-type Observations. Structural key = pre-#854 id body
# (without ``blood-abo-`` / ``blood-rh-`` prefix) = the patient id.
#
# Issue #909: per-patient singleton Observation families originally hashed
# ``ctx.patient_id`` directly. Patient.id itself uses the same input via
# ``resolve_patient_id(cif_patient_id) = derive_opaque_id("pt-", patient_id)``,
# so ``sha256(patient_id)[:12]`` reappeared verbatim as the 12-hex tail of
# both Patient.id and every derived Observation.id. The fix salts the hash
# input with the observation-key kind slug so each family's ``.id`` diverges
# from ``Patient.id`` and from every other family. Identifier.value is kept
# equal to ``patient_id`` so consumers keep the same round-trip recovery
# path via the existing ``Identifier.system`` URI (unchanged).
_BLOOD_ABO_KEY_KIND = "blood-abo-observation-key"
_BLOOD_RH_KEY_KIND = "blood-rh-observation-key"
BLOOD_ABO_ID_PREFIX = "blood-abo-"
BLOOD_RH_ID_PREFIX = "blood-rh-"
BLOOD_ABO_KEY_SYSTEM = structural_key_system(_BLOOD_ABO_KEY_KIND)
BLOOD_RH_KEY_SYSTEM = structural_key_system(_BLOOD_RH_KEY_KIND)


def _resolve_blood_abo_id(structural_key: str) -> str:
    return derive_opaque_id(BLOOD_ABO_ID_PREFIX, f"{_BLOOD_ABO_KEY_KIND}:{structural_key}")


def _resolve_blood_rh_id(structural_key: str) -> str:
    return derive_opaque_id(BLOOD_RH_ID_PREFIX, f"{_BLOOD_RH_KEY_KIND}:{structural_key}")


# LOINC codes — spec-authoritative (Regenstrief LOINC 2.77). The display
# strings are LOINC LONG_COMMON_NAME entries verified against the current
# LOINC release; hard-coded here because `codes/data/loinc.yaml` carries
# only clinosim's actively-emitted analyte set and these codes are
# specific to the blood-type emit path. Display strings resolve via
# `code_lookup("loinc", ...)` against clinosim/codes/data/loinc.yaml
# (Phase 3.α); the pre-fix module-local fallback dict is retired.
_LOINC_ABO_GROUP = loinc_for("blood_group", "abo")
_LOINC_RH_GROUP = loinc_for("blood_group", "rh")

# SNOMED CT finding concepts for blood-group results are now sourced
# from clinosim/codes/data/snomed-maps.yaml (abo / rh) via
# clinosim.codes.snomed.snomed_for (Phase 3.β.2, #1808
# follow-up). Displays resolve through
# `code_lookup("snomed-ct", …)` against the authority yaml, so this
# module no longer carries any SNOMED code constants.

# Canonical HL7 Observation Category CodeSystem — the correct value-set
# for FHIR ``Observation.category`` (Issue #2003). The v2-0074
# "Diagnostic Service Section" code system (``LAB`` upper-case) was the
# wrong CodeSystem choice here — it is the one DiagnosticReport.category
# and ServiceRequest.category draw from, not Observation.category.
# Resolved through ``get_system_uri("hl7-observation-category")`` so the
# system URI stays sourced from the canonical registry
# (``clinosim/codes/loader.py``) rather than being hard-coded.
_LAB_CATEGORY_CODE = "laboratory"


def _blood_type_effective_datetime(ctx: BundleContext) -> str:
    """Return the effectiveDateTime string for a blood-type Observation.

    Preference order matches JP Type & Screen practice:
      1. earliest inpatient admission (blood type ordered as admission lab)
      2. any earliest encounter admission datetime (outpatient fallback)
      3. "" (no encounters recorded — Observation is emitted without
         effectiveDateTime, still spec-valid).
    """
    encs = _o(ctx.record, "encounters", []) or []
    if not encs:
        return ""
    inpatient_starts: list[str] = []
    any_starts: list[str] = []
    for e in encs:
        v = _o(e, "admission_datetime", None)
        if not v:
            continue
        v = str(v)
        any_starts.append(v)
        if str(_o(e, "encounter_type", "") or "").lower() == "inpatient":
            inpatient_starts.append(v)
    picked = min(inpatient_starts) if inpatient_starts else (min(any_starts) if any_starts else "")
    return to_fhir_datetime(picked) if picked else ""


def _blood_type_performer_ref(ctx: BundleContext) -> str:
    """Return a Practitioner reference for the blood-type Observation.performer.

    Uses the earliest encounter's attending physician as a plausible
    ordering / interpreting clinician. Empty string when no encounter is
    recorded (Observation is emitted without performer, still spec-valid).
    """
    encs = _o(ctx.record, "encounters", []) or []
    for e in encs:
        att = _o(e, "attending_physician_id", "") or ""
        if att:
            return f"Practitioner/{att}"
    return ""


def _build_blood_type_obs(
    obs_id: str,
    country: str,
    loinc_code: str,
    loinc_text: str,
    snomed_code: str,
) -> dict[str, Any]:
    """Build a single blood-type LOINC-keyed laboratory Observation.

    Shared shape for ABO + RhD emissions — they differ only in the
    LOINC code, the human-readable text, and the SNOMED value.

    Phase 3.α (#1807-follow-up): the module-local
    ``_LOINC_DISPLAY_EN_BY_CODE`` fallback dict is retired. ABO + Rh
    LOINC codes now live in ``clinosim/codes/data/loinc.yaml``; the
    authority lookup is sufficient on its own.
    """
    lang = lang_for(country)
    snomed_display = snomed_text(snomed_code, lang)
    loinc_display = registry_display("loinc", loinc_code, "en") or ""
    return {
        "resourceType": "Observation",
        "id": obs_id,
        # JP Core Observation_LabResult profile so downstream JP-CLINS
        # validators pick these up alongside other lab Observations.
        **profile_meta("Observation/LabResult", country),
        "status": "final",
        "category": [dual_slot_concept("hl7-observation-category", _LAB_CATEGORY_CODE, lang)],
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": loinc_code,
                    **display_entry(loinc_display),
                }
            ],
            "text": loinc_text,
        },
        "valueCodeableConcept": {
            "coding": [
                {
                    "system": get_system_uri("snomed-ct"),
                    "code": snomed_code,
                    # Issue #3026: English SNOMED display; the label is text.
                    **display_entry(registry_display("snomed-ct", snomed_code, "en") or ""),
                }
            ],
            **({"text": snomed_display} if snomed_display else {}),
        },
    }


_TYPE_AND_SCREEN = "Type_and_screen"
# Id prefix of the antibody-screen Observation of a type-and-screen order. Like
# ABO / RhD it carries LOINC + SNOMED only (no JP-CLINS LocalCode co-emission),
# so ``post_process.profile._is_lab_observation`` keeps it out of eCS stacking.
BLOOD_ANTIBODY_SCREEN_OBS_ID_PREFIX = "blood-abs-"
_LOINC_ANTIBODY_SCREEN = loinc_for("blood_group", "antibody_screen")
_LOINC_TYPE_AND_SCREEN = loinc_for("blood_group", "type_and_screen")
_ANTIBODY_SCREEN_NEGATIVE = snomed_for("antibody_screen", "negative") or ""
BLOOD_TS_DR_ID_PREFIX = "dr-ts-"
_BLOOD_TS_DR_KEY_KIND = "blood-type-and-screen-report-key"
BLOOD_TS_DR_KEY_SYSTEM = structural_key_system(_BLOOD_TS_DR_KEY_KIND)


def _type_and_screen_orders(ctx: BundleContext) -> list[Any]:
    """The resulted type-and-screen orders of this record (Issue #2587)."""
    return [
        o
        for o in (_o(ctx.record, "orders", []) or [])
        if str(_o(o, "display_name", "") or "") == _TYPE_AND_SCREEN and _o(o, "result")
    ]


def _typed_stay_resources(ctx: BundleContext, order: Any, abo_snomed: str, rh_snomed: str) -> list[dict]:
    """ABO, RhD and antibody-screen Observations of one type-and-screen order,
    ``basedOn`` its ServiceRequest, and the DiagnosticReport grouping them."""
    from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
    from clinosim.modules.output.fhir_r4.labs.service_request import (
        LAB_CATEGORY_V2_0074,
        V2_0074_SYSTEM,
        order_to_sr_id,
    )

    lang = lang_for(ctx.country)
    oid = str(_o(order, "order_id", "") or "")
    based_on = [{"reference": f"ServiceRequest/{order_to_sr_id(order, {})}"}]
    result = _o(order, "result") or {}
    # Issue #3359: the specimen is collected at the order and reported after the
    # laboratory turnaround the simulator already drew for the result (the
    # inpatient lab turnaround model, Issue #3287) - effective is the order,
    # issued the result, as for the other laboratory reports.
    ordered = to_fhir_datetime(_o(order, "ordered_datetime", None))
    resulted = to_fhir_datetime(_o(result, "result_datetime", None))
    when = ordered or resulted
    issued = resulted or when
    enc_id = str(_o(order, "encounter_id", "") or ctx.primary_enc_id)
    attribution = encounter_attribution(ctx)
    performer = _blood_type_performer_ref(ctx)
    specs = [
        (_resolve_blood_abo_id(oid), BLOOD_ABO_KEY_SYSTEM, _LOINC_ABO_GROUP, "fhir_obs_text.abo_group", abo_snomed),
        (_resolve_blood_rh_id(oid), BLOOD_RH_KEY_SYSTEM, _LOINC_RH_GROUP, "fhir_obs_text.rh_group", rh_snomed),
        (
            derive_opaque_id(BLOOD_ANTIBODY_SCREEN_OBS_ID_PREFIX, f"blood-antibody-screen-key:{oid}"),
            structural_key_system("blood-antibody-screen-key"),
            _LOINC_ANTIBODY_SCREEN,
            "fhir_obs_text.antibody_screen",
            _ANTIBODY_SCREEN_NEGATIVE,
        ),
    ]
    out: list[dict] = []
    for obs_id, key_system, loinc_code, text_key, value_snomed in specs:
        if not value_snomed:
            continue
        o = _build_blood_type_obs(obs_id, ctx.country, loinc_code, t(text_key, lang), value_snomed)
        o["identifier"] = [wrap_as_identifier(oid, key_system)]
        o["subject"] = patient_ref(ctx.patient_id)
        # Issue #4193: the encounter of the order (collection) time.
        o["encounter"] = encounter_ref(attributed_encounter_id(attribution, enc_id, "Observation", when))
        o["basedOn"] = based_on
        if when:
            o["effectiveDateTime"] = when
            o["issued"] = issued
        if performer:
            o["performer"] = [{"reference": performer}]
        out.append(o)
    report: dict[str, Any] = {
        "resourceType": "DiagnosticReport",
        "id": derive_opaque_id(BLOOD_TS_DR_ID_PREFIX, f"{_BLOOD_TS_DR_KEY_KIND}:{oid}"),
        "identifier": [wrap_as_identifier(oid, BLOOD_TS_DR_KEY_SYSTEM)],
        "status": "final",
        "category": [
            {
                "coding": [
                    {
                        "system": V2_0074_SYSTEM,
                        "code": LAB_CATEGORY_V2_0074,
                        "display": tho.display("v2-0074", LAB_CATEGORY_V2_0074),
                    }
                ]
            }
        ],
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": _LOINC_TYPE_AND_SCREEN,
                    **display_entry(registry_display("loinc", _LOINC_TYPE_AND_SCREEN, "en") or ""),
                }
            ],
            "text": registry_display("loinc", _LOINC_TYPE_AND_SCREEN, lang) or _LOINC_TYPE_AND_SCREEN,
        },
        "subject": patient_ref(ctx.patient_id),
        "encounter": encounter_ref(attributed_encounter_id(attribution, enc_id, "DiagnosticReport", when)),
        "basedOn": based_on,
        # Issue #3357: the hospital laboratory / blood bank reports it, as the
        # other in-house laboratory reports do.
        "performer": [{"reference": "Organization/hospital-main"}],
        "result": [{"reference": f"Observation/{o['id']}"} for o in out],
    }
    # The conclusion restates the results, one "name: value" per line.
    stated = [
        f"{o['code']['text']}: {o['valueCodeableConcept']['text']}"
        for o in out
        if o["valueCodeableConcept"].get("text")
    ]
    if stated:
        report["conclusion"] = "\n".join(stated)
    if when:
        report["effectiveDateTime"] = when
        report["issued"] = issued
    return [*out, report]


def _bb_blood_type(ctx: BundleContext) -> list[dict]:
    """Emit ABO + RhD blood-type Observation resources for the patient.

    Reads `patient.blood_type` ("A"/"B"/"O"/"AB") and `patient.rh_factor`
    ("+"/"-"). Unknown values yield no emission — the Observation is
    omitted rather than fabricating a codeableConcept for an unrecognized
    value ("空欄は無知、誤った断言は虚偽" — memory rule
    `feedback_empty_vs_wrong_assertion`).
    """
    patient = ctx.patient_data or {}
    abo = str(patient.get("blood_type", "") or "").upper()
    rh = str(patient.get("rh_factor", "") or "")

    resources: list[dict] = []
    lang = lang_for(ctx.country)

    abo_snomed = snomed_for("abo", abo)
    if abo_snomed:
        abo_text = t("fhir_obs_text.abo_group", lang)
        _abo_structural_key = ctx.patient_id
        o = _build_blood_type_obs(
            obs_id=_resolve_blood_abo_id(_abo_structural_key),
            country=ctx.country,
            loinc_code=_LOINC_ABO_GROUP,
            loinc_text=abo_text,
            snomed_code=abo_snomed,
        )
        o["identifier"] = [wrap_as_identifier(_abo_structural_key, BLOOD_ABO_KEY_SYSTEM)]
        o["subject"] = patient_ref(ctx.patient_id)
        eff = _blood_type_effective_datetime(ctx)
        if eff:
            o["effectiveDateTime"] = eff
        perf = _blood_type_performer_ref(ctx)
        if perf:
            o["performer"] = [{"reference": perf}]
        resources.append(o)

    rh_snomed = snomed_for("rh", rh)
    if rh_snomed:
        rh_text = t("fhir_obs_text.rh_group", lang)
        _rh_structural_key = ctx.patient_id
        o = _build_blood_type_obs(
            obs_id=_resolve_blood_rh_id(_rh_structural_key),
            country=ctx.country,
            loinc_code=_LOINC_RH_GROUP,
            loinc_text=rh_text,
            snomed_code=rh_snomed,
        )
        o["identifier"] = [wrap_as_identifier(_rh_structural_key, BLOOD_RH_KEY_SYSTEM)]
        o["subject"] = patient_ref(ctx.patient_id)
        eff = _blood_type_effective_datetime(ctx)
        if eff:
            o["effectiveDateTime"] = eff
        perf = _blood_type_performer_ref(ctx)
        if perf:
            o["performer"] = [{"reference": perf}]
        resources.append(o)

    # Issue #2587: the patient's known blood group is a typing on record, not
    # a result of this stay — no lab-result profile claim. Issue #4826: it is
    # still a laboratory observation (LOINC 883-9 / 10331-7), so it keeps the
    # laboratory category that US Core observation-lab requires.
    for o in resources:
        o.pop("meta", None)
        o["note"] = [{"text": t("fhir_obs_text.blood_type_from_history", lang)}]
    # A stay that orders a type and screen reports its own typing on that order.
    for order in _type_and_screen_orders(ctx):
        resources.extend(_typed_stay_resources(ctx, order, abo_snomed or "", rh_snomed or ""))
    return resources
