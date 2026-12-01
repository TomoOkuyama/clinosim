"""FHIR bundle-builders owned by `clinosim.modules.newborn` (#1252 N4+).

Follows the `_bb_*` convention documented in
`clinosim/modules/output/README.md` — one function per bundle-builder,
imports registered in the FHIR adapter's `_BUNDLE_BUILDERS` list. Emit
logic stays inside the newborn module (rather than moving to
`fhir_r4/labs/` etc.) so all newborn-specific resource shapes live in
one place; the adapter only imports.
"""

from __future__ import annotations

import hashlib
from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes.loinc import loinc_for, loinc_map
from clinosim.codes.snomed import snomed_for
from clinosim.codes.ucum import ucum_quantity
from clinosim.locale.loader import narrative_label as _label  # the one label lookup (Issue #2396)


def _encounter_ref(encounter_id: str) -> dict[str, str]:
    """Local wrapper around ``encounter_ref`` — deferred import to avoid the
    ``clinosim.modules.output.fhir_r4`` → ``clinosim.modules.newborn.fhir_emit``
    circular at module load time (the adapter's __init__ re-exports every
    ``_bb_*`` newborn function from this module).
    """
    from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref

    return encounter_ref(encounter_id)


# Apgar LOINC by minute (codes/data/loinc-maps.yaml, Issue #2392). The
# 10-min score (9271-8) is only ordered for infants who needed
# resuscitation — out of scope for the well-newborn slice.
_APGAR_MINUTE_TO_LOINC: dict[int, str] = {int(k): v for k, v in loinc_map("apgar").items()}

# Phase 1d-16: Apgar minute display moved to narrative_labels.yaml
# (``newborn_apgar_minute`` section). Resolved via ``_label()`` +
# ``resolve_localized_display``.


def _apgar_observation_id(patient_id: str, minute: int) -> str:
    key = f"apgar|{patient_id}|{minute}".encode()
    return f"obs-{hashlib.sha256(key).hexdigest()[:12]}"


def _bilirubin_observation_id(patient_id: str, day: int) -> str:
    key = f"bili|{patient_id}|{day}".encode()
    return f"obs-{hashlib.sha256(key).hexdigest()[:12]}"


def _cchd_observation_id(patient_id: str, site: str) -> str:
    key = f"cchd|{patient_id}|{site}".encode()
    return f"obs-{hashlib.sha256(key).hexdigest()[:12]}"


def _metabolic_screen_sr_id(patient_id: str) -> str:
    key = f"nmscr-sr|{patient_id}".encode()
    return f"sr-{hashlib.sha256(key).hexdigest()[:12]}"


def _metabolic_screen_specimen_id(patient_id: str) -> str:
    key = f"nmscr-spec|{patient_id}".encode()
    return f"spec-{hashlib.sha256(key).hexdigest()[:12]}"


def _metabolic_screen_dr_id(patient_id: str) -> str:
    key = f"nmscr-dr|{patient_id}".encode()
    return f"dr-{hashlib.sha256(key).hexdigest()[:12]}"


# JP-CLINS eCS lab profile covers hospital chemistry / hematology / serology;
# newborn mass screening is out of scope, so profile stacking skips this prefix.
METABOLIC_SCREEN_OBS_ID_PREFIX = "nmscr-"


def _metabolic_screen_observation_id(patient_id: str) -> str:
    key = f"nmscr-obs|{patient_id}".encode()
    return f"{METABOLIC_SCREEN_OBS_ID_PREFIX}{hashlib.sha256(key).hexdigest()[:12]}"


