"""Discharge gate — readmission risk, mortality evaluation, discharge-ready
criteria.

Extracted from ``simulator/helpers.py`` (Issue #544) so a maintainer working on
discharge logic finds all three concerns in one topic-owned file, rather than a
491-line grab-bag that also holds mortality, department routing, and locale
translation. Callers that historically imported these names from
``simulator/helpers`` continue to work — helpers.py re-exports them for one
deprecation cycle.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

import numpy as np

from clinosim.codes.hl7_encounter import DischargeDisposition
from clinosim.locale.loader import load_care_practice
from clinosim.modules.disease.protocol import DiseaseProtocol
from clinosim.modules.disease.severity import SEVERITY_SCORE_RANGES
from clinosim.modules.physiology.engine import perfusion_acute_reading
from clinosim.modules.population.engine import LifeEvent
from clinosim.simulator._discharge_gate_thresholds import (
    MAX_READMISSION_SEVERITY_LIFT,
    MIN_READMISSION_SEVERITY_LIFT,
    MORTALITY_DAILY_RATE_FALLBACK,
    MORTALITY_DEFAULT_AGE,
    MORTALITY_LOW_PERFUSION_MULTIPLIER,
    MORTALITY_LOW_PERFUSION_THRESHOLD,
    READMISSION_ORIGINAL_SEVERITY_FALLBACK,
)
from clinosim.simulator._parameters import load_discharge_gate
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import OrderResult, VitalSignRecord
from clinosim.types.output import CIFPatientRecord


def _evaluate_readmission(
    record: CIFPatientRecord,
    person: Any,
    disease_id: str,
    protocol: DiseaseProtocol,
    country_key: str,
    rng: np.random.Generator,
) -> LifeEvent | None:
    """Evaluate 30-day readmission probability and generate event if triggered.

    Uses YAML benchmark rates as the TARGET rate. Risk modifiers adjust around
    the benchmark but the final rate is clamped near the benchmark range.
    """
    gate_values = load_discharge_gate()
    if not protocol.readmission_eligible:
        return None

    benchmarks = protocol.outcome_benchmarks.get(country_key, {})
    base_rate = benchmarks.get("thirty_day_readmission", gate_values.readmission.base_rate_default)

    rate = base_rate
    modifier = 1.0

    if record.physiological_states:
        final_infl = record.physiological_states[-1].inflammation_level
        if final_infl > gate_values.readmission.final_inflammation.above:
            modifier *= gate_values.readmission.final_inflammation.multiplier

    age = record.patient.age
    if age >= gate_values.readmission.oldest_age.from_years:
        modifier *= gate_values.readmission.oldest_age.multiplier
    elif age >= gate_values.readmission.older_age.from_years:
        modifier *= gate_values.readmission.older_age.multiplier

    n_chronic = len(record.patient.chronic_conditions)
    modifier += n_chronic * gate_values.readmission.per_chronic_condition

    if record.clinical_diagnosis.missed_diagnoses:
        modifier *= gate_values.readmission.missed_diagnosis_multiplier

    rate = base_rate * modifier
    rate = min(rate, base_rate * gate_values.readmission.rate_cap_multiplier)

    if rng.random() >= rate:
        return None

    # F1: anchor to *this record's own* discharge, not
    # person.last_discharge_date — the latter is mutated in-place by
    # `_deactivate_to_layer1` after every admission and can silently attach a
    # readmission chain from an EARLIER admission to a LATER admission.
    enc = record.encounters[0] if record.encounters else None
    discharge_date = enc.discharge_datetime.date() if enc and enc.discharge_datetime else None
    if not discharge_date:
        return None

    readmit_days = int(
        rng.integers(
            gate_values.readmission.days_after_discharge.min, gate_values.readmission.days_after_discharge.max_exclusive
        )
    )
    readmit_date = discharge_date + timedelta(days=readmit_days)

    original_severity = READMISSION_ORIGINAL_SEVERITY_FALLBACK
    if record.physiological_states:
        original_severity = record.physiological_states[0].inflammation_level
    readmit_severity = min(
        1.0, original_severity + float(rng.uniform(MIN_READMISSION_SEVERITY_LIFT, MAX_READMISSION_SEVERITY_LIFT))
    )
    # Issue #2132: the inflammation proxy is ~0 for non-inflammatory admissions
    # (depression, alcohol withdrawal); never below the disease's minimum.
    minimum = getattr(protocol, "minimum_severity", None)
    if minimum in SEVERITY_SCORE_RANGES:
        readmit_severity = max(readmit_severity, SEVERITY_SCORE_RANGES[minimum][0])

    return LifeEvent(
        person_id=person.person_id,
        event_type="readmission",
        event_date=readmit_date,
        severity=readmit_severity,
        disease_id=disease_id,
        requires_hospital=True,
        condition_type="known_disease",
        is_readmission=True,
        prior_encounter_id=enc.encounter_id if enc else None,
        readmission_number=(record.readmission_number or 0) + 1,
    )


def is_hypoperfusion_recorded(vitals: Iterable[VitalSignRecord], results: Iterable[OrderResult] = ()) -> bool:
    """True when the record of the ``hypoperfusion.window_hours`` (``discharge_gate.yaml``) up to
    the latest recorded blood pressure shows hypoperfusion (Issue #4574): a
    systolic blood pressure below ``hypoperfusion.systolic_bp_below`` or a
    lactate above ``hypoperfusion.lactate_above`` (the SHARC
    cardiogenic shock definition, ``discharge_gate.yaml``). False without
    a recorded blood pressure. RNG-free."""
    gate_values = load_discharge_gate()
    readings = [(v.recorded_datetime, v.systolic_bp) for v in vitals if v.systolic_bp is not None]
    if not readings:
        return False
    latest = max(t for t, _ in readings)
    since = latest - timedelta(hours=gate_values.hypoperfusion.window_hours)
    if any(t > since and sbp < gate_values.hypoperfusion.systolic_bp_below for t, sbp in readings):
        return True
    return any(
        r.lab_name == gate_values.hypoperfusion.lactate_lab
        and isinstance(r.value, (int, float))
        and since < r.result_datetime <= latest
        and r.value > gate_values.hypoperfusion.lactate_above
        for r in results
    )


def is_unsafe_for_home(
    state: PhysiologicalState,
    symptom_floor: dict[str, float] | None,
    *,
    on_vasoactive_support: bool = False,
    hypoperfusion_in_record: bool = True,
) -> bool:
    """True while the patient cannot be sent home (Issues #2055, #2084, #2239):
    uncontrolled autonomic symptoms, hypoxemia or impaired consciousness beyond
    the chronic baseline, hypoperfusion beyond the chronic shortfall (Issue
    #4539), or uncontrolled systemic inflammation;
    or a vasopressor / inotrope infusion within the observation period before
    discharge (``on_vasoactive_support``, Issue #3270 — the pressure it
    maintains is not the patient's own).

    The hypoperfusion counts only when ``hypoperfusion_in_record`` (Issue
    #4574): the stay extension and the disposition pass
    ``hypoperfusion_recorded`` of the stay's record, so a patient is kept or
    sent to a skilled nursing facility for hypoperfusion only while the
    record shows it; the early-release gate keeps the default."""
    gate_values = load_discharge_gate()
    floor = symptom_floor or {}
    return (
        on_vasoactive_support
        or state.sympathetic_activation >= gate_values.discharge.sympathetic_below
        or state.oxygenation_impairment - floor.get("oxygenation_impairment", 0.0)
        > gate_values.discharge.max_oxygenation_excess
        or state.consciousness_impairment - floor.get("consciousness_impairment", 0.0)
        >= gate_values.discharge.consciousness_excess_below
        or (hypoperfusion_in_record and perfusion_acute_reading(state) < gate_values.discharge.min_perfusion_safe)
        or state.inflammation_level >= gate_values.discharge.inflammation_unsafe_at
    )


def discharge_disposition_for(
    final_state: PhysiologicalState,
    symptom_floor: dict[str, float] | None,
    died: bool,
    *,
    on_vasoactive_support: bool = False,
    findings_unresolved: bool = False,
    hypoperfusion_in_record: bool = True,
) -> DischargeDisposition:
    """Expired, skilled nursing facility (still unsafe at the end of the stay,
    or a fever still present at the extension cap, Issue #3637), or home
    (Issue #2084). ``hypoperfusion_in_record`` as for ``unsafe_for_home``
    (Issue #4574)."""
    if died:
        return DischargeDisposition.EXP
    if findings_unresolved or is_unsafe_for_home(
        final_state,
        symptom_floor,
        on_vasoactive_support=on_vasoactive_support,
        hypoperfusion_in_record=hypoperfusion_in_record,
    ):
        return DischargeDisposition.SNF
    return DischargeDisposition.HOME


def facility_discharge_probability(
    age: int, discharge_barthel: int | None, marital_status: str, country_key: str
) -> float:
    """Probability that a live discharge the state allows home is sent on to a
    nursing facility instead (Issue #4585), from what the record shows: age,
    the discharge-day Barthel index and the marital status (a recorded proxy of
    living alone). ``rate * weights / expected_compound`` of the age band
    (``locale/<cc>/care_practice.yaml`` ``discharge_facility``): the weights
    move the risk towards the dependent and the unpartnered, the division by
    the band's mean weight keeps the band's share at its ``rate``. A missing
    Barthel index carries the neutral weight 1. RNG-free."""
    cfg = load_care_practice(country_key).discharge_facility
    band = None
    for b in cfg.age_bands:
        if age >= b.min_age:
            band = b
    if band is None:
        return 0.0
    weight = 1.0
    if discharge_barthel is not None:
        for step in cfg.barthel_steps:
            if step.max is None or discharge_barthel <= step.max:
                weight = step.weight
                break
    weight *= cfg.marital_weights.get(marital_status, cfg.marital_default_weight)
    return min(cfg.probability_cap, band.rate * weight / band.expected_compound)


def sample_sent_to_facility(
    rng: np.random.Generator, age: int, discharge_barthel: int | None, marital_status: str, country_key: str
) -> bool:
    """The facility draw of a live discharge (``facility_discharge_probability``),
    one draw on the stay's ``rng`` (none when the probability is 0)."""
    p = facility_discharge_probability(age, discharge_barthel, marital_status, country_key)
    if p <= 0.0:
        return False
    return bool(rng.random() < p)


def _check_discharge_ready(
    state: PhysiologicalState,
    day: int,
    country_key: str,
    symptom_floor: dict[str, float] | None = None,
) -> bool:
    """Check if patient meets state-based discharge criteria.

    Common criteria across diseases: inflammation resolving (CRP proxy),
    hemodynamically stable (perfusion), no acute organ dysfunction.
    The thresholds are the country's (``locale/<cc>/care_practice.yaml``
    ``discharge_criteria``): JP stricter, US earlier discharge once clinically
    stable. The reasons that block a release whatever the state (vasoactive
    support, unresolved AKI or fever, ventilation, an uncontrolled ventricular
    rate) are the named criteria of ``clinical_course.discharge_criteria``
    (Issue #4142), which the day loop checks before this gate.
    """
    # anemia_level < 0.60 ≈ Hgb > 7.0 g/dL for females and > 8.7 for males —
    # no patient should be discharged with Hgb below transfusion trigger.
    anemia_ok = state.anemia_level < load_discharge_gate().discharge.anemia_below
    # Autonomic symptoms, oxygenation, consciousness and perfusion safe for home.
    symptoms_ok = not is_unsafe_for_home(state, symptom_floor)

    # Issue #3142: the country's criteria (locale/<cc>/care_practice.yaml).
    criteria = load_care_practice(country_key).discharge_criteria
    return (
        state.inflammation_level < criteria.max_inflammation
        and perfusion_acute_reading(state) > criteria.min_perfusion
        and state.renal_function > criteria.min_renal
        and abs(state.volume_status) < criteria.max_volume_abs
        and abs(state.ph_status) < criteria.max_ph_abs
        and anemia_ok
        and symptoms_ok
    )


def extend_stay_for_symptoms(
    state: PhysiologicalState,
    los_ceiling: int,
    max_los: int | None,
    symptom_floor: dict[str, float] | None = None,
    *,
    hypoperfusion_in_record: bool = True,
) -> bool:
    """Whether to keep the patient one more day past the sampled stay.

    The sampled target LOS caps the daily loop; a patient whose autonomic
    symptoms are still uncontrolled at that point (e.g. alcohol withdrawal
    peaking on day 2-3) stays on, one day at a time, up to the protocol's
    maximum LOS. Conditions that never raise ``sympathetic_activation``
    never extend. The other reasons to keep a patient at the ceiling
    (vasoactive support up to ``max_extension_days`` past the maximum LOS,
    ventilation, an uncontrolled ventricular rate, unresolved findings) are the
    named criteria of ``clinical_course.discharge_criteria`` (Issue #4142).
    Hypoperfusion keeps the patient only while the day's record shows it
    (``hypoperfusion_in_record``, ``hypoperfusion_recorded``; Issue #4574).
    """
    if max_los is None:
        return False
    return los_ceiling < max_los and is_unsafe_for_home(
        state, symptom_floor, hypoperfusion_in_record=hypoperfusion_in_record
    )


def _mortality_day_weight(day: int) -> float:
    gate_values = load_discharge_gate()
    if gate_values.mortality.day_weight.early.first_day <= day <= gate_values.mortality.day_weight.early.last_day:
        return gate_values.mortality.day_weight.early.weight
    if day > gate_values.mortality.day_weight.late.after_day:
        return gate_values.mortality.day_weight.late.weight
    return gate_values.mortality.day_weight.middle


def mortality_state_multiplier(peak_consciousness: float, peak_oxygenation: float) -> float:
    """Mortality multiplier from the worst consciousness / oxygenation of the
    stay so far (Issue #2098): coma (GCS <= 8 range) and refractory hypoxemia
    carry the risk even after partial recovery, like the ICH score's GCS."""
    gate_values = load_discharge_gate()
    mult = 1.0
    if peak_consciousness >= 0.75:
        mult *= gate_values.mortality.consciousness_multiplier.coma
    elif peak_consciousness >= 0.5:
        mult *= gate_values.mortality.consciousness_multiplier.stupor
    if peak_oxygenation >= 0.7:
        mult *= gate_values.mortality.oxygenation_multiplier.severe_hypoxemia
    elif peak_oxygenation >= 0.5:
        mult *= gate_values.mortality.oxygenation_multiplier.hypoxemia
    return mult


def expected_state_multiplier(protocol: Any) -> float:
    """Average multiplier over the disease's severity mix at presentation
    (``initial_state_impact``), used to renormalise so the disease's overall
    mortality stays at its benchmark while deaths shift to impaired patients."""
    dist = (getattr(protocol, "severity", None) or {}).get("distribution", {}) or {}
    impact = getattr(protocol, "initial_state_impact", None) or {}
    total = sum(float(w) for w in dist.values() if w)
    if total <= 0:
        return 1.0
    expected = 0.0
    for sev, w in dist.items():
        if not w:
            continue
        imp = impact.get(sev) or {}
        expected += (
            float(w)
            / total
            * mortality_state_multiplier(
                float(imp.get("consciousness_impairment", 0.0)), float(imp.get("oxygenation_impairment", 0.0))
            )
        )
    return expected or 1.0


def _evaluate_mortality(
    state: PhysiologicalState,
    patient: Any,
    severity: str,
    day: int,
    rng: np.random.Generator,
    disease_mortality_rate: float = 0.0,
    target_los: int = 14,
    state_relative_risk: float = 1.0,
) -> bool:
    """Daily mortality evaluation using disease-specific benchmark rates.

    If ``disease_mortality_rate`` is provided (from YAML outcome_benchmarks),
    it is the in-hospital mortality of the whole stay, spread by the day weights
    over the ``target_los`` days of the planned stay. A day past the planned
    stay adds no hazard, so a stay that overruns does not die more often than
    the benchmark says (Issue #5173). The draw is made on every day.
    """
    gate_values = load_discharge_gate()
    if disease_mortality_rate > 0:
        # Normalise by the weight total over the planned stay so the summed
        # daily hazard over target_los equals the YAML cumulative rate.
        planned_days = max(target_los, 1)
        weight_total = sum(_mortality_day_weight(d) for d in range(planned_days))
        day_weight = _mortality_day_weight(day) if day < planned_days else 0.0
        daily_base = disease_mortality_rate * day_weight / weight_total
        age = patient.age if hasattr(patient, "age") else MORTALITY_DEFAULT_AGE
        individual_mod = 1.0
        if age >= gate_values.mortality.oldest_age.from_years:
            individual_mod *= gate_values.mortality.disease_rate_oldest_multiplier
        if state.perfusion_status < MORTALITY_LOW_PERFUSION_THRESHOLD:
            individual_mod *= MORTALITY_LOW_PERFUSION_MULTIPLIER
        individual_mod *= state_relative_risk
        individual_mod = min(individual_mod, gate_values.mortality.disease_rate_multiplier_cap)
        return bool(rng.random() < daily_base * individual_mod)
    daily_base = {
        "severe": gate_values.mortality.daily_rate.severe,
        "moderate": gate_values.mortality.daily_rate.moderate,
    }.get(severity, MORTALITY_DAILY_RATE_FALLBACK)
    age = patient.age if hasattr(patient, "age") else MORTALITY_DEFAULT_AGE
    if age >= gate_values.mortality.oldest_age.from_years:
        age_mult = gate_values.mortality.oldest_age.multiplier
    elif age >= gate_values.mortality.old_age.from_years:
        age_mult = gate_values.mortality.old_age.multiplier
    else:
        age_mult = 1.0
    return bool(rng.random() < daily_base * age_mult)
