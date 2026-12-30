"""The day-by-day state machine of an inpatient stay: for each hospital day it advances the patient's clinical state,
orders and results labs and drugs, records vital signs and decides on discharge.

It was split out of `inpatient.py`; its output is the stay's daily records in the CIF.

Contains the per-day loop that drives state update, orders, labs, MAR,
vitals, ADL/IO, complications, and discharge check for each simulated
day of an inpatient encounter. Extracted to reduce `inpatient.py`'s file
size ('s sibling-file convention: `lab_pipeline.py`,
`vitals_pipeline.py`, etc.).

Function bodies moved verbatim; byte-diff-neutral vs pre-extraction.

Background: see Issue #552 for the discussion behind this module.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np

from clinosim import decision_log
from clinosim.codes.drugs import drug_classes, is_same_drug, protocol_drug_name
from clinosim.countries import country_code
from clinosim.fired_counters import count, count_each
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_care_practice, load_diet_type_display, narrative_label
from clinosim.locale.localized import language_slot, localized
from clinosim.modules._shared import (
    sanitize_id_token,
)
from clinosim.modules.clinical_course.complication_handlers import run_complication_handlers
from clinosim.modules.clinical_course.complication_handlers.context import (
    OXYGEN_SUPPORT_NIV,
    ComplicationActionContext,
    ComplicationActionEvent,
)
from clinosim.modules.clinical_course.complication_risk_conditions import ComplicationContext, is_in_drug_class
from clinosim.modules.clinical_course.complications import build_complication, complication_names
from clinosim.modules.clinical_course.discharge_criteria import (
    DISCHARGE_CRITERIA,
    DischargeInputs,
    first_blocking_criterion,
    first_keeping_criterion,
)
from clinosim.modules.clinical_course.engine import (
    apply_diagnosis_modifier,
    clamp_course_resolution,
    compute_diagnosis_effectiveness,
    course_time_scale,
    evaluate_complications,
    get_daily_directive,
    natural_recovery_directive,
    toward_zero_axes,
)
from clinosim.modules.clinical_course.stay_risk_conditions import expected_risk_multiplier
from clinosim.modules.clinical_course.sustained_complication import (
    SustainedHold,
    advance_holds,
    inflammation_push_hold,
    start_holds,
)
from clinosim.modules.code_status.engine import sample_airway_declined
from clinosim.modules.critical_care.discharge_holds import is_on_ventilator_or_niv
from clinosim.modules.critical_care.escalation import is_airway_escalation_needed, is_icu_escalation_needed, is_in_shock
from clinosim.modules.critical_care.icu_step_down import day_has_icu_support, step_down_day
from clinosim.modules.critical_care.oxygen_course import OxygenCourse, load_oxygen_course_rules
from clinosim.modules.diagnosis.engine import update_differential
from clinosim.modules.disease.authored_steps import authored_step_los_floor
from clinosim.modules.disease.localization import archetype_start_entries
from clinosim.modules.disease.protocol import DiseaseProtocol
from clinosim.modules.drug_safety.hyperkalemia import (
    PotassiumHold,
    hold_supplement_doses_after_late_results,
    potassium_history,
    respond_to_hyperkalemia,
)
from clinosim.modules.drug_safety.sodium_hold import SodiumCourse, hold_doses_after_late_sodium, sodium_course
from clinosim.modules.drug_safety.vital_holds import apply_vital_holds, doses_to_judge
from clinosim.modules.metabolic.ketoacidosis_resolution import (
    ketoacidosis_transition_time,
    load_ketoacidosis_resolution_rules,
    stop_ketoacidosis_infusions,
)
from clinosim.modules.metabolic.ketoacidosis_transition import ketoacidosis_subcutaneous_orders
from clinosim.modules.observation.engine import (
    anticoagulation_indication,
    canonical_lab_name,
    lab_panel_components,
    medications_in_effect,
)
from clinosim.modules.observation.fluid_balance_model import load_fluid_params, volume_status_shift
from clinosim.modules.observation.hemolysis_redraw import is_hemolyzed, load_hemolysis_redraw_rules
from clinosim.modules.observation.order_routing import lab_analytes, lab_order_targets, placed_lab_analytes
from clinosim.modules.observation.true_labs import patient_true_labs
from clinosim.modules.observation.ventricular_rate import (
    VentricularRateCourse,
    is_ventricular_rate_uncontrolled,
    ventricular_rate_course,
)
from clinosim.modules.order.antibiotic_step_down import (
    end_companion_course,
    end_iv_course,
    load_antibiotic_step_down_rules,
    meets_criteria,
    step_down_courses,
    step_down_orders,
)
from clinosim.modules.order.archetype_antibiotic_course import (
    archetype_changes_course,
    end_course,
    escalation_replaces_course,
    responding_courses,
)
from clinosim.modules.order.crystalloid_course import end_crystalloid_courses
from clinosim.modules.order.culture_guided_discharge import derived_isolates, is_judged, is_supported
from clinosim.modules.order.dose_steps import end_scheduled_steps
from clinosim.modules.order.dose_text import split_phases
from clinosim.modules.order.engine import (
    parse_dose_string,
    phased_orders,
    place_daily_lab_orders,
    place_imaging_orders,
    protocol_drug_order_code,
    protocol_drug_order_code_system,
    regimen_order_name,
    repeats_order,
)
from clinosim.modules.order.maintenance_iv_fluid import (
    is_maintenance_iv_fluid_stopped,
    load_maintenance_iv_fluid_rules,
    stop_maintenance_iv_fluid,
)
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.medication_course import has_placed_order, running_order
from clinosim.modules.order.pediatric_dose import ChildDosing, child_dosing
from clinosim.modules.order.source_control_course import (
    apply_source_control_courses,
    cap_step_down_course,
    escalation_course_days,
)
from clinosim.modules.order.step_down import continue_parenteral_while_nil_by_mouth, is_step_down_order
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ANTITHROMBOTIC_PLAN,
    STOP_REASON_ARCHETYPE_SWITCH,
    STOP_REASON_COMPLICATION_HOLD,
    STOP_REASON_INTERACTION_YIELD,
    is_stop_marker,
    stop_marker_order,
)
from clinosim.modules.order.treatment_classifier import (
    classify_encounter_treatment,
    classify_escalation_treatment,
)
from clinosim.modules.physiology.engine import (
    apply_state_delta,
    lab_state_lag,
    medication_flags_from_context,
    scenario_flags_from_protocol,
    state_during_stay,
    update,
)
from clinosim.modules.procedure.engine import (
    build_intubation_procedure,
    build_transfusion_procedure,
    transfusion_delay_minutes,
    transfusion_hemoglobin_trigger,
    transfusion_shock_index_trigger,
)
from clinosim.modules.renal.aki_response import (
    AkiCourse,
    LactateCourse,
    aki_course,
    date_aki_complications,
    has_unresolved_discharge_findings,
    lactate_course,
)
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.modules.renal.renal_replacement import (
    decay_dialysis_clearance,
    load_renal_replacement_rules,
    renal_replacement_step,
    start_session,
)
from clinosim.modules.staff.engine import (
    FALLBACK_NURSE_ID,
    StaffRoster,
    assign_staff,
)
from clinosim.simulator._daily_loop_thresholds import (
    MIN_TREATMENT_ESCALATION_INFLAMMATION,
    TREATMENT_ESCALATION_DAY,
)
from clinosim.simulator._parameters import load_daily_loop
from clinosim.simulator._stay_thresholds import (
    TRANSFUSION_ANEMIA_LIFT,
    TRANSFUSION_VOLUME_LIFT,
)
from clinosim.simulator.diagnosis_rules import day1_imaging_findings, lab_finding_rules
from clinosim.simulator.discharge_gate import (
    _check_discharge_ready,
    _evaluate_mortality,
    expected_state_multiplier,
    extend_stay_for_symptoms,
    is_hypoperfusion_recorded,
    mortality_state_multiplier,
)
from clinosim.simulator.inpatient_dialysis import maintenance_session, post_dialysis_doses
from clinosim.simulator.lab_pipeline import _run_lab_result_pipeline
from clinosim.simulator.medication_pipeline import (
    _place_chronic_monitoring_orders,
    generate_prn_administrations,
)
from clinosim.simulator.mixed_condition import CoDiseaseCourse
from clinosim.simulator.oral_intake import (
    apply_oral_intake_holds,
    first_npo_readings,
    load_oral_intake_rules,
    npo_reason_at,
)
from clinosim.simulator.vasoactive_support import (
    has_vasoactive_infusion_during,
    has_vasoactive_support_after,
    hospital_day_start,
    load_vasoactive_weaning_rules,
    stop_weaned_vasoactive_infusions,
)
from clinosim.simulator.vasopressor_initiation import (
    first_line_vasopressor,
    is_add_on_vasopressor_indicated,
    is_vasopressor_start,
    vasopressor_start_time,
)
from clinosim.simulator.vitals_pipeline import (
    _generate_adl_assessment,
    _generate_daily_io,
    _generate_vitals,
    lower_consciousness_from,
    oxygen_saturation_for_lab,
    put_on_niv,
    put_on_ventilator,
)
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.complication_discharge import StayBleedHold
from clinosim.types.config import HealthcareSystemConfig
from clinosim.types.drug_safety import SafetySkipEntry, SafetyVerdict
from clinosim.types.encounter import (
    MedicationAdministration,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
    VitalSignRecord,
)
from clinosim.types.patient import PatientProfile


def _is_dvt_prophylaxis_planned(
    patient: Any,
    protocol: Any,
    admission_datetime: datetime,
    target_los: int,
    *,
    orders: list[Order],
    country: str,
) -> bool:
    """Whether the prophylaxis module will order pharmacologic VTE prophylaxis
    for this stay (its order is added after the loop): the module's own
    eligibility rule (``dvt_prophylaxis_skip``), evaluated with the planned LOS,
    the protocol's primary diagnosis and the admission ``orders`` (a stay on a
    therapeutic anticoagulation plans none, Issue #4318)."""
    from types import SimpleNamespace

    from clinosim.modules.prophylaxis.engine import dvt_prophylaxis_skip

    encounter = SimpleNamespace(
        admission_datetime=admission_datetime,
        discharge_datetime=admission_datetime + timedelta(days=max(target_los, 1)),
    )
    primary = str(((getattr(protocol, "icd_codes", None) or {}).get("primary")) or "")
    skip, _reason = dvt_prophylaxis_skip(
        patient=patient, encounter=encounter, admission_dx_code=primary, orders=orders, country=country
    )
    return not skip


def _complication_context(
    patient: Any,
    orders: list,
    admission_datetime: datetime,
    *,
    icu_day: int | None,
    intubated_day: int | None,
    surgery_day: int | None,
    procedures: list,
    dvt_prophylaxis: bool | None = None,
    lab_results: list | None = None,
) -> ComplicationContext:
    """Stay context for context-dependent complication risk factors (Issue #2101)."""
    meds = [o for o in orders if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.PLACED]
    antibiotic_days = [
        (o.ordered_datetime.date() - admission_datetime.date()).days
        for o in meds
        if is_in_drug_class(o.display_name or "", "antibiotic")
    ]
    return ComplicationContext(
        icu_day=icu_day,
        intubated_day=intubated_day,
        surgery_day=surgery_day,
        antibiotic_start_day=min(antibiotic_days) if antibiotic_days else None,
        medications={o.display_name or "" for o in meds},
        home_medications={m.drug_name or "" for m in getattr(patient, "current_medications", []) or []},
        procedure_types={getattr(p, "procedure_type", "") for p in procedures},
        dvt_prophylaxis=dvt_prophylaxis,
        lab_results=lab_results if lab_results is not None else [],
    )


SYMPTOM_AXES: tuple[str, ...] = (
    "sympathetic_activation",
    "pain_level",
    "oxygenation_impairment",
    "consciousness_impairment",
)


def apply_postoperative_pain(state: PhysiologicalState, day: int, surgery: tuple[int, float] | None) -> None:
    """Raise pain to the procedure's post-operative level on the operative day
    (Issue #2080); daily recovery lowers it afterwards."""
    if surgery is not None and day == surgery[0] and state.pain_level < surgery[1]:
        state.pain_level = surgery[1]


def apply_symptom_floor(state: PhysiologicalState, floor: dict[str, float]) -> None:
    """Keep symptom axes at or above the patient's chronic baseline.

    Daily recovery lowers the symptom axes toward 0; a patient with chronic
    hypoxemia or joint pain returns to that baseline, not to 0 (Issue #2061).
    """
    for axis, value in floor.items():
        if getattr(state, axis) < value:
            setattr(state, axis, value)


@dataclass
class DailyLoopResult:
    """Everything the day-by-day loop generated for one inpatient stay."""

    orders: list[Order]
    lab_results: list[OrderResult]
    vitals: list[VitalSignRecord]
    mars: list[MedicationAdministration]
    io_records: list
    adl_assessments: list
    state_history: list[PhysiologicalState]
    # Phase 1a schema: entries are dicts with onset_day / onset_datetime /
    # source (see clinosim.modules.clinical_course.complications for the canonical shape);
    # typed as CIFPatientRecord.complications_occurred.
    complications: list[dict[str, Any] | str]
    death_occurred: bool
    icu_transferred: bool
    icu_transferred_day: int  # C5-22: day of ICU transfer, -1 when none
    escalation_procedures: list  # Issue #2091: state-driven intubation records
    differential: Any
    actual_los: int
    # Issue #3270: a vasopressor / inotrope infusion ran within the observation
    # period before discharge (only when the stay reached its hard cap).
    on_vasoactive_support: bool = False
    # Issue #3281: the final creatinine meets the AKI definition.
    aki_at_discharge: bool = False
    # Issues #3637, #3830: the stay reached its extension cap with the discharge findings unresolved
    # (AKI still worsening, a fever, or the potassium / total CO2 of kidney failure).
    findings_unresolved_at_discharge: bool = False
    # Issue #3539: the final lactate is at or above the metformin hold threshold.
    lactate_high_at_discharge: bool = False
    # Issue #4574: the record of the last day shows hypoperfusion (``hypoperfusion_recorded``),
    # so a low perfusion still counts against a home discharge.
    hypoperfusion_in_record_at_discharge: bool = True
    # Issue #3551: the patient decided against intubation, so the airway escalation
    # did not intubate (the code-status enricher assigns a tier that declines it).
    airway_declined: bool = False
    # Issue #3555: the hospital day (0-based) the patient moved back to the ward
    # from the ICU; None while in the ICU at discharge or death, or without a
    # transfer.
    icu_discharge_day: int | None = None
    # Issue #4430: the doses of the whole calendar day of the discharge (empty
    # after a death); the record keeps those at or before the discharge time.
    discharge_day_mars: list[MedicationAdministration] = field(default_factory=list)
    # Issue #4457: the stay's hold of antithrombotics for an intracranial bleed (None: none).
    bleed_hold: StayBleedHold | None = None


@dataclass
class _Stay:
    """The fixed inputs of one stay's daily loop."""

    patient: PatientProfile
    disease_id: str
    protocol: DiseaseProtocol
    archetype: str
    admission_datetime: datetime
    target_los: int
    healthcare: HealthcareSystemConfig
    roster: StaffRoster
    rng: np.random.Generator
    chronic_monitoring: list[dict] | None
    country_key: str
    min_los: int
    hospital_state: Any
    hospital_ops: dict | None
    attending_id: str
    department: str
    severity: str
    encounter_id: str
    imaging_seq: dict[str, int]
    symptom_floor: dict[str, float] | None
    max_los: int | None
    surgery: tuple[int, float] | None
    prior_procedures: list | None
    # A minor's (age in months, weight at admission) for weight-based doses
    # (Issue #3004); None for an adult.
    child: ChildDosing | None = None
    # Issue #3392: the course of the co-disease of a mixed admission (None for a
    # stay with one disease).
    co_disease: CoDiseaseCourse | None = None
    # ED arrival of a via-ED admission (Issue #3434): the work-up is ordered in
    # the ED, so its first doses are given from the order, not from the
    # admission; None for a stay not admitted through the ED.
    ed_start: datetime | None = None
    # Issue #3633: the person's population-level death date when it falls on
    # or after the admission; the stay ends in death on that date.
    population_death_date: date | None = None
    # Issue #4591 (test-only, set by ``run_forced`` alone): the stay includes
    # this hospital day with the patient alive; None for every population run.
    alive_through_day: int | None = None
    # Issue #4728: hospital-day offset (calendar days after the admission date) of the first post-operative
    # rehabilitation session of the stay; the stay ends on a later date. None for a stay with no rehabilitation.
    rehab_first_day: int | None = None
    # Issue #4699: (hospital day, state impacts) of an operation decided at admission but done later (a bypass).
    operation_impacts: tuple | None = None
    # The run's master seed: the outpatient dialysis session of the admission day
    # starts at a minute drawn from it (Issue #4662).
    master_seed: int = 0

    @property
    def country(self) -> str:
        return country_code(self.country_key)

    @property
    def ed_window(self) -> tuple[datetime, datetime] | None:
        """``[ED arrival, admission)`` of a stay admitted through the ED (Issue #4099); None otherwise."""
        return (self.ed_start, self.admission_datetime) if self.ed_start is not None else None