def _bb_newborn_apgar(ctx: Any) -> list[dict]:
    """Emit Apgar score `Observation` resources for newborns.

    Reads `record.extensions["newborn"]["apgar"]` (populated by the
    newborn enricher — engine.build_apgar_scores). Standard neonatal
    assessment: LOINC 9272-6 (1 min) / 9274-2 (5 min), category
    survey, valueQuantity 0-10 unitless {score}.

    No-op for records that carry no Apgar entries (non-newborn / older
    CIF fixtures / opt-out).
    """
    from clinosim.codes import get_system_uri
    from clinosim.countries import lang_for
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
    from clinosim.modules.output.fhir_r4.lib.ids import wrap_as_identifier

    record = getattr(ctx, "record", None) or {}
    if isinstance(record, dict):
        extensions = record.get("extensions", {}) or {}
    else:
        extensions = getattr(record, "extensions", {}) or {}
    apgar_list = ((extensions.get("newborn") or {}).get("apgar")) or []
    if not apgar_list:
        return []

    patient_id = str(getattr(ctx, "patient_id", "") or "")
    if not patient_id:
        return []
    country = str(getattr(ctx, "country", "us") or "us")
    encounter_id = str(getattr(ctx, "primary_enc_id", "") or "")
    lang = lang_for(country)
    key_system = "urn:clinosim:identifier:apgar-observation-key"

    out: list[dict] = []
    for entry in apgar_list:
        minute = int(entry.get("minute", 0) or 0)
        score = int(entry.get("score", 0) or 0)
        loinc = _APGAR_MINUTE_TO_LOINC.get(minute)
        if not loinc:
            continue
        struct_key = f"{patient_id}-apgar-{minute}m"
        # EN display is the LOINC-registered term; used as the coding
        # display slot regardless of ``lang``.
        loinc_display = _label("newborn_apgar_minute", str(minute), "en")
        display = _label("newborn_apgar_minute", str(minute), lang)
        obs: dict[str, Any] = {
            "resourceType": "Observation",
            "id": _apgar_observation_id(patient_id, minute),
            "identifier": [wrap_as_identifier(struct_key, key_system)],
            "status": "final",
            "category": [
                {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-observation-category"),
                            "code": "survey",
                            "display": "Survey",
                        }
                    ],
                    "text": _label("newborn_category_text", "survey", lang),
                }
            ],
            "code": {
                "coding": [
                    {
                        "system": get_system_uri("loinc"),
                        "code": loinc,
                        "display": loinc_display,
                    }
                ],
                "text": display,
            },
            "subject": patient_ref(patient_id),
            # Apgar is a unitless integer score 0-10; UCUM
            # convention is `{score}` (curly-braced dimensionless).
            "valueQuantity": ucum_quantity(score, "{score}"),
        }
        ts = entry.get("timestamp")
        if ts is not None:
            # `datetime` from build_apgar_scores; convert if needed.
            iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
            obs["effectiveDateTime"] = iso
        if encounter_id:
            obs["encounter"] = _encounter_ref(encounter_id)
        out.append(obs)
    return out


def _bb_newborn_bilirubin(ctx: Any) -> list[dict]:
    """Emit newborn transcutaneous-bilirubin `Observation` resources
    from `record.extensions["newborn"]["bilirubin"]` (populated by
    `enrich_newborn` — engine.build_bilirubin_observations).

    LOINC 58941-6. Category **`exam`** — TcB is a bedside
    bilirubinometer reading (clinician exam finding), NOT a serum lab
    sample. This deliberate category choice keeps the Observation
    outside the JP-CLINS eCS `Observation-eCS-Laboratory` profile
    scope, which mandates a LocalCode slice on every
    `category=laboratory` Observation (not applicable to TcB).
    valueQuantity in `mg/dL` (UCUM).
    """
    from clinosim.codes import get_system_uri
    from clinosim.countries import lang_for
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
    from clinosim.modules.output.fhir_r4.lib.ids import wrap_as_identifier

    record = getattr(ctx, "record", None) or {}
    if isinstance(record, dict):
        extensions = record.get("extensions", {}) or {}
    else:
        extensions = getattr(record, "extensions", {}) or {}
    bili = ((extensions.get("newborn") or {}).get("bilirubin")) or []
    if not bili:
        return []
    patient_id = str(getattr(ctx, "patient_id", "") or "")
    country = str(getattr(ctx, "country", "us") or "us")
    encounter_id = str(getattr(ctx, "primary_enc_id", "") or "")
    lang = lang_for(country)
    key_system = "urn:clinosim:identifier:newborn-bilirubin-key"
    out: list[dict] = []
    for e in bili:
        day = int(e.get("day", 0) or 0)
        value = float(e.get("value_mg_dl", 0.0) or 0.0)
        loinc = str(e.get("loinc") or loinc_for("newborn_screen", "bilirubin_transcutaneous"))
        struct_key = f"{patient_id}-bili-day-{day}"
        obs: dict[str, Any] = {
            "resourceType": "Observation",
            "id": _bilirubin_observation_id(patient_id, day),
            "identifier": [wrap_as_identifier(struct_key, key_system)],
            "status": "final",
            "category": [
                {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-observation-category"),
                            "code": "exam",
                            "display": "Exam",
                        }
                    ],
                    "text": _label("newborn_category_text", "exam", lang),
                }
            ],
            "code": {
                "coding": [
                    {
                        "system": get_system_uri("loinc"),
                        "code": loinc,
                        # Issue #3127: the LOINC display of the code.
                        "display": registry_display("loinc", loinc, "en") or "",
                    }
                ],
                "text": _label("newborn_code_text", "transcutaneous_bilirubin", lang),
            },
            "subject": patient_ref(patient_id),
            "valueQuantity": ucum_quantity(value, "mg/dL"),
        }
        ts = e.get("timestamp")
        if ts is not None:
            obs["effectiveDateTime"] = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
        if encounter_id:
            obs["encounter"] = _encounter_ref(encounter_id)
        out.append(obs)
    return out


