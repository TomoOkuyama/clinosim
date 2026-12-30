"""Physiology engine — state variables, coupling rules, lab/vital derivation.

This is the core realism engine. All observable clinical data (lab values, vital signs)
are derived from the hidden physiological state, not generated independently.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import fields
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.codes.drugs import is_same_drug
from clinosim.codes.valuesets import concept_group, has_condition
from clinosim.datafiles import load_data_yaml
from clinosim.modules.observation.engine import medication_effect_share, medication_name, medications_in_effect
from clinosim.modules.physiology._coupling_coefficients import (
    AFIB_CARDIAC_COUPLING,
    ASTHMA_PH_COUPLING,
    CIRRHOSIS_COAGULATION_COUPLING,
    CIRRHOSIS_HEPATIC_COUPLING,
    CIRRHOSIS_SODIUM_COUPLING,
    CKD_RENAL_COUPLING,
    CKD_SEVERE_ANEMIA_BUMP,
    CKD_SEVERE_PH_COUPLING,
    CKD_SEVERE_THRESHOLD,
    COPD_PH_COUPLING,
    FATTY_LIVER_HEPATIC_COUPLING,
    HF_CARDIAC_COUPLING,
    HF_SEVERE_THRESHOLD,
    HF_SEVERE_VOLUME_COUPLING,
    HF_SODIUM_COUPLING,
    IHD_CARDIAC_COUPLING,
    OA_PAIN_BASE,
    OA_PAIN_COUPLING,
)
from clinosim.modules.physiology._lab_derivation_thresholds import (
    ALBUMIN_BASELINE,
    ALBUMIN_FLOOR,
    ALBUMIN_HEPATIC_SCALE,
    ALBUMIN_INFLAMMATION_SCALE,
    ALP_BASELINE_U_L,
    ALP_HEPATIC_SCALE,
    ALT_BASELINE_U_L,
    ALT_HEPATIC_SCALE,
    APTT_BASELINE_SEC,
    APTT_COAGULATION_SCALE,
    APTT_PHYSIOLOGIC_MAX_SEC,
    APTT_PHYSIOLOGIC_MIN_SEC,
    AST_BASELINE_U_L,
    AST_HEPATIC_SCALE,
    BNP_BASELINE_PG_ML,
    BNP_CARDIAC_EXP_SCALE,
    BNP_VOLUME_CARDIAC_EXP_SCALE,
    BUN_BASE_MG_DL,
    BUN_RENAL_FLOOR,
    BUN_VOLUME_LIFT_SCALE,
    CA_BASELINE_MG_DL,
    CA_HEPATIC_SCALE,
    CA_INFLAMMATION_SCALE,
    CA_RENAL_SCALE,
    CA_SODIUM_LIFT,
    CK_MB_ACS_INJURY_SQ_SCALE,
    CK_MB_BASELINE_NG_ML,
    CK_MB_TYPE2_CAP,
    CK_MB_TYPE2_INJURY_CUBE_SCALE,
    CL_BASELINE_MEQ_L,
    CL_HCO3_DEFICIT_REFERENCE,
    CL_SODIUM_LINKAGE_SCALE,
    CO2_DISSOLVED_PER_MMHG,
    CREATININE_BASE_FEMALE,
    CREATININE_BASE_MALE,
    CREATININE_LOW_RENAL_SLOPE,
    CREATININE_LOW_RENAL_THRESHOLD,
    CRP_BASE_MG_L,
    CRP_INFLAMMATION_SCALE,
    CRP_STATE_LAG_HOURS,
    D_DIMER_AGE_ADJUST_MIN_AGE,
    D_DIMER_AGE_ADJUST_SCALE,
    D_DIMER_BASELINE,
    D_DIMER_COAGULATION_SCALE,
    D_DIMER_INFLAMMATION_SCALE,
    D_DIMER_VTE_LIFT,
    EGFR_RENAL_SCALE,
    FIBRINOGEN_BASELINE_MG_DL,
    FIBRINOGEN_COAGULATION_CONSUMPTION_SCALE,
    FIBRINOGEN_INFLAMMATION_SCALE,
    GGT_BASELINE_FEMALE_U_L,
    GGT_BASELINE_MALE_U_L,
    GGT_HEPATIC_SCALE,
    GLU_HYPERGLYCEMIA_SCALE,
    GLU_HYPOGLYCEMIA_SCALE,
    GLU_NONDM_BASELINE_MG_DL,
    GLU_POSTPRANDIAL_BREAKFAST_LIFT,
    GLU_POSTPRANDIAL_DINNER_LIFT,
    GLU_POSTPRANDIAL_LUNCH_LIFT,
    GLU_STRESS_INFLAMMATION_LIFT,
    HB_ANEMIA_SCALE,
    HB_BASELINE_FEMALE_G_DL,
    HB_BASELINE_MALE_G_DL,
    HB_FLOOR_G_DL,
    HBA1C_NONDM_AGE_SCALE_LAB,
    HCO3_BASELINE_MEQ_L,
    HCO3_METABOLIC_GAIN,
    HCO3_RENAL_COMPENSATION_RATIO,
    HCT_HB_RATIO,
    HDL_BASELINE_FEMALE_MG_DL,
    HDL_BASELINE_MALE_MG_DL,
    HDL_DYSLIPIDEMIA_SCALE,
    HEPATIC_INJURY_FLOOR,
    LAB_REFERENCE_SAO2_PCT,
    LACTATE_BASELINE_MMOL_L,
    LACTATE_PERFUSION_SCALE,
    LDH_BASELINE_U_L,
    LDH_HEPATIC_SCALE,
    LDL_BASELINE_MG_DL,
    LDL_DYSLIPIDEMIA_SCALE,
    MAX_CA_CLAMP,
    MAX_CL_CLAMP,
    MAX_CL_NON_AG_RATIO,
    MAX_D_DIMER_PHYSIOLOGIC,
    MAX_FIBRINOGEN_PHYSIOLOGIC,
    MAX_GLU_CLAMP,
    MAX_GLU_POSTPRANDIAL_BREAKFAST_HOUR,
    MAX_GLU_POSTPRANDIAL_DINNER_HOUR,
    MAX_GLU_POSTPRANDIAL_LUNCH_HOUR,
    MAX_HCO3_CLAMP,
    MAX_PCO2_CLAMP,
    MAX_PH_CLAMP,
    MAX_PO2_CLAMP,
    MG_BASELINE_MG_DL,
    MG_CLAMP,
    MG_RENAL_SCALE,
    MIN_CA_CLAMP,
    MIN_CL_CLAMP,
    MIN_D_DIMER_PHYSIOLOGIC,
    MIN_FIBRINOGEN_PHYSIOLOGIC,
    MIN_GLU_CLAMP,
    MIN_GLU_POSTPRANDIAL_BREAKFAST_HOUR,
    MIN_GLU_POSTPRANDIAL_DINNER_HOUR,
    MIN_GLU_POSTPRANDIAL_LUNCH_HOUR,
    MIN_HBA1C_NONDM_AGE,
    MIN_HCO3_CLAMP,
    MIN_PCO2_CLAMP,
    MIN_PH_CLAMP,
    MIN_PO2_CLAMP,
    PCO2_BASELINE_MMHG,
    PCO2_HYPOXIC_HYPERVENTILATION_MMHG,
    PCO2_RESPIRATORY_GAIN,
    PCO2_WINTERS_COMPENSATION_RATIO,
    PCO2_WINTERS_HCO3_COEFF,
    PCO2_WINTERS_INTERCEPT,
    PCT_BASE_NG_ML,
    PCT_INFLAMMATION_EXPONENT_SCALE,
    PEDIATRIC_LAB_ADULT_CENTERS,
    PH_HENDERSON_HASSELBALCH_CONSTANT,
    PH_HENDERSON_PCO2_COEFF,
    PHOSPHATE_BASELINE_MG_DL,
    PHOSPHATE_CLAMP,
    PHOSPHATE_RENAL_SCALE,
    PLT_BASELINE,
    PLT_COAGULATION_SCALE,
    PLT_FLOOR,
    POTASSIUM_ACIDOSIS_SCALE,
    POTASSIUM_BASE_MEQ_L,
    POTASSIUM_MAX_MEQ_L,
    POTASSIUM_MIN_MEQ_L,
    POTASSIUM_RENAL_SCALE,
    POTASSIUM_STATUS_SCALE,
    PT_INR_BASELINE,
    PT_INR_COAGULATION_SCALE,
    PT_INR_HEPATIC_SCALE,
    PT_INR_WARFARIN_BASE_GAIN,
    PT_INR_WARFARIN_TARGET_CENTER,
    PT_ISI_FALLBACK_NORMAL_SEC,
    PT_PHYSIOLOGIC_MAX_SEC,
    PT_PHYSIOLOGIC_MIN_SEC,
    SODIUM_BASE_MEQ_L,
    SODIUM_MAX_MEQ_L,
    SODIUM_MIN_MEQ_L,
    SODIUM_RENAL_PENALTY,
    SODIUM_STATUS_SCALE,
    T_BIL_BASELINE_MG_DL,
    T_BIL_HEPATIC_SCALE,
    TC_BASELINE_MG_DL,
    TC_DYSLIPIDEMIA_SCALE,
    TG_BASELINE_MG_DL,
    TG_DIABETES_SCALE,
    TG_DYSLIPIDEMIA_SCALE,
    TP_BASELINE_G_DL,
    TP_FLOOR_G_DL,
    TP_HEPATIC_SCALE,
    TROPONIN_ACS_INJURY_SQ_SCALE,
    TROPONIN_BASELINE_NG_ML,
    TROPONIN_RENAL_IMPAIRMENT_CUBE_SCALE,
    TROPONIN_TYPE2_CAP,
    TROPONIN_TYPE2_INJURY_CUBE_SCALE,
    TROPONIN_TYPE2_INJURY_ONSET,
    WBC_BASE,
    WBC_CIRCADIAN_AMPLITUDE,
    WBC_CIRCADIAN_HOUR_OFFSET,
    WBC_CIRCADIAN_HOUR_PERIOD,
    WBC_HIGH_INFLAMMATION_LEUKOPENIA_SCALE,
    WBC_HIGH_INFLAMMATION_THRESHOLD,
    WBC_INFLAMMATION_SCALE,
    WBC_LEUKOPENIA_FLOOR,
)
from clinosim.modules.physiology._state_coupling_thresholds import (
    CARDIAC_FUNCTION_FLOOR,
    COAG_DIC_INFLAMMATION_SCALE,
    COAG_DIC_INFLAMMATION_THRESHOLD,
    COAG_HEPATIC_DYSFUNCTION_SCALE,
    COAG_HEPATIC_DYSFUNCTION_THRESHOLD,
    COUPLING_ANEMIA_INFLAMMATION_RESOLVING_THRESHOLD,
    COUPLING_ANEMIA_INFLAMMATION_SCALE,
    COUPLING_ANEMIA_INFLAMMATION_THRESHOLD,
    COUPLING_ANEMIA_RECOVERY_RATE,
    HEPATIC_FUNCTION_FLOOR,
    HYPERNATREMIA_SODIUM_SCALE,
    MIN_COUPLING_ANEMIA_ACTIVE,
    PERFUSION_CARDIAC_BASE_OFFSET,
    PERFUSION_CARDIAC_SCALE,
    PH_COMBINED_ACID_SCALE,
    PH_LACTIC_ACID_PERFUSION_SCALE,
    PH_LACTIC_ACID_PERFUSION_THRESHOLD,
    PH_RENAL_ACID_RENAL_SCALE,
    PH_RENAL_ACID_RENAL_THRESHOLD,
    PRERENAL_HIT_PERFUSION_SCALE,
    PRERENAL_HIT_PERFUSION_THRESHOLD,
    PRERENAL_RECOVERY_SHARE,
    RENAL_FUNCTION_FLOOR,
    VOLUME_HYPERVOLEMIA_CARDIAC_DYSFUNCTION_THRESHOLD,
    VOLUME_HYPERVOLEMIA_PERFUSION_PENALTY,
    VOLUME_HYPERVOLEMIA_THRESHOLD,
    VOLUME_HYPOVOLEMIA_PERFUSION_SCALE,
    VOLUME_HYPOVOLEMIA_THRESHOLD,
)
from clinosim.modules.physiology._vital_signs_thresholds import (
    BP_DBP_DISTRIBUTIVE_RATIO,
    BP_DBP_PERFUSION_SCALE,
    BP_DBP_SHOCK_PERFUSION_SCALE,
    BP_DBP_VOLUME_SCALE,
    BP_SBP_PERFUSION_SCALE,
    BP_SBP_SHOCK_PERFUSION_KNEE,
    BP_SBP_SHOCK_PERFUSION_SCALE,
    BP_SBP_VOLUME_SCALE,
    DISTRIBUTIVE_SBP_COEFF,
    DISTRIBUTIVE_THRESHOLD,
    HR_ANEMIA_SCALE,
    HR_FEVER_REFERENCE_TEMP_C,
    HR_HYPOVOLEMIA_SCALE,
    HR_PERFUSION_SCALE,
    HR_TEMPERATURE_SCALE,
    MAX_BP_DBP_CLAMP,
    MAX_BP_SBP_CLAMP,
    MAX_HR_CLAMP,
    MAX_OBSERVED_SPO2_CLAMP,
    MAX_RR_CLAMP,
    MAX_SPO2_CLAMP,
    MAX_TEMPERATURE_CLAMP,
    MIN_BP_DBP_CLAMP,
    MIN_BP_SBP_CLAMP,
    MIN_HR_CLAMP,
    MIN_OBSERVED_SPO2_CLAMP,
    MIN_RR_CLAMP,
    MIN_SPO2_CLAMP,
    MIN_TEMPERATURE_CLAMP,
    OBSERVED_TEMPERATURE_NOISE_SD,
    OBSERVED_VITALS_NOISE_SD_DEFAULT,
    OXYGENATION_HR_SCALE,
    OXYGENATION_RR_SCALE,
    OXYGENATION_SPO2_SCALE,
    PAIN_SYMPATHETIC_THRESHOLD,
    PAIN_SYMPATHETIC_WEIGHT,
    RESPIRATORY_DEPRESSION_RR_SCALE,
    RR_INFLAMMATION_SCALE,
    RR_PH_ACIDOSIS_SCALE,
    RR_VOLUME_OVERLOAD_SCALE,
    RR_VOLUME_OVERLOAD_THRESHOLD,
    SPO2_INFLAMMATION_SCALE,
    SPO2_INFLAMMATION_THRESHOLD,
    SPO2_VOLUME_OVERLOAD_SCALE,
    SPO2_VOLUME_OVERLOAD_THRESHOLD,
    SYMPATHETIC_DBP_SCALE,
    SYMPATHETIC_HR_SCALE,
    SYMPATHETIC_RR_SCALE,
    SYMPATHETIC_SBP_SCALE,
    SYMPATHETIC_TEMPERATURE_SCALE,
    TEMPERATURE_CIRCADIAN_HOUR_OFFSET,
    TEMPERATURE_CIRCADIAN_HOUR_PERIOD,
    TEMPERATURE_CIRCADIAN_SCALE,
    TEMPERATURE_INFLAMMATION_KNEE,
    TEMPERATURE_INFLAMMATION_SCALE,
)
from clinosim.modules.physiology.chemo_myelosuppression import MarrowSuppression
from clinosim.modules.physiology.ckd_anemia import load_ckd_anemia_rules
from clinosim.modules.physiology.dehydration_thresholds import (
    BUN_ELEVATION_THRESHOLD,
    HYPERNATREMIA_THRESHOLD,
)
from clinosim.modules.physiology.neutrophil_count import neutrophil_fraction
from clinosim.modules.physiology.statin_response import ldl_reduction as _ldl_reduction
from clinosim.modules.physiology.statin_response import statin_treated_ldl
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import BaselineVitals, ChronicCondition, PatientPhysiologicalProfile

_DIALYSIS_STATUS_PREFIX = "Z99.2"  # dependence on renal dialysis (the Z99.2 problem beside CKD)


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------


def initialize_state(
    profile: PatientPhysiologicalProfile,
    conditions: list[ChronicCondition],
    patient_id: str = "",
) -> PhysiologicalState:
    """Create initial physiological state from patient profile + chronic conditions."""
    state = PhysiologicalState(patient_id=patient_id)

    # Start from organ reserves
    state.renal_function = profile.renal_reserve
    state.cardiac_function = profile.cardiac_reserve
    state.hepatic_function = profile.hepatic_reserve

    # Issue #4670: a person on maintenance dialysis carries the Z99.2 problem.
    on_dialysis = any(c.code.upper().startswith(_DIALYSIS_STATUS_PREFIX) for c in conditions)
    anemia_rules = load_ckd_anemia_rules()

    # Chronic condition adjustments (multiplicative)
    for c in conditions:
        s = c.severity_score
        code = c.code.upper()
        if code.startswith("N18"):  # CKD
            state.renal_function *= 1.0 - s * CKD_RENAL_COUPLING
            if s > CKD_SEVERE_THRESHOLD:
                # Anemia of kidney disease by stage / dialysis (Issue #4670,
                # reference_data/ckd_anemia.yaml); an unstaged problem keeps
                # the generic severe-CKD lift.
                if on_dialysis and c.stage == "CKD G5":
                    state.anemia_level += anemia_rules.maintenance_dialysis_lift
                    state.on_maintenance_dialysis = True
                else:
                    state.anemia_level += anemia_rules.stage_lift.get(c.stage, CKD_SEVERE_ANEMIA_BUMP)
                state.ph_status -= s * CKD_SEVERE_PH_COUPLING
        elif code.startswith("I50"):  # Heart failure
            state.cardiac_function *= 1.0 - s * HF_CARDIAC_COUPLING
            if s > HF_SEVERE_THRESHOLD:
                state.volume_status += s * HF_SEVERE_VOLUME_COUPLING
            state.sodium_status -= s * HF_SODIUM_COUPLING  # dilutional hyponatremia
        elif code.startswith("K74"):  # Cirrhosis
            state.hepatic_function *= 1.0 - s * CIRRHOSIS_HEPATIC_COUPLING
            state.coagulation_status += s * CIRRHOSIS_COAGULATION_COUPLING
            state.sodium_status -= s * CIRRHOSIS_SODIUM_COUPLING  # dilutional hyponatremia
        elif code.startswith(("K76.0", "F10")):  # Fatty liver / alcohol use (Issue #2125)
            state.hepatic_function *= 1.0 - s * FATTY_LIVER_HEPATIC_COUPLING
        elif code.startswith("J44"):  # COPD
            state.ph_status -= s * COPD_PH_COUPLING
            state.respiratory_fraction = 1.0  # chronic CO2 retention → respiratory axis
        elif code.startswith(("M16", "M17")):  # Hip / knee osteoarthritis
            state.pain_level += OA_PAIN_BASE + s * OA_PAIN_COUPLING  # chronic joint pain
        elif code.startswith("I25"):  # Ischemic heart disease
            state.cardiac_function *= 1.0 - s * IHD_CARDIAC_COUPLING
        elif code.startswith("I48"):  # Atrial fibrillation
            state.cardiac_function *= 1.0 - s * AFIB_CARDIAC_COUPLING
        elif code.startswith("E03"):  # Hypothyroidism
            # Mild baseline bradycardia effect (reflected in vitals)
            pass
        elif code.startswith("J45"):  # Asthma
            state.ph_status -= s * ASTHMA_PH_COUPLING  # mild respiratory effect
            state.respiratory_fraction = 1.0  # bronchospasm → respiratory axis
        elif concept_group("diabetes").contains(code):  # Diabetes — chronic glycemic control axis
            # Longitudinal subsystem: HbA1c /
            # glycemic latent moved to PersonRecord.longitudinal_history
            # and read via longitudinal.engine.state_at at per-encounter
            # emit time. ChronicCondition.glycemic_control is retired
            # for per-encounter DM state; state.glycemic_control stays
            # as a transient protocol-override hook populated by
            # ``simulator/inpatient.py`` when a disease protocol forces
            # the metabolic context (e.g. DKA).
            pass

    # Perfusion tracks cardiac
    state.perfusion_status = clamp(
        state.cardiac_function * PERFUSION_CARDIAC_SCALE + PERFUSION_CARDIAC_BASE_OFFSET, 0.0, 1.0
    )
    # Issue #3962: the chronic perfusion the lactate is measured against.
    state.perfusion_baseline = _coupled_perfusion(state)
    # Issue #4539: the chronic perfusion of a patient of the same age without
    # chronic cardiac disease (euvolemic, no acute deficit).
    state.perfusion_healthy_reference = perfusion_healthy_reference(profile)

    # Clamp all
    state.renal_function = clamp(state.renal_function, RENAL_FUNCTION_FLOOR, 1.0)
    state.cardiac_function = clamp(state.cardiac_function, CARDIAC_FUNCTION_FLOOR, 1.0)
    state.hepatic_function = clamp(state.hepatic_function, HEPATIC_FUNCTION_FLOOR, 1.0)
    state.sodium_status = clamp(state.sodium_status, -1.0, 1.0)
    # Issues #4542, #4543: the chronic values in-stay recovery stops at.
    state.renal_baseline = state.renal_function
    state.anemia_baseline = state.anemia_level
    state.sodium_baseline = state.sodium_status

    return state


# HbA1c / glucose / acid-base thresholds — authoritative yaml at
# `clinosim/modules/physiology/reference_data/chronic_glycemic_thresholds.yaml`
# Module-level constants preserved so
# every call site + external importer (e.g. health_checkup/engine.py
# imports HBA1C_NONDM_BASE) stays unchanged.


class _HbA1c(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nondm_base: float
    best: float
    span: float = Field(gt=0)
    measurement_noise_sd: float = Field(ge=0)
    min_clamp: float
    max_clamp: float

    @model_validator(mode="after")
    def _ordered(self) -> _HbA1c:
        if not self.min_clamp <= self.nondm_base <= self.best <= self.max_clamp:
            raise ValueError(
                "chronic_glycemic_thresholds.yaml hba1c: expected min_clamp <= nondm_base <= best <= max_clamp"
            )
        return self


class _Glucose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dm_best: float = Field(gt=0)
    dm_span: float = Field(gt=0)
    default_glycemic_control: float = Field(ge=0, le=1)


class _GlycemicThresholds(BaseModel):
    """Shape of chronic_glycemic_thresholds.yaml (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    hba1c: _HbA1c
    glucose: _Glucose
    acid_base_respiratory_fraction: dict[str, float]

    @field_validator("acid_base_respiratory_fraction")
    @classmethod
    def _fractions(cls, table: dict[str, float]) -> dict[str, float]:
        if any(not 0.0 <= v <= 1.0 for v in table.values()):
            raise ValueError("chronic_glycemic_thresholds.yaml: respiratory fractions must lie in [0, 1]")
        return table


class _Range(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: float
    max: float

    @model_validator(mode="after")
    def _ordered(self) -> _Range:
        if self.min >= self.max:
            raise ValueError("state_variable_ranges.yaml: min must be below max")
        return self


class _StateVariableRanges(BaseModel):
    """Shape of state_variable_ranges.yaml: every variable is a field of
    ``PhysiologicalState`` (validated at load)."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    variables: dict[str, _Range] = Field(min_length=1)

    @field_validator("variables")
    @classmethod
    def _state_fields(cls, variables: dict[str, _Range]) -> dict[str, _Range]:
        from dataclasses import fields

        known = {f.name for f in fields(PhysiologicalState)}
        unknown = sorted(set(variables) - known)
        if unknown:
            raise ValueError(f"state_variable_ranges.yaml: unknown state variables {unknown}")
        return variables


@cache
def _load_chronic_glycemic_thresholds() -> dict[str, Any]:
    path = Path(__file__).resolve().parent / "reference_data" / "chronic_glycemic_thresholds.yaml"
    data = load_data_yaml(path) or {}
    _GlycemicThresholds.model_validate(data)
    return data


_HBA1C_YAML = _load_chronic_glycemic_thresholds().get("hba1c", {}) or {}
_GLUCOSE_YAML = _load_chronic_glycemic_thresholds().get("glucose", {}) or {}

HBA1C_NONDM_BASE: float = float(_HBA1C_YAML["nondm_base"])
HBA1C_BEST: float = float(_HBA1C_YAML["best"])
HBA1C_SPAN: float = float(_HBA1C_YAML["span"])
HBA1C_MEASUREMENT_NOISE_SD: float = float(_HBA1C_YAML["measurement_noise_sd"])
MIN_HBA1C_CLAMP: float = float(_HBA1C_YAML["min_clamp"])
MAX_HBA1C_CLAMP: float = float(_HBA1C_YAML["max_clamp"])


def hba1c_latent_at(patient: Any, when: Any) -> float | None:
    """Longitudinal-subsystem helper.

    Resolve the year-matched HbA1c latent for ``patient`` at
    ``when`` from ``patient.longitudinal_history`` (populated by the
    engine via Layer-1 ``initial_snapshot`` + yearly
    ``advance_one_year``, mirrored onto PatientProfile at activation).

    Returns ``None`` when the patient has no longitudinal history
    (test fixtures that bypass ``generate_population``) or when the
    requested year falls outside the stored range — the ``derive_lab_
    values`` HbA1c branch falls through to the ``state.glycemic_control``
    protocol-override path and the non-DM default.
    """
    from clinosim.modules.longitudinal.engine import latent_at

    # Issue #4686: ``latent_at`` takes the first snapshot for a year before it (the
    # population is built at its base year, which may follow the first simulated year),
    # so one HbA1c series states a person's records of every year, not the latent in one
    # year and the glycemic-control fallback in the year before.
    return latent_at(patient, when, "hba1c")


# Diabetic fasting Glucose baseline as a function of glycemic control.
# Scalars resolved from `chronic_glycemic_thresholds.yaml`.
GLU_DM_BEST: float = float(_GLUCOSE_YAML["dm_best"])
GLU_DM_SPAN: float = float(_GLUCOSE_YAML["dm_span"])
GLYCEMIC_CONTROL_DEFAULT: float = float(_GLUCOSE_YAML["default_glycemic_control"])


def hba1c_from_glycemic_control(glycemic_control: float) -> float:
    """Typical (noise-free) HbA1c % for a diabetic at this chronic control level.

    glycemic_control: 1.0 = excellent, 0.0 = very poor. Coefficients audit-tuned.
    """
    gc = clamp(glycemic_control, 0.0, 1.0)
    return HBA1C_BEST + (1.0 - gc) * HBA1C_SPAN


def glycemic_control_from_hba1c(hba1c: float) -> float:
    """The chronic glycemic control (0.0-1.0) whose typical HbA1c is ``hba1c``:
    the inverse of :func:`hba1c_from_glycemic_control`, clamped to the control
    range (Issue #4547). A diabetic's baseline glucose is read from it, so the
    glucose and the HbA1c of one patient follow the same axis."""
    return clamp(1.0 - (hba1c - HBA1C_BEST) / HBA1C_SPAN, 0.0, 1.0)


# Acid-base phenotype → respiratory_fraction. Yaml authority
# `reference_data/chronic_glycemic_thresholds.yaml`.
_ACID_BASE_RESPIRATORY_FRACTION: dict[str, float] = {
    str(k): float(v)
    for k, v in (_load_chronic_glycemic_thresholds().get("acid_base_respiratory_fraction", {}) or {}).items()
}


# Issues #4542, #4543: the axes that carry a chronic baseline (set once by
# initialize_state) and an acute offset (the distance of the value from it).
# Value: the direction of recovery: +1 recovery raises the value, -1 lowers it,
# 0 moves it toward 0 (a toward-zero axis, healthy at 0).
# hepatic_function is not listed: no stay ended above its chronic value in the
# measurement of Issue #4543 (Japan 0, United States 2). cardiac_function is not
# listed yet: stopping its recovery at the chronic value held heart-failure stays
# at the Japanese discharge perfusion criterion (see the physiology SPEC).
CHRONIC_BASELINE_AXES: dict[str, int] = {
    "renal_function": 1,
    "anemia_level": -1,
    "sodium_status": 0,
}


def _chronic_recovery_target(state: PhysiologicalState, var: str) -> float | None:
    """The value a recovery of ``var`` stops at (Issues #4542, #4543): the
    patient's chronic baseline, less the part a coupling holds and restores
    itself (the pre-renal loss of ``renal_function``, the dehydration shift of
    ``sodium_status``). ``None`` when ``var`` has
    no chronic baseline or none is recorded (a state not built by
    ``initialize_state``)."""
    if var == "renal_function":
        return None if state.renal_baseline is None else state.renal_baseline - state.prerenal_loss
    if var == "anemia_level":
        return state.anemia_baseline
    if var == "sodium_status":
        return None if state.sodium_baseline is None else state.sodium_baseline + state.dehydration_sodium_shift
    return None


def _stop_recovery_at_target(state: PhysiologicalState, var: str, current: float, new: float) -> float:
    """``new`` with a recovery of ``var`` stopped at its chronic recovery target:
    a recovery delta shrinks the acute offset and cannot cross the baseline; a
    deterioration is applied in full."""
    target = _chronic_recovery_target(state, var)
    if target is None:
        return new
    direction = CHRONIC_BASELINE_AXES[var]
    if direction == 0:  # a toward-zero axis: recovery moves the value toward 0
        direction = 1 if current < 0 else -1 if current > 0 else 0
    if new > current and direction > 0:
        return min(new, max(current, target))
    if new < current and direction < 0:
        return max(new, min(current, target))
    return new


def apply_state_delta(state: PhysiologicalState, var: str, delta: float) -> None:
    """Add ``delta`` to ``state.<var>`` in place, clamped to the variable's
    CANONICAL range from ``_variable_range``.

    Single edit point for delta application. Every site that folds a YAML-driven
    impact into physiological state (disease onset, daily update, surgery impacts,
    complication state_impact) MUST route through here — a hardcoded ``max(-1.0,
    min(1.0, ...))`` clamp lets a 0..1 axis (inflammation/renal/cardiac/perfusion/
    hepatic/anemia/coagulation) go negative, which is physiologically invalid and
    distorts downstream lab/coupling derivation. No-op when the attribute is absent.
    A recovery of an axis with a chronic baseline (``CHRONIC_BASELINE_AXES``)
    stops at the baseline (Issues #4542, #4543).
    """
    current = getattr(state, var, None)
    if current is not None:
        lo, hi = _variable_range(var)
        setattr(state, var, _stop_recovery_at_target(state, var, current, clamp(current + delta, lo, hi)))
        if var == "perfusion_status":
            # Issue #3962: an authored perfusion delta is an acute deficit (or its
            # recovery) that the coupling rule keeps on top of the cardiac / volume
            # perfusion; recovery stops at zero deficit.
            state.perfusion_acute_offset = clamp(state.perfusion_acute_offset + delta, -1.0, 0.0)


def apply_disease_onset(
    state: PhysiologicalState,
    severity: str,
    initial_impact: dict[str, dict[str, float]],
    acid_base_type: str = "metabolic",
) -> PhysiologicalState:
    """Apply the initial impact of a disease on physiological state.

    `acid_base_type` (from the disease scenario) routes the scenario's ph_status onto the
    metabolic vs respiratory axis so blood gas / compensation are coherent. The acute
    disturbance dominates the encounter, so it overrides any chronic-condition default.
    """
    impact = initial_impact.get(severity, {})
    for var, delta in impact.items():
        apply_state_delta(state, var, delta)
    if acid_base_type in _ACID_BASE_RESPIRATORY_FRACTION:
        state.respiratory_fraction = _ACID_BASE_RESPIRATORY_FRACTION[acid_base_type]
    apply_coupling_rules(state)
    return state


# ---------------------------------------------------------------------------
# State update (time-stepping)
# ---------------------------------------------------------------------------


def update(
    state: PhysiologicalState,
    directive: StateChangeDirective,
    time_step: timedelta,
) -> PhysiologicalState:
    """Apply state changes proportional to time_step, then coupling rules."""
    scale = time_step.total_seconds() / 86400.0  # fraction of a day

    inflammation_before = state.inflammation_level
    for variable, daily_delta in directive.changes.items():
        apply_state_delta(state, variable, daily_delta * scale)

    # Issue #3962: the acute perfusion deficit resolves with the infection — it
    # shrinks by the fraction the inflammation level fell, so a recovered patient
    # is back at the chronic baseline even when the authored perfusion recovery
    # deltas do not add up to the onset deficit.
    if inflammation_before > 0 and state.inflammation_level < inflammation_before:
        state.perfusion_acute_offset *= state.inflammation_level / inflammation_before

    apply_coupling_rules(state)
    state.state_datetime += time_step
    return state


def state_at(pre: PhysiologicalState, post: PhysiologicalState, fraction: float) -> PhysiologicalState:
    """The state at ``fraction`` (0.0-1.0, clamped) of a time step that took the
    patient from ``pre`` to ``post`` (Issue #4546, modular-hooks design §7.2
    item 3): every numeric variable moves linearly from its ``pre`` to its
    ``post`` value, and so does the timestamp. Fraction 0.0 is a copy of
    ``pre`` and 1.0 a copy of ``post``. Venue-neutral: the daily loop reads a
    lab or vital sign at its own time inside the hospital day with it, and any
    caller holding the states around a step can do the same. A variable that
    is ``None`` on either side (``glycemic_control`` of a non-diabetic) keeps
    the ``post`` value. Draws nothing; the inputs are not changed."""
    f = clamp(fraction, 0.0, 1.0)
    if f <= 0.0:
        return deepcopy(pre)
    blended = deepcopy(post)
    if f >= 1.0:
        return blended
    for spec in fields(PhysiologicalState):
        before, after = getattr(pre, spec.name), getattr(post, spec.name)
        if isinstance(before, float) and isinstance(after, float):
            setattr(blended, spec.name, before + f * (after - before))
    blended.state_datetime = pre.state_datetime + (post.state_datetime - pre.state_datetime) * f
    return blended


def state_during_stay(
    day_states: Sequence[PhysiologicalState], admission_datetime: datetime, when: datetime
) -> PhysiologicalState:
    """The state at ``when`` during a stay whose state is known at the edges of
    its hospital days (Issue #4546): ``day_states[k]`` is the state at the
    start of hospital day ``k`` and ``day_states[k + 1]`` the state at its end.
    Hospital day 0 runs from ``admission_datetime`` to the next midnight, every
    later day from midnight to midnight; inside a day the state is
    :func:`state_at` at the share of the day elapsed. A time before the
    admission reads the admission state, one after the last day the last
    state. A single state is returned as a copy."""
    last_day = len(day_states) - 2
    if last_day < 0:
        return deepcopy(day_states[-1])
    k = min(max((when.date() - admission_datetime.date()).days, 0), last_day)
    start = admission_datetime if k == 0 else datetime.combine(admission_datetime.date() + timedelta(days=k), time.min)
    end = datetime.combine(admission_datetime.date() + timedelta(days=k + 1), time.min)
    fraction = (when - start).total_seconds() / max((end - start).total_seconds(), 1.0)
    return state_at(day_states[k], day_states[k + 1], fraction)


def lab_state_lag(lab_name: str) -> timedelta:
    """How long before its draw the state a lab result of ``lab_name`` reads
    lies (Issue #4546): ``CRP_STATE_LAG_HOURS`` for CRP, which follows the
    inflammation with a delay; none for every other analyte, which reads the
    state at its draw time (``state_at``)."""
    return timedelta(hours=CRP_STATE_LAG_HOURS) if lab_name == "CRP" else timedelta(0)


# ---------------------------------------------------------------------------
# Coupling rules
# ---------------------------------------------------------------------------


def _coupled_perfusion(state: PhysiologicalState) -> float:
    """Perfusion implied by the current cardiac function and volume status."""
    volume_effect = 0.0
    if state.volume_status < VOLUME_HYPOVOLEMIA_THRESHOLD:
        volume_effect = state.volume_status * VOLUME_HYPOVOLEMIA_PERFUSION_SCALE
    elif (
        state.volume_status > VOLUME_HYPERVOLEMIA_THRESHOLD
        and state.cardiac_function < VOLUME_HYPERVOLEMIA_CARDIAC_DYSFUNCTION_THRESHOLD
    ):
        volume_effect = VOLUME_HYPERVOLEMIA_PERFUSION_PENALTY
    return clamp(
        state.cardiac_function * PERFUSION_CARDIAC_SCALE
        + PERFUSION_CARDIAC_BASE_OFFSET
        + volume_effect
        + state.perfusion_acute_offset,
        0.0,
        1.0,
    )


def perfusion_relative_to_baseline(state: PhysiologicalState) -> float:
    """``perfusion_status`` as it would read in a patient with full chronic
    perfusion: the current value plus the shortfall of the chronic baseline from
    1.0, i.e. 1.0 minus the drop below the patient's baseline (Issue #3962). Equal
    to ``perfusion_status`` when no baseline is recorded."""
    return state.perfusion_status + (1.0 - state.perfusion_baseline)


def perfusion_healthy_reference(profile: PatientPhysiologicalProfile) -> float:
    """The chronic perfusion of a patient of the profile's age without chronic
    cardiac disease (Issue #4539): the perfusion the expected cardiac reserve
    (``profile.cardiac_reserve_expected``, the patient's own reserve when not
    recorded) gives, euvolemic and without an acute deficit."""
    reserve = profile.cardiac_reserve_expected
    if reserve is None:
        reserve = profile.cardiac_reserve
    return clamp(reserve * PERFUSION_CARDIAC_SCALE + PERFUSION_CARDIAC_BASE_OFFSET, 0.0, 1.0)


def perfusion_acute_reading(state: PhysiologicalState) -> float:
    """``perfusion_status`` as the acute readers read it (Issue #4539; SPEC
    "Readers of perfusion_status"): the current value plus the chronic shortfall
    of the patient's baseline below the healthy reference of their age. A chronic
    reduction (heart failure, ischaemic heart disease, atrial fibrillation) is not
    counted again as acute hypoperfusion, and a patient whose baseline is within
    the healthy spread reads as before. Equal to ``perfusion_status`` when no
    shortfall is recorded."""
    reference = state.perfusion_healthy_reference
    if reference is None:
        return state.perfusion_status
    return state.perfusion_status + max(0.0, reference - state.perfusion_baseline)


def lactate_perfusion_deficit(state: PhysiologicalState) -> float:
    """The acute perfusion deficit the lactate follows (Issue #3962): the drop of
    ``perfusion_status`` below the patient's own baseline as a fraction of it,
    0..1. Read by the lactate and by the lactic-acid term of the pH coupling
    (Issue #4540), so the two agree."""
    baseline = state.perfusion_baseline
    deficit = max(0.0, baseline - state.perfusion_status) / baseline if baseline > 0 else 0.0
    return min(deficit, 1.0)


def apply_coupling_rules(state: PhysiologicalState) -> None:
    """Apply physiological coupling between state variables. Order matters."""
    # Perfusion depends on cardiac + volume
    state.perfusion_status = _coupled_perfusion(state)

    # Renal depends on perfusion (pre-renal)
    # Issue #3355: the pre-renal loss follows the CURRENT perfusion deficit — it
    # deepens at once and resolves over days once perfusion recovers — instead
    # of being subtracted again at every call. Intrinsic injury is the rest of
    # ``renal_function`` and recovers at the course archetype's rate. The loss
    # already taken is ``state.prerenal_loss``; at a constant deficit a call
    # changes nothing.
    deficit_loss = max(0.0, PRERENAL_HIT_PERFUSION_THRESHOLD - state.perfusion_status) * PRERENAL_HIT_PERFUSION_SCALE
    held = state.prerenal_loss
    new_loss = deficit_loss if deficit_loss >= held else held - (held - deficit_loss) * PRERENAL_RECOVERY_SHARE
    if new_loss != held:
        before = state.renal_function
        state.renal_function = clamp(before + held - new_loss, RENAL_FUNCTION_FLOOR, 1.0)
        # Only the loss actually taken (the floor may cap it) can be restored.
        state.prerenal_loss = max(0.0, held + before - state.renal_function)

    # pH depends on renal + perfusion.
    # Renal acid retention is a rate law: acid the failing kidney does not
    # excrete accumulates with each daily update (needs source, Issue #4540).
    renal_acid = 0.0
    if state.renal_function < PH_RENAL_ACID_RENAL_THRESHOLD:
        renal_acid = -(PH_RENAL_ACID_RENAL_THRESHOLD - state.renal_function) * PH_RENAL_ACID_RENAL_SCALE
        state.ph_status = clamp(state.ph_status + renal_acid * PH_COMBINED_ACID_SCALE, -1.0, 1.0)
    # Issue #4540: the lactic term reads the deficit the lactate reads (the drop
    # below the patient's own baseline), so pH / HCO3 and lactate agree in a
    # chronic patient. Like the lactate, it is a level: it sets a floor that
    # tracks the deficit, as the coagulation coupling below does, instead of
    # being added again at every call. Recovery above the floor follows the
    # authored deltas.
    lactic_perfusion = 1.0 - lactate_perfusion_deficit(state)
    if lactic_perfusion < PH_LACTIC_ACID_PERFUSION_THRESHOLD:
        lactic_acid = -(PH_LACTIC_ACID_PERFUSION_THRESHOLD - lactic_perfusion) * PH_LACTIC_ACID_PERFUSION_SCALE
        state.ph_status = clamp(min(state.ph_status, lactic_acid * PH_COMBINED_ACID_SCALE), -1.0, 1.0)

    # Coagulopathy from severe inflammation (DIC) and from hepatic dysfunction.
    # Issue #2237: each driver sets a floor that tracks its current level,
    # instead of adding to coagulation_status on every tick (which climbed
    # day after day, independent of the tick rate's meaning). Once the driver
    # subsides, the course / treatment deltas bring coagulation back down.
    if state.inflammation_level > COAG_DIC_INFLAMMATION_THRESHOLD:
        dic = (state.inflammation_level - COAG_DIC_INFLAMMATION_THRESHOLD) * COAG_DIC_INFLAMMATION_SCALE
        state.coagulation_status = clamp(max(state.coagulation_status, dic), 0.0, 1.0)

    if state.hepatic_function < COAG_HEPATIC_DYSFUNCTION_THRESHOLD:
        hep = (COAG_HEPATIC_DYSFUNCTION_THRESHOLD - state.hepatic_function) * COAG_HEPATIC_DYSFUNCTION_SCALE
        state.coagulation_status = clamp(max(state.coagulation_status, hep), 0.0, 1.0)

    # Chronic inflammation causes anemia (very slow)
    if state.inflammation_level > COUPLING_ANEMIA_INFLAMMATION_THRESHOLD:
        state.anemia_level = clamp(
            state.anemia_level
            + (state.inflammation_level - COUPLING_ANEMIA_INFLAMMATION_THRESHOLD) * COUPLING_ANEMIA_INFLAMMATION_SCALE,
            0.0,
            1.0,
        )
    # Resolving inflammation allows anemia to recover (bone marrow de-suppression),
    # down to the patient's chronic anemia (Issue #4543).
    elif (
        state.inflammation_level < COUPLING_ANEMIA_INFLAMMATION_RESOLVING_THRESHOLD
        and state.anemia_level > MIN_COUPLING_ANEMIA_ACTIVE
    ):
        state.anemia_level = _stop_recovery_at_target(
            state,
            "anemia_level",
            state.anemia_level,
            clamp(state.anemia_level - COUPLING_ANEMIA_RECOVERY_RATE, 0.0, 1.0),
        )

    # Dehydration (free-water deficit) concentrates serum sodium -> hypernatremia.
    # Issue #4545: the shift is a level that follows the CURRENT volume deficit,
    # held apart in ``dehydration_sodium_shift`` like the pre-renal loss, instead
    # of being added again at every call; at a constant deficit a call changes
    # nothing, and the shift goes as the patient is rehydrated.
    shift = 0.0
    if state.volume_status < HYPERNATREMIA_THRESHOLD:
        shift = (abs(state.volume_status) - abs(HYPERNATREMIA_THRESHOLD)) * HYPERNATREMIA_SODIUM_SCALE
    held = state.dehydration_sodium_shift
    if shift != held:
        before = state.sodium_status
        state.sodium_status = clamp(before - held + shift, -1.0, 1.0)
        # Only the shift actually taken (the range may cap it) is held.
        state.dehydration_sodium_shift = max(0.0, held + state.sodium_status - before)


# ---------------------------------------------------------------------------
# Lab value derivation (Layer 2)
# ---------------------------------------------------------------------------


def scenario_flags_from_protocol(protocol) -> dict[str, bool]:
    """Extract every `derive_lab_values` scenario flag from a disease YAML
    protocol (dict, Pydantic object, or None).

    Centralizes the `getattr(protocol, "causes_X", False)` / `protocol.get(...)`
    reads so a new flag added to `derive_lab_values` only needs wiring in
    ONE place — not at every call site across inpatient/emergency/outpatient.
    Dict keys match `derive_lab_values` parameter names so callers can spread
    with `**flags`.

    Centralising the flags here keeps every lab path (inpatient, emergency,
    outpatient) consistent: a flag such as `causes_myocardial_injury` reaches
    all of them, so for example MI patients in the ED get the troponin upshift.
    """
    if protocol is None:
        return {"myocardial_injury": False, "causes_vte": False}

    def _read(name: str) -> bool:
        if isinstance(protocol, dict):
            return bool(protocol.get(name, False))
        return bool(getattr(protocol, name, False))

    return {
        "myocardial_injury": _read("causes_myocardial_injury"),
        "causes_vte": _read("causes_vte"),
    }


def medication_flags_from_context(
    patient,
    medication_orders=None,
    admission_date=None,
    current_day: int | None = None,
) -> dict[str, bool | float]:
    """Detect medication-driven lab effects from patient + encounter context.

    Centralizes the medication → lab coupling reads so a new coupling added to
    `derive_lab_values` only needs wiring in ONE place — same J5-prevention
    rationale as `scenario_flags_from_protocol`. Dict keys match
    `derive_lab_values` parameter names so callers can spread with `**flags`.

    Returns `{"on_warfarin": bool}`. Issue #2917 adds
    `ldl_reduction` (float): the fraction of the untreated LDL the patient's
    statin removes at its intensity, and with Issue #2947 the further
    fraction an active ezetimibe removes (``statin_response.ldl_reduction``;
    0.0 without either), detected by drug class. Issue #4178 adds
    `warfarin_effect` (float): the share of warfarin's effect on the day
    (``observation.engine.medication_effect_share``; rising over the onset
    after a start (Issue #4274), 1.0 at steady state, falling over the
    washout after a stop, 0.0 off warfarin). Extend the dict for future couplings (steroid →
    glucose, diuretic → K, antibiotic → CRP).

    Detection (Issue #2293): ``observation.engine.medications_in_effect`` —
    home medications, plus an in-hospital warfarin order from the day after
    its order day, while its effect share is above 0.0 (Issue #4274; the
    onset of ``observation/reference_data/medication_effect_onset.yaml``) —
    matched by drug identity (``codes.drugs.same_drug``). The
    flagging and therapeutic-range paths read the same decision.

    DOAC (apixaban / rivaroxaban / edoxaban / dabigatran) is intentionally
    NOT detected — INR is not clinically monitored for DOAC; modeling DOAC
    INR lift would be clinically misleading.

    All inputs are optional / defensive: ``None`` patient or missing
    ``current_medications`` returns no medication effect. ED and
    outpatient call sites pass medication_orders=None / current_day=None;
    only the chronic path runs.
    """
    if patient is None:
        return {"on_warfarin": False, "warfarin_effect": 0.0, "ldl_reduction": 0.0}
    meds = medications_in_effect(
        getattr(patient, "current_medications", None),
        medication_orders,
        admission_date,
        current_day,
    )
    on_warfarin = any(is_same_drug(medication_name(m), "warfarin") for m in meds)
    return {
        "on_warfarin": on_warfarin,
        # Issues #4178 / #4274: the share of warfarin's effect on the day,
        # rising over its onset after a start and falling over its washout
        # after a stop (1.0 at steady state), so the INR moves gradually.
        "warfarin_effect": (
            medication_effect_share(
                "warfarin",
                getattr(patient, "current_medications", None),
                medication_orders,
                admission_date,
                current_day,
            )
            if on_warfarin
            else 0.0
        ),
        "ldl_reduction": _ldl_reduction(str(getattr(patient, "patient_id", "") or ""), meds),
    }


def room_air_saturation(
    state: PhysiologicalState, baseline_spo2: float, *, pulmonary_inflammation: bool = True
) -> float:
    """Room-air arterial saturation (%) implied by the state: inflammation
    (lung involvement), volume overload and ``oxygenation_impairment``. Shared
    by the SpO2 vital and blood-gas pO2 so the two agree (Issue #2088).

    ``pulmonary_inflammation=False`` marks an inflammation that does not
    involve the lung (an upper-airway or ear infection, Issue #2987): its
    fever leaves the saturation at baseline."""
    infl = state.inflammation_level
    vol = state.volume_status
    oxy = state.oxygenation_impairment
    spo2 = baseline_spo2
    if pulmonary_inflammation and infl > SPO2_INFLAMMATION_THRESHOLD:
        spo2 -= (infl - SPO2_INFLAMMATION_THRESHOLD) * SPO2_INFLAMMATION_SCALE
    if vol > SPO2_VOLUME_OVERLOAD_THRESHOLD:
        spo2 -= (vol - SPO2_VOLUME_OVERLOAD_THRESHOLD) * SPO2_VOLUME_OVERLOAD_SCALE
    if oxy:
        spo2 -= oxy * OXYGENATION_SPO2_SCALE
    return clamp(spo2, MIN_SPO2_CLAMP, MAX_SPO2_CLAMP)


def po2_from_saturation(saturation_pct: float) -> float:
    """pO2 (mmHg) at a given saturation (%) on the Severinghaus oxyhemoglobin
    dissociation curve, S = 1 / (23400 / (P^3 + 150 P) + 1), inverted by
    bisection (deterministic, no RNG)."""
    target = min(max(saturation_pct / 100.0, 0.01), 0.999)
    lo, hi = 1.0, 600.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if 1.0 / (23400.0 / (mid**3 + 150.0 * mid) + 1.0) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _add_inflammation_labs(labs: dict[str, float], state: PhysiologicalState, hai_inflammation_lift: float) -> None:
    """CRP, WBC, PCT and albumin."""
    infl = state.inflammation_level
    hepatic = state.hepatic_function
    # HAI WBC + CRP lift via effective_infl. Other inflammation-driven
    # analytes (PCT, Albumin, Fibrinogen, pO2, Ca, Temp, SBP/DBP) read
    # state.inflammation_level directly, without the HAI lift.
    effective_infl = min(1.0, infl + hai_inflammation_lift)
    # CRP: effective_infl 0→0.3, 0.4→26, 0.6→87, 0.75→169, 1.0→400 mg/L
    labs["CRP"] = CRP_BASE_MG_L + CRP_INFLAMMATION_SCALE * effective_infl**3
    if effective_infl < WBC_HIGH_INFLAMMATION_THRESHOLD:
        labs["WBC"] = WBC_BASE + effective_infl * WBC_INFLAMMATION_SCALE
    else:
        labs["WBC"] = max(
            WBC_LEUKOPENIA_FLOOR,
            WBC_BASE
            + WBC_HIGH_INFLAMMATION_THRESHOLD * WBC_INFLAMMATION_SCALE
            - (effective_infl - WBC_HIGH_INFLAMMATION_THRESHOLD) * WBC_HIGH_INFLAMMATION_LEUKOPENIA_SCALE,
        )
    labs["PCT"] = PCT_BASE_NG_ML * math.exp(infl * PCT_INFLAMMATION_EXPONENT_SCALE)
    # Alb baseline calibrated so the healthy-cohort median lands on the clinosim
    # reference-range center (4.6 g/dL). See the calibration note at
    # base_cr below for the derivation and design implications. Issue #416.
    labs["Albumin"] = max(
        ALBUMIN_FLOOR,
        ALBUMIN_BASELINE - infl * ALBUMIN_INFLAMMATION_SCALE - (1 - hepatic) * ALBUMIN_HEPATIC_SCALE,
    )


def _dialysis_adjusted(value: float, normal: float, clearance: float) -> float:
    """``value`` moved ``clearance`` of the way to ``normal`` (Issue #3830);
    unchanged without a session."""
    return value + clearance * (normal - value) if clearance > 0.0 else value


def _add_renal_labs(labs: dict[str, float], state: PhysiologicalState, sex: str) -> None:
    """Creatinine, BUN, eGFR, K and Na. After a renal replacement session
    (Issue #3830) creatinine, BUN and K follow the effective renal function and
    acid-base balance (``dialysis_clearance``)."""
    renal = _dialysis_adjusted(state.renal_function, 1.0, state.dialysis_clearance)
    ph = _dialysis_adjusted(state.ph_status, 0.0, state.dialysis_clearance)
    # base_cr calibration (Issue #416):
    #   base = clinosim ref center × E[reserve],  E[beta(30, 2)] = 30/32 = 0.9375
    #     Cre_M:  0.86  × 0.9375 = 0.80625
    #     Cre_F:  0.625 × 0.9375 = 0.5859375
    #
    # Authoritative-vs-derived distinction:
    #   the JP reference range bands are authoritative:
    #     Cre_M [0.65, 1.07]  Cre_F [0.46, 0.79]
    #   Their centers (0.86, 0.625) are NOT authoritative — they are our
    #   calibration targets. The base coefficients here are then reverse-
    #   derived so the E[reserve] < 1 offset does not push the cohort median
    #   off the center.
    #
    # Design implication:
    #   ``reserve = 1.0`` no longer means "textbook typical" — it now means
    #   "slightly better than typical." The bases are chosen so the population
    #   MEDIAN lands on the ref center, not so an idealized reserve=1.0
    #   patient does. Anyone touching this must understand that the two
    #   readings diverge.
    #
    # Scope of this calibration:
    #   Applied only to analytes whose healthy-young in-band ratio fell below
    #   95% on the legacy math (Cre / Alb here; K was 99.07% and needs no
    #   change). Not a blanket refactor.
    base_cr = CREATININE_BASE_MALE if sex == "M" else CREATININE_BASE_FEMALE
    if renal > CREATININE_LOW_RENAL_THRESHOLD:
        labs["Creatinine"] = base_cr / renal
    else:
        # Low-renal slope, BNP-pattern surgical calibration (2026-06-22). The
        # earlier coefficient of 15 mapped state.renal_function=0 to Cr ~9
        # (ESRD/dialysis), inconsistent with KDIGO 3 admit Cr (~5-6) and CKD3
        # (renal~0.3) admit Cr (~2.5-3). 6.5 lands severe AKI at Cr ~5 and
        # CKD3 at Cr ~3, leaving state and clinical_course untouched (avoids
        # the master-RNG cascade documented in spec 2026-06-22-aki-dka-...).
        labs["Creatinine"] = (
            base_cr / CREATININE_LOW_RENAL_THRESHOLD
            + (CREATININE_LOW_RENAL_THRESHOLD - renal) * CREATININE_LOW_RENAL_SLOPE
        )
    labs["BUN"] = BUN_BASE_MG_DL / max(renal, BUN_RENAL_FLOOR)
    if state.volume_status < BUN_ELEVATION_THRESHOLD:
        labs["BUN"] *= 1.0 + abs(state.volume_status) * BUN_VOLUME_LIFT_SCALE
    # Placeholder from the renal state; ``true_labs.patient_true_labs``
    # replaces it with the country's equation on the creatinine above
    # (Issue #3019: eGFR is calculated, not measured).
    labs["eGFR"] = renal * EGFR_RENAL_SCALE
    # K: renal failure causes hyperkalemia, but not as aggressively as before
    # renal 1.0→K 4.0, renal 0.3→K 5.4, renal 0.1→K 6.0, acidosis adds;
    # potassium_status carries the insulin / fluid shift of treated DKA / HHS (Issue #4783)
    labs["K"] = clamp(
        POTASSIUM_BASE_MEQ_L
        + (1 - renal) * POTASSIUM_RENAL_SCALE
        + max(0, -ph) * POTASSIUM_ACIDOSIS_SCALE
        + state.potassium_status * POTASSIUM_STATUS_SCALE,
        POTASSIUM_MIN_MEQ_L,
        POTASSIUM_MAX_MEQ_L,
    )
    # Na driven by the dysnatremia axis (chronic HF/cirrhosis hypo, dehydration hyper, SIADH).
    # The old volume term is subsumed by the volume->sodium coupling (apply_coupling_rules).
    labs["Na"] = SODIUM_BASE_MEQ_L + state.sodium_status * SODIUM_STATUS_SCALE - (1 - renal) * SODIUM_RENAL_PENALTY
    labs["Na"] = clamp(labs["Na"], SODIUM_MIN_MEQ_L, SODIUM_MAX_MEQ_L)


def _add_cardiac_labs(
    labs: dict[str, float], state: PhysiologicalState, myocardial_injury: bool, chronic_bnp: float | None = None
) -> None:
    """BNP, troponin I and CK-MB. ``chronic_bnp`` (Issue #5327) is the stable BNP of a
    person with chronic heart failure (``chronic_bnp.chronic_bnp_level``): the rise the
    state gives above the healthy baseline is added on top of it."""
    renal = state.renal_function
    cardiac = state.cardiac_function
    # BNP reflects ventricular wall stress = volume/pressure load ON a stressed ventricle.
    # The volume term is gated by cardiac dysfunction (coupling), so volume overload only
    # elevates BNP when the heart is failing: HF (low cardiac x high volume) rises sharply,
    # uncomplicated MI (low cardiac, normal volume) stays moderate, and non-cardiac fluid
    # overload in a preserved heart (cirrhosis ascites, AKI) stays low. Deterministic
    # (state -> lab, no rng).
    #
    # Base 15.0 (Issue #430, from prior 30.0): healthy cardiac=1.0 gives
    # BNP = 15 pg/mL, centering healthy volunteers within the JP reference
    # (healthy-volunteer target). Base 30.0 exceeded the JP healthy upper bound at
    # cardiac=1.0 and forced healthy patients into a systematically elevated BNP,
    # the 4th baseline-off-center after Alb / Cre F / Troponin_I (all closed in
    # PR #427). With base 15.0, HF exacerbation (cardiac~0.27 / volume~0.56)
    # lands BNP ~500 pg/mL (moderate HF band), acute MI (cardiac~0.19 / volume~0)
    # ~75 pg/mL (below HF rule-out 100, clinically appropriate for uncomplicated
    # MI), and non-cardiac cohorts stay clearly under the 100 pg/mL rule-out
    # cutoff. Trade-off vs prior calibration: HF cohort BNP median halves — the
    # prior 800-1500 range was above typical HF-exacerbation clinical values;
    # ~500 is more representative of the moderate HF band.
    labs["BNP"] = BNP_BASELINE_PG_ML * math.exp(
        (1 - cardiac) * BNP_CARDIAC_EXP_SCALE
        + max(0.0, state.volume_status) * (1 - cardiac) * BNP_VOLUME_CARDIAC_EXP_SCALE
    )
    if chronic_bnp is not None:
        # Issue #5327: chronic level plus the acute rise. The formula alone gives a
        # compensated NYHA IV patient 26 pg/mL, a value of a person without heart failure.
        labs["BNP"] = chronic_bnp + max(0.0, labs["BNP"] - BNP_BASELINE_PG_ML)
    # Cardiac injury markers. Normal heart (cardiac≈1.0) stays negative so troponin
    # rule-outs in non-cardiac disease read normal; acute injury (MI: cardiac 0.3–0.5)
    # elevates strongly. Steep (^4) so only meaningful dysfunction lifts troponin.
    injury = 1 - cardiac
    # Troponin specificity: ANY cardiac dysfunction (sepsis, PE, AF, stroke) gives only a
    # MILD, capped type-2/demand elevation; only true myocardial necrosis (ACS, flagged by
    # the disease scenario) releases MI-level troponin. Renal impairment reduces clearance →
    # chronic mild elevation (CKD confounder). Keeps non-cardiac labs clinically coherent.
    # Issue #2903: both chronic terms start above the age-reduced reserve of a healthy
    # adult (type-2 onset, cubic renal term), so chronic elevation concentrates in heart
    # failure, CKD 4-5 and very old age instead of every adult over ~60.
    renal_tnt = (1 - renal) ** 3 * TROPONIN_RENAL_IMPAIRMENT_CUBE_SCALE
    type2_injury = max(0.0, injury - TROPONIN_TYPE2_INJURY_ONSET)
    tnt = (
        TROPONIN_BASELINE_NG_ML
        + min(type2_injury**3 * TROPONIN_TYPE2_INJURY_CUBE_SCALE, TROPONIN_TYPE2_CAP)
        + renal_tnt
    )  # type-2 (mild, ≲3 ng/mL)
    ckmb = CK_MB_BASELINE_NG_ML + min(injury**3 * CK_MB_TYPE2_INJURY_CUBE_SCALE, CK_MB_TYPE2_CAP)
    if myocardial_injury:  # ACS → primary necrosis
        tnt += injury**2 * TROPONIN_ACS_INJURY_SQ_SCALE
        ckmb += injury**2 * CK_MB_ACS_INJURY_SQ_SCALE
    labs["Troponin_I"] = tnt  # ng/mL (normal < 0.04; ACS ~10–100)
    labs["CK_MB"] = ckmb  # ng/mL (normal < 5)


def _add_hepatic_labs(labs: dict[str, float], state: PhysiologicalState, sex: str) -> None:
    """AST, ALT, T-Bil, ALP, GGT, TP and LDH."""
    hepatic = state.hepatic_function
    # Injury / cholestasis markers rise only below the healthy reserve range
    # (Issue #2125): the age-reduced reserve is not hepatocellular injury.
    hep_injury = max(0.0, HEPATIC_INJURY_FLOOR - hepatic) / HEPATIC_INJURY_FLOOR
    labs["AST"] = AST_BASELINE_U_L + hep_injury * AST_HEPATIC_SCALE
    labs["ALT"] = ALT_BASELINE_U_L + hep_injury * ALT_HEPATIC_SCALE
    labs["T_Bil"] = T_BIL_BASELINE_MG_DL + hep_injury * T_BIL_HEPATIC_SCALE
    # Issue #1073 B8: extended LFT — ALP + GGT + TP + LDH now derived so the
    # LFT panel emits all 8 components instead of silent-dropping to 2/8.
    labs["ALP"] = ALP_BASELINE_U_L + hep_injury * ALP_HEPATIC_SCALE
    _ggt_base = GGT_BASELINE_MALE_U_L if sex == "M" else GGT_BASELINE_FEMALE_U_L
    labs["GGT"] = _ggt_base + hep_injury * GGT_HEPATIC_SCALE
    labs["TP"] = max(TP_FLOOR_G_DL, TP_BASELINE_G_DL - (1 - hepatic) * TP_HEPATIC_SCALE)
    labs["LDH"] = LDH_BASELINE_U_L + hep_injury * LDH_HEPATIC_SCALE


def lipid_panel(
    sex: str,
    has_diabetes: bool,
    has_dyslipidemia: bool,
    ldl_reduction: float = 0.0,
    ldl_latent: float | None = None,
) -> dict[str, float]:
    """True TC, HDL, TG and LDL (mg/dL) of a lipid state: sex, diabetes,
    dyslipidemia and the LDL reduction of the statin and ezetimibe (Issues
    #2917, #2947). Encounter labs
    (``derive_lab_values``) and the health checkup (``patient_lipid_panel``,
    Issue #2941) both read it, so one patient has one untreated LDL.
    ``ldl_latent`` (Issue #4550) is the year's untreated LDL latent of a
    dyslipidemia patient (``longitudinal/labs/ldl_trajectory.yaml``): it
    replaces the formula's untreated LDL, and the total cholesterol is the
    Friedewald sum of it, HDL and TG/5, before the treatment reduction."""
    # Issue #1073 B8: lipid panel — TC + LDL + HDL + TG. Baseline modulated by
    # E78 (dyslipidemia chronic condition) via has_dyslipidemia flag from the
    # caller and by E11 (DM) for TG via has_diabetes.
    _dyslip = 1.0 if has_dyslipidemia else 0.0
    _dm = 1.0 if has_diabetes else 0.0
    labs: dict[str, float] = {}
    labs["TC"] = TC_BASELINE_MG_DL + _dyslip * TC_DYSLIPIDEMIA_SCALE
    _hdl_base = HDL_BASELINE_MALE_MG_DL if sex == "M" else HDL_BASELINE_FEMALE_MG_DL
    labs["HDL"] = max(20, _hdl_base - _dyslip * HDL_DYSLIPIDEMIA_SCALE)
    labs["TG"] = TG_BASELINE_MG_DL + _dyslip * TG_DYSLIPIDEMIA_SCALE + _dm * TG_DIABETES_SCALE
    # C5 / Issue #1091: LDL derived via Friedewald equation so it stays
    # internally consistent with TC / HDL / TG. Valid for TG < 400 mg/dL;
    # for higher TG the equation breaks down and a real lab would order a
    # direct measurement (LOINC 18262-6). The pre-C5 independent-formula
    # path is retained here as the fallback for that > 400 mg/dL case so
    # LDL is never absent when the panel would otherwise emit it.
    if labs["TG"] < 400:
        labs["LDL"] = max(30.0, labs["TC"] - labs["HDL"] - labs["TG"] / 5)
    else:
        labs["LDL"] = max(30.0, LDL_BASELINE_MG_DL + _dyslip * LDL_DYSLIPIDEMIA_SCALE)
    if ldl_latent is not None and has_dyslipidemia:
        labs["LDL"] = float(ldl_latent)
        labs["TC"] = labs["LDL"] + labs["HDL"] + labs["TG"] / 5
    # Issues #2917, #2947: the statin (2018 ACC/AHA Table 3 by intensity) and
    # ezetimibe remove ``ldl_reduction`` of the untreated LDL; total
    # cholesterol falls by the same mg/dL, so the Friedewald identity holds.
    treated = statin_treated_ldl(labs["LDL"], ldl_reduction)
    labs["TC"] -= labs["LDL"] - treated
    labs["LDL"] = treated
    return labs


def patient_lipid_panel(patient: Any, when: Any = None) -> dict[str, float]:
    """True lipid panel of ``patient`` from its home medications: the lipid
    state ``patient_true_labs`` passes to ``derive_lab_values`` (sex, the
    diabetes and dyslipidemia value sets, ``medication_flags_from_context``,
    the LDL latent of the year of ``when``, Issue #4550), for a measurement
    outside an encounter (the health checkup, Issue #2941). Draws no
    randomness."""
    return lipid_panel(
        str(getattr(patient, "sex", "") or ""),
        has_condition(patient, "diabetes"),
        has_condition(patient, "dyslipidemia"),
        float(medication_flags_from_context(patient)["ldl_reduction"]),
        ldl_latent_at(patient, when) if when is not None else None,
    )


def ldl_latent_at(patient: Any, when: Any) -> float | None:
    """The untreated LDL latent (mg/dL) of ``patient`` in the year of
    ``when`` (Issue #4550; ``longitudinal.latent_at``), ``None`` without
    one."""
    from clinosim.modules.longitudinal.engine import latent_at

    return latent_at(patient, when, "ldl")


def _add_pt_inr(
    labs: dict[str, float],
    state: PhysiologicalState,
    on_warfarin: bool,
    warfarin_effect: float = 1.0,
    warfarin_target: float | None = None,
) -> None:
    """PT-INR. ``warfarin_effect`` (Issues #4178, #4274) is the share of
    warfarin's effect on the day (rising over the onset after a start, 1.0 at
    steady state, falling over the washout after a stop): the INR lies that
    share of the way from the patient's off-warfarin value to the on-warfarin
    value. ``warfarin_target`` (Issue #5141) is the INR the patient is managed to, the middle of
    their therapeutic range; ``None`` keeps the default ``PT_INR_WARFARIN_TARGET_CENTER``."""
    hepatic = state.hepatic_function
    # PT_INR: hepatic (cirrhosis factor depletion) + coagulation_status (DIC
    # consumption) drive baseline; therapeutic warfarin overrides to target
    # the 2.0-3.0 clinical band. AC + comorbidity (DIC, cirrhosis) compounds
    # bleeding risk in real practice, so base perturbation is added on top of
    # the therapeutic center at reduced gain (x0.5).
    # BNP-pattern surgical (AD-57): state untouched, formula-only change.
    # on_warfarin sourced from
    # medication_flags_from_context (sibling of scenario_flags_from_protocol).
    # Issue #2227: the hepatic term counts only liver injury below
    # HEPATIC_INJURY_FLOOR, as for the other liver markers. ``hepatic`` starts
    # at the patient's reserve (about 0.7-0.95 by age), so the former
    # ``(1 - hepatic)`` term put healthy elderly patients at INR 1.3-1.6.
    hep_synthetic_loss = max(0.0, HEPATIC_INJURY_FLOOR - hepatic) / HEPATIC_INJURY_FLOOR
    base_inr = (
        PT_INR_BASELINE
        + hep_synthetic_loss * PT_INR_HEPATIC_SCALE
        + state.coagulation_status * PT_INR_COAGULATION_SCALE
    )
    if on_warfarin:
        center = PT_INR_WARFARIN_TARGET_CENTER if warfarin_target is None else warfarin_target
        on_inr = center + (base_inr - PT_INR_BASELINE) * PT_INR_WARFARIN_BASE_GAIN
        # A full effect keeps the on-warfarin value bit for bit.
        labs["PT_INR"] = on_inr if warfarin_effect >= 1.0 else base_inr + warfarin_effect * (on_inr - base_inr)
    else:
        labs["PT_INR"] = base_inr


def _add_blood_count_labs(labs: dict[str, float], state: PhysiologicalState, sex: str) -> None:
    """Hb, Hct and platelets."""
    anemia = state.anemia_level
    base_hb = HB_BASELINE_MALE_G_DL if sex == "M" else HB_BASELINE_FEMALE_G_DL
    if state.on_maintenance_dialysis:
        # Issue #4674: the erythropoiesis-stimulating agent manages a dialysis
        # patient's hemoglobin to one target range for either sex, so the
        # chronic lift is the one that puts this sex at the registry mean, not
        # the sex-averaged lift held in anemia_level (acute anemia stays added).
        rules = load_ckd_anemia_rules()
        sex_lift = (1.0 - rules.maintenance_dialysis_hb_g_dl / base_hb) / HB_ANEMIA_SCALE
        anemia += sex_lift - rules.maintenance_dialysis_lift
    labs["Hb"] = max(HB_FLOOR_G_DL, base_hb * (1 - anemia * HB_ANEMIA_SCALE))
    labs["Hct"] = labs["Hb"] * HCT_HB_RATIO
    labs["Plt"] = max(PLT_FLOOR, PLT_BASELINE - state.coagulation_status * PLT_COAGULATION_SCALE)


def _add_differential_counts(
    labs: dict[str, float],
    state: PhysiologicalState,
    hai_inflammation_lift: float,
    marrow_suppression: MarrowSuppression | None,
) -> None:
    """The absolute neutrophil count (the white-cell count times the neutrophil share, Issue #4688)
    and the chemotherapy effect on the counts (Issue #4687): the neutrophils fall by the
    suppression's neutrophil factor, the other white cells by that factor to its exponent (the
    white-cell count is their sum), the platelets by the platelet factor."""
    neutrophils = labs["WBC"] * neutrophil_fraction(min(1.0, state.inflammation_level + hai_inflammation_lift))
    if marrow_suppression is not None:
        others = (labs["WBC"] - neutrophils) * marrow_suppression.neutrophil**marrow_suppression.non_neutrophil_exponent
        neutrophils *= marrow_suppression.neutrophil
        labs["WBC"] = others + neutrophils
        labs["Plt"] = max(PLT_FLOOR, labs["Plt"] * marrow_suppression.platelet)
    labs["ANC"] = neutrophils


def _add_coagulation_labs(labs: dict[str, float], state: PhysiologicalState, age: int, causes_vte: bool) -> None:
    """APTT, PT (from PT-INR), fibrinogen and D-dimer."""
    infl = state.inflammation_level
    # --- Coagulation panel (LOINC 24373-3 components + Fibrinogen adjunct) ---
    # APTT (activated partial thromboplastin time, seconds). Normal 25-35;
    # DIC 60-100+. Intrinsic-pathway sensitive; coagulation_status proxies
    # DIC + hepatic factor depletion already aggregated upstream by
    # apply_coupling_rules. State-unchanged formula per AD-57 BNP-pattern
    # surgical; no new PhysiologicalState field.
    labs["APTT"] = clamp(
        APTT_BASELINE_SEC + state.coagulation_status * APTT_COAGULATION_SCALE,
        APTT_PHYSIOLOGIC_MIN_SEC,
        APTT_PHYSIOLOGIC_MAX_SEC,
    )

    # PT (prothrombin time, seconds). Mathematically tied to PT_INR via
    # INR = (PT / normal_PT)^ISI; with ISI ≈ 1.0 and normal_PT ≈ 12 s,
    # PT ≈ 12 * PT_INR. Derived FROM PT_INR (not in parallel) so the two
    # never numerically disagree.
    labs["PT"] = clamp(PT_ISI_FALLBACK_NORMAL_SEC * labs["PT_INR"], PT_PHYSIOLOGIC_MIN_SEC, PT_PHYSIOLOGIC_MAX_SEC)

    # Fibrinogen (mg/dL). Biphasic: acute-phase reactant (inflammation ↑↑)
    # AND consumed in DIC (coagulation_status ↑↑). Healthy baseline 200-400.
    # Sepsis without DIC: rises to ~510 (acute-phase). Sepsis WITH DIC:
    # consumption outpaces acute-phase and Fibrinogen falls below 350 (the
    # DIC-trending signal clinicians look for). Floor 50 mg/dL (laboratory
    # detection floor; clinically <100 indicates severe consumptive coagulopathy).
    # Panel-external: LOINC 24373-3 Coag panel covers PT/PT_INR/APTT only;
    # Fibrinogen 3255-7 emits as an individual Observation.
    labs["Fibrinogen"] = clamp(
        FIBRINOGEN_BASELINE_MG_DL
        + infl * FIBRINOGEN_INFLAMMATION_SCALE
        - state.coagulation_status * FIBRINOGEN_COAGULATION_CONSUMPTION_SCALE,
        MIN_FIBRINOGEN_PHYSIOLOGIC,
        MAX_FIBRINOGEN_PHYSIOLOGIC,
    )

    # D-dimer (ug/mL FEU). Baseline 0.3 + age-adjustment (well-documented
    # +0.005 / year above 50) + inflammation contribution (sepsis lifts
    # modestly, non-VTE-specific) + coagulation_status (DIC/fibrinolysis
    # lifts further). The decisive signal is `causes_vte`: PE/DVT/embolic
    # stroke push D-dimer to clinically positive 5-20 ug/mL territory.
    # Clamp floor 0.15 (laboratory detection floor), ceiling 20 (assay
    # upper limit). AD-57 BNP-pattern surgical: scenario flag is the
    # input, no state mutation, no master-RNG draw.
    age_factor = max(0.0, age - D_DIMER_AGE_ADJUST_MIN_AGE) * D_DIMER_AGE_ADJUST_SCALE
    d_dimer = (
        D_DIMER_BASELINE
        + age_factor
        + infl * D_DIMER_INFLAMMATION_SCALE
        + state.coagulation_status * D_DIMER_COAGULATION_SCALE
        + (D_DIMER_VTE_LIFT if causes_vte else 0.0)
    )
    labs["D_dimer"] = clamp(d_dimer, MIN_D_DIMER_PHYSIOLOGIC, MAX_D_DIMER_PHYSIOLOGIC)


def _add_perfusion_labs(labs: dict[str, float], state: PhysiologicalState) -> None:
    """Lactate, from the acute perfusion deficit (Issue #3962).

    The deficit is the drop of ``perfusion_status`` below the patient's chronic
    baseline, as a fraction of that baseline: a stable chronic patient has the
    baseline lactate, it rises with an acute deficit, returns when the deficit
    resolves, and reaches ``LACTATE_BASELINE_MMOL_L + LACTATE_PERFUSION_SCALE`` at
    zero perfusion whatever the baseline.
    """
    labs["Lactate"] = LACTATE_BASELINE_MMOL_L + lactate_perfusion_deficit(state) * LACTATE_PERFUSION_SCALE


def _add_blood_gas_labs(labs: dict[str, float], state: PhysiologicalState, sao2_pct: float | None = None) -> None:
    """HCO3, pCO2, pH and pO2. ``sao2_pct`` (Issue #3649) is the arterial
    saturation on supplemental oxygen when the patient is on oxygen at the time
    of the draw; the pO2 follows it instead of the room-air saturation."""
    # Issue #3830: a renal replacement session corrects the metabolic disturbance.
    ph = _dialysis_adjusted(
        state.ph_status, 0.0, state.dialysis_clearance * (1.0 - clamp(state.respiratory_fraction, 0.0, 1.0))
    )
    # `ph` is the acid-base disturbance magnitude (neg = acidemia); respiratory_fraction
    # routes it between the metabolic (bicarbonate) and respiratory (CO2) axes. pH then
    # follows Henderson-Hasselbalch on the resulting HCO3/pCO2, with partial compensation
    # by the opposing system — so DKA shows Kussmaul (low pCO2) and chronic COPD shows a
    # raised, compensating HCO3 rather than both moving the same way off one axis.
    rf = clamp(state.respiratory_fraction, 0.0, 1.0)
    mf = 1.0 - rf
    # Metabolic-axis gain, BNP-pattern surgical calibration (2026-06-22). 24 left
    # DKA moderate (ph_status=-0.35) at HCO3 ~15.6, outside the ADA moderate band
    # (10-15). 31 lands moderate DKA at HCO3 ~13 (mid-band) and severe DKA at <10,
    # while CKD chronic (ph_status~-0.10) drops only from 21.6 to 20.9. state is
    # unchanged. Spec: docs/history/specs-archive/2026-06-22-aki-dka-surgical-calibration-design.md
    hco3 = HCO3_BASELINE_MEQ_L + ph * mf * HCO3_METABOLIC_GAIN  # metabolic load drives bicarbonate
    pco2 = PCO2_BASELINE_MMHG - ph * rf * PCO2_RESPIRATORY_GAIN  # respiratory load drives CO2 (acidosis → retention)
    if mf > 0.0 and ph != 0.0:
        # Respiratory compensation for a metabolic disturbance (Winter's formula, ~80%).
        winters_pco2 = PCO2_WINTERS_HCO3_COEFF * hco3 + PCO2_WINTERS_INTERCEPT
        pco2 += PCO2_WINTERS_COMPENSATION_RATIO * (winters_pco2 - PCO2_BASELINE_MMHG)
    if rf > 0.0 and ph != 0.0:
        # Renal (metabolic) compensation for a respiratory disturbance (~0.35 mEq/mmHg).
        hco3 += HCO3_RENAL_COMPENSATION_RATIO * (pco2 - PCO2_BASELINE_MMHG)
    # Hypoxic hyperventilation lowers pCO2 except in CO2 retainers (Issue #2088).
    pco2 -= state.oxygenation_impairment * mf * PCO2_HYPOXIC_HYPERVENTILATION_MMHG
    pco2 = clamp(pco2, MIN_PCO2_CLAMP, MAX_PCO2_CLAMP)
    hco3 = clamp(hco3, MIN_HCO3_CLAMP, MAX_HCO3_CLAMP)
    labs["HCO3"] = hco3
    labs["pCO2"] = pco2
    labs["pH"] = clamp(
        PH_HENDERSON_HASSELBALCH_CONSTANT + math.log10(hco3 / (PH_HENDERSON_PCO2_COEFF * pco2)),
        MIN_PH_CLAMP,
        MAX_PH_CLAMP,
    )
    # pO2 from the same room-air saturation the SpO2 vital uses, inverted through
    # the oxyhemoglobin dissociation curve, so SpO2 and pO2 agree (Issue #2088).
    # On supplemental oxygen the caller passes the saturation the oxygen state
    # gives, so the blood gas and the oximeter describe the same patient (Issue #3649).
    saturation = sao2_pct if sao2_pct is not None else room_air_saturation(state, LAB_REFERENCE_SAO2_PCT)
    labs["pO2"] = clamp(po2_from_saturation(saturation), MIN_PO2_CLAMP, MAX_PO2_CLAMP)  # mm[Hg]


def _add_electrolyte_labs(labs: dict[str, float], state: PhysiologicalState) -> None:
    """Cl (from Na and HCO3) and total Ca."""
    # Cl reflects (a) Na linkage (electroneutrality) and (b) HCO3 reciprocity:
    # in non-AG metabolic acidosis (diarrhea, RTA) Cl absorbs the HCO3 deficit
    # 1:1 (hyperchloremic), while in high-AG acidosis (DKA, sepsis, uremia) the
    # unmeasured anion (ketone/lactate/SO4/PO4) absorbs it and Cl stays near
    # normal. The anion_gap_status axis routes between the two regimes. The
    # axis does NOT mutate ph/HCO3/pCO2 or feed back into any state variable.
    base_cl = CL_BASELINE_MEQ_L + state.sodium_status * CL_SODIUM_LINKAGE_SCALE
    hco3_deficit = max(0.0, CL_HCO3_DEFICIT_REFERENCE - labs["HCO3"])
    non_ag_fraction = clamp(1.0 - state.anion_gap_status, 0.0, MAX_CL_NON_AG_RATIO)
    labs["Cl"] = clamp(base_cl + hco3_deficit * non_ag_fraction, MIN_CL_CLAMP, MAX_CL_CLAMP)
    # Total Ca — the lab-standard report (JLAC10 3H030 / LOINC 17861-6).
    # Corrected Ca and ionized Ca (iCa) are physician-side computations from a
    # second sample and not modelled here. Multi-axis linear coupling:
    # sepsis (inflammation), CKD (renal), liver failure (hepatic) drop Ca;
    # mild dehydration (high Na) lifts it slightly.
    ca = (
        CA_BASELINE_MG_DL
        - state.inflammation_level * CA_INFLAMMATION_SCALE
        - (1.0 - state.renal_function) * CA_RENAL_SCALE
        - (1.0 - state.hepatic_function) * CA_HEPATIC_SCALE
        + state.sodium_status * CA_SODIUM_LIFT
    )
    labs["Ca"] = clamp(ca, MIN_CA_CLAMP, MAX_CA_CLAMP)
    # Issue #2687: total CO2 is bicarbonate plus dissolved CO2; phosphate and
    # magnesium accumulate as renal excretion falls.
    labs["CO2"] = labs["HCO3"] + CO2_DISSOLVED_PER_MMHG * labs["pCO2"]
    labs["Phosphate"] = clamp(
        PHOSPHATE_BASELINE_MG_DL + (1.0 - state.renal_function) * PHOSPHATE_RENAL_SCALE, *PHOSPHATE_CLAMP
    )
    labs["Mg"] = clamp(MG_BASELINE_MG_DL + (1.0 - state.renal_function) * MG_RENAL_SCALE, *MG_CLAMP)


def _add_glucose(
    labs: dict[str, float],
    state: PhysiologicalState,
    has_diabetes: bool,
    hour: int,
    hba1c_latent: float | None = None,
) -> None:
    """Glucose: diabetes baseline, acute glycemic drive, stress and meals.

    A diabetic's baseline (fasting) glucose follows the glycemic control: the
    protocol's forced control (DKA / HHS) first, else the control whose HbA1c is
    the patient's HbA1c latent (Issue #4547), else ``GLYCEMIC_CONTROL_DEFAULT``.
    """
    infl = state.inflammation_level
    is_diabetic = has_diabetes or state.glycemic_control is not None
    if state.glycemic_control is not None:
        gc = state.glycemic_control
    elif hba1c_latent is not None:
        gc = glycemic_control_from_hba1c(hba1c_latent)
    else:
        gc = GLYCEMIC_CONTROL_DEFAULT
    if is_diabetic:
        base_glu = GLU_DM_BEST + (1.0 - clamp(gc, 0.0, 1.0)) * GLU_DM_SPAN
    else:
        base_glu = GLU_NONDM_BASELINE_MG_DL
    # Acute glycemic drive (DKA/HHS push glucose_status up; insulin therapy lowers it).
    gs = state.glucose_status
    if gs >= 0:
        base_glu += gs * GLU_HYPERGLYCEMIA_SCALE  # hyperglycemia: gs 0.6 ≈ +300 (DKA 300-500 range)
    else:
        base_glu += gs * GLU_HYPOGLYCEMIA_SCALE  # hypoglycemia: gs -0.5 ≈ -27
    labs["Glucose"] = base_glu
    labs["Glucose"] += infl * GLU_STRESS_INFLAMMATION_LIFT  # stress hyperglycemia
    # Postprandial rise: meals ~8h, 12h, 18h → peak 1-2h after
    # Fasting (early morning 04-07): lowest
    postprandial = 0.0
    if MIN_GLU_POSTPRANDIAL_BREAKFAST_HOUR <= hour <= MAX_GLU_POSTPRANDIAL_BREAKFAST_HOUR:  # post-breakfast
        postprandial = GLU_POSTPRANDIAL_BREAKFAST_LIFT
    elif MIN_GLU_POSTPRANDIAL_LUNCH_HOUR <= hour <= MAX_GLU_POSTPRANDIAL_LUNCH_HOUR:  # post-lunch
        postprandial = GLU_POSTPRANDIAL_LUNCH_LIFT
    elif MIN_GLU_POSTPRANDIAL_DINNER_HOUR <= hour <= MAX_GLU_POSTPRANDIAL_DINNER_HOUR:  # post-dinner
        postprandial = GLU_POSTPRANDIAL_DINNER_LIFT
    labs["Glucose"] += postprandial
    labs["Glucose"] = clamp(labs["Glucose"], MIN_GLU_CLAMP, MAX_GLU_CLAMP)  # physiological bounds


def _add_hba1c(
    labs: dict[str, float],
    state: PhysiologicalState,
    age: int,
    has_diabetes: bool,
    rng: np.random.Generator | None,
    hba1c_latent: float | None,
) -> None:
    """HbA1c: the longitudinal latent plus measurement noise, else derived from glycemic control."""
    is_diabetic = has_diabetes or state.glycemic_control is not None
    gc = state.glycemic_control if state.glycemic_control is not None else GLYCEMIC_CONTROL_DEFAULT
    if hba1c_latent is not None and is_diabetic:
        # Longitudinal: per-year AR(1) latent + per-encounter
        # measurement-noise overlay (sigma 0.20 % per hba1c_trajectory.yaml).
        # Overrides any state.glycemic_control contribution.
        noise = float(rng.standard_normal()) * HBA1C_MEASUREMENT_NOISE_SD if rng is not None else 0.0
        labs["HbA1c"] = clamp(hba1c_latent + noise, MIN_HBA1C_CLAMP, MAX_HBA1C_CLAMP)
    elif is_diabetic:
        # Protocol override path (state.glycemic_control set by
        # inpatient.py from protocol.chronic_glycemic_control) or
        # legacy fallback when no longitudinal latent is available.
        labs["HbA1c"] = hba1c_from_glycemic_control(gc)
    else:
        labs["HbA1c"] = HBA1C_NONDM_BASE + max(0, age - MIN_HBA1C_NONDM_AGE) * HBA1C_NONDM_AGE_SCALE_LAB


def _apply_wbc_circadian(labs: dict[str, float], hour: int) -> None:
    """WBC diurnal variation (±10%, nadir ~04:00, peak ~16:00)."""
    # Nadir ~04:00, peak ~16:00
    wbc_circadian = 1.0 + WBC_CIRCADIAN_AMPLITUDE * (
        -math.cos((hour - WBC_CIRCADIAN_HOUR_OFFSET) * math.pi / WBC_CIRCADIAN_HOUR_PERIOD)
    )
    labs["WBC"] *= wbc_circadian


def derive_lab_values(
    state: PhysiologicalState,
    sex: str,
    age: int,
    has_diabetes: bool = False,
    rng: np.random.Generator | None = None,
    hour: int = 6,
    myocardial_injury: bool = False,
    causes_vte: bool = False,
    on_warfarin: bool = False,
    warfarin_effect: float = 1.0,
    warfarin_target: float | None = None,
    hai_inflammation_lift: float = 0.0,
    has_dyslipidemia: bool = False,
    hba1c_latent: float | None = None,
    ldl_reduction: float = 0.0,
    sao2_pct: float | None = None,
    ldl_latent: float | None = None,
    marrow_suppression: MarrowSuppression | None = None,
    chronic_bnp: float | None = None,
) -> dict[str, float]:
    """Derive lab values from physiological state. Returns 'true' values before noise.

    ``chronic_bnp`` (Issue #5327) is the stable BNP of a person with chronic heart failure
    (:func:`clinosim.modules.physiology.chronic_bnp.chronic_bnp_level`); ``None`` for anyone else.

    ``marrow_suppression`` (Issue #4687) is the chemotherapy effect of the visit's cycle day:
    the neutrophils, the other white cells and the platelets fall by its factors
    (:func:`_add_differential_counts`).

    ``hba1c_latent`` (longitudinal subsystem): the
    per-year HbA1c value read from ``person.longitudinal_history`` via
    ``clinosim.modules.longitudinal.engine.state_at``. When provided,
    this overrides the ``glycemic_control``-derived HbA1c computation
    at the emit site below; a per-encounter measurement-noise overlay
    (sigma 0.20 %) is applied through ``rng``. When ``None``, the
    emit falls back to the ``state.glycemic_control`` protocol-override
    path (DKA / HHS forced metabolic context) and the non-DM default.
    ``ldl_latent`` (Issue #4550) is the year's untreated LDL latent, passed
    to :func:`lipid_panel`.
    """
    labs: dict[str, float] = {}
    _add_inflammation_labs(labs, state, hai_inflammation_lift)
    _add_renal_labs(labs, state, sex)
    _add_cardiac_labs(labs, state, myocardial_injury, chronic_bnp)
    _add_hepatic_labs(labs, state, sex)
    labs.update(lipid_panel(sex, has_diabetes, has_dyslipidemia, ldl_reduction, ldl_latent))
    _add_pt_inr(labs, state, on_warfarin, warfarin_effect, warfarin_target)
    _add_blood_count_labs(labs, state, sex)
    _add_coagulation_labs(labs, state, age, causes_vte)
    _add_perfusion_labs(labs, state)
    _add_blood_gas_labs(labs, state, sao2_pct)
    _add_electrolyte_labs(labs, state)
    _add_glucose(labs, state, has_diabetes, hour, hba1c_latent)
    # The only random draw (HbA1c measurement noise).
    _add_hba1c(labs, state, age, has_diabetes, rng, hba1c_latent)
    _apply_wbc_circadian(labs, hour)
    _apply_pediatric_scaling(labs, age, sex)
    _add_differential_counts(labs, state, hai_inflammation_lift, marrow_suppression)
    return labs


def baseline_creatinine(patient: Any) -> float | None:
    """The patient's home serum creatinine (mg/dL, Issue #4179): the true
    creatinine of the chronic baseline state (``initialize_state``: the renal
    reserve and the chronic conditions, before an acute illness), the value an
    outpatient chemistry of the patient is drawn around. Read when an order's
    renal dose is decided before any creatinine of the stay has been
    resulted. ``None`` without a physiological profile. Draws nothing."""
    profile = getattr(patient, "physiological_profile", None)
    if profile is None:
        return None
    return chronic_creatinine(
        profile,
        list(getattr(patient, "chronic_conditions", None) or []),
        str(getattr(patient, "sex", "")),
        int(getattr(patient, "age", 0) or 0),
    )


def chronic_creatinine(
    profile: PatientPhysiologicalProfile, conditions: list[ChronicCondition], sex: str, age: int
) -> float:
    """The true serum creatinine (mg/dL) of the chronic baseline state of a person with
    ``profile`` and ``conditions`` (``initialize_state``, before an acute illness). It rises as
    ``profile.renal_reserve`` falls. Draws nothing."""
    state = initialize_state(profile, conditions)
    labs: dict[str, float] = {}
    _add_renal_labs(labs, state, sex)
    _apply_pediatric_scaling(labs, age, sex)
    return labs["Creatinine"]


def pediatric_lab_scale(lab_name: str, age: int | None, sex: str) -> float:
    """Factor from the adult to the child's true value of ``lab_name``
    (Issue #2872): pediatric interval midpoint / adult center, or 1.0 when
    no pediatric interval covers the age or the analyte is not scaled."""
    from clinosim.modules.observation.pediatric_ranges import pediatric_lab_center

    adult = PEDIATRIC_LAB_ADULT_CENTERS.get(lab_name)
    if adult is None:
        return 1.0
    center = pediatric_lab_center(lab_name, age, sex)
    if center is None:
        return 1.0
    return center / adult.get(sex, adult["F"])


def _apply_pediatric_scaling(labs: dict[str, float], age: int, sex: str) -> None:
    """A child's creatinine, Hb (and Hct with it), WBC and ALP centre on the
    interval for their age instead of the adult value."""
    for lab_name in PEDIATRIC_LAB_ADULT_CENTERS:
        scale = pediatric_lab_scale(lab_name, age, sex)
        if scale != 1.0 and lab_name in labs:
            labs[lab_name] *= scale
            if lab_name == "Hb":
                labs["Hct"] = labs["Hb"] * HCT_HB_RATIO


# ---------------------------------------------------------------------------
# Vital signs derivation
# ---------------------------------------------------------------------------


def rr_clamp_max(age_months: int | None) -> float:
    """Highest respiratory rate the generator allows at ``age_months``
    (Issue #2926): the pediatric ceiling for a young child, else the adult
    ``MAX_RR_CLAMP`` (also when the age is unknown)."""
    from clinosim.modules.observation.pediatric_ranges import pediatric_vital_max

    ceiling = pediatric_vital_max("respiratory_rate", age_months)
    return MAX_RR_CLAMP if ceiling is None else ceiling


def _baseline_at_age(baseline: BaselineVitals, vital: str, age_months: int | None) -> float:
    """A child's baseline ``vital`` (heart / respiratory rate) at the age of
    this measurement, at the child's own centile (Issue #2988); the stored
    baseline for an adult or when the age is unknown."""
    from clinosim.modules.observation.pediatric_ranges import carry_vital_centile

    value = float(getattr(baseline, vital))
    carried = carry_vital_centile(vital, value, getattr(baseline, "reference_age_months", None), age_months)
    return value if carried is None else carried


def derive_vital_signs(
    state: PhysiologicalState,
    baseline: BaselineVitals,
    timestamp: datetime,
    *,
    age_months: int | None = None,
    pulmonary_inflammation: bool = True,
    ventricular_rate: float | None = None,
) -> dict[str, float]:
    """Derive vital signs from physiological state + baseline.

    ``age_months`` (completed months at ``timestamp``) selects the
    age-dependent respiratory-rate ceiling; ``None`` keeps the adult one.
    ``pulmonary_inflammation`` is passed to :func:`room_air_saturation`.
    ``ventricular_rate`` (beats/min) is the ventricular response of an
    arrhythmia such as atrial fibrillation (Issue #3274,
    ``observation.ventricular_rate``); the heart rate is the higher of it and
    the physiology-derived rate."""
    infl = state.inflammation_level
    # Issue #4539: an acute reader — the chronic perfusion shortfall is not
    # counted again on top of the baseline vitals.
    perf = perfusion_acute_reading(state)
    vol = state.volume_status
    # Sympathetic drive: direct activation plus part of the pain response.
    acute_pain = max(0.0, state.pain_level - PAIN_SYMPATHETIC_THRESHOLD)
    symp = clamp(state.sympathetic_activation + acute_pain * PAIN_SYMPATHETIC_WEIGHT, 0.0, 1.0)
    oxy = state.oxygenation_impairment

    # Temperature: inflammation + circadian
    hour = timestamp.hour
    circadian = TEMPERATURE_CIRCADIAN_SCALE * (
        -math.cos((hour - TEMPERATURE_CIRCADIAN_HOUR_OFFSET) * math.pi / TEMPERATURE_CIRCADIAN_HOUR_PERIOD)
    )
    # Issue #3818: below the knee the lift grows with the square of
    # inflammation, so a near-normal CRP is not a low-grade fever.
    lift_infl = infl if infl >= TEMPERATURE_INFLAMMATION_KNEE else infl * infl / TEMPERATURE_INFLAMMATION_KNEE
    temperature = baseline.temperature + lift_infl * TEMPERATURE_INFLAMMATION_SCALE + circadian
    if symp:
        temperature += symp * SYMPATHETIC_TEMPERATURE_SCALE
    temperature = clamp(temperature, MIN_TEMPERATURE_CLAMP, MAX_TEMPERATURE_CLAMP)

    # Heart rate
    temp_effect = max(0, (temperature - HR_FEVER_REFERENCE_TEMP_C)) * HR_TEMPERATURE_SCALE
    perfusion_effect = max(0, (1.0 - perf)) * HR_PERFUSION_SCALE
    anemia_effect = state.anemia_level * HR_ANEMIA_SCALE
    hypovolemia_effect = max(0.0, -vol) * HR_HYPOVOLEMIA_SCALE
    hr = (
        _baseline_at_age(baseline, "heart_rate", age_months)
        + temp_effect
        + perfusion_effect
        + anemia_effect
        + hypovolemia_effect
    )
    if symp:
        hr += symp * SYMPATHETIC_HR_SCALE
    if oxy:
        hr += oxy * OXYGENATION_HR_SCALE
    if ventricular_rate is not None:
        hr = max(hr, ventricular_rate)
    hr = clamp(hr, MIN_HR_CLAMP, MAX_HR_CLAMP)

    # Blood pressure
    # Distributive (vasodilatory) hypotension: severe systemic inflammation lowers
    # BP — the mechanism of septic shock. Applied here, at the displayed vital, so
    # it does NOT mutate perfusion_status (which feeds the clinical-course /
    # complication / LOS / mortality draws); that keeps the course unchanged while
    # still producing hypotension coherent with the already-elevated sepsis labs.
    distributive_drop = max(0.0, infl - DISTRIBUTIVE_THRESHOLD) * DISTRIBUTIVE_SBP_COEFF
    # Low-output hypotension: below the shock knee the pressure falls faster than the linear term.
    low_output_drop = max(0.0, BP_SBP_SHOCK_PERFUSION_KNEE - perf) * BP_SBP_SHOCK_PERFUSION_SCALE
    sbp: float = (
        baseline.systolic_bp
        + vol * BP_SBP_VOLUME_SCALE
        - (1 - perf) * BP_SBP_PERFUSION_SCALE
        - distributive_drop
        - low_output_drop
    )
    if symp:
        sbp += symp * SYMPATHETIC_SBP_SCALE
    sbp = clamp(sbp, MIN_BP_SBP_CLAMP, MAX_BP_SBP_CLAMP)
    dbp: float = (
        baseline.diastolic_bp
        + vol * BP_DBP_VOLUME_SCALE
        - (1 - perf) * BP_DBP_PERFUSION_SCALE
        - max(0.0, BP_SBP_SHOCK_PERFUSION_KNEE - perf) * BP_DBP_SHOCK_PERFUSION_SCALE
        - distributive_drop * BP_DBP_DISTRIBUTIVE_RATIO
    )
    if symp:
        dbp += symp * SYMPATHETIC_DBP_SCALE
    dbp = clamp(dbp, MIN_BP_DBP_CLAMP, MAX_BP_DBP_CLAMP)

    # Respiratory rate
    rr: float = _baseline_at_age(baseline, "respiratory_rate", age_months)
    rr += max(0, -state.ph_status) * RR_PH_ACIDOSIS_SCALE
    rr += infl * RR_INFLAMMATION_SCALE
    if vol > RR_VOLUME_OVERLOAD_THRESHOLD:
        rr += (vol - RR_VOLUME_OVERLOAD_THRESHOLD) * RR_VOLUME_OVERLOAD_SCALE
    if symp:
        rr += symp * SYMPATHETIC_RR_SCALE
    if oxy:
        rr += oxy * OXYGENATION_RR_SCALE
    if state.respiratory_depression:
        rr -= state.respiratory_depression * RESPIRATORY_DEPRESSION_RR_SCALE
    rr = clamp(rr, MIN_RR_CLAMP, rr_clamp_max(age_months))

    # SpO2
    spo2 = room_air_saturation(state, baseline.spo2, pulmonary_inflammation=pulmonary_inflammation)

    return {
        "temperature": round(temperature, 1),
        "heart_rate": int(hr),
        "systolic_bp": int(sbp),
        "diastolic_bp": int(dbp),
        "respiratory_rate": int(rr),
        "spo2": round(spo2, 1),
    }


_OBSERVED_VITAL_CLAMPS: dict[str, tuple[float, float]] = {
    "temperature": (MIN_TEMPERATURE_CLAMP, MAX_TEMPERATURE_CLAMP),
    "heart_rate": (MIN_HR_CLAMP, MAX_HR_CLAMP),
    "systolic_bp": (MIN_BP_SBP_CLAMP, MAX_BP_SBP_CLAMP),
    "diastolic_bp": (MIN_BP_DBP_CLAMP, MAX_BP_DBP_CLAMP),
    "respiratory_rate": (MIN_RR_CLAMP, MAX_RR_CLAMP),
    "spo2": (MIN_OBSERVED_SPO2_CLAMP, MAX_OBSERVED_SPO2_CLAMP),
}


def derive_observed_vitals(
    state: PhysiologicalState,
    baseline: BaselineVitals,
    timestamp: datetime,
    rng: np.random.Generator,
    *,
    age_months: int | None = None,
    pulmonary_inflammation: bool = True,
    ventricular_rate: float | None = None,
) -> dict[str, float]:
    """Physiology-derived vitals + realistic measurement noise.

    Single derivation path shared by inpatient, ED, and outpatient (AD-57): the true
    vitals come from the hidden physiological state, then per-measurement Gaussian noise
    models device/observer variation. Every field is re-clamped to its physiological
    range after noise so that outlier draws (e.g. RR floor 8 with SD=2 negative tail)
    cannot cross into non-physiological territory (Issue #1040 — agonal RR 3-5 on
    non-terminal patients). The respiratory-rate ceiling follows ``age_months``
    (Issue #2926, see :func:`derive_vital_signs`); only the bound moves, the
    draws are the same. ``pulmonary_inflammation`` is passed to
    :func:`room_air_saturation` (Issue #2987). ``ventricular_rate`` is passed
    to :func:`derive_vital_signs` (Issue #3274); the draws are the same.
    """
    raw = derive_vital_signs(
        state,
        baseline,
        timestamp,
        age_months=age_months,
        pulmonary_inflammation=pulmonary_inflammation,
        ventricular_rate=ventricular_rate,
    )
    for key in raw:
        noise_sd = OBSERVED_TEMPERATURE_NOISE_SD if key == "temperature" else OBSERVED_VITALS_NOISE_SD_DEFAULT
        raw[key] += float(rng.normal(0, noise_sd))
        lo, hi = _OBSERVED_VITAL_CLAMPS[key]
        if key == "respiratory_rate":
            hi = rr_clamp_max(age_months)
        raw[key] = min(hi, max(lo, raw[key]))
    return raw


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Single source of truth for canonical delta-driven state-var ranges.
# Yaml authority at
# `clinosim/modules/physiology/reference_data/state_variable_ranges.yaml`
# Anion gap axis: negative = non-AG
# (hyperchloremic, GI loss), positive = high-AG (ketone/lactate/uremia).
# Missing here previously meant the (0.0, 1.0) default silently
# clamped every GI condition's negative axis to 0.0 in
# apply_disease_onset (degenerate hyperchloremia).


@cache
def _load_state_variable_ranges() -> dict[str, tuple[float, float]]:
    path = Path(__file__).resolve().parent / "reference_data" / "state_variable_ranges.yaml"
    raw = load_data_yaml(path) or {}
    _StateVariableRanges.model_validate(raw)
    out: dict[str, tuple[float, float]] = {}
    for name, row in (raw.get("variables", {}) or {}).items():
        if isinstance(row, dict) and "min" in row and "max" in row:
            out[str(name)] = (float(row["min"]), float(row["max"]))
    return out


_VARIABLE_RANGES: dict[str, tuple[float, float]] = _load_state_variable_ranges()


def _variable_range(var: str) -> tuple[float, float]:
    return _VARIABLE_RANGES.get(var, (0.0, 1.0))


def canonical_state_vars() -> frozenset[str]:
    """Return the canonical set of delta-driven physiological state vars.

    Consumed by :func:`validate_initial_state_impact` to reject typo'd /
    unmodeled state-var keys in disease YAMLs at author time
    (FP-DELTA-VALIDATE). The set is the keys of the internal
    ``_VARIABLE_RANGES`` map, which is the canonical clamp-range source
    consumed by :func:`apply_state_delta`.
    """
    return frozenset(_VARIABLE_RANGES.keys())


def validate_complications_state_impact(
    disease_id: str,
    complications: list[dict],
) -> None:
    """Fail-loud gate for ``complications[].state_impact`` state-var keys.

    Sibling of :func:`validate_initial_state_impact` — complication state
    deltas route through the same :func:`apply_state_delta` sink, so an
    unmodeled var here also silently no-ops (FP-DELTA-VALIDATE cross-module
    sweep).
    """
    if not complications:
        return
    canonical = canonical_state_vars()
    offenders: list[tuple[str, str]] = []
    for comp in complications or []:
        if not isinstance(comp, dict):
            continue
        name = comp.get("name") or comp.get("id") or "<unnamed>"
        state_impact = comp.get("state_impact") or {}
        if not isinstance(state_impact, dict):
            continue
        for var in state_impact:
            if var not in canonical:
                offenders.append((name, var))
    if offenders:
        details = ", ".join(f"{n!r}: {v!r}" for n, v in offenders)
        raise ValueError(
            f"disease {disease_id!r} complications[].state_impact declares deltas "
            f"on non-canonical state var(s) [{details}] — these would silently "
            f"no-op in apply_state_delta. Canonical vars: {sorted(canonical)}. "
            f"Either fix the YAML key (typo) or expand the physiological model"
        )


def validate_initial_state_impact(
    disease_id: str,
    initial_state_impact: dict[str, dict[str, float]],
) -> None:
    """Fail-loud gate for ``initial_state_impact`` state-var keys.

    Raises ``ValueError`` if any severity block references a state var that is
    not in :func:`canonical_state_vars` — such keys would silently no-op in
    :func:`apply_state_delta` (via ``getattr(state, var, None)``) and lose the
    author's clinical intent (FP-DELTA-VALIDATE). Error message
    lists the disease id, offending severity, offending var(s), and the
    canonical set.
    """
    if not initial_state_impact:
        return
    canonical = canonical_state_vars()
    offenders: list[tuple[str, str]] = []
    for severity, deltas in initial_state_impact.items():
        if not isinstance(deltas, dict):
            continue
        for var in deltas:
            if var not in canonical:
                offenders.append((severity, var))
    if offenders:
        details = ", ".join(f"{sev!r}: {var!r}" for sev, var in offenders)
        raise ValueError(
            f"disease {disease_id!r} initial_state_impact declares deltas on "
            f"non-canonical state var(s) [{details}] — these would silently "
            f"no-op in apply_state_delta. Canonical vars: "
            f"{sorted(canonical)}. Either fix the YAML key (typo) or expand "
            f"the physiological model (add the state var to PhysiologicalState "
            f"+ _VARIABLE_RANGES + downstream lab / coupling wiring)"
        )