@dataclass
class _Run:
    """What the daily loop accumulates and carries from one day to the next."""

    state: PhysiologicalState
    differential: Any
    orders: list[Order]
    dvt_prophylaxis_planned: bool
    lab_results: list[OrderResult] = field(default_factory=list)
    vitals: list[VitalSignRecord] = field(default_factory=list)
    mars: list[MedicationAdministration] = field(default_factory=list)
    prn_last_given: dict[str, datetime] = field(default_factory=dict)  # Issue #2085: PRN order -> last dose time
    io_records: list = field(default_factory=list)
    adl_assessments: list = field(default_factory=list)
    state_history: list[PhysiologicalState] = field(default_factory=list)
    # Issue #4546: the state at the start of each hospital day (before the day's update), by day
    day_start_states: list[PhysiologicalState] = field(default_factory=list)
    active_complications: set[str] = field(default_factory=set)
    # Issue #3827: effects a complication holds while its driver lasts, by (complication, state variable)
    sustained: dict[tuple[str, str], SustainedHold] = field(default_factory=dict)
    complications: list[dict[str, Any] | str] = field(default_factory=list)
    death_occurred: bool = False
    icu_transferred: bool = False
    icu_transferred_day: int = -1  # C5-22: day of ICU transfer
    icu_support: list[bool] = field(default_factory=list)  # Issue #3555: per hospital day, ICU-level support
    icu_trigger_days: set[int] = field(default_factory=set)  # Issue #3555: days an ICU-transfer complication began
    intubated: bool = False
    intubated_day: int | None = None  # Issue #2101: complication context
    airway_declined: bool = False  # Issue #3551: the airway threshold was crossed, the patient declined intubation
    airway_decided: bool = (
        False  # the stay's one draw of that decision has been made (``airway_declined`` is its result)
    )
    escalation_procedures: list = field(default_factory=list)  # Issue #2091: state-driven intubation records
    prev_diet: str = ""  # last diet ordered for this patient
    oral_diet_since_day: int | None = None  # Issue #3409: day the diet first became oral (None: not oral)
    lab_datetime: datetime | None = None  # the most recent morning lab draw (none before day 1)
    potassium_hold: PotassiumHold | None = None  # Issue #2981: hyperkalemia hold, from the first K >= threshold
    hyperkalemia_last_day: int | None = None  # Issue #2981: last day with K >= threshold
    rrt_first_indication_day: int | None = None  # Issue #3830: first day K / total CO2 met the dialysis indication
    rrt_last_session_day: int | None = None  # Issue #3830: day of the latest hemodialysis session
    lactate: LactateCourse = field(default_factory=LactateCourse)  # Issue #3539: lactate course
    sodium: SodiumCourse = field(default_factory=SodiumCourse)  # Issue #5346: sodium course
    aki: AkiCourse = field(default_factory=AkiCourse)  # Issue #3281: creatinine course, KDIGO AKI per result
    oxygen: OxygenCourse = field(default_factory=OxygenCourse)  # Issue #3469: supplemental-oxygen state
    # Issue #5252: the value of each toward-zero axis at the start of the stay, the side the course resolves
    course_onset: dict[str, float] = field(default_factory=dict)
    bleed_hold: StayBleedHold | None = None  # Issue #4457: the stay's intracranial-bleed hold, recorded once


def _is_airway_escalation_allowed(stay: _Stay, run: _Run) -> bool:
    """Issue #3551: the airway is secured only when the patient has not decided
    against intubation (a not-for-intubation or comfort-care status), decided
    once, at the first escalation, from the stay's RNG. The decision is kept on
    the run (asked again, it gives the same answer) and for the code-status
    enricher."""
    if not run.airway_decided:
        run.airway_decided = True
        run.airway_declined = sample_airway_declined(stay.patient.age, stay.country, stay.rng)
    return not run.airway_declined


def _escalate_on_arrival(stay: _Stay, run: _Run) -> None:
    """Presentation already beyond the airway / ICU thresholds (e.g. GCS <= 8 on
    arrival): intubate and transfer on the admission day."""
    if is_airway_escalation_needed(run.state) and _is_airway_escalation_allowed(stay, run):
        run.intubated = True
        run.intubated_day = 0
        run.oxygen.start_ventilation(stay.admission_datetime + timedelta(hours=1))
        run.escalation_procedures.append(
            build_intubation_procedure(
                stay.patient.patient_id,
                stay.encounter_id,
                stay.admission_datetime + timedelta(hours=1),
                stay.country,
                f"PROC-{stay.patient.patient_id}-AIR00",
                performer_id=stay.attending_id,
            )
        )
    if is_icu_escalation_needed(run.state):
        run.icu_transferred = True
        run.icu_transferred_day = 0


def _advance_state(stay: _Stay, run: _Run, day: int) -> None:
    """Apply the day's course directive, dampened when the working diagnosis is
    wrong, plus natural recovery. The state before the update is kept as the
    state at the start of the day (Issue #4546)."""
    patient, protocol = stay.patient, stay.protocol
    # Issue #3931: the course is calibrated to the time to clinical stability.
    time_scale = course_time_scale(stay.disease_id, stay.severity)
    directive = get_daily_directive(
        stay.archetype,
        day,
        patient.physiological_profile,
        protocol_archetypes=protocol.course_archetypes or None,
        age=patient.age,
        rng=stay.rng,
        time_scale=time_scale,
    )

    # Phase 1: Dampen recovery if diagnosis is wrong
    dx_confidence = 0.0
    working_dx = None
    if run.differential.top_candidate:
        dx_confidence = run.differential.top_candidate.probability
        working_dx = run.differential.top_candidate.disease_code
    dx_difficulty = (protocol.diagnostic or {}).get("diagnostic_difficulty", 0.3)
    effectiveness = compute_diagnosis_effectiveness(
        working_dx,
        stay.disease_id,
        dx_confidence,
        day,
        diagnostic_difficulty=dx_difficulty,
    )
    directive = apply_diagnosis_modifier(
        directive,
        effectiveness,
        current_volume=run.state.volume_status,
        current_ph=run.state.ph_status,
        current_glucose=run.state.glucose_status,
    )

    # Phase 2: Natural recovery (small baseline healing)
    nat_directive = natural_recovery_directive(
        day,
        stay.disease_id,
        stay.severity,
        patient.physiological_profile,
        treatment_effectiveness=effectiveness,
        time_scale=time_scale,
        current_volume=run.state.volume_status,
    )
    for var, delta in nat_directive.changes.items():
        directive.changes[var] = directive.changes.get(var, 0.0) + delta
    # Issue #3392: the treated co-disease of a mixed admission resolves.
    if stay.co_disease is not None:
        for var, delta in stay.co_disease.changes_on(day).items():
            directive.changes[var] = directive.changes.get(var, 0.0) + delta

    # Issue #5252: the course resolves the disturbance the admission presented with and stops at normal.
    axes = toward_zero_axes()
    if not run.course_onset:
        run.course_onset = {var: getattr(run.state, var) for var in axes}
    directive = clamp_course_resolution(directive, run.course_onset, {var: getattr(run.state, var) for var in axes})

    # Issue #4546: the state at the start of the day; a lab or vital sign
    # drawn during the day reads the state at its own time (_state_at_time),
    # so the admission labs show the presenting state (Issue #1988: the DKA
    # admission HCO3 below 18 mEq/L) instead of the state after a day of
    # treatment.
    run.day_start_states.append(deepcopy(run.state))
    run.state = update(run.state, directive, timedelta(days=1))
    if stay.symptom_floor:
        apply_symptom_floor(run.state, stay.symptom_floor)
    apply_postoperative_pain(run.state, day, stay.surgery)
    if stay.operation_impacts is not None and day == stay.operation_impacts[0]:
        for var, delta in stay.operation_impacts[1].items():
            apply_state_delta(run.state, var, delta)
    advance_holds(run.state, run.sustained)
    run.state_history.append(deepcopy(run.state))


def _state_at_time(stay: _Stay, run: _Run, day: int, when: datetime) -> PhysiologicalState:
    """The physiological state at ``when`` on or before hospital day ``day``
    (Issue #4546): physiology's ``state_during_stay`` over the state at the
    start of each day so far and the current state as the end of today.
    Without recorded day starts (a caller that did not advance the state) the
    current state is returned."""
    if not run.day_start_states:
        return run.state
    return state_during_stay([*run.day_start_states[: day + 1], run.state], stay.admission_datetime, when)


def _place_daily_lab_and_imaging_orders(stay: _Stay, run: _Run, day: int) -> None:
    """Daily lab orders (from Day 1) with context-dependent frequency, and the
    day's imaging orders."""
    loop_values = load_daily_loop()
    rng, state = stay.rng, run.state
    # Morning lab draw: 05:30-07:00 with jitter
    lab_hour = loop_values.morning_lab_draw.hour
    lab_min = int(
        rng.integers(loop_values.morning_lab_draw.minute_start, loop_values.morning_lab_draw.minute_end_exclusive)
    )
    if rng.random() < loop_values.morning_lab_draw.early.probability:
        lab_hour = loop_values.morning_lab_draw.early.hour
        lab_min = int(
            rng.integers(
                loop_values.morning_lab_draw.early.minute_start, loop_values.morning_lab_draw.early.minute_end_exclusive
            )
        )
    lab_time = datetime(
        stay.admission_datetime.year,
        stay.admission_datetime.month,
        stay.admission_datetime.day,
        lab_hour,
        lab_min,
    ) + timedelta(days=day)
    run.lab_datetime = lab_time

    # Context-dependent lab frequency modulation
    freq_mod = stay.healthcare.lab_frequency_multiplier
    # Severity: severe patients get more frequent labs, mild get fewer
    severity_mult = {
        "severe": loop_values.lab_frequency.severity.severe,
        "moderate": loop_values.lab_frequency.severity.moderate,
        "mild": loop_values.lab_frequency.severity.mild,
    }.get(stay.severity, loop_values.lab_frequency.severity.other)
    freq_mod *= severity_mult
    # Near discharge: reduce routine labs
    if (
        day >= stay.target_los - loop_values.lab_frequency.near_discharge.days_before_target
        and state.inflammation_level < loop_values.lab_frequency.near_discharge.inflammation_below
    ):
        freq_mod *= loop_values.lab_frequency.near_discharge.multiplier
    # Weekend: reduce non-urgent labs
    if lab_time.weekday() >= 5:  # Saturday/Sunday
        freq_mod *= loop_values.lab_frequency.weekend_multiplier
    # Stable patient: reduce after first week
    if (
        day >= loop_values.lab_frequency.late_stay.min_day
        and state.inflammation_level < loop_values.lab_frequency.late_stay.inflammation_below
    ):
        freq_mod *= loop_values.lab_frequency.late_stay.multiplier

    daily_orders = place_daily_lab_orders(
        stay.protocol.model_dump(),
        stay.patient.patient_id,
        stay.encounter_id,
        day,
        lab_time,
        freq_mod,
        rng,
        ordered_by=stay.attending_id,
    )
    run.orders.extend(daily_orders)

    # Imaging orders for day >= 1 (day=0 handled pre-loop in
    # simulate_inpatient_encounter). Counter threads from admission
    # call so IDs are unique across the full encounter.
    daily_imaging = place_imaging_orders(
        stay.protocol,
        stay.encounter_id,
        stay.patient.patient_id,
        stay.admission_datetime,
        day_index=day,
        severity=stay.severity,
        rng=rng,
        sequence_counter=stay.imaging_seq,
    )
    run.orders.extend(daily_imaging)
    _place_complication_monitoring_orders(stay, run, day, lab_time)


def _place_complication_monitoring_orders(stay: _Stay, run: _Run, day: int, lab_time: datetime) -> None:
    """Issue #3827: the labs a complication names (``monitoring_labs``) are drawn
    with the morning labs, so the course of the complication (the DIC
    consumption) is measured. Issue #4175: while the complication is active, read
    from its record (``clinical_course.complication_monitoring``): from the day
    after the onset through the morning its resolution is recorded, or to
    discharge. Nothing is added for a test already ordered for the same draw."""
    from clinosim.modules.clinical_course.complication_labels import complication_label
    from clinosim.modules.clinical_course.complication_monitoring import (
        complications_monitored_on,
        record_complication_resolutions,
    )

    entries = stay.protocol.complications or []
    record_complication_resolutions(run.complications, entries, run.sustained.keys(), day)
    for comp in complications_monitored_on(entries, run.complications, day):
        name = comp.get("name", "")
        for lab_name in comp.get("monitoring_labs", []) or []:
            lab_token = sanitize_id_token(lab_name, 5)
            targets = lab_order_targets(lab_name)
            for idx, target in enumerate(targets):
                # One result per analyte per draw (Issue #3869): a panel order of
                # the draw (BMP, CBC) already holds its components.
                if lab_analytes(target.name) <= placed_lab_analytes(run.orders, lab_time):
                    continue
                count("complication.label.monitoring_order")
                label = {lang: complication_label(name, lang) or name for lang in ("en", "ja")}
                run.orders.append(
                    Order(
                        order_id=f"ORD-{stay.encounter_id}-CMP-D{day}-{lab_token}"
                        + (f"-{idx}" if len(targets) > 1 else ""),
                        patient_id=stay.patient.patient_id,
                        encounter_id=stay.encounter_id,
                        order_type=target.order_type,
                        display_name=target.name,
                        urgency="routine",
                        clinical_intent=t("order_intent.complication_workup", "en", day=day, complication=label["en"]),
                        clinical_intent_ja=t(
                            "order_intent.complication_workup", "ja", day=day, complication=label["ja"]
                        ),
                        ordered_datetime=lab_time,
                        ordered_by=stay.attending_id,
                        status=OrderStatus.PLACED,
                    )
                )


def _expand_panel_orders(orders: list[Order]) -> dict[str, list[Order]]:
    """Expand placed panel orders (e.g. ABG → pH/pCO2/pO2/HCO3; CBC →
    WBC/Hb/Hct/Plt) into component child lab orders, keyed by parent id.

    The children carry the panel as ``panel_key``, so the FHIR builder emits
    them as one panel ServiceRequest with the component results under it; the
    caller drops the parent order, which would otherwise be a second, empty
    order for the same specimen (Issue #2582). Children are kept *separate*
    from the parent order so one specimen-level draw covers the whole panel
    (see Pass 2 in lab_pipeline).
    """
    children_by_parent: dict[str, list[Order]] = {}
    for order in orders:
        if order.order_type.value == "lab" and order.status == OrderStatus.PLACED:
            comps = lab_panel_components(order.display_name)
            if not comps:
                continue
            children: list[Order] = []
            for comp_name in comps:
                children.append(
                    Order(
                        order_id=f"{order.order_id}-{comp_name}",
                        patient_id=order.patient_id,
                        order_type=OrderType.LAB,
                        display_name=comp_name,
                        urgency=order.urgency,
                        clinical_intent=order.clinical_intent,
                        # Issue #871: forward the JA display alongside the EN.
                        clinical_intent_ja=order.clinical_intent_ja,
                        ordered_datetime=order.ordered_datetime,
                        ordered_by=order.ordered_by,
                        encounter_id=order.encounter_id,
                        status=OrderStatus.PLACED,
                        panel_key=canonical_lab_name(order.display_name),
                    )
                )
            children_by_parent[order.order_id] = children
            order.status = OrderStatus.RESULTED
    return children_by_parent


def _transfuse_on_low_hemoglobin(stay: _Stay, run: _Run, day: int, day_results_start: int) -> None:
    """Issue #5084: red cells are given when the latest hemoglobin of today's results is below the disease's
    trigger (``transfusion_rules`` of procedure_rules.yaml), a set delay after that result, so the hemoglobin
    that indicates the transfusion is on the record before it. The transfusion lifts the state's anemia and
    volume axes; the next hemoglobin shows it. No draw."""
    trigger = transfusion_hemoglobin_trigger(stay.disease_id)
    if trigger is None:
        return
    hb = [
        r
        for r in run.lab_results[day_results_start:]
        if r.lab_name == "Hb" and isinstance(r.value, (int, float)) and r.result_datetime is not None
    ]
    if not hb:
        return
    latest = max(hb, key=lambda r: r.result_datetime)
    if float(latest.value) >= trigger:  # type: ignore[arg-type]
        return
    start = latest.result_datetime + timedelta(minutes=transfusion_delay_minutes())
    done = sum(1 for p in run.escalation_procedures if p.procedure_type == "blood_transfusion")
    _give_transfusion(stay, run, start, done)


def _transfuse_on_shock(stay: _Stay, run: _Run, vitals_today: list[VitalSignRecord]) -> None:
    """Issue #5084: a stay of acute hemorrhage (``transfusion_rules`` with a shock index) is transfused after the
    first vital-sign set of today whose shock index (heart rate / systolic pressure) reaches the trigger, a set
    delay after it, whatever the hemoglobin (it lags in acute blood loss). Only vital signs in the acute window
    from admission count; one transfusion a day, and a day that already has one (from a low hemoglobin) gets no
    second."""
    rule = transfusion_shock_index_trigger(stay.disease_id)
    if rule is None:
        return
    trigger, window_hours = rule
    window_end = stay.admission_datetime + timedelta(hours=window_hours)
    shocked = sorted(
        v.recorded_datetime
        for v in vitals_today
        if v.heart_rate
        and v.systolic_bp
        and v.heart_rate / v.systolic_bp >= trigger
        and v.recorded_datetime <= window_end
    )
    if not shocked:
        return
    start = shocked[0] + timedelta(minutes=transfusion_delay_minutes())
    given = [p for p in run.escalation_procedures if p.procedure_type == "blood_transfusion"]
    if any(p.start_datetime.date() == start.date() for p in given):
        return
    _give_transfusion(stay, run, start, len(given))


def _give_transfusion(stay: _Stay, run: _Run, start: datetime, done: int) -> None:
    """Record one transfusion starting at ``start`` (``done`` earlier ones in the stay) and lift the state's
    anemia and volume axes."""
    run.escalation_procedures.append(
        build_transfusion_procedure(
            stay.patient.patient_id,
            stay.encounter_id,
            start,
            stay.country,
            f"PROC-{stay.patient.patient_id}-TRF{done:02d}",
            performer_id=stay.attending_id,
        )
    )
    run.state.anemia_level = max(0.0, run.state.anemia_level - TRANSFUSION_ANEMIA_LIFT)
    run.state.volume_status = min(1.0, run.state.volume_status + TRANSFUSION_VOLUME_LIFT)