# #1815 fix: the pre-fix _CCHD_SITE_SNOMED dict mapped right_hand →
# 368208006 (SNOMED "Left upper arm structure") and foot → 22335008
# (SNOMED "Structure of left foot"), both wrong-sided for CCHD
# screening. The replacement catalog
# ``clinosim/codes/data/snomed-maps.yaml`` (``cchd_site``) carries the correct
# codes verified against tx.fhir.org (368209003 Right upper arm
# structure / 56459004 Foot structure); displays resolve through
# ``code_lookup("snomed-ct", …)`` against the authority yaml.

# Phase 1d-16: CCHD per-site display moved to narrative_labels.yaml
# (``newborn_cchd_site`` and ``newborn_cchd_body_site`` sections).


def _bb_newborn_cchd_pulse_ox(ctx: Any) -> list[dict]:
    """Emit CCHD pulse-oximetry screening `Observation` resources from
    `record.extensions["newborn"]["cchd_pulse_ox"]`.

    LOINC 59408-5 (Oxygen saturation in arterial blood by pulse
    oximetry). One Observation per body site (right hand / foot) with
    SNOMED `bodySite` distinguishing pre- vs post-ductal readings.
    """
    from clinosim.codes import get_system_uri
    from clinosim.countries import lang_for
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
    from clinosim.modules.output.fhir_r4.lib.ids import wrap_as_identifier

    record = getattr(ctx, "record", None) or {}
    if isinstance(record, dict):
        extensions = record.get("extensions", {}) or {}
    else:
        extensions = getattr(record, "extensions", {}) or {}
    entries = ((extensions.get("newborn") or {}).get("cchd_pulse_ox")) or []
    if not entries:
        return []
    patient_id = str(getattr(ctx, "patient_id", "") or "")
    country = str(getattr(ctx, "country", "us") or "us")
    encounter_id = str(getattr(ctx, "primary_enc_id", "") or "")
    lang = lang_for(country)
    key_system = "urn:clinosim:identifier:newborn-cchd-key"

    out: list[dict] = []
    for e in entries:
        site = str(e.get("site") or "")
        site_code = snomed_for("cchd_site", site)
        if site_code is None:
            continue
        site_display = registry_display("snomed-ct", site_code, lang) or site
        value = int(e.get("value_pct", 0) or 0)
        loinc = str(e.get("loinc") or loinc_for("newborn_screen", "pulse_oximetry"))
        struct_key = f"{patient_id}-cchd-{site}"
        obs: dict[str, Any] = {
            "resourceType": "Observation",
            "id": _cchd_observation_id(patient_id, site),
            "identifier": [wrap_as_identifier(struct_key, key_system)],
            "status": "final",
            "category": [
                {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-observation-category"),
                            "code": "vital-signs",
                            "display": "Vital Signs",
                        }
                    ],
                    "text": _label("newborn_category_text", "vital_signs", lang),
                }
            ],
            "code": {
                "coding": [
                    {
                        "system": get_system_uri("loinc"),
                        "code": loinc,
                        "display": "Oxygen saturation in Arterial blood by Pulse oximetry",
                    }
                ],
                "text": _label("newborn_cchd_site", site, lang, fallback=site_display),
            },
            "subject": patient_ref(patient_id),
            "valueQuantity": ucum_quantity(value, "%"),
            "bodySite": {
                "coding": [
                    {
                        "system": get_system_uri("snomed-ct"),
                        "code": site_code,
                        # Issue #3026: English SNOMED display; the label is text.
                        "display": registry_display("snomed-ct", site_code, "en") or site,
                    }
                ],
                "text": _label("newborn_cchd_body_site", site, lang, fallback=site_display),
            },
        }
        ts = e.get("timestamp")
        if ts is not None:
            obs["effectiveDateTime"] = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
        if encounter_id:
            obs["encounter"] = _encounter_ref(encounter_id)
        out.append(obs)
    return out


