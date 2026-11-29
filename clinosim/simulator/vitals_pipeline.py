"""Vitals / IO / ADL per-day generators (Issue #552 PR B).

Extracted verbatim from ``clinosim/simulator/inpatient.py`` — no logic
changes. Groups the 5 per-day physiological-observation producers plus
their supporting frozensets into a single topic-owned module.

The functions here consume the master RNG in a specific order (the
`_generate_vitals` inner `_emit` closure calls `_o2_for` and `_loc_for`
which draw from the same RNG). Extraction preserves the byte-neutral
contract: no reordering, no logic changes, only a name move.

Public per-day API (called from `inpatient.py::_run_daily_loop` and
from `unknown_condition.py::_simulate_unknown_condition`):

* ``_generate_vitals`` — the daily vitals producer (routine full sets +
  febrile rechecks + continuous monitor).
* ``_generate_daily_io`` — the intake/output record.
* ``_generate_adl_assessment`` — the Barthel-index ADL scoring
  (admission, weekly, discharge).

Internal helpers (kept private to this module):

* ``_make_raw`` — a thin wrapper around ``derive_observed_vitals``.
* ``_o2_for`` — the SpO2 → oxygen-therapy dispatcher.
* ``_loc_for`` — the AVPU consciousness-level inference.

Supporting sets:

* ``_RESPIRATORY_DISEASES`` — disease ids that trigger continuous SpO2
  monitoring on stable-severity patients. Different from
  ``clinosim.modules.disease.acuity.CRITICAL_MONITORING_DISEASES``
  (which is the priority-code / q1-2h set) — the two intentionally
  diverge (see Issue #563 for the aligned pair vs this respiratory set).
* ``_NEURO_DISEASES`` — the 6-disease perfusion-based LOC assessment set.
  Disease-driven impairment itself comes from the
  ``consciousness_impairment`` state axis (Issue #2058).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import numpy as np

from clinosim import determinism
from clinosim.fired_counters import count
from clinosim.modules.critical_care._oxygen_therapy_thresholds import (
    O2_COPD_SPO2_CAP,
    O2_MODERATE_FLOW_LPM_MAX,
    O2_MODERATE_FLOW_LPM_MIN,
    O2_NASAL_CANNULA_FLOW_MAX_LPM,
    O2_NON_REBREATHER_FLOW_MIN_LPM,
    O2_REFRACTORY_SHUNT_FACTOR,
    O2_SEVERE_FLOW_LPM_MAX,
    O2_SEVERE_FLOW_LPM_MIN,
    O2_SPO2_CAP,
    O2_SPO2_GAIN_PER_LPM,
    SPO2_TARGET_COPD,
)
from clinosim.modules.critical_care.oxygen_course import OxygenCourse, oxygen_course_rules, round_oxygen_flow
from clinosim.modules.disease.acuity import CRITICAL_MONITORING_DISEASES
from clinosim.modules.observation.fluid_balance import (
    AGGRESSIVE_IV_ML,
    AGGRESSIVE_IV_SD,
    ANURIA_FLOOR_ML,
    DEHYDRATION_IV_ML,
    DEHYDRATION_IV_SD,
    DEHYDRATION_IV_TRIGGER,
    MAINTENANCE_IV_ML,
    MAINTENANCE_IV_SD,
)
from clinosim.modules.observation.fluid_balance_model import (
    FluidContext,
    fluid_params,
    insensible_loss_ml,
    iv_regimen,
    oral_cap_ml,
    urine_mean_ml,
    weight_scale,
)
from clinosim.modules.observation.oxygenation import SPO2_HYPOXEMIA_TRIGGER, SPO2_SEVERE_HYPOXEMIA
from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
from clinosim.modules.observation.ventricular_rate import VentricularRateCourse
from clinosim.modules.observation.vitals_thresholds import (
    FEBRILE_RECHECK_PROB,
    FEBRILE_RECHECK_WINDOW_MIN,
    FEVER_THRESHOLD_C,
    HIGH_FEVER_RECHECK_C,
)
from clinosim.modules.order.maintenance_iv_fluid import maintenance_iv_fluid_rules
from clinosim.modules.physiology._lab_derivation_thresholds import LAB_REFERENCE_SAO2_PCT
from clinosim.modules.physiology._vital_signs_thresholds import (
    CONSCIOUSNESS_AVPU_NOISE_SD,
    CONSCIOUSNESS_AVPU_P_THRESHOLD,
    CONSCIOUSNESS_AVPU_U_THRESHOLD,
    CONSCIOUSNESS_AVPU_V_THRESHOLD,
    PAIN_SCORE_SCALE,
)
from clinosim.modules.physiology.engine import derive_observed_vitals, room_air_saturation
from clinosim.seeding import avpu_day_seed, complication_avpu_seed, daily_output_seed
from clinosim.simulator._adl_thresholds import (
    ADL_ACUITY_FULL_AT,
    ADL_ASSESSMENT_INTERVAL_DAYS,
    ADL_BARTHEL_MAX,
    ADL_BARTHEL_MIN,
    ADL_BARTHEL_NOISE_SD,
    ADL_COMP_BATHING_MAX,
    ADL_COMP_BLADDER_MAX,
    ADL_COMP_BOWEL_MAX,
    ADL_COMP_DRESSING_MAX,
    ADL_COMP_FEEDING_MAX,
    ADL_COMP_GROOMING_MAX,
    ADL_COMP_MOBILITY_MAX,
    ADL_COMP_STAIRS_MAX,
    ADL_COMP_TOILET_MAX,
    ADL_COMP_TRANSFERS_MAX,
    ADL_DAY0_ACUTE_PENALTY,
    ADL_INFLAMMATION_PENALTY_SCALE,
    ADL_MAX_GAIN_PER_ASSESSMENT,
    ADL_OLDER_AGE_PENALTY,
    ADL_OLDER_AGE_THRESHOLD,
    ADL_OLDEST_AGE_PENALTY,
    ADL_OLDEST_AGE_THRESHOLD,
    ADL_PERFUSION_PENALTY_SCALE,
    ADL_RATIO_OFFSET_BLADDER,
    ADL_RATIO_OFFSET_BOWEL,
    ADL_RATIO_OFFSET_FEEDING,
    ADL_RATIO_OFFSET_GROOMING,
    ADL_RATIO_OFFSET_STAIRS_DEFICIT,
    ADL_RENAL_PENALTY_SCALE,
)
from clinosim.simulator._daily_io_thresholds import (
    IO_EARLY_DAY_THRESHOLD,
    IO_ORAL_DAY0_MEAN_ML,
    IO_ORAL_DAY0_STD_ML,
    IO_ORAL_POOR_APPETITE_MEAN_ML,
    IO_ORAL_POOR_APPETITE_STD_ML,
    IO_ORAL_RECOVERING_MEAN_ML,
    IO_ORAL_RECOVERING_STD_ML,
    IO_POOR_APPETITE_INFLAMMATION_THRESHOLD,
    IO_STOOL_DAILY_PROBABILITY,
    IO_STOOL_DAY0_PROBABILITY,
    IO_STOOL_MEAN_ML,
    IO_STOOL_SD_ML,
    IO_URINE_BASE_ML_PER_UNIT_RENAL,
    IO_URINE_SD_FLOOR_ML,
    IO_URINE_SD_RATIO,
)
from clinosim.simulator._ed_thresholds import (
    ED_PAIN_BASELINE,
    ED_PAIN_INFLAMMATION_SCALE,
    ED_PAIN_MAX,
    ED_PAIN_MIN,
    ED_PAIN_NOISE_STD,
)
from clinosim.simulator._loc_thresholds import (
    LOC_MODERATE_HYPOPERFUSION_THRESHOLD,
    LOC_MODERATE_V_OVER_P_PROBABILITY,
    LOC_NEURO_MILD_HYPOPERFUSION_THRESHOLD,
    LOC_NEURO_MILD_V_OVER_A_PROBABILITY,
    LOC_PERFUSION_ACUTE_MAX_DAY,
    LOC_REFRACTORY_SHOCK_THRESHOLD,
    LOC_REFRACTORY_U_OVER_P_PROBABILITY,
)
from clinosim.simulator._vitals_schedule_thresholds import (
    VITALS_ACUITY_CONSCIOUSNESS_CRITICAL,
    VITALS_ACUITY_CONSCIOUSNESS_UNSTABLE,
    VITALS_ACUITY_INFLAMMATION_UNSTABLE_THRESHOLD,
    VITALS_ACUITY_OXYGENATION_CRITICAL,
    VITALS_ACUITY_OXYGENATION_UNSTABLE,
    VITALS_ACUITY_PERFUSION_CRITICAL_THRESHOLD,
    VITALS_ACUITY_PERFUSION_UNSTABLE_THRESHOLD,
    VITALS_ACUITY_SYMPATHETIC_UNSTABLE,
    VITALS_BID_STABLE_HOURS,
    VITALS_BID_STABLE_INFLAMMATION_MAX,
    VITALS_BID_STABLE_MIN_DAY,
    VITALS_CRITICAL_DAY_MAX,
    VITALS_EARLY_DAY_MAX,
    VITALS_FULL_JITTER_MIN_SD,
    VITALS_IMPROVING_NOTE_INFLAMMATION_MAX,
    VITALS_IMPROVING_NOTE_MIN_DAY,
    VITALS_MONITOR_HOURS_END_EXCLUSIVE,
    VITALS_MONITOR_HOURS_START,
    VITALS_MONITOR_HOURS_STEP,
    VITALS_MONITOR_JITTER_MIN_SD,
    VITALS_PAIN_EARLY_DAY_LIFT,
    VITALS_PAIN_INFLAMMATION_SCALE,
    VITALS_PAIN_MAX,
    VITALS_PAIN_MIN,
    VITALS_PAIN_NOISE_SD,
    VITALS_Q2H_HOURS_END_EXCLUSIVE,
    VITALS_Q2H_HOURS_START,
    VITALS_Q2H_HOURS_STEP,
    VITALS_Q4H_HOURS,
    VITALS_Q6H_HOURS,
    VITALS_SPO2_LOW_NOTE_THRESHOLD,
    VITALS_TID_HOURS,
)
from clinosim.simulator.adl_ceiling import barthel_item_caps
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import (
    ADLAssessment,
    IntakeOutputRecord,
    VitalSignRecord,
)
from clinosim.types.patient import PatientProfile

_RESPIRATORY_DISEASES = {
    "bacterial_pneumonia",
    "aspiration_pneumonia",
    "copd_exacerbation",
    "asthma_exacerbation",
    "pulmonary_embolism",
}
_NEURO_DISEASES = {
    "cerebral_infarction",
    "hemorrhagic_stroke",
    "subdural_hematoma",
    "diabetic_ketoacidosis",
    "sepsis",
    "liver_cirrhosis_decompensated",
}


def _barthel_items(raw: dict[str, tuple[float, int]], target: int) -> dict[str, int]:
    """Barthel item scores (multiples of 5 within each item's maximum) for the
    proportional ``raw`` values, apportioned by largest remainder so they sum
    to ``target`` as far as the item maxima allow (Issue #2693). No RNG."""
    items = {k: int(max(0, min(m, 5 * (v // 5)))) for k, (v, m) in raw.items()}
    order = sorted(raw, key=lambda k: (-(raw[k][0] - items[k]), k))
    remaining = target - sum(items.values())
    while remaining >= 5:
        progressed = False
        for k in order:
            if remaining < 5:
                break
            if items[k] + 5 <= raw[k][1]:
                items[k] += 5
                remaining -= 5
                progressed = True
        if not progressed:
            break
    return items


def _barthel_expected(state: PhysiologicalState, patient: PatientProfile, day: int) -> tuple[int, int]:
    """The noise-free Barthel score of ``state`` on hospital day ``day`` and the
    patient's premorbid ceiling (Issue #3647). Every assessment uses the same
    state penalties (inflammation, perfusion, renal); the acute-illness penalty
    is full on admission day and later scales with the state's acuity, so a
    patient who is still febrile or hypoxemic does not recover with elapsed
    days alone. Draws nothing."""
    age = patient.age
    base = ADL_BARTHEL_MAX
    if age >= ADL_OLDEST_AGE_THRESHOLD:
        base -= ADL_OLDEST_AGE_PENALTY
    elif age >= ADL_OLDER_AGE_THRESHOLD:
        base -= ADL_OLDER_AGE_PENALTY
    # Premorbid ceiling of a staged chronic functional condition (dementia
    # CDR stage, Issue #3237): the stay recovers towards it, never past it.
    caps = barthel_item_caps(patient)
    ceiling = sum(caps.values())
    base = min(base, ceiling)

    # Acute illness reduces ADL
    infl_penalty = int(state.inflammation_level * ADL_INFLAMMATION_PENALTY_SCALE)
    perf_penalty = int((1.0 - state.perfusion_status) * ADL_PERFUSION_PENALTY_SCALE)
    renal_penalty = int((1.0 - state.renal_function) * ADL_RENAL_PENALTY_SCALE)
    if day == 0:
        acuity = 1.0
    else:
        worst = max(state.inflammation_level, state.oxygenation_impairment, 1.0 - state.perfusion_status)
        acuity = max(0.0, min(1.0, worst / ADL_ACUITY_FULL_AT))
    acute_penalty = int(round(ADL_DAY0_ACUTE_PENALTY * acuity))
    total = max(ADL_BARTHEL_MIN, min(ceiling, base - infl_penalty - perf_penalty - renal_penalty - acute_penalty))
    return total, ceiling


def _generate_adl_assessment(
    state: PhysiologicalState,
    patient: PatientProfile,
    day: int,
    admission_time: datetime,
    rng: np.random.Generator,
    *,
    previous_score: int | None = None,
    at_discharge: bool = False,
) -> ADLAssessment | None:
    """Generate ADL (Barthel Index) assessment on admission, weekly, and (with
    ``at_discharge``) on the discharge day. ``previous_score`` is the stay's
    previous assessment, which the gain is capped against (Issue #3647)."""
    if not at_discharge and day != 0 and day % ADL_ASSESSMENT_INTERVAL_DAYS != 0:
        return None

    total, ceiling = _barthel_expected(state, patient, day)
    caps = barthel_item_caps(patient)

    total = int(rng.normal(total, ADL_BARTHEL_NOISE_SD))
    if previous_score is not None:
        total = min(total, previous_score + ADL_MAX_GAIN_PER_ASSESSMENT)
    total = max(ADL_BARTHEL_MIN, min(ceiling, total))

    return barthel_assessment(total, caps, (admission_time + timedelta(days=day)).date())


def barthel_assessment(total: int, caps: dict[str, int], on_date: date) -> ADLAssessment:
    """The Barthel assessment of ``on_date`` for a target ``total`` within the
    per-item ``caps``. No RNG."""
    # Distribute across components proportionally (Issue #2693): each item
    # takes a score on its published scale (0/5/10[/15]; 0/5 for bathing and
    # grooming), apportioned by largest remainder so the items sum to the
    # target total rounded to 5. The total is that sum.
    ratio = total / ADL_BARTHEL_MAX
    raw = {
        "feeding": (ADL_COMP_FEEDING_MAX * min(1, ratio + ADL_RATIO_OFFSET_FEEDING), caps["feeding"]),
        "bathing": (ADL_COMP_BATHING_MAX * ratio, caps["bathing"]),
        "grooming": (ADL_COMP_GROOMING_MAX * min(1, ratio + ADL_RATIO_OFFSET_GROOMING), caps["grooming"]),
        "dressing": (ADL_COMP_DRESSING_MAX * ratio, caps["dressing"]),
        "bowel_control": (ADL_COMP_BOWEL_MAX * min(1, ratio + ADL_RATIO_OFFSET_BOWEL), caps["bowel_control"]),
        "bladder_control": (ADL_COMP_BLADDER_MAX * min(1, ratio + ADL_RATIO_OFFSET_BLADDER), caps["bladder_control"]),
        "toilet_use": (ADL_COMP_TOILET_MAX * ratio, caps["toilet_use"]),
        "transfers": (ADL_COMP_TRANSFERS_MAX * ratio, caps["transfers"]),
        "mobility": (ADL_COMP_MOBILITY_MAX * ratio, caps["mobility"]),
        "stairs": (ADL_COMP_STAIRS_MAX * max(0, ratio - ADL_RATIO_OFFSET_STAIRS_DEFICIT), caps["stairs"]),
    }
    items = _barthel_items(raw, 5 * round(total / 5))
    return ADLAssessment(date=on_date, barthel_score=sum(items.values()), **items)


def _generate_daily_io(
    state: PhysiologicalState,
    patient: PatientProfile,
    day: int,
    admission_time: datetime,
    rng: np.random.Generator,
    disease_id: str = "",
    on_loop_diuretic: bool = False,
    maintenance_iv_stopped: bool = False,
) -> IntakeOutputRecord:
    """Generate daily intake/output record.

    The three draws (IV, oral, urine) keep their order and count; what changed
    in Issue #3271 is the mean each is drawn around, which now follows the
    clinical situation (fluid restriction, resuscitation, renal function,
    volume status, perfusion, a loop diuretic given today) and the charted
    output includes the estimated insensible loss. See
    ``clinosim.modules.observation.fluid_balance_model``.

    Issue #3409: once the maintenance IV-fluid order is stopped
    (``maintenance_iv_stopped``) the IV draw is still made (the stream is unchanged) but its
    value is discarded, so the day carries no IV intake except the KVO line of a
    fluid-restricted patient, and the oral intake mean is at least the
    rules' ``oral_intake_mean_ml_after_stop`` (the patient drinks to cover it).
    """
    ctx = FluidContext(disease_id=disease_id, weight_kg=patient.weight_kg, on_loop_diuretic=on_loop_diuretic)
    scale = weight_scale(ctx.weight_kg)
    regimen = iv_regimen(state, ctx, day, IO_EARLY_DAY_THRESHOLD)
    intake_p = fluid_params().intake
    if regimen == "restricted":
        iv = int(rng.normal(intake_p.kvo_iv_ml * scale, intake_p.kvo_iv_sd * scale))
    elif regimen == "early":
        iv = int(rng.normal(intake_p.early_day_iv_ml * scale, intake_p.early_day_iv_sd * scale))
    elif day <= IO_EARLY_DAY_THRESHOLD:
        iv = int(rng.normal(AGGRESSIVE_IV_ML * scale, AGGRESSIVE_IV_SD * scale))  # resuscitation volumes
    elif state.volume_status < DEHYDRATION_IV_TRIGGER:
        iv = int(rng.normal(DEHYDRATION_IV_ML * scale, DEHYDRATION_IV_SD * scale))  # dehydrated
    else:
        iv = int(rng.normal(MAINTENANCE_IV_ML * scale, MAINTENANCE_IV_SD * scale))  # maintenance

    if maintenance_iv_stopped and regimen != "restricted":
        iv = 0

    # Oral intake: improves as patient recovers
    oral_mean: float
    oral_sd: float
    if day == 0:
        oral_mean, oral_sd = IO_ORAL_DAY0_MEAN_ML, IO_ORAL_DAY0_STD_ML  # NPO or minimal
    elif state.inflammation_level > IO_POOR_APPETITE_INFLAMMATION_THRESHOLD:
        oral_mean, oral_sd = IO_ORAL_POOR_APPETITE_MEAN_ML, IO_ORAL_POOR_APPETITE_STD_ML  # poor appetite
    else:
        oral_mean, oral_sd = IO_ORAL_RECOVERING_MEAN_ML, IO_ORAL_RECOVERING_STD_ML  # recovering
    if maintenance_iv_stopped:
        stopped_rules = maintenance_iv_fluid_rules()
        oral_mean = max(oral_mean, stopped_rules.oral_intake_mean_ml_after_stop)
        oral_sd = max(oral_sd, stopped_rules.oral_intake_sd_ml_after_stop)
    oral_cap = oral_cap_ml(state, ctx)
    scaled_oral_mean = oral_mean * scale if oral_cap is None else min(oral_mean * scale, oral_cap)
    oral = int(rng.normal(scaled_oral_mean, oral_sd * scale))

    # Stool charted on the I/O sheet (Issue #2648), drawn from a per-patient,
    # per-day sub-stream so the stay RNG (and every later draw) is unchanged.
    other_rng = determinism.default_rng(daily_output_seed(patient.patient_id, day))
    stool_p = IO_STOOL_DAY0_PROBABILITY if day == 0 else IO_STOOL_DAILY_PROBABILITY
    stool = int(max(0.0, other_rng.normal(IO_STOOL_MEAN_ML, IO_STOOL_SD_ML))) if other_rng.random() < stool_p else 0
    # "Other" output also carries the estimated insensible loss (Issue #3271).
    other = stool + int(insensible_loss_ml(ctx.weight_kg))

    iv = max(0, iv)
    oral = max(0, oral)
    total_in = iv + oral

    # Urine output follows intake, renal function, volume status, perfusion and diuretics.
    base_urine = IO_URINE_BASE_ML_PER_UNIT_RENAL * state.renal_function * scale
    urine_mean = urine_mean_ml(state, ctx, total_in, other, base_urine)
    urine_sd = max(IO_URINE_SD_FLOOR_ML * scale, urine_mean * IO_URINE_SD_RATIO)  # SD proportional to mean
    urine = int(max(ANURIA_FLOOR_ML, rng.normal(urine_mean, urine_sd)))  # min 50ml (anuria threshold)

    # Drain (post-surgical only, simplified)
    drain = 0

    total_out = urine + drain + other
    net = total_in - total_out

    io_date = (admission_time + timedelta(days=day)).date()
    return IntakeOutputRecord(
        date=io_date,
        intake_iv_ml=iv,
        intake_oral_ml=oral,
        output_urine_ml=urine,
        output_drain_ml=drain,
        output_other_ml=other,
        net_balance_ml=net,
    )


def _febrile_recheck_note(first_time: datetime, recheck_time: datetime) -> str:
    """Nursing note for a febrile re-check; the interval is the elapsed minutes (valid across an hour boundary)."""
    return f"febrile recheck after {int((recheck_time - first_time).total_seconds() // 60)} min"


def _make_raw(state, patient, vit_time, rng, ventricular_rate: VentricularRateCourse | None = None):
    age_months = age_in_completed_months(patient.date_of_birth, vit_time)
    return derive_observed_vitals(
        state,
        patient.baseline_vitals,
        vit_time,
        rng,
        age_months=age_months,
        ventricular_rate=ventricular_rate.at(vit_time) if ventricular_rate is not None else None,
    )


def o2_target(disease_id: str) -> float:
    """Room-air SpO2 below which oxygen starts (88% for a COPD exacerbation)."""
    return SPO2_TARGET_COPD if disease_id == "copd_exacerbation" else SPO2_HYPOXEMIA_TRIGGER


def resolve_oxygen(
    course: OxygenCourse,
    readings: list[tuple[int, datetime, float, tuple[bool, float | None, str]]],
    state,
    disease_id: str,
) -> dict[int, tuple[bool, float | None, str, float]]:
    """Run ``readings`` (key, time, room-air SpO2, per-reading ``_o2_for``
    draw) through ``course`` in time order: key -> (on, flow, device, SpO2
    recorded). The draws were already made, so no stream moves (Issue #3469)."""
    target = o2_target(disease_id)
    return {
        key: course.resolve(when, raw, target, draw, lambda r, f: spo2_on_oxygen(r, f, state, disease_id))
        for key, when, raw, draw in sorted(readings, key=lambda r: r[1])
    }


def put_on_ventilator(vitals: list[VitalSignRecord], since: datetime, state, disease_id: str) -> None:
    """Rewrite, in place, the readings with an SpO2 timed at or after
    ``since`` (an intubation decided after they were generated, Issue #3535)
    as readings on the ventilator: the device, no flow, and an SpO2 at least
    as high as charted (raised as by the ventilation's equivalent oxygen
    flow). Draws nothing."""

    vent = oxygen_course_rules().ventilation
    for i, v in enumerate(vitals):
        if v.timestamp < since or v.spo2 is None:
            continue
        spo2 = max(v.spo2, spo2_on_oxygen(v.spo2, vent.equivalent_flow_lpm, state, disease_id))
        vitals[i] = replace(
            v,
            spo2=round(spo2, 1),
            on_supplemental_oxygen=True,
            oxygen_flow_rate_lpm=None,
            oxygen_delivery_device=vent.device,
        )


def put_on_niv(vitals: list[VitalSignRecord], since: datetime, state, disease_id: str) -> None:
    """Rewrite, in place, the readings with an SpO2 timed at or after ``since``
    (an NIV decided after they were generated, Issue #3705) as readings on
    non-invasive ventilation: the NIV device, no flow, and an SpO2 at least as
    high as charted (raised as by the NIV's equivalent oxygen flow). Draws
    nothing."""
    niv = oxygen_course_rules().niv
    for i, v in enumerate(vitals):
        if v.timestamp < since or v.spo2 is None:
            continue
        spo2 = max(v.spo2, spo2_on_oxygen(v.spo2, niv.equivalent_flow_lpm, state, disease_id))
        vitals[i] = replace(
            v,
            spo2=round(spo2, 1),
            on_supplemental_oxygen=True,
            oxygen_flow_rate_lpm=None,
            oxygen_delivery_device=niv.device,
        )


_AVPU_SEVERITY = {"A": 0, "V": 1, "P": 2, "U": 3}


def lower_consciousness_from(
    vitals: list[VitalSignRecord],
    since: datetime,
    state,
    disease_id: str,
    patient_id: str,
    day: int,
    complication: str,
) -> None:
    """Rewrite, in place, the AVPU of the readings charted at or after
    ``since`` (the onset of a complication that lowers consciousness, applied
    after the day's vital signs were generated, Issue #3540) from the state
    that now carries the complication's impact. One day-stable level is
    derived on a sub-RNG seeded by the patient, day and complication (the
    stay's stream is not read), and a reading is only ever made more
    impaired, never raised. Readings without an AVPU are left alone."""
    count("avpu.caller.complication_rewrite")
    new_level = _loc_for(
        state, disease_id, day, determinism.default_rng(complication_avpu_seed(patient_id, day, complication))
    )
    for i, v in enumerate(vitals):
        if v.timestamp < since or not v.consciousness_level:
            continue
        if _AVPU_SEVERITY.get(new_level, 0) > _AVPU_SEVERITY.get(v.consciousness_level, 0):
            vitals[i] = replace(v, consciousness_level=new_level)


def _o2_for(spo2, disease_id, rng):
    """Return (on_o2, flow, device) for a room-air SpO2 reading.

    Oxygen starts only below the target (92%; 88% for COPD exacerbation) and is
    weaned as the room-air SpO2 recovers (Issue #2083). Previously every
    respiratory / heart-failure patient received oxygen at every round.
    """
    target = o2_target(disease_id)
    if spo2 >= target:
        return False, None, ""
    if spo2 < SPO2_SEVERE_HYPOXEMIA and disease_id != "copd_exacerbation":
        flow = float(rng.uniform(O2_SEVERE_FLOW_LPM_MIN, O2_SEVERE_FLOW_LPM_MAX))
        device = "non-rebreather" if flow >= O2_NON_REBREATHER_FLOW_MIN_LPM else "simple_mask"
    else:
        flow = float(rng.uniform(O2_MODERATE_FLOW_LPM_MIN, O2_MODERATE_FLOW_LPM_MAX))
        device = "nasal_cannula" if flow <= O2_NASAL_CANNULA_FLOW_MAX_LPM else "simple_mask"
    return True, flow, device


def spo2_on_oxygen(room_air_spo2: float, flow: float, state, disease_id: str) -> float:
    """SpO2 recorded on supplemental oxygen (Issue #2083): the room-air value
    plus a flow-proportional rise, reduced in shunt physiology (high
    ``oxygenation_impairment``); COPD is titrated to the 88-92% band."""
    impairment = getattr(state, "oxygenation_impairment", 0.0)
    gain = flow * O2_SPO2_GAIN_PER_LPM * (1.0 - impairment * O2_REFRACTORY_SHUNT_FACTOR)
    cap = O2_COPD_SPO2_CAP if disease_id == "copd_exacerbation" else O2_SPO2_CAP
    return max(room_air_spo2, min(cap, room_air_spo2 + gain))


def oxygen_saturation_for_lab(course: OxygenCourse, when: datetime, state, disease_id: str) -> float | None:
    """The arterial saturation a blood gas drawn at ``when`` should reflect while
    the stay is on oxygen or the ventilator (Issue #3649): the noise-free
    reference room-air saturation of ``state`` raised by the prevailing flow
    exactly as the charted SpO2 is. ``None`` off oxygen (the room-air value
    applies). Draws nothing."""
    if course.ventilated_at(when):
        flow = oxygen_course_rules().ventilation.equivalent_flow_lpm
    elif course.on and course.flow:
        flow = course.flow
    else:
        return None
    return spo2_on_oxygen(room_air_saturation(state, LAB_REFERENCE_SAO2_PCT), flow, state, disease_id)


def _loc_for(state, disease_id, day, rng):
    """Infer AVPU consciousness level."""
    impaired = getattr(state, "consciousness_impairment", 0.0)
    if impaired:
        observed = impaired + float(rng.normal(0.0, CONSCIOUSNESS_AVPU_NOISE_SD))
        if observed >= CONSCIOUSNESS_AVPU_U_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "U"
        if observed >= CONSCIOUSNESS_AVPU_P_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "P"
        if observed >= CONSCIOUSNESS_AVPU_V_THRESHOLD:
            count("avpu.band.consciousness_axis")
            return "V"
    if state.perfusion_status < LOC_REFRACTORY_SHOCK_THRESHOLD:
        # Refractory shock / severe neuro insult — matches the sepsis.yaml
        # severe-septic-shock complication threshold (perfusion_status < 0.2).
        count("avpu.band.refractory_shock")
        return "U" if rng.random() < LOC_REFRACTORY_U_OVER_P_PROBABILITY else "P"
    # Issue #3519: the draws are taken on every day, but beyond the acute
    # window a perfusion band alone does not reduce the level (a compensated
    # plateau is not drowsiness); the consciousness axis and refractory shock
    # above still do.
    acute = day <= LOC_PERFUSION_ACUTE_MAX_DAY
    if state.perfusion_status < LOC_MODERATE_HYPOPERFUSION_THRESHOLD:
        reduced = "V" if rng.random() < LOC_MODERATE_V_OVER_P_PROBABILITY else "P"
        count("avpu.band.moderate_hypoperfusion")
        return reduced if acute else "A"
    if state.perfusion_status < LOC_NEURO_MILD_HYPOPERFUSION_THRESHOLD and disease_id in _NEURO_DISEASES:
        reduced = "V" if rng.random() < LOC_NEURO_MILD_V_OVER_A_PROBABILITY else "A"
        count("avpu.band.neuro_mild_hypoperfusion")
        return reduced if acute else "A"
    count("avpu.band.alert")
    return "A"


def _pain_score(state, day, rng) -> int:
    """Numeric pain score (0-10): inflammation proxy with one noise draw, floored
    by the explicit ``pain_level`` axis when a condition sets it."""
    base_pain = state.inflammation_level * VITALS_PAIN_INFLAMMATION_SCALE
    if day <= VITALS_EARLY_DAY_MAX:
        base_pain += VITALS_PAIN_EARLY_DAY_LIFT
    pain = int(max(VITALS_PAIN_MIN, min(VITALS_PAIN_MAX, rng.normal(base_pain, VITALS_PAIN_NOISE_SD))))
    level = getattr(state, "pain_level", 0.0)
    if level:
        pain = max(pain, int(min(VITALS_PAIN_MAX, round(level * PAIN_SCORE_SCALE))))
    return pain


def ed_arrival_vitals(
    state: PhysiologicalState,
    patient: PatientProfile,
    timestamp: datetime,
    rng: np.random.Generator,
    *,
    measured_by: str = "",
    assess_avpu: bool = True,
    temperature: float | None = None,
    data_source: str = "manual",
    ventricular_rate: float | None = None,
) -> VitalSignRecord:
    """The full vital-sign set the ED triage nurse records on arrival.

    Physiology-derived like every other reading (AD-57): the true values come
    from ``state``, then measurement noise. ED presentations are acute, so the
    pain score follows the ED model (inflammation-scaled, floored by the
    state's pain axis). ``assess_avpu`` records AVPU from the state (a
    scheduled clinic visit does not assess it). ``temperature`` replaces the
    derived reading (a presentation defined by fever, Issue #3063).
    ``ventricular_rate`` is the presenting ventricular response of an
    arrhythmia (Issue #3274). Draws, in order: the vitals noise, one pain
    draw, then the AVPU draws.
    """
    raw = derive_observed_vitals(
        state,
        patient.baseline_vitals,
        timestamp,
        rng,
        age_months=age_in_completed_months(patient.date_of_birth, timestamp),
        ventricular_rate=ventricular_rate,
    )
    if temperature is not None:
        raw["temperature"] = temperature
    pain_mean = state.inflammation_level * ED_PAIN_INFLAMMATION_SCALE + ED_PAIN_BASELINE
    pain = int(max(ED_PAIN_MIN, min(ED_PAIN_MAX, rng.normal(pain_mean, ED_PAIN_NOISE_STD))))
    if state.pain_level:
        pain = max(pain, int(min(ED_PAIN_MAX, round(state.pain_level * PAIN_SCORE_SCALE))))
        count("ed_arrival_vitals.pain_axis_floor")
    count("ed_arrival_vitals.recorded")
    count("avpu.caller.ed_arrival", when=assess_avpu)
    return VitalSignRecord(
        timestamp=timestamp,
        temperature_celsius=round(raw["temperature"], 1),
        heart_rate=int(round(raw["heart_rate"])),
        systolic_bp=int(round(raw["systolic_bp"])),
        diastolic_bp=int(round(raw["diastolic_bp"])),
        respiratory_rate=int(round(raw["respiratory_rate"])),
        spo2=round(raw["spo2"], 1),
        pain_score=pain,
        consciousness_level=_loc_for(state, "", 0, rng) if assess_avpu else "",
        measured_by=measured_by,
        data_source=data_source,
    )


def monitoring_tier(state: PhysiologicalState, disease_id: str, day: int) -> str:
    """ "critical" (q2h), "unstable" (q4h) or "routine" vitals rounds.

    Perfusion / inflammation thresholds and the early-day critical-disease list
    as before, plus the state axes (Issue #2092): consciousness V / P, room-air
    hypoxemia, severe autonomic activation.
    """
    if (
        state.perfusion_status < VITALS_ACUITY_PERFUSION_CRITICAL_THRESHOLD
        or state.consciousness_impairment >= VITALS_ACUITY_CONSCIOUSNESS_CRITICAL
        or state.oxygenation_impairment >= VITALS_ACUITY_OXYGENATION_CRITICAL
        or (disease_id in CRITICAL_MONITORING_DISEASES and day <= VITALS_CRITICAL_DAY_MAX)
    ):
        return "critical"
    if (
        state.perfusion_status < VITALS_ACUITY_PERFUSION_UNSTABLE_THRESHOLD
        or state.inflammation_level > VITALS_ACUITY_INFLAMMATION_UNSTABLE_THRESHOLD
        or state.consciousness_impairment >= VITALS_ACUITY_CONSCIOUSNESS_UNSTABLE
        or state.oxygenation_impairment >= VITALS_ACUITY_OXYGENATION_UNSTABLE
        or state.sympathetic_activation >= VITALS_ACUITY_SYMPATHETIC_UNSTABLE
    ):
        return "unstable"
    return "routine"


def _generate_vitals(
    state: PhysiologicalState,
    patient: PatientProfile,
    day: int,
    admission_time: datetime,
    rng: np.random.Generator,
    disease_id: str = "",
    nurse_id: str = "",
    ventricular_rate: VentricularRateCourse | None = None,
    oxygen: OxygenCourse | None = None,
) -> list[VitalSignRecord]:
    """Generate vital sign measurements for this day.

    ``oxygen`` is the stay's oxygen course (Issue #3469): the on / off state,
    device and flow carry across the readings and days; without one the day
    starts on room air. The per-reading ``_o2_for`` draws are still made, so
    the RNG stream is the same with or without it.

    ``ventricular_rate`` is the stay's ventricular-rate course of an
    arrhythmia protocol (Issue #3274); the draws are the same with or
    without it.

    Realistic patterns:
    - Routine full vitals (T/HR/BP/RR/SpO2) at scheduled rounds (acuity-based frequency)
    - Continuous bedside monitoring (HR/SpO2 only) for unstable / respiratory patients
    - Event-driven re-checks: febrile recheck (Temp only), low SpO2 recheck
    - Within-set time offsets (BP/HR same moment, Temp ±30s, RR ±60s)
    """
    vitals: list[VitalSignRecord] = []
    tier = monitoring_tier(state, disease_id, day)
    is_unstable = tier == "unstable"
    is_respiratory = (
        disease_id in _RESPIRATORY_DISEASES
        or disease_id == "heart_failure_exacerbation"
        or state.oxygenation_impairment >= VITALS_ACUITY_OXYGENATION_UNSTABLE
    )

    # Issue #911: stabilize AVPU per (patient, day) to eliminate intra-day
    # AVPU fluctuation. Without this, ``_loc_for`` samples per-vital and
    # returns different AVPU categories on the same day (e.g. V at 08:00,
    # P at 14:00) purely because ``rng.random() < 0.7`` fires per call.
    # The per-vital variability creates artificial ``AVPU=U + GCS=15``
    # same-day pairs when consumers join by day (audit fingerprint:
    # median GCS=14 across every AVPU category, 52 % same-day contradictions).
    #
    # RNG-neutral: sample once via a per-day sub-RNG derived from
    # ``sha256("avpu:<patient>:<day>")`` — the master ``rng`` is left
    # untouched by this pre-computation. Every ``_emit`` call that would
    # have consumed the master ``rng`` in ``_loc_for`` still does so (so
    # downstream vitals see the same master-rng stream); the closure
    # simply substitutes the cached day-stable AVPU for the returned
    # value. See ``feedback_rng_neutral_additive_field`` /
    # ``feedback_rng_shift_patient_cache_cascade`` — same pattern.
    count("avpu.caller.ward_day_stable")
    _stable_day_avpu = _loc_for(state, disease_id, day, determinism.default_rng(avpu_day_seed(patient.patient_id, day)))

    # Routine full-vitals schedule by acuity
    # Critically unstable (septic shock, acute MI, hemorrhagic stroke, subdural
    # hematoma, severe trauma): q1-2h. Set defined in
    # `clinosim.modules.disease.acuity.CRITICAL_MONITORING_DISEASES` — Issue
    # #563 added `subdural_hematoma` to close the drift with EMERGENCY_PRIORITY.
    if tier == "critical":
        full_hours = list(range(VITALS_Q2H_HOURS_START, VITALS_Q2H_HOURS_END_EXCLUSIVE, VITALS_Q2H_HOURS_STEP))
    elif is_unstable:
        full_hours = list(VITALS_Q4H_HOURS)
    elif day <= VITALS_EARLY_DAY_MAX:
        full_hours = list(VITALS_Q6H_HOURS)
    elif state.inflammation_level < VITALS_BID_STABLE_INFLAMMATION_MAX and day >= VITALS_BID_STABLE_MIN_DAY:
        full_hours = list(VITALS_BID_STABLE_HOURS)
    else:
        full_hours = list(VITALS_TID_HOURS)

    o2_draws: list[tuple[int, datetime, float, tuple[bool, float | None, str]]] = []

    def _emit(time: datetime, *, fields: set[str], raw: dict, note: str = "") -> None:
        """Emit a VitalSignRecord with only the specified fields populated."""
        if "spo2" in fields:
            # The draw is consumed here; the oxygen state it feeds is resolved
            # in time order once the day's readings are all made (below).
            o2_draws.append((len(vitals), time, raw["spo2"], _o2_for(raw["spo2"], disease_id, rng)))
        # Issue #911: preserve master-rng consumption for downstream
        # determinism (call _loc_for and discard) but return the per-day
        # stable AVPU. See the ``_stable_day_avpu`` derivation above.
        if "loc" in fields:
            count("avpu.caller.ward_reading")
            _loc_for(state, disease_id, day, rng)  # RNG consumption preserved
            loc = _stable_day_avpu
        else:
            loc = ""
        # Pain only with full set
        pain = None
        if "pain" in fields:
            pain = _pain_score(state, day, rng)
        vitals.append(
            VitalSignRecord(
                timestamp=time,
                temperature_celsius=round(raw["temperature"], 1) if "temp" in fields else None,
                heart_rate=int(round(raw["heart_rate"])) if "hr" in fields else None,
                systolic_bp=int(round(raw["systolic_bp"])) if "bp" in fields else None,
                diastolic_bp=int(round(raw["diastolic_bp"])) if "bp" in fields else None,
                respiratory_rate=int(round(raw["respiratory_rate"])) if "rr" in fields else None,
                spo2=round(raw["spo2"], 1) if "spo2" in fields else None,
                pain_score=pain,
                consciousness_level=loc,
                # Issue #3644: a row that did not measure SpO2 did not measure oxygen,
                # so it does not assert the patient is off oxygen.
                on_supplemental_oxygen=False if "spo2" in fields else None,
                nursing_note=note,
                measured_by=nurse_id,
                data_source="manual",
            )
        )

    # 1. Routine full vitals at scheduled rounds
    for hour in full_hours:
        vit_time = datetime(admission_time.year, admission_time.month, admission_time.day, hour, 0) + timedelta(
            days=day
        )  # noqa: E501
        if vit_time < admission_time:
            continue
        raw = _make_raw(state, patient, vit_time, rng, ventricular_rate)
        actual_time = vit_time + timedelta(minutes=float(rng.normal(0, VITALS_FULL_JITTER_MIN_SD)))

        # CIF stores English nursing notes (AD-30). JP translation at FHIR output.
        note_parts = []
        if raw["temperature"] >= FEVER_THRESHOLD_C:
            note_parts.append("febrile")
        if raw["spo2"] < VITALS_SPO2_LOW_NOTE_THRESHOLD:
            note_parts.append("SpO2 low, O2 adjusted")
        if state.inflammation_level < VITALS_IMPROVING_NOTE_INFLAMMATION_MAX and day >= VITALS_IMPROVING_NOTE_MIN_DAY:
            note_parts.append("improving, appetite good")
        if day == 0 and hour == full_hours[0]:
            note_parts.append("admission assessment completed")
        note = ". ".join(note_parts) + "." if note_parts else ""

        _emit(actual_time, fields={"temp", "hr", "bp", "rr", "spo2", "pain", "loc"}, raw=raw, note=note)

        # 1a. Febrile re-check: re-measure temperature 30-60 min later
        if raw["temperature"] >= HIGH_FEVER_RECHECK_C and rng.random() < FEBRILE_RECHECK_PROB:
            recheck_time = actual_time + timedelta(minutes=int(rng.uniform(*FEBRILE_RECHECK_WINDOW_MIN)))
            recheck_raw = _make_raw(state, patient, recheck_time, rng, ventricular_rate)
            _emit(
                recheck_time,
                fields={"temp"},
                raw=recheck_raw,
                note=_febrile_recheck_note(actual_time, recheck_time),
            )

    # 2. Continuous bedside monitoring (HR + SpO2 only) every ~2h
    #    for unstable / respiratory / cardiac patients
    if tier != "routine" or is_respiratory:
        full_hour_set = set(full_hours)
        # Pick hours not already covered by full vitals
        monitor_hours = [
            h
            for h in range(VITALS_MONITOR_HOURS_START, VITALS_MONITOR_HOURS_END_EXCLUSIVE, VITALS_MONITOR_HOURS_STEP)
            if h not in full_hour_set
        ]
        for hour in monitor_hours:
            mon_time = datetime(admission_time.year, admission_time.month, admission_time.day, hour, 0) + timedelta(
                days=day
            )  # noqa: E501
            if mon_time < admission_time:
                continue
            mon_time += timedelta(minutes=float(rng.normal(0, VITALS_MONITOR_JITTER_MIN_SD)))
            raw = _make_raw(state, patient, mon_time, rng, ventricular_rate)
            _emit(mon_time, fields={"hr", "spo2"}, raw=raw, note="continuous monitor")

    # Issue #3469: oxygen is a state of the stay, resolved chronologically.
    resolved = resolve_oxygen(oxygen if oxygen is not None else OxygenCourse(), o2_draws, state, disease_id)
    for i, (on_o2, flow, device, spo2) in resolved.items():
        vitals[i] = replace(
            vitals[i],
            spo2=round(spo2, 1),
            on_supplemental_oxygen=on_o2,
            oxygen_flow_rate_lpm=round_oxygen_flow(flow),
            oxygen_delivery_device=device,
        )

    return vitals