def _result_labs(stay: _Stay, run: _Run, day: int) -> int:
    """Result every placed lab order from the state at the day's draw time (the
    admission on day 0, the morning draw after it; Issue #4546), with the
    temporal lag of a slow marker (CRP). Returns the index of the first result
    drawn today."""
    patient, admission_datetime = stay.patient, stay.admission_datetime
    lab_hour = run.lab_datetime.hour if run.lab_datetime is not None else 6  # early morning default
    # J5 (Phase 2a): read every scenario flag (causes_myocardial_injury,
    # causes_vte, future additions) via one helper and splat with **flags
    # so every call site stays in sync. See physiology.engine docstring.
    # Phase 2b (2026-06-24): sibling helper medication_flags_from_context
    # detects warfarin from the medications in effect that day (the rule
    # is owned by `observation.engine.medications_in_effect`). Both
    # helpers spread as **flags so a new flag added to derive_lab_values
    # reaches this site without touching the call.
    med_orders = [o for o in run.orders if o.order_type.value == "medication"]
    # Issue #2293: the same in-effect medication list drives INR generation
    # (the warfarin flag below) and result flagging / therapeutic ranges.
    meds_in_effect = medications_in_effect(patient.current_medications, med_orders, admission_datetime.date(), day)
    # Issue #4372: the therapeutic range row is the one of the indication the
    # stay's protocol treats, else of the patient's chronic condition.
    indication = anticoagulation_indication([stay.disease_id], patient.chronic_conditions)
    flags = {
        **scenario_flags_from_protocol(stay.protocol),
        **medication_flags_from_context(
            patient,
            medication_orders=med_orders,
            admission_date=admission_datetime.date(),
            current_day=day,
        ),
    }
    # Issue #4546: the labs read the state at their draw time — the admission
    # labs the presenting state (Issue #1988: the DKA admission HCO3), the
    # morning labs the state early in the day, not the state at its end.
    drawn_at = run.lab_datetime if (day >= 1 and run.lab_datetime is not None) else admission_datetime
    true_labs_state = _state_at_time(stay, run, day, drawn_at)
    lab_at = admission_datetime + timedelta(days=day)
    # Issue #3649: a blood gas drawn on oxygen reflects the saturation on oxygen.
    sao2 = oxygen_saturation_for_lab(run.oxygen, lab_at, true_labs_state, stay.disease_id)
    true_labs = patient_true_labs(true_labs_state, patient, lab_at, flags, hour=lab_hour, sao2_pct=sao2)

    # A slow marker reads the state its lag before the draw (CRP: physiology's lab_state_lag).
    crp_lag = lab_state_lag("CRP")
    if "CRP" in true_labs and crp_lag:
        lagged_state = _state_at_time(stay, run, day, drawn_at - crp_lag)
        lagged_labs = patient_true_labs(lagged_state, patient, lab_at, flags, hour=lab_hour)
        true_labs["CRP"] = lagged_labs.get("CRP", true_labs["CRP"])

    panel_children_by_parent = _expand_panel_orders(run.orders)
    # The flat list (preserves insertion order so downstream serialisers, e.g.
    # _bb_labs in fhir_r4_adapter, retain a stable index for `lab-{enc}-{idx:04d}`).
    panel_children: list[Order] = [c for kids in panel_children_by_parent.values() for c in kids]
    if panel_children_by_parent:
        # Each expanded panel order is replaced in place by its components.
        run.orders = [c for o in run.orders for c in panel_children_by_parent.get(o.order_id, [o])]
    panel_child_ids = {c.order_id for c in panel_children}

    # Two-pass lab-result generation (Pass 1 scalar/non-panel + Pass 2
    # panel children). Extracted to ``clinosim.simulator.lab_pipeline``
    # (Issue #552 PR A) — see that module's docstring for the RNG contract.
    day_results_start = len(run.lab_results)
    run.lab_results.extend(
        _run_lab_result_pipeline(
            run.orders,
            panel_children_by_parent,
            panel_child_ids,
            true_labs,
            patient,
            stay.country_key,
            stay.roster,
            stay.hospital_state,
            stay.hospital_ops,
            stay.rng,
            medications=meds_in_effect,
            ed_window=stay.ed_window,
            indication=indication,
        )
    )
    _redraw_hemolyzed(stay, run, day_results_start, true_labs, meds_in_effect, indication)
    return day_results_start


def _redraw_hemolyzed(
    stay: _Stay,
    run: _Run,
    day_results_start: int,
    true_labs: dict[str, float],
    medications: list,
    indication: str | None = None,
) -> None:
    """Issue #3452: a hemolyzed specimen of a redrawn analyte (potassium) is
    repeated. The repeat is a new stat lab order placed ``delay_minutes`` after
    the hemolyzed result and resulted from the true value by the same pipeline
    (drawing from the stay's stream);
    a repeat that is hemolyzed or rejected too is repeated again, up to
    ``max_redraws``. Stays without a hemolyzed result are untouched."""
    rules = load_hemolysis_redraw_rules()
    by_result = {id(o.result): o for o in run.orders if o.result is not None}
    hemolyzed = [
        r
        for r in run.lab_results[day_results_start:]
        if r.lab_name in rules.labs and is_hemolyzed(r.flag) and id(r) in by_result
    ]
    n_existing = sum("-REDRAW-" in o.order_id for o in run.orders)
    for result in hemolyzed:
        source = by_result[id(result)]
        canon = result.lab_name
        at = result.result_datetime
        for _ in range(rules.max_redraws):
            n_existing += 1
            redraw = Order(
                order_id=f"ORD-{stay.encounter_id}-REDRAW-{n_existing:02d}",
                encounter_id=stay.encounter_id,
                patient_id=stay.patient.patient_id,
                order_type=OrderType.LAB,
                order_code=source.order_code,
                order_code_system=source.order_code_system,
                display_name=source.display_name,
                urgency="stat",
                clinical_intent=t("encounter_intent.hemolysis_redraw", "en", test=canon),
                clinical_intent_ja=t("encounter_intent.hemolysis_redraw", "ja", test=canon),
                ordered_datetime=(at + timedelta(minutes=rules.delay_minutes)).replace(second=0, microsecond=0),
                ordered_by=source.ordered_by,
                status=OrderStatus.PLACED,
            )
            run.orders.append(redraw)
            produced = _run_lab_result_pipeline(
                [redraw],
                {},
                set(),
                true_labs,
                stay.patient,
                stay.country_key,
                stay.roster,
                stay.hospital_state,
                stay.hospital_ops,
                stay.rng,
                medications=medications,
                indication=indication,
            )
            run.lab_results.extend(produced)
            if produced and not is_hemolyzed(produced[0].flag):
                break
            at = produced[0].result_datetime if produced else redraw.ordered_datetime


def _is_renal_replacement_recent(run: _Run, day: int) -> bool:
    """Issue #3830: a session within the last ``discharge_defer_days`` days."""
    return run.rrt_last_session_day is not None and day - run.rrt_last_session_day < (
        load_renal_replacement_rules().discharge_defer_days
    )


def _update_diagnosis(stay: _Stay, run: _Run, day: int, day_results_start: int) -> None:
    # Issue #2240: only the results drawn today. A fixed window over
    # the whole stay missed CRP behind a large panel and re-counted
    # the same old result as new evidence on days without a draw.
    findings = _extract_findings(run.lab_results[day_results_start:], stay.disease_id, day)
    if findings:
        protocol = stay.protocol
        protocol_lr = (
            protocol.likelihood_ratios
            if hasattr(protocol, "likelihood_ratios") and protocol.likelihood_ratios
            else None
        )  # noqa: E501
        protocol_diagnostic = protocol.diagnostic if hasattr(protocol, "diagnostic") else {}
        yaml_lr = protocol_diagnostic.get("likelihood_ratios") if protocol_diagnostic else None
        run.differential = update_differential(run.differential, findings, protocol_lr_table=yaml_lr or protocol_lr)


def _apply_archetype_modifications(stay: _Stay, run: _Run, day: int) -> None:
    """Archetype-specific order/treatment modifications (YAML-driven)."""
    protocol, archetype = stay.protocol, stay.archetype
    archetype_data = protocol.course_archetypes.get(archetype, {}) if protocol.course_archetypes else {}
    order_mods = archetype_data.get("order_modifications", {})
    treatment_mods = archetype_data.get("treatment_modifications", {})

    # Check order/treatment modifications for this day (with ±1 day jitter for realism)
    day_key = f"day_{day}"
    # Also check adjacent days (in case the modification fires ±1 day early/late)
    day_keys_to_check = [day_key]
    if stay.rng.random() < load_daily_loop().archetype_day_shift_probability:  # ±1 day jitter for realism
        shift = int(stay.rng.choice([-1, 1]))
        alt_key = f"day_{day + shift}"
        if alt_key in order_mods and day_key not in order_mods:
            day_keys_to_check = [alt_key]

    matched_order_key = next((dk for dk in day_keys_to_check if dk in order_mods), None)
    if matched_order_key:
        _add_archetype_workup(stay, run, day, order_mods[matched_order_key])

    # Treatment modifications (same jitter logic)
    matched_tx_key = next((dk for dk in day_keys_to_check if dk in treatment_mods), None)
    if matched_tx_key:
        mod = treatment_mods[matched_tx_key]
        _stop_archetype_medications(stay, run, day, mod)
        _start_archetype_treatments(stay, run, day, mod)


def _add_archetype_workup(stay: _Stay, run: _Run, day: int, mod: dict) -> None:
    encounter_id = stay.encounter_id
    # Issue #4385: the loop day's order clock, before the noon onset of a complication of the day.
    ordered_at = loop_day_order_time(stay.admission_datetime, day)
    # Add labs. An entry may route to imaging, to several component labs, or
    # to nothing (a vital sign) — see observation/order_routing.py (Issue #2583).
    for lab_name in mod.get("add_labs", []):
        lab_token = sanitize_id_token(lab_name, 5)
        targets = lab_order_targets(lab_name)
        for idx, target in enumerate(targets):
            if target.order_type == OrderType.IMAGING:
                order_id = f"ORD-{encounter_id}-MOD-D{day}-IMG-L{lab_token}"
                intent_key = "order_intent.archetype_imaging"
            else:
                order_id = f"ORD-{encounter_id}-MOD-D{day}-{lab_token}" + (f"-{idx}" if len(targets) > 1 else "")
                intent_key = "order_intent.archetype_workup"
            run.orders.append(
                Order(
                    order_id=order_id,
                    patient_id=stay.patient.patient_id,
                    encounter_id=stay.encounter_id,
                    order_type=target.order_type,
                    display_name=target.name,
                    urgency="stat",
                    clinical_intent=t(intent_key, "en", day=day),
                    # Issue #871: JA display for JP SR reasonCode.text.
                    clinical_intent_ja=t(intent_key, "ja", day=day),
                    ordered_datetime=ordered_at,
                    status=OrderStatus.PLACED,
                )
            )
    # Add imaging
    for img_idx, img_name in enumerate(mod.get("add_imaging", [])):
        run.orders.append(
            Order(
                order_id=f"ORD-{encounter_id}-MOD-D{day}-IMG-{img_idx}",
                patient_id=stay.patient.patient_id,
                encounter_id=stay.encounter_id,
                order_type=OrderType.IMAGING,
                display_name=img_name,
                urgency="stat",
                clinical_intent=t("order_intent.archetype_imaging", "en", day=day),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t("order_intent.archetype_imaging", "ja", day=day),
                ordered_datetime=ordered_at,
                status=OrderStatus.PLACED,
            )
        )


def _stop_archetype_medications(stay: _Stay, run: _Run, day: int, mod: dict) -> None:
    """The day's ``stop`` entries of the archetype as stop markers. Issue #4429: a
    ``stop_action`` beside the list names the complication stop action the stop is (the
    sudden decline of a cerebral infarction is the hemorrhagic transformation's
    ``hold_antithrombotics``); each marker carries it (``Order.stop_action``), so the
    discharge reads the hold as that action's. Issue #4457: such a stop also records the
    stay's bleed hold (``record_stay_bleed_hold``), whether or not a drug of the list runs, so a
    later anticoagulant of the stay is blocked and the discharge holds the antithrombotics.
    Draws nothing."""
    from clinosim.locale.free_text import localize_drug_name

    encounter_id = stay.encounter_id
    ordered_at = loop_day_order_time(stay.admission_datetime, day)  # Issue #4385
    stop_action = str(mod.get("stop_action") or "")
    if stop_action:
        from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules

        if stop_action not in load_complication_action_rules().stop_actions:
            raise ValueError(f"an archetype stop names {stop_action!r}, which is not a stop action")
        from clinosim.modules.clinical_course.complication_actions import record_stay_bleed_hold

        # Issue #4457: the hold takes effect at the stop's own order time.
        run.bleed_hold = record_stay_bleed_hold(run.bleed_hold, stop_action, ordered_at)
    for stop_idx, drug_name in enumerate(mod.get("stop", [])):
        # Issue #3596: ``stop`` is not keyed by country, so it can name a drug
        # this stay never ordered (cefmetazole in a US stay); only a drug
        # actually running is stopped. No random draw.
        stopped = running_order(run.orders, drug_name)
        if stopped is None:
            continue
        count("stop_marker.archetype_stop.written")
        count("stop_marker.archetype_stop.stop_action", when=bool(stop_action))
        run.orders.append(
            stop_marker_order(
                drug_name,
                # Issue #4180: the typed stop event (the running order it stops, why).
                stops_order_id=stopped.order_id,
                stop_reason=STOP_REASON_ARCHETYPE_SWITCH,
                stop_action=stop_action,
                encounter_id=encounter_id,
                day=day,
                label=str(stop_idx),
                patient_id=stay.patient.patient_id,
                urgency="routine",
                clinical_intent=t("order_intent.archetype_stop", "en", day=day, drug=drug_name),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t(
                    "order_intent.archetype_stop", "ja", day=day, drug=localize_drug_name(drug_name, "ja")
                ),
                ordered_datetime=ordered_at,
            )
        )


def _adjustment_of(running: Order | None) -> dict[str, Any]:
    """Order fields of a dose or rate change of ``running`` (Issue #3283):
    it replaces that order and keeps how the drug is given (route, dose,
    frequency, coding); the change itself is the order text
    ("Heparin increase_rate_by_20%"), never parsed as a dose."""
    if running is None:
        return {}
    return {
        "prior_order_id": running.order_id,
        "order_code": running.order_code,
        "order_code_system": running.order_code_system,
        "dose_quantity": running.dose_quantity,
        "dose_unit": running.dose_unit,
        "frequency": running.frequency,
        "frequency_per_day": running.frequency_per_day,
        "route": running.route,
        "drug_id": running.drug_id,
    }


def _start_archetype_treatments(stay: _Stay, run: _Run, day: int, mod: dict) -> None:
    """Start new medications or procedures.

    A medication entry with ``adjusts_active: true`` changes the dose or rate
    of the drug's running order (a heparin rate increase): the new order
    replaces that order (``prior_order_id``) and is given like it
    (:func:`_adjustment_of`), and the drug-safety gate does not check it
    against itself (Issue #3283).
    """
    encounter_id = stay.encounter_id
    # Issue #4385: the loop day's order clock, before the noon onset of a complication of the day.
    day_time = loop_day_order_time(stay.admission_datetime, day)
    for med in archetype_start_entries(mod, stay.country_key):
        if not isinstance(med, dict):
            continue
        # Issue #3332: a vasopressor starts from the recorded pressure
        # (``_start_vasopressor_for_hypotension``), not on this day; a second
        # one only while a vasopressor runs and the pressure stays low.
        if is_vasopressor_start(med) and (
            has_placed_order(run.orders, str(med.get("drug_id") or protocol_drug_name(med)))
            or not is_add_on_vasopressor_indicated(run.orders, run.vitals, day_time)
        ):
            continue
        drug = protocol_drug_name(med).strip()
        proc = med.get("procedure", "").strip()
        if drug:
            # Daily-loop step medications sometimes carry device or
            # therapy names disguised as drugs (NIV_BiPAP / CPAP /
            # IPC / cardiac monitoring / etc.). Classify via the
            # canonical treatment_classifier (single source of
            # truth; J5 pattern prevention — this was C4-28's
            # RM-6b sibling gap in).
            display = regimen_order_name(drug, med.get("dose", ""))
            order_type = classify_encounter_treatment(drug)
            if order_type == OrderType.MEDICATION:
                order_id = f"ORD-{encounter_id}-START-D{day}-{sanitize_id_token(drug, 8)}"
                intent_key = "order_intent.archetype_new_medication"
            else:
                order_id = f"ORD-{encounter_id}-DEV-D{day}-{sanitize_id_token(drug, 8)}"
                intent_key = "order_intent.archetype_device"
            changes_running = order_type == OrderType.MEDICATION and med.get("adjusts_active") is True
            adjusted = (
                _adjustment_of(running_order(run.orders, str(med.get("drug_id") or drug))) if changes_running else {}
            )
            order = Order(
                order_id=order_id,
                patient_id=stay.patient.patient_id,
                encounter_id=stay.encounter_id,
                order_type=order_type,
                display_name=display,
                urgency="urgent",
                clinical_intent=t(intent_key, "en", day=day),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t(intent_key, "ja", day=day),
                ordered_datetime=day_time,
                status=OrderStatus.PLACED,
                **adjusted,
            )
            # Issue #4718: a start that replaces the first-line antibiotic and states a course after the
            # source control (the treatment-resistant course) ends with it.
            operation_end = _operation_end(stay)
            if operation_end is not None and order_type == OrderType.MEDICATION:
                order.duration_days = (
                    escalation_course_days(med, stay.severity, operation_end, order.ordered_datetime)
                    or order.duration_days
                )
            # Issue #4339: a start that repeats the running order of its drug (the
            # admission order, or the same start a day earlier) changes nothing and
            # is not placed; a change of the running order (``adjusts_active``) is
            # given like it but is a change. No draw.
            if not changes_running and _repeats_running_order(stay, run, order, str(med.get("drug_id") or drug)):
                count("archetype.start.repeat_of_running_order_skipped")
                continue
            # Issue #4899: a start whose dose text has phases (amiodarone: a bolus, then two rates) is one
            # order per phase.
            phases = split_phases(str(med.get("dose") or "")) if not changes_running else None
            placed = phased_orders(order, phases, drug, True) if phases else [order]
            # Issue #4177: gated when placed, before a dose of it is charted.
            _place_medication_orders(stay, run, placed)
        elif proc:
            # Procedure order (not a medication)
            detail = med.get("detail", "")
            display = f"{proc}" + (f" ({detail})" if detail else "")
            run.orders.append(
                Order(
                    order_id=f"ORD-{encounter_id}-PROC-D{day}-{sanitize_id_token(proc, 8)}",
                    patient_id=stay.patient.patient_id,
                    encounter_id=stay.encounter_id,
                    order_type=OrderType.PROCEDURE,
                    display_name=display,
                    urgency="urgent",
                    clinical_intent=t("order_intent.archetype_procedure", "en", day=day),
                    # Issue #871: JA display for JP SR reasonCode.text.
                    clinical_intent_ja=t("order_intent.archetype_procedure", "ja", day=day),
                    ordered_datetime=day_time,
                    status=OrderStatus.PLACED,
                )
            )
        # Skip entries with neither drug nor procedure
    # Issue #4302: a complication the course models (a pulmonary embolism) is treated by the
    # complication handlers, as when it fires as a complication; the day's medication record
    # charts the orders.
    treatment = mod.get("complication_treatment")
    if treatment:
        from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules

        unexecuted = sorted(set(treatment["actions"]) - set(load_complication_action_rules().treatment_actions))
        if unexecuted:
            raise ValueError(f"complication_treatment names actions no handler executes: {unexecuted}")
        name = treatment["complication"]
        # Issue #4400: the complication is recorded as when it fires (``_record_complication``),
        # so the anticoagulant has its indication; one the stay already has is not recorded again.
        if name in run.active_complications or _has_complication(run, name):
            count("archetype.complication_treatment.already_recorded")
            onset = _complication_onset(stay, day)
        else:
            onset = _record_complication(stay, run, day, name)
            count("archetype.complication_treatment.recorded")
        count("archetype.complication_treatment")
        run_complication_handlers(
            ComplicationActionEvent(
                entry={"name": name, "actions": list(treatment["actions"])}, onset_datetime=onset, day=day
            ),
            _ArchetypeComplicationActions(stay, run, day),
        )