# ═════════════════════════════════════════════════════════════════════
# #1252 N6b: metabolic-screen full FHIR shape (ServiceRequest +
# Specimen + DiagnosticReport). The Procedure resource emitted for the
# physical heel-stick event stays on `record.procedures` and flows
# through the shared `_bb_procedures` builder; these three sibling
# resources add the diagnostic-workflow evidence a downstream consumer
# expects when querying ServiceRequest.ndjson / Specimen.ndjson /
# DiagnosticReport.ndjson for a newborn screening panel.
# Per-analyte Observations are deferred to a follow-up sub-scope.
# ═════════════════════════════════════════════════════════════════════


def _read_metabolic_screen_ext(ctx: Any) -> tuple[dict[str, Any], str, str, str] | None:
    """Shared preamble for the three N6b bundle-builders. Returns
    ``(ext_dict, patient_id, encounter_id, lang)`` or None on no-op.

    Phase 1d-16: the tuple's 4th element is the ISO-639-1 lang code
    (``"ja" / "en" / ...``) resolved via
    ``clinosim.modules._shared.lang_for``. Prior signature returned
    ``is_ja: bool`` — replaced to unify the multi-language pattern
    (adding a new language extends ``country_language.yaml`` and the
    per-section ``narrative_labels.yaml`` slots, no code change).
    """
    from clinosim.countries import lang_for

    record = getattr(ctx, "record", None) or {}
    if isinstance(record, dict):
        extensions = record.get("extensions", {}) or {}
    else:
        extensions = getattr(record, "extensions", {}) or {}
    ext = ((extensions.get("newborn") or {}).get("metabolic_screen")) or {}
    if not ext:
        return None
    patient_id = str(getattr(ctx, "patient_id", "") or "") or str(ext.get("patient_id", "") or "")
    if not patient_id:
        return None
    country = str(getattr(ctx, "country", "us") or "us")
    encounter_id = str(getattr(ctx, "primary_enc_id", "") or "") or str(ext.get("encounter_id", "") or "")
    return ext, patient_id, encounter_id, lang_for(country)


def _iso(dt: Any) -> str:
    if dt is None:
        return ""
    return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)


def _bb_newborn_metabolic_screen_service_request(ctx: Any) -> list[dict]:
    """Emit the newborn tandem-MS screen `ServiceRequest` (#1252 N6b).

    LOINC 54089-8 "Newborn screening panel American Health Information
    Community (AHIC)" as both category-coded (SNOMED 108252007
    "Laboratory procedure") and per-order code. status=completed,
    intent=order — this is a retrospective evidence emit for a screen
    that already happened during the birth admission.
    """
    from clinosim.codes import get_system_uri
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref

    parsed = _read_metabolic_screen_ext(ctx)
    if parsed is None:
        return []
    ext, patient_id, encounter_id, lang = parsed

    sr_id = _metabolic_screen_sr_id(patient_id)
    order_loinc = str(ext.get("order_loinc") or loinc_for("newborn_screen", "panel"))
    order_display = str(ext.get("order_display") or "Newborn screening panel")
    # ``order_display_<lang>`` extension slot generalises the previous
    # ``order_display_ja`` field for any target language. Falls back to
    # the base ``order_display`` when the per-lang slot is missing —
    # same fallback semantic as ``resolve_localized_display``.
    order_display_local = str(ext.get(f"order_display_{lang}") or order_display)
    cat_code = str(ext.get("order_category_code") or "108252007")
    cat_display = str(ext.get("order_category_display") or "Laboratory procedure")

    resource: dict[str, Any] = {
        "resourceType": "ServiceRequest",
        "id": sr_id,
        "identifier": [
            {
                "system": "urn:clinosim:identifier:newborn-metabolic-screen-sr-key",
                "value": f"{patient_id}-nmscr-sr",
            }
        ],
        # A screen whose result is not known at the snapshot is still active.
        "status": "active" if ext.get("result_pending") else "completed",
        "intent": "order",
        "category": [
            {
                "coding": [
                    {
                        "system": get_system_uri("snomed-ct"),
                        "code": cat_code,
                        "display": cat_display,
                    }
                ],
                # Issue #3031: the category in the output language.
                "text": _label("newborn_category_text", "laboratory_procedure", lang),
            }
        ],
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": order_loinc,
                    # Issue #3127: the LOINC display; the order name is text.
                    "display": registry_display("loinc", order_loinc, "en") or order_display,
                }
            ],
            "text": order_display_local,
        },
        "subject": patient_ref(patient_id),
    }
    ordered = ext.get("ordered_datetime")
    if ordered is not None:
        resource["authoredOn"] = _iso(ordered)
    collected = ext.get("collected_datetime")
    if collected is not None:
        resource["occurrenceDateTime"] = _iso(collected)
    if encounter_id:
        resource["encounter"] = _encounter_ref(encounter_id)
    return [resource]


