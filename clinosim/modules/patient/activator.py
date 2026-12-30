"""Patient activator — Layer 1 → Layer 2 conversion.

Converts a lightweight PersonRecord (population registry) into a full PatientProfile
with physiological parameters, baseline vitals, and detailed medical history.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
from datetime import date, timedelta
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import numpy as np

from clinosim import determinism
from clinosim.age_bands import age_band_covers, pediatric_upper_age_months, pediatric_upper_age_years
from clinosim.codes.drugs import drug_classes
from clinosim.codes.valuesets import concept_group, has_condition
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_names, load_population_genetics
from clinosim.locale.localized import localized
from clinosim.modules._shared import normalize_probabilities
from clinosim.modules.patient import _marital
from clinosim.modules.patient._patient_activator_thresholds import (
    AGE_PENALTY_HEPATIC_RATIO,
    AGE_PENALTY_MIN_AGE,
    AGE_PENALTY_SCALE,
    BASELINE_DBP_AGE_REFERENCE,
    BASELINE_DBP_AGE_SCALE,
    BASELINE_DBP_BASE,
    BASELINE_DBP_SAMPLE_SD,
    BASELINE_HR_BASE_FEMALE,
    BASELINE_HR_BASE_MALE,
    BASELINE_HR_SAMPLE_SD,
    BASELINE_MIN_PULSE_PRESSURE_RATIO,
    BASELINE_RR_MEAN,
    BASELINE_RR_SD,
    BASELINE_SBP_AGE_REFERENCE,
    BASELINE_SBP_AGE_SCALE,
    BASELINE_SBP_BASE,
    BASELINE_SBP_SAMPLE_SD,
    BASELINE_SPO2_CEILING,
    BASELINE_SPO2_MEAN,
    BASELINE_SPO2_SD,
    BASELINE_TEMPERATURE_MEAN,
    BASELINE_TEMPERATURE_SD,
    CHRONIC_CONTROLLED_PROBABILITY,
    CHRONIC_ONSET_DAY_MAX_EXCLUSIVE,
    CHRONIC_ONSET_DAY_MIN,
    CHRONIC_ONSET_MONTH_MAX_EXCLUSIVE,
    CHRONIC_ONSET_MONTH_MIN,
    CHRONIC_ONSET_YEAR_FLOOR,
    CHRONIC_ONSET_YEAR_MAX_EXCLUSIVE,
    CHRONIC_ONSET_YEAR_MIN,
    CHRONIC_ONSET_YEAR_REFERENCE,
    CHRONIC_SEVERITY_MILD_PROBABILITY,
    DELIRIUM_BETA_PARAMS,
    DELIRIUM_DEMENTIA_PREMIUM,
    DELIRIUM_ELDERLY_AGE_THRESHOLD,
    DELIRIUM_ELDERLY_PREMIUM,
    DELIRIUM_PARKINSON_PREMIUM,
    DVT_BETA_PARAMS,
    DVT_ELDERLY_AGE_THRESHOLD,
    DVT_ELDERLY_PREMIUM,
    E03_HR_REDUCTION_MAX_EXCLUSIVE,
    E03_HR_REDUCTION_MIN,
    EMPLOYMENT_NOT_STATED_BELOW_AGE,
    EMPLOYMENT_RETIREMENT_AGE_MIN,
    EMPLOYMENT_STUDENT_MAX_AGE,
    GENERIC_SEVERITY_UNIFORM_MAX,
    GENERIC_SEVERITY_UNIFORM_MIN,
    HEALTH_LITERACY_MEAN,
    HEALTH_LITERACY_ROUND_DIGITS,
    HEALTH_LITERACY_SD,
    I10_DBP_BASE_LIFT,
    I10_DBP_SEVERITY_SCALE,
    I10_DEFAULT_SEVERITY,
    I10_SBP_BASE_LIFT,
    I10_SBP_SEVERITY_SCALE,
    I48_HR_LIFT_MAX_EXCLUSIVE,
    I48_HR_LIFT_MIN,
    IMMUNE_REACTIVITY_BETA_PARAMS,
    J44_SPO2_LIMIT_MEAN,
    J44_SPO2_LIMIT_SD,
    J45_RR_LIFT_MAX_EXCLUSIVE,
    J45_RR_LIFT_MIN,
    PEDIATRIC_BASELINE_MID_YEAR_MONTHS,
    PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z,
    PEDIATRIC_BASELINE_SPO2_CEILING,
    PEDIATRIC_BASELINE_SPO2_MEAN,
    RESERVE_FLOOR,
    SYMPTOM_REPORTING_BIAS_MEAN,
    SYMPTOM_REPORTING_BIAS_SD,
    TREATMENT_SENSITIVITY_MEAN,
    TREATMENT_SENSITIVITY_SD,
)
from clinosim.modules.patient._severity_activation import (
    F00_STAGE_WEIGHTS,
    F00_STAGES,
    F32_STAGE_WEIGHTS,
    F32_STAGES,
    F41_1_STAGE_WEIGHTS,
    F41_1_STAGES,
    G20_STAGE_WEIGHTS,
    G20_STAGES,
    G35_STAGE_WEIGHTS,
    G35_STAGES,
    I10_STAGE_WEIGHTS,
    I10_STAGES,
    I25_STAGE_WEIGHTS,
    I25_STAGES,
    I48_STAGE_WEIGHTS,
    I48_STAGES,
    I50_STAGE_WEIGHTS_DEFAULT,
    I50_STAGE_WEIGHTS_MILD,
    I50_STAGES,
    I69_1_STAGE_WEIGHTS,
    I69_3_STAGE_WEIGHTS,
    I69_3_STAGES,
    J44_STAGE_WEIGHTS,
    J44_STAGES,
    J45_STAGE_WEIGHTS,
    J45_STAGES,
    K70_STAGE_WEIGHTS,
    K70_STAGES,
    K74_STAGE_WEIGHTS,
    K74_STAGES,
    N18_STAGE_WEIGHTS,
    N18_STAGES,
    STAGE_SEVERITY,
)
from clinosim.modules.population.engine import PersonRecord
from clinosim.modules.population.pediatric_anthropometry import (
    pediatric_height_params as _peds_height_params,
)
from clinosim.modules.population.person_identity import sample_given_name
from clinosim.seeding import baseline_vitals_seed
from clinosim.types.patient import (
    BaselineVitals,
    ChronicCondition,
    HomeMedication,
    PatientPhysiologicalProfile,
    PatientProfile,
    PersonName,
)

if TYPE_CHECKING:
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry, SafetyVerdict

# Physiological-reserve distribution shared by renal / cardiac / hepatic reserves.
# Issue #416: the legacy (8, 2) placed the healthy-cohort median at ~0.826, which
# combined with the derive_lab_values math pushed healthy young Cre / K / Alb /
# Troponin_I outside JP reference bands. (30, 2) shifts the median to ~0.92,
# lands ≥95% of healthy young inside the bands (measured in
# tests/unit/modules/patient/test_reserve_distribution_healthy_band.py), and is RNG-cursor-
# neutral vs (8, 2) — numpy's Cheng BB algorithm consumes the same number of
# uniforms per beta call for any (a > 1, b = 2). Kept module-level so the unit
# test can pin it and future tweaks stay in one place.
_RESERVE_BETA_PARAMS: tuple[float, float] = (30, 2)


def expected_reserve(age_penalty: float) -> float:
    """The mean organ reserve of a person with ``age_penalty`` and no chronic
    disease: the mean of the reserve draw, ``a / (a + b)`` of
    :data:`_RESERVE_BETA_PARAMS`, less the age penalty, floored like the draw
    (Issue #4539: the healthy reference a chronic shortfall is measured from).
    Draws nothing."""
    a, b = _RESERVE_BETA_PARAMS
    return max(RESERVE_FLOOR, a / (a + b) - age_penalty)


def _generate_stage(code: str, severity: str, rng: np.random.Generator) -> str:
    """Generate clinical staging text for a chronic condition by ICD code.

    Stage lists and selection weights live in
    ``clinosim.modules.patient._severity_activation`` (per Issue #637
    PR-D); this function only owns the per-code branching + display-string
    formatting. The severity-score table ``STAGE_SEVERITY`` used
    downstream is imported and re-exported from the same module.
    """
    base = code.split(".")[0]
    if base == "N18":  # CKD (KDIGO G1-G5)
        return str(rng.choice(N18_STAGES, p=N18_STAGE_WEIGHTS))
    if base == "I50":  # Heart failure (NYHA I-IV)
        weights = I50_STAGE_WEIGHTS_MILD if severity == "mild" else I50_STAGE_WEIGHTS_DEFAULT
        return str(rng.choice(I50_STAGES, p=weights))
    if base == "J44":  # COPD (GOLD 1-4)
        return str(rng.choice(J44_STAGES, p=J44_STAGE_WEIGHTS))
    if base == "J45":  # Asthma (NAEPP EPR-3)
        return str(rng.choice(J45_STAGES, p=J45_STAGE_WEIGHTS))
    if base == "I10":  # Hypertension (ACC-AHA 2017 / JNC-8)
        return f"Stage {str(rng.choice(I10_STAGES, p=I10_STAGE_WEIGHTS))}"
    if base == "I25":  # Ischemic heart disease (CCS class)
        return str(rng.choice(I25_STAGES, p=I25_STAGE_WEIGHTS))
    if base == "F00":  # Dementia (Clinical Dementia Rating)
        return str(rng.choice(F00_STAGES, p=F00_STAGE_WEIGHTS))
    if base == "K70":  # Alcoholic liver disease (Child-Pugh A/B/C)
        return str(rng.choice(K70_STAGES, p=K70_STAGE_WEIGHTS))
    if base == "K74":  # Non-alcoholic cirrhosis (Child-Pugh A/B/C)
        return str(rng.choice(K74_STAGES, p=K74_STAGE_WEIGHTS))
    if base == "G20":  # Parkinson's disease (Hoehn & Yahr 1-5)
        return str(rng.choice(G20_STAGES, p=G20_STAGE_WEIGHTS))
    if base == "I48":  # Atrial fibrillation (AHA/ACC/HRS 2024)
        return str(rng.choice(I48_STAGES, p=I48_STAGE_WEIGHTS))
    if base == "G35":  # Multiple sclerosis (banded EDSS)
        return str(rng.choice(G35_STAGES, p=G35_STAGE_WEIGHTS))
    if base == "I69":  # Stroke sequelae (modified Rankin Scale)
        # I69.1 (ICH sequela) has a rightward-shifted discharge mRS vs
        # I69.3 (ischemic sequela) — hemorrhagic survivors retain more
        # residual deficit per Kleindorfer 2021 Stroke. Both share the
        # mRS stage label set (I69_3_STAGES).
        if code == "I69.1":
            return str(rng.choice(I69_3_STAGES, p=I69_1_STAGE_WEIGHTS))
        return str(rng.choice(I69_3_STAGES, p=I69_3_STAGE_WEIGHTS))
    if base in ("F32", "F33"):  # Depression severity (PHQ-9 Kroenke bands)
        return str(rng.choice(F32_STAGES, p=F32_STAGE_WEIGHTS))
    if code == "F41.1":  # Generalized anxiety severity (GAD-7 Spitzer bands)
        return str(rng.choice(F41_1_STAGES, p=F41_1_STAGE_WEIGHTS))
    return ""


@lru_cache(maxsize=1)
def _chronic_onset_min_age_table() -> tuple[dict[str, int], int]:
    """Return (codes_dict, default_min_years) from the shared yaml (Issue #968)."""
    from clinosim.locale.loader import load_chronic_age_limits

    data = load_chronic_age_limits()
    codes = {str(k): int(v) for k, v in (data.get("codes") or {}).items()}
    default = int(data.get("default_min_years", 0))
    return codes, default


def _chronic_onset_floor(dob: date, code: str) -> date:
    """The earliest onset date of ``code`` for a person born on ``dob``: the
    birthday at the code's minimum onset age in calendar years (Issue #3834;
    a 29 February birth turns the year on 1 March of a common year), and
    ``dob + 1 day`` for a code without a floor so no Condition shares its
    subject's birth date."""
    codes, default_years = _chronic_onset_min_age_table()
    min_years = int(codes.get(code.split(".")[0], default_years))
    if min_years <= 0:
        return date.fromordinal(dob.toordinal() + 1)
    try:
        return dob.replace(year=dob.year + min_years)
    except ValueError:  # 29 February -> 1 March
        return date(dob.year + min_years, 3, 1)


def _clamp_chronic_onset(sampled: date, dob: date | None, code: str) -> date:
    """Clamp a sampled chronic-condition onset date so it never precedes
    the birthday at the code's minimum onset age (Issue #968, calendar years
    since Issue #3834).

    - When ``dob`` is unknown, returns ``sampled`` unchanged (activator
      caller guarantees dob is populated for real patients).
    - Sampled dates after the floor pass through unmodified — the clamp is
      a floor, not a redistribution, to preserve the RNG cascade (adult
      distributions are unchanged; only pediatric edge cases move).
    """
    if dob is None:
        return sampled
    floor = _chronic_onset_floor(dob, code)
    return floor if sampled < floor else sampled


def derive_implied_chronic_onset(
    patient_id: str,
    code: str,
    reference_date: date,
    dob: date | None,
) -> date:
    """Backdate an implied-chronic Condition onset deterministically from
    ``(patient_id, code)`` so it precedes the reference (acute-admission) date
    by a plausible 1-14 years — mirroring the activator's population-time
    sampling window — without consuming the master RNG (Issue #1339).

    Callers (currently ``simulator/inpatient.py``'s the disease YAMLs' ``implied_chronic_codes``
    branch) previously stamped ``onset_date = admission_date``, which produced
    same-day "chronic condition first appearing at the acute event" records.
    That is clinically wrong: an implied chronic co-morbidity discovered on
    workup was pre-existing for years — the admission is the *documentation*
    event, not the onset.

    The offset is derived from ``SHA256(patient_id|base_code|implied_onset)``
    so a patient keeps the same onset across the yearly re-derivations. Applies the
    same ``dob + min_onset_age`` floor as :func:`_clamp_chronic_onset` so
    pediatric edge cases stay clinically valid.
    """
    base_code = code.split(".")[0]
    seed = int(
        hashlib.sha256(f"{patient_id}|{base_code}|implied_onset".encode()).hexdigest()[:16],
        16,
    )
    # 1-14 years back plus 0-364 additional days (matches the activator's
    # 1..14 exclusive sampling window CHRONIC_ONSET_YEAR_MIN..MAX_EXCLUSIVE).
    years_back = 1 + (seed % 14)
    extra_days = (seed >> 16) % 365
    sampled = reference_date - timedelta(days=years_back * 365 + extra_days)
    return _clamp_chronic_onset(sampled, dob, code)


def _sample_insurance(demo: dict, age: int, rng: np.random.Generator) -> str:
    """Sample insurance type from insurance_distribution age bands."""
    bands = demo.get("insurance_distribution") or []
    for band in bands:
        if age_band_covers(band.get("age_range", "0-99"), age):
            weights_dict = band.get("weights") or {}
            if weights_dict:
                keys = list(weights_dict.keys())
                probs = normalize_probabilities([weights_dict[k] for k in keys], fallback="raise")
                return str(rng.choice(keys, p=probs))
    # Fallback: no matching band
    return ""


# Phase 1 longitudinal migration (Issue #1695): _glycemic_control_at_year
# retired. HbA1c lookup is now via
# clinosim.modules.longitudinal.engine.state_at(person, when).continuous["hba1c"]
# — see the E11 / E10 branch in _build_chronic_conditions below.


def _carries_code(person: Any, code_base: str) -> bool:
    """Whether ``person``'s problem list holds a ``code_base`` problem now (a
    person record lists codes, a patient profile ``ChronicCondition`` entries)."""
    return any(
        str(getattr(c, "code", c)).split(".")[0] == code_base for c in getattr(person, "chronic_conditions", None) or []
    )


def _snapshot_for_year(history: list[Any], as_of_year: int | None) -> Any:
    """The yearly snapshot that states the person's state in ``as_of_year``: the
    snapshot of that year, else the latest one before it, else (a year that
    precedes the first snapshot, Issue #4668) the first one; the latest when
    ``as_of_year`` is None. ``history`` is not empty."""
    if as_of_year is None:
        return history[-1]
    earlier = [snap for snap in history if snap.year <= as_of_year]
    return earlier[-1] if earlier else history[0]


def _stage_at_year(person: PersonRecord, code_base: str, as_of_year: int | None) -> str:
    """Phase 2 longitudinal (Issue #1696) — encounter-time stage lookup.

    Walks ``person.longitudinal_history`` for the stage of ``code_base``.
    The engine's Markov pattern writes a stage only on the year(s) it
    re-draws (dense for CKD / COPD / HbA1c; sparse for F00 dementia,
    I48 AFib permanent, C-chapter cancer AJCC) so a strict year-exact
    lookup produces 93-100 % empty-stage writeback for sparse codes
    (Issue #1753). Semantics:

    * ``as_of_year`` is None → return the stage from the LATEST snapshot
      whose ``chronic_stages`` contains ``code_base``, or ``""`` if no
      snapshot ever did.
    * ``as_of_year`` is provided → return the stage from the latest
      snapshot ``s`` such that ``s.year <= as_of_year`` AND
      ``code_base in s.chronic_stages``. When no snapshot ``<= as_of_year``
      carries the stage, forward-clamp to the EARLIEST snapshot that
      does (the chronic condition is already on the problem list; the
      engine's first assignment is a better proxy than ``""``, which
      renders as "stage unknown" downstream).
    * Empty history or code never staged → ``""``.
    """
    history = person.longitudinal_history or []
    if not history:
        return ""
    # Pre-scope guard: an as_of year that precedes the person's earliest
    # snapshot year (the longitudinal engine had not yet entered scope) returns
    # ``""`` for a code the person does not carry. Issue #4649 / #4668: a person
    # who carries the code (any staged code) took the problem with them into the
    # years before the first snapshot (the snapshot of a run is seeded at the
    # population's base year, which may follow the first simulated year), so
    # those years take the forward clamp below, as a gap between two snapshots
    # already does.
    if as_of_year is not None and as_of_year < history[0].year and not _carries_code(person, code_base):
        return ""
    # Walk history for the latest snapshot <= as_of_year that CONTAINS
    # the code. Issue #1753: pre-fix picked the latest snapshot regardless
    # of whether it carried the code, so a sparse Markov writer (F00,
    # C-chapter cancer AJCC, I48 Permanent) returned ``""`` even when
    # the stage was present in an earlier snapshot within scope.
    best_prior: str = ""
    earliest_hit: str = ""
    for snap in history:
        stage = snap.chronic_stages.get(code_base)
        if not stage:
            continue
        if not earliest_hit:
            earliest_hit = stage
        if as_of_year is None or snap.year <= as_of_year:
            best_prior = stage
    if best_prior:
        return best_prior
    # No snapshot <= as_of_year carries the stage, but a LATER snapshot
    # within scope does. Forward-clamp to that earliest hit — the chronic
    # condition is already on the problem list and the engine's first
    # assignment is a better proxy than ``""`` (which renders as "stage
    # unknown" downstream).
    return earliest_hit


def chronic_stage_at_year(person: Any, code_base: str, as_of_year: int | None) -> str:
    """Public entry of :func:`_stage_at_year` for callers outside the patient
    module (Issue #4669): the stage a record of ``as_of_year`` states for the
    staged problem ``code_base``. A diabetes problem states its HbA1c latent
    (Issue #4686), the other codes their ladder stage."""
    if concept_group("diabetes").contains(code_base):
        return _diabetes_stage_at_year(person, as_of_year)
    return _stage_at_year(person, code_base, as_of_year)


def sample_chronic_stage(code: str, severity: str, rng: np.random.Generator) -> str:
    """Public entry of :func:`_generate_stage` for callers outside the patient
    module (Issue #4686): the stage the activation draws for ``code``."""
    return _generate_stage(code, severity, rng)


def stage_severity_score(code_base: str, stage: str) -> float | None:
    """The severity score the activation gives a ``code_base`` problem at
    ``stage`` (``stage_severity.yaml``), None when the code or stage has none
    (Issue #4764: a restated stage takes its score with it)."""
    return STAGE_SEVERITY.get(code_base, {}).get(stage)


def _diabetes_stage_at_year(person: Any, as_of_year: int | None) -> str:
    """``"HbA1c x.x%"`` of the person's snapshot for ``as_of_year``
    (``_snapshot_for_year``); ``""`` when the person has no HbA1c latent there."""
    history = person.longitudinal_history or []
    hba1c_val = _snapshot_for_year(history, as_of_year).continuous.get("hba1c") if history else None
    return f"HbA1c {hba1c_val:.1f}%" if hba1c_val is not None else ""


def _chronic_onset_year(person: PersonRecord, code: str, years_back: int) -> tuple[int, int]:
    """Return ``(onset_year, ceiling_year)`` for a chronic code (Issue #2867).

    The onset must precede every visit, medication and note naming the
    condition, i.e. the first simulated year the code is on the problem
    list (``person.chronic_first_year``):

    - present when the run's yearly aging pass first saw the person
      (baseline): ``years_back`` (1-14) years before that first year, so
      the onset is before the simulated window;
    - added later in the run (incident): the year before the code is first
      on the list (the drawn ``years_back`` is not used), so no visit of
      that year precedes the onset;
    - outside a simulation run (``chronic_tracked_from`` unset): the fixed
      ``CHRONIC_ONSET_YEAR_REFERENCE`` as before.

    Uses only the existing draw, so no stream moves.
    """
    tracked_from = person.chronic_tracked_from
    if tracked_from is None:
        anchor = CHRONIC_ONSET_YEAR_REFERENCE
        return max(CHRONIC_ONSET_YEAR_FLOOR, anchor - years_back), anchor
    first_year = person.chronic_first_year.get(code, tracked_from)
    if first_year > tracked_from:
        return first_year - 1, first_year - 1
    return max(CHRONIC_ONSET_YEAR_FLOOR, tracked_from - years_back), tracked_from - 1


def _derive_chronic_conditions(
    person: PersonRecord,
    rng: np.random.Generator,
    *,
    as_of_year: int | None = None,
) -> list[ChronicCondition]:
    """Build :class:`ChronicCondition` entries for every ICD code on
    ``person.chronic_conditions``.

    Consumes a fixed per-code RNG budget (onset-date integers, severity
    coin flip, stage draws, controlled-flag + generic-severity uniforms,
    plus two vitality-adjustment reads downstream) in a deterministic
    order so byte-identity holds across refactors. The function also
    writes staged values back to ``person.disease_stages[code_base]``
    for the aging-hook disease-progression pass (Issue #1572 Phase 2.5).

    Extracted from ``activate_patient`` as part of META #1633 P6 to
    reduce the main orchestrator's size; the body is unchanged from
    the pre-refactor inline loop.
    """
    from clinosim.modules.longitudinal import record_fixed_stage

    conditions: list[ChronicCondition] = []
    for code in person.chronic_conditions:
        # Random onset year (1-14 yrs before the anchor) and random month/day
        years_back = int(rng.integers(CHRONIC_ONSET_YEAR_MIN, CHRONIC_ONSET_YEAR_MAX_EXCLUSIVE))
        onset_year, ceiling_year = _chronic_onset_year(person, code, years_back)
        onset_month = int(rng.integers(CHRONIC_ONSET_MONTH_MIN, CHRONIC_ONSET_MONTH_MAX_EXCLUSIVE))
        onset_day = int(rng.integers(CHRONIC_ONSET_DAY_MIN, CHRONIC_ONSET_DAY_MAX_EXCLUSIVE))
        sev = "mild" if rng.random() < CHRONIC_SEVERITY_MILD_PROBABILITY else "moderate"
        # Stage by ICD code. For diabetes (E11/E10) the stage HbA1c, the lab HbA1c, and the
        # Glucose baseline all derive from one continuous glycemic_control axis. We reuse the
        # single float draw that _generate_stage's E11 branch used to consume (now reinterpreted
        # here).
        code_base = code.split(".")[0]
        if concept_group("diabetes").contains(code_base):  # Issue #2281
            # Phase 1 longitudinal migration (Issue #1695): HbA1c is now
            # a first-class latent on PersonRecord.longitudinal_history.
            # Reconstruct the stage string from the snapshot of as_of_year
            # (``_snapshot_for_year``).
            # The retired gc_draw / _glycemic_control_at_year /
            # hba1c_from_glycemic_control chain is gone.
            glycemic_control = None  # retained field preserved for downstream readers
            stage = _diabetes_stage_at_year(person, as_of_year)
        else:
            glycemic_control = None
            # Phase 2 longitudinal (Issue #1696): when the longitudinal
            # engine owns this disease's stage (markov yaml under
            # locale/shared/longitudinal/stage/), the engine is single
            # source of truth and the stage is read from the person's history;
            # nothing is drawn for it.
            engine_owns = any(code_base in snap.chronic_stages for snap in (person.longitudinal_history or []))
            # Issue #4764: hypertension has no yearly ladder. Its stage is
            # drawn here once, then stated by the history like a ladder stage,
            # so the history and every later activation agree with this one.
            # The draw is taken either way, so no stream depends on which.
            fixed_stage = _generate_stage(code, sev, rng) if code_base == "I10" else ""
            if engine_owns:
                stage = _stage_at_year(person, code_base, as_of_year)
            else:
                stage = fixed_stage or _generate_stage(code, sev, rng)
                record_fixed_stage(
                    person.longitudinal_history or [],
                    code_base,
                    stage,
                    from_year=person.chronic_first_year.get(code, person.chronic_tracked_from),
                )
        # Phase 2 longitudinal: no mirror-write to person.disease_stages
        # anymore — the engine is single source of truth, read via
        # state_at / _stage_at_year. The field itself is retired in
        # Phase 2 Task 11.
        controlled_flag = rng.random() < CHRONIC_CONTROLLED_PROBABILITY
        # Graded-stage conditions derive severity_score from the stage instead
        # of the generic uniform(0.1, 0.4) shared by other chronic conditions;
        # the uniform is drawn only when it is the value used. STAGE_SEVERITY
        # is keyed by the stored stage label ("CKD G3b"; Issue #2289).
        if code_base in STAGE_SEVERITY and stage in STAGE_SEVERITY[code_base]:
            severity_score = STAGE_SEVERITY[code_base][stage]
        else:
            severity_score = float(rng.uniform(GENERIC_SEVERITY_UNIFORM_MIN, GENERIC_SEVERITY_UNIFORM_MAX))
        # Issue #968: clamp the sampled onset so it never precedes the
        # patient's date_of_birth + per-disease minimum onset age. Prior
        # to this fix pediatric patients could receive chronic conditions
        # (notably J45 asthma) with onset dates years before they were
        # born because the sampler picks an adult-typical "diagnosed
        # 1-15 years ago" window with no birthDate guard.
        _sampled_onset = date(onset_year, onset_month, onset_day)
        _dob = getattr(person, "date_of_birth", None)
        _clamped = _clamp_chronic_onset(_sampled_onset, _dob, code)
        # Cap at the anchor's ceiling so a very-young patient does not get
        # an onset date after the condition is first on the problem list.
        # If the cap would push onset below dob (patient born after the
        # ceiling), keep the birthDate floor instead — never regress into
        # pre-birth territory.
        _ref_ceiling = date(ceiling_year, 12, 31)
        if _clamped > _ref_ceiling and _dob is not None and _ref_ceiling >= _dob:
            _clamped = _ref_ceiling
        # Issue #3834: a person still below the code's minimum onset age at the
        # anchor cannot carry the condition yet (the draws above are taken, so
        # no stream moves).
        if _dob is not None and _clamped < _chronic_onset_floor(_dob, code):
            continue
        # Issue #3037: the person's onset, once dated, is the same in every
        # record (the draws above are still taken, so no stream moves).
        _clamped = person.chronic_onset.setdefault(code, _clamped)
        conditions.append(
            ChronicCondition(
                code=code,
                system="icd-10-cm",
                onset_date=_clamped,
                severity=sev,
                controlled=controlled_flag,
                severity_score=severity_score,
                stage=stage,
                glycemic_control=glycemic_control,
            )
        )
    return conditions


def _pediatric_median(vital: str, age_months: int, adult: float) -> float:
    """The age-band median of ``vital`` for a child, else the ``adult`` value (Issue #2872)."""
    from clinosim.modules.observation.pediatric_ranges import pediatric_vital_range

    band = pediatric_vital_range(vital, age_months)
    return adult if band is None else band.median


def _pediatric_pressure_sd(vital: str, age_months: int, adult: float) -> float:
    """The standard deviation of a child's baseline blood-pressure draw, else the ``adult`` one
    (Issue #5328): the distance from the age-band median to its upper limit, taken as the 95th
    centile, so that about 1 child in 20 is above the normal range for the age."""
    from clinosim.modules.observation.pediatric_ranges import pediatric_vital_range

    band = pediatric_vital_range(vital, age_months)
    return adult if band is None else (band.high - band.median) / PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z


def _highest_diastolic(systolic: int) -> int:
    """The highest baseline diastolic pressure beside ``systolic`` (Issue #5332): the pulse
    pressure is at least ``BASELINE_MIN_PULSE_PRESSURE_RATIO`` of the systolic pressure."""
    return systolic - math.ceil(systolic * BASELINE_MIN_PULSE_PRESSURE_RATIO)


def _baseline_spo2_mean_and_ceiling(age_months: int) -> tuple[float, float]:
    """Mean and ceiling of the baseline SpO2 draw: a child's (below the pediatric cut-off,
    Issue #2987) or the adult one."""
    if age_months < pediatric_upper_age_months():
        return PEDIATRIC_BASELINE_SPO2_MEAN, PEDIATRIC_BASELINE_SPO2_CEILING
    return BASELINE_SPO2_MEAN, BASELINE_SPO2_CEILING


def _emergency_contact_phone(person: PersonRecord, country: str, *, guardian: bool = False) -> str:
    """The emergency contact's own mobile number (Issue #3695): drawn from the
    country's mobile pattern with a stream seeded by the person id and birth
    date, so every record of the person carries the same number. A minor's
    parent contact (``guardian``, Issue #3832) uses a stream of its own."""
    from clinosim.locale.loader import load_addresses
    from clinosim.modules.population.person_identity import generate_phone
    from clinosim.seeding import emergency_contact_phone_seed, guardian_contact_phone_seed

    seed_fn = guardian_contact_phone_seed if guardian else emergency_contact_phone_seed
    rng = determinism.default_rng(seed_fn(person.person_id, str(person.date_of_birth)))
    count("contact.phone.generated")
    return generate_phone(load_addresses(country), "mobile", rng)


def _sample_emergency_contact(
    relationships: tuple[list[str], list[float]],
    sex: str,
    family_name: str,
    country: str,
    rng: np.random.Generator,
) -> tuple[str, str, str, str, str]:
    """Draw an adult's emergency contact: ``(relationship, name, sex,
    family_name, given_name)`` (Issue #3599: the sex and the name parts are
    the ones the name was built from and are kept on the record).

    The relationship comes from ``relationships`` (labels, probabilities: the
    row of the person's marital status and age band, Issue #3189); a spouse
    is of the opposite sex, any other relative's sex is drawn. The contact
    shares the patient's family name (a spouse by the household convention,
    a child, parent or sibling by the patient's birth family name).
    """
    labels, probs = relationships
    rel = str(rng.choice(labels, p=probs))
    # The draw order is the one the contact had before its sex was kept, so
    # the name of an existing cohort is unchanged.
    if rel == "spouse":
        contact_sex = "F" if sex == "M" else "M"
    else:
        contact_sex = str(rng.choice(["M", "F"]))
    try:
        name_data = load_names(country)
        given = sample_given_name(name_data, contact_sex, rng)
        # JP uses 'kanji' key, US uses 'name' key
        given_name = given.get("kanji") or given.get("name", "")
        if not given_name:
            raise ValueError("empty given name")
        text = " ".join(country_profile(country).formats.name_parts(family_name, given_name))
        count("contact.given_name.sampled")
        return rel, text, contact_sex, family_name, given_name
    except Exception:
        # Fallback if name data unavailable: the catalog's family-contact
        # label in the country's output language (FP-UNIFY-4 sibling class).
        return rel, t("module_text.family_contact", lang_for(country), family=family_name), contact_sex, family_name, ""


def _employment_status(age: int, demo: dict) -> str:
    """The employment status coded for ``age``: a minor below the table's
    ``not_stated_below_age`` has none (""), a school-age minor is a "student"
    (Issue #3658, ``employment_status.minor`` of demographics.yaml); an adult
    is "retired" from ``EMPLOYMENT_RETIREMENT_AGE_MIN``, else "employed"."""
    minor = (demo.get("employment_status") or {}).get("minor") or {}
    not_stated_below = int(minor.get("not_stated_below_age", EMPLOYMENT_NOT_STATED_BELOW_AGE))
    student_max = int(minor.get("student_max_age", EMPLOYMENT_STUDENT_MAX_AGE))
    if age < not_stated_below:
        return ""
    if age <= student_max:
        return "student"
    return "retired" if age >= EMPLOYMENT_RETIREMENT_AGE_MIN else "employed"


def _without_open_holds(current_meds: list[Any], held: list[Any]) -> list[Any]:
    """Issue #4288: ``current_meds`` without the drugs of the open holds
    (``HeldMedication``, ``ended_on`` not set). A held drug is restarted only
    by its rule at an outpatient visit (``disease.discharge_holds.resumption_due``)
    or by a later discharge prescription; the yearly profile, which derives the
    home medications of the chronic conditions again, does not put it back
    (Issue #4243 ended the hold on 1 January instead, a restart no document
    stated), nor another drug of the class the hold covers
    (``disease.discharge_holds.held_drug_keys``: no warfarin derived while
    apixaban is held after an intracerebral hemorrhage). Filtering only: the
    derivation's draws are unchanged."""
    from clinosim.codes.drugs import drug_key
    from clinosim.modules.disease.discharge_holds import held_drug_keys

    open_keys = {k for h in held if h.ended_on is None for k in held_drug_keys(h)}
    if not open_keys:
        return current_meds
    kept = []
    for med in current_meds:
        if drug_key(med.drug_name) in open_keys:
            count("held_medication.kept_off.derived")
            continue
        kept.append(med)
    return kept


def _encounter_latent(person: PersonRecord, as_of_year: int | None, name: str) -> float | None:
    """The longitudinal latent ``name`` of ``as_of_year`` (Issue #4550;
    ``longitudinal.latent_at``), ``None`` without a year or a latent."""
    if as_of_year is None:
        return None
    from clinosim.modules.longitudinal.engine import latent_at

    return latent_at(person, as_of_year, name)


def activate_patient(
    person: PersonRecord,
    rng: np.random.Generator,
    demo: dict,
    as_of_year: int | None = None,
    *,
    master_seed: int = 0,
) -> PatientProfile:
    """Convert Layer 1 PersonRecord to Layer 2 PatientProfile.

    ``master_seed`` (Issue #4561): the run seed the baseline vital signs and
    the vital lifts of the chronic conditions are drawn under, from a stream
    of their own (``seeding.baseline_vitals_seed``), so a condition added between
    two yearly profiles does not move the person's baseline heart rate, blood
    pressure or SpO2. ``rng`` still makes the draws it made for them (discarded)
    so that no other draw of the person moves. A caller without a run seed (a
    unit test) leaves it at 0.

    ``as_of_year`` (Issue #1581): when provided, encounter-time stage
    lookups honour the year-indexed ``disease_stage_history`` so an
    encounter in sim year 1 sees the year-1 stage rather than the
    end-of-sim snapshot. ``None`` preserves the pre-#1581 behaviour
    (latest-only lookup).
    """
    age = person.age
    sex = person.sex

    # Height from physiology section; BMI already set in Layer 1
    phys = demo.get("physiology") or {}
    ht_cfg = phys.get("height_cm") or {}
    sex_key = "male" if sex == "M" else "female"

    # Derive country up front so the pediatric branch below can key
    # the correct growth-chart row before the per-age sampling runs.
    country = demo.get("_country", "US") if isinstance(demo, dict) else "US"

    # Pediatric branch (age below the pediatric cut-off): sample height
    # from the growth-chart median for this age / sex, otherwise the
    # activator inherits the adult distribution (mean ≈ 170 / 157.5 cm)
    # and a 4-year-old lands on an adult-size stored profile. One
    # rng.normal draw either way.
    peds_height = _peds_height_params(country, sex, age) if age < pediatric_upper_age_years() else None
    if peds_height is not None:
        count("anthropometry.pediatric.height_params")
        ht_mean = peds_height["mean"]
        ht_std = peds_height["std"]
        height = float(rng.normal(ht_mean, ht_std))
    else:
        ht_mean = (ht_cfg.get(sex_key) or {}).get("mean", 170.0 if sex == "M" else 157.5)
        ht_std = (ht_cfg.get(sex_key) or {}).get("std", 5.5)
        shrink = ht_cfg.get("shrinkage_per_decade_after_60", 0.5)
        height = float(rng.normal(ht_mean, ht_std))
        if age > 60:
            height -= (age - 60) / 10 * shrink
    # Issue #4550: an encounter's BMI is the BMI latent of its year (the
    # yearly drift of longitudinal/anthropometry/bmi_drift.yaml), else the
    # Layer-1 BMI; the weight follows from it. Only a chain seeded from the
    # Layer-1 BMI is read: a person who comes of age during the simulation
    # starts the chain from the yaml's placeholder draw, not from their BMI.
    history = person.longitudinal_history or []
    bmi = _encounter_latent(person, as_of_year, "bmi") if history and "bmi" in history[0].continuous else None
    if bmi is None:
        bmi = person.bmi
    weight = bmi * (height / 100) ** 2

    # (``country`` was derived above alongside the pediatric branch —
    # also used downstream for name formatting, language, etc.
    # Issue #570 convention: default US when demo lacks _country.)

    # Physiological profile
    age_penalty = max(0, (age - AGE_PENALTY_MIN_AGE) * AGE_PENALTY_SCALE)
    # Issue #3142: phenotype distribution from locale/<cc>/population_genetics.yaml.
    _metabolism = load_population_genetics(country).drug_metabolism_phenotypes
    profile = PatientPhysiologicalProfile(
        immune_reactivity=float(rng.beta(*IMMUNE_REACTIVITY_BETA_PARAMS)),
        drug_metabolism_rate=str(rng.choice(tuple(_metabolism), p=tuple(_metabolism.values()))),
        renal_reserve=max(RESERVE_FLOOR, float(rng.beta(*_RESERVE_BETA_PARAMS)) - age_penalty),
        cardiac_reserve=max(RESERVE_FLOOR, float(rng.beta(*_RESERVE_BETA_PARAMS)) - age_penalty),
        cardiac_reserve_expected=expected_reserve(age_penalty),
        hepatic_reserve=max(
            RESERVE_FLOOR, float(rng.beta(*_RESERVE_BETA_PARAMS)) - age_penalty * AGE_PENALTY_HEPATIC_RATIO
        ),
        treatment_sensitivity=float(rng.normal(TREATMENT_SENSITIVITY_MEAN, TREATMENT_SENSITIVITY_SD)),
        symptom_reporting_bias=float(rng.normal(SYMPTOM_REPORTING_BIAS_MEAN, SYMPTOM_REPORTING_BIAS_SD)),
        delirium_susceptibility=float(rng.beta(*DELIRIUM_BETA_PARAMS))
        + (DELIRIUM_ELDERLY_PREMIUM if age >= DELIRIUM_ELDERLY_AGE_THRESHOLD else 0)
        + (DELIRIUM_DEMENTIA_PREMIUM if has_condition(person, "dementia") else 0)
        + (DELIRIUM_PARKINSON_PREMIUM if "G20" in person.chronic_conditions else 0),
        dvt_susceptibility=float(rng.beta(*DVT_BETA_PARAMS))
        + (DVT_ELDERLY_PREMIUM if age >= DVT_ELDERLY_AGE_THRESHOLD else 0),
    )

    # Chronic conditions (expand from ICD codes)
    conditions = _derive_chronic_conditions(person, rng, as_of_year=as_of_year)
    from clinosim.modules.patient.dialysis_marker import dialysis_status_conditions, mark_maintenance_dialysis

    on_dialysis = mark_maintenance_dialysis(person, conditions, country)  # Issue #4644, no RNG
    # Issue #5347: the kidney reserve of the year follows the stated CKD stage, so the eGFR of
    # the baseline creatinine lies in the category of the stage. No RNG.
    from clinosim.modules.longitudinal.ckd_stage_reserve import renal_reserve_for_ckd_stage

    profile.renal_reserve = renal_reserve_for_ckd_stage(
        profile, conditions, age=age, sex=sex, height_cm=height, country=country
    )

    # Allergies — allergy_enricher (POST_POPULATION, order=10) populates person.allergies
    # before activate_patient is called in production (engine.py run_stage then _activate_cached).
    # For the debug test-encounter CLI path (no enricher), default to empty list.
    person_allergies = getattr(person, "allergies", None)
    if person_allergies is not None:
        allergies = list(person_allergies)  # enricher path — use as-is (incl. empty list)
    else:
        # Enricher did not run (debug test-encounter path); no legacy sampling needed.
        allergies = []

    # Baseline vitals
    hr_base: float = BASELINE_HR_BASE_MALE if sex == "M" else BASELINE_HR_BASE_FEMALE
    sbp_base = BASELINE_SBP_BASE + max(0, (age - BASELINE_SBP_AGE_REFERENCE)) * BASELINE_SBP_AGE_SCALE
    dbp_base = BASELINE_DBP_BASE + max(0, (age - BASELINE_DBP_AGE_REFERENCE)) * BASELINE_DBP_AGE_SCALE
    rr_base: float = BASELINE_RR_MEAN
    # Issue #2872: a child's baseline centres on the median for their age
    # (Fleming 2011 HR / RR, PALS 2020 BP); same draws, so the stream is unchanged.
    _age_months = age * 12 + PEDIATRIC_BASELINE_MID_YEAR_MONTHS
    hr_base = _pediatric_median("heart_rate", _age_months, hr_base)
    sbp_base = _pediatric_median("systolic_bp", _age_months, sbp_base)
    # Issue #4550: a hypertensive adult's baseline SBP centres on the SBP
    # latent of the year (longitudinal/vitals/sbp_trajectory.yaml, the value
    # the antihypertensive escalation events read); the same draw is made.
    sbp_latent = _encounter_latent(person, as_of_year, "sbp")
    if sbp_latent is not None:
        sbp_base = sbp_latent
    dbp_base = _pediatric_median("diastolic_bp", _age_months, dbp_base)
    rr_base = _pediatric_median("respiratory_rate", _age_months, rr_base)
    # Issue #2987: a child's SpO2 centres on 99 % (adults 97.5 %); same draw.
    spo2_base, spo2_ceiling = _baseline_spo2_mean_and_ceiling(_age_months)
    # Issue #4561: the vitals have a stream of their own, set by the person and
    # the run seed, not by the draws of the conditions before them.
    vitals_rng = determinism.default_rng(baseline_vitals_seed(master_seed, person.person_id))
    sbp_sd, dbp_sd = float(BASELINE_SBP_SAMPLE_SD), float(BASELINE_DBP_SAMPLE_SD)
    vitals = BaselineVitals(
        temperature=round(float(vitals_rng.normal(BASELINE_TEMPERATURE_MEAN, BASELINE_TEMPERATURE_SD)), 1),
        heart_rate=int(vitals_rng.normal(hr_base, BASELINE_HR_SAMPLE_SD)),
        # Issue #5328: a child's spread follows the normal range for the age; same draws.
        systolic_bp=int(vitals_rng.normal(sbp_base, _pediatric_pressure_sd("systolic_bp", _age_months, sbp_sd))),
        diastolic_bp=int(vitals_rng.normal(dbp_base, _pediatric_pressure_sd("diastolic_bp", _age_months, dbp_sd))),
        respiratory_rate=int(vitals_rng.normal(rr_base, BASELINE_RR_SD)),
        spo2=round(float(min(spo2_ceiling, vitals_rng.normal(spo2_base, BASELINE_SPO2_SD))), 1),
        # Issue #2988: a child's HR / RR follow the age at each visit.
        reference_age_months=_age_months if _age_months < pediatric_upper_age_months() else None,
    )

    # Chronic condition adjustments to baseline vitals
    # I10 (hypertension): stage-scaled elevation (FP-I10). severity_score is 0.30
    # (Stage 1) / 0.60 (Stage 2), so Stage 2 raises BP more than Stage 1 — the stage is
    # now a real physiological consumer rather than a no-op. No new rng draw.
    _severity_by_code = {c.code: c.severity_score for c in conditions}
    if "I10" in person.chronic_conditions:
        _i10_sev = _severity_by_code.get("I10", I10_DEFAULT_SEVERITY)
        if sbp_latent is None:  # Issue #4550: the latent already holds the hypertension
            vitals.systolic_bp += int(round(I10_SBP_BASE_LIFT + _i10_sev * I10_SBP_SEVERITY_SCALE))
        vitals.diastolic_bp += int(round(I10_DBP_BASE_LIFT + _i10_sev * I10_DBP_SEVERITY_SCALE))
    # Issue #5332: the two pressures are drawn apart, so the diastolic one is kept a
    # set share of the systolic one below it (no draw).
    vitals.diastolic_bp = min(vitals.diastolic_bp, _highest_diastolic(vitals.systolic_bp))
    if "I48" in person.chronic_conditions:
        # irregularly irregular
        vitals.heart_rate += int(vitals_rng.integers(I48_HR_LIFT_MIN, I48_HR_LIFT_MAX_EXCLUSIVE))
        rng.integers(I48_HR_LIFT_MIN, I48_HR_LIFT_MAX_EXCLUSIVE)
    if "J44" in person.chronic_conditions:
        vitals.spo2 = round(min(vitals.spo2, float(vitals_rng.normal(J44_SPO2_LIMIT_MEAN, J44_SPO2_LIMIT_SD))), 1)
        rng.normal(J44_SPO2_LIMIT_MEAN, J44_SPO2_LIMIT_SD)
    if "J45" in person.chronic_conditions:
        vitals.respiratory_rate += int(vitals_rng.integers(J45_RR_LIFT_MIN, J45_RR_LIFT_MAX_EXCLUSIVE))
        rng.integers(J45_RR_LIFT_MIN, J45_RR_LIFT_MAX_EXCLUSIVE)
    if "E03" in person.chronic_conditions:
        vitals.heart_rate -= int(vitals_rng.integers(E03_HR_REDUCTION_MIN, E03_HR_REDUCTION_MAX_EXCLUSIVE))
        rng.integers(E03_HR_REDUCTION_MIN, E03_HR_REDUCTION_MAX_EXCLUSIVE)

    # Build PersonName from Layer 1 data
    # Issue #3141: written name order from the country profile.
    display = " ".join(country_profile(country).formats.name_parts(person.family_name, person.given_name))

    name = PersonName(
        family_name=person.family_name,
        given_name=person.given_name,
        display_name=display,
        name_script=lang_for(country),
        phonetic=person.phonetic,
    )

    # Current medications: from Layer 1 (prior visit discharge) + chronic conditions.
    # Issue #452 PR 3: `person.current_medications` is `list[HomeMedication]`; filter
    # on `.drug_name` (an empty drug_name means the entry has no clinical meaning).
    _layer1_meds = person.current_medications if hasattr(person, "current_medications") else []
    current_meds = [m for m in _layer1_meds if m and m.drug_name]
    # Issue #1581 — hoisted out of the `if not current_meds:` branch
    # so a subsequent activate_patient call (e.g. a different
    # ``as_of_year`` for the same person after the first encounter
    # has already populated ``person.current_medications`` via
    # ``_deactivate_to_layer1``) still has a defined
    # ``_home_med_skip_log`` for the PatientProfile constructor
    # below. Empty list when the person already carries meds is
    # fine — no skip events to log for a persisted set.
    _home_med_skip_log: list = []
    # Cycle 3 C3-NEW-1 (#1745): derive the chronic base regimen UNCONDITIONALLY
    # and union with any Layer-1 pre-existing meds (dedup by drug_name).
    # Previously this was gated behind `if not current_meds:` but the
    # longitudinal engine's Phase 4a / 4b.1 escalation events
    # (htn_escalate_third_agent_i10, dm_escalate_insulin_e11, lipid_escalate_*)
    # can fire via `advance_population` BEFORE the first activate_patient
    # call for a patient, pre-populating `person.current_medications` with
    # just the escalation drug (e.g. HCTZ). The gate then skipped the base
    # derivation and 48 % of multi-chronic adults ended with ≤1 med in a
    # p=2000 US seed=42 5y audit. derive_home_medications runs on a
    # patient-id-seeded sub-RNG, not on year_rng.
    #
    # Derive home medications from chronic conditions via chronic_medications.yaml.
    # CIF stores English drug names (AD-30). JP names resolved at FHIR output.
    #
    # META #957 Incr 1: pregnancy prenatal supplements (folic acid,
    # iron — indexed under the Z34 key in chronic_medications.yaml)
    # were previously attached because Z34 was in chronic_conditions.
    # Post-Incr-1 Z34 lives in `state_periods` instead; when the
    # person has EVER conceived in this sim (state_history non-empty)
    # we synthesize a virtual Z34 ChronicCondition for the med-
    # derivation input ONLY so the supplement regimen still emits
    # as a home medication. The problem-list Condition emit iterates
    # the real `conditions` list (without this virtual entry) so no
    # Z34 problem-list-item leaks back in.
    #
    # Issue #3503: the virtual Z34 input is added only while a pregnancy is
    # open or inside the postpartum window of perinatal.yaml
    # (`lifecycle.prenatal_supplement_postpartum_days`); outside it the
    # supplements are dropped from the carried list.
    _meds_input = conditions
    _prenatal_active = _is_prenatal_supplement_window_active(person, as_of_year)
    if _prenatal_active:
        _meds_input = list(conditions) + [ChronicCondition(code="Z34", system="icd-10-cm")]
    elif _pregnancy_periods(person):
        # Issue #3503: a supplement carried from an earlier activation (or a
        # discharge Rx) stops once the pregnancy + postpartum window is over.
        # Only for a person with a pregnancy on record: for anyone else iron
        # is a treatment of its own (e.g. for anaemia), not a prenatal drug.
        _prenatal_ids = _prenatal_supplement_drug_ids()
        current_meds = [m for m in current_meds if not (m.drug_id and m.drug_id in _prenatal_ids)]
    _derived_meds = derive_home_medications(
        _meds_input,
        patient_id=person.person_id,
        # Issue #2136: the patient's country, so ``locale_exclude`` keeps
        # drugs not marketed there (e.g. fluoxetine in JP) off the list.
        country=country,
        skip_log_out=_home_med_skip_log,
        patient_age=age,
        allergies=allergies,
    )
    from clinosim.modules import drug_safety as _ds

    # Issue #2713: a re-derived drug that duplicates the class of one the
    # person already takes (an earlier pick, or an escalation's substitute —
    # Rosuvastatin for Atorvastatin) is not added back; the existing agent
    # stays. Filtering only: the derivation's draws are unchanged.
    _seen = {m.drug_name for m in current_meds if m.drug_name}
    # Issue #4765: aspirin derived from the chronic conditions is not put back beside a
    # DOAC the person takes (the stay stopped it, or the anticoagulant replaced it); an
    # aspirin the person already takes stays, as at discharge.
    _taken = [
        m.drug_name
        for m in current_meds
        if not (as_of_year and m.course_end[:4] and m.course_end[:4] < str(as_of_year))
    ]
    for _hm in _derived_meds:
        if not _hm.drug_name or _hm.drug_name in _seen:
            continue
        if (_verdict := _ds.aspirin_beside_doac(_hm.drug_name, _taken)) is not None:
            count("chronic.home_med.aspirin_left_off_beside_doac")
            _home_med_skip_log.append(_home_med_derivation_skip(_hm.drug_name, _hm.drug_name_ja, _verdict))
            continue
        if any(
            _ds.reconciliation_drops_candidate(v, _hm.drug_name)
            for v in _ds.check_candidate_against_active(_hm.drug_name, sorted(_seen))
        ):
            continue
        current_meds.append(_hm)
        _seen.add(_hm.drug_name)
    # Issue #4288: a drug with an open hold stays off the list until its rule
    # restarts it (the person's held medications, the same entries).
    held_medications = list(getattr(person, "held_medications", None) or [])
    current_meds = _without_open_holds(current_meds, held_medications)
    # Issue #2924: a carried-over medication the person is now allergic to
    # (an allergy recorded after it was started) is stopped. Filtering only.
    current_meds = [_m for _m in current_meds if not _log_allergy_skip(_m.drug_name, allergies, _home_med_skip_log)]
    # Issue #2717: an anticoagulated patient with chronic coronary disease is
    # not kept on dual antiplatelet therapy as well (no triple therapy).
    from clinosim.modules.drug_safety import limit_triple_antithrombotic

    _as_items: list[dict] = [
        {"drug_name": m.drug_name, "drug_name_ja": m.drug_name_ja, "dose": m.dose, "duration_days": 28}
        for m in current_meds
    ]
    count("chronic.triple_antithrombotic.checked")
    limit_triple_antithrombotic(_as_items, home_medications=[])
    _kept = []
    for _m, _it in zip(current_meds, _as_items):
        if _it.get("duration_days") != 28:
            count("chronic.triple_antithrombotic.aspirin_dropped")
            continue  # aspirin made a short course: not a home medication
        if _it["drug_name"] != _m.drug_name:
            count("chronic.triple_antithrombotic.p2y12_replaced")
            _m = dataclasses.replace(
                _m,
                drug_name=str(_it["drug_name"]),
                drug_name_ja=str(_it.get("drug_name_ja", "") or ""),
                dose=str(_it.get("dose", _m.dose) or ""),
                frequency="daily",
                drug_id="",
            )
        _kept.append(_m)
    current_meds = _kept

    # Address and contact from Layer 1
    from clinosim.types.patient import Address, ContactInfo

    address = Address(
        postal_code=getattr(person, "postal_code", ""),
        state=getattr(person, "state", ""),
        city=getattr(person, "city", ""),
        line1=getattr(person, "address_line", ""),
        country=country,
    )
    phone_mobile = getattr(person, "phone_mobile", "")
    phone_home = getattr(person, "phone_home", "")

    # Emergency contact: typically spouse for married, or child/sibling for elderly
    emergency_name = ""
    emergency_phone = ""
    emergency_rel = ""
    emergency_sex = emergency_role = emergency_family = emergency_given = ""
    guardian_name = str(getattr(person, "guardian_contact_name", "") or "")
    guardian_phone = str(getattr(person, "guardian_contact_phone", "") or "")
    # Marital status (HL7 v3-MaritalStatus code). Issue #3189: drawn once per
    # person from the locale's census table with a person-scoped stream and
    # kept on the person, so every record carries the same status; the
    # emergency contact below is drawn conditional on it.
    adult_age = _marital.adult_min_age(country)
    if age >= adult_age:
        marital_status = _marital.person_marital_status(person, age, country)
    else:
        marital_status = _marital.minor_marital_status(country)
    if age < adult_age and not (guardian_name or guardian_phone):
        # Issue #3658: a minor with no recorded guardian (everyone but a child
        # born in the simulation) names a parent, drawn once from a person-scoped
        # stream of its own and kept on the person's guardian fields, so the
        # activation stream makes no draw and the adult contact that follows at
        # the adult age is not this one.
        _minor_rels = _marital.minor_contact_relationships(country)
        if _minor_rels[0]:
            from clinosim.seeding import guardian_contact_seed

            _guardian_rng = determinism.default_rng(guardian_contact_seed(person.person_id, str(person.date_of_birth)))
            g_rel, g_name, g_sex, g_family, g_given = _sample_emergency_contact(
                _minor_rels, person.sex, name.family_name, country, _guardian_rng
            )
            person.guardian_contact_name = guardian_name = g_name
            person.guardian_contact_phone = guardian_phone = _emergency_contact_phone(person, country, guardian=True)
            person.guardian_contact_relationship = g_rel
            person.guardian_contact_sex = g_sex
            person.guardian_contact_role = _marital.contact_role_code(g_rel, g_sex)
            person.guardian_contact_family_name = g_family
            person.guardian_contact_given_name = g_given
    if age < adult_age and (guardian_name or guardian_phone):
        # A child born in the simulation keeps its mother as the emergency
        # contact on every activation (Issue #2880); no draw is consumed.
        emergency_name = guardian_name
        emergency_phone = guardian_phone
        emergency_rel = str(getattr(person, "guardian_contact_relationship", "") or "")
        emergency_sex = str(getattr(person, "guardian_contact_sex", "") or "")
        emergency_role = str(getattr(person, "guardian_contact_role", "") or "")
        emergency_family = str(getattr(person, "guardian_contact_family_name", "") or "")
        emergency_given = str(getattr(person, "guardian_contact_given_name", "") or "")
    elif age >= adult_age:
        # Issue #3186: the activation stream sits at a position that differs
        # between the per-year activations of one person, so the contact is
        # drawn once from a person-scoped stream and kept on the person.
        emergency_rel = str(getattr(person, "emergency_contact_relationship", "") or "")
        emergency_name = str(getattr(person, "emergency_contact_name", "") or "")
        emergency_sex = str(getattr(person, "emergency_contact_sex", "") or "")
        emergency_role = str(getattr(person, "emergency_contact_role", "") or "")
        emergency_family = str(getattr(person, "emergency_contact_family_name", "") or "")
        emergency_given = str(getattr(person, "emergency_contact_given_name", "") or "")
        # Issue #3189: the relationship is drawn conditional on the marital
        # status (no spouse for a never-married, divorced or widowed person).
        _rels = _marital.contact_relationships(marital_status, age, country)
        if not emergency_rel and _rels[0]:
            from clinosim.seeding import emergency_contact_seed

            _contact_rng = determinism.default_rng(emergency_contact_seed(person.person_id, str(person.date_of_birth)))
            emergency_rel, emergency_name, emergency_sex, emergency_family, emergency_given = _sample_emergency_contact(
                _rels, person.sex, name.family_name, country, _contact_rng
            )
            emergency_role = _marital.contact_role_code(emergency_rel, emergency_sex)
            person.emergency_contact_relationship = emergency_rel
            person.emergency_contact_name = emergency_name
            person.emergency_contact_sex = emergency_sex
            person.emergency_contact_role = emergency_role
            person.emergency_contact_family_name = emergency_family
            person.emergency_contact_given_name = emergency_given

    if age >= adult_age and emergency_name:
        # Issue #3695: an adult's contact has a phone of their own (a mobile
        # drawn from a person-scoped stream), never the patient's number.
        emergency_phone = _emergency_contact_phone(person, country)

    contact = ContactInfo(
        phone_home=phone_home,
        phone_mobile=phone_mobile,
        phone_primary=phone_mobile if phone_mobile else phone_home,
        emergency_contact_name=emergency_name,
        emergency_contact_phone=emergency_phone,
        emergency_contact_relationship=emergency_rel,
        emergency_contact_sex=emergency_sex,
        emergency_contact_role=emergency_role,
        emergency_contact_family_name=emergency_family,
        emergency_contact_given_name=emergency_given,
    )

    # Preferred language (BCP-47)
    preferred_language = country_profile(country).language_tag

    # Insurance type from YAML age bands
    insurance_type = _sample_insurance(demo, age, rng)
    # JP (AD-54): unify the legacy insurance_type with the identity enrollment category
    # (single source of truth), so CSV/insurance_type and FHIR Coverage stay consistent.
    if person.identity is not None:
        enrollment = person.identity.current_enrollment()
        if enrollment is not None and enrollment.category:
            insurance_type = enrollment.category

    # Race and ethnicity. Issue #1581 — the initial-cohort generator
    # now stores race / ethnicity on PersonRecord so each person has a
    # stable value across activations. When ``person.race`` is non-empty
    # we read it and draw nothing. Test fixtures and backwards-compat callers that construct a
    # PersonRecord by hand keep the pre-#1581 behaviour (person.race
    # is "" → activator samples here).
    race_dist = demo.get("race_distribution") or {}
    if race_dist:
        rk = list(race_dist.keys())
        rp = normalize_probabilities([race_dist[k] for k in rk], fallback="raise")
        if getattr(person, "race", "") and person.race in rk:
            race = person.race
        else:
            race = str(rng.choice(rk, p=rp))
        eth_dist = demo.get("ethnicity_distribution") or {}
        if eth_dist:
            ek = list(eth_dist.keys())
            ep = normalize_probabilities([eth_dist[k] for k in ek], fallback="raise")
            if getattr(person, "ethnicity", "") and person.ethnicity in ek:
                ethnicity = person.ethnicity
            else:
                ethnicity = str(rng.choice(ek, p=ep))
        else:
            ethnicity = ""
    else:
        race = ""
        ethnicity = ""

    return PatientProfile(
        patient_id=person.person_id,
        household_id=person.household_id,
        identity=getattr(person, "identity", None),
        name=name,
        age=age,
        sex=sex,
        date_of_birth=person.date_of_birth,
        blood_type=person.blood_type,
        rh_factor=person.rh_factor,
        height_cm=round(height, 1),
        weight_kg=round(weight, 1),
        bmi=round(bmi, 1),
        address=address,
        contact=contact,
        marital_status=marital_status,
        preferred_language=preferred_language,
        employment_status=_employment_status(age, demo),
        occupation=getattr(person, "occupation", "other"),
        insurance_type=insurance_type,
        health_literacy=round(
            float(rng.normal(HEALTH_LITERACY_MEAN, HEALTH_LITERACY_SD)), HEALTH_LITERACY_ROUND_DIGITS
        ),
        chronic_conditions=conditions + dialysis_status_conditions(conditions, on_dialysis, person),
        maintenance_dialysis=on_dialysis,
        allergies=allergies,
        current_medications=current_meds,
        # Issue #433 C1: immutable snapshot for renal-hold restart logic.
        # Shallow copy — subsequent encounters mutate current_medications but
        # baseline preserves the activation-time chronic regimen.
        baseline_chronic_medications=list(current_meds),
        # Issue #4243: the person's held medications (the same entries).
        held_medications=held_medications,
        mother_patient_id=getattr(person, "mother_person_id", "") or "",
        # Issue #3037: shared with the person, so an onset dated on this
        # profile is the onset of every later profile.
        chronic_onset=person.chronic_onset,
        # Issue #1066: drug_safety skip log collected during home-med
        # derivation is copied into the profile so downstream narrative /
        # audit paths can surface it.
        safety_skip_log=list(_home_med_skip_log),
        smoking_status=person.smoking_status,
        alcohol_use=person.alcohol_use,
        physiological_profile=profile,
        baseline_vitals=vitals,
        race=race,
        ethnicity=ethnicity,
        # META #957 Incr 1: forward the person's temporal-state periods
        # (pregnancy for now) so the FHIR emit adapter can derive the
        # Z37 past-birth problem-list-item Condition from delivered
        # pregnancies via ``state_history("pregnancy")``. Shallow copy —
        # PatientProfile does not mutate periods.
        state_periods=list(getattr(person, "state_periods", []) or []),
        # Cycle 2 H1 (#1735): alias (not shallow-copy) so that
        # subsequent ``advance_one_year`` appends to the shared
        # ``person.longitudinal_history`` list are visible on this
        # cached ``PatientProfile`` too. Prior ``list(...)`` wrapper
        # froze the inpatient-admit snapshot, so inpatient CIFs for
        # mid-sim admits emitted a truncated history that lost every
        # post-admit year's Phase 4a/4b/4c trajectory data.
        longitudinal_history=getattr(person, "longitudinal_history", None) or [],
        # Forward the person's recorded death date (``record_death``:
        # in-hospital or community, Issues #2166 / #2167) so FHIR emit
        # (``_build_patient``) surfaces it as ``Patient.deceasedDateTime``.
        # ``vital_status.sync_profile_death_dates`` re-syncs every profile
        # at the end of the run, so profiles activated before the death
        # carry it too.
        date_of_death=getattr(person, "date_of_death", None),
        death_datetime=getattr(person, "death_datetime", None),
    )


def _log_allergy_skip(drug_name: str, allergies: list, skip_log: list) -> bool:
    """True (and logged on ``skip_log``) when the patient's active
    ``allergies`` rule out the home medication ``drug_name`` (Issue #2924)."""
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    verdict = drug_safety.allergy_skip_verdict(drug_name, allergies)
    if verdict is None:
        return False
    conflict_en, conflict_ja = drug_safety.conflict_display(verdict)
    skip_log.append(
        SafetySkipEntry(
            encounter_id="__home_med_derivation__",
            candidate_drug=drug_name,
            candidate_drug_ja=drug_safety.japanese_display(drug_name) or drug_name,
            active_conflict=conflict_en,
            active_conflict_ja=conflict_ja,
            verdict=verdict,
            substituted_with=None,
            substituted_with_ja=None,
            context_hint="home_med_allergy",
            timestamp="",
        )
    )
    return True


def _home_med_derivation_skip(drug_name: str, drug_ja: str, verdict: SafetyVerdict) -> SafetySkipEntry:
    """The safety-skip entry of a home medication the derivation leaves out
    because of ``verdict`` (Issue #1066; the yielding NSAID of Issue #4258)."""
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    conflict_en, conflict_ja = drug_safety.conflict_display(verdict)
    return SafetySkipEntry(
        encounter_id="__home_med_derivation__",
        candidate_drug=drug_name,
        candidate_drug_ja=drug_safety.japanese_display(drug_name) or drug_ja or drug_name,
        active_conflict=conflict_en,
        active_conflict_ja=conflict_ja,
        verdict=verdict,
        substituted_with=None,
        substituted_with_ja=None,
        context_hint="home_med_derivation",
        timestamp="",
    )


def _required_coverage_fills(
    picks: list[dict],
    medications: list[dict],
    rules: list[dict] | tuple[()],
    *,
    stage: str,
    salt: str,
    patient_age: int | None,
) -> list[dict]:
    """Drug specs to add so each ``required_coverage`` rule of an ICD block
    is met (Issue #3253).

    A rule ``{stage_in, any_of_classes, fill_class}`` applies when the
    condition's ``stage`` is in ``stage_in`` and none of ``picks`` belongs to
    ``any_of_classes``; it then adds one ``fill_class`` member of
    ``medications`` (already country- and stage-filtered by the caller; the
    age band is applied here), chosen by :func:`determinism.sha_weighted_choice`
    with the members' ``probability`` as weights. No RNG stream is advanced.
    """
    from clinosim.modules._shared import is_drug_spec_in_age_band

    fills: list[dict] = []
    for rule in rules:
        if stage not in set(rule.get("stage_in") or ()):
            continue
        wanted = set(rule.get("any_of_classes") or ())
        if any(str(p.get("drug_class") or "") in wanted for p in picks + fills):
            continue
        fill_class = str(rule.get("fill_class") or "")
        pool = [
            m
            for m in medications
            if str(m.get("drug_class") or "") == fill_class
            and float(m.get("probability", 1.0)) > 0.0
            and is_drug_spec_in_age_band(m, patient_age)
        ]
        if not pool:
            continue
        keys = tuple(str(i) for i in range(len(pool)))
        weights = tuple(float(m.get("probability", 1.0)) for m in pool)
        fills.append(pool[int(determinism.sha_weighted_choice(f"{salt}|{fill_class}", keys, weights))])
    return fills


def _prenatal_supplement_drug_ids() -> frozenset[str]:
    """Catalog drug ids of the prenatal supplements (Z34 entry of chronic_medications.yaml)."""
    from clinosim.locale.loader import load_chronic_medications

    spec = load_chronic_medications().get("Z34") or {}
    return frozenset(str(m.get("drug_id")) for m in spec.get("medications", []) if m.get("drug_id"))


def _pregnancy_periods(person: Any) -> list[Any]:
    return [p for p in getattr(person, "state_periods", []) or [] if getattr(p, "state_type", "") == "pregnancy"]


def _is_prenatal_supplement_window_active(person: Any, as_of_year: int | None) -> bool:
    """True iff a pregnancy is open, or ended within the YAML postpartum
    window, at any time in ``as_of_year`` (Issue #3503).

    ``as_of_year=None`` (no activation date) keeps "any pregnancy on record".
    """
    from clinosim.locale.loader import load_perinatal_config

    periods = _pregnancy_periods(person)
    if not periods:
        return False
    if as_of_year is None:
        return True
    days = int(((load_perinatal_config().get("lifecycle") or {}).get("prenatal_supplement_postpartum_days")) or 0)
    year_start, year_end = date(as_of_year, 1, 1), date(as_of_year, 12, 31)
    for p in periods:
        if p.start_date > year_end:
            continue
        if p.end_date is None or p.end_date + timedelta(days=days) >= year_start:
            return True
    return False


def derive_home_medications(
    chronic_conditions: list,
    rng: np.random.Generator | None = None,
    *,
    country: str,
    patient_id: str = "",
    skip_log_out: list | None = None,
    patient_age: int | None = None,
    allergies: list | None = None,
) -> list[HomeMedication]:
    """Derive home medications from chronic conditions via chronic_medications.yaml.

    A candidate is dropped (and logged on ``skip_log_out``) when it conflicts
    with an already-picked drug, a chronic condition or one of the patient's
    active ``allergies`` (Issue #2924) at major / contraindicated severity.
    A pair rule's kept side (``keeps`` in ``contraindications.yaml``) wins
    whichever came first (Issue #4258): an anticoagulant derived after an
    NSAID is added and the NSAID is taken off the list and logged.

    Per-ICD block ``exclusive_classes`` (Issue #432) lists ``drug_class``
    tags whose drugs must be selected via a mutually-exclusive categorical
    draw (at most one drug from the class). Drugs without a ``drug_class``,
    or whose class is not in the exclusive list, follow the original
    independent-Bernoulli path so clinically-valid concurrent regimens
    (e.g. I50 HF triad, I25 DAPT) stay intact.

    Categorical semantics: probabilities within an exclusive class MUST
    sum to <= 1.0. Residual mass (1 - sum) becomes the "no drug from this
    class" branch. Sum > 1.0 is a YAML author error (fail-loud).

    Returns a list of `HomeMedication` (Issue #452 PR 1). Before that PR
    this returned `list[str]`, dropping `route` / `frequency` from the
    YAML at exactly this point — the root of #442 / #445 cascade.
    Structured fields flow through to Layer 2 unchanged.
    """
    from clinosim.locale.loader import load_chronic_medications

    data = load_chronic_medications()

    # Issue #439 P1: per-patient sub-RNG for chronic-medication selection so
    # YAML edits to chronic_medications.yaml do NOT shift unrelated patients'
    # cohorts.
    # Tests may inject an explicit rng; production callers pass patient_id
    # (rng=None) and the helper derives the sub-RNG internally.
    if rng is None:
        from clinosim.seeding import chronic_medication_seed

        if not patient_id:
            raise ValueError(
                "derive_home_medications: either `rng` or `patient_id` must "
                "be provided (patient_id required for stable sub-RNG derivation)."
            )
        rng = determinism.default_rng(chronic_medication_seed(patient_id))

    meds: list[HomeMedication] = []
    seen: set[str] = set()
    display_key: dict[str, str] = {}  # drug_name -> its key in ``seen`` (Issue #4258)
    for condition in chronic_conditions:
        code = condition.code if hasattr(condition, "code") else ""
        if not code:
            continue
        # Try exact match, then base code (e.g., E11.9 → E11, N18.3 → N18)
        spec = data.get(code) or data.get(code.split(".")[0])
        if not spec:
            continue

        exclusive_classes = set(spec.get("exclusive_classes") or ())
        medications = spec.get("medications", [])
        # Issue #1314: locale-exclude filter. Drugs whose
        # ``locale_exclude`` field lists the current country (e.g.
        # Fluoxetine on JP — not PMDA-approved) are removed from the
        # sampler input before the categorical / Bernoulli split. Kept
        # at the caller side (rather than inside
        # ``sample_with_exclusive_classes``) to avoid threading
        # ``country`` through every call site; a locale-exclude gate is
        # a data-availability signal, not a probability-shape choice.
        _country_upper = str(country).strip().upper()
        medications = [
            m for m in medications if _country_upper not in {str(x).upper() for x in (m.get("locale_exclude") or [])}
        ]
        _base_code = code.split(".")[0]

        # Issue #1137 — mental-health cluster axis 6: severity-gated
        # prescribing. A drug entry's ``requires_stage_in`` field
        # (optional) lists the severity bands under which the drug
        # is a candidate; a patient whose staged severity is not in
        # that list skips the drug (its probability mass is
        # redistributed to the "no drug" branch of the sampler via
        # the exclusive-class residual). Drugs WITHOUT
        # ``requires_stage_in`` are available at every severity
        # (backward-compatible — the current F32 / F33 / F41.1
        # SSRI first-line entries remain unconditional).
        #
        # Clinical mapping (STAR*D / APA / VA-DoD): SSRI monotherapy
        # at mild and moderate; augmentation (SNRI, atypical AD)
        # at moderately severe / severe; benzodiazepine at severe
        # F41.1 (short-term).
        _mh_bases = {"F32", "F33", "F41"}
        if _base_code in _mh_bases:
            # The current loop condition is the mental-health chronic
            # itself; its ``.stage`` carries the sampled PHQ-9 /
            # GAD-7 severity band (populated by activator's
            # ``_generate_stage`` per Issue #1137 cluster axis 4).
            _patient_severity = getattr(condition, "stage", "") or ""
            medications = [
                m
                for m in medications
                if not m.get("requires_stage_in") or _patient_severity in set(m.get("requires_stage_in") or ())
            ]

        # Issue #1329: active-regimen mutex. A patient sampled into an
        # active IV chemo regimen (`chemo_regimens.yaml::by_cancer`)
        # must not simultaneously receive an oral home med whose
        # ``drug_class`` overlaps the regimen's
        # ``contains_drug_classes`` (double 5-FU exposure = severe
        # mucositis / cardiotoxicity). For C-chapter cancer codes,
        # query the shared ``sample_active_chemo_regimen`` helper on a
        # per-code sub-RNG (``chemotherapy_regimen_seed``) — the same
        # seed ``_chemo_cycle_events`` consumes — and zero the
        # ``probability`` of any conflicting med in a shallow copy of
        # its spec dict. RNG-preserving: setting ``probability=0``
        # keeps ``sample_with_exclusive_classes`` consuming exactly
        # the same number of draws (Bernoulli path calls
        # ``rng.random()`` regardless of the value; exclusive-class
        # path still draws ``rng.choice`` once per class, with the
        # zeroed weight collapsing into the residual mass). Only the
        # affected patient's Capecitabine emit outcome flips; RNG
        # cursor for downstream chronic-med draws stays put.
        if _base_code.startswith("C") and _base_code[1:].isdigit() and patient_id:
            from clinosim.locale.loader import load_chemo_regimens
            from clinosim.modules.population.engine import sample_active_chemo_regimen
            from clinosim.seeding import chemotherapy_regimen_seed

            _chemo_data = load_chemo_regimens()
            _chemo_regimens = _chemo_data.get("regimens") or {}
            _by_cancer = _chemo_data.get("by_cancer") or {}
            _chemo_rng = determinism.default_rng(chemotherapy_regimen_seed(patient_id, _base_code))
            _picked = sample_active_chemo_regimen(_chemo_rng, _chemo_regimens, _by_cancer, _base_code)
            if _picked is not None:
                _, _regimen = _picked
                _conflict_classes = {str(x) for x in (_regimen.get("contains_drug_classes") or [])}
                if _conflict_classes:
                    # Catalog classes of the medication (with ancestors), Issue #2388.
                    medications = [
                        (
                            {**m, "probability": 0.0}
                            if _conflict_classes & set(drug_classes(str(m.get("drug_id") or m.get("drug") or "")))
                            or str(m.get("drug_class") or "") in _conflict_classes
                            else m
                        )
                        for m in medications
                    ]

        # Single-mechanism selection: exclusive_classes categorical + non-exclusive
        # independent Bernoulli. Shared with `build_discharge_rx` — see
        # `sample_with_exclusive_classes` in clinosim.modules._shared.
        from clinosim.modules._shared import sample_with_exclusive_classes

        _picks = sample_with_exclusive_classes(
            medications,
            exclusive_classes,
            rng,
            independent_mode="bernoulli",
            context=f"chronic_medications ICD {code}",
            patient_age=patient_age,
        )
        # Issue #3253: a stage that the guidelines treat with a drug gets one
        # when the draws above left it without (SHA-salted, no draw).
        _picks += _required_coverage_fills(
            _picks,
            medications,
            spec.get("required_coverage") or (),
            stage=str(getattr(condition, "stage", "") or ""),
            salt=f"chronic-med-coverage|{patient_id}|{code}",
            patient_age=patient_age,
        )
        for picked in _picks:
            # Issue #1804 Phase 2.a: prefer the catalog's resolve_drug when
            # the yaml entry carries drug_id; fall back to the legacy
            # drug / drug_ja fields for entries not yet migrated
            # (Rivaroxaban dose-embedded, Tegafur-Gimeracil-Oteracil combo).
            # The catalog is the display SoT once a drug_id is set;
            # legacy entries render from their inline yaml strings.
            drug_id = picked.get("drug_id") or ""
            if drug_id:
                from clinosim.codes.drugs import resolve_drug

                _rec = resolve_drug(drug_id)
                drug_en = _rec.names.get("en", "") or ""
                drug_ja = _rec.names.get("ja", "") or ""
            else:
                from clinosim.codes.drugs import drug_display

                drug_en = picked.get("drug", "")
                drug_ja = drug_display(drug_en, "ja") or drug_en
            # CIF stores English drug names (AD-30). JP display picks up drug_ja
            # at output time. Selection key uses the string that reaches the
            # display side so JP and US dedup identically.
            name_for_display = localized({"ja": drug_ja, "en": drug_en}, lang_for(country))
            if not name_for_display or name_for_display in seen:
                continue

            # Issue #1066: drug_safety CPOE-style gate for chronic co-prescriptions.
            # The activator is the point where warfarin+aspirin (both chronic)
            # pairs form — check each candidate against already-accepted home
            # meds and skip on major/contraindicated severity. Substitution
            # for chronic meds is out of scope for MVP; a skipped chronic
            # candidate is simply dropped (Warfarin already covers the AF
            # anticoagulation indication, so the Aspirin skip does not leave
            # a therapy gap).
            from clinosim.modules import drug_safety
            from clinosim.modules.drug_safety.verdict import SEVERITY_RANK

            candidate_drug = drug_en if drug_en else name_for_display
            active_drug_names = [m.drug_name for m in meds if m.drug_name]
            # Issue #4258: a pair rule's kept side (``keeps``, Issue #4249) is not
            # checked against an accepted drug of the rule's other side; that drug
            # leaves once the candidate is accepted (below), so an anticoagulant
            # stays and the NSAID goes whichever was derived first. Decided after
            # the draws of this ICD block, which do not read ``meds``: no draw is
            # added or removed.
            yielding = drug_safety.drugs_yielding_to(candidate_drug, active_drug_names)
            yielding_names = {name for name, _ in yielding}
            drug_verdicts = drug_safety.check_candidate_against_active(
                candidate_drug, [n for n in active_drug_names if n not in yielding_names]
            )
            # Issue #1392 Cluster A: also gate on drug-vs-active-disease
            # (NSAID vs HF / cirrhosis / CKD stage 4-5). The patient's
            # chronic-condition list is the full carrier set at this point
            # in activation. Codes are stored as their base form (I50, K74,
            # N18) with any stage in ``ChronicCondition.stage`` ("CKD G4");
            # stage-contingent rules match on the stage (Issue #2282).
            # Issue #1769: pass (code, stage) tuples so a stage-contingent
            # rule (Metformin + CKD G3b-G5) can distinguish the N18
            # severity bands. Bare-string code is retained for conditions
            # without a staged ``.stage`` attribute (fail-closed on
            # ``stage_in`` rules, no behavior change for others).
            active_condition_entries = drug_safety.condition_entries(chronic_conditions)
            disease_verdicts = drug_safety.check_candidate_against_disease_state(
                candidate_drug, active_condition_entries
            )
            # Issue #2924: and against the patient's recorded allergies.
            allergy_verdicts = drug_safety.check_candidate_against_allergies(
                candidate_drug, drug_safety.allergy_entries(allergies or [])
            )
            verdicts = list(drug_verdicts) + list(disease_verdicts) + allergy_verdicts
            worst = max(
                (v for v in verdicts if not v.is_allowed),
                key=lambda v: SEVERITY_RANK[v.severity],
                default=None,
            )
            if worst is not None and worst.default_action == "skip":
                if skip_log_out is not None:
                    skip_log_out.append(_home_med_derivation_skip(candidate_drug, drug_ja, worst))
                continue  # drop the contraindicated chronic candidate

            for name, _ in yielding:
                # Issue #4258: logged as it is when the NSAID comes second (its
                # verdict against the kept drug), so both orders give one log.
                left = next(m for m in meds if m.drug_name == name)
                meds.remove(left)
                seen.discard(display_key.pop(name, name))
                count("chronic.home_med.yields_to_kept_side")
                if skip_log_out is not None:
                    [verdict] = drug_safety.check_candidate_against_active(name, [candidate_drug])
                    skip_log_out.append(_home_med_derivation_skip(name, left.drug_name_ja, verdict))

            seen.add(name_for_display)
            display_key[candidate_drug] = name_for_display
            meds.append(
                HomeMedication(
                    drug_name=candidate_drug,
                    drug_name_ja=drug_ja,
                    route=str(picked.get("route", "") or ""),
                    dose=str(picked.get("dose", "") or ""),
                    frequency=str(picked.get("frequency", "") or ""),
                )
            )
    return meds