def running_medication_names(run: _Run) -> list[str]:
    """The names of the stay's medication orders whose drug still runs (no
    later stop marker), in order placed: the running medications a drug-safety
    gate of a start during the day checks the new orders against."""
    return [
        o.display_name
        for o in run.orders
        if o.order_type == OrderType.MEDICATION
        and o.display_name
        and not is_stop_marker(o)
        and running_order(run.orders, o.drug_id or o.display_name) is not None
    ]


def _gate_medication_orders(
    stay: _Stay,
    orders: list[Order],
    at: datetime,
    active: list[str],
    run: _Run,
    *,
    accepted_ids: Collection[str] = (),
    same_drug_reorder: bool = False,
) -> list[Order]:
    """The stay's drug-safety gate (``apply_drug_safety_gate_to_orders`` with
    the stay's patient, encounter, attending, protocol and country) of
    ``orders`` placed at ``at`` (the time of its safety-skip entries) against
    the ``active`` medication names.

    Issue #4249: a pair rule's kept side wins (``drug_safety.drugs_yielding_to``,
    the rule's ``keeps``): an active drug that leaves beside an order of the kept
    class (the NSAID beside a started anticoagulant) is not checked against, and
    once that order is accepted it is stopped at ``at`` (``_stop_yielding_drugs``).
    Draws nothing."""
    from clinosim.simulator.medication_pipeline import apply_drug_safety_gate_to_orders

    yielding = _drugs_yielding_to_orders(orders, active)
    gated = apply_drug_safety_gate_to_orders(
        orders,
        patient=stay.patient,
        encounter_id=stay.encounter_id,
        ordered_datetime=at,
        attending_id=stay.attending_id,
        protocol=stay.protocol,
        country=stay.country_key,
        already_accepted_meds=[name for name in active if name not in yielding],
        already_accepted_ids=accepted_ids,
        same_drug_reorder=same_drug_reorder,
    )
    if yielding:
        _stop_yielding_drugs(stay, run, at, yielding, gated)
    return gated


def _drugs_yielding_to_orders(orders: list[Order], active: list[str]) -> dict[str, tuple[Order, SafetyVerdict]]:
    """``{active name: (the order it yields to, the verdict)}`` of the ``active`` drugs that
    leave beside a medication of ``orders`` (``drug_safety.drugs_yielding_to``, Issue #4249);
    the first order a drug yields to is kept."""
    from clinosim.modules import drug_safety

    out: dict[str, tuple[Order, SafetyVerdict]] = {}
    for order in orders:
        if order.order_type != OrderType.MEDICATION:
            continue
        for name, verdict in drug_safety.drugs_yielding_to(order.display_name or "", active):
            out.setdefault(name, (order, verdict))
    return out


def _stop_yielding_drugs(
    stay: _Stay,
    run: _Run,
    at: datetime,
    yielding: dict[str, tuple[Order, SafetyVerdict]],
    gated: list[Order],
) -> None:
    """Stop each running drug of ``yielding`` whose kept order the gate accepted
    (Issue #4249): a ``DISCONTINUE`` marker at ``at`` (``make_stop_order_id``,
    the rule's ``yield_stop.intent``) appended to the stay's orders, and a
    ``switch`` entry with the rule's reason in the safety log
    (``drug_safety.yield_stop_entry``). The doses charted from the marker on are
    cut after the stay (``supersede.drop_doses_after_stop``), as for every stop
    marker. A drug whose kept order the gate rejected for another reason keeps
    running; a home medication with no running order of the stay has nothing
    to stop. Draws nothing."""
    from clinosim.modules import drug_safety

    day = (at - stay.admission_datetime).days
    hospital_day = (at.date() - stay.admission_datetime.date()).days + 1
    stopped: list[str] = []
    for name, (keeper, verdict) in yielding.items():
        if all(kept is not keeper for kept in gated):
            count("drug_safety_gate.yield.kept_order_rejected")
            continue
        running = running_order(run.orders, name)
        if running is None:
            count("drug_safety_gate.yield.not_running")
            continue
        if any(is_same_drug(name, done) for done in stopped):
            continue
        drug = drug_safety.canonical_name(name) or name
        kept_en = drug_safety.canonical_name(keeper.display_name) or keeper.display_name
        kept_ja = drug_safety.japanese_display(keeper.display_name) or localize_drug_name(kept_en, "ja")
        intent = f"order_intent.{drug_safety.yield_stop_intent(str(verdict.rule_id))}"
        count("stop_marker.drug_safety_gate.yield_written")
        count(f"drug_safety_gate.yield.stopped.{str(verdict.rule_id).replace('-', '_')}")
        marker = stop_marker_order(
            drug,
            stops_order_id=running.order_id,
            stop_reason=STOP_REASON_INTERACTION_YIELD,
            encounter_id=stay.encounter_id,
            day=day,
            label=f"YIELD{len(stopped)}",
            patient_id=stay.patient.patient_id,
            ordered_datetime=at,
            urgency="urgent",
            clinical_intent=t(intent, "en", day=day, drug=kept_en),
            clinical_intent_ja=t(intent, "ja", day=day, drug=kept_ja),
        )
        marker.ordered_by = stay.attending_id
        run.orders.append(marker)
        stay.patient.safety_skip_log.append(
            drug_safety.yield_stop_entry(
                verdict,
                encounter_id=stay.encounter_id,
                stopped=drug,
                kept=kept_en,
                at=at,
                hospital_day=hospital_day,
            )
        )
        stopped.append(drug)


def _order_source(stay: _Stay, order: Order) -> str:
    """The placing path of a day-loop order, from its id
    (``ORD-<encounter>-<SOURCE>-...``): ``START``, ``ESC``, ``COMPTX``..."""
    prefix = f"ORD-{stay.encounter_id}-"
    rest = order.order_id[len(prefix) :] if order.order_id.startswith(prefix) else order.order_id
    return sanitize_id_token(rest.split("-")[0], 12) or "OTHER"


def _decide_dose_at_placement(stay: _Stay, run: _Run, order: Order) -> None:
    """Decide the dose of a medication the day loop places, when it is placed
    (Issues #4179, #4340, ``order.dose_placement``): a minor's weight-based
    dose, else the renal dose of an antibiotic for its first dose, from the
    stay's results resulted by then, else the patient's home creatinine. A
    minor is dosed by weight instead of by kidney function."""
    from clinosim.modules.order.dose_placement import decide_dose_at_placement
    from clinosim.modules.physiology.engine import baseline_creatinine

    decide_dose_at_placement(
        order,
        stay.patient,
        stay.admission_datetime,
        lambda: RenalDoseContext(run.lab_results, stay.country_key, baseline_creatinine(stay.patient)),
        child=stay.child,
        country=stay.country_key,
        dose_floor=stay.ed_start,
    )


def _decide_admission_renal_doses(stay: _Stay, run: _Run) -> None:
    """Decide the dose of the admission orders (Issues #4179, #4340), placed
    before the stay's loop, once the first day's results are drawn: a minor's
    from the weight, an adult's antibiotic each from
    the creatinine resulted by its first dose (the work-up results of an ED
    arrival come before the orders written after them), else the home
    creatinine; a result dated after the first dose is not read. Orders
    already decided are left as they are."""
    for order in list(run.orders):
        _decide_dose_at_placement(stay, run, order)


def _reverse_held_anticoagulants(stay: _Stay, run: _Run) -> None:
    """Order the protocol's reversal of the home anticoagulants it held at
    admission (Issue #4306, ``order.anticoagulant_reversal``) once the admission
    day's results are drawn: the latest PT-INR doses a prothrombin complex
    concentrate, and the orders are placed through the stay's drug-safety gate
    (``_place_medication_orders``) before the day's doses are charted. A
    protocol without an ``anticoagulant_reversal`` block, or a stay with no
    held anticoagulant, places nothing. Draws nothing."""
    from clinosim.codes.drugs import is_same_drug
    from clinosim.modules.order.anticoagulant_reversal import anticoagulant_reversal_orders
    from clinosim.modules.order.stop_marker import STOP_REASON_ADMISSION_HOLD, is_stop_marker, stopped_drug
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

    block = (stay.protocol.drugs or {}).get("anticoagulant_reversal")
    if not block:
        return
    held = [
        o
        for o in run.orders
        if o.stop_reason == STOP_REASON_ADMISSION_HOLD and is_stop_marker(o.display_name) and not o.stops_order_id
    ]
    home = [
        m
        for m in getattr(stay.patient, "current_medications", None) or []
        if m.drug_name and any(is_same_drug(stopped_drug(o), m.drug_id or m.drug_name) for o in held)
    ]
    if not home:
        return
    weight = (
        stay.child.weight_kg
        if stay.child is not None
        else encounter_weight_kg(stay.patient, stay.encounter_id, stay.admission_datetime, stay.country_key)
    )
    _place_medication_orders(
        stay,
        run,
        anticoagulant_reversal_orders(
            block,
            home,
            run.lab_results,
            country=stay.country,
            weight_kg=weight,
            admission_datetime=stay.admission_datetime,
            encounter_id=stay.encounter_id,
            patient_id=stay.patient.patient_id,
            ordered_by=stay.attending_id,
        ),
    )


def _review_renal_doses(stay: _Stay, run: _Run, day: int) -> None:
    """Review the renal dose of the running antibiotics once the day's results
    are drawn (Issue #4316, ``order.renal_placement.renal_dose_changes``): a
    creatinine resulted after an order's first dose that gives another regimen
    stops the order (a stop marker naming it) and places the new regimen from
    the next dose, before the day's doses are charted. The oral band of a
    running home drug is reviewed the same way (Issue #4422): a clearance its
    label rules out stops it, the stay's disease giving the venous
    thromboembolism limit. A minor is dosed by weight instead; a stay with a
    hemodialysis session is not reviewed (its creatinine follows the
    sessions)."""
    from clinosim.modules.order.renal_placement import renal_dose_changes
    from clinosim.modules.physiology.engine import baseline_creatinine

    if stay.child is not None:
        return
    run.orders.extend(
        renal_dose_changes(
            run.orders,
            stay.patient,
            stay.admission_datetime,
            RenalDoseContext(run.lab_results, stay.country_key, baseline_creatinine(stay.patient)),
            day=day,
            not_before=hospital_day_start(stay.admission_datetime, day),
            encounter_id=stay.encounter_id,
            patient_id=stay.patient.patient_id,
            ordered_by=stay.attending_id,
            dose_floor=stay.ed_start,
            renal_replacement=run.rrt_last_session_day is not None,
            disease_id=stay.disease_id,
        )
    )


def _repeats_running_order(stay: _Stay, run: _Run, order: Order, drug: str) -> bool:
    """Whether the medication ``order`` repeats the running order of ``drug``
    (``order.engine.repeats_order``: same drug, dose, dose unit, route and
    frequency), compared as both are placed: the renal dose of ``order`` is
    decided first (``_decide_dose_at_placement``: a minor's weight-based dose, else
    the renal dose), like the running order's was (Issues #4083, #4179, #4339,
    #4340). Such an order changes nothing and is not placed. A one-time dose
    (``single_dose``: a bolus given again on a later day) runs no course and is
    never a repeat. Draws nothing."""
    from dataclasses import replace

    from clinosim.modules.order.engine import enrich_medication_order

    if order.order_type != OrderType.MEDICATION or enrich_medication_order(replace(order)).single_dose:
        return False
    _decide_dose_at_placement(stay, run, order)
    running = running_order(run.orders, order.drug_id or drug)
    return running is not None and repeats_order(order, running)


def _place_medication_orders(stay: _Stay, run: _Run, orders: Iterable[Order]) -> list[Order]:
    """Place ``orders`` started during the day, each medication gated first
    (Issue #4177, medication-lifecycle spec section 3): at its own order time,
    against the home medications and the medications running then (a stopped
    drug no longer counts), a re-order of a running drug not checked against
    that drug and a dose or rate change of a running order following its
    verdict (Issue #3283). A rejected order is not placed, so no dose of it is
    ever charted; a substitute takes its place under the id
    ``<order id>-SUB``. An order that continues a rejected one of the same
    call (``prior_order_id``: the infusion after its bolus) is not placed
    either, as one gate call of both would decide. A medication of a drug
    class a complication's hold or stop marker dated before it holds
    (``clinical_course.complication_hold_on``, Issue #4385), or of a class the
    stay's intracranial-bleed hold rules out from its time on (a course
    archetype's included, Issue #4457), is not placed either: no rule restarts
    it in the stay. An as-needed order of a drug whose scheduled order runs
    is not placed either: the scheduled order covers it and says so
    (``scheduled_order_covering``, Issue #4569). Other orders are placed
    unchanged. A placed antibiotic with a renal dose rule carries its renal
    dose from placement, and a minor's order its weight-based dose
    (``_decide_dose_at_placement``, Issues #4179, #4340). Returns the
    placed orders; draws nothing."""
    from clinosim.modules import drug_safety
    from clinosim.modules.clinical_course.complication_actions import has_complication_hold_on
    from clinosim.simulator.medication_pipeline import scheduled_order_covering

    placed: list[Order] = []
    rejected: set[str] = set()
    for order in orders:
        if order.order_type != OrderType.MEDICATION:
            run.orders.append(order)
            placed.append(order)
            continue
        source = _order_source(stay, order)
        if order.prior_order_id and order.prior_order_id in rejected:
            rejected.add(order.order_id)
            count(f"drug_safety_gate.placement.dropped.{source}")
            continue
        # Issue #4385: a drug class a complication held or stopped earlier in the stay
        # (a bleed's anticoagulant, a C. difficile colitis's antibiotic) is not started again.
        # Issue #4457: and nothing of a class the stay's intracranial-bleed hold rules out.
        if has_complication_hold_on(run.orders, order, run.bleed_hold):
            rejected.add(order.order_id)
            count(f"drug_safety_gate.placement.held_by_complication.{source}")
            continue
        # Issue #4569: one running order per drug; the scheduled order covers an as-needed one.
        if scheduled_order_covering(order, run.orders, stay.country_key) is not None:
            rejected.add(order.order_id)
            count(f"drug_safety_gate.placement.covered_by_scheduled.{source}")
            continue
        gated = _gate_medication_orders(
            stay,
            [order],
            order.ordered_datetime,
            drug_safety.active_medications(stay.patient, running_medication_names(run)),
            run,
            accepted_ids={o.order_id for o in run.orders if o.order_type == OrderType.MEDICATION},
            same_drug_reorder=True,
        )
        if all(kept is not order for kept in gated):
            rejected.add(order.order_id)
            count(f"drug_safety_gate.placement.dropped.{source}")
        for kept in gated:
            if kept is not order:
                # Each gate call numbers its substitutes from 1 (``SUB-01``).
                kept.order_id = f"{order.order_id}-SUB"
                count(f"drug_safety_gate.placement.substituted.{source}")
            _decide_dose_at_placement(stay, run, kept)
            run.orders.append(kept)
            placed.append(kept)
    return placed


def chart_new_orders(stay: _Stay, run: _Run, orders: list[Order], day: int) -> None:
    """Chart the doses of ``day`` of orders started during that day (a
    response, a complication's antibiotic or treatment) with the stay's
    arguments, as placed (an antibiotic's renal dose is decided at placement,
    Issue #4179). The staff draw is made on the stay's stream. The doses are judged
    against the stay's hyperkalemia hold, AKI course and lactate course, as the
    day's main MAR call judges the running orders, so a dose is held by the
    patient's state at its time whichever step placed the order (Issue #4174)."""
    run.mars.extend(
        generate_mar(
            stay.patient,
            orders,
            day,
            stay.admission_datetime,
            department=stay.department,
            roster=stay.roster,
            rng=stay.rng,
            potassium_hold=run.potassium_hold,
            child=stay.child,
            aki=run.aki,
            lactate=run.lactate,
            sodium=run.sodium,
        )
    )


def _start_vasopressor_for_hypotension(stay: _Stay, run: _Run, day: int, vitals_today: list[VitalSignRecord]) -> None:
    """Start the protocol's first-line vasopressor when the day's recorded
    mean arterial pressure is low despite fluids (Issue #3332), and chart its
    doses of the rest of the day."""
    entry = first_line_vasopressor(stay.protocol, stay.archetype, stay.country_key)
    if entry is None:
        return
    start = vasopressor_start_time(run.orders, vitals_today, hospital_day_start(stay.admission_datetime, day))
    if start is None:
        return
    drug_name = protocol_drug_name(entry)
    dose = entry.get("dose", "")
    target = f"{load_vasoactive_weaning_rules().map_target_mmhg:g}"
    order = Order(
        order_id=f"ORD-{stay.encounter_id}-VASO-D{day}-{sanitize_id_token(drug_name, 8)}",
        encounter_id=stay.encounter_id,
        patient_id=stay.patient.patient_id,
        order_type=OrderType.MEDICATION,
        order_code=protocol_drug_order_code(entry, stay.country_key),
        order_code_system=protocol_drug_order_code_system(entry, stay.country_key),
        display_name=regimen_order_name(drug_name, dose),
        urgency="urgent",
        clinical_intent=t("order_intent.vasopressor_for_hypotension", "en", day=day, target=target),
        clinical_intent_ja=t("order_intent.vasopressor_for_hypotension", "ja", day=day, target=target),
        ordered_datetime=start,
        ordered_by=stay.attending_id,
        status=OrderStatus.PLACED,
        route=entry.get("route", "IV"),
        dose_text_ja=language_slot(entry.get("dose_text"), "ja"),
        dose_text_en=language_slot(entry.get("dose_text"), "en"),
    )
    placed = _place_medication_orders(stay, run, [order])
    count("response.vasopressor.started", when=bool(placed))
    if placed:
        chart_new_orders(stay, run, placed, day)


_ANTITHROMBOTIC_PLAN_ROUND = (timedelta(hours=10), timedelta(hours=12))
"""The morning window in which a stroke plan step of day 1 or later is ordered: from the
morning round up to noon, the onset time of a complication of the day (``_apply_complications``)."""


