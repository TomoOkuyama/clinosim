"""Clinical axis — coherence checks (7 checks: 5 MVP + 2 P1-9 contradictions)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.age_bands import age_in_years
from clinosim.audit.types import Cohort
from clinosim.codes import get_system_uri
from clinosim.codes.drugs import resolve_drug
from clinosim.eval.axes.locale import _detect_country_from_cohort
from clinosim.eval.engine import EvalCheck, Outcome, Severity
from clinosim.locale.icd10_form import mhlw_icd10_code
from clinosim.locale.loader import load_code_mapping
from clinosim.modules.physiology.egfr import estimated_gfr
from clinosim.reference_data import load_reference_yaml
from clinosim.timeutil import parse_iso_date

# JP medication CodeSystem URI set — mirrors locale.py `_JP_MEDICATION_SYSTEM_URIS`.
# canonical single source of truth = `codes/loader.py::_BUILTIN_URIS` + `codes/data/yj.yaml`.
# Used by ``_check_medication_lab_coherence_warfarin`` for warfarin-
# patient detection on the JP path when inspecting
# ``MedicationRequest.medicationCodeableConcept.coding[*].system``.
# The emit side
# (``clinosim/modules/output/fhir_r4/medications/medications.py:_resolve_jp_drug_system_uri``)
# dispatches to five URIs by drug-code format (yj / hot7 / hot9 /
# hot13 / medication-nocoded), and this set recognises all of them.
# Replaces a previously hard-coded
# ``urn:oid:1.2.392.100495.20.2.74`` prefix check: that OID is only
# the HOT9 alias in the JP Core NamingSystem, not the YJ canonical,
# so the previous check was silent-broken for YJ codes emitted at
# the ``capstandard`` URI.
_JP_MEDICATION_SYSTEM_KEYS = ("yj", "hot7", "hot9", "hot13", "medication-nocoded")
_JP_MEDICATION_SYSTEM_URIS: frozenset[str] = frozenset(get_system_uri(k) for k in _JP_MEDICATION_SYSTEM_KEYS)

# Physiological plausibility bounds — **unit-aware** (B3 2026-07-26 fix).
#
# The previous implementation used a single-unit
# ``{LOINC: (lo, hi, unit_hint)}`` bounds map. ``unit_hint`` was not
# consulted at check time (the comparison ignored units entirely), so
# any mismatch between the emitted unit and the bounds unit produced
# a systematic false FAIL — a silent bug. Empirical example (JP
# p=300 seed=300 cohort): WBC (LOINC 6690-2) is emitted in ``/uL``
# 584 times, but the bounds were defined for ``10^9/L`` with an upper
# limit of 500, so 584 records failed spuriously (WBC 4720–17522 /uL
# is clinically normal).
#
# **Requirement**: do NOT hide the 584 records by widening the
# bounds. The fix is to stop comparing values across incompatible
# units. Bounds are now unit-aware — only the bounds whose unit
# matches the emitted unit are consulted. Unknown units are
# fail-safe-skipped (no false FAIL), but their appearance is surfaced
# on ``EvalCheck.detail.unknown_units_by_loinc`` so a new-unit
# infiltration is not silenced.
#
# Sources:
#   - WBC: LOINC 6690-2. Canonical unit ``10*9/L`` (UCUM); clinical
#     convention US = ``10^9/L``, JP = ``/uL``. 1 × 10^9/L = 1000 /uL,
#     so the upper bound of 500 × 10^9/L equals 500,000 /uL.
#   - K: LOINC 2823-3. ``mmol/L`` = ``mEq/L`` (monovalent ion);
#     shared bounds ``[0, 10]``.
#   - Na: LOINC 2951-2. Same relation as K.
#   - Cre / Glucose / Hb / Bili: only one unit observed
#     (``mg/dL`` / ``g/dL``); no alias.
#   - PT-INR: unit-less (``{INR}`` in UCUM); value taken as-is.
# LOINC → {unit_string: (min, max)} — authoritative yaml at
# `reference_data/lab_plausibility_bounds.yaml`
# (hardcoded-review Phase A13, CRITICAL C6). The emit site tries both
# `valueQuantity.unit` (human-readable) and `.code` (UCUM) in order,
# so each LOINC enumerates every representation clinosim emits.


@cache
def _lab_bounds_from_yaml() -> dict[str, dict[str, tuple[float, float]]]:
    """LOINC → {unit: (min, max)}. For the unit clinosim emits (and its UCUM
    code) the bounds are the generator's ``physiologic_limits``
    (``observation/reference_data/lab_constants.yaml``) mapped through the US
    lab code mapping; ``lab_plausibility_bounds.yaml`` adds only the other unit
    spellings, used to score third-party cohorts (Issue #2332)."""
    from clinosim.codes.ucum import ucum_code
    from clinosim.locale.loader import load_code_mapping
    from clinosim.modules.observation.engine import LAB_UNITS, PHYSIOLOGIC_LIMITS

    out: dict[str, dict[str, tuple[float, float]]] = {}
    loinc_of = load_code_mapping("lab", "US")
    for lab, (lo, hi) in PHYSIOLOGIC_LIMITS.items():
        loinc, unit = loinc_of.get(lab), LAB_UNITS.get(lab, "")
        if not loinc or not unit:
            continue
        inner = out.setdefault(str(loinc), {})
        inner[unit] = inner[ucum_code(unit)] = (float(lo), float(hi))

    raw = load_reference_yaml(Path(__file__).resolve().parents[1] / "reference_data" / "lab_plausibility_bounds.yaml")
    for loinc, unit_map in (raw.get("loincs", {}) or {}).items():
        if not isinstance(unit_map, dict):
            continue
        inner = out.setdefault(str(loinc), {})
        for unit, bounds in unit_map.items():
            if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
                inner.setdefault(str(unit), (float(bounds[0]), float(bounds[1])))
    return out


_LAB_BOUNDS_BY_UNIT: dict[str, dict[str, tuple[float, float]]] = _lab_bounds_from_yaml()


# --------------------------------------------------------------------------- #
# P1-9 — condition × lab clinical pairings.
#
# Each entry declares: "given a patient carrying a Condition whose ICD-10
# code matches one of `icd_prefixes`, we expect a related lab drawn within
# a ±window of the condition onset to be in the `expected_band`.
# Otherwise a clinical contradiction is present (e.g. sepsis without
# lactate lift, DKA with normal HCO3, MI with normal troponin)."
#
# See docs/eval-rules.md for the clinical rationale + literature source
# for each band.


@dataclass(frozen=True)
class _CondLabPairing:
    name: str
    icd_prefixes: tuple[str, ...]  # matches Condition.code.coding[].code.startswith(any of these)
    loinc: str  # target lab's LOINC code
    expected_band: tuple[float, float]  # inclusive [low, high]; violation = outside
    direction: str  # "high" (expect above low), "low" (expect below high), "band" (expect between)
    rationale: str
    stage_in: tuple[str, ...] = ()  # when set, Condition.stage[].summary.text must be one of these
    judge_by: str = "value"  # "value" = the lab value; "egfr" = the eGFR of the creatinine value (Issue #5319)


# Window (± days) around Condition.onsetDateTime in which the lab is
# considered "related". 7 days matches the acute clinical horizon;
# chronic pairings (CKD, T2DM) still apply because their Conditions are
# recorded on the day the lab drew.
_LAB_WINDOW_DAYS = 7


# Condition × lab pairings — authoritative yaml at
# `reference_data/condition_lab_pairings.yaml`
# (hardcoded-review Phase A13, CRITICAL C6). Each entry preserves the
# original tuple shape consumed by _check_condition_lab_coherence.


@cache
def _condition_lab_pairings_from_yaml() -> tuple[_CondLabPairing, ...]:
    raw = load_reference_yaml(Path(__file__).resolve().parents[1] / "reference_data" / "condition_lab_pairings.yaml")
    out: list[_CondLabPairing] = []
    for name, row in (raw.get("pairings", {}) or {}).items():
        if not isinstance(row, dict):
            continue
        band = row.get("expected_band") or []
        if not (isinstance(band, (list, tuple)) and len(band) == 2):
            continue
        out.append(
            _CondLabPairing(
                name=str(name),
                icd_prefixes=tuple(str(p) for p in (row.get("icd_prefixes") or [])),
                loinc=str(row.get("loinc") or ""),
                expected_band=(float(band[0]), float(band[1])),
                direction=str(row.get("direction") or ""),
                rationale=str(row.get("rationale") or ""),
                stage_in=tuple(str(s) for s in (row.get("stage_in") or [])),
                judge_by=str(row.get("judge_by") or "value"),
            )
        )
    return tuple(out)


_CONDITION_LAB_PAIRINGS: tuple[_CondLabPairing, ...] = _condition_lab_pairings_from_yaml()


# Warfarin monitoring pairing (medication-driven). When an ACTIVE
# MedicationRequest for warfarin exists, related PT-INR draws within the
# window should sit in the therapeutic band 2.0-3.5 (broader than 2.0-3.0 to
# accommodate co-morbidity perturbation — see AD-57 warfarin coupling).
# Issue #2301: the drug and lab codes are the ones the generator emits — the
# drug code mapping keyed by the catalog name (US RxNorm, JP YJ prefix) and the
# lab code mapping — not restated here.
_WARFARIN_NAME = resolve_drug("warfarin").names["en"]
_WARFARIN_RXNORM = load_code_mapping("drug", "US").get(_WARFARIN_NAME, "")
# The first seven YJ characters name the ingredient and route range, so any
# listed warfarin product matches (Issue #2347).
_WARFARIN_YJ_PREFIX = load_code_mapping("drug", "JP").get(_WARFARIN_NAME, "")[:7]
_PT_INR_LOINC = load_code_mapping("lab", "US")["PT_INR"]
_RXNORM_URI = get_system_uri("rxnorm")
_LOINC_URI = get_system_uri("loinc")
_WARFARIN_ID = resolve_drug("warfarin").drug_id
_THERAPEUTIC_RANGE_MEANING = "therapeutic"

# The range a warfarin patient's INR is judged by is the generator's own
# (Issue #4768): the row of ``therapeutic_ranges`` in the country's
# reference_range_lab.yaml for the patient's indication
# (``anticoagulation_indications.yaml``) and age at the reading, read through
# ``observation.engine.therapeutic_range``. A cohort of no declared country is
# judged by the US table. The onset ramp (a few days after a start, when the INR
# climbs from its baseline of about 1.0) is the generator's
# ``medication_effect_onset.yaml`` (Issue #4274, which replaced the Issue #737
# fixed 5-day induction window), and a reading after the course ended (washout,
# Issue #4178) is not judged: the generator gives it the general reference range.


# Violation-rate thresholds for the aggregated coherence score.
# See P1-9 plan: PASS ≤ 5%, WARN 5-25%, FAIL > 25%. Rates below the PASS
# threshold reflect the natural biological variability + acquisition
# window mismatch; anything higher is a real defect worth flagging.
_MAX_COHERENCE_PASS = 0.05
_MAX_COHERENCE_WARN = 0.25


# Age bounds used by ``_check_age_condition_consistency``. Empirical
# tuning for the synthetic simulator, chosen to leave a WHO/CDC-adjacent
# "adolescent" grey zone (12–18) where neither adult-only nor peds-only
# ICD prefixes may fire — clinosim currently does not model diseases
# with pediatric ICD prefixes, but the zone keeps the check
# symmetrically safe if that changes.
_PEDIATRIC_AGE_CEILING: int = 12  # age < this ⇒ patient counted as pediatric
_ADULT_AGE_FLOOR: int = 18  # age > this ⇒ patient counted as adult


# ICD-10 (US) / ICD-10 (JP) prefixes for conditions that are strictly
# adult-onset — clinosim never generates these for pediatric patients.
# Prefix-matched against ``Condition.code.coding[].code`` in the age /
# condition consistency check. Extracted from inline literal so the
# vocabulary sits at module scope alongside the other clinical-axis
# thresholds.
def _adult_only_internal_codes() -> tuple[str, ...]:
    """Adult-only chronic conditions in the simulator's internal code space
    (``adult_only_codes`` in ``chronic_onset_min_age.yaml``; Issue #2286).

    The check runs on emitted FHIR codes, which differ by country after
    ``locale/*/code_mapping_diagnosis.yaml`` (dementia F00 is emitted as
    F03.90 in the US and F00 in JP), so :func:`_adult_only_emitted_prefixes`
    maps each code through the country's diagnosis mapping (Issue #2283)."""
    from clinosim.locale.loader import load_chronic_age_limits

    return tuple(str(c) for c in load_chronic_age_limits().get("adult_only_codes") or [])


@cache
def _adult_only_emitted_prefixes(country: str) -> frozenset[str]:
    from clinosim.locale.loader import load_code_mapping

    mapping = load_code_mapping("diagnosis", country) or {}
    out: set[str] = set()
    for code in _adult_only_internal_codes():
        emitted = str(mapping.get(code) or code)
        out.add(emitted.split(".")[0])
    return frozenset(out)


# Truncation limits for ``EvalCheck.detail.problems_sample`` — the
# report keeps a bounded slice so a large cohort does not blow up the
# JSON payload. 20 for the age-condition check (which also breaks the
# scan early once it has 20 problems); 10 elsewhere.
_AGE_CONDITION_PROBLEM_LIMIT: int = 20
_PROBLEM_SAMPLE_LIMIT: int = 10


def run(cohort: Cohort, country: str) -> list[EvalCheck]:
    return [
        _check_lab_values_physiological_range(cohort, country),
        _check_age_condition_consistency(cohort, country),
        _check_medication_date_sanity(cohort, country),
        _check_encounter_temporal_ordering(cohort, country),
        _check_condition_encounter_link(cohort, country),
        _check_condition_lab_coherence(cohort, country),  # P1-9
        _check_medication_lab_coherence_warfarin(cohort, country),  # P1-9
    ]


# --------------------------------------------------------------------------- #


def _check_lab_values_physiological_range(cohort: Cohort, country: str) -> EvalCheck:
    """Lab values must fall inside gross physiological bounds. Any WBC
    of 10^30 or negative creatinine is a defect.

    B3 2026-07-26: unit-aware bounds — emit `valueQuantity.unit` (fallback
    ``.code``) matches a key in ``_LAB_BOUNDS_BY_UNIT[loinc]`` the
    bounds are applied. Unknown units are fail-safe-skipped (no
    false FAIL) and surfaced on ``detail.unknown_units_by_loinc`` so
    silence is prevented
    (when a new unit is introduced on the emit side, the addition
    surfaces via ``EvalCheck.detail``).
    """
    out_of_range: dict[str, int] = {}
    unknown_units: dict[str, dict[str, int]] = {}
    total_checked = 0
    for row in cohort.ndjson(country, "Observation", skip_malformed=True):
        code_bag = (row.get("code") or {}).get("coding") or []
        loinc_code = _first_code_for_system(code_bag, _LOINC_URI)
        if not loinc_code or loinc_code not in _LAB_BOUNDS_BY_UNIT:
            continue
        vq = row.get("valueQuantity") or {}
        val = vq.get("value")
        if val is None:
            continue
        unit_str = vq.get("unit") or ""
        unit_code = vq.get("code") or ""
        bounds_by_unit = _LAB_BOUNDS_BY_UNIT[loinc_code]
        # Try ``unit`` before ``code`` (``unit`` is human-readable; ``code`` is UCUM canonical).
        bounds = bounds_by_unit.get(unit_str) or bounds_by_unit.get(unit_code)
        if bounds is None:
            # Unknown unit = cannot judge (fail-safe skip); surface it instead.
            key = unit_str or unit_code or "<empty>"
            unknown_units.setdefault(loinc_code, {}).setdefault(key, 0)
            unknown_units[loinc_code][key] += 1
            continue
        total_checked += 1
        lo, hi = bounds
        if not (lo <= val <= hi):
            out_of_range[loinc_code] = out_of_range.get(loinc_code, 0) + 1

    detail_extras: dict[Any, Any] = {}
    if unknown_units:
        detail_extras["unknown_units_by_loinc"] = unknown_units

    if total_checked == 0:
        if detail_extras:
            return EvalCheck(
                name="lab_values_physiological_range",
                outcome=Outcome.NA,
                severity=Severity.MAJOR,
                message="No LOINC-coded lab values in the checked set were found.",
                detail=detail_extras,
            )
        return EvalCheck(
            name="lab_values_physiological_range",
            outcome=Outcome.NA,
            severity=Severity.MAJOR,
            message="No LOINC-coded lab values in the checked set were found.",
        )
    if not out_of_range:
        return EvalCheck(
            name="lab_values_physiological_range",
            outcome=Outcome.PASS,
            severity=Severity.MAJOR,
            message=f"{total_checked} lab value(s) checked; all within physiological bounds.",
            detail={"checked": total_checked, "loinc_bounds": _bounds_summary(), **detail_extras},
        )
    return EvalCheck(
        name="lab_values_physiological_range",
        outcome=Outcome.FAIL,
        severity=Severity.MAJOR,
        message=f"{sum(out_of_range.values())} lab value(s) out of physiological bounds",
        detail={"by_loinc": out_of_range, "checked": total_checked, **detail_extras},
    )


def _check_age_condition_consistency(cohort: Cohort, country: str) -> EvalCheck:
    """Adult-only conditions must not appear on pediatric patients (< 12 y),
    pediatric-only conditions must not appear on adults (> 18 y)."""
    # Issue #2747: the age at the Condition (its onset or recorded date), so the
    # score does not depend on the day eval runs.
    births = _patient_birth_dates(cohort, country)

    peds_only_prefixes: set[str] = set()  # Reserved — clinosim does not model peds diseases yet.

    problems: list[str] = []
    for row in cohort.ndjson(country, "Condition", skip_malformed=True):
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        birth, when = births.get(pid), _condition_date(row)
        if birth is None or when is None:
            continue
        age = age_in_years(birth, when)
        codes = (row.get("code") or {}).get("coding") or []
        for c in codes:
            code = c.get("code", "")
            for prefix in _adult_only_emitted_prefixes(country):
                if code.startswith(prefix) and age < _PEDIATRIC_AGE_CEILING:
                    problems.append(f"pediatric patient (age {age}) with {code}")
                    break
            for prefix in peds_only_prefixes:
                if code.startswith(prefix) and age > _ADULT_AGE_FLOOR:
                    problems.append(f"adult patient (age {age}) with peds-only {code}")
                    break
        if len(problems) > _AGE_CONDITION_PROBLEM_LIMIT:
            break

    if not problems:
        return EvalCheck(
            name="age_condition_consistency",
            outcome=Outcome.PASS,
            severity=Severity.MAJOR,
            message="No adult-only conditions on pediatric patients.",
        )
    return EvalCheck(
        name="age_condition_consistency",
        outcome=Outcome.FAIL,
        severity=Severity.MAJOR,
        message=f"{len(problems)} age-condition mismatch(es)",
        detail={"problems_sample": problems[:_AGE_CONDITION_PROBLEM_LIMIT]},
    )


def _check_medication_date_sanity(cohort: Cohort, country: str) -> EvalCheck:
    """MedicationRequest.authoredOn must fall after the patient's birthDate."""
    births = {row.get("id"): row.get("birthDate") for row in cohort.ndjson(country, "Patient", skip_malformed=True)}
    problems: list[str] = []
    for row in cohort.ndjson(country, "MedicationRequest", skip_malformed=True):
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        birth = births.get(pid)
        authored = (row.get("authoredOn") or "")[:10]
        if not birth or not authored:
            continue
        if authored < birth:
            problems.append(f"MedicationRequest/{row.get('id', '?')} authoredOn={authored} < birthDate={birth}")

    if not problems:
        return EvalCheck(
            name="medication_date_sanity",
            outcome=Outcome.PASS,
            severity=Severity.MAJOR,
            message="No MedicationRequests are dated before the patient's birth.",
        )
    return EvalCheck(
        name="medication_date_sanity",
        outcome=Outcome.FAIL,
        severity=Severity.MAJOR,
        message=f"{len(problems)} MedicationRequest date sanity violation(s)",
        detail={"problems_sample": problems[:_PROBLEM_SAMPLE_LIMIT]},
    )


def _check_encounter_temporal_ordering(cohort: Cohort, country: str) -> EvalCheck:
    """Encounter.period.start ≤ Encounter.period.end. Both dates required
    for finished encounters; in-progress encounters may omit end."""
    problems: list[str] = []
    for row in cohort.ndjson(country, "Encounter", skip_malformed=True):
        period = row.get("period") or {}
        start = period.get("start")
        end = period.get("end")
        if start and end and end < start:
            problems.append(f"Encounter/{row.get('id', '?')} end {end} before start {start}")

    if not problems:
        return EvalCheck(
            name="encounter_temporal_ordering",
            outcome=Outcome.PASS,
            severity=Severity.MAJOR,
            message="All Encounter periods are non-decreasing.",
        )
    return EvalCheck(
        name="encounter_temporal_ordering",
        outcome=Outcome.FAIL,
        severity=Severity.MAJOR,
        message=f"{len(problems)} Encounter(s) with reversed period",
        detail={"problems_sample": problems[:_PROBLEM_SAMPLE_LIMIT]},
    )


def _check_condition_encounter_link(cohort: Cohort, country: str) -> EvalCheck:
    """When Condition.encounter is set, it must reference an emitted
    Encounter. (A missing encounter link is allowed — used for
    chronic problem-list items.)"""
    valid_encounters = {row.get("id") for row in cohort.ndjson(country, "Encounter", skip_malformed=True)}
    problems: list[str] = []
    for row in cohort.ndjson(country, "Condition", skip_malformed=True):
        enc_ref = (row.get("encounter") or {}).get("reference", "")
        if enc_ref.startswith("Encounter/"):
            enc_id = enc_ref.split("/", 1)[1]
            if enc_id not in valid_encounters:
                problems.append(f"Condition/{row.get('id', '?')} → {enc_ref} (unresolved)")

    if not problems:
        return EvalCheck(
            name="condition_encounter_link",
            outcome=Outcome.PASS,
            severity=Severity.MINOR,
            message="All Condition.encounter references resolve to emitted Encounters.",
        )
    return EvalCheck(
        name="condition_encounter_link",
        outcome=Outcome.FAIL,
        severity=Severity.MINOR,
        message=f"{len(problems)} Condition.encounter reference(s) unresolved",
        detail={"problems_sample": problems[:_PROBLEM_SAMPLE_LIMIT]},
    )


# --------------------------------------------------------------------------- #
# helpers


def _first_code_for_system(coding: list, system: str) -> str | None:
    for c in coding:
        if c.get("system") == system:
            return c.get("code")
    return None


def _patient_birth_dates(cohort: Cohort, country: str) -> dict[str, date]:
    """Patient.id → birth date."""
    births: dict[str, date] = {}
    for row in cohort.ndjson(country, "Patient", skip_malformed=True):
        pid, birth = row.get("id"), row.get("birthDate")
        if not (pid and birth):
            continue
        try:
            births[pid] = date.fromisoformat(str(birth)[:10])
        except ValueError:
            continue
    return births


def _condition_date(row: dict) -> date | None:
    """The date a Condition applies from: onset, else the date it was recorded."""
    raw = row.get("onsetDateTime") or (row.get("onsetPeriod") or {}).get("start") or row.get("recordedDate")
    try:
        return date.fromisoformat(str(raw)[:10]) if raw else None
    except ValueError:
        return None


def _bounds_summary() -> dict[str, dict[str, str]]:
    """LOINC → unit → "[lo, hi]" (unit-aware, B3 2026-07-26)."""
    return {
        code: {unit: f"[{lo}, {hi}]" for unit, (lo, hi) in units.items()} for code, units in _LAB_BOUNDS_BY_UNIT.items()
    }


# --------------------------------------------------------------------------- #
# P1-9 — condition × lab coherence
#
# For each pairing in `_CONDITION_LAB_PAIRINGS`, find every Condition
# matching the icd_prefixes and check whether the same patient carries a
# related lab drawn within ±_LAB_WINDOW_DAYS whose value falls inside
# the `expected_band`. Aggregate across all pairings into one axis
# check, with per-pairing violation rates in `detail`.


def _condition_matches_pairing(cond: dict, pairing: _CondLabPairing) -> bool:
    """Condition code matches the pairing's prefixes and, when the pairing
    names stages, its ``stage[].summary.text`` is one of them (Issue #2282)."""
    # A Japanese export writes the code without its decimal point (``E119``; Issue #4994): match both forms.
    prefixes = (*pairing.icd_prefixes, *(mhlw_icd10_code(p) for p in pairing.icd_prefixes))
    if not any(any(c.startswith(p) for p in prefixes) for c in _condition_codes(cond)):
        return False
    if not pairing.stage_in:
        return True
    stages = {str((s.get("summary") or {}).get("text") or "") for s in cond.get("stage") or []}
    return bool(stages & set(pairing.stage_in))


def _patient_sexes(cohort: Cohort, country: str) -> dict[str, str]:
    """Patient.id → administrative gender."""
    rows = cohort.ndjson(country, "Patient", skip_malformed=True)
    return {str(r["id"]): str(r.get("gender") or "") for r in rows if r.get("id")}


def _as_egfr(
    readings: list[tuple[date | None, float]], birth: date | None, sex: str, country: str
) -> list[tuple[date | None, float]]:
    """Creatinine readings (mg/dL) as eGFR with the country's equation. A reading without the date, the birth
    date or the sex the equation needs, or of a child, whose equation needs the height, is left out."""
    if birth is None or not sex:
        return []
    out: list[tuple[date | None, float]] = []
    for day, value in readings:
        egfr = estimated_gfr(value, age_in_years(birth, day), sex, None, country) if day is not None else None
        if egfr is not None:
            out.append((day, egfr))
    return out


def _check_condition_lab_coherence(cohort: Cohort, country: str) -> EvalCheck:
    # Pre-index Observations by (patient_id, loinc_code) for the LOINCs
    # any pairing cares about — one pass, then O(1) lookups downstream.
    interesting_loincs = {p.loinc for p in _CONDITION_LAB_PAIRINGS}
    detected = _detect_country_from_cohort(cohort, country)
    analyte_index = _analyte_index(detected, frozenset(interesting_loincs))
    births, sexes = _patient_birth_dates(cohort, country), _patient_sexes(cohort, country)
    obs_by_patient_loinc: dict[tuple[str, str], list[tuple[date | None, float]]] = {}
    recognized_labs = 0
    for row in cohort.ndjson(country, "Observation", skip_malformed=True):
        loinc = _analyte_loinc(row, analyte_index)
        if loinc is None:
            continue
        recognized_labs += 1
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        if not pid:
            continue
        vq = row.get("valueQuantity") or {}
        val = vq.get("value")
        if val is None:
            continue
        effective = parse_iso_date(row.get("effectiveDateTime", ""))
        obs_by_patient_loinc.setdefault((pid, loinc), []).append((effective, float(val)))

    per_pairing: dict[str, dict[str, int | float]] = {}
    total_eligible = 0
    total_violations = 0
    for pairing in _CONDITION_LAB_PAIRINGS:
        eligible = 0
        violations = 0
        for cond in cohort.ndjson(country, "Condition", skip_malformed=True):
            if not _condition_matches_pairing(cond, pairing):
                continue
            pid = (cond.get("subject") or {}).get("reference", "").split("/", 1)[-1]
            if not pid:
                continue
            onset = parse_iso_date(cond.get("onsetDateTime", ""))
            obs_list = obs_by_patient_loinc.get((pid, pairing.loinc), [])
            related = _within_window(obs_list, onset, _LAB_WINDOW_DAYS)
            if pairing.judge_by == "egfr":
                related = _as_egfr(related, births.get(pid), sexes.get(pid, ""), detected or "US")
            if not related:
                continue  # no eligible lab — skip (not a violation)
            eligible += 1
            if not any(_is_value_in_band(v, pairing.expected_band, pairing.direction) for _, v in related):
                violations += 1
        rate = violations / eligible if eligible else 0.0
        per_pairing[pairing.name] = {
            "eligible": eligible,
            "violations": violations,
            "violation_rate": round(rate, 4),
        }
        total_eligible += eligible
        total_violations += violations

    if total_eligible == 0:
        return EvalCheck(
            name="condition_lab_coherence",
            outcome=Outcome.NA,
            severity=Severity.MAJOR,
            message=(
                "No eligible Condition + lab pairs found (small cohort or no matching diagnoses; "
                f"{recognized_labs} paired-analyte lab Observation(s) recognized)."
            ),
            detail={"per_pairing": per_pairing, "recognized_lab_observations": recognized_labs},
        )
    overall_rate = total_violations / total_eligible
    outcome = _outcome_from_rate(overall_rate)
    return EvalCheck(
        name="condition_lab_coherence",
        outcome=outcome,
        severity=Severity.MAJOR,
        message=(
            f"{total_violations}/{total_eligible} condition-lab pairs violate the expected clinical band "
            f"({overall_rate:.1%} overall; PASS ≤ {_MAX_COHERENCE_PASS:.0%}, WARN ≤ {_MAX_COHERENCE_WARN:.0%})"
        ),
        detail={
            "overall_violation_rate": round(overall_rate, 4),
            "per_pairing": per_pairing,
            "window_days": _LAB_WINDOW_DAYS,
        },
    )


def _warfarin_courses(cohort: Cohort, country: str) -> dict[str, list[tuple[date, date | None]]]:
    """Patient id → the warfarin courses as ``(start, end)`` dates (``end``
    ``None`` while running), ordered, with courses that touch merged (the
    outpatient supplies of one treatment follow each other). Start is
    ``authoredOn``; end is ``dispenseRequest.validityPeriod.end``."""
    raw: dict[str, list[tuple[date, date | None]]] = {}
    for row in cohort.ndjson(country, "MedicationRequest", skip_malformed=True):
        codings = ((row.get("medicationCodeableConcept") or {}).get("coding")) or []
        is_warfarin = any(
            (c.get("system") == _RXNORM_URI and c.get("code") == _WARFARIN_RXNORM)
            or (
                (c.get("system") or "") in _JP_MEDICATION_SYSTEM_URIS
                and bool(_WARFARIN_YJ_PREFIX)
                and (c.get("code") or "").startswith(_WARFARIN_YJ_PREFIX)
            )
            for c in codings
        )
        if not is_warfarin:
            continue
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        if not pid:
            continue
        raw.setdefault(pid, [])
        start = parse_iso_date(row.get("authoredOn", ""))
        if start is None:
            continue
        end = parse_iso_date(((row.get("dispenseRequest") or {}).get("validityPeriod") or {}).get("end", ""))
        raw[pid].append((start, end))
    merged: dict[str, list[tuple[date, date | None]]] = {}
    for pid, courses in raw.items():
        out: list[tuple[date, date | None]] = []
        for start, end in sorted(courses, key=lambda c: c[0]):
            if out and (out[-1][1] is None or start <= out[-1][1]):
                prev_start, prev_end = out[-1]
                out[-1] = (prev_start, None if prev_end is None or end is None else max(prev_end, end))
            else:
                out.append((start, end))
        merged[pid] = out
    return merged


def _patient_condition_codes(cohort: Cohort, country: str) -> dict[str, list[str]]:
    """Patient id → the codes of the patient's Condition resources."""
    out: dict[str, list[str]] = {}
    for row in cohort.ndjson(country, "Condition", skip_malformed=True):
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        for coding in (row.get("code") or {}).get("coding") or []:
            if coding.get("code"):
                out.setdefault(pid, []).append(str(coding["code"]))
    return out


def _says_not_on_warfarin(row: dict) -> bool:
    """A reading with a ``referenceRange`` and no therapeutic range among them:
    the generator judged it as taken off warfarin (general reference range)."""
    ranges = row.get("referenceRange") or []
    if not ranges:
        return False
    return not any(
        c.get("code") == _THERAPEUTIC_RANGE_MEANING for r in ranges for c in ((r.get("type") or {}).get("coding") or [])
    )


def _check_medication_lab_coherence_warfarin(cohort: Cohort, country: str) -> EvalCheck:
    """Warfarin patients' PT-INR should sit in the therapeutic range of their
    indication, while warfarin runs.

    Judged readings: taken while a warfarin course runs and past its onset ramp
    (``medication_effect_onset.yaml``), whose own ``referenceRange`` is the
    therapeutic range. The range is the generator's: the country's
    ``therapeutic_ranges`` row for the patient's indication(s) (Condition
    codes) and age on the reading; a patient with several indications is
    judged by the widest agreement (in any of their ranges). Not judged: the
    onset ramp (the INR climbs from about 1.0 over a few days), the washout
    after warfarin is stopped, and a reading the generator itself ranged as not
    on warfarin. Issue #737 first excluded the induction window; Issue #4768
    replaced the fixed 2.0-3.5 band and 5-day window with these.
    """
    from clinosim.modules.observation.engine import (
        anticoagulation_indications_of,
        load_medication_effect_onset_days,
        therapeutic_range,
    )

    courses_by_patient = _warfarin_courses(cohort, country)
    onset = timedelta(days=load_medication_effect_onset_days().get(_WARFARIN_ID, 0))
    codes_by_patient = _patient_condition_codes(cohort, country)
    births = _patient_birth_dates(cohort, country)
    # The range is the table of the country the cohort was generated for (read from its Patients
    # when it is exported without a country directory), the one the PT-INR Observations are found by.
    range_country = _detect_country_from_cohort(cohort, country)
    analyte_index = _analyte_index(range_country, frozenset({_PT_INR_LOINC}))

    if not courses_by_patient:
        return EvalCheck(
            name="medication_lab_coherence_warfarin",
            outcome=Outcome.NA,
            severity=Severity.MAJOR,
            message="No warfarin MedicationRequests found in the cohort.",
        )

    eligible = 0
    violations = 0
    judged_ranges: set[tuple[float, float]] = set()
    for row in cohort.ndjson(country, "Observation", skip_malformed=True):
        if _analyte_loinc(row, analyte_index) != _PT_INR_LOINC:
            continue
        pid = (row.get("subject") or {}).get("reference", "").split("/", 1)[-1]
        if pid not in courses_by_patient:
            continue
        eff = parse_iso_date(row.get("effectiveDateTime", ""))
        value = (row.get("valueQuantity") or {}).get("value")
        if eff is None or value is None or _says_not_on_warfarin(row):
            continue
        start = next((s0 for s0, e0 in courses_by_patient[pid] if s0 <= eff and (e0 is None or eff <= e0)), None)
        # Before the course, after it (washout), or on the onset ramp.
        if start is None or (eff - start) < onset:
            continue
        indications: list[str | None] = [*anticoagulation_indications_of(codes_by_patient.get(pid, []))] or [None]
        age = age_in_years(births.get(pid), eff)
        ranges = [
            r
            for ind in indications
            if (r := therapeutic_range("PT_INR", range_country, medications=[_WARFARIN_NAME], age=age, indication=ind))
        ]
        if not ranges:
            continue
        eligible += 1
        judged_ranges.update((r[0], r[1]) for r in ranges)
        if not any(r[0] <= float(value) <= r[1] for r in ranges):
            violations += 1

    if eligible == 0:
        return EvalCheck(
            name="medication_lab_coherence_warfarin",
            outcome=Outcome.NA,
            severity=Severity.MAJOR,
            message=(f"{len(courses_by_patient)} warfarin patient(s) found but no eligible PT-INR observations."),
        )
    rate = violations / eligible
    outcome = _outcome_from_rate(rate)
    return EvalCheck(
        name="medication_lab_coherence_warfarin",
        outcome=outcome,
        severity=Severity.MAJOR,
        message=(
            f"{violations}/{eligible} PT-INR readings on warfarin patients "
            f"outside the therapeutic range of the patient's indication "
            f"({rate:.1%})"
        ),
        detail={
            "patients_on_warfarin": len(courses_by_patient),
            "eligible_inr_readings": eligible,
            "violations": violations,
            "violation_rate": round(rate, 4),
            "therapeutic_ranges_judged": [list(r) for r in sorted(judged_ranges)],
        },
    )


# --------------------------------------------------------------------------- #
# helpers used by the P1-9 checks


@cache
def _analyte_index(country: str, loincs: frozenset[str]) -> dict[tuple[str, str], str]:
    """(code system, code) -> LOINC of the analyte, for the analytes named by ``loincs``.

    A country codes its laboratory results in its own system (a Japanese
    cohort in JLAC10, with no LOINC beside it; Issue #5080). The lab is
    identified by the coding the generator writes for it in the cohort's
    country: each analyte of the lab code mapping is run through the
    country's lab coding strategy (the one that writes the JLAC10 code), and
    the codings it returns (and its local code) are indexed to the analyte's US LOINC. A coding
    shared by analytes of different LOINCs (the Uncoded slice) names no
    analyte and is left out. The LOINC itself is always indexed, so a cohort
    that keeps LOINC beside its own code is read as before.
    """
    from clinosim.modules.output.fhir_r4.labs.coding_strategy import loinc_lab_code_mapping, select_lab_coding_strategy

    effective_country = country or "US"  # ``country`` is the cohort's country, found by the caller
    owner: dict[tuple[str, str], str | None] = {}
    for lab_name, loinc in loinc_lab_code_mapping().items():
        strategy = select_lab_coding_strategy(lab_name, effective_country)
        kwargs: dict[str, Any] = {"lab_name": lab_name, "order": {}, "result": {}, "country": effective_country}
        codings = strategy.emit_codings(**kwargs)
        local = strategy.emit_localcode_coding(**kwargs)
        for coding in [*codings, *([local] if local else [])]:
            system, code = coding.get("system"), coding.get("code")
            if not (system and code):
                continue
            key = (str(system), str(code))
            owner[key] = loinc if owner.get(key, loinc) == loinc else None
    index = {key: loinc for key, loinc in owner.items() if loinc in loincs}
    index.update({(_LOINC_URI, loinc): loinc for loinc in loincs})
    return index


def _analyte_loinc(row: dict, index: dict[tuple[str, str], str]) -> str | None:
    """The LOINC of the analyte an Observation reports, by any of its codings in ``index``."""
    for c in (row.get("code") or {}).get("coding") or []:
        hit = index.get((c.get("system") or "", c.get("code") or ""))
        if hit is not None:
            return hit
    return None


def _condition_codes(cond: dict) -> list[str]:
    return [c.get("code", "") for c in (cond.get("code") or {}).get("coding") or []]


def _within_window(
    obs_list: list[tuple[date | None, float]],
    anchor: date | None,
    window_days: int,
) -> list[tuple[date | None, float]]:
    """Filter observations to those inside ±window_days of `anchor`. If
    either the anchor or the observation date is missing, keep the
    observation (permissive default — clinosim always emits both, so
    missing dates are the exception, not the rule)."""
    if anchor is None:
        return obs_list
    lo = anchor - timedelta(days=window_days)
    hi = anchor + timedelta(days=window_days)
    return [(d, v) for d, v in obs_list if d is None or lo <= d <= hi]


def _is_value_in_band(value: float, band: tuple[float, float], direction: str) -> bool:
    lo, hi = band
    if direction == "high":
        return value >= lo
    if direction == "low":
        return value <= hi
    return lo <= value <= hi


def _outcome_from_rate(rate: float) -> Outcome:
    if rate <= _MAX_COHERENCE_PASS:
        return Outcome.PASS
    if rate <= _MAX_COHERENCE_WARN:
        return Outcome.WARN
    return Outcome.FAIL
