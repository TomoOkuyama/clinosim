"""Inpatient simulation — patient encounter, daily loop, MAR, vitals, etc."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import numpy as np

from clinosim.codes.hl7_encounter import ActPriority, AdmitSource, DischargeDisposition
from clinosim.codes.valuesets import code_by_chronic_prefix, iter_chronic_codes
from clinosim.countries import country_slot
from clinosim.fired_counters import count
from clinosim.modules._shared import CO_DISEASE_SEVERITY
from clinosim.modules.clinical_course.complication_dx import complication_diagnoses
from clinosim.modules.clinical_course.complication_handlers import complication_discharge_effects
from clinosim.modules.clinical_course.complications import complication_names
from clinosim.modules.clinical_course.delirium import delirium_code, derive_delirium, has_delirium
from clinosim.modules.clinical_course.engine import (
    course_time_scale,
    sample_archetype,
)
from clinosim.modules.clinical_course.modifier_conditions import archetype_modifier_prevalence
from clinosim.modules.clinical_course.prior_history import seed_prior_history
from clinosim.modules.diagnosis.engine import (
    discharge_code_is_admissible,
    discharge_diagnosis_code,
    initialize_differential,
)
from clinosim.modules.diagnosis.nonspecific_codes import UNRESOLVED_DIAGNOSIS_ICD
from clinosim.modules.diagnosis.organism_code import isolate_refined_code
from clinosim.modules.disease.acuity import (
    EMERGENCY_PRIORITY_DISEASES,
)
from clinosim.modules.disease.authored_steps import authored_step_los_floor
from clinosim.modules.disease.localization import (
    disease_chief_complaint,
    disease_chief_complaint_ja,
    disease_department,
    target_los_config,
)
from clinosim.modules.disease.protocol import DiseaseProtocol, working_diagnosis_code
from clinosim.modules.disease.severity import category_from_score
from clinosim.modules.drug_safety.daily_maximum import limit_to_daily_maximum
from clinosim.modules.encounter.engine import create_inpatient_encounter
from clinosim.modules.encounter.timing import EncounterWindow, place_in_window
from clinosim.modules.observation.iv_intake import reconcile_iv_intake
from clinosim.modules.order.culture_guided_discharge import StayCultures, derived_culture_results, stay_cultures
from clinosim.modules.order.engine import (
    drop_legacy_duplicate_imaging,
    first_line_alternative_groups,
    place_admission_orders,
    place_imaging_orders,
    pre_incision_leads,
)
from clinosim.modules.order.source_control_course import course_days_left_at_discharge
from clinosim.modules.patient.medication_timeline import expire_ended_courses
from clinosim.modules.physiology.discharge_carry import carry_discharge_state
from clinosim.modules.physiology.engine import (
    apply_disease_onset,
    apply_state_delta,
    initialize_state,
)
from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.procedure.engine import (
    build_pci_record,
    generate_bedside_procedures,
    generate_rehab_sessions,
    simulate_surgery,
)
from clinosim.modules.procedure.revascularization import (
    CABG,
    PCI,
    RevascularizationPlan,
    align_pci_vessel,
    cabg_operation,
    plan_revascularization,
    revascularization_types,
)
from clinosim.modules.staff.engine import (
    FALLBACK_PHYSICIAN_ID,
    StaffRoster,
    assign_rehab_therapist,
    assign_staff,
    sample_surgical_team,
)
from clinosim.modules.triage.engine import ed_arrival, ed_bridge_encounter_id, ed_phase_window
from clinosim.simulator._parameters import load_stay_parameters
from clinosim.simulator._stay_thresholds import (
    EMERGENCY_ADMISSION_HOUR_MAX_EXCLUSIVE,
    INPATIENT_WARD_CAPACITY_DEFAULT,
)
from clinosim.simulator.daily_loop import SYMPTOM_AXES, DailyLoopResult, _run_daily_loop
from clinosim.simulator.discharge_gate import discharge_disposition_for, sample_sent_to_facility
from clinosim.simulator.discharge_rx import build_discharge_rx, pending_phase_doses
from clinosim.simulator.encounter_setup import (
    align_echo_procedures_to_imaging,
    attach_orders,
    encounter_diagnosis,
    fit_procedures_in_stay,
    fit_rehab_sessions_in_stay,
)
from clinosim.simulator.implied_chronic import implied_chronic_codes_to_add
from clinosim.simulator.injury_coding import (
    external_cause_code,
    secondary_diagnosis_codes,
    stay_primary_code,
    surgery_for_diagnosis,
)
from clinosim.simulator.inpatient_dialysis import discharge_day_records
from clinosim.simulator.medication_pipeline import (
    _generate_home_medication_orders,
    reconcile_home_and_admission_orders,
    time_pre_incision_doses,
)
from clinosim.simulator.mixed_condition import (
    CO_DISEASE_ID_INFIX,
    CoDiseaseCourse,
    co_disease_course,
    co_disease_orders,
    co_disease_recognition_day,
    is_co_disease_recognised_late,
)
from clinosim.simulator.sepsis_severity import sepsis_severity_code
from clinosim.types.clinical import (
    ClinicalDiagnosis,
    ConditionEvent,
    PhysiologicalState,
)
from clinosim.types.complication_discharge import StayBleedHold
from clinosim.types.config import HealthcareSystemConfig, SimulatorConfig
from clinosim.types.diagnosis import DifferentialDiagnosis
from clinosim.types.encounter import (
    Encounter,
    EncounterStatus,
    MedicationAdministration,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
    VitalSignRecord,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import HomeMedication, PatientProfile
from clinosim.types.procedure import ProcedureRecord, RehabSession

# ============================================================
# Patient simulation
# ============================================================


def sampled_stay_days(los_cfg: dict[str, Any], rng: np.random.Generator) -> int:
    """The stay length drawn from a protocol's ``target_los`` entry: Normal(mean, sd) held within [min, max] and
    rounded to the nearest day (cutting the fraction would make the draws average half a day under the mean)."""
    drawn = rng.normal(los_cfg["mean"], los_cfg["sd"])
    return int(round(max(los_cfg.get("min", 5), min(los_cfg.get("max", 30), drawn))))


def _planned_discharge_datetime(admission_datetime: datetime, actual_los: int, dc_hour: int) -> datetime:
    """Discharge timestamp for a planned (non-death) discharge.

    The discharge date is `admission_date + actual_los`, and the hour is set
    absolutely from `dc_hour` (typically clamped to 09-16 for business-hour
    discharge). The minute is preserved from admission_datetime so patients do
    not all land on the same minute.

    Extracted from `_simulate_patient` (Issue #468) so the invariant can be
    unit-tested. The pre-fix code added `dc_hour` as an offset to
    admission_datetime, which rolled afternoon admissions past midnight and
    silently defeated the clamp.
    """
    return (admission_datetime + timedelta(days=actual_los)).replace(hour=dc_hour, minute=admission_datetime.minute)


def diagnosis_code_for_patient(protocol: Any, patient: Any, code: str) -> str:
    """Refine the protocol's primary code by the patient's chronic history
    (Issue #2132): ``icd_codes.by_chronic_prefix`` maps a chronic-code prefix
    to the code that replaces the primary one, e.g. recurrent depression
    (F33) → F33.2 instead of F32.2. Other codes pass through unchanged."""
    icd = getattr(protocol, "icd_codes", None) or {}
    if code != icd.get("primary"):
        return code
    return code_by_chronic_prefix(icd.get("by_chronic_prefix"), patient) or code


def _derive_final_diagnosis(
    *,
    differential: Any,
    protocol: DiseaseProtocol,
    secondary_protocol: DiseaseProtocol | None,
    secondary_disease_id: str | None,
    patient: PatientProfile,
    config: SimulatorConfig,
    rng: np.random.Generator,
    vitals: list[VitalSignRecord],
    mars: list[MedicationAdministration],
    lab_results: list[OrderResult],
    encounter_id: str = "",
    secondary_recognised_late: bool = False,
) -> tuple[ClinicalDiagnosis, str]:
    """Walk the differential to a final discharge diagnosis + sample
    the mixed-case missed-secondary-dx coin flip.

    A sepsis stay's severity (septic shock / severe sepsis) is taken from the
    stay's ``vitals``, ``mars`` and ``lab_results`` (Issue #3269,
    ``sepsis_severity_code``) and recorded as a secondary diagnosis code; the
    discharge diagnosis stays the systemic infection (Issue #3448).

    Returns ``(clinical_diagnosis, dx_name)``. ``dx_name`` is the
    human-readable diagnosis name (used by downstream narrative /
    discharge-prescription paths); ``clinical_diagnosis`` is the
    structured :class:`ClinicalDiagnosis` for ``CIFPatientRecord``.

    The co-disease of a mixed admission is coded as a secondary diagnosis of
    the encounter (Issue #3392). It is the missed diagnosis of the stay
    (AD-29, ``missed_diagnoses``) when it was recognised late
    (``secondary_recognised_late``: worked up and treated from hospital day
    1-3, ``mixed_condition.co_disease_recognition_day``).

    RNG consumption: one ``rng.random()`` when a secondary protocol is
    attached (the AD-29 draw of the stay's stream, kept so the stream after
    it does not move; the missed outcome follows ``secondary_recognised_late``,
    a SHA of the encounter id, which the loop needed before it ran).
    """
    protocol_diagnostic = protocol.diagnostic if hasattr(protocol, "diagnostic") else {}
    yaml_progression = protocol_diagnostic.get("diagnosis_progression") if protocol_diagnostic else None
    # Issue #947: sex-gate the differential-final picker. Passing patient.sex
    # lets `get_current_diagnosis_code` walk to the next-ranked sex-compatible
    # candidate when the top pick is anatomy-locked to the opposite sex
    # (e.g. `prostatitis`/N41.0 on a UTI female patient). Non-RNG walk.
    # Issue #3258: the discharge diagnosis is the ground-truth disease's own
    # code, never another candidate of the differential.
    disease_id = str(getattr(protocol, "disease_id", "") or "")
    dx_code, dx_name = discharge_diagnosis_code(
        differential,
        disease_id=disease_id,
        primary_code=stay_primary_code(protocol, encounter_id),
        protocol_progression=yaml_progression,
        patient_sex=patient.sex,
    )
    refined = diagnosis_code_for_patient(protocol, patient, dx_code)
    if refined != dx_code:
        from clinosim.codes import lookup

        dx_code, dx_name = refined, lookup("icd-10-cm", refined, "en")
    # Issue #3448: the walked code may refine the admitted condition, never
    # replace it with a less specific or different one.
    protocol_icd = getattr(protocol, "icd_codes", None) or {}
    admitted = stay_primary_code(protocol, encounter_id)
    if (
        dx_code != UNRESOLVED_DIAGNOSIS_ICD
        and not discharge_code_is_admissible(
            dx_code, str(protocol_icd.get("primary") or ""), protocol_icd.get("discharge_refinements")
        )
        and not discharge_code_is_admissible(dx_code, admitted, protocol_icd.get("discharge_refinements"))
    ):
        from clinosim.codes import lookup

        dx_code, dx_name = admitted, lookup("icd-10-cm", admitted, "en")
    # Issue #3269 / #3448: the stay's severity (R65.20 / R65.21) is an
    # additional code sequenced after the systemic infection, never the
    # discharge (principal) diagnosis (ICD-10-CM Official Guidelines FY2026,
    # I.C.1.d.3).
    severity_code = sepsis_severity_code(dx_code, vitals=vitals, mars=mars, lab_results=lab_results)
    severity_secondary = severity_code if severity_code != dx_code and severity_code.startswith("R65.2") else None

    # Diagnosis correctness and missed diagnoses (AD-29)
    missed: list[str] = []
    overcalled: list[str] = []
    secondary_codes = secondary_diagnosis_codes(protocol, encounter_id)
    if severity_secondary and severity_secondary not in secondary_codes:
        secondary_codes.append(severity_secondary)
    if secondary_protocol and secondary_disease_id:
        rng.random()  # the AD-29 draw's place in the stay's stream (see above)
        if secondary_recognised_late:
            missed.append(secondary_disease_id)
        # Issue #3392: the co-disease is a secondary diagnosis of the stay.
        co_code = diagnosis_code_for_patient(
            secondary_protocol, patient, stay_primary_code(secondary_protocol, encounter_id)
        )
        if (
            co_code
            and co_code not in secondary_codes
            and co_code not in (dx_code, (getattr(protocol, "icd_codes", None) or {}).get("primary"))
        ):
            secondary_codes.append(co_code)

    # Issue #547: use the canonical registry (`icd-10-mhlw` on JP per JP Core
    # `jp-condition-diagnosis` required binding). The previous inline `"icd-10"`
    # branch emitted the WHO code system on JP inpatient encounters, whereas
    # ED / OPD paths and the FHIR emitter routed via the registry — CIF-side
    # diagnosis_system was inconsistent across encounter types.
    clinical_diagnosis = encounter_diagnosis(
        diagnosis_code_for_patient(protocol, patient, stay_primary_code(protocol, encounter_id)),
        config.country,
        discharge_code=dx_code,
        external_cause_code=external_cause_code(protocol, encounter_id, config.country),
        secondary_diagnosis_codes=secondary_codes,
        # Issue #551: the engine returns ``UNRESOLVED_DIAGNOSIS_ICD`` (R69) when
        # the differential did not converge. Previous code compared against
        # ``"R05"`` (Cough) — a real ICD-10 code, which made legitimate cough
        # presentations look incorrect and disagreed with the engine's actual
        # sentinel.
        diagnosis_correct=(dx_code != UNRESOLVED_DIAGNOSIS_ICD and not missed),
        missed_diagnoses=missed,
        overcalled_diagnoses=overcalled,
    )
    return clinical_diagnosis, dx_name


"""Minimum-age gate per implied-chronic ICD (p=500 review session 89).

Mirrors ``demographics.yaml:chronic_prevalence`` lower bound so the
implied path matches the random-assignment path's clinical realism
envelope. Example: a 6-year-old with ``bacterial_pneumonia`` would
otherwise pick up J44 (COPD, adult-onset) as a chronic condition.
"""


def _attach_implied_chronic_conditions(
    *,
    disease_id: str,
    patient: PatientProfile,
    admission_datetime: datetime,
) -> None:
    """RM-7d: append newly-diagnosed chronic conditions implied by
    the primary admission disease.

    Mutates ``patient.chronic_conditions`` in place, skipping codes
    already present, sex-locked ICDs on the wrong sex (via
    ``is_sex_locked_for``), and age-restricted ICDs on younger
    patients (via ``implied_chronic_min_age``). The onset date is
    backdated 1-14 years from a ``(patient_id, code)`` SHA hash so
    it precedes the acute admission while drawing from no random stream.

    Extracted from ``_simulate_patient`` per META #1633 P6.
    """
    from clinosim.modules.patient.activator import derive_implied_chronic_onset
    from clinosim.types.patient import ChronicCondition

    existing_codes = {
        (c.code.split(".")[0] if hasattr(c, "code") else str(c).split(".")[0])
        for c in (getattr(patient, "chronic_conditions", []) or [])
    }
    patient_age = int(getattr(patient, "age", 0) or 0)
    adm_date = getattr(admission_datetime, "date", lambda: admission_datetime)()
    dob = getattr(patient, "date_of_birth", None)
    added: list[ChronicCondition] = []
    for code in implied_chronic_codes_to_add(
        disease_id,
        patient_id=patient.patient_id,
        sex=str(getattr(patient, "sex", "") or ""),
        age=patient_age,
        have_bases=existing_codes,
    ):
        # Issue #1339: backdate the implied-chronic onset from
        # (patient_id, code) hash so it precedes the acute admission
        # by 1-14 years, matching the population-time sampling window.
        # Deterministic per patient×code (a hash, no random
        # stream) — see `derive_implied_chronic_onset`.
        # Issue #3037: a condition the person already has an onset for (an
        # earlier stay implied it) keeps that onset.
        backdated = patient.chronic_onset.setdefault(
            code, derive_implied_chronic_onset(patient.patient_id, code, adm_date, dob)
        )
        condition = ChronicCondition(
            code=code,
            onset_date=backdated,
        )
        patient.chronic_conditions.append(condition)
        added.append(condition)
    if added:
        _state_implied_chronic_stages(patient, added, admission_datetime.year)
        # Issue #5347: a kidney disease the stay states has the kidney function of its stage.
        from clinosim.modules.longitudinal.ckd_stage_reserve import profile_for_ckd_stage

        patient.physiological_profile = profile_for_ckd_stage(patient)


def _state_implied_chronic_stages(patient: PatientProfile, added: list[Any], year: int) -> None:
    """Issue #4669: a chronic code the stay adds to the problem list states the
    stage the longitudinal ladder holds for it from the year it is first on the
    list. The ladder is seeded here when no snapshot holds the code yet
    (``seed_missing_stages``, a per-person draw that moves no stream), and the
    person record reads the same snapshot when the stay is persisted."""
    from clinosim.modules.longitudinal import seed_missing_stages
    from clinosim.modules.patient.activator import chronic_stage_at_year

    history = patient.longitudinal_history
    if not history:
        return
    seed_missing_stages(
        history,
        person_id=patient.patient_id,
        sex=str(getattr(patient, "sex", "") or ""),
        date_of_birth=getattr(patient, "date_of_birth", None),
        age=int(getattr(patient, "age", 0) or 0),
        codes=[c.code for c in patient.chronic_conditions],
        year=year,
        country=patient.address.country,
    )
    for condition in added:
        if not condition.stage:
            condition.stage = chronic_stage_at_year(patient, condition.code.split(".")[0], year)


def _stay_cultures(
    disease_id: str,
    orders: list[Order],
    encounter_id: str,
    admission_datetime: datetime,
    config: SimulatorConfig,
    discharge_datetime: datetime,
) -> StayCultures:
    """What the discharge prescription reads of the stay's cultures: the results ``_derive_microbiology``
    records (each draw has its own seed), without recording anything."""
    results = derived_culture_results(disease_id, orders, encounter_id, admission_datetime, config.random_seed)
    return stay_cultures(results, orders, discharge_datetime)


def _derive_microbiology(
    *,
    disease_id: str,
    admission_datetime: datetime,
    encounter: Any,
    config: SimulatorConfig,
    orders: list[Order],
    death_time: datetime | None,
) -> list:
    """The encounter's culture results, one per culture draw (Issue #2640).

    Every culture order of the stay (protocol workup, repeat or escalation)
    is a draw and gets a result. A culture the disease's admission workup
    calls for (``microbiology.yaml`` ``cultures``) that no protocol order
    placed near admission is ordered at admission (appended to ``orders``).
    Seeded off the config master seed per draw, so the main simulation RNG
    stream is not consumed (AD-16). A stay that ends in death at
    ``death_time`` has no culture reported after it (Issue #4420).
    """
    from clinosim.locale.i18n import t
    from clinosim.locale.loader import order_test_display
    from clinosim.modules.observation.microbiology import (
        culture_results,
        stay_culture_draws,
        workup_culture_order,
    )

    enc_id = encounter.encounter_id
    draws, unordered = stay_culture_draws(disease_id, orders, enc_id, admission_datetime, config.random_seed)
    for spec in unordered:
        name = workup_culture_order(spec)
        orders.append(
            Order(
                order_id=f"ORD-{enc_id}-ADM-MB-{spec}",
                encounter_id=enc_id,
                patient_id=encounter.patient_id,
                order_type=OrderType.LAB,
                display_name=name,
                urgency="stat",
                clinical_intent=t("encounter_intent.admission_workup", "en", test=name),
                clinical_intent_ja=t("encounter_intent.admission_workup", "ja", test=order_test_display(name, "ja")),
                ordered_datetime=admission_datetime,
                ordered_by=encounter.attending_physician_id,
                status=OrderStatus.PLACED,
            )
        )
    microbiology = culture_results(disease_id, list(draws), enc_id, config.random_seed)
    if death_time is not None:
        from clinosim.modules.clinical_course.terminal_course import drop_cultures_after_death

        drop_cultures_after_death(orders, microbiology, death_time)
    return microbiology


def _admission_route_fields(protocol: Any, disease_id: str) -> tuple[AdmitSource, ActPriority]:
    """Admit source and priority for an inpatient stay of ``disease_id``.

    Elective (scheduled) admissions come from the outpatient clinic with
    priority EL; everything else is admitted through the ED (EM for
    emergency-priority diseases, UR otherwise).
    """
    if getattr(protocol, "admission_route", "emergency") == "elective":
        return AdmitSource.OUTP, ActPriority.EL
    return AdmitSource.EMD, ActPriority.EM if disease_id in EMERGENCY_PRIORITY_DISEASES else ActPriority.UR


def _finalize_discharge(
    *,
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    attending_id: str,
    admission_datetime: datetime,
    encounter: Any,
    country_key: str,
    state: Any,
    all_orders: list,
    death_occurred: bool,
    rng: np.random.Generator,
    final_state: Any = None,
    symptom_floor: dict[str, float] | None = None,
    on_vasoactive_support: bool = False,
    aki_at_discharge: bool = False,
    findings_unresolved_at_discharge: bool = False,
    lactate_high_at_discharge: bool = False,
    hypoperfusion_in_record_at_discharge: bool = True,
    discharge_barthel: int | None = None,
    discharge_datetime: datetime | None = None,
    lab_results: list[OrderResult] | None = None,
    administrations: list[MedicationAdministration] | None = None,
    bleed_hold: StayBleedHold | None = None,
    culture: StayCultures = StayCultures(),
) -> Any:
    """Build the discharge prescription + populate discharge-related
    ``encounter`` fields (physicians, admit source, disposition,
    priority) and enrich medication orders with the parsed
    dose/frequency/route surface.

    Returns the ``discharge_rx`` ``PrescriptionRecord`` (or ``None``
    when the patient died in hospital — death cases do not emit a
    discharge Rx).

    Side-effects: mutates every ``MEDICATION`` order in
    ``all_orders`` (dose / frequency / route enrichment +
    ``encounter_id`` back-fill) and the ``encounter`` resource
    (discharging_physician_id, admitting_physician_id, admit_source,
    admit_source_encounter_id, discharge_disposition, priority).

    The discharge prescription and the facility draw come from ``rng`` (the stay's stream).

    Extracted from ``_simulate_patient`` per META #1633 P6
    (``docs/history/plans-archive/p6-god-function-split-plan.md``).
    """
    final_renal = state.renal_function if state else 1.0
    from clinosim.modules.drug_safety import active_medications
    from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext

    discharge_rx = (
        build_discharge_rx(
            patient,
            disease_id,
            protocol,
            attending_id,
            admission_datetime,
            rng,
            encounter_id=encounter.encounter_id,
            country_key=country_key,
            final_renal_function=final_renal,
            aki_active=aki_at_discharge,
            lactate_high=lactate_high_at_discharge,
            discharge_datetime=discharge_datetime,
            culture=culture,
            # Issue #2992: a discharge hold names only a drug the patient took.
            ordered_drugs=[o.display_name for o in all_orders if o.order_type == OrderType.MEDICATION],
            severity=str(getattr(encounter, "severity", "") or ""),
            # Issues #3864, #3896, #4201: what the stay's complications decide (a continued anticoagulant,
            # antibiotics ruled out by a C. difficile stop, the home anticoagulants a bleed held).
            complication_effects=complication_discharge_effects(
                all_orders,
                patient,
                country_key,
                discharge_datetime=discharge_datetime,
                weight_kg=float(encounter_weight_kg(patient, encounter.encounter_id, admission_datetime, country_key)),
                active_drugs=active_medications(
                    patient, [o.display_name for o in all_orders if o.order_type == OrderType.MEDICATION]
                ),
                # Issue #4457: the stay's intracranial-bleed hold, also when it held no order.
                bleed_hold=bleed_hold,
            ),
            # Issue #4176: the stay's results, for the creatinine clearance at discharge.
            renal=RenalDoseContext(lab_results, country_key) if lab_results is not None else None,
            # Issues #4113, #4764: an oral course's days left, and a phase still to start.
            pending_phases=pending_phase_doses(all_orders, discharge_datetime),
            course_days_left=course_days_left_at_discharge(
                all_orders, administrations or (), protocol.drugs, country_key, encounter
            ),
        )
        if not death_occurred
        else None
    )

    # Enrich medication orders with parsed dose/frequency/route
    from clinosim.modules.order.engine import enrich_medication_order

    for o in all_orders:
        if o.order_type == OrderType.MEDICATION:
            enrich_medication_order(o)
    attach_orders(all_orders, encounter)

    # Set encounter discharge fields
    encounter.discharging_physician_id = attending_id
    encounter.admitting_physician_id = attending_id
    route_source, route_priority = _admission_route_fields(protocol, disease_id)
    if not encounter.admit_source:
        encounter.admit_source = route_source
    # CY7-05 (structural fix, 2026-07-11): populate `admit_source_encounter_id`
    # on the inpatient encounter so the FHIR adapter can emit a synthetic ED
    # Encounter with Encounter.partOf → IMP. Only sets the ID (a deterministic
    # derived string); the actual ED Encounter FHIR resource is synthesized at
    # emit time in _bb_encounters. Keeping this CIF-side change ID-only avoids
    # the record.encounters[0] contract breakage (many downstream sites assume
    # singleton) and avoids extra doc stubs for the synthesized ED.
    if encounter.admit_source == AdmitSource.EMD and not encounter.admit_source_encounter_id:
        encounter.admit_source_encounter_id = ed_bridge_encounter_id(encounter.encounter_id)
    if encounter.last_known_well_datetime is None:
        # Issue #3558: an acute stroke admission records when the patient was last known well (arrival minus the
        # onset-to-arrival interval; the ED phase of a via-ED admission precedes the admission by the ED stay).
        from clinosim.simulator.stroke_onset import last_known_well_datetime

        arrival = ed_arrival(admission_datetime) if encounter.admit_source == AdmitSource.EMD else admission_datetime
        onset = last_known_well_datetime(encounter.encounter_id, disease_id, arrival, country_key)
        encounter.last_known_well_datetime = onset
    if not encounter.discharge_disposition:
        # EXP on death (#299), SNF when still unsafe for home at the end of
        # the stay (Issue #2084), otherwise HOME.
        encounter.discharge_disposition = discharge_disposition_for(
            final_state if final_state is not None else state,
            symptom_floor,
            death_occurred,
            on_vasoactive_support=on_vasoactive_support,
            findings_unresolved=findings_unresolved_at_discharge,
            hypoperfusion_in_record=hypoperfusion_in_record_at_discharge,
        )
        # Issue #4585: a live discharge the state allows home may still go on to
        # a nursing facility, from the record (age, discharge Barthel, marital
        # status), at the country's share.
        if encounter.discharge_disposition == DischargeDisposition.HOME and sample_sent_to_facility(
            rng, patient.age, discharge_barthel, patient.marital_status, country_key
        ):
            encounter.discharge_disposition = DischargeDisposition.SNF
            encounter.discharge_facility_by_record = True
            count("discharge.facility.by_record")
    if not encounter.priority:
        encounter.priority = route_priority

    return discharge_rx


def _run_post_encounter_stage(
    *,
    record: CIFPatientRecord,
    config: SimulatorConfig,
    roster: StaffRoster,
    disease_id: str,
    encounter: Any,
    state_history: list,
    admission_datetime: datetime,
) -> None:
    """POST_ENCOUNTER stage (AD-55 encounter-bound Modules) — runs
    after the daily loop produces the full clinical course.

    Mutates ``record`` in place:
      - modules/device places CVC / catheter / ventilator based on
        ``record.icu_transferred`` + per-day state.
      - modules/hai samples CLABSI / CAUTI / VAP onsets from device
        line-days (CDC NHSN baseline), appends MicrobiologyResult
        for culture, and writes ``list[HAIEvent]`` under
        ``extensions["hai"]``.
      - modules/imaging derives ``ImagingStudyRecord`` (FHIR) from
        ``Order(IMAGING)`` and writes ``list[ImagingStudyRecord]``
        under ``extensions["imaging"]``.

    Per-patient sub-seed via ``ENRICHER_SEED_OFFSETS`` so the main
    RNG is untouched (AD-16).

    Extracted from ``_simulate_patient`` as part of META #1633 P6
    (first-pass split; the admit / tick / discharge phases per
    ``docs/history/plans-archive/p6-god-function-split-plan.md`` remain as
    follow-up work).
    """
    from clinosim.simulator.enrichers import POST_ENCOUNTER, run_stage
    from clinosim.types.enricher import EnricherContext

    # Store disease_id in extensions for enrichers that need it (e.g. imaging
    # enricher for impression template selection). Modules read via:
    #   disease_id = (record.extensions or {}).get("_disease_id", "")
    # Transient IPC key for inpatient simulator → enricher communication; cleaned up at
    # end of enricher run (e.g. imaging_enricher); NOT included in FHIR output (AD-30).
    if not record.extensions:
        record.extensions = {}
    record.extensions["_disease_id"] = disease_id

    count("enricher.context.post_encounter.inpatient")
    run_stage(
        POST_ENCOUNTER,
        EnricherContext(
            config=config,
            master_seed=config.random_seed,
            records=[record],
            roster=roster,  # nursing_enricher (order=94) samples primary_nurse_id from roster
        ),
    )

    # Cleanup transient IPC key _disease_id (I-6 fix, 2026-06-30). Moved here
    # from imaging_enricher so cleanup is exception-safe (fires even if enricher
    # raises mid-loop) and future POST_ENCOUNTER enrichers at order > 90 can
    # still read _disease_id during run_stage. Underscore prefix signals transient
    # IPC key; must NOT leak into FHIR output (AD-30).
    if record.extensions:
        record.extensions.pop("_disease_id", None)

    # Phase 3a (2026-06-25): apply HAI WBC + CRP forward-delta lift to
    # existing lab_results for any encounter day on/after each HAI
    # event's onset_date. Uses the per-day state_history to compute the
    # delta from derive_lab_values' hai_inflammation_lift kwarg so the
    # original noise + circadian on the observation values is preserved.
    from clinosim.modules.hai.lab_lift import apply_hai_lab_lift

    apply_hai_lab_lift(
        record=record,
        encounter=encounter,
        state_history=state_history,
        admission_datetime=admission_datetime,
        country=config.country,
    )


@dataclass(frozen=True)
class _Admission:
    """What the admission phase of a stay (``_admit``) hands to the daily loop
    and to the record assembly after it (Issue #4204).

    Frozen: the phase's values are not reassigned afterwards. The mutable
    objects it holds (the physiological state, the encounter, the order and
    procedure lists) are the same objects the loop and the record assembly
    keep working on.
    """

    severity: str
    archetype: str
    state: PhysiologicalState
    symptom_floor: dict[str, float]
    secondary_disease_id: str | None
    admission_datetime: datetime
    encounter: Encounter
    department: str
    attending_id: str
    country_key: str
    los_cfg: dict
    target_los: int
    ed_period: tuple[datetime, datetime] | None
    admission_orders: list[Order]
    imaging_seq_counter: dict[str, int]
    co_course: CoDiseaseCourse | None
    home_medications_at_admission: list[HomeMedication]
    chronic_monitoring: list[dict]
    procedures: list[ProcedureRecord]
    rehab_sessions: list[RehabSession]
    surgery_pain: tuple[int, float] | None
    differential: DifferentialDiagnosis
    operation_impacts: tuple | None = None  # Issue #4699: (hospital day, state impacts) of a bypass operation
    stay_floor: int | None = None  # Issue #4699: hospital-day offset the stay must outlast


def _admission_state(
    patient: PatientProfile,
    event: LifeEvent,
    protocol: DiseaseProtocol,
    rng: np.random.Generator,
    *,
    forced_severity: str | None,
    forced_archetype: str | None,
    secondary_protocol: DiseaseProtocol | None,
    country: str,
) -> tuple[str, str, PhysiologicalState, dict[str, float], str | None]:
    """Admission step 1 (Issue #4204): severity, archetype and the physiological state at onset."""

    # Issue #4677: the history that precedes the window, before the archetype modifiers read it.
    seed_prior_history(patient, protocol.disease_id, rng, country)

    # Severity & archetype (may be forced)
    if forced_severity:
        severity = forced_severity
    else:
        # Canonical category<->score boundary (FP-SEV-MODEL). minimum_severity is
        # already applied at sampling time (disease.severity.sample_severity), so no
        # local re-clamp is needed — the sampled score already respects the minimum.
        severity = category_from_score(event.severity)

    if forced_archetype:
        archetype = forced_archetype
    else:
        archetype = sample_archetype(
            severity,
            patient.physiological_profile,
            rng,
            protocol_archetypes=protocol.course_archetypes or None,
            protocol_modifiers=protocol.archetype_modifiers or None,
            patient=patient,
            modifier_prevalence=archetype_modifier_prevalence(protocol.disease_id, country),
            admission_date=event.event_date,
        )

    # Initialize physiological state
    state = initialize_state(patient.physiological_profile, patient.chronic_conditions, patient.patient_id)
    # Chronic symptom baselines (e.g. COPD hypoxemia, osteoarthritis pain) that
    # in-hospital recovery must not erase (Issue #2061).
    symptom_floor = {axis: getattr(state, axis) for axis in SYMPTOM_AXES if getattr(state, axis)}

    # Issue #4544: an admission after an earlier discharge (a readmission or
    # any later stay) starts from the chronic baseline plus the decayed acute
    # offsets the patient left that stay with (replaces the fixed readmission
    # inflammation floor and renal ceiling).
    carry_discharge_state(state, patient, event.event_date)

    state = apply_disease_onset(state, severity, protocol.initial_state_impact, acid_base_type=protocol.acid_base_type)

    # Scenario-implied chronic glycemic control (e.g. DKA/HHS imply long-standing poor
    # control). Overrides the patient's sampled glycemic_control so HbA1c is coherently high
    # even for new-onset diabetes. Persists through the stay (not an acute axis). AD-57.
    if protocol.chronic_glycemic_control is not None:
        state.glycemic_control = protocol.chronic_glycemic_control

    # Mixed condition: superimpose secondary disease's state impact
    secondary_disease_id = None
    if secondary_protocol:
        secondary_disease_id = secondary_protocol.disease_id
        # Secondary disease typically presents at moderate severity
        state = apply_disease_onset(
            state,
            CO_DISEASE_SEVERITY,
            secondary_protocol.initial_state_impact,
            acid_base_type=secondary_protocol.acid_base_type,
        )

    return severity, archetype, state, symptom_floor, secondary_disease_id


def _admission_encounter(
    patient: PatientProfile,
    event: LifeEvent,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    severity: str,
    archetype: str,
    state: PhysiologicalState,
    readmission_number: int,
    hospital_ops: dict | None,
) -> tuple[datetime, Encounter, str, str, str, dict, int]:
    """Admission step 2 (Issue #4204): the encounter, its department, staff, ward and bed, and the LOS."""

    stay_values = load_stay_parameters()
    # Create encounter — realistic admission time pattern
    if protocol.encounter_type == "surgical":
        # Elective surgery: morning admission
        adm_hour = int(
            rng.choice(stay_values.elective_surgery_admission.hours, p=stay_values.elective_surgery_admission.weights)
        )
    elif event.severity > stay_values.emergency_admission_severity_above:
        # Emergency: any hour, peak in evening (ED presentation)
        adm_hour = int(rng.choice(EMERGENCY_ADMISSION_HOUR_MAX_EXCLUSIVE))
    else:
        # Urgent: daytime bias
        adm_hour = int(rng.normal(stay_values.urgent_admission_hour.mean, stay_values.urgent_admission_hour.sd))
        adm_hour = max(stay_values.urgent_admission_hour.min, min(stay_values.urgent_admission_hour.max, adm_hour))
    adm_minute = int(rng.integers(0, 60))
    admission_datetime = datetime(
        event.event_date.year, event.event_date.month, event.event_date.day, adm_hour, adm_minute
    )
    state.state_datetime = admission_datetime
    chief_complaint = disease_chief_complaint(protocol, country=config.country)
    encounter = create_inpatient_encounter(
        patient.patient_id,
        admission_datetime,
        chief_complaint=chief_complaint,
        visit_number=readmission_number + 1,
    )
    # Issue #360 G1 (iris4h-ai 2026-07-22): stash JP chief complaint alongside
    # so JP FHIR emitter has a Japanese fallback for Encounter.reasonCode.text
    # when ICD-10 code_lookup can't resolve a Japanese display.
    encounter.chief_complaint_ja = disease_chief_complaint_ja(protocol)
    # β-JP-1 chain 1a (spec §2a): persist the selected severity + archetype on
    # the Encounter so Stage 2 narrative generation reads them from structural
    # CIF (they were previously in scope here but never written → every
    # narrative rendered severity-/archetype-agnostic).
    encounter.severity = severity
    encounter.clinical_course_archetype = archetype

    # Department resolution: granular YAML specialty → hospital's available department
    from clinosim.simulator.hospital_ops import resolve_department, sample_ward

    granular_dept = disease_department(protocol)
    department = resolve_department(granular_dept, hospital_ops)
    encounter.department_id = department
    staff = assign_staff("admission", department, roster, rng)
    attending_id = staff.get("attending_physician", FALLBACK_PHYSICIAN_ID)
    encounter.attending_physician_id = attending_id

    # Ward assignment from hospital config
    encounter.ward_id = sample_ward(department, hospital_ops, rng)
    # Bed number from hospital ward_capacity (valid range for this ward)
    ward_cap = (hospital_ops or {}).get("ward_capacity", {}).get(encounter.ward_id, INPATIENT_WARD_CAPACITY_DEFAULT)
    bed_idx = int(rng.integers(1, ward_cap + 1))
    encounter.bed_number = f"{encounter.ward_id}-{bed_idx:02d}"

    # `country_key` is still needed downstream for drug-block lookups etc.
    country_key = country_slot(config.country, scheme="legacy_japan")
    # LOS (country-specific) — canonical resolver, Issue #550.
    # `target_los_config` returns None when the protocol has no entry for
    # (country, severity); fall back to the historical wide-Normal default
    # for the sampler.
    los_cfg = target_los_config(protocol, config.country, severity) or {
        "mean": 14,
        "sd": 4,
        "min": 5,
        "max": 30,
    }
    target_los = sampled_stay_days(los_cfg, rng)
    # The stay reaches the day of the archetype's last authored step (Issue #4551).
    step_floor = authored_step_los_floor(protocol, archetype)
    if step_floor is not None:
        target_los = max(target_los, step_floor)

    return admission_datetime, encounter, department, attending_id, country_key, los_cfg, target_los


def _admission_orders(
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    rng: np.random.Generator,
    *,
    secondary_protocol: DiseaseProtocol | None,
    severity: str,
    admission_datetime: datetime,
    encounter: Encounter,
    attending_id: str,
    country_key: str,
    reused_tests: frozenset[str] = frozenset(),
) -> tuple[
    tuple[datetime, datetime] | None,
    list[Order],
    dict[str, int],
    CoDiseaseCourse | None,
    tuple[tuple[str, ...], ...],
]:
    """Admission step 3 (Issue #4204): admission orders and imaging, and the co-disease orders."""

    # Admission orders
    from clinosim.modules.order.pediatric_dose import child_dosing

    _child = child_dosing(patient, encounter.encounter_id, admission_datetime, country_key)
    count("order.child_dosing.inpatient", when=_child is not None)
    # Issue #3434: a patient admitted through the ED has the work-up ordered
    # in the ED, [ED arrival, admission] (``ed_phase_window``).
    ed_period = (
        ed_phase_window(admission_datetime)
        if _admission_route_fields(protocol, disease_id)[0] == AdmitSource.EMD
        else None
    )
    count("admission.via_ed", when=ed_period is not None)
    admission_orders = place_admission_orders(
        protocol.model_dump(),
        patient.patient_id,
        encounter.encounter_id,
        admission_datetime,
        country=country_key,
        rng=rng,
        ordered_by=attending_id,
        # Issue #1306: thread patient age so the pediatric DVT-prophylaxis
        # gate applies to the disease-YAML supportive-orders fallback path
        # (mirrors the enricher-side gate that already covers the
        # prophylaxis-engine emit).
        patient_age=int(getattr(patient, "age", 0) or 0),
        # Issue #2611: weight-based fluid boluses (30 mL/kg) — for a minor per
        # kg of the weight charted at admission (Issue #3004).
        patient_weight_kg=_child.weight_kg if _child else float(getattr(patient, "weight_kg", 0) or 0) or None,
        ed_period=ed_period,
        # Issue #4048: a drug stepped down on the course clock.
        course_time_scale=course_time_scale(disease_id, severity),
        reused_tests=reused_tests,
    )

    # Imaging orders from disease YAML imaging_orders[] (Tier 1 #2 PR1).
    # Counter is threaded across admission (day=0) + daily loop (day>=1) to
    # guarantee unique order_ids within the encounter.
    imaging_seq_counter: dict[str, int] = {"I": 0}
    adm_imaging = place_imaging_orders(
        protocol,
        encounter.encounter_id,
        patient.patient_id,
        admission_datetime,
        day_index=0,
        severity=severity,
        rng=rng,
        sequence_counter=imaging_seq_counter,
        ed_period=ed_period,
    )
    # Issue #3394: the structured study replaces the legacy order of the same
    # body part (placed above).
    admission_orders = drop_legacy_duplicate_imaging(admission_orders, adm_imaging)
    admission_orders.extend(adm_imaging)
    # Issue #3957: a negative placement draw does not date a work-up order
    # before the stay (or, through the ED, before the ED arrival).
    work_up_window = EncounterWindow(ed_period[0] if ed_period else admission_datetime)
    for _o in admission_orders:
        _o.ordered_datetime = place_in_window(_o.ordered_datetime, work_up_window)

    # Issue #3392: the co-disease of a mixed admission is worked up and
    # treated by its own protocol's admission orders, from the admission or,
    # when it is recognised late, from hospital day 1-3. Placed with the stay's RNG.
    co_course = None
    co_alternative_groups: tuple[tuple[str, ...], ...] = ()
    if secondary_protocol is not None:
        co_day = co_disease_recognition_day(encounter.encounter_id)
        co_orders = co_disease_orders(
            secondary_protocol,
            admission_orders,
            patient_id=patient.patient_id,
            encounter_id=encounter.encounter_id,
            admission_datetime=admission_datetime,
            treat_day=co_day,
            country_key=country_key,
            ordered_by=attending_id,
            patient_age=int(getattr(patient, "age", 0) or 0),
            patient_weight_kg=_child.weight_kg if _child else float(getattr(patient, "weight_kg", 0) or 0) or None,
            imaging_seq=imaging_seq_counter,
            rng=rng,
        )
        co_course = co_disease_course(secondary_protocol, co_day, co_orders if co_day > 0 else [])
        if co_day == 0:
            admission_orders.extend(co_orders)
            co_alternative_groups = first_line_alternative_groups(
                secondary_protocol, encounter.encounter_id, country_key, id_infix=CO_DISEASE_ID_INFIX
            )

    return ed_period, admission_orders, imaging_seq_counter, co_course, co_alternative_groups


def _admission_home_medications(
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    rng: np.random.Generator,
    *,
    state: PhysiologicalState,
    admission_datetime: datetime,
    encounter: Encounter,
    attending_id: str,
    country_key: str,
    admission_orders: list[Order],
    co_alternative_groups: tuple[tuple[str, ...], ...],
) -> tuple[list[Order], list[HomeMedication], list[dict]]:
    """Admission step 4 (Issue #4204): home medications, the admission drug-safety gate and the
    reconciliation of home and admission orders."""

    # Home medication orders (chronic condition continuation)
    # Issue #2995: the home medications at admission, kept on the record for
    # the admission H&P (later encounters replace patient.current_medications).
    expire_ended_courses(patient, admission_datetime)
    home_medications_at_admission = list(patient.current_medications)
    home_med_orders, chronic_monitoring = _generate_home_medication_orders(
        patient,
        encounter.encounter_id,
        admission_datetime,
        attending_id,
        rng,
        state=state,
        disease_id=disease_id,
        protocol=protocol,
        country_key=country_key,
    )
    admission_orders.extend(home_med_orders)

    # Issue #1066: run admission_orders through the drug_safety CPOE-style
    # gate. Contraindicated / major DDI candidates are dropped (with
    # alternative substituted where the disease YAML alternative_* block
    # or modules/drug_safety/reference_data/drug_substitution.yaml supplies one). Moderate DDI
    # candidates are kept with a caution note attached. Home meds and
    # already-accepted acute drugs form the active-med set. See
    # docs/superpowers/specs/2026-09-03-drug-safety-module-design.md.
    from clinosim.simulator.medication_pipeline import (
        apply_drug_safety_gate_to_admission_orders,
    )

    admission_orders = apply_drug_safety_gate_to_admission_orders(
        admission_orders,
        patient,
        encounter.encounter_id,
        admission_datetime,
        attending_id,
        protocol=protocol,
        country=country_key,
        # Issue #3274: first-line alternatives give one agent.
        alternative_groups=(
            *first_line_alternative_groups(protocol, encounter.encounter_id, country_key),
            *co_alternative_groups,
        ),
    )
    # Issue #4041: a home medication the admission orders already give is not
    # ordered beside them (one running order per drug and route).
    admission_orders = reconcile_home_and_admission_orders(
        admission_orders,
        {o.order_id for o in home_med_orders},
        country_key,
        patient=patient,
        admission_datetime=admission_datetime,
    )

    return admission_orders, home_medications_at_admission, chronic_monitoring


def _admission_revascularization(
    patient: PatientProfile,
    disease_id: str,
    archetype: str,
    encounter: Encounter,
    config: SimulatorConfig,
    protocol: DiseaseProtocol,
) -> RevascularizationPlan | None:
    """The stent / bypass / drug-only choice of an acute myocardial infarction stay (Issue #4699)."""
    day_steps = ((protocol.course_archetypes or {}).get(archetype) or {}).get("order_modifications") or {}
    repeat = any(
        "angiograph" in str(name).lower() for step in day_steps.values() for name in step.get("add_imaging", [])
    )
    return plan_revascularization(
        disease_id,
        encounter_id=encounter.encounter_id,
        sex=patient.sex,
        age=patient.age,
        chronic_codes=[c.code for c in patient.chronic_conditions],
        country=config.country,
        needs_angiography=repeat,
    )


def _revascularization_procedures(
    plan: RevascularizationPlan,
    patient: PatientProfile,
    disease_id: str,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    admission_datetime: datetime,
    encounter: Encounter,
    department: str,
    attending_id: str,
    target_los: int,
    hospital_ops: dict | None,
    bedside_count: int,
) -> tuple[list[ProcedureRecord], list[RehabSession], tuple[int, float] | None, tuple | None, int | None]:
    """The stent or bypass procedure of the plan, with the rehabilitation and state impacts of a bypass.

    Returns ``(procedures, rehab_sessions, surgery_pain, operation_impacts, stay_floor)``: the impacts of a
    bypass apply on its operation day (not before), and ``stay_floor`` is the hospital-day offset the stay
    must outlast so the procedure and what follows it happen in it."""
    if plan.strategy == PCI:
        record = build_pci_record(
            patient.patient_id,
            encounter.encounter_id,
            admission_datetime + timedelta(hours=plan.pci_delay_hours),
            config.country,
            bedside_count,
            performer_id=encounter.attending_physician_id,
            disease_id=disease_id,
            rng=rng,
        )
        day = (record.start_datetime.date() - admission_datetime.date()).days
        return [record], [], None, None, day + 1
    if plan.strategy != CABG:
        return [], [], None, None, None
    operation = cabg_operation(config.country)
    surgeon_id, anes_id = sample_surgical_team(roster, department, rng)
    record, impacts = simulate_surgery(
        patient,
        disease_id,
        encounter.encounter_id,
        admission_datetime,
        SimpleNamespace(procedure=operation),
        rng,
        config.country,
        surgeon_id=surgeon_id or attending_id,
        anesthesiologist_id=anes_id or attending_id,
        operating_rooms=int((hospital_ops or {}).get("resource_capacity", {}).get("operating_rooms", 2)),
    )
    day = (record.start_datetime.date() - admission_datetime.date()).days
    sessions = generate_rehab_sessions(
        patient.patient_id,
        encounter.encounter_id,
        record.start_datetime,
        max(target_los, day + plan.postoperative_days),
        rng,
        config.country,
        therapist_id=assign_rehab_therapist(roster, "PT", encounter.encounter_id),
    )
    pain = (day, float(operation["postoperative_pain_level"]))
    return [record], sessions, pain, (day, impacts), day + plan.postoperative_days


def _admission_procedures(
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    state: PhysiologicalState,
    severity: str,
    admission_datetime: datetime,
    encounter: Encounter,
    department: str,
    attending_id: str,
    target_los: int,
    hospital_ops: dict | None,
    revascularization: RevascularizationPlan | None = None,
) -> tuple[
    list[ProcedureRecord],
    list[RehabSession],
    tuple[int, float] | None,
    DifferentialDiagnosis,
    tuple | None,
    int | None,
]:
    """Admission step 5 (Issue #4204): surgery, bedside procedures, the differential and the implied
    chronic conditions."""

    # Tracking
    procedures, rehab_sessions = [], []

    # Surgery (protocol-driven: requires_surgery flag in YAML)
    surgery_pain: tuple[int, float] | None = None  # Issue #2080: (operative day, pain level)
    # Issue #3258: the operation follows the stay's injury diagnosis.
    operate, surgery_overrides = surgery_for_diagnosis(
        protocol, stay_primary_code(protocol, encounter.encounter_id), severity
    )
    if operate:
        # Surgeon from the owning surgical department, anesthesiologist from
        # anesthesiology (Issue #2068)
        surgeon_id, anes_id = sample_surgical_team(roster, department, rng)
        surgeon_id = surgeon_id or attending_id
        anes_id = anes_id or attending_id
        operating_rooms = int((hospital_ops or {}).get("resource_capacity", {}).get("operating_rooms", 2))
        proc, impacts = simulate_surgery(
            patient,
            disease_id,
            encounter.encounter_id,
            admission_datetime,
            protocol,
            rng,
            config.country,
            surgeon_id=surgeon_id,
            anesthesiologist_id=anes_id,
            operating_rooms=operating_rooms,
            overrides=surgery_overrides,
        )
        procedures.append(proc)
        for var, delta in impacts.items():
            apply_state_delta(state, var, delta)
        _postop_pain = (protocol.procedure or {}).get("postoperative_pain_level")
        if _postop_pain is not None:
            surgery_pain = ((proc.start_datetime.date() - admission_datetime.date()).days, float(_postop_pain))
        rehab_sessions = generate_rehab_sessions(
            patient.patient_id,
            encounter.encounter_id,
            proc.start_datetime,
            target_los,
            rng,
            config.country,
            therapist_id=assign_rehab_therapist(roster, "PT", encounter.encounter_id),
        )

    # Bedside / routine procedures (disease-driven rules)
    bedside = generate_bedside_procedures(
        patient.patient_id,
        encounter.encounter_id,
        disease_id,
        admission_datetime,
        severity,
        rng,
        config.country,
        performer_id=encounter.attending_physician_id,
    )
    procedures.extend(bedside)

    operation_impacts, stay_floor = None, None
    if revascularization is not None:
        done, sessions, pain, operation_impacts, stay_floor = _revascularization_procedures(
            revascularization,
            patient,
            disease_id,
            roster,
            config,
            rng,
            admission_datetime=admission_datetime,
            encounter=encounter,
            department=department,
            attending_id=attending_id,
            target_los=target_los,
            hospital_ops=hospital_ops,
            bedside_count=len(bedside),
        )
        # The operation comes first in the list: ``_operation_end`` reads the first procedure.
        procedures = [*done, *procedures] if pain else [*procedures, *done]
        rehab_sessions.extend(sessions)
        surgery_pain = pain or surgery_pain

    # Differential diagnosis
    protocol_diagnostic = protocol.diagnostic if hasattr(protocol, "diagnostic") else {}
    differential = initialize_differential(disease_id, patient.age, protocol_diagnostic=protocol_diagnostic)

    # Issue #3277: the chronic conditions the disease implies (atrial
    # fibrillation for a share of stroke patients) are on the patient's list
    # before the stay's orders, so the antithrombotic plan, the discharge
    # prescription, the problem list and the narratives read one list.
    _attach_implied_chronic_conditions(
        disease_id=disease_id,
        patient=patient,
        admission_datetime=admission_datetime,
    )

    return procedures, rehab_sessions, surgery_pain, differential, operation_impacts, stay_floor


def _admit(
    patient: PatientProfile,
    event: LifeEvent,
    disease_id: str,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    forced_severity: str | None = None,
    forced_archetype: str | None = None,
    secondary_protocol: DiseaseProtocol | None = None,
    readmission_number: int = 0,
    hospital_ops: dict | None = None,
    reused_tests: frozenset[str] = frozenset(),
) -> _Admission:
    """Admission phase of an inpatient stay: everything before the daily loop.

    Draws from the stay's ``rng`` in the order ``_simulate_patient`` always
    drew them (Issue #4204); the daily loop continues the same stream.
    """

    severity, archetype, state, symptom_floor, secondary_disease_id = _admission_state(
        patient,
        event,
        protocol,
        rng,
        forced_severity=forced_severity,
        forced_archetype=forced_archetype,
        secondary_protocol=secondary_protocol,
        country=config.country,
    )
    admission_datetime, encounter, department, attending_id, country_key, los_cfg, target_los = _admission_encounter(
        patient,
        event,
        protocol,
        roster,
        config,
        rng,
        severity=severity,
        archetype=archetype,
        state=state,
        readmission_number=readmission_number,
        hospital_ops=hospital_ops,
    )
    ed_period, admission_orders, imaging_seq_counter, co_course, co_alternative_groups = _admission_orders(
        patient,
        disease_id,
        protocol,
        rng,
        secondary_protocol=secondary_protocol,
        severity=severity,
        admission_datetime=admission_datetime,
        encounter=encounter,
        attending_id=attending_id,
        country_key=country_key,
        reused_tests=reused_tests,
    )
    revascularization = _admission_revascularization(patient, disease_id, archetype, encounter, config, protocol)
    if revascularization is not None and not revascularization.angiography:
        admission_orders = [o for o in admission_orders if o.display_name != "Coronary_angiography"]
    admission_orders, home_medications_at_admission, chronic_monitoring = _admission_home_medications(
        patient,
        disease_id,
        protocol,
        rng,
        state=state,
        admission_datetime=admission_datetime,
        encounter=encounter,
        attending_id=attending_id,
        country_key=country_key,
        admission_orders=admission_orders,
        co_alternative_groups=co_alternative_groups,
    )
    procedures, rehab_sessions, surgery_pain, differential, operation_impacts, stay_floor = _admission_procedures(
        patient,
        disease_id,
        protocol,
        roster,
        config,
        rng,
        state=state,
        severity=severity,
        admission_datetime=admission_datetime,
        encounter=encounter,
        department=department,
        attending_id=attending_id,
        target_los=target_los,
        hospital_ops=hospital_ops,
        revascularization=revascularization,
    )
    return _Admission(
        severity=severity,
        archetype=archetype,
        state=state,
        symptom_floor=symptom_floor,
        secondary_disease_id=secondary_disease_id,
        admission_datetime=admission_datetime,
        encounter=encounter,
        department=department,
        attending_id=attending_id,
        country_key=country_key,
        los_cfg=los_cfg,
        target_los=target_los,
        ed_period=ed_period,
        admission_orders=admission_orders,
        imaging_seq_counter=imaging_seq_counter,
        co_course=co_course,
        home_medications_at_admission=home_medications_at_admission,
        chronic_monitoring=chronic_monitoring,
        procedures=procedures,
        rehab_sessions=rehab_sessions,
        surgery_pain=surgery_pain,
        differential=differential,
        operation_impacts=operation_impacts,
        stay_floor=stay_floor,
    )


def _record_diagnosis(
    patient: PatientProfile,
    event: LifeEvent,
    disease_id: str,
    protocol: DiseaseProtocol,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    admission: _Admission,
    loop_result: DailyLoopResult,
    complications_occurred: list,
    secondary_protocol: DiseaseProtocol | None,
) -> tuple[ClinicalDiagnosis, ConditionEvent]:
    """Record assembly step 1 (Issue #4205): the final diagnosis, the coded complications and the ground truth."""

    secondary_disease_id = admission.secondary_disease_id
    encounter = admission.encounter
    differential = loop_result.differential

    clinical_diagnosis, dx_name = _derive_final_diagnosis(
        differential=differential,
        protocol=protocol,
        secondary_protocol=secondary_protocol,
        secondary_disease_id=secondary_disease_id,
        patient=patient,
        config=config,
        rng=rng,
        vitals=loop_result.vitals,
        mars=loop_result.mars,
        lab_results=loop_result.lab_results,
        encounter_id=encounter.encounter_id,
        secondary_recognised_late=is_co_disease_recognised_late(encounter.encounter_id),
    )

    # Issue #3673: every coded complication (acute kidney injury, deep vein
    # thrombosis, delirium, ...) is a dated working diagnosis of the stay, with
    # the onset of the complication, unless the stay already carries the code.
    _stay_codes = [
        clinical_diagnosis.admission_diagnosis_code,
        clinical_diagnosis.discharge_diagnosis_code,
        *clinical_diagnosis.secondary_diagnosis_codes,
        *(working_diagnosis_code(str(wd.get("disease_id") or "")) for wd in clinical_diagnosis.working_diagnoses),
    ]
    _complication_entries, _carried_complications = complication_diagnoses(
        complications_occurred, _stay_codes, iter_chronic_codes(patient.chronic_conditions), disease_id
    )
    clinical_diagnosis.working_diagnoses.extend(_complication_entries)
    # Issue #3905: a complication the stay already carries is recorded with the
    # carrying code.
    clinical_diagnosis.carried_complications = _carried_complications

    # Issue #3519: a delirium of the stay (derived, or an ICU / postoperative
    # delirium complication) is a coded secondary diagnosis.
    _dx_primary = (clinical_diagnosis.admission_diagnosis_code, clinical_diagnosis.discharge_diagnosis_code)
    if has_delirium(complication_names(complications_occurred)) and delirium_code() not in (
        *clinical_diagnosis.secondary_diagnosis_codes,
        *_dx_primary,
    ):
        clinical_diagnosis.secondary_diagnosis_codes.append(delirium_code())

    # Build ground truth diseases list
    if event.condition_type == "mixed" and secondary_disease_id:
        gt_diseases = [disease_id, secondary_disease_id]
    elif event.condition_type == "known_disease":
        gt_diseases = [disease_id]
    else:
        gt_diseases = [disease_id]

    condition_event = ConditionEvent(
        condition_id=f"COND-{patient.patient_id}-001",
        condition_type=event.condition_type,
        ground_truth_diseases=gt_diseases,
    )

    return clinical_diagnosis, condition_event


def _record_discharge(
    patient: PatientProfile,
    disease_id: str,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    *,
    admission: _Admission,
    loop_result: DailyLoopResult,
) -> tuple[
    Any,
    bool,
    list[Order],
    list[OrderResult],
    list[VitalSignRecord],
    list[MedicationAdministration],
    list,
]:
    """Record assembly step 2 (Issue #4205): the discharge time and prescription.

    The discharge hour is drawn before ``_finalize_discharge`` (Issue #3441), which
    draws the discharge prescription and the facility decision.
    """

    stay_values = load_stay_parameters()
    state = admission.state
    symptom_floor = admission.symptom_floor
    admission_datetime = admission.admission_datetime
    encounter = admission.encounter
    department = admission.department
    attending_id = admission.attending_id
    country_key = admission.country_key
    all_orders = loop_result.orders
    all_lab_results = loop_result.lab_results
    all_vitals = loop_result.vitals
    all_mars = loop_result.mars
    all_adl = loop_result.adl_assessments
    state_history = loop_result.state_history
    death_occurred = loop_result.death_occurred
    actual_los = loop_result.actual_los

    # Discharge time: daytime (09-16) for planned discharge, any time for death
    # Clinical convention: discharges happen during daytime business hours
    # (Issue #3441: drawn before the discharge Rx, which stamps its holds with it)
    dc_hour = (
        0
        if death_occurred
        else int(rng.normal(stay_values.planned_discharge_hour.mean, stay_values.planned_discharge_hour.sd))
    )
    dc_hour = (
        max(stay_values.planned_discharge_hour.min, min(stay_values.planned_discharge_hour.max, dc_hour))
        if not death_occurred
        else 0
    )
    planned_discharge = _planned_discharge_datetime(admission_datetime, actual_los, dc_hour)
    if not death_occurred:
        # Issue #4728: a planned discharge is not earlier than the configured minimum stay, whatever the discharge
        # hour is (an early-hour discharge after a late-hour admission would fall a few hours short of it).
        planned_discharge = max(
            planned_discharge, admission_datetime + timedelta(days=int(admission.los_cfg.get("min", 0)))
        )

    from clinosim.simulator.medication_pipeline import doses_before_discharge, missed_single_doses

    discharge_rx = _finalize_discharge(
        patient=patient,
        disease_id=disease_id,
        protocol=protocol,
        attending_id=attending_id,
        admission_datetime=admission_datetime,
        encounter=encounter,
        country_key=country_key,
        state=state,
        all_orders=all_orders,
        death_occurred=death_occurred,
        rng=rng,
        final_state=state_history[-1] if state_history else None,
        symptom_floor=symptom_floor,
        on_vasoactive_support=loop_result.on_vasoactive_support,
        aki_at_discharge=loop_result.aki_at_discharge,
        findings_unresolved_at_discharge=loop_result.findings_unresolved_at_discharge,
        lactate_high_at_discharge=loop_result.lactate_high_at_discharge,
        hypoperfusion_in_record_at_discharge=loop_result.hypoperfusion_in_record_at_discharge,
        discharge_barthel=all_adl[-1].barthel_score if all_adl else None,
        discharge_datetime=planned_discharge,
        lab_results=all_lab_results,
        # Issue #4716: with the doses of the discharge day, so a course begun in hospital is not prescribed
        # again for a day it was already given on.
        administrations=all_mars + doses_before_discharge(loop_result.discharge_day_mars, planned_discharge),
        bleed_hold=loop_result.bleed_hold,
        culture=_stay_cultures(
            disease_id, all_orders, encounter.encounter_id, admission_datetime, config, planned_discharge
        ),
    )

    # Issue #4430: the doses of the discharge day up to the discharge (the day
    # loop charted that calendar day whole; none after a death).
    all_mars = all_mars + doses_before_discharge(loop_result.discharge_day_mars, planned_discharge)
    # Issue #3043: a one-time order the daily MAR never reached is still given
    # before discharge.
    all_mars = all_mars + missed_single_doses(
        patient,
        all_orders,
        all_mars,
        admission_datetime,
        planned_discharge,
        roster=roster,
        ward=encounter.ward_id or "",
        department=department,
    )

    # The stay is simulated whole whatever the end date is: its cut at the end date is the output view's
    # (``snapshot_view``).
    encounter.status = EncounterStatus.COMPLETED
    encounter.discharge_datetime = planned_discharge
    # Issue #466: `build_discharge_rx` runs before planned_discharge is
    # known (it consumes rng; moving it later would shift the cohort per
    # AD-16). Backfill the correct issue_datetime here — pure assignment, no
    # rng consumption. Also lets the FHIR adapter drop its inpatient
    # workaround (fhir_r4_adapter.py `_bb_discharge_medication_requests`).
    if discharge_rx is not None:
        discharge_rx.issue_datetime = planned_discharge

    return discharge_rx, death_occurred, all_orders, all_lab_results, all_vitals, all_mars, all_adl


def _record_procedures(
    disease_id: str,
    config: SimulatorConfig,
    *,
    admission_datetime: datetime,
    encounter: Encounter,
    clinical_diagnosis: ClinicalDiagnosis,
    procedures: list[ProcedureRecord],
    rehab_sessions: list[RehabSession],
    all_io: list,
    all_orders: list[Order],
    death_time: datetime | None,
) -> tuple[list[ProcedureRecord], list[RehabSession], list, list]:
    """Record assembly step 3 (Issue #4205): procedures and rehabilitation in the stay, and microbiology."""

    # Issue #4699: a stent or bypass that the stay ended before never happened.
    procedures = _keep_revascularization_in_stay(procedures, encounter, clinical_diagnosis)

    # Issue #2863: procedures lie between admission and discharge (or death).
    fit_procedures_in_stay(procedures, encounter.admission_datetime, encounter.discharge_datetime)
    # Issue #3921: so do the rehabilitation sessions; one that cannot fit is dropped.
    rehab_sessions = fit_rehab_sessions_in_stay(
        rehab_sessions, encounter.admission_datetime, encounter.discharge_datetime
    )
    # Issue #3451: an echo is one study — its procedure takes the imaging study's
    # time, which for a via-ED admission is the ED work-up time (Issue #3434).
    align_echo_procedures_to_imaging(procedures, all_orders)
    microbiology = _derive_microbiology(
        disease_id=disease_id,
        admission_datetime=admission_datetime,
        encounter=encounter,
        config=config,
        orders=all_orders,
        death_time=death_time,
    )
    # Issue #3645: an organism-specific pneumonia code follows an isolate of the
    # stay's cultures (not the diagnostic confidence).
    clinical_diagnosis.discharge_diagnosis_code = isolate_refined_code(
        disease_id, clinical_diagnosis.discharge_diagnosis_code, microbiology
    )

    return procedures, rehab_sessions, all_io, microbiology


def _keep_revascularization_in_stay(
    procedures: list[ProcedureRecord], encounter: Encounter, clinical_diagnosis: ClinicalDiagnosis
) -> list[ProcedureRecord]:
    """The procedures without a stent / bypass planned after the discharge or death; the stent's vessel follows
    an anterior / inferior / lateral infarction code of the discharge diagnosis (Issue #4699)."""
    types = revascularization_types()
    end = encounter.discharge_datetime
    kept = [p for p in procedures if p.procedure_type not in types or end is None or p.start_datetime < end]
    align_pci_vessel(kept, clinical_diagnosis.discharge_diagnosis_code)
    return kept


def _time_prophylaxis_on_operation(
    patient: PatientProfile,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    *,
    admission: _Admission,
    procedures: list[ProcedureRecord],
    orders: list[Order],
    mars: list[MedicationAdministration],
) -> list[MedicationAdministration]:
    """The administrations with the pre-incision prophylaxis dose timed on the operation as the stay records
    it (Issue #5261; the surgical path alone states an ASA class). Unchanged without an operation."""
    encounter = admission.encounter
    operation = next((p for p in procedures if p.asa_class), None)
    leads = pre_incision_leads(protocol, encounter.encounter_id, admission.country_key)
    if operation is None or not leads:
        return mars
    return time_pre_incision_doses(
        patient,
        orders,
        mars,
        leads,
        operation.start_datetime,
        roster=roster,
        ward=encounter.ward_id or "",
        department=admission.department,
    )


def _record_death(patient: PatientProfile, encounter: Encounter, death_occurred: bool) -> None:
    """Record assembly step 4 (Issue #4205): an in-hospital death is the patient's death."""

    # seed=400 verification: propagate in-hospital death to the
    # Patient record so `_fhir_patient` can emit `deceasedDateTime`. Uses
    # the encounter's discharge_datetime (set to the death moment in the
    # simulator when death_occurred is True).
    if death_occurred and encounter.discharge_datetime is not None:
        _dod = (
            encounter.discharge_datetime.date()
            if hasattr(encounter.discharge_datetime, "date")
            else encounter.discharge_datetime
        )
        if patient.date_of_death is None or _dod < patient.date_of_death:
            patient.date_of_death = _dod
            # Issue #2984: keep the time of death for Patient.deceasedDateTime.
            patient.death_datetime = (
                encounter.discharge_datetime if isinstance(encounter.discharge_datetime, datetime) else None
            )


def _agree_iv_intake_with_doses(record: CIFPatientRecord) -> None:
    """Issue #4888: the IV intake of each day agrees with the finished record's IV doses (the vital-sign
    holds and the post-encounter stage change doses after the day's record is made)."""
    record.intake_output_records = reconcile_iv_intake(
        record.intake_output_records,
        record.medication_administrations,
        record.orders,
        weight_kg=record.patient.weight_kg,
    )


def _assemble_record(
    admission: _Admission,
    loop_result: DailyLoopResult,
    *,
    patient: PatientProfile,
    event: LifeEvent,
    disease_id: str,
    protocol: DiseaseProtocol,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    secondary_protocol: DiseaseProtocol | None,
    is_readmission: bool,
    prior_encounter_id: str | None,
    readmission_number: int,
) -> CIFPatientRecord:
    """Record assembly phase of an inpatient stay: everything after the daily loop.

    Receives the ``_Admission`` of the admission phase and the daily loop's
    result, and draws from the stay's ``rng`` in the order ``_simulate_patient``
    always drew them (Issue #4205): the final diagnosis, then the discharge
    hour. Runs as four steps (``_record_diagnosis``, ``_record_discharge``,
    ``_record_procedures``, ``_record_death``), then builds the record and
    runs the post-encounter stage.
    """

    admission_datetime = admission.admission_datetime
    encounter = admission.encounter
    home_medications_at_admission = admission.home_medications_at_admission
    procedures = admission.procedures
    rehab_sessions = admission.rehab_sessions

    # Unpack results
    all_io = loop_result.io_records
    state_history = loop_result.state_history
    complications_occurred = loop_result.complications
    # Issue #3519: a susceptible patient whose level of consciousness stays
    # reduced for days has a delirium episode (onset, duration, resolution),
    # derived from the recorded AVPU without any draw.
    _delirium = derive_delirium(
        loop_result.vitals,
        patient.physiological_profile.delirium_susceptibility,
        admission_datetime,
        existing=complication_names(complications_occurred),
    )
    if _delirium is not None:
        complications_occurred = [*complications_occurred, _delirium]
    icu_transferred = loop_result.icu_transferred
    # Issue #2091: intubation performed when the state crossed the airway threshold.
    procedures.extend(loop_result.escalation_procedures)
    icu_transferred_day = loop_result.icu_transferred_day
    actual_los = loop_result.actual_los

    clinical_diagnosis, condition_event = _record_diagnosis(
        patient,
        event,
        disease_id,
        protocol,
        config,
        rng,
        admission=admission,
        loop_result=loop_result,
        complications_occurred=complications_occurred,
        secondary_protocol=secondary_protocol,
    )

    discharge_rx, death_occurred, all_orders, all_lab_results, all_vitals, all_mars, all_adl = _record_discharge(
        patient, disease_id, protocol, roster, config, rng, admission=admission, loop_result=loop_result
    )

    # Issue #4662: the hemodialysis session of the discharge day, known once the discharge time is.
    dialysis_procedures, dialysis_doses = discharge_day_records(
        patient,
        admission_datetime=admission_datetime,
        discharge_datetime=None if death_occurred else encounter.discharge_datetime,
        encounter_id=encounter.encounter_id,
        country=config.country,
        department=admission.department,
        performer_id=admission.attending_id,
        orders=all_orders,
        roster=roster,
        rng=rng,
        master_seed=config.random_seed,
        dose_floor=admission.ed_period[0] if admission.ed_period else None,
    )
    procedures.extend(dialysis_procedures)
    all_mars = all_mars + dialysis_doses
    # Issue #4907: no rolling 24 hours of the stay holds more than a drug's label maximum
    # (acetaminophen 4 g, counted over every order, route and product).
    limit_to_daily_maximum(all_mars, encounter.discharge_datetime)

    procedures, rehab_sessions, all_io, microbiology = _record_procedures(
        disease_id,
        config,
        admission_datetime=admission_datetime,
        encounter=encounter,
        clinical_diagnosis=clinical_diagnosis,
        procedures=procedures,
        rehab_sessions=rehab_sessions,
        all_io=all_io,
        all_orders=all_orders,
        death_time=encounter.discharge_datetime if death_occurred else None,
    )
    all_mars = _time_prophylaxis_on_operation(
        patient, protocol, roster, admission=admission, procedures=procedures, orders=all_orders, mars=all_mars
    )

    _record_death(patient, encounter, death_occurred)

    record = CIFPatientRecord(
        patient=patient,
        home_medications_at_admission=home_medications_at_admission,
        encounters=[encounter],
        orders=all_orders,
        vital_signs=all_vitals,
        lab_results=all_lab_results,
        condition_event=condition_event,
        clinical_diagnosis=clinical_diagnosis,
        complications_occurred=complications_occurred,
        procedures=procedures,
        rehab_sessions=rehab_sessions,
        medication_administrations=all_mars,
        intake_output_records=all_io,
        adl_assessments=all_adl,
        microbiology=microbiology,
        discharge_prescription=discharge_rx,
        icu_transferred=icu_transferred,
        airway_declined=loop_result.airway_declined,
        icu_transferred_day=icu_transferred_day,
        icu_discharge_day=loop_result.icu_discharge_day,
        deceased=death_occurred,
        death_day=actual_los if death_occurred else None,
        is_readmission=is_readmission,
        prior_encounter_id=prior_encounter_id,
        readmission_number=readmission_number,
        physiological_states=state_history,
    )

    _run_post_encounter_stage(
        record=record,
        config=config,
        roster=roster,
        disease_id=disease_id,
        encounter=encounter,
        state_history=state_history,
        admission_datetime=admission_datetime,
    )
    _agree_iv_intake_with_doses(record)
    return record


def _simulate_patient(
    patient: PatientProfile,
    event: LifeEvent,
    disease_id: str,
    protocol: DiseaseProtocol,
    healthcare: HealthcareSystemConfig,
    roster: StaffRoster,
    config: SimulatorConfig,
    rng: np.random.Generator,
    forced_severity: str | None = None,
    forced_archetype: str | None = None,
    secondary_protocol: DiseaseProtocol | None = None,
    is_readmission: bool = False,
    prior_encounter_id: str | None = None,
    readmission_number: int = 0,
    hospital_state: Any = None,
    hospital_ops: dict | None = None,
    population_death_date: date | None = None,
    force_alive_through_day: int | None = None,
    reused_tests: frozenset[str] = frozenset(),
) -> CIFPatientRecord:
    """Simulate one patient's complete hospital encounter.

    ``reused_tests`` are admission tests the pre-operative visit already resulted
    (Issue #4701); they are not ordered at admission.

    ``population_death_date`` is the person's death date from the population
    (Issue #3633): a stay that runs up to it ends as an in-hospital death on
    that date, so no survivor stay holds a death inside it.

    For mixed conditions, secondary_protocol provides the second disease's
    state impact and a secondary diagnosis to track.
    """

    adm = _admit(
        patient,
        event,
        disease_id,
        protocol,
        roster,
        config,
        rng,
        forced_severity=forced_severity,
        forced_archetype=forced_archetype,
        secondary_protocol=secondary_protocol,
        readmission_number=readmission_number,
        hospital_ops=hospital_ops,
        reused_tests=reused_tests,
    )

    # Daily simulation loop
    # `target_los_config` (Issue #550) returns dict[str, float]; `min_los` param
    # is typed `int`. Cast at the boundary rather than widening the param type.
    protocol_min_los = int(adm.los_cfg.get("min", 3))
    # Issue #4728: the stay outlasts the day of the first post-operative rehabilitation session.
    rehab_first_day = (
        min((s.session_datetime.date() - adm.admission_datetime.date()).days for s in adm.rehab_sessions)
        if adm.rehab_sessions
        else None
    )
    # Issue #4699: nor before the stent / bypass procedure and the days a bypass needs.
    if adm.stay_floor is not None:
        rehab_first_day = max(adm.stay_floor, rehab_first_day or 0)
    loop_result = _run_daily_loop(
        adm.state,
        patient,
        disease_id,
        protocol,
        adm.archetype,
        adm.differential,
        adm.admission_orders,
        adm.admission_datetime,
        adm.target_los,
        healthcare,
        roster,
        rng,
        chronic_monitoring=adm.chronic_monitoring,
        country_key=adm.country_key,
        min_los=protocol_min_los,
        hospital_state=hospital_state,
        hospital_ops=hospital_ops,
        attending_id=adm.attending_id,
        encounter_id=adm.encounter.encounter_id,
        department=adm.department,
        severity=adm.severity,
        imaging_seq_counter=adm.imaging_seq_counter,
        ed_start=adm.ed_period[0] if adm.ed_period else None,
        symptom_floor=adm.symptom_floor,
        max_los=int(adm.los_cfg.get("max", adm.target_los)),
        surgery=adm.surgery_pain,
        prior_procedures=adm.procedures,
        co_disease=adm.co_course,
        population_death_date=population_death_date,
        alive_through_day=force_alive_through_day,
        rehab_first_day=rehab_first_day,
        operation_impacts=adm.operation_impacts,
        master_seed=config.random_seed,
    )

    return _assemble_record(
        adm,
        loop_result,
        patient=patient,
        event=event,
        disease_id=disease_id,
        protocol=protocol,
        roster=roster,
        config=config,
        rng=rng,
        secondary_protocol=secondary_protocol,
        is_readmission=is_readmission,
        prior_encounter_id=prior_encounter_id,
        readmission_number=readmission_number,
    )


# ============================================================
# Daily simulation loop
# ============================================================