def loop_day_order_time(admission_datetime: datetime, day: int) -> datetime:
    """The time an order of loop day ``day`` is placed (Issues #4336, #4385): the
    stroke plan step, the disease-course (archetype) work-up, stop and start and
    the treatment escalation.

    Loop day 0 orders two hours after admission. Loop day N >= 1 orders on its
    calendar date (``hospital_day_start``, the day its MAR covers) at the
    admission's clock time when that lies in the morning window
    ``_ANTITHROMBOTIC_PLAN_ROUND``, else at the window's opening (10:00): after
    the day's early-morning laboratory draw and before noon, the onset of a
    complication of the day (``_apply_complications``). The loop's call order
    (course changes, then complications) is thus also the time order, and a
    complication's hold of day N (at ``complication_actions.yaml`` ``order_hour``)
    stops an order of that morning. Draws nothing."""
    if day == 0:
        return admission_datetime + timedelta(hours=2)
    opens, closes = _ANTITHROMBOTIC_PLAN_ROUND
    clock = admission_datetime - datetime.combine(admission_datetime.date(), datetime.min.time())
    return hospital_day_start(admission_datetime, day) + (clock if opens <= clock < closes else opens)


def _antithrombotic_plan_step(admission_datetime: datetime, day: int) -> tuple[int, datetime] | None:
    """The plan day whose step the loop day ``day`` executes and its order time,
    ``None`` when the loop day executes none (Issue #4336).

    The step of plan day 0 is ordered two hours after admission, on loop day 0.
    The step of plan day N >= 1 is ordered at the first time at least N days
    after admission that lies in the morning window ``_ANTITHROMBOTIC_PLAN_ROUND``
    (so the day-1 aspirin starts 24 to 48 hours after admission) and runs on the
    loop day of that calendar date: an admission after noon shifts the plan by
    one loop day. A step of loop day 1 or later therefore lies within its
    calendar day, the day its MAR covers, before the noon onset of a complication of that day and
    after those of the earlier days, which the plan sees
    (``steps_for_day(hemorrhage=...)``): a same-day hold is dated after the agent
    it stops."""
    if day == 0:
        return 0, loop_day_order_time(admission_datetime, 0)
    closes = _ANTITHROMBOTIC_PLAN_ROUND[1]
    clock = admission_datetime - datetime.combine(admission_datetime.date(), datetime.min.time())
    plan_day = day - 1 if clock >= closes else day
    if plan_day < 1:
        return None
    # Issue #4385: the loop day's order clock, shared with the course changes.
    return plan_day, loop_day_order_time(admission_datetime, day)


