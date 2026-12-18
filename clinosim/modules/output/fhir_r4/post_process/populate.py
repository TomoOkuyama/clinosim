"""Post-populate ECS / status coding / condition-tree helpers.

Extracted from ``_fhir_post_process.py`` (Issue #555 PR3, folds Issue #556).

Contains the ``_populate_*`` walkers that fire AFTER every ``_bb_*`` builder
emits a resource — they attach identifier slices, meta.lastUpdated, static
display maps, and JP-CLINS eCS-required fields that are cheaper to inject
here than to weave through every resource-specific builder. Also owns
``_normalize_jp_observation_category`` (the JP-only category rewrite).
Coding displays and CodeableConcept text are set at emit time with
``system_coding`` / ``dual_slot_concept`` (Issue #2375).
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.codes import data_table, get_system_uri, tho
from clinosim.codes import display as registry_display
from clinosim.codes.icd10 import medis_disease_keyno
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import narrative_label
from clinosim.modules._shared import practitioner_name
from clinosim.modules.output.fhir_r4.lib.common import system_coding
from clinosim.modules.output.fhir_r4.lib.fhir_time import derive_meta_last_updated
from clinosim.modules.output.fhir_r4.lib.jp_profiles import JP_RESOURCE_INSTANCE_IDENTIFIER_SYSTEM
from clinosim.modules.output.fhir_r4.post_process.profile import (
    _HL7_OBSERVATION_CATEGORY_SYSTEMS,
    _JP_OBSERVATION_CATEGORY_SYSTEM,
)
from clinosim.reference_data import load_reference_yaml

# Observation.identifier system — internal namespace for clinosim-generated
# Observations. Feedback (2026-07-16) noted that JP_Observation_LabResult_eCS
# declares `identifier` with `min=1`; every Observation now carries this
# identifier populated from `Observation.id`.
_CLINOSIM_OBSERVATION_ID_SYSTEM = "urn:clinosim:observation-id"


# JP-CLINS 1.13.0 JP_Observation_LabResult_eCS profile requires an
# `identifier:resourceIdentifier` slice whose `.system` matches the profile's
# patternUri (spec directly from
# `StructureDefinition-JP-Observation-LabResult-eCS.json`, differential
# element `Observation.identifier:resourceIdentifier.system`). Emitting the
# internal `urn:clinosim:observation-id` alone triggered 30,315 slice-
# minimum-violation errors in the 2026-07-17 v2 fullset validation (v2
# feedback §【最優先 1】, -7.3pp headroom). For JP output we prepend this
# canonical spec URI; the internal urn is preserved as a secondary
# identifier so downstream consumers can still round-trip clinosim
# resources.
_JP_OBSERVATION_RESOURCE_IDENTIFIER_SYSTEM = JP_RESOURCE_INSTANCE_IDENTIFIER_SYSTEM


# HL7 v3 substanceAdminSubstitution CodeSystem (used by JP MR eCS walker to
# convert `substitution.allowedBoolean` -> `substitution.allowedCodeableConcept`
# per Chain 5). Defined at module top-level so the
# test_adapter_does_not_hardcode_code_system_uris invariant continues to hold
# (the URI never appears as a `"system": "..."` literal inside a builder).
_HL7_V3_SUBSTITUTION_SYSTEM = get_system_uri("hl7-v3-substanceadminsubstitution")


# JP-CLINS MedicationRequest.dosageInstruction (Dosage = JP_MedicationDosage_eCS)
# canonical constants (spec fixedUri from
# StructureDefinition-jp-medicationdosage-eCS.json in JP-CLINS 1.13.0).
# The R5020 constraint ("valid Usage-MedicationUsage-codesystem") requires
# exactly one of: MHLW ePrescription code OR the dummy uncoded code.
# clinosim has no MHLW usage-code mapping, so the dummy is the correct choice
# and matches JP-CLINS's own example fixture
# (MedicationRequest-Example-JP-MedReq-PO-TID-2days-dummyUsageCode.json).
#
# Deliberately kept as a module-level constant rather than externalised to
# ``clinosim/codes/data/*.yaml`` per the ``feedback_constants_live_in_external_
# config`` exception: this is a single-site, spec-mandated placeholder that
# only changes when JP-CLINS cuts a new minor version (the comment block
# above pins the exact spec file + section). A yaml extraction would hide
# the fixedUri / R5020-rationale from the yaml reader without decoupling
# any configurable behavior. Reviewed as part of META #1633 P5.
_JP_CLINS_MEDICATION_USAGE_UNCODED_CS = get_system_uri("jp-clins-medication-usage-uncoded")


@cache
def _jp_dosage_ecs() -> dict[str, Any]:
    """JP_MedicationDosage_eCS shapes and fixed values (Issue #3130):
    ``reference_data/jp-medication-dosage-ecs.yaml``."""
    return load_reference_yaml(Path(__file__).resolve().parents[1] / "reference_data" / "jp-medication-dosage-ecs.yaml")


_JP_CLINS_MEDICATION_USAGE_UNCODED_CODE = str(_jp_dosage_ecs()["uncoded_usage"]["code"])


# The usage text when nothing more specific is known (用法未指定), written to
# timing.code.text. The unCoded coding itself carries the display the profile
# fixes (ダミー用法コード, jp-medication-dosage-ecs.yaml; Issue #3130 — the
# Issue #782 factual display in the coding is no longer allowed).
_JP_CLINS_MEDICATION_USAGE_UNCODED_DISPLAY = t("fhir_emit_text.usage_uncoded", "ja")


# A dose amount with nothing else ("35mg", "2 mg", "6mg/kg").
_DOSE_ONLY_TEXT = re.compile(r"[\d.,\s]+[A-Za-zμ%/]+")


def _derive_usage_display_from_timing(repeat: Any) -> str:
    """Derive a human-readable JA usage description from `timing.repeat` when
    possible; returns `""` on any missing/unrecognized shape.

    Examples::

        {"frequency": 1, "period": 1, "periodUnit": "d"} → "1日1回"
        {"frequency": 3, "period": 1, "periodUnit": "d"} → "1日3回"
        {"frequency": 1, "period": 6, "periodUnit": "h"} → "6時間ごと"
        {"frequency": 1, "period": 8, "periodUnit": "h"} → "8時間ごと"

    Anything else (e.g. weekly cadence, missing fields) returns `""` and the
    caller falls back to `_JP_CLINS_MEDICATION_USAGE_UNCODED_DISPLAY`.
    """
    if not isinstance(repeat, dict):
        return ""
    if repeat.get("count") == 1 and not repeat.get("frequency"):
        # Issue #3130: a one-time dose.
        return t("fhir_emit_text.single_dose_usage", "ja")
    freq = repeat.get("frequency")
    period = repeat.get("period")
    unit = repeat.get("periodUnit", "")
    if not isinstance(freq, int) or not isinstance(period, (int, float)):
        return ""
    if unit == "d" and period == 1 and freq >= 1:
        return t("fhir_emit_text.freq_per_day", "ja", n=int(freq))
    if unit == "h" and freq == 1 and period >= 1:
        return t("fhir_emit_text.every_hours", "ja", n=int(period))
    # Issue #3130: weekly / monthly cadences (週1回, 月1回).
    if unit == "wk" and period == 1 and freq >= 1:
        return t("fhir_emit_text.freq_per_week", "ja", n=int(freq))
    if unit == "mo" and period == 1 and freq >= 1:
        return t("fhir_emit_text.freq_per_month", "ja", n=int(freq))
    return ""


# JP_MedicationDosage_eCS declares Dosage.extension:periodOfUse as min=1
# (spec differential slice). The extension's valuePeriod.start marks the day
# the dose becomes effective.
_JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL = (
    "http://jpfhir.jp/fhir/core/Extension/StructureDefinition/JP_MedicationDosage_PeriodOfUse"
)


# The MHLW ePrescription CS is the "coded" alternative to the dummy code. When
# a builder has emitted this system already, the walker leaves it alone.
_JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS = get_system_uri("jp-medication-usage-eprescription")


# Issue #817: Heuristic drug + frequency → MHLW MedicationUsage_ePrescription
# code mapping. Every MHLW code carries a meal-context suffix (朝食後 / 就寝前
# / 頓用条件 / …) because a pure-cadence code (`1日1回` without meal-context)
# does not exist in the CS (verified against
# `jpfhir-terminology#2.2611.0/CodeSystem-mhlw-medication-usage-jami-cs.json`,
# 2,000 codes). The clinosim CIF `Order` model has no `meal_relation` field,
# so we infer a clinically plausible meal-context per drug class and fall
# back to a frequency default when no drug-specific rule matches. Emits the
# dummy uncoded code when the (drug, frequency) tuple does not resolve.
#
# Coverage on JP p=10000 s500 sample: ~65% real MHLW codes, ~35% dummy.
# Never fabricates when uncertain (drug outside table + no clean default).
#
# Format: drug name → meal-context string. Meal-context strings match the
# JP-CLINS example fixture displays exactly, so the reverse (context →
# code) lookup uses the same tokens as the CS's `.display` values.

# Drug-specific JA dosing conventions (QD/BID/TID meal-context,
# QD/BID/TID implied-freq, and PRN MHLW condition codes) are
# consolidated in `reference_data/clinosim-drug-dosing-conventions.yaml`.
# The module-level dicts below are retained as thin yaml-backed
# aliases so every existing consumer (`_resolve_mhlw_usage_code` and
# `_resolve_implied_freq`) keeps working with no call-site changes.


@cache
def _drug_dosing_conventions() -> dict[str, dict[str, Any]]:

    raw = load_reference_yaml(
        Path(__file__).resolve().parents[1] / "reference_data" / "clinosim-drug-dosing-conventions.yaml"
    )
    drugs = raw.get("drugs") or {}
    out: dict[str, dict[str, Any]] = {}
    for name, row in drugs.items():
        if isinstance(row, dict):
            out[str(name)] = row
    return out


def _drug_meal_context_by_freq(freq_label: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, row in _drug_dosing_conventions().items():
        if row.get("freq_implied") == freq_label and isinstance(row.get("meal_context"), str):
            out[name] = str(row["meal_context"])
    return out


def _drug_implied_freq_set(freq_label: str) -> set[str]:
    return {name for name, row in _drug_dosing_conventions().items() if row.get("freq_implied") == freq_label}


def _drug_prn_mhlw_code() -> dict[str, str]:
    out: dict[str, str] = {}
    for name, row in _drug_dosing_conventions().items():
        prn = row.get("prn_mhlw") if isinstance(row, dict) else None
        if isinstance(prn, dict) and "code" in prn:
            out[name] = str(prn["code"])
    return out


# QD (1日1回) — statins → 就寝前, PPIs → 朝食前, bisphosphonates →
# 起床時, everything else → 朝食後 (JA outpatient default). Row details
# live in the yaml.
_DRUG_QD_MEAL_CONTEXT: dict[str, str] = _drug_meal_context_by_freq("qd")
_DRUG_BID_MEAL_CONTEXT: dict[str, str] = _drug_meal_context_by_freq("bid")
_DRUG_TID_MEAL_CONTEXT: dict[str, str] = _drug_meal_context_by_freq("tid")
_DRUG_IMPLIED_FREQ_QD: set[str] = _drug_implied_freq_set("qd")
_DRUG_IMPLIED_FREQ_BID: set[str] = _drug_implied_freq_set("bid")
_DRUG_IMPLIED_FREQ_TID: set[str] = _drug_implied_freq_set("tid")
_DRUG_PRN_MHLW_CODE: dict[str, str] = _drug_prn_mhlw_code()


# MHLW eCS non-oral route markers live in
# `fhir_r4/reference_data/mhlw-ecs-non-oral-route-markers.yaml` (Finding 3).
@cache
def _non_oral_route_markers() -> frozenset[str]:

    raw = load_reference_yaml(
        Path(__file__).resolve().parents[1] / "reference_data" / "mhlw-ecs-non-oral-route-markers.yaml"
    )
    return frozenset(str(m) for m in (raw.get("non_oral_route_markers", []) or []))


# MHLW MedicationUsage_ePrescription CS dispatch tables. Authority yaml:
# `clinosim/codes/data/clinosim-jp-medication-usage-codes.yaml` (hardcoded-
# review Phase A5). Three independent dispatch families kept as
# module-level aliases so every call site stays unchanged.


@cache
def _mhlw_medication_usage_code_raw() -> dict[str, Any]:
    """Load the MHLW medication-usage CS dispatch yaml."""

    return data_table("clinosim-jp-medication-usage-codes")


def _default_meal_context_by_freq_from_yaml() -> dict[int, str]:
    raw = _mhlw_medication_usage_code_raw().get("default_meal_context_by_freq", {}) or {}
    return {int(k): str(v) for k, v in raw.items()}


def _freq_context_to_mhlw_code_from_yaml() -> dict[tuple[int, str], str]:
    raw = _mhlw_medication_usage_code_raw().get("freq_context_to_code", {}) or {}
    out: dict[tuple[int, str], str] = {}
    for key, code in raw.items():
        freq_str, _, meal = str(key).partition("|")
        out[(int(freq_str), meal)] = str(code)
    return out


def _hourly_cadence_mhlw_code_from_yaml() -> dict[int, str]:
    raw = _mhlw_medication_usage_code_raw().get("hourly_cadence_by_freq", {}) or {}
    return {int(k): str(code) for k, code in raw.items()}


_DEFAULT_MEAL_CONTEXT_BY_FREQ: dict[int, str] = _default_meal_context_by_freq_from_yaml()
_FREQ_CONTEXT_TO_MHLW_CODE: dict[tuple[int, str], str] = _freq_context_to_mhlw_code_from_yaml()
_HOURLY_CADENCE_MHLW_CODE: dict[int, str] = _hourly_cadence_mhlw_code_from_yaml()


def _resolve_mhlw_usage_code_and_display(
    drug_text: str,
    freq: int | None,
    period: int | None,
    period_unit: str,
    route_text: str = "",
    as_needed: bool = False,
) -> tuple[str, str] | None:
    """Return (MHLW code, display) or None; the display is read from the fetched jpfhir-terminology package."""
    code = _resolve_mhlw_usage_code(drug_text, freq, period, period_unit, route_text, as_needed)
    if code is None:
        return None
    return code, registry_display("jp-medication-usage-eprescription", code, "ja") or ""


def _resolve_mhlw_usage_code(
    drug_text: str,
    freq: int | None,
    period: int | None,
    period_unit: str,
    route_text: str = "",
    as_needed: bool = False,
) -> str | None:
    """Return the MHLW code or None when the (drug, cadence) tuple
    does not map to a coded entry.

    Resolution order:
        1. Non-oral route → None (MHLW ePrescription CS has 0 injection
           codes; emitting an oral meal-context code for an IV/SC/IM
           drug is semantically wrong).
        2. As-needed dosage (``as_needed``, Issue #3675) → the drug's PRN
           condition code, or None when it has none (never a cadence or
           meal-context code: an as-needed dose has a trigger, not a
           schedule). A scheduled dosage never takes the PRN code.
        3. Fixed-interval hourly cadence (Q3H / Q6H / Q8H / Q12H)
           expressed as (freq, period=1, periodUnit='d') → the
           matching entry in `_HOURLY_CADENCE_MHLW_CODE`.
        4. Daily cadence + drug/freq default meal-context → the
           matching `(freq, ctx)` entry in `_FREQ_CONTEXT_TO_MHLW_CODE`.
        5. Missing cadence + drug in `_DRUG_IMPLIED_FREQ_*` → infer
           freq from the drug's clinical convention (statins→QD,
           biguanides→BID, etc.).
        6. Otherwise → None (caller falls back to dummy).

    Not deterministic-per-encounter (returns identical outputs for the
    same input); intended to be a pure lookup called from
    `_populate_jp_medication_dosage_ecs_fields`.
    """
    # Path 1: non-oral route filter — MHLW MedicationUsage_ePrescription
    # CS is oral/topical/sublingual only; 0 injection codes exist.
    if route_text:
        rt = route_text.strip()
        if rt in _non_oral_route_markers():
            return None

    # Path 2: PRN condition-based codes bypass the (freq, meal-context)
    # table — an as-needed dose has a trigger condition, not a cadence. The
    # dosage's own as-needed state decides (Issue #3675): the code follows
    # `asNeededBoolean`, not the drug name.
    if as_needed:
        return _DRUG_PRN_MHLW_CODE.get(drug_text)

    # Path 3: fixed-interval hourly cadence (Q3H / Q6H / Q8H / Q12H).
    # Recognises the shape `freq=N, period=1, periodUnit='d'` for
    # `N in {2, 3, 4, 8}` — the four rates the MHLW CS carries.
    if (
        isinstance(freq, int)
        and isinstance(period, (int, float))
        and period_unit == "d"
        and period == 1
        and freq in _HOURLY_CADENCE_MHLW_CODE
        # Do not intercept freq values that _FREQ_CONTEXT_TO_MHLW_CODE
        # covers with a meal-context code (2/3/4). The hourly-cadence
        # code is a strict "equal-spacing / no meal marker" alternative
        # — use it only when the drug has NO meal-context assignment
        # (i.e. would fall to the frequency default).
        and drug_text not in _DRUG_QD_MEAL_CONTEXT
        and drug_text not in _DRUG_BID_MEAL_CONTEXT
        and drug_text not in _DRUG_TID_MEAL_CONTEXT
        # Only take Q3H (freq=8) directly here — the CS's Q6H/Q8H/Q12H
        # entries collide with the meal-context defaults for freq=4/3/2
        # and would over-write nicer meal-context codes. Q3H (freq=8)
        # has no meal-context alternative so is a safe win.
        and freq == 8
    ):
        return _HOURLY_CADENCE_MHLW_CODE[freq]

    # Path 4: cadence available and daily (meal-context path)
    has_daily_cadence = (
        isinstance(freq, int)
        and isinstance(period, (int, float))
        and period_unit == "d"
        and period == 1
        and freq in _DEFAULT_MEAL_CONTEXT_BY_FREQ
    )
    # Path 5: cadence missing → infer from drug's clinical convention.
    # Explicit non-daily cadences (hourly etc.) are rejected — do NOT
    # promote them to daily inference (that would drop information).
    if not has_daily_cadence:
        cadence_present = (isinstance(freq, int) and freq > 0) or isinstance(period, (int, float)) or bool(period_unit)
        if cadence_present:
            return None  # explicit non-daily cadence — no clean spec code
        if drug_text in _DRUG_IMPLIED_FREQ_QD:
            freq = 1
        elif drug_text in _DRUG_IMPLIED_FREQ_BID:
            freq = 2
        elif drug_text in _DRUG_IMPLIED_FREQ_TID:
            freq = 3
        else:
            return None

    ctx: str | None = None
    if freq == 1:
        ctx = _DRUG_QD_MEAL_CONTEXT.get(drug_text)
    elif freq == 2:
        ctx = _DRUG_BID_MEAL_CONTEXT.get(drug_text)
    elif freq == 3:
        ctx = _DRUG_TID_MEAL_CONTEXT.get(drug_text)
    if not ctx:
        ctx = _DEFAULT_MEAL_CONTEXT_BY_FREQ.get(freq)  # type: ignore[arg-type]
    if not ctx:
        return None
    return _FREQ_CONTEXT_TO_MHLW_CODE.get((freq, ctx))  # type: ignore[arg-type]


# JP_MedicationDosage_eCS `Dosage.doseAndRate.type` min=1.
# Spec-authoritative example fixture
# (`MedicationRequest-Example-JP-MedReq-PO-TID-2days-dummyUsageCode.json` in
# `clinical-information-sharing#1.13.0/package/example/`) uses the MHLW
# MedicationIngredientStrengthType CodeSystem `code=1 / display=製剤量`
# (pharmaceutical dose = the amount of formulation ordered, as opposed to
# active-ingredient strength). clinosim does not otherwise emit this
# CodeSystem, so we define the URI here so `_populate_jp_medication_dosage_ecs_fields`
# can inject the coding without duplicating the literal.
_JP_MHLW_MEDICATION_INGREDIENT_STRENGTH_TYPE_CS = get_system_uri("jp-medication-ingredient-strength-type")


_JP_MHLW_STRENGTH_TYPE_PHARMACEUTICAL_CODE = "1"


def _jp_mhlw_strength_type_pharmaceutical_display() -> str:
    """The Japanese display of the pharmaceutical-quantity strength type, read from the fetched package."""
    return (
        registry_display("jp-medication-ingredient-strength-type", _JP_MHLW_STRENGTH_TYPE_PHARMACEUTICAL_CODE, "ja")
        or ""
    )


# UCUM daily unit — used to rewrite
# `Dosage.timing.repeat.periodUnit='d'` (bare `code` with unresolvable-by-tx
# UnitsOfTime binding) into a `Dosage.timing.repeat.boundsDuration` Duration
# whose `system` field lets the validator resolve `d` inline.# Chain #2.
_UCUM_DAY_CODE = "d"


_UCUM_DAY_UNIT_JA = t("fhir_emit_text.unit_day", "ja")


# eCS-required identifier namespaces (feedback fix PR-G, 2026-07-17). Every
# resource for which JP-CLINS eCS requires `identifier` with `min=1` gets a
# canonical clinosim namespace so consumers can round-trip resources without
# fabricating IDs. MedicationRequest is intentionally NOT in this map — its
# builder already emits identifier[] with rpNumber + orderInRp (JP Core
# NamingSystem slice discriminators, rule).
_ECS_IDENTIFIER_SYSTEMS: dict[str, str] = {
    "Condition": "urn:clinosim:condition-id",
    "AllergyIntolerance": "urn:clinosim:allergyintolerance-id",
}


# JP-CLINS `JP_Condition_eCS` requires the `code.coding:medisRecordNo` slice
# (min=1) whose `system` fixedUri is the MEDIS 標準病名マスター 病名管理番号
# CodeSystem (spec: `StructureDefinition-JP-Condition-eCS.json`). clinosim does
# not ship an ICD-10 → keyNumber mapping, so we emit the MEDIS "uncoded
# disease" placeholder (`99999999` / `未コード化傷病名`) — an authoritative
# entry used in real JP hospital systems when reception input does not map
# cleanly to the 標準病名マスター. The code is verified present in the JP-
# terminology fragment CodeSystem loaded by fhir-jp-validator
# (`jpfhir-terminology 2.2606.0` / `medis-codesystem-diseasekanricodes`).
_MEDIS_DISEASE_KEYNUMBER_SYSTEM = get_system_uri("medis-disease-keyno")


_MEDIS_UNCODED_DISEASE_CODE = "99999999"


_MEDIS_UNCODED_DISEASE_DISPLAY = t("fhir_emit_text.medis_uncoded", "ja")


# Issue #1277: the verified ICD-10 → MEDIS 病名管理番号 seed crosswalk
# (`codes/data/icd10-medis-disease-keyno.yaml`) is read through
# `clinosim.codes.icd10.medis_disease_keyno` (Issue #2257); un-mapped codes get
# the `99999999` placeholder (spec-compliant JP-CLINS behaviour).


# Phase 3.α (#1807-follow-up): the four module-local dicts that
# previously mirrored the clinicalStatus / verificationStatus HL7
# ValueSets (``_CONDITION_CLINICAL_DISPLAY`` / ``_CONDITION_VER_STATUS_DISPLAY``
# / ``_ALLERGY_CLINICAL_DISPLAY`` / ``_ALLERGY_VER_STATUS_DISPLAY``) are
# retired. ``_populate_status_coding_display`` now consults the
# authority yamls directly:
#   clinosim/codes/data/hl7-condition-clinical.yaml
#   clinosim/codes/data/hl7-condition-ver-status.yaml
#   clinosim/codes/data/hl7-allergyintolerance-clinical.yaml
#   clinosim/codes/data/hl7-allergyintolerance-verification.yaml
# JA display becomes available on JP output as a side-effect (the
# removed hardcoded dicts were EN-only).


def _conform_checkup_report_observation(resource: dict, country: str) -> None:
    """Shape a health-checkup result that declares the report Observation
    profile to it (Issue #3154; ``<country>/checkup_report_items.yaml``):
    only identifiers of the profile's identifier system, and none of the
    elements the profile forbids. A no-op for any other resource."""
    if resource.get("resourceType") != "Observation":
        return
    from clinosim.countries import country_code
    from clinosim.locale.loader import load_checkup_report_items

    table = load_checkup_report_items(country_code(country)) if country else {}
    if not table or table["observation_profile"] not in ((resource.get("meta") or {}).get("profile") or []):
        return
    for element in table["forbidden_elements"]:
        resource.pop(element, None)
    # Issue #3167: the profile allows ``category_max`` categories; the JP
    # category elements stay (a vital sign also gets an HL7 element for the
    # HL7 vital-signs profiles, which a checkup measurement does not claim).
    limit = table["category_max"]
    cats = resource.get("category") or []
    if limit and len(cats) > limit:
        jp = [
            c for c in cats if any(cd.get("system") == _JP_OBSERVATION_CATEGORY_SYSTEM for cd in c.get("coding") or [])
        ]
        resource["category"] = (jp or cats)[:limit]
    system = table["identifier_system"]
    if system and resource.get("identifier"):
        kept = [i for i in resource["identifier"] if isinstance(i, dict) and i.get("system") == system]
        if kept:
            resource["identifier"] = kept


def _populate_observation_identifier_and_last_updated(resource: dict, country: str) -> None:
    """Populate `Observation.identifier` and `Observation.meta.lastUpdated`.

    JP_Observation_LabResult_eCS (JP-CLINS 1.13.0) requires both fields:
    - `identifier[]` (`min=1`) with an `identifier:resourceIdentifier` slice
      whose `.system` matches the spec `patternUri`. For JP output the
      spec-canonical URI is emitted as the leading identifier so the slice
      is satisfied; the internal `urn:clinosim:observation-id` is appended
      as a secondary identifier so downstream consumers keep the round-trip
      key.
    - `meta.lastUpdated` (`min=1`) — falls back to `effectiveDateTime` (or
      `issued` / `effectivePeriod.end`) when the builder did not set one. The
      value is a good approximation for synthesized data since clinosim has
      no separate "record last modified" concept.

    Base FHIR admits both as optional, so the walker fires universally.
    Idempotent — leaves builder-populated values untouched.

    Feedback fix (2026-07-16, PR-D) covered identifier + meta.lastUpdated
    universally. chain A (v2 feedback §【最優先 1】) adds the
    JP-locale spec URI so the resourceIdentifier slice actually matches.
    """
    if resource.get("resourceType") != "Observation":
        return
    # identifier — Issue #336: 従来 `if not resource.get("identifier")`
    # で全体 skip だったが、microbiology `mb-org-*` / `mb-sus-*` は builder 側で
    # HAI_EVENT_ID_SYSTEM identifier を先に populate 済 → walker skip →
    # JP_Observation_LabResult_eCS の `resourceIdentifier` slice min=1 fail
    # (v9 obs 1 件 error)。sibling MedicationRequest walker (line 1908-1924)
    # と同じ idempotent-prepend pattern に統一 = 既存 identifier list を保持
    # しつつ、canonical URI が未収録なら prepend、internal namespace も append。
    rid = resource.get("id", "")
    if rid:
        existing = resource.setdefault("identifier", [])
        existing_systems = {i.get("system") for i in existing if isinstance(i, dict)}
        # JP output: canonical resourceInstance-identifier slice を必ず先頭に
        # (spec `Observation.identifier:resourceIdentifier.system` patternUri)。
        if country_profile(country).uses("jp_clins"):
            _ensure_jp_resource_identifier(resource)
        # 全 country: 内部 round-trip 用 identifier(既存 downstream consumer 用)。
        if _CLINOSIM_OBSERVATION_ID_SYSTEM not in existing_systems:
            existing.append({"system": _CLINOSIM_OBSERVATION_ID_SYSTEM, "value": rid})
    # meta.lastUpdated — reuse an existing datetime field. _normalize_dt_fields
    # then converts it to the FHIR `instant` shape (seconds + TZ).
    meta = resource.setdefault("meta", {})
    if not meta.get("lastUpdated"):
        ts = derive_meta_last_updated(resource, ("effectiveDateTime", "issued", "effectivePeriod.end"))
        if ts:
            meta["lastUpdated"] = ts


def _populate_specimen_last_updated(resource: dict) -> None:
    """Fill ``Specimen.meta.lastUpdated``, the Must Support element of
    JP_Specimen_Common (Issue #3836), from the collection / receipt time.
    Idempotent; a Specimen with no time keeps no ``lastUpdated``."""
    if resource.get("resourceType") != "Specimen":
        return
    meta = resource.setdefault("meta", {})
    if not meta.get("lastUpdated"):
        ts = derive_meta_last_updated(
            resource, ("collection.collectedDateTime", "collection.collectedPeriod.end", "receivedTime")
        )
        if ts:
            meta["lastUpdated"] = ts
    if not meta:
        del resource["meta"]


def _populate_jp_medication_dosage_ecs_fields(resource: dict) -> None:
    """Populate `JP_MedicationDosage_eCS`-required fields on each
    `MedicationRequest.dosageInstruction[]`.

    JP-CLINS 1.13.0 pulls the Dosage type through a JP-specific profile that
    layers three requirements the clinosim builder does not currently emit:

    1. **`Dosage.extension:periodOfUse` (min=1)** — a `Period` whose `start`
       marks the day the dose becomes effective. Derived from `authoredOn`
       (fallback: `recorded`).
    2. **`Dosage.timing.code.coding` (min=1) satisfying R5020** — exactly one
       of the MHLW ePrescription coded system OR the JP-CLINS dummy uncoded
       code `0X0XXXXXXXXX0000`. clinosim has no MHLW coded mapping, so we
       emit the JP-CLINS dummy — this is the exact choice made by the
       official JP-CLINS example fixture
       (`MedicationRequest-Example-JP-MedReq-PO-TID-2days-dummyUsageCode.json`).
    3. **`Dosage.timing.code.text` (min=1)** — human-readable frequency
       description; falls back to `Dosage.text` when unset.

    JP-CLINS only (the walker runs where the country applies ``jp_clins``).
    Idempotent — leaves any builder-populated extension / timing.code alone.

    Feedback fix (2026-07-16, PR-I). Covers `dosageInstruction[N].extension` +
    `Constraint failed: validUsage-MedicationUsage-codesystem` from §"【最優先 2】".
    """
    if resource.get("resourceType") != "MedicationRequest":
        return
    dosages = resource.get("dosageInstruction")
    if not isinstance(dosages, list):
        return

    # Derive the period start from authoredOn / recorded (date portion only —
    # Period.start is a dateTime, but the JP-CLINS example uses date-only).
    authored = resource.get("authoredOn") or resource.get("recorded") or ""
    start_date = ""
    if isinstance(authored, str) and authored:
        # authoredOn is dateTime with TZ; strip the T portion for a stable date.
        start_date = authored.split("T", 1)[0]

    for dosage in dosages:
        if not isinstance(dosage, dict):
            continue

        # (1) PeriodOfUse extension (min=1 slice).
        exts = dosage.setdefault("extension", [])
        if isinstance(exts, list):
            already_periodofuse = any(
                isinstance(e, dict) and e.get("url") == _JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL for e in exts
            )
            if not already_periodofuse and start_date:
                exts.append(
                    {
                        "url": _JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL,
                        "valuePeriod": {"start": start_date},
                    }
                )

        # (2)+(3) timing.code (R5020 + text min=1).
        timing = dosage.setdefault("timing", {})
        if not isinstance(timing, dict):
            continue
        code_field = timing.setdefault("code", {})
        if not isinstance(code_field, dict):
            continue
        codings = code_field.setdefault("coding", [])
        if isinstance(codings, list):
            already_valid = any(
                isinstance(c, dict)
                and c.get("system")
                in (_JP_CLINS_MEDICATION_USAGE_UNCODED_CS, _JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS)
                for c in codings
            )
            if not already_valid:
                # Issue #817: try the MHLW MedicationUsage_ePrescription
                # heuristic first (drug-class + frequency → meal-context
                # → real MHLW code). Falls back to the dummy uncoded
                # entry when the (drug, cadence) tuple does not map.
                _repeat = timing.get("repeat") or {}
                _drug_text = str((resource.get("medicationCodeableConcept") or {}).get("text") or "").strip()
                _route_text = str((dosage.get("route") or {}).get("text") or "").strip()
                _mhlw = _resolve_mhlw_usage_code_and_display(
                    _drug_text,
                    _repeat.get("frequency") if isinstance(_repeat, dict) else None,
                    _repeat.get("period") if isinstance(_repeat, dict) else None,
                    (_repeat.get("periodUnit") or "") if isinstance(_repeat, dict) else "",
                    _route_text,
                    as_needed=bool(dosage.get("asNeededBoolean")),
                )
                if _mhlw is not None:
                    _mhlw_code, _mhlw_display = _mhlw
                    codings.append(
                        {
                            "system": _JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS,
                            "code": _mhlw_code,
                            "display": _mhlw_display,
                        }
                    )
                else:
                    # Issue #3130: the unCoded slice fixes the display
                    # (ダミー用法コード); the actual usage goes in
                    # timing.code.text below.
                    _uncoded = _jp_dosage_ecs()["uncoded_usage"]
                    codings.append(
                        {
                            "system": _JP_CLINS_MEDICATION_USAGE_UNCODED_CS,
                            "code": str(_uncoded["code"]),
                            "display": str(_uncoded["display"]),
                        }
                    )
        # Issue #3130: timing.code.text is min 1 in JP_MedicationDosage_eCS —
        # the usage as written (JP-CLINS example: 1日3回 毎食後): the MHLW
        # usage display, else the cadence (1日3回 / 8時間ごと), else the
        # dosage text, else 用法未指定.
        if not code_field.get("text"):
            _mhlw_display = next(
                (
                    str(c.get("display") or "")
                    for c in code_field.get("coding") or []
                    if isinstance(c, dict) and c.get("system") == _JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS
                ),
                "",
            )
            _dosage_text = str(dosage.get("text") or "")
            _cadence_text = _derive_usage_display_from_timing(timing.get("repeat"))
            if dosage.get("asNeededBoolean") and not _mhlw_display:
                # Issue #3675: an as-needed dose without an MHLW as-needed
                # code states that it is taken as needed, never a bare cadence.
                _cadence_text = (
                    t("fhir_emit_text.as_needed_usage", "ja", usage=_cadence_text)
                    if _cadence_text
                    else t("fhir_emit_text.as_needed", "ja")
                )
            code_field["text"] = (
                _mhlw_display
                or _cadence_text
                # A dosage text that is only the dose ("35mg") states no usage.
                or ("" if _DOSE_ONLY_TEXT.fullmatch(_dosage_text) else _dosage_text)
                or _JP_CLINS_MEDICATION_USAGE_UNCODED_DISPLAY
            )
        # Dosage.text is min 1 too: the route and the usage.
        if not dosage.get("text"):
            _route_text = str((dosage.get("route") or {}).get("text") or "")
            dosage["text"] = " ".join(p for p in (_route_text, code_field["text"]) if p)

        # (4) `Dosage.doseAndRate.type` min=1.
        # Every doseAndRate entry gets the MHLW MedicationIngredientStrength
        # `1 / 製剤量` coding when `type` is absent. Matches the JP-CLINS
        # example fixture — see the `_JP_MHLW_MEDICATION_INGREDIENT_STRENGTH_TYPE_CS`
        # constant docstring for the exact provenance.
        dose_and_rate = dosage.get("doseAndRate")
        if isinstance(dose_and_rate, list):
            for dr in dose_and_rate:
                # Issue #3130: rate[x] only as a Ratio per day.
                if isinstance(dr, dict) and isinstance(dr.get("rateQuantity"), dict):
                    _ratio = _rate_per_day_ratio(dr["rateQuantity"])
                    if _ratio is not None:
                        dr.pop("rateQuantity")
                        dr["rateRatio"] = _ratio
                if not isinstance(dr, dict) or dr.get("type"):
                    continue
                dr["type"] = {
                    "coding": [
                        {
                            "system": _JP_MHLW_MEDICATION_INGREDIENT_STRENGTH_TYPE_CS,
                            "code": _JP_MHLW_STRENGTH_TYPE_PHARMACEUTICAL_CODE,
                            "display": _jp_mhlw_strength_type_pharmaceutical_display(),
                        }
                    ]
                }

        # (5) Add a `timing.repeat.boundsDuration` slice + strip
        # `periodUnit='d'`/`period` on JP output.
        #
        # 履歴:
        # - 元の狙いは boundsDuration only 化
        #   (UnitsOfTime binding 回避)
        # - #281:JP-CLINS example fixture が両方 emit する
        #   ことを根拠に `periodUnit` の pop を撤回
        # - v6:HAPI validator が `periodUnit=code`(FHIR R4
        #   `code` type は system 情報を持たない)の binding 検証で
        #   system URI を決定できず 3,532 件 UnitsOfTime error 発火
        #   (v5 では 0 件だった regression、tim-2 と分岐した振舞い)
        # - #307 (判断リカバリ pragmatic middle path):
        #   spec は example と別。JP-CLINS example が両方 emit しても
        #   spec が両方 required とは限らず、boundsDuration + frequency
        #   で per-day cadence 情報は spec-valid に保持可能。chain #2
        #   元の狙いに復帰し、`periodUnit` + `period` を pop する
        #   (tim-2 non-fire + UnitsOfTime binding 対象外)。
        #
        # US 側は影響なし(この walker は JP-only、fhir_r4/lib/common.py の
        # `period + periodUnit` はそのまま emit される。US は FHIR R4
        # 標準 validator が `code` binding を通す仕様)。
        repeat = timing.get("repeat")
        # Issue #3130: bounds[x] only as a Duration — a period the order ran
        # (start / end) is the dosage's period of use.
        if isinstance(repeat, dict) and isinstance(repeat.get("boundsPeriod"), dict):
            _bounds = repeat.pop("boundsPeriod")
            _exts = dosage.setdefault("extension", [])
            _pou = next(
                (
                    e
                    for e in _exts
                    if isinstance(e, dict) and e.get("url") == _JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL
                ),
                None,
            )
            if _pou is None:
                _pou = {"url": _JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL, "valuePeriod": {}}
                _exts.append(_pou)
            _pou["valuePeriod"] = {k: v for k, v in _bounds.items() if k in ("start", "end") and v} or _pou.get(
                "valuePeriod", {}
            )
        if isinstance(repeat, dict) and repeat.get("periodUnit") == "d":
            bounds = repeat.get("boundsDuration")
            if not isinstance(bounds, dict):
                # Value 1 mirrors the periodUnit anchoring semantics (per-day
                # cadence). Downstream consumers relying on the total-therapy-
                # duration reading of `boundsDuration` should look at
                # dispenseRequest.expectedSupplyDuration instead.
                period = repeat.get("period", 1)
                repeat["boundsDuration"] = ucum_quantity(
                    period if isinstance(period, (int, float)) else 1,
                    _UCUM_DAY_UNIT_JA,
                    code=_UCUM_DAY_CODE,
                )
            # #307 pop `periodUnit` + `period` after boundsDuration
            # is populated. tim-2 (period.exists() implies periodUnit.exists())
            # は pair で無くなれば non-fire。frequency + boundsDuration で
            # per-day cadence は保持。
            repeat.pop("periodUnit", None)
            repeat.pop("period", None)


def _rate_per_day_ratio(rate: dict) -> dict | None:
    """A rate Quantity (``125 mL/h``) as the JP_MedicationRatio_DosePerDay
    Ratio (``3000 mL / 1 日``, Issue #3130); ``None`` when its unit has no
    per-time segment the table converts."""
    cfg = _jp_dosage_ecs()["rate_per_day"]
    code = str(rate.get("code") or rate.get("unit") or "")
    value = rate.get("value")
    if "/" not in code or not isinstance(value, (int, float)):
        return None
    amount_code, per = code.rsplit("/", 1)
    factor = (cfg.get("per_day_factor") or {}).get(per)
    if factor is None:
        return None
    unit = str(rate.get("unit") or code)
    amount_unit = unit.rsplit("/", 1)[0] if "/" in unit else amount_code
    per_day = round(float(value) * float(factor), 6)
    numerator: dict[str, Any] = {
        "value": int(per_day) if per_day.is_integer() else per_day,
        "unit": amount_unit,
        "system": rate.get("system") or cfg["denominator"]["system"],
        "code": amount_code,
    }
    return {"numerator": numerator, "denominator": dict(cfg["denominator"])}


def _populate_status_coding_display(coding_dict: Any, system_key: str, lang: str) -> None:
    """Populate ``.coding[].display`` from an authority yaml when missing.

    Phase 3.α (#1807-follow-up): previously consulted a module-local
    ``display_map: dict[str, str]`` for each status vocabulary — the
    small HL7 ValueSets (``condition-clinical`` / ``condition-verification``
    / ``allergyintolerance-clinical`` / ``allergyintolerance-verification``)
    were in fact already shipped under
    ``clinosim/codes/data/hl7-<vocab>.yaml``. The hardcoded maps
    duplicated those authority entries and were EN-only — JA display
    never surfaced on JP output. Routing through
    :func:`clinosim.codes.lookup` picks up both EN and JA from the
    authority yaml with a single call.
    """
    if not isinstance(coding_dict, dict):
        return
    codings = coding_dict.get("coding")
    if not isinstance(codings, list):
        return
    from clinosim.codes import lookup as _code_lookup

    for c in codings:
        if not isinstance(c, dict) or c.get("display"):
            continue
        code_ = c.get("code")
        if not isinstance(code_, str) or not code_:
            continue
        resolved = _code_lookup(system_key, code_, lang=lang)
        # ``_code_lookup`` falls back to returning the code itself when
        # the code is not in the authority yaml — treat that as a miss
        # (do not fabricate a display equal to the raw code string).
        if resolved and resolved != code_:
            c["display"] = resolved


def _ensure_jp_resource_identifier(resource: dict) -> None:
    """Prepend the JP-CLINS ``identifier:resourceIdentifier`` slice
    (system ``resourceInstance-identifier``, value = resource id) unless it is
    already present; existing identifiers are kept (Issue #2520). Observation,
    Condition, AllergyIntolerance and MedicationRequest eCS profiles require
    the slice (min=1)."""
    rid = resource.get("id", "")
    if not rid:
        return
    ids = resource.get("identifier")
    if not isinstance(ids, list):
        ids = resource["identifier"] = []
    if any(isinstance(i, dict) and i.get("system") == _JP_OBSERVATION_RESOURCE_IDENTIFIER_SYSTEM for i in ids):
        return
    # In place: callers may hold the list (the Observation walker appends to it).
    ids.insert(0, {"system": _JP_OBSERVATION_RESOURCE_IDENTIFIER_SYSTEM, "value": rid})


def _effective_status_note(status: str) -> str:
    """The JP MedicationRequest note naming the prescription's actual status
    (pinned to "completed" for JP-CLINS eCS), in Japanese (Issue #3033)."""
    label = narrative_label("medication_request_status", status, "ja", fallback=status)
    return t("fhir_emit_text.effective_status_note", "ja", status=label)


def _populate_condition_ai_mr_ecs_fields(resource: dict, country: str) -> None:
    """Populate JP-CLINS eCS-required fields on Condition / AllergyIntolerance
    / MedicationRequest.

    Feedback fix (2026-07-16, PR-G). The 2026-07-16 fhir-jp-validator report
    §"【最優先 2】" lists a common pattern across the three resources:

    - `identifier` (min=1) — canonical clinosim namespace when not builder-set;
      JP output also carries the `resourceIdentifier` slice.
    - `meta.lastUpdated` (min=1) — falls back to the most authoritative
      datetime available on the resource; never fabricated when no source.
    - `clinicalStatus.coding.display` — HL7 CodeSystem values (active /
      inactive / resolved / confirmed / …) resolved via a static English
      display map.
    - `verificationStatus.coding.display` — same idea, different HL7 CS.
    - `code.coding[].display` on the primary coding — copied from a sibling
      coding that shares the same code and has a display (P2 A walker
      strips Japanese display from English-only CodeSystems; when the
      builder emits a paired interop coding with English display, we
      propagate it to the primary coding).

    The walker fires universally (US output picks up the same fields
    harmlessly) and stays idempotent.
    """
    rt = resource.get("resourceType")
    if rt not in ("Condition", "AllergyIntolerance", "MedicationRequest", "Procedure", "Composition"):
        return

    # Procedure only participates in the (4a) coding-display walker below —
    # the earlier steps (identifier, lastUpdated fallback, status displays)
    # are gated by `_ECS_IDENTIFIER_SYSTEMS` and by `rt in
    # ("Condition", "AllergyIntolerance")` and are no-ops for this rt.
    if rt == "Procedure":
        return

    # Composition (Issue #1038): populate CodeableConcept.text with a
    # JA lookup when it is missing. Does NOT touch `.coding.display`
    # (that would conflict with the strip walker on English-only CS
    # like LOINC). JP-CLINS-mandated document types already set `.text`
    # at emit time; this walker fills the remaining gaps (LP29684-5
    # radiology category + a small number of edge cases).
    if rt == "Composition":
        return

    # (1) identifier — canonical namespace, only when not builder-populated.
    # v3 (Chain-9): for JP output, prepend the JP-CLINS
    # `resourceIdentifier` slice (spec `patternUri`
    # `http://jpfhir.jp/fhir/core/IdSystem/resourceInstance-identifier`) so the
    # `Condition.identifier:resourceIdentifier` slice discriminator matches.
    # Same URI + same 2-element pattern as Chain A on Observation. Keeps the
    # internal `urn:clinosim:*` namespace as a secondary identifier so downstream
    # consumers can still round-trip by resource id.
    # Issue #2520: the slice is added whether or not the builder already set
    # an identifier (the Condition / AllergyIntolerance builders always do,
    # so the former "only when empty" path never reached them).
    if rt in _ECS_IDENTIFIER_SYSTEMS and resource.get("id"):
        if not resource.get("identifier"):
            resource["identifier"] = [{"system": _ECS_IDENTIFIER_SYSTEMS[rt], "value": resource["id"]}]
        if country_profile(country).uses("jp_clins"):
            _ensure_jp_resource_identifier(resource)

    # (2) meta.lastUpdated fallback chain.
    meta = resource.setdefault("meta", {})
    if not meta.get("lastUpdated"):
        prefer: tuple[str, ...] = (
            ("authoredOn", "recorded")
            if rt == "MedicationRequest"
            else ("recordedDate", "assertedDate", "onsetDateTime")
        )
        ts = derive_meta_last_updated(resource, prefer)
        if ts:
            meta["lastUpdated"] = ts

    # (3) clinicalStatus / verificationStatus displays.
    _display_lang = lang_for(country)
    if rt == "Condition":
        _populate_status_coding_display(resource.get("clinicalStatus"), "hl7-condition-clinical", _display_lang)
        _populate_status_coding_display(resource.get("verificationStatus"), "hl7-condition-ver-status", _display_lang)
    elif rt == "AllergyIntolerance":
        _populate_status_coding_display(
            resource.get("clinicalStatus"), "hl7-allergyintolerance-clinical", _display_lang
        )
        _populate_status_coding_display(
            resource.get("verificationStatus"), "hl7-allergyintolerance-verification", _display_lang
        )

    # (4) Coding displays and CodeableConcept text are set at each emit site
    # with system_coding / dual_slot_concept (Issue #2375); the former
    # sibling-copy and text-fill walkers are gone.

    # (4b) JP-CLINS `JP_Condition_eCS` `code.coding:medisRecordNo` slice min=1.
    #  (v4 feedback, 6,242 errors, -1.5pp). Every JP
    # Condition must carry a MEDIS 病名管理番号 coding.
    #
    # Issue #1277 (2026-09-12): the seed ICD-10 → MEDIS 病名管理番号
    # crosswalk in `codes/data/icd10-medis-disease-keyno.yaml` provides
    # verified entries for the small subset of ICD-10 codes cross-
    # referenced against the fhir-jp-validator jpfhir-terminology
    # 2.2606.0 fragment of the MEDIS 5.18 master. For ICD-10 codes
    # NOT in the crosswalk, we still emit the MEDIS "uncoded disease"
    # placeholder (`99999999` / `未コード化傷病名`) — a real, spec-
    # registered entry used in JP hospital systems when reception
    # input does not map cleanly. Idempotent: skips when a MEDIS
    # coding is already present so future per-ICD-10 curation can be
    # layered without conflict.
    if rt == "Condition" and country_profile(country).uses("jp_clins"):
        code_field = resource.get("code")
        if isinstance(code_field, dict):
            codings = code_field.setdefault("coding", [])
            if not any(isinstance(c, dict) and c.get("system") == _MEDIS_DISEASE_KEYNUMBER_SYSTEM for c in codings):
                # Issue #1277: check the seed crosswalk against the
                # primary ICD-10-mhlw coding on this Condition. Pick
                # the first ICD-10 code we find that has a mapping;
                # fall back to the placeholder when no ICD is mapped.
                medis_code = _MEDIS_UNCODED_DISEASE_CODE
                medis_display = _MEDIS_UNCODED_DISEASE_DISPLAY
                for existing in codings:
                    if not isinstance(existing, dict):
                        continue
                    icd_code = str(existing.get("code") or "")
                    if not icd_code:
                        continue
                    mapped = medis_disease_keyno(icd_code)
                    if mapped is not None:
                        medis_code, medis_display = mapped
                        break
                codings.append(
                    {
                        "system": _MEDIS_DISEASE_KEYNUMBER_SYSTEM,
                        "code": medis_code,
                        "display": medis_display,
                    }
                )

    # (5) Chain 5 (v2 feedback §【最優先 5】):
    # JP_MedicationRequest_eCS pins `status` = patternCode "completed" and
    # `intent` = patternCode "order", and requires `substitution.allowed[x]`
    # to be a CodeableConcept (allowedBoolean is rejected). Spec:
    # `tx-server-build/.../clinical-information-sharing#1.13.0/package/
    # StructureDefinition-JP-MedicationRequest-eCS.json`. Enforced only on
    # JP output; US path keeps the original semantics.
    #
    # Issue #778 (part of #774): when the builder-set status is not
    # "completed" (e.g. "active" for an ongoing home-medication or
    # "stopped" for a discontinued regimen), the eCS pin overrides real
    # semantics. Consumers viewing JP FHIR see every MedicationRequest as
    # "completed" — including the in-progress inpatient's chronic meds.
    #
    # The pin is spec-required and cannot be dropped without triggering
    # eCS validation errors. Instead we preserve the builder's original
    # status intent via TWO complementary channels so consumers can
    # recover it:
    #   (a) `Extension[url=urn:clinosim:medicationrequest-effective-status]
    #        .valueCode` — machine-readable, structured
    #   (b) `note[].text` — human-readable natural language explanation
    #
    # `dispenseRequest.validityPeriod.end` absence already signals ongoing
    # to structured consumers, but neither channel is prominent enough to
    # override the visible `status` field on a naive UI. Prior status text
    # is added below when it differs from "completed".
    if rt == "MedicationRequest" and country_profile(country).uses("jp_clins"):
        _pre_pin_status = resource.get("status", "")
        resource["status"] = "completed"
        resource["intent"] = "order"
        if _pre_pin_status and _pre_pin_status != "completed":
            # Issue #3130: the effective status is carried in note — a
            # `urn:` extension has no StructureDefinition the eCS validator
            # can resolve, so it is not allowed there.
            _notes = resource.setdefault("note", [])
            _note_text = _effective_status_note(_pre_pin_status)
            if isinstance(_notes, list) and not any(
                isinstance(n, dict) and n.get("text") == _note_text for n in _notes
            ):
                _notes.append({"text": _note_text})
        sub = resource.get("substitution")
        if isinstance(sub, dict) and "allowedBoolean" in sub:
            allowed_bool = bool(sub.pop("allowedBoolean"))
            _sub_code = "E" if allowed_bool else "N"
            _sub_display = tho.display("v3-substanceAdminSubstitution", _sub_code)
            sub["allowedCodeableConcept"] = {
                "coding": [
                    {
                        "system": _HL7_V3_SUBSTITUTION_SYSTEM,
                        "code": _sub_code,
                        "display": _sub_display,
                    }
                ]
            }
        # v3 (Chain-10): JP_MedicationRequest_eCS requires
        # `identifier` min=3 with the `identifier:requestIdentifier` slice
        # (min=1 max=1) present in addition to the builder-emitted
        # `rpNumber` + `orderInRp` slices. The requestIdentifier value is
        # the per-medication order id; system is reused from the same
        # `resourceInstance-identifier` namespace applied to Observation
        # (Chain A) and Condition/AI (Chain-9). Idempotent — the walker
        # skips when the URI is already present in identifier[].
        _ensure_jp_resource_identifier(resource)


def _normalize_jp_observation_category(resource: dict) -> None:
    """Normalize `Observation.category` for JP output(single seam).

    JP only(caller が country=JP のみで呼ぶ前提)。fhir-jp-validator
    feedback 2026-07-17 §"【最優先 3】"(286k errors)の適合設計:
    **1 category element = 1 coding**、HL7 と JP CS は必ず**別々の
    category element**として emit する。

    Spec 根拠(StructureDefinition snapshot 実測):

    - **JP_Observation_LabResult_eCS**(JP-CLINS 1.13.0)
      `Observation.category` は `1..1`、slice `laboratory` の
      `coding` は `1..1` かつ `coding.system fixedUri` =
      `JP_SimpleObservationCategory_CS`。HL7 coding 併記は
      `category:laboratory.coding max=1` を破り、かつ HL7 URL は
      fixedUri と不一致で slice discriminator を破る。→ **lab は JP CS
      単独 1 element**。
    - **JP_Observation_VitalSigns**(jp-core 1.2.0)
      `Observation.category` は `1..*`、slicing rules=`open`。
      slice `first` は `coding.system fixedUri = JP_Simple...` +
      `coding.code fixedCode = vital-signs`。`rules=open` により
      slice に match しない追加 element は許容される。base HL7
      `vitalsigns` profile(HAPI が LOINC 85354-9 等から自動適用)は
      `category:VSCat` slice に HL7 URL#vital-signs coding を要求。
      両方を満たすため → **VS は HL7 element + JP CS element の
      2 element** に分離。公式 example
      `Observation-jp-observation-vitalsigns-example-1.json` も
      同形。
    - **他 code**(social-history / imaging / procedure / survey / exam)
      HL7 base の各 slice discriminator も `coding.system+code` を
      使うため、混在すると同種の fixedUri 違反を招く。→ **JP CS
      単独 1 element**(vital-signs 以外は「1 element = 1 coding」を
      機械的に適用、conservatively minimal shape)。

    共通処理:

    - HL7 標準 URL および過去 clinosim 版の fabricated URL
      (`http://jpfhir.jp/fhir/observation-category`)は canonical
      `JP_SimpleObservationCategory_CS` に置換。
    - `display` は省略。JP CS も HL7 CodeSystem も英語 display のみ
      定義しているため日本語 display は HAPI に「Wrong Display Name」
      で reject される(feedback V5 発見 A')。日本語ラベルは
      `text` field 側で保持(translation として自由)。
    - observation-category 以外の system coding は preserve(独自
      CodeSystem を持ち込むテスト向けの defensive branch)。
      preserve 先は JP element(最初の JP category element の coding
      配列に前置)。
    """
    if resource.get("resourceType") != "Observation":
        return
    cats = resource.get("category")
    if not isinstance(cats, list) or not cats:
        return
    # Sweep every category element: collect obs-cat codes (in appearance
    # order, dedup), preserved foreign codings, and the first non-empty
    # `text` hint. Then rebuild `resource["category"]` from scratch — the
    # per-element output shape depends on the code (VS vs everything else)
    # so we cannot rewrite in place safely.
    category_codes: list[str] = []
    seen_codes: set[str] = set()
    preserved: list[dict] = []
    text_hint: str = ""
    for cat in cats:
        if not isinstance(cat, dict):
            continue
        if not text_hint:
            t = cat.get("text")
            if isinstance(t, str) and t:
                text_hint = t
        codings = cat.get("coding")
        if not isinstance(codings, list):
            continue
        for cod in codings:
            if not isinstance(cod, dict):
                continue
            sys_ = cod.get("system")
            code_ = cod.get("code")
            if sys_ in _HL7_OBSERVATION_CATEGORY_SYSTEMS or sys_ == _JP_OBSERVATION_CATEGORY_SYSTEM:
                if isinstance(code_, str) and code_ and code_ not in seen_codes:
                    category_codes.append(code_)
                    seen_codes.add(code_)
            else:
                preserved.append(cod)
    if not category_codes:
        return
    rebuilt: list[dict] = []
    for code_ in category_codes:
        if code_ == "vital-signs":
            # HL7 element first: matched by the auto-applied base
            # `vitalsigns` profile's `category:VSCat` slice; the JP Core
            # `category:first` slice ignores it via `rules=open`.
            # Issue #3026: the HL7 coding keeps its English display and the
            # element its label (dual slot).
            hl7_elem: dict[str, Any] = {"coding": [system_coding("hl7-observation-category", code_, "en")]}
            if text_hint:
                hl7_elem["text"] = text_hint
            rebuilt.append(hl7_elem)
        # Always emit a JP element (satisfies JP Core / eCS slices for
        # every obs-cat code, including VS's `category:first`).
        rebuilt.append({"coding": [{"system": _JP_OBSERVATION_CATEGORY_SYSTEM, "code": code_}]})
    # Attach preserved foreign codings and the text hint to the first JP
    # element. Foreign category codings are rare in production; landing
    # them on the JP element mirrors the pre-refactor placement.
    for cat_elem in rebuilt:
        codings = cat_elem["coding"]
        if codings and codings[0].get("system") == _JP_OBSERVATION_CATEGORY_SYSTEM:
            if preserved:
                cat_elem["coding"] = list(preserved) + codings
            if text_hint:
                cat_elem["text"] = text_hint
            break
    resource["category"] = rebuilt


def _resolve_practitioner_display(staff_id: str, roster_map: dict[str, dict] | None) -> str:
    """Compose a `Reference.display` string for a Practitioner reference.

    Reads the staff `name` (already stored in the roster as `"family given"`
    for JP kanji rosters and `"given family"` for US rosters) and returns
    it as-is. `Reference.display` per FHIR R4 is free-text — no need to
    replicate the Practitioner.name split logic. Returns "" when the
    staff id is not in the roster (silence beats fabrication, AD-30).
    """
    return practitioner_name(staff_id, roster_map)


def _populate_practitioner_reference_display(resource: dict, roster_map: dict[str, dict] | None) -> None:
    """Fill `Reference.display` for `Practitioner/…` references (Issue #1178).

    Before this walker, every Practitioner reference emitted by every
    builder omitted `display`, so consumers rendering a chart-note author
    / DR performer / CareTeam member row saw an empty string until they
    fetched the Practitioner resource. This affects 171,781 references
    (100%) across Composition.author, ClinicalImpression.assessor,
    DiagnosticReport.performer, DocumentReference.author, Condition.
    asserter, and CareTeam.participant[].member.

    Fix (single walker at post-emit time): recursively scan the resource
    for any dict of shape `{"reference": "Practitioner/<id>", …}` without
    a `display` key. Resolve `<id>` against the shared roster map — the
    same source the `_build_practitioner` builder uses — and populate
    `display` with the staff `name` field. Silence (no display key)
    stays when the roster does not have the id (avoids fabrication).

    Idempotent: skips when the target dict already carries a non-empty
    `display`.
    """
    if not roster_map:
        return

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            ref = node.get("reference")
            if isinstance(ref, str) and ref.startswith("Practitioner/") and not node.get("display"):
                staff_id = ref[len("Practitioner/") :]
                d = _resolve_practitioner_display(staff_id, roster_map)
                if d:
                    node["display"] = d
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(resource)