def _bb_newborn_metabolic_screen_specimen(ctx: Any) -> list[dict]:
    """Emit the heel-stick capillary-blood `Specimen` for the metabolic
    screen (#1252 N6b). SNOMED 122554006 "Capillary blood specimen".
    Body site + collection method emit as text only (no SNOMED coding)
    — the repo's `feedback_verify_fhir_profile_uri_from_spec` rule
    forbids fabricating codes, and verified codes for "heel structure"
    / "heel-stick collection method" are not available on the tx
    servers used elsewhere in this codebase. Text-only is honest and
    FHIR-spec-conformant.
    """
    from clinosim.codes import get_system_uri
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref

    parsed = _read_metabolic_screen_ext(ctx)
    if parsed is None:
        return []
    ext, patient_id, _encounter_id, lang = parsed

    spec_id = _metabolic_screen_specimen_id(patient_id)
    type_code = str(ext.get("specimen_type_code") or "122554006")
    type_display = str(ext.get("specimen_type_display") or "Capillary blood specimen")
    # ``specimen_type_display_<lang>`` generalises the prior
    # ``specimen_type_display_ja`` field. Falls back to the base
    # ``specimen_type_display`` slot per resolve_localized_display shape.
    type_display_local = str(ext.get(f"specimen_type_display_{lang}") or type_display)

    body_site_text = str(
        ext.get(f"specimen_body_site_{lang}") or _label("newborn_specimen_body_site", "heel", lang, fallback="Heel")
    )
    method_text = str(
        ext.get(f"specimen_method_{lang}")
        or _label("newborn_specimen_method", "heel_stick", lang, fallback="Heel-stick capillary blood collection")
    )
    collected = ext.get("collected_datetime")

    resource: dict[str, Any] = {
        "resourceType": "Specimen",
        "id": spec_id,
        "identifier": [
            {
                "system": "urn:clinosim:identifier:newborn-metabolic-screen-specimen-key",
                "value": f"{patient_id}-nmscr-spec",
            }
        ],
        "status": "available",
        "type": {
            "coding": [
                {
                    "system": get_system_uri("snomed-ct"),
                    "code": type_code,
                    "display": type_display,
                }
            ],
            "text": type_display_local,
        },
        "subject": patient_ref(patient_id),
        "collection": {
            "bodySite": {"text": body_site_text},
            "method": {"text": method_text},
        },
    }
    if collected is not None:
        resource["collection"]["collectedDateTime"] = _iso(collected)
    return [resource]


def _metabolic_screen_outcome_concept(ext: dict[str, Any], lang: str) -> dict[str, Any] | None:
    from clinosim.codes import get_system_uri

    outcome_code = str(ext.get("outcome_code") or "")
    if not outcome_code:
        return None
    outcome_key = "pass" if str(ext.get("outcome_key") or "") == "pass" else "refer"
    return {
        "coding": [
            {
                "system": get_system_uri("snomed-ct"),
                "code": outcome_code,
                # SNOMED outcome displays match the hearing-screen and
                # Procedure.outcome slots emitted elsewhere for the same
                # codes (385669000 / 385671000).
                "display": "Successful" if outcome_key == "pass" else "Unsuccessful",
            }
        ],
        "text": _label("newborn_screen_outcome_text", outcome_key, lang),
    }


