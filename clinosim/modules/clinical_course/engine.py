"""Clinical course engine — YAML-driven archetype selection and state trajectory.

Reads course_archetypes from disease protocol YAML. Falls back to built-in
defaults if YAML doesn't define them. Supports complication evaluation.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import normalize_probabilities
from clinosim.modules.clinical_course._archetype_modifiers import (
    AGE_SPEED_FACTOR_BANDS,
    AGE_SPEED_FACTORS,
    AGED_DETERIORATION_AMPLIFIER_BASE,
    IMMUNE_REACTIVITY_SCALE,
    MILD_GRADUAL_DETERIORATION_MULT,
    MILD_SMOOTH_RECOVERY_MULT,
    MILD_SUDDEN_DETERIORATION_MULT,
    SEVERE_GRADUAL_DETERIORATION_MULT,
    SEVERE_SMOOTH_RECOVERY_MULT,
    SEVERE_SUDDEN_DETERIORATION_MULT,
    TRAJECTORY_NOISE_FLOOR,
    TRAJECTORY_NOISE_PROP_SCALE,
)
from clinosim.modules.clinical_course._clinical_course_thresholds import (
    ANEMIA_RECOVERY_ACCEL_MIN_DAY,
    ANEMIA_RECOVERY_ACCEL_RATE,
    ANEMIA_RECOVERY_BASE_RATE,
    ANEMIA_RECOVERY_STEADY_MIN_DAY,
    ANEMIA_RECOVERY_STEADY_RATE,
    ARCHETYPE_PROBABILITY_DEFAULT,
    ARCHETYPE_WEIGHT_FLOOR,
    BUMP_DAY_PROBABILITY,
    BUMP_DAY_STD,
    COMPLICATION_ONSET_RANGE_DEFAULT,
    COMPLICATION_PROBABILITY_GIVEN_PARENT_DEFAULT,
    COMPLICATION_PROBABILITY_PER_DAY_DEFAULT,
    COMPLICATION_RISK_MULTIPLIER_DEFAULT,
    DIAGNOSIS_CONFIDENCE_THRESHOLD_BASE,
    DIAGNOSIS_CONFIDENCE_THRESHOLD_DIFFICULTY_SCALE,
    DIAGNOSIS_CORRECT_HIGH_CONF_BASE,
    DIAGNOSIS_CORRECT_HIGH_CONF_SCALE,
    DIAGNOSIS_CORRECT_LOW_CONF_BASE,
    DIAGNOSIS_CORRECT_LOW_CONF_SCALE,
    DIAGNOSIS_DIFFICULTY_DEFAULT,
    DIAGNOSIS_EMPIRIC_BASE,
    DIAGNOSIS_EMPIRIC_DIFFICULTY_SCALE,
    DIAGNOSIS_EMPIRIC_FLOOR,
    DIAGNOSIS_FULL_EFFECTIVE_THRESHOLD,
    DIAGNOSIS_WRONG_BASE,
    DIAGNOSIS_WRONG_DIFFICULTY_SCALE,
    DIAGNOSIS_WRONG_FLOOR,
    MAX_DIAGNOSIS_EFFECTIVENESS,
    NATURAL_RECOVERY_BASE_RATE,
    NATURAL_RECOVERY_LATE_DECAY_FACTOR,
    NATURAL_RECOVERY_LATE_MIN_DAY,
    NATURAL_RECOVERY_MID_DECAY_FACTOR,
    NATURAL_RECOVERY_MID_MIN_DAY,
    NATURAL_RECOVERY_SEVERITY_MILD,
    NATURAL_RECOVERY_SEVERITY_MODERATE,
    NATURAL_RECOVERY_SEVERITY_MULT_FALLBACK,
    NATURAL_RECOVERY_SEVERITY_SEVERE,
    SYMPTOM_AXIS_DAILY_RECOVERY,
    SYMPTOM_AXIS_SPONTANEOUS_SHARE,
    VOLUME_RECOVERY_RATE_PER_UNIT_SEVERITY,
)
from clinosim.modules.clinical_course.complication_risk_conditions import (
    ComplicationContext,
    RiskFactorFacts,
    build_risk_factor_registry,
)
from clinosim.modules.clinical_course.modifier_conditions import ARCHETYPE_MODIFIER_PREDICATES, ArchetypeFacts
from clinosim.modules.clinical_course.predicates import PLANNED, PredicateRegistry, retired_name_hint
from clinosim.modules.clinical_course.stay_risk_conditions import STAY_RISK_KINDS
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids
from clinosim.modules.physiology.engine import canonical_state_vars
from clinosim.types.clinical import StateChangeDirective
from clinosim.types.patient import PatientPhysiologicalProfile

# Trajectory-able state vars are the delta-driven canonical set minus
# ``respiratory_fraction``, which is a one-shot routing axis
# (metabolic/mixed/respiratory) set at disease onset — not day-evolving.
# Iteration order is LOAD-BEARING for determinism (AD-16): ``get_state_changes``
# consumes ``rng`` inside the loop, so shuffling the order shifts RNG draws.
# The tuple pins the pre-FP-DELTA-VALIDATE order; the trailing
# invariant check keeps it equal to ``canonical_state_vars() - {respiratory_fraction}``
# so a physiology-model addition surfaces here as a fail-loud drift instead of a
# silent trajectory-drop.
TRAJECTORY_STATE_VARS: tuple[str, ...] = (
    "inflammation_level",
    "volume_status",
    "renal_function",
    "perfusion_status",
    "cardiac_function",
    "hepatic_function",
    "anemia_level",
    "coagulation_status",
    "ph_status",
    "glucose_status",
    "sodium_status",
    "anion_gap_status",
    "sympathetic_activation",
    "pain_level",
    "oxygenation_impairment",
    "consciousness_impairment",
    # Appended (Issue #2154): no trajectory lists it yet, so no RNG draw moves.
    "respiratory_depression",
    # Appended (Issue #4783): absent keys draw no RNG.
    "potassium_status",
)
assert frozenset(TRAJECTORY_STATE_VARS) == canonical_state_vars() - {"respiratory_fraction"}, (
    "TRAJECTORY_STATE_VARS drifted from canonical_state_vars — extend the tuple "
    "with any new physiology axis (except respiratory_fraction) to preserve "
    "the fail-loud validator gate."
)


def validate_course_archetypes(
    disease_id: str,
    course_archetypes: dict,
) -> None:
    """Fail-loud gate for ``course_archetypes[].trajectory[]`` state-var keys.

    Sibling of :func:`clinosim.modules.physiology.engine.validate_initial_state_impact`
    — trajectory keys not in :data:`TRAJECTORY_STATE_VARS` are silently
    ignored by :func:`get_state_changes` (see the for-loop iteration on the
    hardcoded whitelist that was previously in that function). FP-DELTA-VALIDATE
    sibling sweep, .
    """
    if not course_archetypes:
        return
    offenders: list[tuple[str, str]] = []
    for arch_name, arch in (course_archetypes or {}).items():
        if not isinstance(arch, dict):
            continue
        traj = arch.get("trajectory") or {}
        if not isinstance(traj, dict):
            continue
        for var in traj:
            if var not in TRAJECTORY_STATE_VARS:
                offenders.append((arch_name, var))
    if offenders:
        details = ", ".join(f"{a!r}: {v!r}" for a, v in offenders)
        raise ValueError(
            f"disease {disease_id!r} course_archetypes[].trajectory declares "
            f"trajectories on non-trajectory-able state var(s) [{details}] — "
            f"these would silently no-op in get_state_changes. Trajectory-able "
            f"vars: {sorted(TRAJECTORY_STATE_VARS)}. Either fix the YAML key "
            f"(typo) or expand the physiological model"
        )


# --- archetype_modifiers condition evaluation (FP-YAML-2b, Issue #4489) ---
# The vocabulary is ``modifier_conditions.ARCHETYPE_MODIFIER_PREDICATES``.


def _evaluate_archetype_condition(
    condition: str, profile: Any, patient: Any, admission_date: date | None = None
) -> bool:
    """True iff an archetype_modifier condition is active.

    A lookup in ``ARCHETYPE_MODIFIER_PREDICATES``: the expression form
    (``<var> <op> <number>``) reads age (patient), immune_reactivity /
    treatment_sensitivity (profile) or the number of the person's earlier stays of a
    disease; a named condition is the patient-level vocabulary shared with the severity
    modifiers, a home medication, or a history name (the problem list and the person's
    stays discharged on or before ``admission_date``). An unknown name is False.
    """
    predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(condition or "")
    return predicate is not None and bool(predicate.evaluate(ArchetypeFacts(profile, patient, admission_date)))


def _apply_archetype_modifiers(
    probs: dict[str, float],
    modifiers: list[dict[str, Any]],
    profile: Any,
    patient: Any,
    prevalence: Mapping[str, float] | None = None,
    admission_date: date | None = None,
) -> dict[str, float]:
    """Add each active modifier's effect deltas to the archetype probabilities.

    A modifier whose condition has an entry in ``prevalence`` (the share of the disease's patients it
    holds for, ``modifier_conditions.archetype_modifier_prevalence``; Issue #4554) is centred: ``share *
    delta`` is subtracted for every patient and ``delta`` added for the patients it holds for, so the
    archetype mix of the disease is the authored one.

    Effect keys are validated at load to be archetypes the disease defines, so a delta
    to a non-existent archetype (silent phantom) cannot occur; guard with ``in probs``.
    """
    for mod in modifiers or []:
        predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(mod.get("condition", "") or "")
        if predicate is None:
            continue
        holds = bool(predicate.evaluate(ArchetypeFacts(profile, patient, admission_date)))
        count(f"archetype.modifier.{predicate.kind}")
        count(f"archetype.modifier.{predicate.kind}.holds", when=holds)
        share = (prevalence or {}).get(mod.get("condition", "") or "", 0.0)
        for arch, delta in (mod.get("effect") or {}).items():
            if arch in probs:
                probs[arch] = probs[arch] + float(delta) * ((1.0 if holds else 0.0) - share)
    return probs


def validate_archetype_modifiers(
    disease_id: str, modifiers: list[dict[str, Any]], archetype_names: set[str], *, source: str = ""
) -> None:
    """Fail-loud validation of an archetype_modifiers block at load time.

    Catches: an effect targeting an archetype the disease doesn't define (silent
    phantom), a typo'd condition (not a name of ``ARCHETYPE_MODIFIER_PREDICATES``,
    including a comparison on a variable outside ``ARCHETYPE_EXPRESSION_VARS``),
    and a non-numeric delta. An unknown condition names the file (``source``,
    default the disease's reference YAML) and the key path
    ``archetype_modifiers[i].condition``.
    """
    for i, mod in enumerate(modifiers or []):
        cond = mod.get("condition", "")
        if ARCHETYPE_MODIFIER_PREDICATES.resolve(cond) is None:
            where = source or disease_yaml_path(disease_id).name
            raise ValueError(
                f"{where}: archetype_modifiers[{i}].condition: unknown archetype_modifier condition {cond!r}"
                f"{retired_name_hint(cond)} (register it in clinical_course/modifier_conditions.py; "
                f"the vocabulary holds only what the record "
                f"decides at admission, not a sub-type or a decision made after the archetype is chosen)"
            )
        for arch, delta in (mod.get("effect") or {}).items():
            if arch not in archetype_names:
                raise ValueError(
                    f"{disease_id}: archetype_modifier effect targets {arch!r} not in "
                    f"the disease's archetypes {sorted(archetype_names)}"
                )
            if not isinstance(delta, (int, float)):
                raise ValueError(f"{disease_id}: non-numeric archetype_modifier delta for {arch!r}")


# ============================================================
# Built-in fallback archetypes (used when YAML doesn't define trajectories)
# ============================================================
# Authoritative yaml:
# `clinosim/modules/clinical_course/reference_data/fallback_archetypes.yaml`
# (hardcoded-review Phase A11). The yaml carries both the per-archetype
# day-keyed trajectory tables and the probability priors; the module-
# level aliases below preserve the Python names so every call site —
# including `clinosim/modules/disease/protocol.py` which imports
# `FALLBACK_PROBABILITIES` from this module — stays unchanged.


class _Archetype(BaseModel):
    model_config = ConfigDict(extra="forbid")

    probability: float = Field(ge=0, le=1)
    trajectory: dict[str, dict[int, float]] = Field(min_length=1)

    @field_validator("trajectory")
    @classmethod
    def _state_variables(cls, trajectory: dict[str, dict[int, float]]) -> dict[str, dict[int, float]]:
        from dataclasses import fields

        from clinosim.types.clinical import PhysiologicalState

        known = {f.name for f in fields(PhysiologicalState)}
        unknown = sorted(set(trajectory) - known)
        if unknown:
            raise ValueError(f"fallback_archetypes.yaml: unknown state variables {unknown}")
        if any(day < 0 for points in trajectory.values() for day in points):
            raise ValueError("fallback_archetypes.yaml: trajectory days must be non-negative")
        return trajectory


class _FallbackArchetypes(BaseModel):
    """Shape of fallback_archetypes.yaml (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    archetypes: dict[str, _Archetype] = Field(min_length=1)

    @field_validator("archetypes")
    @classmethod
    def _probabilities_sum_to_one(cls, archetypes: dict[str, _Archetype]) -> dict[str, _Archetype]:
        total = sum(a.probability for a in archetypes.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"fallback_archetypes.yaml: probabilities sum to {total}, not 1")
        return archetypes


@cache
def _load_fallback_archetypes() -> dict[str, Any]:
    path = Path(__file__).resolve().parent / "reference_data" / "fallback_archetypes.yaml"
    data = load_data_yaml(path) or {}
    _FallbackArchetypes.model_validate(data)
    return data


def _fallback_trajectories_from_yaml() -> dict[str, dict[str, dict[int, float]]]:
    archetypes = _load_fallback_archetypes().get("archetypes", {}) or {}
    out: dict[str, dict[str, dict[int, float]]] = {}
    for name, row in archetypes.items():
        if not isinstance(row, dict):
            continue
        trajectories = row.get("trajectory", {}) or {}
        per_var: dict[str, dict[int, float]] = {}
        for state_var, points in trajectories.items():
            if not isinstance(points, dict):
                continue
            per_var[str(state_var)] = {int(day): float(delta) for day, delta in points.items()}
        out[str(name)] = per_var
    return out


def _fallback_probabilities_from_yaml() -> dict[str, float]:
    archetypes = _load_fallback_archetypes().get("archetypes", {}) or {}
    return {
        str(name): float(row["probability"])
        for name, row in archetypes.items()
        if isinstance(row, dict) and "probability" in row
    }


_FALLBACK_TRAJECTORIES: dict[str, dict[str, dict[int, float]]] = _fallback_trajectories_from_yaml()
FALLBACK_PROBABILITIES: dict[str, float] = _fallback_probabilities_from_yaml()


def _apply_severity_multiplier(probs: dict[str, float], archetype: str, multiplier: float) -> None:
    """Multiply an archetype's probability by ``multiplier`` in place.

    When ``probs`` lacks ``archetype`` (the YAML-driven curator may
    supply only a subset), the baseline is sourced from
    :data:`FALLBACK_PROBABILITIES` so the six severity branches share
    a single source of truth for the pre-multiplier baseline instead
    of re-typing 0.05 / 0.02 / 0.55 inline.
    """
    probs[archetype] = probs.get(archetype, FALLBACK_PROBABILITIES[archetype]) * multiplier


def sample_archetype(
    severity: str,
    profile: PatientPhysiologicalProfile,
    rng: np.random.Generator,
    protocol_archetypes: dict[str, Any] | None = None,
    protocol_modifiers: list[dict[str, Any]] | None = None,
    patient: Any = None,
    modifier_prevalence: Mapping[str, float] | None = None,
    admission_date: date | None = None,
) -> str:
    """Select a clinical course archetype.

    Args:
        protocol_archetypes: course_archetypes section from disease YAML.
            If None, uses built-in fallback probabilities.
        protocol_modifiers: archetype_modifiers section from disease YAML — per-disease
            patient-risk-factor adjustments to the archetype probabilities (FP-YAML-2b).
        patient: patient object (age + chronic_conditions) for modifier evaluation.
        modifier_prevalence: share of the disease's patients each patient-decided modifier condition
            holds for (``modifier_conditions.archetype_modifier_prevalence``); the modifier is centred on it.
        admission_date: the day of the admission; the history names read the person's stays discharged on or
            before it (Issue #4641).
    """
    # Get probabilities from YAML or fallback
    if protocol_archetypes:
        probs = {name: a.get("probability", ARCHETYPE_PROBABILITY_DEFAULT) for name, a in protocol_archetypes.items()}
    else:
        probs = dict(FALLBACK_PROBABILITIES)

    # Severity modifiers — source the per-archetype fallback baseline
    # from ``FALLBACK_PROBABILITIES`` (single source of truth) instead
    # of re-typing 0.05 / 0.02 / 0.55 inline; the values must stay
    # equal by construction but hardcoding them a second time invited
    # silent drift if the fallback dict was ever re-tuned.
    if severity == "severe":
        _apply_severity_multiplier(probs, "gradual_deterioration", SEVERE_GRADUAL_DETERIORATION_MULT)
        _apply_severity_multiplier(probs, "sudden_deterioration", SEVERE_SUDDEN_DETERIORATION_MULT)
        _apply_severity_multiplier(probs, "smooth_recovery", SEVERE_SMOOTH_RECOVERY_MULT)
    elif severity == "mild":
        _apply_severity_multiplier(probs, "smooth_recovery", MILD_SMOOTH_RECOVERY_MULT)
        _apply_severity_multiplier(probs, "gradual_deterioration", MILD_GRADUAL_DETERIORATION_MULT)
        _apply_severity_multiplier(probs, "sudden_deterioration", MILD_SUDDEN_DETERIORATION_MULT)

    # Patient risk-factor modifiers from the disease YAML (FP-YAML-2b), replacing the
    # former hardcoded immune_reactivity / treatment_sensitivity heuristics with the
    # authored, per-disease archetype_modifiers block.
    if protocol_modifiers:
        probs = _apply_archetype_modifiers(
            probs, protocol_modifiers, profile, patient, modifier_prevalence, admission_date
        )

    # Normalize
    names = list(probs.keys())
    weights = normalize_probabilities([max(ARCHETYPE_WEIGHT_FLOOR, probs[n]) for n in names], fallback="raise")

    return str(rng.choice(names, p=weights))


def get_daily_directive(
    archetype_name: str,
    day: int,
    profile: PatientPhysiologicalProfile,
    protocol_archetypes: dict[str, Any] | None = None,
    age: int = 70,
    rng: Any | None = None,
    time_scale: float = 1.0,
) -> StateChangeDirective:
    """Get the StateChangeDirective for a given day and archetype.

    ``time_scale`` (``course_time_scale``, Issue #3931) runs the authored course that many times faster:
    one day takes the authored changes of the next ``time_scale`` authored days (``_authored_change``), so
    the total change is kept in a shorter course. 1.0 is the authored speed.

    Individual variation is applied through:
    1. Amplitude: immune_reactivity modulates inflammation swings
    2. Speed: age and treatment_sensitivity affect recovery/deterioration speed
    3. Timing: effective_day is shifted by age-based time stretch
    4. Noise: small random daily fluctuation (biological variation)
    """
    # Get trajectory from YAML or fallback
    if protocol_archetypes and archetype_name in protocol_archetypes:
        yaml_arch = protocol_archetypes[archetype_name]
        trajectory_data = yaml_arch.get("trajectory", {})
    else:
        yaml_arch = {}
        trajectory_data = _FALLBACK_TRAJECTORIES.get(archetype_name, {})

    # --- Speed modulation: age-based time stretch ---
    # Elderly patients progress more slowly (both recovery and deterioration);
    # young patients recover faster. Ladder details + citations live in
    # ``_archetype_modifiers.AGE_SPEED_FACTOR_BANDS`` /
    # ``AGE_SPEED_FACTORS``.
    speed_factor = AGE_SPEED_FACTORS[-1]  # default = oldest-band factor
    for i, upper in enumerate(AGE_SPEED_FACTOR_BANDS):
        if age < upper:
            speed_factor = AGE_SPEED_FACTORS[i]
            break

    # Treatment sensitivity also affects speed of recovery (but not deterioration)
    recovery_speed = speed_factor * profile.treatment_sensitivity

    # --- Timing: stretch the effective day ---
    # A faster patient at "day 5" is clinically equivalent to a slower patient at "day 7"
    effective_day = day * speed_factor

    changes: dict[str, float] = {}
    # Trajectory-able state axes derived from canonical_state_vars (single
    # source of truth in physiology.engine). Author-time validator
    # validate_course_archetypes rejects YAML trajectory keys outside this
    # set at load time so a typo can never silently drop again
    # (FP-DELTA-VALIDATE).
    for var_name in TRAJECTORY_STATE_VARS:
        if var_name in trajectory_data:
            traj = trajectory_data[var_name]
            int_traj = {int(k): v for k, v in traj.items()}
            delta = _authored_change(int_traj, effective_day * time_scale, time_scale)

            # --- Amplitude modulation ---
            # Immune reactivity: high → bigger inflammation swings (both up and down)
            if var_name == "inflammation_level":
                delta *= profile.immune_reactivity / IMMUNE_REACTIVITY_SCALE
                # Issue #3838: a deteriorating course turns once the escalated treatment has acted.
                delta = _apply_treatment_response(
                    delta, archetype_name, yaml_arch, int_traj, day * time_scale, time_scale
                )

            # Recovery deltas (positive for renal/perfusion) scale with treatment sensitivity
            if delta > 0 and var_name in ("renal_function", "perfusion_status"):
                delta *= recovery_speed

            # Deterioration deltas: elderly deteriorate faster
            if delta < 0 and var_name in ("renal_function", "perfusion_status"):
                delta *= AGED_DETERIORATION_AMPLIFIER_BASE - speed_factor

            # --- Daily noise (biological variation) ---
            # Two components:
            # 1. Proportional noise (larger swings when changing fast)
            # 2. Random daily perturbation (e.g., activity, meals, stress)
            #    This creates non-monotonic trajectories (CRP may bump up on Day 4)
            if rng is not None:
                prop_noise = float(rng.normal(0, abs(delta) * TRAJECTORY_NOISE_PROP_SCALE + TRAJECTORY_NOISE_FLOOR))
                # Occasional larger perturbation (~10% chance of a "bump day")
                if rng.random() < BUMP_DAY_PROBABILITY:
                    bump = float(rng.normal(0, BUMP_DAY_STD))
                    if var_name == "inflammation_level":
                        bump = abs(bump)  # inflammation bumps upward
                    prop_noise += bump
                delta += prop_noise

            changes[var_name] = delta

    return StateChangeDirective(
        source="disease_progression",
        changes=changes,
        reason=f"{archetype_name}_day{day}_age{age}",
    )


def evaluate_complications(
    day: int,
    state: Any,
    patient: Any,
    complications: list[dict[str, Any]],
    active_complications: set[str],
    rng: np.random.Generator,
    severity: str = "moderate",
    context: ComplicationContext | None = None,
    expected_multiplier: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate whether any complications trigger on this day.

    Returns list of triggered complications with their state_impact and actions.

    ``expected_multiplier`` (complication name -> factor, ``stay_risk_conditions.expected_risk_multiplier``)
    is the mean over the cohort's draws of the product of the multipliers of the stay-evaluated risk
    factors (Issue #4555); the draw probability is divided by it so the cohort rate of the complication
    stays the authored ``probability_per_day`` while a stay with the factor draws above it. The draw
    count is unchanged.
    """
    triggered = []

    for comp in complications:
        name = comp.get("name", "")
        if name in active_complications:
            continue  # already active

        # Check onset window
        onset_range = comp.get("onset_day_range", COMPLICATION_ONSET_RANGE_DEFAULT)
        if not (onset_range[0] <= day <= onset_range[1]):
            continue

        # Check if this is a cascade complication (requires parent)
        parent = comp.get("parent_complication")
        if parent and parent not in active_complications:
            continue

        # Calculate probability
        if parent:
            prob = comp.get("probability_given_parent", COMPLICATION_PROBABILITY_GIVEN_PARENT_DEFAULT)
        else:
            prob = comp.get("probability_per_day", COMPLICATION_PROBABILITY_PER_DAY_DEFAULT)

        # Apply risk factors
        stay_decided = False
        for rf in comp.get("risk_factors", []):
            condition = rf.get("condition", "")
            mult = rf.get("multiplier", COMPLICATION_RISK_MULTIPLIER_DEFAULT)
            if _evaluate_risk_condition(condition, state, patient, day, severity, context):
                prob *= mult
            predicate = RISK_FACTOR_PREDICATES.resolve(condition)
            stay_decided = stay_decided or (predicate is not None and predicate.kind in STAY_RISK_KINDS)
        if expected_multiplier and stay_decided:
            prob /= expected_multiplier.get(name, 1.0)

        if rng.random() < prob:
            active_complications.add(name)
            triggered.append(comp)

    return triggered


RISK_FACTOR_PREDICATES: PredicateRegistry[RiskFactorFacts] = build_risk_factor_registry(canonical_state_vars())
"""Every complication risk-factor name, in resolution order (Issue #4488)."""


def is_supported_risk_condition(condition: str) -> bool:
    """True iff ``condition`` is a risk-factor name that evaluates (not unknown, not ``planned``)
    (Issues #2093, #4488)."""
    predicate = RISK_FACTOR_PREDICATES.resolve(condition)
    return predicate is not None and predicate.kind != PLANNED


def validate_complication_risk_factors(
    disease_id: str, complications: list[dict[str, Any]], *, source: str = ""
) -> None:
    """Fail loud on a complication risk-factor condition that is not in the vocabulary
    (Issues #2093, #4488): a typo used to disable the factor silently. The error names
    the file (``source``, default the disease's reference YAML) and the key path of
    every unknown name; ``planned`` names are accepted."""
    problems: list[str] = []
    for i, comp in enumerate(complications or []):
        for j, rf in enumerate(comp.get("risk_factors") or []):
            cond = str(rf.get("condition", ""))
            if RISK_FACTOR_PREDICATES.resolve(cond) is None:
                problems.append(
                    f"complications[{i}].risk_factors[{j}].condition: unknown risk factor {cond!r} "
                    f"of complication {comp.get('name')!r}{retired_name_hint(cond)}"
                )
    if problems:
        where = source or disease_yaml_path(disease_id).name
        raise ValueError(
            f"{where}: " + "; ".join(problems) + " (register the name in complication_risk_conditions.py, "
            "as planned when it cannot be evaluated yet)"
        )


def planned_risk_factor_report() -> dict[str, int]:
    """How many risk-factor entries of the shipped disease YAMLs name each ``planned``
    condition: the always-False complication risk factors (checkpoint metric of the
    modular-structure design, section 9.5)."""
    uses: Counter[str] = Counter()
    for disease_id in known_disease_ids():
        for comp in (load_data_yaml(disease_yaml_path(disease_id)) or {}).get("complications") or []:
            for rf in comp.get("risk_factors") or []:
                predicate = RISK_FACTOR_PREDICATES.resolve(str(rf.get("condition", "")))
                if predicate is not None and predicate.kind == PLANNED:
                    uses[predicate.name] += 1
    return dict(sorted(uses.items()))


def _evaluate_risk_condition(
    condition: str,
    state: Any,
    patient: Any,
    day: int,
    severity: str,
    context: ComplicationContext | None = None,
) -> bool:
    """Evaluate a complication risk-factor condition against the day's state and the patient.

    A lookup in ``RISK_FACTOR_PREDICATES`` (``complication_risk_conditions``,
    Issues #2093, #4488). ``planned`` and unknown names, and a predicate that
    cannot read what it needs, evaluate False. Fired counters
    ``complication.risk_factor.<kind>`` (evaluated) and ``.<kind>.holds`` (True).
    """
    try:
        predicate = RISK_FACTOR_PREDICATES.resolve(condition)
        if predicate is None:
            return False
        holds = bool(predicate.evaluate(RiskFactorFacts(state, patient, day, severity, context)))
    except (ValueError, AttributeError):
        return False
    count(f"complication.risk_factor.{predicate.kind}")
    count(f"complication.risk_factor.{predicate.kind}.holds", when=holds)
    return holds


class TreatmentResponseRules(BaseModel):
    """Schema of ``reference_data/treatment_response.yaml`` (Issue #3838)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    response_delay_days: int = Field(ge=1)
    resolution_inflammation_delta: float = Field(lt=0)
    archetypes: tuple[str, ...] = Field(min_length=1)


@cache
def load_treatment_response_rules() -> TreatmentResponseRules:
    """The validated treatment-response rules."""
    path = Path(__file__).resolve().parent / "reference_data" / "treatment_response.yaml"
    return TreatmentResponseRules.model_validate(load_data_yaml(path))


class CourseTimeScaleRules(BaseModel):
    """Schema of ``reference_data/course_time_scale.yaml`` (Issue #3931)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_scale: float = Field(gt=0)
    max_scale: float = Field(gt=0)
    scales: dict[str, dict[str, float]]

    @model_validator(mode="after")
    def _scales_within_bounds(self) -> CourseTimeScaleRules:
        if not self.min_scale <= 1.0 <= self.max_scale:
            raise ValueError("min_scale <= 1 <= max_scale is required (the authored speed must stay reachable)")
        for disease_id, by_severity in self.scales.items():
            for severity, scale in by_severity.items():
                if not self.min_scale <= scale <= self.max_scale:
                    raise ValueError(f"course_time_scale {disease_id}/{severity}={scale} is outside the bounds")
        return self


@cache
def load_course_time_scale_rules() -> CourseTimeScaleRules:
    """The validated course-time-scale rules."""
    path = Path(__file__).resolve().parent / "reference_data" / "course_time_scale.yaml"
    return CourseTimeScaleRules.model_validate(load_data_yaml(path))


def course_time_scale(disease_id: str, severity: str) -> float:
    """How many times faster than authored the course of a disease runs (Issue #3931).

    Calibrated once per disease and severity, the same in every country, so that the patient is
    clinically stable around the US target length of stay; 1.0 for a disease or severity not in the table."""
    return load_course_time_scale_rules().scales.get(disease_id, {}).get(severity, 1.0)


def _apply_treatment_response(
    delta: float,
    archetype_name: str,
    archetype: dict[str, Any],
    trajectory: dict[int, float],
    day: float,
    time_scale: float = 1.0,
) -> float:
    """The inflammation delta of ``day`` for a deteriorating course (Issue #3838).

    Until the treatment has had time to act the authored delta stands; from then
    on the inflammation falls at least at the rate the rules name. The treatment
    starts to act the response delay after the last treatment change of the archetype
    (or, with none, after the last authored trajectory day); ``day`` and the result
    are in authored days. A treatment change is ordered on the stay day of its
    number, which a compressed course does not shorten, so it stands at
    ``change day * time_scale`` authored days: the course never turns before the
    change is ordered (Issue #5214)."""
    rules = load_treatment_response_rules()
    if archetype_name not in rules.archetypes:
        return delta
    change_days = [
        int(k.split("_")[1])
        for k in (archetype.get("treatment_modifications") or {})
        if k.startswith("day_") and k.split("_")[1].isdigit()
    ]
    last_change = max(change_days) * time_scale if change_days else max(trajectory, default=0)
    acting_from = last_change + rules.response_delay_days
    if day < acting_from:
        return delta
    return min(delta, rules.resolution_inflammation_delta * time_scale)


def _authored_change(trajectory: dict[int, float], start: float, span: float) -> float:
    """The change the authored course makes over ``span`` authored days from authored day ``start`` (Issue #5193).

    The authored delta of day ``n`` (``_interpolate`` at ``n``) applies over ``[n, n + 1)``; this sums the part of
    each day inside ``[start, start + span)``. Consecutive windows therefore add up to the authored total, so a
    compressed course neither skips nor multiplies a day's change. A span of one day is ``_interpolate`` itself
    (the trajectory is linear between its whole-numbered points)."""
    if span == 1.0:
        return _interpolate(trajectory, start)
    total = 0.0
    day, end = math.floor(start), start + span
    while day < end:
        total += _interpolate(trajectory, day) * (min(end, day + 1) - max(start, day))
        day += 1
    return total


def _interpolate(trajectory: dict[int, float], day: int | float) -> float:
    """Linearly interpolate between defined day points.

    accepts ``int | float`` since ``effective_day = day *
    speed_factor`` (get_daily_directive) is real-valued when speed_factor !=
    1.0. Previously the caller cast to ``int`` which truncated e.g.
    ``day=2, speed_factor=1.25 -> effective_day 2.5 -> int 2``, silently
    shifting deterioration timing (test_clinical_course caught this).
    """
    days = sorted(trajectory.keys())
    if not days:
        return 0.0
    if day <= days[0]:
        return trajectory[days[0]]
    if day >= days[-1]:
        return trajectory[days[-1]]

    for i in range(len(days) - 1):
        if days[i] <= day <= days[i + 1]:
            d0, d1 = days[i], days[i + 1]
            v0, v1 = trajectory[d0], trajectory[d1]
            frac = (day - d0) / (d1 - d0)
            return v0 + (v1 - v0) * frac

    return trajectory[days[-1]]


# ============================================================
# Diagnosis-treatment feedback
# ============================================================

# Variables where NEGATIVE delta = improvement (recovery)
_IMPROVEMENT_IS_NEGATIVE = {"inflammation_level", "anemia_level", "coagulation_status"}
# Variables where POSITIVE delta = improvement
_IMPROVEMENT_IS_POSITIVE = {
    "renal_function",
    "cardiac_function",
    "hepatic_function",
    "perfusion_status",
}
# Variables where movement toward 0 = improvement
_IMPROVEMENT_TOWARD_ZERO = {"volume_status", "ph_status", "glucose_status"}


def compute_diagnosis_effectiveness(
    working_diagnosis: str | None,
    ground_truth_disease: str,
    diagnosis_confidence: float,
    day: int,
    diagnostic_difficulty: float = DIAGNOSIS_DIFFICULTY_DEFAULT,
) -> float:
    """Compute treatment effectiveness based on diagnosis accuracy.

    Args:
        diagnostic_difficulty: 0.0 (trivial, e.g. fracture) to 1.0 (very hard).
            Higher difficulty means empiric therapy is less effective and
            correct diagnosis matters more.

    Returns 0.0-1.0 where 1.0 = fully effective treatment.
    """
    if working_diagnosis is None:
        # Empiric therapy — less effective for harder-to-diagnose conditions
        return max(
            DIAGNOSIS_EMPIRIC_FLOOR,
            DIAGNOSIS_EMPIRIC_BASE - diagnostic_difficulty * DIAGNOSIS_EMPIRIC_DIFFICULTY_SCALE,
        )

    wd = working_diagnosis.lower().replace(" ", "_")
    gt = ground_truth_disease.lower().replace(" ", "_")

    if wd == gt or gt in wd or wd in gt:
        # Correct diagnosis — effectiveness scales with confidence
        # Harder diseases need higher confidence for full effect
        confidence_threshold = (
            DIAGNOSIS_CONFIDENCE_THRESHOLD_BASE
            + diagnostic_difficulty * DIAGNOSIS_CONFIDENCE_THRESHOLD_DIFFICULTY_SCALE
        )
        if diagnosis_confidence >= confidence_threshold:
            return min(
                MAX_DIAGNOSIS_EFFECTIVENESS,
                DIAGNOSIS_CORRECT_HIGH_CONF_BASE + diagnosis_confidence * DIAGNOSIS_CORRECT_HIGH_CONF_SCALE,
            )
        return min(
            MAX_DIAGNOSIS_EFFECTIVENESS,
            DIAGNOSIS_CORRECT_LOW_CONF_BASE + diagnosis_confidence * DIAGNOSIS_CORRECT_LOW_CONF_SCALE,
        )

    # Wrong diagnosis — harder diseases fare worse with wrong treatment
    return max(
        DIAGNOSIS_WRONG_FLOOR,
        DIAGNOSIS_WRONG_BASE - diagnostic_difficulty * DIAGNOSIS_WRONG_DIFFICULTY_SCALE,
    )


def apply_diagnosis_modifier(
    directive: StateChangeDirective,
    effectiveness: float,
    current_volume: float = 0.0,
    current_ph: float = 0.0,
    current_glucose: float = 0.0,
) -> StateChangeDirective:
    """Dampen recovery deltas when treatment is ineffective. A toward-zero
    variable is judged by its own current value (Issue #4545)."""
    if effectiveness >= DIAGNOSIS_FULL_EFFECTIVE_THRESHOLD:
        return directive

    current = {"volume_status": current_volume, "ph_status": current_ph, "glucose_status": current_glucose}
    modified_changes: dict[str, float] = {}
    for var, delta in directive.changes.items():
        if _is_improvement(var, delta, current):
            modified_changes[var] = delta * effectiveness
        else:
            modified_changes[var] = delta

    return StateChangeDirective(
        effective_datetime=directive.effective_datetime,
        patient_id=directive.patient_id,
        source=directive.source,
        changes=modified_changes,
        reason=directive.reason,
    )


def toward_zero_axes() -> frozenset[str]:
    """The signed state axes whose normal value is 0, so that a disturbance can sit on either side of it."""
    return frozenset(_IMPROVEMENT_TOWARD_ZERO)


def clamp_course_resolution(
    directive: StateChangeDirective, onset: dict[str, float], current: dict[str, float]
) -> StateChangeDirective:
    """``directive`` with the resolution of a toward-zero axis stopped at normal (Issue #5252).

    The authored course of a stay resolves the disturbance the admission presented with: the overload of
    decompensated heart failure is diuresed, the acidaemia of ketoacidosis is corrected. Its last authored day
    goes on applying for as long as the stay runs (``_interpolate``), so without a stop the resolution carried
    the axis past normal into the opposite disturbance: a heart-failure patient diuresed to a ``volume_status``
    of -1.0 and discharged at a heart rate of 140. A delta that moves the axis toward 0 from the side the stay
    started on is therefore capped at the distance left to 0, while a deterioration, or a new disturbance on the
    other side, is applied in full. This is the authored course's half of the rule natural recovery already
    follows (Issue #4545).

    Args:
        directive: The day's changes.
        onset: The value of each toward-zero axis at the start of the stay (the side being resolved).
        current: The value of each toward-zero axis now.

    Returns:
        A directive with those deltas capped; the others are unchanged.
    """
    changes = dict(directive.changes)
    for var in _IMPROVEMENT_TOWARD_ZERO:
        delta = changes.get(var)
        if not delta:
            continue
        start, value = onset.get(var, 0.0), current.get(var, 0.0)
        if start > 0.0 and delta < 0.0:
            changes[var] = max(delta, -max(0.0, value))
        elif start < 0.0 and delta > 0.0:
            changes[var] = min(delta, -min(0.0, value))
    return StateChangeDirective(
        effective_datetime=directive.effective_datetime,
        patient_id=directive.patient_id,
        source=directive.source,
        changes=changes,
        reason=directive.reason,
    )


def _is_improvement(var: str, delta: float, current: dict[str, float]) -> bool:
    """Check if a delta represents clinical improvement. ``current`` holds the
    current value of each toward-zero variable."""
    if var in _IMPROVEMENT_IS_NEGATIVE:
        return delta < 0
    if var in _IMPROVEMENT_IS_POSITIVE:
        return delta > 0
    if var in _IMPROVEMENT_TOWARD_ZERO:
        value = current.get(var, 0.0)
        if value > 0:
            return delta < 0
        if value < 0:
            return delta > 0
    return False


# ============================================================
# Natural recovery
# ============================================================


def natural_recovery_directive(
    day: int,
    disease_id: str,
    severity: str,
    profile: PatientPhysiologicalProfile,
    treatment_effectiveness: float = 1.0,
    time_scale: float = 1.0,
    current_volume: float = 0.0,
) -> StateChangeDirective:
    """Compute small baseline recovery independent of treatment.

    The volume term moves ``current_volume`` toward 0 from either side and
    stops at 0 (Issue #4545): a dehydrated patient is rehydrated, an overloaded
    one loses the excess.

    ``time_scale`` (``course_time_scale``, Issue #3931) multiplies the course-speed axes (inflammation,
    volume and the symptom axes); the marrow recovery of the anemia axis is not scaled.

    The symptom-axis part (pain, sympathetic, oxygenation, consciousness)
    reflects standard care and scales with ``treatment_effectiveness``
    above a spontaneous share (Issue #2097).

    Models the body's innate healing — immune response, homeostatic regulation.
    """
    immune = getattr(profile, "immune_reactivity", 0.5)
    severity_scale = {
        "mild": NATURAL_RECOVERY_SEVERITY_MILD,
        "moderate": NATURAL_RECOVERY_SEVERITY_MODERATE,
        "severe": NATURAL_RECOVERY_SEVERITY_SEVERE,
    }.get(severity, NATURAL_RECOVERY_SEVERITY_MULT_FALLBACK)
    base = NATURAL_RECOVERY_BASE_RATE * immune * severity_scale

    # Natural recovery diminishes over time (acute phase response fades)
    if day > NATURAL_RECOVERY_MID_MIN_DAY:
        base *= NATURAL_RECOVERY_MID_DECAY_FACTOR
    if day > NATURAL_RECOVERY_LATE_MIN_DAY:
        base *= NATURAL_RECOVERY_LATE_DECAY_FACTOR

    # Anemia recovery: bone marrow erythropoiesis (~0.02/day = ~1 g/dL Hgb/week)
    # Accelerates slightly after day 3 (reticulocyte response peaks day 3-5)
    anemia_recovery = ANEMIA_RECOVERY_BASE_RATE * severity_scale
    if day >= ANEMIA_RECOVERY_ACCEL_MIN_DAY:
        anemia_recovery = ANEMIA_RECOVERY_ACCEL_RATE * severity_scale
    if day >= ANEMIA_RECOVERY_STEADY_MIN_DAY:
        anemia_recovery = ANEMIA_RECOVERY_STEADY_RATE * severity_scale  # steady-state production

    volume_rate = VOLUME_RECOVERY_RATE_PER_UNIT_SEVERITY * severity_scale * time_scale
    volume_recovery = -math.copysign(min(volume_rate, abs(current_volume)), current_volume)

    effectiveness = min(1.0, max(0.0, treatment_effectiveness))
    symptom_scale = SYMPTOM_AXIS_SPONTANEOUS_SHARE + (1.0 - SYMPTOM_AXIS_SPONTANEOUS_SHARE) * effectiveness
    return StateChangeDirective(
        source="natural_recovery",
        changes={
            "inflammation_level": -base * time_scale,
            "volume_status": volume_recovery,  # toward 0, not past it
            "anemia_level": -anemia_recovery,  # bone marrow erythropoiesis
            **{axis: -rate * symptom_scale * time_scale for axis, rate in SYMPTOM_AXIS_DAILY_RECOVERY.items()},
        },
        reason=f"Natural recovery (immune={immune:.2f}, severity={severity})",
    )
