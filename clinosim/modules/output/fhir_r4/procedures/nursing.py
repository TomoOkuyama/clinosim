"""FHIR R4 nursing flowsheet builders (category=survey Observations).

NEWS2, GCS, Braden, Morse, ADL (Barthel), and 24h intake/output.
Extracted from _fhir_observations.py in PR3 (AD-55 Module Foundation
Refactor final piece). The ctx-taking builder imports the shared
BundleContext from _fhir_common, so this module never imports back
through the adapter (no cycle).
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri
from clinosim.codes.loinc import loinc_coding
from clinosim.codes.snomed_concepts import NEWS2_SCALE
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import narrative_label
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.observation.nursing import gcs_components
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, survey_category, system_coding
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    attributed_encounter_id,
    encounter_attribution,
    vital_sign_encounter_id,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    dated_record_occurrences,
    dated_record_structural_key,
    derive_opaque_id,
    structural_key_system,
    vital_set_occurrences,
    vital_sign_structural_key,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

# Nurse-shift-plausible clock time for post-admission assessments
# (Issue #1437). Day-0 assessments emit at the encounter's actual
# admission time; day-N (N>=1) assessments emit at this hour on the
# assessment date, preserving the encounter's timezone.
_POST_ADMIT_SHIFT_TIME = time(9, 0)

# A 24-hour fluid volume (intake, urine output, total output) is a rate: LOINC
# 9108-2, 9192-6 and 9262-7 measure volume per 24 hours, so the quantity's unit
# is mL per 24 hours, not mL (Issue #4835). Display unit and its UCUM code.
_VOLUME_PER_DAY_UNIT = "mL/24h"
_VOLUME_PER_DAY_UCUM = "mL/(24.h)"


def _resolve_assessment_effective(
    assessment_date: Any,
    encounters: list[dict[str, Any]] | None,
) -> str:
    """Compute an ``effectiveDateTime`` string for an assessment Observation.

    Issue #1437: the CIF ADL / nursing-risk / intake-output generators
    store ``date`` as a Python ``date`` (day precision) — Barthel, Braden,
    Morse, intake-total, urine-output, and output-total Observations all
    inherit that. Feeding a bare date through ``to_fhir_datetime`` yields
    ``2026-01-01`` (no time), which the FHIR output layer expands to
    ``2026-01-01T00:00:00`` — precedent to the Encounter's actual
    ``period.start`` for any admission whose hour is later than midnight.

    This helper resolves the emit-time value so the invariant
    ``Observation.effectiveDateTime >= Encounter.period.start`` holds:

    - a ``datetime`` value passes through unchanged (already has a
      time component),
    - a ``date`` value on the admission day is combined with the
      encounter's actual admission time (day-0 nurse assessment
      on arrival),
    - a ``date`` value on a later day is combined with the
      day-shift hour (09:00) while preserving the encounter's
      timezone,
    - anything else (unparseable) is forwarded to ``to_fhir_datetime``
      unchanged so no data is lost.

    Empty / None returns an empty string just like ``to_fhir_datetime``.
    """
    if assessment_date is None or assessment_date == "":
        return ""
    if isinstance(assessment_date, datetime):
        return to_fhir_datetime(assessment_date)
    # Coerce string date-only ("2026-01-01") to date so the combine path
    # is exercised uniformly. Test fixtures may pass either shape.
    _fallback_date: date | None = None
    if isinstance(assessment_date, date):
        _fallback_date = assessment_date
    elif isinstance(assessment_date, str):
        try:
            if len(assessment_date) == 10 and assessment_date[4] == "-" and assessment_date[7] == "-":
                _fallback_date = date.fromisoformat(assessment_date)
        except (ValueError, TypeError):
            _fallback_date = None
    if _fallback_date is None:
        return to_fhir_datetime(assessment_date)

    admit_dt = _resolve_admission_datetime(encounters)
    if admit_dt is None:
        combined = datetime.combine(_fallback_date, _POST_ADMIT_SHIFT_TIME)
    elif _fallback_date == admit_dt.date():
        combined = datetime.combine(_fallback_date, admit_dt.time())
        if admit_dt.tzinfo is not None:
            combined = combined.replace(tzinfo=admit_dt.tzinfo)
    else:
        combined = datetime.combine(_fallback_date, _POST_ADMIT_SHIFT_TIME)
        if admit_dt.tzinfo is not None:
            combined = combined.replace(tzinfo=admit_dt.tzinfo)
    return to_fhir_datetime(combined)


def _resolve_admission_datetime(encounters: list[dict[str, Any]] | None) -> datetime | None:
    """Return the primary encounter's ``admission_datetime`` as a datetime,
    or ``None`` if no encounter carries one. String and datetime shapes
    are both accepted (CIF JSON hydrates timestamps as strings; in-process
    records carry datetime objects)."""
    if not encounters:
        return None
    for enc in encounters:
        adm = enc.get("admission_datetime") if isinstance(enc, dict) else None
        if adm is None or adm == "":
            continue
        if isinstance(adm, datetime):
            return adm
        if isinstance(adm, str):
            try:
                return datetime.fromisoformat(adm.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
    return None


# === Issue #854 Bucket A row 4 (PR-obs-vs): opaque scoring Observation.id ===
# GCS and NEWS2 vital-derived scoring Observations. Same pattern as
# PR #357 / #863 / #867 / #868 / #869 / #878 (lab Observation) / this-PR
# (vs-* vitals). Each scoring family owns its own PUBLIC key-system URI
# so downstream consumers can distinguish gcs / news2 identifiers at a
# glance; a single generic ``score-observation-key`` would collapse the
# semantic distinction that today's ``gcs-`` / ``news2-`` prefixes carry.
#
# Structural key = :func:`vital_sign_structural_key` (Issue #4347):
#     ``{enc or patient_id}-{timestamp}-{gcs|news2}``
# never the 0-based index in the ``vital_signs`` list.
#
# Braden / Morse / Barthel / intake / urine / output scoring
# Observations emitted below stay on their pre-#854 compound id in this
# PR — they land in the follow-on PR-obs-standalone (Issue #854 Bucket A
# row 4 continuation) so this PR's diff stays reviewable.
GCS_SCORE_ID_PREFIX = "gcs-"
NEWS2_SCORE_ID_PREFIX = "news2-"
GCS_SCORE_KEY_SYSTEM = structural_key_system("gcs-score-observation-key")
NEWS2_SCORE_KEY_SYSTEM = structural_key_system("news2-score-observation-key")


def _resolve_gcs_score_id(structural_key: str) -> str:
    """Return the FHIR Observation.id for a GCS scoring observation.

    Shape: ``gcs-{sha256(structural_key)[:12]}`` = 16 chars, fixed.
    See :data:`GCS_SCORE_KEY_SYSTEM` for the round-trip identifier.
    """
    return derive_opaque_id(GCS_SCORE_ID_PREFIX, structural_key)


def _resolve_news2_score_id(structural_key: str) -> str:
    """Return the FHIR Observation.id for a NEWS2 scoring observation.

    Shape: ``news2-{sha256(structural_key)[:12]}`` = 18 chars, fixed.
    See :data:`NEWS2_SCORE_KEY_SYSTEM` for the round-trip identifier.
    """
    return derive_opaque_id(NEWS2_SCORE_ID_PREFIX, structural_key)


# === Issue #854 Bucket A row 4 (PR-obs-standalone): remaining nursing families ===
# Each family follows the same pattern as gcs / news2 above (PR-obs-vs).
# Structural key = pre-#854 id body (without prefix): ``{enc or patient_id}-{i}``.
BRADEN_SCORE_ID_PREFIX = "braden-"
MORSE_SCORE_ID_PREFIX = "morse-"
BARTHEL_SCORE_ID_PREFIX = "barthel-"
INTAKE_OBSERVATION_ID_PREFIX = "intake-"
URINE_OUTPUT_OBSERVATION_ID_PREFIX = "urine-"
OUTPUT_OBSERVATION_ID_PREFIX = "output-"

BRADEN_SCORE_KEY_SYSTEM = structural_key_system("braden-score-observation-key")
MORSE_SCORE_KEY_SYSTEM = structural_key_system("morse-score-observation-key")
BARTHEL_SCORE_KEY_SYSTEM = structural_key_system("barthel-score-observation-key")
INTAKE_OBSERVATION_KEY_SYSTEM = structural_key_system("intake-observation-key")
URINE_OUTPUT_OBSERVATION_KEY_SYSTEM = structural_key_system("urine-output-observation-key")
OUTPUT_OBSERVATION_KEY_SYSTEM = structural_key_system("fluid-output-observation-key")


def _resolve_braden_score_id(structural_key: str) -> str:
    return derive_opaque_id(BRADEN_SCORE_ID_PREFIX, structural_key)


def _resolve_morse_score_id(structural_key: str) -> str:
    return derive_opaque_id(MORSE_SCORE_ID_PREFIX, structural_key)


def _resolve_barthel_score_id(structural_key: str) -> str:
    return derive_opaque_id(BARTHEL_SCORE_ID_PREFIX, structural_key)


def _resolve_intake_observation_id(structural_key: str) -> str:
    return derive_opaque_id(INTAKE_OBSERVATION_ID_PREFIX, structural_key)


def _resolve_urine_output_observation_id(structural_key: str) -> str:
    return derive_opaque_id(URINE_OUTPUT_OBSERVATION_ID_PREFIX, structural_key)


def _resolve_output_observation_id(structural_key: str) -> str:
    return derive_opaque_id(OUTPUT_OBSERVATION_ID_PREFIX, structural_key)


# Glasgow coma score eye opening / verbal / motor (tx.fhir.org $lookup 2026-11-05).
_GCS_COMPONENT_LOINC = ("9267-6", "9270-0", "9268-4")

# Braden subscales (LOINC; tx.fhir.org $lookup 2026-11-05) ↔ CIF fields.
ORDINAL_VALUE_EXTENSION = "http://hl7.org/fhir/StructureDefinition/ordinalValue"


def barthel_components(adl: dict, lang: str) -> list[dict[str, Any]]:
    """The ten Barthel items as Observation components (Issue #2693): each
    item's LOINC code with its LOINC answer and the item score
    (``ordinalValue``). Empty when an item is missing, off its scale, or the
    items do not sum to the total."""
    from clinosim.modules.observation.nursing import barthel_items

    out: list[dict[str, Any]] = []
    total = 0
    for spec in barthel_items():
        score = adl.get(spec["field"])
        if not isinstance(score, int):
            return []
        answer = (spec.get("answers") or {}).get(score)
        if answer is None:
            return []
        total += score
        coding = {
            **loinc_coding(str(answer), lang),
            "extension": [{"url": ORDINAL_VALUE_EXTENSION, "valueDecimal": score}],
        }
        out.append(
            {
                "code": {"coding": [loinc_coding(str(spec["loinc"]), lang)]},
                "valueCodeableConcept": {"coding": [coding]},
            }
        )
    if adl.get("barthel_score") is not None and total != int(adl["barthel_score"]):
        return []
    return out


_MORSE_ITEMS = (
    ("59454-9", "morse_history"),
    ("59455-6", "morse_secondary_dx"),
    ("59456-4", "morse_ambulatory_aid"),
    ("59457-2", "morse_iv"),
    ("59458-0", "morse_gait"),
    ("59459-8", "morse_mental"),
)
_BRADEN_ITEMS = (
    ("38222-6", "braden_sensory"),
    ("38229-1", "braden_moisture"),
    ("38223-4", "braden_activity"),
    ("38224-2", "braden_mobility"),
    ("38225-9", "braden_nutrition"),
    ("38226-7", "braden_friction"),
)

_NEWS2_SETTINGS = frozenset({"inpatient", "emergency", "icu"})


def _bb_nursing_observations(ctx: BundleContext) -> list[dict]:
    """Build FHIR Observation resources for nursing flowsheet data (category=survey).

    Emits observations for:
    - NEWS2 score (clinosim custom `nursing-scores` CS — LOINC 2.82 has no
      canonical NEWS2 code; #269 fix)
    - GCS total (LOINC 9269-2)
    - Braden scale total (LOINC 38227-5)
    - Morse fall risk total (LOINC 59460-6) with fall_risk_level in interpretation
    - Barthel index total (LOINC 96761-2)
    - Fluid intake total 24h (LOINC 9108-2)
    - Urine output 24h (LOINC 9192-6)
    - Fluid output total 24h (LOINC 9262-7)
    """
    enc = ctx.primary_enc_id
    lang = lang_for(ctx.country)
    subject: dict[str, Any] = patient_ref(ctx.patient_id)
    attribution = encounter_attribution(ctx)
    # RM-1: primary_nurse_id as fallback performer for
    # nursing-observation Observations whose source record lacks a
    # measured_by field (nursing risk / ADL / intake-output).
    encounters = ctx.record.get("encounters", []) or []
    default_nurse_id = encounters[0].get("primary_nurse_id", "") if encounters else ""
    out: list[dict] = []

    def _obs_base(obs_id: str, effective: str | None, performer_id: str = "", encounter_id: str = "") -> dict[str, Any]:
        """Return the shared skeleton of a survey Observation.

        RM-1 (cycle 3 tail): performer forwarded when known
        (nursing assessments carry `measured_by` on the source vital or a
        parallel CIF field on assessments themselves).
        """
        resource: dict[str, Any] = {
            "resourceType": "Observation",
            "id": obs_id,
            # Chain #2: JP Core Observation_Common profile.
            **profile_meta("Observation", ctx.country),
            "status": "final",
            "category": survey_category(lang_for(ctx.country)),
            "subject": subject,
        }
        # The encounter ``attribution`` gives for the effective time (Issue #4234).
        eid = encounter_id or enc
        if eid:
            resource["encounter"] = encounter_ref(attributed_encounter_id(attribution, eid, "Observation", effective))
        if effective:
            resource["effectiveDateTime"] = effective
        if performer_id:
            resource["performer"] = [{"reference": f"Practitioner/{performer_id}"}]
        return resource

    # Issue #2644: NEWS2 is an acute-illness early-warning score (Royal College
    # of Physicians), scored in hospital and the ED, not at a clinic visit.
    _enc_types = {str(get_attr_or_key(e, "encounter_type", "") or "") for e in ctx.record.get("encounters") or []} - {
        ""
    }  # an encounter of unknown type does not rule NEWS2 out
    score_news2 = not _enc_types or bool(_enc_types & _NEWS2_SETTINGS)

    # --- Vital signs: NEWS2 and GCS ---
    _vital_sets = ctx.record.get("vital_signs") or []
    _vital_ranks = vital_set_occurrences(_vital_sets, lambda _vs: enc or ctx.patient_id)
    for i, vs in enumerate(_vital_sets):
        ts = vs.get("recorded_datetime")
        effective = to_fhir_datetime(ts) or None

        performer_id = vs.get("measured_by", "") or ""
        # Issue #3243: the ED arrival set is scored on the ED bridge Encounter.
        vs_enc = vital_sign_encounter_id(vs, ctx)
        news2 = vs.get("news2_score")
        if news2 is not None and score_news2:
            # Issue #854 Bucket A row 4 (PR-obs-vs): opaque NEWS2 Observation.id.
            _news2_structural_key = vital_sign_structural_key(
                vs, enc or ctx.patient_id, i, "news2", occurrence=_vital_ranks[i]
            )
            obs = _obs_base(_resolve_news2_score_id(_news2_structural_key), effective, performer_id, vs_enc)
            obs["identifier"] = [wrap_as_identifier(_news2_structural_key, NEWS2_SCORE_KEY_SYSTEM)]
            # Issue #269: NEWS2 does NOT have a canonical LOINC
            # 2.82 code — the previously-used `90557-9` is not in LOINC
            # (the closest entry `90557-0` is unrelated sleep-study data).
            # Emit under a clinosim-owned `nursing-scores` CS instead so
            # validators can either resolve or accept it as a locally-defined
            # coding. Any earlier comment that claimed LOINC coverage
            # here was incorrect.
            _news2_display = registry_display("clinosim-nursing-scores", "NEWS2", lang) or "NEWS2"
            obs["code"] = {
                "coding": [
                    {
                        "system": get_system_uri("clinosim-nursing-scores"),
                        "code": "NEWS2",
                        "display": _news2_display,
                    }
                ],
                "text": _news2_display,
            }
            # LOINC 2.83 carries a generic early-warning-score total (115635-5,
            # method EWS); NEWS2 is one such method, so US output adds it as a
            # second coding. JP Core output is left as-is: the JP validators
            # pin older LOINC (Issue #3202: gated on the profile).
            if not country_profile(ctx.country).uses("jp_core"):
                obs["code"]["coding"].append(loinc_coding("115635-5", lang))
            # Issue #2644: SNOMED CT International 1287358002 National Early
            # Warning Score (tx.fhir.org $lookup 2026-11-05).
            obs["code"]["coding"].append(system_coding("snomed-ct", NEWS2_SCALE, lang_for(ctx.country)))
            obs["valueInteger"] = int(news2)
            out.append(obs)

        gcs = vs.get("gcs_score")
        if gcs is not None:
            # Issue #854 Bucket A row 4 (PR-obs-vs): opaque GCS Observation.id.
            _gcs_structural_key = vital_sign_structural_key(
                vs, enc or ctx.patient_id, i, "gcs", occurrence=_vital_ranks[i]
            )
            obs = _obs_base(_resolve_gcs_score_id(_gcs_structural_key), effective, performer_id, vs_enc)
            obs["identifier"] = [wrap_as_identifier(_gcs_structural_key, GCS_SCORE_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("9269-2", lang)],
                "text": registry_display("loinc", "9269-2", lang) or "Glasgow coma score total",
            }
            obs["valueInteger"] = int(gcs)
            # Issue #2646: eye / verbal / motor components summing to the total.
            obs["component"] = [
                {"code": {"coding": [loinc_coding(code, lang)]}, "valueInteger": value}
                for code, value in zip(_GCS_COMPONENT_LOINC, gcs_components(int(gcs)), strict=True)
            ]
            out.append(obs)

    # --- Nursing risk assessments: Braden and Morse ---
    _nra_records = ctx.record.get("nursing_risk_assessments") or []
    _nra_ranks = dated_record_occurrences(_nra_records, enc or ctx.patient_id)
    for i, nra in enumerate(_nra_records):
        nra_date = nra.get("date")
        # Issue #1437: date-only assessment records emitted at midnight
        # precede the encounter's actual admission hour. Combine with
        # admission time on day 0, day-shift hour on later days.
        effective = _resolve_assessment_effective(nra_date, encounters) or None

        braden = nra.get("braden_total")
        if braden is not None:
            _braden_key = dated_record_structural_key(nra, enc or ctx.patient_id, i, "braden", occurrence=_nra_ranks[i])
            obs = _obs_base(_resolve_braden_score_id(_braden_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_braden_key, BRADEN_SCORE_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("38227-5", lang)],
                "text": registry_display("loinc", "38227-5", lang) or "Braden scale total score",
            }
            obs["valueInteger"] = int(braden)
            # Issue #2647: the six subscales, which sum to the total.
            items = [(code, nra.get(field)) for code, field in _BRADEN_ITEMS]
            if all(value is not None for _code, value in items):
                obs["component"] = [
                    {"code": {"coding": [loinc_coding(code, lang)]}, "valueInteger": int(value)}
                    for code, value in items
                ]
            out.append(obs)

        morse = nra.get("morse_total")
        if morse is not None:
            _morse_key = dated_record_structural_key(nra, enc or ctx.patient_id, i, "morse", occurrence=_nra_ranks[i])
            obs = _obs_base(_resolve_morse_score_id(_morse_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_morse_key, MORSE_SCORE_KEY_SYSTEM)]
            morse_text = registry_display("loinc", "59460-6", lang) or "Fall risk total [Morse Fall Scale]"
            obs["code"] = {
                "coding": [loinc_coding("59460-6", lang)],
                "text": morse_text,
            }
            obs["valueInteger"] = int(morse)
            # Issue #2692: the six items, emitted when they sum to the total.
            m_items = [(code, nra.get(field)) for code, field in _MORSE_ITEMS]
            if all(v is not None for _c, v in m_items) and sum(int(v) for _c, v in m_items) == int(morse):
                obs["component"] = [
                    {"code": {"coding": [loinc_coding(code, lang)]}, "valueInteger": int(value)}
                    for code, value in m_items
                ]
            fall_level = nra.get("fall_risk_level")
            if fall_level:
                # Clinosim Morse risk bands ("low"/"moderate"/"high") → HL7 v3
                # ObservationInterpretation L / N / H.
                # The coding display is the English HL7 display (dual slot,
                # Issue #2337); the risk band goes in text.
                _fall_interp = {"low": "L", "moderate": "N", "high": "H"}
                code_val = _fall_interp.get(str(fall_level).lower(), "N")
                # Issue #3031: the band in the output language.
                interp_text = t(
                    "fhir_emit_text.fall_risk",
                    lang_for(ctx.country),
                    level=narrative_label("fall_risk_level", str(fall_level).lower(), lang_for(ctx.country)),
                )
                obs["interpretation"] = [
                    dual_slot_concept(
                        "hl7-observation-interpretation", code_val, lang_for(ctx.country), text=interp_text
                    )
                ]
            out.append(obs)

    # --- ADL assessments: Barthel index ---
    _adl_records = ctx.record.get("adl_assessments") or []
    _adl_ranks = dated_record_occurrences(_adl_records, enc or ctx.patient_id)
    for i, adl in enumerate(_adl_records):
        adl_date = adl.get("date")
        # Issue #1437: see nursing_risk_assessments comment above.
        effective = _resolve_assessment_effective(adl_date, encounters) or None

        barthel = adl.get("barthel_score")
        if barthel is not None:
            _barthel_key = dated_record_structural_key(
                adl, enc or ctx.patient_id, i, "barthel", occurrence=_adl_ranks[i]
            )
            obs = _obs_base(_resolve_barthel_score_id(_barthel_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_barthel_key, BARTHEL_SCORE_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("96761-2", lang)],
                "text": registry_display("loinc", "96761-2", lang) or "Total score Barthel Index",
            }
            obs["valueInteger"] = int(barthel)
            # Issue #2693: the ten items (LOINC panel 96762-0), when they sum to the total.
            components = barthel_components(adl, lang)
            if components:
                obs["component"] = components
            out.append(obs)

    # --- Intake and output records ---
    _io_records = ctx.record.get("intake_output_records") or []
    _io_ranks = dated_record_occurrences(_io_records, enc or ctx.patient_id)
    for i, io in enumerate(_io_records):
        io_date = io.get("date")
        # Issue #1437: see nursing_risk_assessments comment above.
        effective = _resolve_assessment_effective(io_date, encounters) or None

        # Fluid intake total 24h = iv + oral + other (LOINC 9108-2)
        iv_ml = io.get("intake_iv_ml") or 0
        oral_ml = io.get("intake_oral_ml") or 0
        other_in_ml = io.get("intake_other_ml") or 0
        intake_total = iv_ml + oral_ml + other_in_ml
        if intake_total > 0:
            _intake_key = dated_record_structural_key(io, enc or ctx.patient_id, i, "intake", occurrence=_io_ranks[i])
            obs = _obs_base(_resolve_intake_observation_id(_intake_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_intake_key, INTAKE_OBSERVATION_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("9108-2", lang)],
                "text": registry_display("loinc", "9108-2", lang) or "Fluid intake total 24 hour",
            }
            obs["valueQuantity"] = ucum_quantity(int(intake_total), _VOLUME_PER_DAY_UNIT, code=_VOLUME_PER_DAY_UCUM)
            out.append(obs)

        # Urine output 24h (component; LOINC 9192-6)
        urine_ml = io.get("output_urine_ml")
        if urine_ml is not None:
            _urine_key = dated_record_structural_key(io, enc or ctx.patient_id, i, "urine", occurrence=_io_ranks[i])
            obs = _obs_base(_resolve_urine_output_observation_id(_urine_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_urine_key, URINE_OUTPUT_OBSERVATION_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("9192-6", lang)],
                "text": registry_display("loinc", "9192-6", lang) or "Urine output 24 hour",
            }
            obs["valueQuantity"] = ucum_quantity(int(urine_ml), _VOLUME_PER_DAY_UNIT, code=_VOLUME_PER_DAY_UCUM)
            out.append(obs)

        # Fluid output total 24h = urine + drain + other (aggregate; LOINC 9262-7)
        drain_ml = io.get("output_drain_ml") or 0
        other_out_ml = io.get("output_other_ml") or 0
        output_total = (urine_ml or 0) + drain_ml + other_out_ml
        if output_total > 0:
            _output_key = dated_record_structural_key(io, enc or ctx.patient_id, i, "output", occurrence=_io_ranks[i])
            obs = _obs_base(_resolve_output_observation_id(_output_key), effective, default_nurse_id)
            obs["identifier"] = [wrap_as_identifier(_output_key, OUTPUT_OBSERVATION_KEY_SYSTEM)]
            obs["code"] = {
                "coding": [loinc_coding("9262-7", lang)],
                "text": registry_display("loinc", "9262-7", lang) or "Fluid output total 24 hour",
            }
            obs["valueQuantity"] = ucum_quantity(int(output_total), _VOLUME_PER_DAY_UNIT, code=_VOLUME_PER_DAY_UCUM)
            out.append(obs)

    return out