def _metabolic_screen_timing(ext: dict[str, Any]) -> dict[str, str]:
    """effectiveDateTime = heel-stick collection; issued = the CIF result time.

    The result time (``result_datetime``, days after collection — Issue #3358)
    is the laboratory's reporting time; a CIF written before that field existed
    falls back to collection + 1 h. Both are datetimes on the in-memory enricher
    path and naive ISO strings after a CIF JSON round-trip.
    """
    from datetime import datetime as _dt
    from datetime import timedelta as _td

    def _parse(value: Any) -> _dt | None:
        if isinstance(value, _dt):
            return value
        try:
            return _dt.fromisoformat(str(value))
        except ValueError:
            return None

    collected = ext.get("collected_datetime")
    if collected is None:
        return {}
    issued_dt = _parse(ext.get("result_datetime")) if ext.get("result_datetime") else None
    if issued_dt is None:
        base = _parse(collected)
        issued_dt = base + _td(hours=1) if base is not None else None
    return {
        "effectiveDateTime": _iso(collected),
        "issued": _iso(issued_dt) if issued_dt is not None else _iso(collected),
    }


def _screening_lab_cfg(country: str) -> dict[str, Any] | None:
    """The country's screening-laboratory entry (YAML), or None."""
    from clinosim.modules.newborn.engine import load_newborn_config

    orgs = (load_newborn_config().get("metabolic_screen") or {}).get("performer_organization") or {}
    cfg = orgs.get(str(country or "us").lower())
    return cfg if isinstance(cfg, dict) and cfg.get("id") else None


def _screening_lab_performer(ctx: Any) -> list[dict[str, str]]:
    """``performer`` reference to the screening laboratory Organization."""
    cfg = _screening_lab_cfg(str(getattr(ctx, "country", "us") or "us"))
    return [{"reference": f"Organization/{cfg['id']}"}] if cfg else []


def _bb_newborn_screening_laboratory(ctx: Any) -> list[dict]:
    """The Organization that performs the newborn metabolic screen (Issue
    #3357); the same id is emitted for every newborn and de-duplicated on
    write, so it exists once per export."""
    from clinosim.countries import lang_for
    from clinosim.locale.localized import localized
    from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept

    if _read_metabolic_screen_ext(ctx) is None:
        return []
    country = str(getattr(ctx, "country", "us") or "us")
    cfg = _screening_lab_cfg(country)
    if cfg is None:
        return []
    lang = lang_for(country)
    return [
        {
            "resourceType": "Organization",
            "id": cfg["id"],
            "active": True,
            "type": [dual_slot_concept("hl7-organization-type", str(cfg["type_code"]), lang)],
            "name": localized(cfg.get("name"), lang),
        }
    ]


def _bb_newborn_metabolic_screen_observation(ctx: Any) -> list[dict]:
    """Overall-interpretation Observation (LOINC 57130-7) referenced from the
    metabolic-screen DiagnosticReport ``result[]``. Carries the same pass /
    refer outcome as the DR ``conclusionCode``.
    """
    from clinosim.codes import get_system_uri
    from clinosim.locale.i18n import t
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref

    parsed = _read_metabolic_screen_ext(ctx)
    if parsed is None:
        return []
    ext, patient_id, encounter_id, lang = parsed
    if ext.get("result_pending"):
        return []  # no result is known at the snapshot (Issue #4344)

    loinc = loinc_for("newborn_screen", "overall_interpretation")
    display_en = "Newborn screening report - overall interpretation"
    category_display = "Laboratory"
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": _metabolic_screen_observation_id(patient_id),
        "status": "final",
        "category": [
            {
                "coding": [
                    {
                        "system": get_system_uri("hl7-observation-category"),
                        "code": "laboratory",
                        "display": category_display,
                    }
                ],
                "text": _label("newborn_category_text", "laboratory", lang),
            }
        ],
        "code": {
            "coding": [{"system": get_system_uri("loinc"), "code": loinc, "display": display_en}],
            "text": registry_display("loinc", loinc, lang) or display_en,
        },
        "subject": patient_ref(patient_id),
        "basedOn": [{"reference": f"ServiceRequest/{_metabolic_screen_sr_id(patient_id)}"}],
        "specimen": {"reference": f"Specimen/{_metabolic_screen_specimen_id(patient_id)}"},
    }
    if performer := _screening_lab_performer(ctx):
        resource["performer"] = performer
    outcome_concept = _metabolic_screen_outcome_concept(ext, lang)
    if outcome_concept is not None:
        resource["valueCodeableConcept"] = outcome_concept
    else:
        outcome_key = str(ext.get("outcome_key") or "")
        resource["valueString"] = t(
            "newborn_screen.conclusion_pass" if outcome_key == "pass" else "newborn_screen.conclusion_refer",
            lang,
        )
    resource.update(_metabolic_screen_timing(ext))
    if encounter_id:
        resource["encounter"] = _encounter_ref(encounter_id)
    return [resource]