def _record_held_plan_starts(stay: _Stay, run: _Run, day: int, plan_day: int, when: datetime) -> None:
    """State the hold of each antithrombotic start the stay's bleed hold ruled out (Issue #4566).

    A hold decided before the plan's start (the sudden decline of a cerebral infarction records
    it at the loop day's order time, the order time of an afternoon admission's first aspirin)
    leaves no running order to stop, so no marker said the drug was held. Each start the plan
    would have made at ``when`` of a class the hold rules out is written as a hold marker of
    the planned drug: ``complication_hold``, the hold's stop action, naming no order (none was
    ever placed). The discharge reads only markers that name an oral order
    (``held_antithrombotics``), so its prescription is unchanged. Draws nothing."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.modules.clinical_course.complication_actions import classes_held_for_stay
    from clinosim.simulator.antithrombotic_plan import steps_for_day

    hold = run.bleed_hold
    held = classes_held_for_stay(hold, when)
    if hold is None or not held:
        return
    planned = steps_for_day(
        stay.patient,
        stay.protocol,
        severity=stay.severity,
        country_key=stay.country_key,
        encounter_id=stay.encounter_id,
        day=plan_day,
        is_running=lambda drug: running_order(run.orders, drug) is not None,
        hemorrhage=False,
    )
    for idx, step in enumerate(s for s in planned if s.action == "start"):
        drug = protocol_drug_name(step.spec)
        if not held & set(drug_classes(str(step.spec.get("drug_id") or drug))):
            continue
        count("antithrombotic_plan.start_held_by_bleed.marker_written")
        run.orders.append(
            stop_marker_order(
                drug,
                stops_order_id="",
                stop_reason=STOP_REASON_COMPLICATION_HOLD,
                stop_action=hold.stop_action,
                encounter_id=stay.encounter_id,
                day=day,
                label=f"PH{idx}",
                patient_id=stay.patient.patient_id,
                urgency="routine",
                clinical_intent=t("order_intent.planned_antithrombotic_held_for_bleed", "en", day=day, drug=drug),
                clinical_intent_ja=t(
                    "order_intent.planned_antithrombotic_held_for_bleed",
                    "ja",
                    day=day,
                    drug=localize_drug_name(drug, "ja"),
                ),
                ordered_datetime=when,
            )
        )


def _apply_antithrombotic_plan(stay: _Stay, run: _Run, day: int) -> None:
    """Start or stop the stay's antithrombotic agents of ``day`` (Issue #3277,
    ``simulator.antithrombotic_plan``): aspirin (plus clopidogrel for a minor
    stroke) for a patient without an anticoagulant indication; for one with
    it, aspirin until the anticoagulant starts. The day's stops are placed
    first; a new agent then goes through the drug-safety gate at once against
    the home medications and the agents still running after those stops
    (Issue #4265: the anticoagulant replaces the aspirin it stops), so a
    contraindicated one is skipped (logged) instead of given. A started agent
    gets the label's weight / interaction dose (``dose_reductions``, Issue
    #4252) from the encounter's charted weight and the same medications, the
    rule the discharge prescription applies. ``day`` is the loop day; the
    plan day it executes and the order time are those of
    :func:`_antithrombotic_plan_step` (Issue #4336). After the stay's
    intracranial-bleed hold (Issue #4457) a step starts nothing and each start it would have made
    is written as a hold marker (:func:`_record_held_plan_starts`, Issue #4566). Draws nothing."""
    if stay.protocol.antithrombotic_plan is None:
        return
    timing = _antithrombotic_plan_step(stay.admission_datetime, day)
    if timing is None:
        return
    plan_day, when = timing
    from clinosim.modules.clinical_course.complication_actions import classes_held_for_stay

    # Issue #4336: a step after a bleed of an earlier loop day starts nothing. Issue #4457: the
    # bleed is the stay's intracranial-bleed hold, a hemorrhagic transformation's or the course
    # archetype's stop (the sudden decline of a cerebral infarction), read from its time on.
    hemorrhage = bool(classes_held_for_stay(run.bleed_hold, when))
    count("antithrombotic_plan.step_after_bleed", when=hemorrhage)
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.modules import drug_safety
    from clinosim.modules.clinical_course.complication_actions import with_reduced_dose
    from clinosim.modules.order.engine import protocol_medication_orders
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg
    from clinosim.simulator.antithrombotic_plan import steps_for_day

    steps = steps_for_day(
        stay.patient,
        stay.protocol,
        severity=stay.severity,
        country_key=stay.country_key,
        encounter_id=stay.encounter_id,
        day=plan_day,
        is_running=lambda drug: running_order(run.orders, drug) is not None,
        hemorrhage=hemorrhage,
    )
    if hemorrhage:
        _record_held_plan_starts(stay, run, day, plan_day, when)
        return
    if not steps:
        return
    stops: list[Order] = []
    for idx, step in enumerate(steps):
        if step.action != "stop":
            continue
        drug = protocol_drug_name(step.spec)
        count("stop_marker.antithrombotic_plan.written")
        # Issue #4180: the running order the step stops, looked up by the
        # reference the plan's ``is_running`` was asked about.
        stopped = running_order(run.orders, str(step.spec.get("drug_id", "")))
        stops.append(
            stop_marker_order(
                drug,
                stops_order_id=stopped.order_id if stopped is not None else "",
                stop_reason=STOP_REASON_ANTITHROMBOTIC_PLAN,
                encounter_id=stay.encounter_id,
                day=day,
                label=f"AT{idx}",
                patient_id=stay.patient.patient_id,
                urgency="routine",
                clinical_intent=t("order_intent.archetype_stop", "en", day=day, drug=drug),
                clinical_intent_ja=t("order_intent.archetype_stop", "ja", day=day, drug=localize_drug_name(drug, "ja")),
                ordered_datetime=when,
            )
        )
    count(
        "stop_marker.antithrombotic_plan.accepted_filter",
        when=any(is_stop_marker(o) for o in run.orders),
    )
    # Issue #4265: the step's stops take effect before its starts are dosed and
    # gated, so the aspirin bridge the step stops is not running beside the
    # anticoagulant that replaces it (``doac-plus-aspirin``,
    # ``vka-plus-antiplatelet``). ``run.orders`` keeps the stops before the starts.
    run.orders.extend(stops)
    active = drug_safety.active_medications(stay.patient, running_medication_names(run))
    starts: list[Order] = []
    for step in steps:
        if step.action == "stop":
            continue
        drug = protocol_drug_name(step.spec)
        spec = with_reduced_dose(
            step.spec,
            lambda: encounter_weight_kg(stay.patient, stay.encounter_id, stay.admission_datetime, stay.country_key),
            active,
            protocol=stay.disease_id,
            patient=stay.patient,
            admission_datetime=stay.admission_datetime,
            results=run.lab_results,
            at=when,
        )
        count("antithrombotic_plan.dose_reduced", when=spec is not step.spec)
        starts.extend(
            protocol_medication_orders(
                spec,
                order_id=f"ORD-{stay.encounter_id}-ANTITHR-D{day}-{sanitize_id_token(drug, 8)}",
                encounter_id=stay.encounter_id,
                patient_id=stay.patient.patient_id,
                country=stay.country_key,
                ordered_datetime=when,
                ordered_by=stay.attending_id,
                urgency="urgent",
                order_set="",
            )
        )
    gated = _gate_medication_orders(stay, starts, when, active, run)
    count("antithrombotic_plan.started_after_stop", when=bool(stops and gated))
    for order in gated:
        _decide_dose_at_placement(stay, run, order)  # Issue #4340
    run.orders.extend(gated)


def _escalate_treatment(stay: _Stay, run: _Run, day: int) -> None:
    """Treatment escalation: inflammation not improving by day 3.

    Issue #914: an inflammation-not-improving heuristic alone fired on
    nearly every day-3 admission with mid-severity, producing meropenem
    (or the disease's escalation agent) on ~34 % of pyelonephritis
    encounters — real clinical escalation rate is <15 % (reserved for
    culture ESBL / true 72 h non-defervescence). Each ``escalation``
    entry may now carry an optional ``probability`` field (0.0-1.0);
    when unset the pre-existing "always escalate on trigger" behavior
    is preserved (byte-compat with disease YAMLs that predate this).
    """
    encounter_id, country_key = stay.encounter_id, stay.country_key
    escalation_drugs = stay.protocol.drugs.get("escalation", {}).get(country_key, [])
    if isinstance(escalation_drugs, dict):
        escalation_drugs = [escalation_drugs]
    for esc_drug in escalation_drugs:
        if not isinstance(esc_drug, dict):
            continue
        esc_prob = esc_drug.get("probability")
        if esc_prob is not None and float(esc_prob) < 1.0:
            if stay.rng.random() >= float(esc_prob):
                continue
        # Issue #3332: a vasopressor starts from the recorded pressure, not
        # on the escalation day.
        if is_vasopressor_start(esc_drug):
            continue
        drug_name = protocol_drug_name(esc_drug) or str(esc_drug.get("procedure") or "")
        dose = esc_drug.get("dose", "")
        indication = esc_drug.get("indication", "no improvement")
        # Escalation entries carry a `drug` field but the value is
        # sometimes actually a procedure name (Vertebroplasty,
        # Hemodialysis, endoscopy, etc.). Route via the canonical
        # treatment_classifier (J5 pattern prevention).
        order = Order(
            order_id=f"ORD-{encounter_id}-ESC-D{day}-{sanitize_id_token(drug_name, 8)}",
            encounter_id=encounter_id,
            patient_id=stay.patient.patient_id,
            order_type=classify_escalation_treatment(esc_drug),
            order_code=protocol_drug_order_code(esc_drug, country_key),
            order_code_system=protocol_drug_order_code_system(esc_drug, country_key),
            display_name=regimen_order_name(drug_name, dose),
            urgency="urgent",
            clinical_intent=t("order_intent.escalation", "en", day=day, drug=drug_name, indication=indication),
            # Issue #871: JA display for JP SR reasonCode.text.
            # `drug_name` and `indication` are kept as-is (may be
            # EN or already-JA from disease YAML) — shell translated.
            clinical_intent_ja=t(
                "order_intent.escalation",
                "ja",
                day=day,
                drug=localize_drug_name(drug_name, "ja"),
                # Issue #3107: the indication in clinical Japanese.
                indication=narrative_label("escalation_indication", str(indication), "ja"),
            ),
            ordered_datetime=loop_day_order_time(stay.admission_datetime, day),  # Issue #4385
            ordered_by=stay.attending_id,
            status=OrderStatus.PLACED,
            route=esc_drug.get("route", "IV"),
            # Issue #476: propagate authored localized dose
            # instructions from YAML so the FHIR builder can emit
            # them as country-scoped `dosageInstruction.text`.
            dose_text_ja=language_slot(esc_drug.get("dose_text"), "ja"),
            dose_text_en=language_slot(esc_drug.get("dose_text"), "en"),
        )
        # Issue #4718: an escalation antibiotic of a stay with a course after the source control ends with it.
        operation_end = _operation_end(stay)
        if operation_end is not None:
            order.duration_days = (
                escalation_course_days(esc_drug, stay.severity, operation_end, order.ordered_datetime)
                or order.duration_days
            )
        # Issue #4083: an escalation that repeats the running order of its drug
        # (the day's archetype change ordered it already) changes nothing and
        # is not written. The probability draw above is taken either way.
        # Compared as placed, its renal dose decided like the running order's (Issue #4179).
        if _repeats_running_order(stay, run, order, drug_name):
            count("escalation.repeat_of_running_order_skipped")
            continue
        # Issue #4177: gated when placed, before a dose of it is charted.
        _place_medication_orders(stay, run, [order])


def _append_diet_order(stay: _Stay, run: _Run, day: int, diet: str, when: datetime, suffix: str = "") -> None:
    """Place a diet order of ``diet`` at ``when`` unless it is the current diet."""
    if diet == run.prev_diet:
        return
    run.orders.append(
        Order(
            order_id=f"ORD-{stay.encounter_id}-DIET-D{day}{suffix}",
            patient_id=stay.patient.patient_id,
            encounter_id=stay.encounter_id,
            order_type=OrderType.DIET,
            display_name=diet,
            urgency="routine",
            clinical_intent=t("order_intent.diet", "en", day=day, diet=diet),
            # Issue #871: JA display for JP SR reasonCode.text.
            # Issue #3107: the diet's Japanese name (diet_type_display).
            clinical_intent_ja=t(
                "order_intent.diet",
                "ja",
                day=day,
                diet=localized(load_diet_type_display().get(diet), "ja", fallback=diet),
            ),
            ordered_datetime=when,
            ordered_by=stay.attending_id,
            status=OrderStatus.PLACED,
        )
    )
    run.prev_diet = diet


def starts_nil_by_mouth(disease_id: str, surgery: tuple[int, float] | None) -> bool:
    """True when a stay starts nil by mouth (Issue #5345): its disease is listed in
    ``diet.nil_by_mouth_on_admission``, or its operation (``surgery``: day of the stay, pain)
    is within ``diet.operation_within_days`` of admission. Every other stay eats from admission."""
    rules = load_daily_loop().diet
    return disease_id in rules.nil_by_mouth_on_admission or (
        surgery is not None and surgery[0] <= rules.operation_within_days
    )


def _order_diet(stay: _Stay, run: _Run, day: int) -> None:
    """Diet order (only when the diet changes). A stay that starts nil by mouth (Issue #5345)
    advances NPO → clear liquid → soft → regular; every other stay starts on a soft or regular
    diet. The ventilated diet while the patient is on the ventilator (Issue #3535)."""
    loop_values = load_daily_loop()
    order_time = stay.admission_datetime + timedelta(days=day, hours=7)
    starts_npo = starts_nil_by_mouth(stay.disease_id, getattr(stay, "surgery", None))
    if run.oxygen.is_ventilated_at(order_time):
        diet = load_oxygen_course_rules().ventilation.diet
    elif run.oxygen.is_on_niv_at(order_time):
        diet = load_oxygen_course_rules().niv.diet
    elif npo_reason_at(run.vitals, order_time, run.oxygen.is_ventilated_at, niv_at=run.oxygen.is_on_niv_at):
        # Issue #3552: the latest reading is P / U, the patient cannot swallow.
        diet = load_oral_intake_rules().npo_diet
    elif day == 0 and starts_npo:
        diet = load_oral_intake_rules().npo_diet
    elif day == 1 and starts_npo and run.state.inflammation_level > loop_values.diet.clear_liquid_above:
        diet = "clear_liquid"
    elif run.state.inflammation_level > loop_values.diet.soft_above:
        diet = "soft_diet"
    else:
        diet = "regular_diet"
    _append_diet_order(stay, run, day, diet, order_time)
    # Issue #3409: the day the diet became oral starts the maintenance IV-fluid stop.
    if diet not in load_maintenance_iv_fluid_rules().oral_diets:
        run.oral_diet_since_day = None
    elif run.oral_diet_since_day is None:
        run.oral_diet_since_day = day


def _operation_end(stay: _Stay) -> datetime | None:
    """When the stay's operation (the source control) ended; None for a stay without one. The
    operation is the first procedure of the admission (``_admission_procedures``)."""
    procedures = getattr(stay, "prior_procedures", None)
    if getattr(stay, "surgery", None) is None or not procedures:
        return None
    return procedures[0].end_datetime


def _apply_source_control_courses(stay: _Stay, run: _Run) -> None:
    """Issue #4718: the admission IV antibiotics that state a course after the source control end
    with it for the stay's severity (``order.source_control_course``). Draws nothing."""
    operation_end = _operation_end(stay)
    if operation_end is not None:
        apply_source_control_courses(
            run.orders,
            stay.protocol.drugs,
            stay.country_key,
            stay.encounter_id,
            stay.severity,
            operation_end,
            stay.admission_datetime,
        )


def _culture_supports_step_down(stay: _Stay, run: _Run, drug: str, by: datetime) -> bool:
    """Whether the cultures the stay has reported by ``by`` support stepping down to ``drug`` (Issue #5271).

    It is the question the discharge prescription asks of the same cultures (Issue #5267), so a stay does not
    switch to an oral drug an isolate of its own is reported resistant to, and does not leave the intravenous
    course of an organism that is treated intravenously while it grows in blood. A drug the cultures do not judge,
    and a stay with nothing growing, are supported. Draws nothing: the results are derived from the orders, each
    draw with its own seed.
    """
    if not is_judged(drug):
        return True
    isolates = derived_isolates(
        stay.disease_id, run.orders, stay.encounter_id, stay.admission_datetime, stay.master_seed, by
    )
    return not isolates or is_supported(drug, isolates, oral=True)


def _step_down_antibiotics(stay: _Stay, run: _Run, day: int) -> None:
    """Issue #4112: at the start of the day, the admission IV antibiotic whose protocol entry names
    step-down criteria (``order.antibiotic_step_down``) is stepped down to its oral drug when the
    patient meets them (the readings of the day before, an oral diet in force, not nil by mouth).
    The oral order is placed through the drug-safety gate; only a placed one ends the IV course
    (and its companion antibiotics), at the oral drug's first dose, charted by the day's MAR.
    Draws nothing."""
    if day < load_antibiotic_step_down_rules().min_hospital_day:
        return
    drugs = stay.protocol.drugs
    day_start = hospital_day_start(stay.admission_datetime, day)
    courses, companions = step_down_courses(run.orders, drugs, stay.country_key, stay.encounter_id, day_start)
    if not courses:
        return
    oral_intake = run.oral_diet_since_day is not None and (
        npo_reason_at(run.vitals, day_start, run.oxygen.is_ventilated_at, niv_at=run.oxygen.is_on_niv_at) is None
    )
    switch_datetime: datetime | None = None
    archetype_data = (stay.protocol.course_archetypes or {}).get(stay.archetype, {})
    treatment_mods = archetype_data.get("treatment_modifications") or {}
    escalation = drugs.get("escalation", {}).get(stay.country_key, [])
    escalation_due = (
        day == TREATMENT_ESCALATION_DAY and run.state.inflammation_level > MIN_TREATMENT_ESCALATION_INFLAMMATION
    )
    for course, entry in courses:
        # Issue #4717: not on a day the course archetype stops this antibiotic or starts one that replaces it,
        # nor on the day the protocol's treatment escalation is due with a drug that replaces it.
        if archetype_changes_course(course, treatment_mods, stay.country_key, day) or (
            escalation_due
            and escalation_replaces_course(course, [escalation] if isinstance(escalation, dict) else escalation)
        ):
            count("order.antibiotic_step_down.deferred_for_archetype_change")
            continue
        if not meets_criteria(str(entry["step_down_criteria"]), run.vitals, day_start, oral_intake=oral_intake):
            continue
        if not _culture_supports_step_down(stay, run, str(entry["step_down"]), day_start):
            count("order.antibiotic_step_down.culture_not_supported")
            continue
        oral = step_down_orders(
            course,
            entry,
            drugs,
            stay.country_key,
            day_start,
            encounter_id=stay.encounter_id,
            patient_id=stay.patient.patient_id,
            ordered_by=stay.attending_id,
        )
        operation_end = _operation_end(stay)
        if operation_end is not None:
            cap_step_down_course(oral, entry, stay.severity, operation_end, day_start)  # Issue #4718
        placed = [o for o in _place_medication_orders(stay, run, oral) if is_step_down_order(o)]
        count("order.antibiotic_step_down.oral_rejected_by_gate", when=not placed)
        if placed:
            end_iv_course(course, placed[0])
            switch_datetime = placed[0].administration_start
    if switch_datetime is not None:
        for companion in companions:
            end_companion_course(companion, switch_datetime)


def _end_responding_archetype_antibiotics(stay: _Stay, run: _Run, day: int) -> None:
    """Issue #4721: at the start of the day, an IV antibiotic that a course archetype started ends when the
    patient has improved (``order.archetype_antibiotic_course``: the readings of the day before meet the
    criteria set, after the minimum days of treatment). Draws nothing."""
    day_start = hospital_day_start(stay.admission_datetime, day)
    for running in responding_courses(run.orders, run.vitals, stay.encounter_id, day_start):
        end_course(running, day_start)


def _continue_parenteral_step_down(stay: _Stay, run: _Run, day: int) -> None:
    """Issue #4466: before the day's MAR, the parenteral drug of an oral
    step-down (Issue #4113) is given while the patient is nil by mouth at the
    oral drug's dose time (``npo_reason_at``: the ventilator, non-invasive
    ventilation, a P / U reading, as known at the start of the day)
    instead of the oral drug alone being held. Draws nothing."""
    added = continue_parenteral_while_nil_by_mouth(
        run.orders,
        hospital_day_start(stay.admission_datetime, day).date(),
        lambda at: (
            npo_reason_at(run.vitals, at, run.oxygen.is_ventilated_at, niv_at=run.oxygen.is_on_niv_at) is not None
        ),
    )
    run.orders.extend(added)


def _hold_oral_intake(stay: _Stay, run: _Run, day: int) -> None:
    """Issue #3552: at each reading of the day at a level that makes the
    patient nil by mouth (P / U) while the diet in force is oral, an NPO diet
    is ordered (a later day's diet order re-advances it once the level
    recovers), and every oral dose of the day scheduled while the patient is
    nil by mouth (P / U reading, ventilator) is held. Runs after the day's
    readings are final (complications, the airway escalation and the terminal
    course can change them). Draws nothing."""
    day_start = hospital_day_start(stay.admission_datetime, day)
    npo = load_oral_intake_rules().npo_diet
    diets = [o for o in run.orders if o.order_type == OrderType.DIET and o.status != OrderStatus.CANCELLED]
    for at in sorted(first_npo_readings(run.vitals, day_start)):
        in_force = max((o for o in diets if o.ordered_datetime <= at), key=lambda o: o.ordered_datetime, default=None)
        if in_force is not None and in_force.display_name == npo:
            continue
        run.prev_diet = in_force.display_name if in_force is not None else ""
        _append_diet_order(stay, run, day, npo, at, suffix=f"-LOC{at:%H%M}")
        diets = [o for o in run.orders if o.order_type == OrderType.DIET and o.status != OrderStatus.CANCELLED]
        run.oral_diet_since_day = None
    if diets:
        run.prev_diet = max(diets, key=lambda o: o.ordered_datetime).display_name
    day_end = day_start + timedelta(days=1)
    todays = [m for m in run.mars if day_start <= m.scheduled_datetime < day_end]
    apply_oral_intake_holds(todays, run.vitals, run.oxygen.is_ventilated_at, niv_at=run.oxygen.is_on_niv_at)


def _ventricular_rate_course(stay: _Stay, run: _Run) -> VentricularRateCourse | None:
    """The stay's ventricular-rate course (Issue #3274), from the first
    rate-control dose given so far (today's administrations are generated
    before today's vitals)."""
    spec = stay.protocol.ventricular_rate
    return ventricular_rate_course(spec, stay.severity, stay.archetype, stay.encounter_id, run.mars)


def _is_ventricular_rate_uncontrolled(stay: _Stay, run: _Run, day: int) -> bool:
    """Whether the stay's ventricular rate at the end of ``day`` is uncontrolled (Issue #3274)."""
    end_of_day = stay.admission_datetime + timedelta(days=day + 1)
    return is_ventricular_rate_uncontrolled(
        stay.protocol.ventricular_rate, _ventricular_rate_course(stay, run), end_of_day
    )


def _is_loop_diuretic_given(mars: list[MedicationAdministration], day_date: Any) -> bool:
    """True when a loop diuretic dose was given on ``day_date``."""
    classes = set(load_fluid_params().loop_diuretic.drug_classes)
    for m in mars:
        if m.status != "given":
            continue
        when = m.actual_datetime or m.scheduled_datetime
        if when.date() == day_date and classes & set(drug_classes(m.drug_id)):
            return True
    return False


def _give_prn_doses(run: _Run, vitals_today: list[VitalSignRecord]) -> None:
    """PRN analgesia / benzodiazepines on demand from today's pain scores and
    autonomic state (Issue #2085), round by round in time order. A round offers
    only the orders placed by its time (Issue #4177: a PRN order placed during
    the day, such as a drug-safety substitute, is not given at an earlier
    round; an order placed before every round is offered at each, as before).
    Draws nothing."""
    for vs in sorted(vitals_today, key=lambda v: v.recorded_datetime):
        placed = [o for o in run.orders if o.ordered_datetime <= vs.recorded_datetime]
        run.mars.extend(generate_prn_administrations(placed, [vs], run.state, run.prn_last_given, run.aki))


def _record_bedside_observations(stay: _Stay, run: _Run, day: int) -> None:
    """Vitals, on-demand PRN doses, the daily I/O record and ADL assessment."""
    patient, rng = stay.patient, stay.rng
    ward_nurse_id = assign_staff("medication_administration", stay.department, stay.roster, rng).get(
        "administering_nurse", FALLBACK_NURSE_ID
    )  # noqa: E501
    vitals_today = _generate_vitals(
        run.state,
        patient,
        day,
        stay.admission_datetime,
        rng,
        disease_id=stay.disease_id,
        nurse_id=ward_nurse_id,
        ventricular_rate=_ventricular_rate_course(stay, run),
        oxygen=run.oxygen,
        # Issue #4546: each reading reads the state at its own time.
        state_at_time=lambda when: _state_at_time(stay, run, day, when),
    )  # noqa: E501
    run.vitals.extend(vitals_today)
    _start_vasopressor_for_hypotension(stay, run, day, vitals_today)
    _transfuse_on_shock(stay, run, vitals_today)
    _give_prn_doses(run, vitals_today)

    # Daily I/O record
    # Issue #3271: the day's intake / output follows the disease, the loop
    # diuretic given today and the physiological state, and its net balance
    # feeds back into volume_status (read from tomorrow's state).
    io_date = (stay.admission_datetime + timedelta(days=day)).date()
    io = _generate_daily_io(
        run.state,
        patient,
        day,
        stay.admission_datetime,
        rng,
        disease_id=stay.disease_id,
        on_loop_diuretic=_is_loop_diuretic_given(run.mars, io_date),
        maintenance_iv_stopped=is_maintenance_iv_fluid_stopped(
            run.orders, hospital_day_start(stay.admission_datetime, day)
        ),
    )
    run.io_records.append(io)
    apply_state_delta(run.state, "volume_status", volume_status_shift(io.net_balance_ml, patient.weight_kg))

    # ADL assessment (admission, weekly, discharge approach)
    previous_adl = run.adl_assessments[-1].barthel_score if run.adl_assessments else None
    adl = _generate_adl_assessment(
        run.state,
        patient,
        day,
        stay.admission_datetime,
        rng,
        previous_score=previous_adl,
        symptom_floor=stay.symptom_floor,
    )
    if adl:
        run.adl_assessments.append(adl)


def _assess_adl_at_discharge(stay: _Stay, run: _Run, actual_los: int) -> None:
    """Issue #3647: an alive discharge has a Barthel assessment on the discharge
    date (admission date + ``actual_los``), from the final state, drawn on the
    stay's stream; skipped when an assessment already exists that date."""
    adl = _generate_adl_assessment(
        run.state,
        stay.patient,
        actual_los,
        stay.admission_datetime,
        stay.rng,
        previous_score=run.adl_assessments[-1].barthel_score if run.adl_assessments else None,
        at_discharge=True,
        symptom_floor=stay.symptom_floor,
    )
    if adl is not None and all(a.date != adl.date for a in run.adl_assessments):
        run.adl_assessments.append(adl)


class _StayComplicationActions:
    """The ``ComplicationActionContext`` of the complication action handlers
    (Issue #4183) over one stay on one hospital day: the capabilities the
    handlers of ``clinical_course.complication_handlers`` use, delegated to the
    day loop's own functions."""

    def __init__(self, stay: _Stay, run: _Run, day: int) -> None:
        self._stay = stay
        self._run = run
        self._day = day

    @property
    def orders(self) -> list[Order]:
        return self._run.orders

    @property
    def is_intubated(self) -> bool:
        return self._run.intubated

    def is_airway_escalation_allowed(self) -> bool:
        return _is_airway_escalation_allowed(self._stay, self._run)

    def start_oxygen_support(self, kind: str, at: datetime) -> None:
        if kind != OXYGEN_SUPPORT_NIV:
            raise ValueError(f"unknown oxygen support kind: {kind!r}")
        _start_niv(self._stay, self._run, self._day, at)

    def secure_airway(self, at: datetime) -> None:
        _secure_airway(self._stay, self._run, self._day, at)

    def trigger_icu(self, day: int) -> None:
        run = self._run
        run.icu_trigger_days.add(day)
        if not run.icu_transferred:
            # C5-22: capture day of transfer for Encounter.classHistory. First
            # trigger wins; subsequent ICU-triggering complications on later
            # days do not overwrite (the patient is already in ICU by then).
            run.icu_transferred_day = day
        run.icu_transferred = True

    @property
    def encounter_id(self) -> str:
        return self._stay.encounter_id

    @property
    def patient_id(self) -> str:
        return self._stay.patient.patient_id

    @property
    def country(self) -> str:
        return self._stay.country_key

    @property
    def attending_id(self) -> str:
        return self._stay.attending_id

    def is_running(self, drug: str) -> bool:
        return has_placed_order(self._run.orders, drug)

    def running_medication_names(self) -> list[str]:
        return running_medication_names(self._run)

    def gate_medication_orders(self, orders: list[Order], at: datetime, accepted: list[str]) -> list[Order]:
        from clinosim.modules import drug_safety

        active = drug_safety.active_medications(self._stay.patient, accepted)
        return self.gate_medication_orders_against(orders, at, active)

    def decide_doses_at_placement(self, orders: list[Order]) -> None:
        for order in orders:
            _decide_dose_at_placement(self._stay, self._run, order)

    def chart(self, orders: list[Order]) -> None:
        chart_new_orders(self._stay, self._run, orders, self._day)

    def is_still_running(self, drug: str) -> bool:
        return running_order(self._run.orders, drug) is not None

    @property
    def is_dvt_prophylaxis_planned(self) -> bool:
        return self._run.dvt_prophylaxis_planned

    @property
    def protocol_drugs(self) -> dict[str, Any]:
        return self._stay.protocol.drugs or {}

    def log_safety_skip(self, entry: SafetySkipEntry) -> None:
        self._stay.patient.safety_skip_log.append(entry)

    @property
    def patient(self) -> PatientProfile:
        return self._stay.patient

    @property
    def admission_datetime(self) -> datetime:
        return self._stay.admission_datetime

    @property
    def lab_results(self) -> list[OrderResult]:
        return self._run.lab_results

    @property
    def active_complications(self) -> set[str]:
        return self._run.active_complications

    @property
    def principal_icd_code(self) -> str:
        return str((self._stay.protocol.icd_codes or {}).get("primary") or "")

    def encounter_weight_kg(self) -> float:
        from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

        stay = self._stay
        return encounter_weight_kg(stay.patient, stay.encounter_id, stay.admission_datetime, stay.country_key)

    def creatinine_clearance(self, at: datetime) -> float | None:
        from clinosim.modules.renal.renal_antibiotic_dose import creatinine_clearance

        stay = self._stay
        renal = RenalDoseContext(self._run.lab_results, stay.country_key)
        return creatinine_clearance(stay.patient, stay.encounter_id, stay.admission_datetime, at, renal)

    def gate_medication_orders_against(self, orders: list[Order], at: datetime, active: list[str]) -> list[Order]:
        return _gate_medication_orders(self._stay, orders, at, active, self._run)

    @property
    def bleed_hold(self) -> StayBleedHold | None:
        return self._run.bleed_hold

    def record_bleed_hold(self, stop_action: str, at: datetime) -> None:
        from clinosim.modules.clinical_course.complication_actions import record_stay_bleed_hold

        self._run.bleed_hold = record_stay_bleed_hold(self._run.bleed_hold, stop_action, at)


class _ArchetypeComplicationActions(_StayComplicationActions):
    """The context of a complication treatment an archetype day names (Issue #4302): the
    archetype step runs before the day's medication record, which charts the placed orders, so
    the handlers' own charting of the onset day is not done again."""

    def chart(self, orders: list[Order]) -> None:
        return None


def _complication_onset(stay: _Stay, day: int) -> datetime:
    """The onset of a complication of hospital day ``day``: noon of the day (Phase 1a). The
    daily loop is per-day, not per-hour, so noon is a stable within-day anchor."""
    return (stay.admission_datetime + timedelta(days=day)).replace(hour=12, minute=0, second=0, microsecond=0)


def _has_complication(run: _Run, name: str) -> bool:
    """Whether the stay's complication record already has complication ``name``."""
    return name in complication_names(run.complications)


def _record_complication(stay: _Stay, run: _Run, day: int, name: str) -> datetime:
    """Record complication ``name`` of hospital day ``day`` and return its onset: the onset day
    and the noon-of-day timestamp (``_complication_onset``) go on the stay's complication record,
    from which the dated working diagnosis, the Condition and the narrative read when it fired.
    The one writer of a complication the daily loop records, whether drawn
    (``_apply_complications``) or named by the course (an archetype day's
    ``complication_treatment``, Issue #4400). It does not touch the active set the protocol's
    draws read, so the draws of the stay are unchanged. Draws nothing."""
    onset = _complication_onset(stay, day)
    run.complications.append(
        build_complication(name=name, onset_day=day, onset_datetime=onset.isoformat(), source="daily_loop")
    )
    return onset


def _apply_complications(stay: _Stay, run: _Run, day: int, comp_list: list) -> None:
    patient = stay.patient
    triggered = evaluate_complications(
        day,
        run.state,
        patient,
        comp_list,
        run.active_complications,
        stay.rng,
        severity=stay.severity,
        context=_complication_context(
            patient,
            run.orders,
            stay.admission_datetime,
            icu_day=run.icu_transferred_day if run.icu_transferred else None,
            intubated_day=run.intubated_day,
            surgery_day=stay.surgery[0] if stay.surgery else None,
            procedures=list(stay.prior_procedures or []) + run.escalation_procedures,
            dvt_prophylaxis=run.dvt_prophylaxis_planned,
            lab_results=run.lab_results,
        ),
        expected_multiplier=expected_risk_multiplier(stay.disease_id),
    )
    actions: ComplicationActionContext = _StayComplicationActions(stay, run, day)
    for comp in triggered:
        comp_name = comp.get("name", "unknown")
        # Issue #4400: a complication the course already recorded (an archetype day's
        # ``complication_treatment``) is not recorded or treated again when the protocol's
        # draw of it fires; the draw itself is made as before.
        if _has_complication(run, comp_name):
            count("complication.already_recorded_by_course")
            continue
        count_each("complication.action", comp.get("actions", []))
        own_holds = comp.get("sustained_state") or {}
        for var, delta in comp.get("state_impact", {}).items():
            if var == "inflammation_level" and delta > 0 and var not in own_holds:
                # Issue #3838: the fever of a complication ends once its treatment has acted.
                run.sustained[(comp_name, var)] = inflammation_push_hold(delta)
            else:
                apply_state_delta(run.state, var, delta)
        # Issue #3827: an effect that lasts while its driver does (DIC consumption).
        for var, hold in start_holds(comp, run.state).items():
            run.sustained[(comp_name, var)] = hold
        advance_holds(run.state, run.sustained)
        onset_dt = _record_complication(stay, run, day, comp_name)
        # Issue #3540: the day's vitals were charted before this impact was
        # applied; the readings from the onset carry the lowered level.
        if comp.get("state_impact", {}).get("consciousness_impairment", 0.0) > 0:
            lower_consciousness_from(run.vitals, onset_dt, run.state, stay.disease_id, day, stay.rng)
        # Issues #4183 / #4182 / #4185: every action kind is a handler of clinical_course,
        # run in its order (antibiotic, treatment / stop, oxygen support, airway, ICU, AKI).
        run_complication_handlers(ComplicationActionEvent(entry=comp, onset_datetime=onset_dt, day=day), actions)


def _start_ventilation(stay: _Stay, run: _Run, day: int, intubated_at: datetime) -> None:
    """From the intubation the stay is ventilated (Issue #3535): the readings
    already charted today after the intubation time (the vitals were
    generated before the escalation) are rewritten as ventilator readings,
    later readings follow the oxygen course, and the diet becomes the
    ventilated diet from the intubation. Draws nothing."""
    run.oxygen.start_ventilation(intubated_at)
    put_on_ventilator(run.vitals, intubated_at, run.state, stay.disease_id)
    _append_diet_order(stay, run, day, load_oxygen_course_rules().ventilation.diet, intubated_at, suffix="-VENT")
    run.oral_diet_since_day = None


def _start_niv(stay: _Stay, run: _Run, day: int, started_at: datetime) -> None:
    """A complication that requires non-invasive ventilation (Issue #3705): from
    its onset the readings carry the NIV device, a NIV order is placed (it also
    gives the FHIR Procedure) and the diet is NPO while on NIV. Nothing happens
    when the patient is already ventilated or on NIV. Draws nothing."""
    if run.oxygen.is_ventilated_at(started_at) or run.oxygen.is_on_niv_at(started_at):
        return
    count("complication.niv.started")
    run.oxygen.start_niv(started_at)
    put_on_niv(run.vitals, started_at, run.state, stay.disease_id)
    niv = load_oxygen_course_rules().niv
    already_ordered = any(
        o.order_type == OrderType.PROCEDURE
        and o.status != OrderStatus.CANCELLED
        and re.search(niv.existing_order_pattern, o.display_name or "", re.IGNORECASE)
        for o in run.orders
    )
    if not already_ordered:
        run.orders.append(
            Order(
                order_id=f"ORD-{stay.encounter_id}-NIV-D{day}",
                patient_id=stay.patient.patient_id,
                encounter_id=stay.encounter_id,
                order_type=OrderType.PROCEDURE,
                display_name=niv.order_name,
                urgency="urgent",
                clinical_intent=t("order_intent.niv", "en", day=day),
                clinical_intent_ja=t("order_intent.niv", "ja", day=day),
                ordered_datetime=started_at,
                ordered_by=stay.attending_id,
                status=OrderStatus.PLACED,
            )
        )
    # The day's diet order was placed before the complication (later in the day than its
    # onset): an oral diet ordered after NIV started is cancelled.
    cancelled = False
    for o in run.orders:
        if o.order_type == OrderType.DIET and o.ordered_datetime >= started_at and o.display_name != niv.diet:
            o.status = OrderStatus.CANCELLED
            cancelled = True
    if cancelled:
        kept = [o for o in run.orders if o.order_type == OrderType.DIET and o.status != OrderStatus.CANCELLED]
        run.prev_diet = max(kept, key=lambda o: o.ordered_datetime).display_name if kept else ""
    _append_diet_order(stay, run, day, niv.diet, started_at, suffix="-NIV")
    run.oral_diet_since_day = None


def _update_niv(stay: _Stay, run: _Run, day: int, *, last_day: bool) -> None:
    """End of day: wean NIV (at the start of the next hospital day) when the weaning
    rule of ``reference_data/oxygen_course.yaml`` is met. Draws nothing."""
    oxygen = run.oxygen
    if oxygen.niv_start is None or oxygen.niv_end is not None:
        return
    started_day = (oxygen.niv_start.date() - stay.admission_datetime.date()).days
    if oxygen.is_niv_wean_due(
        run.state.oxygenation_impairment,
        run.state.consciousness_impairment,
        day - started_day,
        force=last_day,
    ):
        oxygen.end_niv(hospital_day_start(stay.admission_datetime, day + 1))


def _update_ventilation(stay: _Stay, run: _Run, day: int, *, last_day: bool) -> None:
    """End of day: extubate (at the start of the next hospital day) when the
    extubation rule of ``reference_data/oxygen_course.yaml`` is met. Draws
    nothing."""
    oxygen = run.oxygen
    if oxygen.ventilation_start is None or oxygen.ventilation_end is not None or run.intubated_day is None:
        return
    if oxygen.is_extubation_due(
        run.state.oxygenation_impairment,
        run.state.consciousness_impairment,
        day - run.intubated_day,
        force=last_day,
    ):
        oxygen.end_ventilation(hospital_day_start(stay.admission_datetime, day + 1))


def _record_icu_support(stay: _Stay, run: _Run, day: int) -> None:
    """End of day: whether the day had ICU-level support (Issue #3555,
    ``reference_data/icu_step_down.yaml``), kept for the step-down derivation
    after the loop. Draws nothing."""
    start = hospital_day_start(stay.admission_datetime, day)
    today = [v for v in run.vitals if start <= v.recorded_datetime < start + timedelta(days=1)]
    run.icu_support.append(
        day_has_icu_support(
            physiology_needs_icu=is_icu_escalation_needed(run.state),
            ventilated=run.oxygen.is_ventilated_during(start),
            vasoactive_infusion=has_vasoactive_infusion_during(run.orders, start, start + timedelta(days=1)),
            consciousness_levels=[v.consciousness_level for v in today],
            oxygen_flows_lpm=[v.oxygen_flow_rate_lpm for v in today if v.oxygen_flow_rate_lpm],
            icu_complication=day in run.icu_trigger_days,
        )
    )


def _secure_airway(stay: _Stay, run: _Run, day: int, intubated_at: datetime) -> None:
    """Intubate and ventilate from ``intubated_at``: the intubation procedure,
    the ventilator state of the readings from then on and the ventilated diet.
    The one path of the state-driven escalation and of a complication that
    requires intubation (Issue #3639). Draws nothing."""
    run.intubated = True
    run.intubated_day = day
    _start_ventilation(stay, run, day, intubated_at)
    run.escalation_procedures.append(
        build_intubation_procedure(
            stay.patient.patient_id,
            stay.encounter_id,
            intubated_at,
            stay.country,
            f"PROC-{stay.patient.patient_id}-AIR{day:02d}",
            performer_id=stay.attending_id,
        )
    )


def _escalate_airway_and_icu(stay: _Stay, run: _Run, day: int) -> None:
    """State-driven airway / ICU escalation (Issue #2091): intubation on the
    day the airway threshold is crossed, ICU transfer for airway or shock."""
    if not run.intubated and is_airway_escalation_needed(run.state) and _is_airway_escalation_allowed(stay, run):
        _secure_airway(
            stay,
            run,
            day,
            stay.admission_datetime + timedelta(days=day, hours=load_daily_loop().airway_escalation_hour),
        )
    if not run.icu_transferred and is_icu_escalation_needed(run.state):
        run.icu_transferred_day = day
        run.icu_transferred = True


def _dies_today(stay: _Stay, run: _Run, day: int, expected_mortality_multiplier: float) -> bool:
    """Mortality (disease-specific rate from YAML benchmarks)."""
    benchmark_mortality = stay.protocol.outcome_benchmarks.get(stay.country_key, {}).get("in_hospital_mortality", 0.0)
    drawn = _evaluate_mortality(
        run.state,
        stay.patient,
        severity=stay.severity,
        day=day,
        rng=stay.rng,
        disease_mortality_rate=benchmark_mortality,
        # Issue #5173: the planned stay includes the days a scheduled operation or first
        # rehabilitation session hold the patient past the sampled target length.
        target_los=max(stay.target_los, 0 if stay.rehab_first_day is None else stay.rehab_first_day + 1),
        # Issue #2098: worst consciousness / oxygenation so far, relative to
        # the disease's presentation mix (keeps the benchmark average).
        state_relative_risk=mortality_state_multiplier(
            max(s.consciousness_impairment for s in run.state_history),
            max(s.oxygenation_impairment for s in run.state_history),
        )
        / expected_mortality_multiplier,
    )
    if stay.alive_through_day is not None and day <= stay.alive_through_day:
        return False  # Issue #4591: forced alive; the draw above was still made
    # Issue #3633: the draw above is made either way (the stay's RNG stream is
    # unchanged); a person whose population death date is reached by the end of
    # today dies today, so the stay ends in that death, not in a discharge.
    return drawn or _is_population_death_due(stay, day)


def _is_population_death_due(stay: _Stay, day: int) -> bool:
    """True when the person's population death date is on or before the date
    the death would be recorded for a death today (Issue #3633). Draws nothing."""
    from clinosim.simulator.inpatient import _planned_discharge_datetime

    if stay.population_death_date is None:
        return False
    return _planned_discharge_datetime(stay.admission_datetime, day + 1, 0).date() >= stay.population_death_date


def _drop_doses_after_death(stay: _Stay, run: _Run, day: int) -> None:
    """No dose is charted after the death: the doses of the death day's
    hospital day (which runs 24 hours from the admission time) charted after
    the death time are removed, e.g. the rest-of-day doses of a vasopressor
    started for the terminal hypotension (Issue #3332). Draws nothing."""
    from clinosim.simulator.inpatient import _planned_discharge_datetime

    death_time = _planned_discharge_datetime(stay.admission_datetime, day + 1, 0)
    run.mars[:] = [m for m in run.mars if (m.actual_datetime or m.scheduled_datetime) <= death_time]


def _drop_orders_after_death(stay: _Stay, run: _Run, day: int) -> None:
    """No order is placed after the death (Issue #4039): the day's escalation,
    archetype and medication-change orders of the death day's hospital day that
    are dated after the death time are removed. Draws nothing."""
    from clinosim.modules.clinical_course.terminal_course import drop_orders_after_death
    from clinosim.simulator.inpatient import _planned_discharge_datetime

    drop_orders_after_death(run.orders, _planned_discharge_datetime(stay.admission_datetime, day + 1, 0))


def _record_terminal_course(stay: _Stay, run: _Run, day: int) -> None:
    """Issue #2985: the final hours before a death drawn today deteriorate
    (``terminal_course.apply_terminal_course``). The death time is the one
    the inpatient simulator records (00:mm after the last hospital day)."""
    from clinosim.modules.clinical_course.terminal_course import apply_terminal_course, drop_results_after_death
    from clinosim.simulator.inpatient import _planned_discharge_datetime

    death_time = _planned_discharge_datetime(stay.admission_datetime, day + 1, 0)
    # Issue #3280: no lab result is timed after the death.
    drop_results_after_death(run.orders, run.lab_results, death_time)
    apply_terminal_course(
        run.vitals,
        run.state_history,
        stay.patient,
        disease_id=stay.disease_id,
        death_time=death_time,
        rng=stay.rng,
        stay_oxygen=run.oxygen,
    )


def _wean_vasoactive_support(stay: _Stay, run: _Run, day: int) -> None:
    """Stop the running vasopressor / inotrope infusions at the start of the
    day once the pressures recorded before it met the target and the patient
    is out of shock (Issue #3270); no dose of them is given from then on.
    Draws nothing."""
    if day == 0:
        return
    stop_weaned_vasoactive_infusions(
        run.orders, run.mars, run.vitals, is_in_shock(run.state), hospital_day_start(stay.admission_datetime, day)
    )


def _transition_ketoacidosis_to_subcutaneous(stay: _Stay, run: _Run, day: int, *, discharge_day: bool = False) -> None:
    """Switch a diabetic-ketoacidosis stay to subcutaneous basal insulin at the
    start of the day once the resulted labs meet the resolution criteria (or the
    infusion reached its day cap), and end the intravenous insulin, saline and
    potassium orders after the overlap (Issue #3450). The basal order's first
    dose is given at the switch (Issue #4402); on ``discharge_day`` it is
    charted with the other doses of that day (``_discharge_day_doses``, Issue
    #4430). Draws nothing from the stay's stream."""
    if day == 0 or stay.disease_id not in load_ketoacidosis_resolution_rules().disease_ids:
        return
    day_start = hospital_day_start(stay.admission_datetime, day)
    transition_at = ketoacidosis_transition_time(run.orders, run.lab_results, day_start)
    if transition_at is None:
        return
    count("response.ketoacidosis.subcutaneous_transition")
    patient = stay.patient

    def _weight() -> float:
        from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

        return float(encounter_weight_kg(patient, stay.encounter_id, stay.admission_datetime, stay.country_key))

    # Issue #4186: metabolic builds the basal order (home dose, else the
    # weight-based start dose); None when the protocol lists no basal entry.
    basal = ketoacidosis_subcutaneous_orders(
        stay.protocol.drugs or {},
        country_key=stay.country_key,
        encounter_id=stay.encounter_id,
        patient_id=patient.patient_id,
        attending_id=stay.attending_id,
        day=day,
        day_start=transition_at,
        home_meds=list(patient.baseline_chronic_medications or []) + list(patient.current_medications or []),
        weight_kg=_weight,
    )
    placed: list[Order] = []
    if basal is not None:
        # Issue #4177: gated when placed, before a dose of it is charted.
        placed = _place_medication_orders(stay, run, basal)
        # Issue #4402: the first basal dose, given before the infusions end, is
        # on the record of a stay discharged that day (Issue #4430: charted
        # with the discharge day's doses).
        count("ketoacidosis.basal_first_dose.charted_on_discharge_day", when=discharge_day and bool(placed))
    # Issue #4614: the placed basal order replaces the insulin infusion and names it.
    stop_ketoacidosis_infusions(run.orders, transition_at, placed[0] if placed else None)


def _is_on_vasoactive_support(stay: _Stay, run: _Run, day: int) -> bool:
    """Whether a vasopressor / inotrope infusion ran on any of the last
    ``off_support_days_before_discharge`` hospital days up to ``day``
    (Issue #3270)."""
    off_days = load_vasoactive_weaning_rules().off_support_days_before_discharge
    return has_vasoactive_support_after(run.orders, hospital_day_start(stay.admission_datetime, day + 1 - off_days))


def _manage_volume_gated_orders(stay: _Stay, run: _Run, day: int) -> None:
    """Order the protocol drugs that are only for a fluid-overloaded patient (``only_if:
    fluid_overload``, the AKI furosemide, Issue #4887) on the first morning the patient's volume status
    is at the overload level, through the drug-safety gate like any order placed in the loop, and end
    the course the morning the overload is gone. The state is the one at the start of the day. Draws
    nothing."""
    from clinosim.modules.order.volume_gated_orders import (
        end_resolved_overload_courses,
        rounds_time,
        volume_gated_order_ids,
        volume_gated_orders,
    )

    drugs = stay.protocol.drugs or {}
    ids = volume_gated_order_ids(drugs, stay.country_key, stay.encounter_id)
    if not ids:
        return
    day_start = hospital_day_start(stay.admission_datetime, day)
    end_resolved_overload_courses(run.orders, run.state, day_start, ids)
    pending = not any(o.order_id in ids for o in run.orders)
    orders = volume_gated_orders(
        drugs,
        state=run.state,
        encounter_id=stay.encounter_id,
        patient_id=stay.patient.patient_id,
        country_key=stay.country_key,
        attending_id=stay.attending_id,
        ordered_at=rounds_time(day_start, stay.admission_datetime),
        existing=run.orders,
    )
    if pending and decision_log.is_enabled():
        decision_log.decision(
            "order.volume_gated.fluid_overload",
            patient_id=stay.patient.patient_id,
            encounter_id=stay.encounter_id,
            fired=bool(orders),
            reason="overloaded" if orders else "not_overloaded",
            day=day,
            volume_status=run.state.volume_status,
        )
    if orders:
        _place_medication_orders(stay, run, orders)


def _end_crystalloid_challenge(stay: _Stay, run: _Run, day: int) -> None:
    """End the stay's fluid challenge (the AKI crystalloid, ``regimen: challenge``) at the first of
    its ends the record gives at the start of hospital ``day`` (Issue #4876,
    ``order.crystalloid_course``): the course length, an anuric day, a potassium at the treatment
    threshold, the start of a dialysis session. Draws nothing."""
    dialysis_type = load_renal_replacement_rules().procedure_type
    end_crystalloid_courses(
        run.orders,
        day_start=hospital_day_start(stay.admission_datetime, day),
        io_records=run.io_records,
        potassium=potassium_history(run.lab_results),
        dialysis_starts=[p.start_datetime for p in run.escalation_procedures if p.procedure_type == dialysis_type],
    )


def _discharge_day_doses(stay: _Stay, run: _Run, day: int) -> list[MedicationAdministration]:
    """The doses of the discharge day, hospital ``day`` (= the length of stay),
    which no loop day charts (Issue #4430): the day starts like any other (the
    vasoactive wean, the ketoacidosis transition and the maintenance IV-fluid
    stop at its start), then the orders still running are charted for the whole
    calendar day with the day's holds (hyperkalemia, AKI, lactate, vasoactive
    infusion; the vital-sign hold parameters on the latest vital signs before
    each dose). The caller keeps the doses at or before the discharge time
    (``medication_pipeline.doses_before_discharge``), which is drawn after the
    loop. The staff draw is made on the stay's stream. A stay that ended in death has no discharge day."""
    if run.death_occurred:
        return []
    _wean_vasoactive_support(stay, run, day)
    # Issue #3450: a resolved ketoacidosis goes home on subcutaneous insulin, not on the infusion.
    _transition_ketoacidosis_to_subcutaneous(stay, run, day, discharge_day=True)
    stop_maintenance_iv_fluid(
        run.orders, day, run.oral_diet_since_day, hospital_day_start(stay.admission_datetime, day)
    )
    # Issue #4048: the acute schedule of a stepped drug does not run on the day of discharge.
    end_scheduled_steps(run.orders, hospital_day_start(stay.admission_datetime, day))
    mars = generate_mar(
        stay.patient,
        run.orders,
        day,
        stay.admission_datetime,
        department=stay.department,
        roster=stay.roster,
        rng=stay.rng,
        potassium_hold=run.potassium_hold,
        child=stay.child,
        aki=run.aki,
        lactate=run.lactate,
        sodium=run.sodium,
        dose_floor=stay.ed_start,
    )
    apply_vital_holds(mars, run.vitals, stay.patient.baseline_vitals, run.orders)
    count("discharge_day.mar.charted", len(mars))
    return mars


def _run_daily_loop(
    state: PhysiologicalState,
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    archetype: str,
    differential: Any,
    admission_orders: list[Order],
    admission_datetime: datetime,
    target_los: int,
    healthcare: HealthcareSystemConfig,
    roster: StaffRoster,
    rng: np.random.Generator,
    chronic_monitoring: list[dict] | None = None,
    *,
    country_key: str,
    min_los: int = 3,
    hospital_state: Any = None,
    hospital_ops: dict | None = None,
    attending_id: str = "",
    department: str = "internal_medicine",
    severity: str = "moderate",
    encounter_id: str = "",
    imaging_seq_counter: dict[str, int] | None = None,
    ed_start: datetime | None = None,
    symptom_floor: dict[str, float] | None = None,
    max_los: int | None = None,
    surgery: tuple[int, float] | None = None,
    prior_procedures: list | None = None,
    co_disease: CoDiseaseCourse | None = None,
    population_death_date: date | None = None,
    alive_through_day: int | None = None,
    rehab_first_day: int | None = None,
    operation_impacts: tuple | None = None,
    master_seed: int,
) -> DailyLoopResult:
    """Run the day-by-day simulation loop. Returns all generated data.

    Each day runs the phases in a fixed order — state update, orders, lab
    results, diagnosis, archetype modifications, escalation, MAR, diet,
    bedside observations, complications, airway / ICU escalation — then the
    death / discharge / stay-extension checks. The order is load-bearing:
    the phases share one RNG stream.
    """
    stay = _Stay(
        patient=patient,
        disease_id=disease_id,
        protocol=protocol,
        archetype=archetype,
        admission_datetime=admission_datetime,
        target_los=target_los,
        healthcare=healthcare,
        roster=roster,
        rng=rng,
        chronic_monitoring=chronic_monitoring,
        country_key=country_key,
        min_los=min_los,
        hospital_state=hospital_state,
        hospital_ops=hospital_ops,
        attending_id=attending_id,
        department=department,
        severity=severity,
        encounter_id=encounter_id,
        # Thread imaging sequence counter from caller (initialized at day=0 in
        # simulate_inpatient_encounter). Fallback to {"I": 0} for callers that
        # don't pass it (backward-compat for direct test calls).
        imaging_seq=imaging_seq_counter if imaging_seq_counter is not None else {"I": 0},
        symptom_floor=symptom_floor,
        max_los=max_los,
        surgery=surgery,
        prior_procedures=prior_procedures,
        child=child_dosing(patient, encounter_id, admission_datetime, country_key),
        co_disease=co_disease,
        ed_start=ed_start,
        population_death_date=population_death_date,
        alive_through_day=alive_through_day,
        rehab_first_day=rehab_first_day,
        operation_impacts=operation_impacts,
        master_seed=master_seed,
    )
    run = _Run(
        state=state,
        differential=differential,
        orders=list(admission_orders),
        state_history=[deepcopy(state)],
        dvt_prophylaxis_planned=False,
    )
    expected_mortality_multiplier = expected_state_multiplier(protocol)
    run.dvt_prophylaxis_planned = _is_dvt_prophylaxis_planned(
        patient, protocol, admission_datetime, target_los, orders=admission_orders, country=country_key
    )
    _escalate_on_arrival(stay, run)

    comp_list = protocol.complications if protocol.complications else []
    # The sampled target LOS is the stay ceiling; it is extended one day at a
    # time (up to max_los) while autonomic symptoms are uncontrolled, and up to
    # ``max_extension_days`` past max_los while on vasoactive support (Issue
    # #3270). Stays that never extend run exactly ``target_los`` days as before.
    los_ceiling = target_los
    # Issue #3931: Japanese practice keeps a stable patient until the sampled target length.
    first_release_day = (
        max(min_los, target_los - 1)
        if load_care_practice(country_key).hold_stable_patient_to_sampled_target
        else min_los
    )
    # Issue #4633: nor before the archetype's last authored step day (the floor the sampled stay already honours).
    step_floor = authored_step_los_floor(protocol, archetype)
    if step_floor is not None:
        first_release_day = max(first_release_day, step_floor - 1)
    actual_los = max(1, target_los)  # a stay whose loop never runs
    on_support = False
    unresolved = False
    loop_days = max(target_los, max_los or 0) + load_vasoactive_weaning_rules().max_extension_days
    if stay.rehab_first_day is not None:
        # Issue #4728: the stay does not end before the post-operative rehabilitation has started (the first
        # session is on hospital date ``rehab_first_day``; the discharge date is the one after it at the earliest).
        first_release_day = max(first_release_day, stay.rehab_first_day)
        los_ceiling = max(los_ceiling, stay.rehab_first_day + 1)
        loop_days = max(loop_days, stay.rehab_first_day + 1)
    if stay.alive_through_day is not None:
        # Issue #4591: a forced stay reaches its day (no release before it, the ceiling past it).
        first_release_day = max(first_release_day, stay.alive_through_day)
        los_ceiling = max(los_ceiling, stay.alive_through_day + 1)
        loop_days = max(loop_days, stay.alive_through_day + 1)
    for day in range(loop_days):
        actual_los = day + 1
        decay_dialysis_clearance(run.state)
        _advance_state(stay, run, day)
        if co_disease is not None:
            # Issue #3392: a late recognised co-disease is worked up and treated from today.
            _place_medication_orders(stay, run, co_disease.orders_due(day))
        if day >= 1:
            _place_daily_lab_and_imaging_orders(stay, run, day)
        # Chronic condition monitoring labs (additional to disease protocol)
        if chronic_monitoring and day >= 1:
            run.orders.extend(
                _place_chronic_monitoring_orders(
                    chronic_monitoring,
                    patient.patient_id,
                    day,
                    admission_datetime,
                    rng,
                    encounter_id=encounter_id,
                    ordered_by=attending_id,
                    already_drawn=placed_lab_analytes(run.orders, run.lab_datetime) if run.lab_datetime else None,
                    placed_orders=run.orders,
                )
            )
        day_results_start = _result_labs(stay, run, day)
        if day == 0:
            _decide_admission_renal_doses(stay, run)  # Issue #4179
            _reverse_held_anticoagulants(stay, run)  # Issue #4306
            _apply_source_control_courses(stay, run)  # Issue #4718, after the renal doses
        # Issue #4112: before the renal review, which then reads the oral drug as the course's last order.
        _step_down_antibiotics(stay, run, day)
        _end_responding_archetype_antibiotics(stay, run, day)  # Issue #4721
        _review_renal_doses(stay, run, day)  # Issue #4316
        # Issue #4140: the after-results responses, in this fixed order (design section 4.4).
        hyperkalemia = respond_to_hyperkalemia(
            run.lab_results,
            run.lab_results[day_results_start:],
            hold=run.potassium_hold,
            last_day=run.hyperkalemia_last_day,
            day=day,
            patient_id=stay.patient.patient_id,
            encounter_id=stay.encounter_id,
            country=stay.country_key,
            ordered_by=stay.attending_id,
            parse_dose=parse_dose_string,
        )
        run.potassium_hold, run.hyperkalemia_last_day = hyperkalemia.hold, hyperkalemia.last_day
        # Issue #4783: a potassium drawn late yesterday resulted with today's labs; doses after it are re-judged.
        hold_supplement_doses_after_late_results(run.mars, run.potassium_hold)
        _place_medication_orders(stay, run, hyperkalemia.orders)
        run.aki = aki_course(run.lab_results)
        dialysis = renal_replacement_step(
            run.aki,
            run.lab_results[day_results_start:],
            run.state,
            day=day,
            first_indication_day=run.rrt_first_indication_day,
            last_session_day=run.rrt_last_session_day,
            patient_id=stay.patient.patient_id,
            encounter_id=stay.encounter_id,
            country=stay.country,
            day_start=hospital_day_start(stay.admission_datetime, day),
            performer_id=stay.attending_id,
        )
        _transfuse_on_low_hemoglobin(stay, run, day, day_results_start)
        run.rrt_first_indication_day, run.rrt_last_session_day = (
            dialysis.first_indication_day,
            dialysis.last_session_day,
        )
        if dialysis.procedure is not None:
            run.escalation_procedures.append(dialysis.procedure)
        # Issue #4656: the session of a maintenance-dialysis patient on a schedule day.
        maintenance = maintenance_session(
            patient,
            day=day,
            admission_datetime=admission_datetime,
            encounter_id=encounter_id,
            country=stay.country,
            performer_id=attending_id,
            acute_session=dialysis.procedure,
            master_seed=stay.master_seed,
        )
        if maintenance is not None:
            run.escalation_procedures.append(maintenance)
            # Issue #4663: the session clears part of the kidney failure from the state, as an acute one does.
            # ``rrt_last_session_day`` stays as it is: it holds the discharge of a stay for ``discharge_defer_days``
            # after a session, and a patient dialysed every second day would be held for the whole extension.
            start_session(run.state)
        run.lactate = lactate_course(run.lab_results)
        # Issue #5346: a thiazide waits while the sodium is low; doses after a late result are re-judged.
        run.sodium = sodium_course(run.lab_results)
        hold_doses_after_late_sodium(run.mars, run.sodium)
        if day >= 1:
            _update_diagnosis(stay, run, day, day_results_start)
        _apply_archetype_modifications(stay, run, day)
        _apply_antithrombotic_plan(stay, run, day)
        if day == TREATMENT_ESCALATION_DAY and run.state.inflammation_level > MIN_TREATMENT_ESCALATION_INFLAMMATION:
            _escalate_treatment(stay, run, day)
        _wean_vasoactive_support(stay, run, day)
        _transition_ketoacidosis_to_subcutaneous(stay, run, day)
        # Issue #3409: the maintenance IV fluid ends once the patient eats.
        stop_maintenance_iv_fluid(
            run.orders, day, run.oral_diet_since_day, hospital_day_start(stay.admission_datetime, day)
        )
        _end_crystalloid_challenge(stay, run, day)  # Issue #4876
        _manage_volume_gated_orders(stay, run, day)  # Issue #4887
        _continue_parenteral_step_down(stay, run, day)
        mars_today = generate_mar(
            patient,
            run.orders,
            day,
            admission_datetime,
            department=department,
            roster=roster,
            rng=rng,
            potassium_hold=run.potassium_hold,
            child=stay.child,
            aki=run.aki,
            lactate=run.lactate,
            sodium=run.sodium,
            dose_floor=stay.ed_start,
        )
        run.mars.extend(mars_today)
        # Issue #4657: the supplemental dose after the day's hemodialysis session.
        run.mars.extend(
            post_dialysis_doses(
                dialysis.procedure or maintenance,
                run.orders,
                admission_datetime=admission_datetime,
                department=department,
                roster=roster,
                rng=rng,
                dose_floor=stay.ed_start,
            )
        )
        _order_diet(stay, run, day)
        _record_bedside_observations(stay, run, day)
        # Issue #3233: the vital-sign hold parameters read the vital signs
        # recorded before each dose (today's are recorded after the MAR).
        due = doses_to_judge(run.mars, admission_datetime, day)
        apply_vital_holds(due, run.vitals, patient.baseline_vitals, run.orders)
        if comp_list and day >= 1:
            _apply_complications(stay, run, day, comp_list)
        _escalate_airway_and_icu(stay, run, day)
        _hold_oral_intake(stay, run, day)

        if _dies_today(stay, run, day, expected_mortality_multiplier):
            run.death_occurred = True
            _record_terminal_course(stay, run, day)
            # Issue #5334: the final hours' pressures are rewritten after the day's doses were judged.
            apply_vital_holds(
                doses_to_judge(run.mars, admission_datetime, day), run.vitals, patient.baseline_vitals, run.orders
            )
            _hold_oral_intake(stay, run, day)
            # Issue #3332: the terminal hypotension is treated like any other.
            day_start = hospital_day_start(stay.admission_datetime, day)
            _start_vasopressor_for_hypotension(
                stay,
                run,
                day,
                [v for v in run.vitals if day_start <= v.recorded_datetime < day_start + timedelta(days=1)],
            )
            _drop_doses_after_death(stay, run, day)
            _drop_orders_after_death(stay, run, day)
            break
        # Issue #3535: extubation at the start of tomorrow when the rule is
        # met; no discharge on a day the patient was ventilated.
        _record_icu_support(stay, run, day)
        _update_ventilation(stay, run, day, last_day=day + 1 >= loop_days)
        _update_niv(stay, run, day, last_day=day + 1 >= loop_days)
        ventilated = is_on_ventilator_or_niv(run.oxygen, hospital_day_start(stay.admission_datetime, day))
        count("discharge.held.ventilation", when=ventilated)
        # Issue #3270: no discharge on or within the observation day after
        # vasopressor / inotrope support.
        on_support = _is_on_vasoactive_support(stay, run, day)
        count("discharge.held.vasoactive_support", when=on_support)
        # Issue #3274: an arrhythmia stay stays until its rate is controlled.
        rate_uncontrolled = _is_ventricular_rate_uncontrolled(stay, run, day)
        count("discharge.held.ventricular_rate", when=rate_uncontrolled)
        # Issue #3281: nor while AKI is still worsening (Issue #4574) or a fever persists.
        dialysis_recent = _is_renal_replacement_recent(run, day)
        unresolved = has_unresolved_discharge_findings(
            run.aki, run.vitals, run.lab_results, dialysis_recent=dialysis_recent
        )
        count("discharge.held.findings_unresolved", when=unresolved)
        # Issue #4142: the reasons above are the named discharge criteria.
        criteria_inputs = DischargeInputs(
            target_los=target_los,
            max_los=max_los,
            ventilated=ventilated,
            on_vasoactive_support=on_support,
            vasoactive_max_extension_days=load_vasoactive_weaning_rules().max_extension_days,
            ventricular_rate_uncontrolled=rate_uncontrolled,
            findings_unresolved=unresolved,
            aki=run.aki,
            vitals=run.vitals,
            lab_results=run.lab_results,
            dialysis_recent=dialysis_recent,
        )
        # Early discharge: if state-based criteria met before target_los
        # (not for protocols whose recovery the physiology does not model,
        # e.g. psychiatric admissions, Issue #2132).
        # The criteria are side-effect free and draw nothing (clinical_course.discharge_criteria), so the
        # first blocking one is read before the release test, which the decision log names (Issue #4594).
        blocker = first_blocking_criterion(criteria_inputs, DISCHARGE_CRITERIA)
        if (
            day >= first_release_day
            and getattr(protocol, "state_based_discharge", True)
            and blocker is None
            and _check_discharge_ready(run.state, day, country_key, symptom_floor)
        ):
            break  # actual_los = day + 1
        if blocker is not None and decision_log.is_enabled():
            decision_log.decision(
                f"discharge.criterion.{blocker.name}",
                patient_id=patient.patient_id,
                encounter_id=encounter_id,
                fired=True,
                reason="blocks_release",
                day=day,
                release_window=day >= first_release_day,
            )
        if day + 1 >= los_ceiling:
            # The gate's own state check, then the criteria in list order (the
            # first that keeps the patient ends the evaluation). Issue #4574:
            # hypoperfusion keeps the patient only while the record shows it.
            keeper = None
            if (
                not extend_stay_for_symptoms(
                    run.state,
                    los_ceiling,
                    max_los,
                    symptom_floor,
                    hypoperfusion_in_record=is_hypoperfusion_recorded(run.vitals, run.lab_results),
                )
                and (keeper := first_keeping_criterion(criteria_inputs, los_ceiling, DISCHARGE_CRITERIA)) is None
            ):
                break
            if keeper is not None and decision_log.is_enabled():
                decision_log.decision(
                    f"discharge.criterion.{keeper.name}",
                    patient_id=patient.patient_id,
                    encounter_id=encounter_id,
                    fired=True,
                    reason="keeps_at_ceiling",
                    day=day,
                )
            count("discharge.ceiling_extended")
            los_ceiling += 1

    # Issue #3642: the diagnosis is made from the creatinine, so the AKI is
    # dated at the first result that meets the definition.
    run.complications = date_aki_complications(run.complications, run.lab_results, stay.admission_datetime)
    # Issue #4430: the discharge day is charted up to the discharge.
    discharge_day_mars = _discharge_day_doses(stay, run, day + 1)
    if not run.death_occurred:
        _assess_adl_at_discharge(stay, run, actual_los)
    icu_discharge_day = None
    if run.icu_transferred:
        icu_discharge_day, _basis = step_down_day(
            run.icu_transferred_day, run.icu_support, actual_los, died=run.death_occurred
        )
    # Issue #4177: every medication was gated when it was placed.
    orders = run.orders
    return DailyLoopResult(
        orders=orders,
        lab_results=run.lab_results,
        vitals=run.vitals,
        mars=run.mars,
        discharge_day_mars=discharge_day_mars,
        io_records=run.io_records,
        adl_assessments=run.adl_assessments,
        state_history=run.state_history,
        complications=run.complications,
        death_occurred=run.death_occurred,
        icu_transferred=run.icu_transferred,
        icu_transferred_day=run.icu_transferred_day,
        icu_discharge_day=icu_discharge_day,
        escalation_procedures=run.escalation_procedures,
        differential=run.differential,
        actual_los=actual_los,
        on_vasoactive_support=on_support and not run.death_occurred,
        aki_at_discharge=run.aki.is_active and not run.death_occurred,
        findings_unresolved_at_discharge=has_unresolved_discharge_findings(
            run.aki, run.vitals, run.lab_results, dialysis_recent=_is_renal_replacement_recent(run, day)
        )
        and not run.death_occurred,
        airway_declined=run.airway_declined,
        bleed_hold=run.bleed_hold,
        hypoperfusion_in_record_at_discharge=is_hypoperfusion_recorded(run.vitals, run.lab_results),
        lactate_high_at_discharge=bool(run.lactate.points)
        and run.lactate.is_active_at(run.lactate.points[-1][0])
        and not run.death_occurred,
    )


# ============================================================
# Findings extraction for diagnosis
# ============================================================


def _extract_findings(
    lab_results: list[OrderResult],
    disease_id: str,
    day: int,
) -> list[tuple[str, bool]]:
    """Extract diagnostic findings from the day's lab results for Bayesian update."""
    findings: list[tuple[str, bool]] = []

    lab_rules = lab_finding_rules()
    for r in lab_results:
        rule = lab_rules.get(r.lab_name)
        if rule is not None:
            v = r.value if isinstance(r.value, (int, float)) else 0
            findings.append((rule.finding, v > rule.above))

    # Day 1: imaging findings (simulated)
    if day == 1:
        findings.extend((finding, True) for finding in day1_imaging_findings(disease_id))

    return findings
