"""FHIR R4 chronic-disease stage-scale Observation builder.

Emits one Observation per (patient, scale) carrying the latest known
clinical stage for scaled chronic conditions whose stage string is
already populated on ``chronic_conditions[].stage``:

- G20 (Parkinson's disease) → Hoehn & Yahr 1-5
- G35 (Multiple sclerosis) → banded EDSS (0-2 / 2.5-5 / 5.5-7 / 7.5-10)
- I69.1 / I69.3 (post-stroke sequela) → modified Rankin Scale 0-5
- F00 (Dementia) → Clinical Dementia Rating 0.5 / 1 / 2 / 3

One Observation per record per scale — the assessment charted at that record's
visit (Issue #4885), matching real-world outpatient-followup chart review. Pre-fix
no Observation of any of these scales was emitted; downstream readers
could see the ICD on the problem list but had no corresponding score
Observation to anchor severity (feat gap flagged in the v0.6.5 → HEAD
coverage audit).

## Emit shape

- ``category = survey`` (per HL7 v3-ObservationCategory) — these are
  clinician-administered rating scales, not laboratory results.
- ``code.coding[0]`` is always present: LOINC where one exists (mRS =
  75859-9, CDR = 72088-8; verified on tx.fhir.org, Issue #2260), else
  SNOMED CT (Hoehn and Yahr Scale score = 716138005, Kurtzke multiple
  sclerosis rating scale = 273554001; verified on tx.fhir.org, Issue
  #3598). No LOINC observation code exists for the EDSS, and the only LOINC
  H&Y concept (77714-4) is the *modified* H&Y item of the UPDRS.
- ``value`` type varies by scale (R4 has no ``valueDecimal``):
    - mRS → ``valueInteger`` (0-5)
    - CDR / H&Y → ``valueQuantity`` in UCUM ``{score}`` (0.5 / 1 / 2 / 3)
    - EDSS → ``valueRange`` in ``{score}``: the CIF stage is a band such as
      "EDSS 5.5-7", not a point score, so the band is emitted as a range
      rather than inventing a score.
- ``subject`` → Patient reference. ``encounter`` is populated with the
  patient's snapshot-anchored last outpatient followup (or admission
  index encounter when no followup exists) so chart viewers can anchor
  the assessment to a visit.
- ``effectiveDateTime`` = that encounter's admission datetime.
- Deterministic ``id`` derived from ``{patient_id}-{scale_suffix}-{encounter_id}``
  (``{patient_id}-{scale_suffix}`` when the record has no encounter), so every
  record keeps the assessment of its own visit (Issue #4885).

## Determinism

No random draws. Stage comes verbatim from the already-populated
``chronic_conditions[].stage`` written at activator / aging-hook time;
this builder reads it, never advances it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from clinosim.codes.loinc import loinc_coding
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.locale.loader import narrative_label
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, survey_category
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)


@dataclass(frozen=True)
class _ScaleSpec:
    """Single source of truth for one rating scale's FHIR emit shape.

    ``icd_base`` is matched against ``code.split('.')[0]``. ``prefix`` is
    the stage-string tag written by ``patient.activator._generate_stage``.
    ``loinc`` is ``None`` for scales without a LOINC observation code; then
    ``snomed`` names the SNOMED CT concept (every scale has one of the two).
    ``value_key`` is the FHIR value[x] slot name (``valueInteger`` /
    ``valueQuantity`` / ``valueRange``); ``value_parser`` converts the
    raw stage string to a number (or a ``(low, high)`` band for
    ``valueRange``), returning ``None`` on parse failure (unparseable
    stages fall out of the emit — no fabrication).
    """

    icd_base: str
    prefix: str
    suffix: str
    loinc: str | None
    display: str
    value_key: str
    value_parser: Callable[[str], Any]
    snomed: str | None = None


def _parse_mrs(stage: str) -> int | None:
    try:
        return int(stage.split()[1])
    except (ValueError, IndexError):
        return None


def _parse_cdr(stage: str) -> float | None:
    try:
        return float(stage.split()[1])
    except (ValueError, IndexError):
        return None


def _parse_score(stage: str) -> float | None:
    """``"H&Y 3"`` → ``3.0`` (fractional stages such as 2.5 are kept)."""
    return _parse_cdr(stage)


def _parse_band(stage: str) -> tuple[float, float] | None:
    """``"EDSS 2.5-5"`` → ``(2.5, 5.0)``; ``None`` when not a ``lo-hi`` band."""
    try:
        low, high = stage.split()[1].split("-")
        return float(low), float(high)
    except (ValueError, IndexError):
        return None


def _score_quantity(value: float) -> dict[str, Any]:
    """A rating-scale score as a UCUM ``{score}`` Quantity (whole numbers
    are written as integers, ``0.5`` stays ``0.5``)."""
    return ucum_quantity(int(value) if float(value).is_integer() else value, "{score}")


def _value_element(spec: _ScaleSpec, value: Any) -> Any:
    if spec.value_key == "valueQuantity":
        return _score_quantity(value)
    if spec.value_key == "valueRange":
        return {"low": _score_quantity(value[0]), "high": _score_quantity(value[1])}
    return value


# (icd_base, scale_key) → spec. One row per emitted scale.
_SCALE_SPECS: dict[str, _ScaleSpec] = {
    "mrs": _ScaleSpec(
        icd_base="I69",
        prefix="mRS ",
        suffix="mrs",
        loinc="75859-9",  # Modified rankin scale (was 72136-5, a VTE-risk code)
        display="Modified Rankin Scale",
        value_key="valueInteger",
        value_parser=_parse_mrs,
    ),
    "hy": _ScaleSpec(
        icd_base="G20",
        prefix="H&Y ",
        suffix="hy",
        loinc=None,  # LOINC has only the *modified* H&Y UPDRS item (77714-4).
        snomed="716138005",  # Hoehn and Yahr Scale score
        display="Hoehn and Yahr stage",
        value_key="valueQuantity",
        value_parser=_parse_score,
    ),
    "edss": _ScaleSpec(
        icd_base="G35",
        prefix="EDSS ",
        suffix="edss",
        loinc=None,  # No LOINC EDSS observation code exists (77691-7 is not a LOINC code).
        snomed="273554001",  # Kurtzke multiple sclerosis rating scale (the EDSS)
        display="Expanded Disability Status Scale score",
        value_key="valueRange",
        value_parser=_parse_band,
    ),
    "cdr": _ScaleSpec(
        icd_base="F00",
        prefix="CDR ",
        suffix="cdr",
        loinc="72088-8",  # Clinical Dementia Rating scale [CDR] (was 72172-0, the MoCA total)
        display="Clinical Dementia Rating Global score",
        value_key="valueQuantity",
        value_parser=_parse_cdr,
    ),
}

# Reverse index: (icd_base, stage_prefix) → spec. The prefix guard lets a
# future stage system reusing the same ICD base route to a different
# spec; the parser is still what rejects unparseable stage strings.
_SPEC_BY_ICD: dict[str, _ScaleSpec] = {s.icd_base: s for s in _SCALE_SPECS.values()}


STAGE_SCALE_OBSERVATION_ID_PREFIX = "stage-"
STAGE_SCALE_OBSERVATION_KEY_SYSTEM = structural_key_system("stage-scale-observation-key")

# Chart-review anchor: production CIF uses ``encounter_type ∈
# {"outpatient", "inpatient", "emergency"}``. Outpatient is the only
# realistic venue for an annual rating-scale assessment; the fallback
# chain in ``_pick_anchor_encounter`` handles patients without one.
_FOLLOWUP_ENCOUNTER_TYPES: frozenset[str] = frozenset({"outpatient"})


def _resolve_scale_id(structural_key: str) -> str:
    return derive_opaque_id(STAGE_SCALE_OBSERVATION_ID_PREFIX, structural_key)


def _classify_stage(icd_code: str, stage: str) -> tuple[_ScaleSpec, Any] | None:
    """Map ``(ICD code, stage string)`` to ``(spec, parsed_value)``.

    Returns ``None`` when the ICD base is not one of the four tracked
    scales, the stage is empty, the prefix doesn't match the spec (a
    future stage system on the same ICD without this mapping), or the
    parser rejects the value. Any of these drops the Condition from the
    emit — the conservative behavior (no fabrication).
    """
    if not stage:
        return None
    spec = _SPEC_BY_ICD.get(icd_code.split(".")[0])
    if spec is None or not stage.startswith(spec.prefix):
        return None
    parsed = spec.value_parser(stage)
    if parsed is None:
        return None
    return spec, parsed


def _pick_anchor_encounter(encounters: list[dict], snapshot_date: str | None) -> dict | None:
    """Pick the encounter to anchor the Observation to.

    Preference order:
    1. The latest outpatient encounter at or before ``snapshot_date``
       (chart-review semantics — the most recent clinic visit on which
       an annual rating scale might realistically be documented).
    2. The latest encounter of any type at or before ``snapshot_date``
       (fallback for patients with only inpatient / ED contact).
    3. The last encounter in the record (fallback for cohorts without
       a snapshot date pin).

    Returns ``None`` only when the record has no encounters at all —
    the caller then skips the emit (an orphan Observation with no
    anchor is less useful than silence).
    """
    if not encounters:
        return None
    cutoff = (snapshot_date or "9999-12-31")[:10]

    def admit_key(enc: dict) -> str:
        return str(get_attr_or_key(enc, "admission_datetime", "") or "")[:10]

    def enc_type(enc: dict) -> str:
        return str(get_attr_or_key(enc, "encounter_type", "") or "").lower()

    best_followup: dict | None = None
    best_followup_key = ""
    best_any: dict | None = None
    best_any_key = ""
    for enc in encounters:
        key = admit_key(enc)
        if key > cutoff:
            continue
        if key > best_any_key:
            best_any_key = key
            best_any = enc
        if enc_type(enc) in _FOLLOWUP_ENCOUNTER_TYPES and key > best_followup_key:
            best_followup_key = key
            best_followup = enc
    if best_followup is not None:
        return best_followup
    if best_any is not None:
        return best_any
    return encounters[-1]


def _build_one_observation(
    spec: _ScaleSpec,
    value: Any,
    patient_id: str,
    encounter_id: str,
    effective_dt: str,
    lang: str = "en",
) -> dict[str, Any]:
    """Assemble one FHIR stage-scale Observation."""
    # Issue #4885: one assessment per visit. The id carries the anchor encounter, so
    # each record writes its own Observation, dated at its own visit; a patient-scoped
    # id made the export keep one record's copy, which another record's document
    # section then listed although it was dated after that document.
    structural_key = f"{patient_id}-{spec.suffix}-{encounter_id}" if encounter_id else f"{patient_id}-{spec.suffix}"
    # Issue #3031: the scale named in the output language (stage_scale labels).
    code_block: dict[str, Any] = {"text": narrative_label("stage_scale", spec.suffix, lang, fallback=spec.display)}
    if spec.loinc is not None:
        code_block["coding"] = [loinc_coding(spec.loinc, "en")]
    elif spec.snomed is not None:
        code_block["coding"] = dual_slot_concept("snomed-ct", spec.snomed, lang)["coding"]

    obs: dict[str, Any] = {
        "resourceType": "Observation",
        "id": _resolve_scale_id(structural_key),
        "identifier": [wrap_as_identifier(structural_key, STAGE_SCALE_OBSERVATION_KEY_SYSTEM)],
        "status": "final",
        "category": survey_category(lang),
        "code": code_block,
        "subject": patient_ref(patient_id),
        spec.value_key: _value_element(spec, value),
    }
    if effective_dt:
        obs["effectiveDateTime"] = effective_dt
    if encounter_id:
        obs["encounter"] = encounter_ref(encounter_id)
    return obs


def build_stage_scale_observations(
    patient_data: dict,
    encounters: list[dict],
    snapshot_date: str | None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Return the list of stage-scale Observations for one patient
    (``code.text`` and category text in ``lang``).

    One Observation per tracked scale (mRS / H&Y / EDSS / CDR) when
    the patient carries a correspondingly-staged chronic condition.
    An empty list for patients with none of the four conditions.

    Dedup: if a patient somehow carries two Conditions mapping to the
    same scale (e.g. both I69.1 and I69.3, both with populated mRS),
    the first wins — a single mRS score at snapshot time matches
    chart-review reality better than two conflicting entries.
    """
    patient_id = str(patient_data.get("patient_id", "") or "")
    if not patient_id:
        return []
    chronics = patient_data.get("chronic_conditions") or []
    if not chronics:
        return []

    anchor_enc = _pick_anchor_encounter(encounters, snapshot_date)
    encounter_id = str(get_attr_or_key(anchor_enc, "encounter_id", "") or "") if anchor_enc else ""
    enc_admit = str(get_attr_or_key(anchor_enc, "admission_datetime", "") or "") if anchor_enc else ""
    effective_dt = to_fhir_datetime(enc_admit) if enc_admit else ""

    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for cond in chronics:
        classified = _classify_stage(
            str(get_attr_or_key(cond, "code", "") or ""),
            str(get_attr_or_key(cond, "stage", "") or ""),
        )
        if classified is None:
            continue
        spec, value = classified
        if spec.suffix in seen:
            continue
        seen.add(spec.suffix)
        out.append(_build_one_observation(spec, value, patient_id, encounter_id, effective_dt, lang))
    return out


def _bb_stage_scale_observations(ctx: BundleContext) -> list[dict]:
    """Bundle builder: emit one Observation per (patient, scale) for
    the four tracked chronic-disease rating scales.

    Registered in ``_BUNDLE_BUILDERS`` after ``_bb_anthropometrics``.
    """
    patient_data = ctx.patient_data or {}
    encounters = ctx.record.get("encounters", []) or []
    return build_stage_scale_observations(patient_data, encounters, ctx.snapshot_date, lang_for(ctx.country))