def _bb_newborn_metabolic_screen_diagnostic_report(ctx: Any) -> list[dict]:
    """Emit the aggregate `DiagnosticReport` for the newborn tandem-MS
    metabolic screen (#1252 N6b). LOINC 54089-8, category laboratory
    (hl7 v2-0074 "LAB"), `conclusionCode` carrying the SNOMED pass / refer
    outcome from the shared sub-seed (`build_metabolic_screen_workflow_data`).
    `result[]` references the overall-interpretation Observation (57130-7);
    per-analyte results are not modelled.
    """
    from clinosim.codes import get_system_uri
    from clinosim.locale.i18n import t
    from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref

    parsed = _read_metabolic_screen_ext(ctx)
    if parsed is None:
        return []
    ext, patient_id, encounter_id, lang = parsed

    dr_id = _metabolic_screen_dr_id(patient_id)
    sr_id = _metabolic_screen_sr_id(patient_id)
    spec_id = _metabolic_screen_specimen_id(patient_id)

    dr_loinc = str(ext.get("dr_code_loinc") or loinc_for("newborn_screen", "panel"))
    dr_display = str(ext.get("dr_code_display") or "Newborn screening panel")
    # ``dr_code_display_<lang>`` generalises the previous
    # ``dr_code_display_ja`` field; fallback to the base slot.
    dr_display_local = str(ext.get(f"dr_code_display_{lang}") or dr_display)
    dr_cat_code = str(ext.get("dr_category_code") or "LAB")
    dr_cat_display = str(ext.get("dr_category_display") or "Laboratory")

    pending = bool(ext.get("result_pending"))
    outcome_key = str(ext.get("outcome_key") or "")
    conclusion = t(
        "newborn_screen.conclusion_pass" if outcome_key == "pass" else "newborn_screen.conclusion_refer",
        lang,
    )

    resource: dict[str, Any] = {
        "resourceType": "DiagnosticReport",
        "id": dr_id,
        "identifier": [
            {
                "system": "urn:clinosim:identifier:newborn-metabolic-screen-dr-key",
                "value": f"{patient_id}-nmscr-dr",
            }
        ],
        "status": "registered" if pending else "final",
        "category": [
            {
                "coding": [
                    {
                        "system": get_system_uri("hl7-diagnostic-service-section"),
                        "code": dr_cat_code,
                        "display": dr_cat_display,
                    }
                ],
                "text": _label("newborn_category_text", "laboratory", lang),
            }
        ],
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": dr_loinc,
                    # Issue #3127: the LOINC display; the report name is text.
                    "display": registry_display("loinc", dr_loinc, "en") or dr_display,
                }
            ],
            "text": dr_display_local,
        },
        "subject": patient_ref(patient_id),
        "basedOn": [{"reference": f"ServiceRequest/{sr_id}"}],
        "specimen": [{"reference": f"Specimen/{spec_id}"}],
    }
    if not pending:
        resource["conclusion"] = conclusion
    if performer := _screening_lab_performer(ctx):
        resource["performer"] = performer
    if pending:
        # Collected, not yet reported at the snapshot (Issue #4344): no conclusion, result or issued time.
        resource["effectiveDateTime"] = _iso(ext.get("collected_datetime"))
        if encounter_id:
            resource["encounter"] = _encounter_ref(encounter_id)
        return [resource]
    outcome_concept = _metabolic_screen_outcome_concept(ext, lang)
    if outcome_concept is not None:
        resource["conclusionCode"] = [outcome_concept]
    resource["result"] = [{"reference": f"Observation/{_metabolic_screen_observation_id(patient_id)}"}]
    resource.update(_metabolic_screen_timing(ext))
    if encounter_id:
        resource["encounter"] = _encounter_ref(encounter_id)
    return [resource]
