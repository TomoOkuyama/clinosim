"""Encounter and event types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any

from clinosim.types.triage import TriageData

# See clinosim/types/clinical.py for rationale (determinism chain, 2026-07-04).
_UNSET_DATETIME = datetime(1970, 1, 1)
_UNSET_DATE = date(1970, 1, 1)


class EncounterType(StrEnum):
    """Kind of encounter: outpatient, emergency, inpatient, ICU, day surgery and so on."""

    OUTPATIENT = "outpatient"
    EMERGENCY = "emergency"
    INPATIENT = "inpatient"
    ICU = "icu"
    DAY_SURGERY = "day_surgery"
    REHAB_INPATIENT = "rehab_inpatient"
    PRENATAL_VISIT = "prenatal_visit"
    DELIVERY = "delivery"
    NICU = "nicu"
    # 健診 (health checkup) encounter — opt-in; only produced when
    # ``SimulatorConfig.modules["health_checkup"] == True`` and
    # ``country == "JP"``.
    CHECKUP = "checkup"


class EncounterStatus(StrEnum):
    """Life-cycle state of an encounter: planned, in progress, completed or cancelled."""

    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


# Time resolution per encounter type
TIME_RESOLUTION: dict[EncounterType, timedelta | None] = {
    EncounterType.OUTPATIENT: None,  # snapshot
    EncounterType.EMERGENCY: timedelta(minutes=30),
    EncounterType.INPATIENT: timedelta(hours=1),
    EncounterType.ICU: timedelta(minutes=15),
    EncounterType.DAY_SURGERY: timedelta(minutes=30),
    EncounterType.REHAB_INPATIENT: timedelta(days=1),
    EncounterType.PRENATAL_VISIT: None,  # snapshot
    EncounterType.DELIVERY: timedelta(minutes=5),
    EncounterType.NICU: timedelta(minutes=15),
    EncounterType.CHECKUP: None,  # 健診 (health checkup) is a same-day snapshot encounter.
}

ED_DEPARTMENT_ID: str = "emergency_medicine"
"""Department of an ED visit (Issue #2623). Every hospital config has it, with
the ED area as its one ward (``wards.emergency_medicine: ["ER"]``)."""

ED_WARD_ID: str = "ER"
"""Care area of an ED visit (Issue #2623): the ``loc-ward-ER`` Location."""


@dataclass
class Encounter:
    """One contact between a patient and the hospital (an outpatient visit, an emergency visit, an inpatient stay and so
    on) with its type, status and period."""

    encounter_id: str = ""
    patient_id: str = ""
    episode_id: str = ""
    encounter_type: EncounterType = EncounterType.INPATIENT
    status: EncounterStatus = EncounterStatus.PLANNED
    department_id: str = ""
    attending_physician_id: str = ""
    admitting_physician_id: str = ""
    discharging_physician_id: str = ""
    admission_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    discharge_datetime: datetime | None = None
    chief_complaint: str = ""  # English chief complaint (AD-30: EN is canonical in the CIF).
    # Japanese chief complaint. Used as the fallback for
    # ``Encounter.reasonCode.text`` on JP output (Issue #360 G1). The
    # CIF keeps English as canonical (AD-30), so both fields are held
    # and the caller populates them at generation time.
    # ClinicalImpressionRecord.description_ja / EncounterConditionProtocol.
    # Same pattern as ``chief_complaint_ja``.
    chief_complaint_ja: str = ""
    disease_event_id: str = ""
    ward_id: str = ""  # e.g. "4W" (4th floor west)
    bed_number: str = ""  # e.g. "401-2"
    time_resolution: timedelta | None = None
    # FHIR-aligned hospitalization fields
    admit_source: str = ""  # "emd" | "hosp-trans" | "gp" | "mp" | "nursing" | "outp" | "born"
    # CY7-05 (Chain-6): when admit_source == "emd", store the source ED encounter
    # id so FHIR Encounter.partOf can link ED → IMP within the same patient's
    # care episode (Encounter.partOf 0..1 Reference to Encounter).
    admit_source_encounter_id: str = ""
    discharge_disposition: str = ""  # "home" | "hosp" | "other-hcf" | "exp" | "snf"
    # Issue #4585: True when a discharge to a skilled nursing facility was decided
    # from the record (age, function, household) and not because the state was
    # still unsafe for home.
    discharge_facility_by_record: bool = False
    priority: str = ""  # "EM" (emergency) | "UR" (urgent) | "R" (routine)
    # Tier 1 #3 additions
    primary_nurse_id: str = ""  # Set by nursing_enricher (inpatient only).
    # The ED nurse who charted the triage vitals (ED visits only; Issue #3703):
    # the author of the ED triage note.
    triage_nurse_id: str = ""
    # The emergency physician who attended the ED phase of a stay admitted
    # through the ED (Issue #3874; the stay's own attending is the admitting
    # specialist): the participant of the bridge ED Encounter and the author
    # of the ED physician note. Empty for ED visits (their attending is the
    # ED physician) and for every other stay.
    ed_physician_id: str = ""
    triage_data: TriageData | None = None  # Set by triage_enricher (ED visits and via-ED admissions).
    # AD-65 Bug C fix: severity sampled in emergency.py ("mild"/"moderate"/"severe"),
    # consumed by triage_enricher.pick_triage_level(). Previously sampled but never
    # stored on Encounter -> triage_enricher always defaulted to "moderate" -> no
    # L1/L5 triage levels ever emitted (see clinosim/simulator/emergency.py:82-87).
    # chain 1a (2026-07-03): also written by the inpatient simulator so
    # Stage 2 narrative generation (NarrativePass._build_context) can read it
    # from structural CIF instead of defaulting to "".
    severity: str = ""
    # chain 1a (spec §2a): clinical course archetype selected in
    # inpatient.py (e.g. "uncomplicated_improvement" / "treatment_resistant").
    # Internal enum-like key, not display text — AD-30 compliant. Default ""
    # keeps pre-1a structural CIF JSON loading unchanged (backward compat);
    # unknown-condition and ED/outpatient paths leave it "".
    clinical_course_archetype: str = ""
    # Issue #957: service-line tag for encounters that belong to a
    # distinguishable clinical service line. Currently populated only for
    # oncology outpatient encounters (chemo_visit dispatch in
    # simulator/outpatient.py) so the document dispatcher can swap the
    # generic outpatient LOINC 34131-3 for the oncology-appropriate
    # LOINC 34133-9 "Summary of episode note". Empty string = no
    # distinguishing service line (default). Values: ``""`` | ``"oncology"``.
    # AD-30 compliant: internal enum-like key, not display text.
    service_line: str = ""
    # Encounter-scoped admission diagnosis (Issue #1215 FHIR reasonCode
    # per-encounter fix). When set, overrides the record-level
    # ``clinical_diagnosis.admission_diagnosis_code`` at FHIR emit time so
    # a companion encounter (e.g. ENC-VAX-* vaccination visit) carries its
    # own visit-reason (Z23) instead of inheriting the record's primary
    # IMP admission dx. Empty string = fall back to record-level (default,
    # preserves existing behaviour for all non-companion encounters).
    admission_diagnosis_code: str = ""
    admission_diagnosis_system: str = ""
    # Issue #3558: the last time an acute stroke patient was known to be well
    # (symptom onset when witnessed): the arrival at the hospital minus an
    # onset-to-arrival interval (simulator/stroke_onset.py). ``None`` for every
    # encounter that is not an acute stroke admission.
    last_known_well: datetime | None = None

    def __post_init__(self) -> None:
        if self.time_resolution is None:
            self.time_resolution = TIME_RESOLUTION.get(self.encounter_type)


class OrderType(StrEnum):
    """Kind of order: lab, imaging, medication, procedure, consultation and so on."""

    LAB = "lab"
    IMAGING = "imaging"
    MEDICATION = "medication"
    PROCEDURE = "procedure"
    CONSULTATION = "consultation"
    DIET = "diet"
    THERAPY = "therapy"
    INFECTION_CONTROL = "infection_control"


class OrderStatus(StrEnum):
    """Life-cycle state of an order, from placed through accepted, in progress and resulted to reviewed (or
    cancelled)."""

    PLACED = "placed"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    RESULTED = "resulted"
    REVIEWED = "reviewed"
    CANCELLED = "cancelled"
    STOPPED = "stopped"  # PR3b-3: medication order discontinued (narrow / de-escalation)


@dataclass
class OrderResult:
    """The result of an order: when it was resulted and by whom, and for a lab the test name, value and unit."""

    result_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    performed_by: str = ""
    lab_name: str = ""  # display name of the test (e.g., "CRP", "WBC")
    value: float | str | None = None
    unit: str | None = None
    reference_range: str | None = None
    flag: str | None = None  # "H" | "L" | "critical"
    interpretation: str | None = None
    specimen_note: str | None = None


@dataclass
class MedicationAdministration:
    """Record of a single medication administration event (MAR entry)."""

    order_id: str = ""
    drug_name: str = ""
    scheduled_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    actual_datetime: datetime | None = None
    status: str = "given"  # "given" | "held" | "refused" | "not_available"
    dose: str = ""
    route: str = ""  # "IV" | "PO" | "SC" | "IM"
    administered_by: str = ""  # nurse staff_id
    hold_reason: str | None = None
    refusal_reason: str | None = None
    # Catalog drug id (codes/data/drugs.yaml), resolved from drug_name when
    # the record is created; "" for a drug the catalog does not know (Issue #2297).
    drug_id: str = ""

    def __post_init__(self) -> None:
        if not self.drug_id and self.drug_name:
            from clinosim.codes.drugs import drug_ref

            self.drug_id = drug_ref(self.drug_name)


# ``course`` of a prescription item that is a short course for an acute
# illness (Issue #2873): it is not renewed by a later prescription of the same
# drug and ends when its supply runs out.
ACUTE_COURSE = "acute"

ACUTE_COURSE_MAX_DAYS: int = 14
"""Longest discharge-prescription course (days) treated as finite when the
entry does not say: a 1 to 14 day course (antibiotics, a short aspirin course)
is not carried into the home medications, so later visits do not renew it. A
longer bounded course states ``course: acute`` in its protocol entry (Issue
#4762). 0 or no duration means indefinite and is carried (Issue #914 Bucket B)."""


@dataclass
class PrescriptionRecord:
    """Discharge or outpatient prescription record."""

    prescription_id: str = ""
    patient_id: str = ""
    prescriber_id: str = ""
    issue_date: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    items: list[dict] = field(default_factory=list)
    # Each item: {drug_name, drug_id, dose, frequency, route, duration_days, generic_name,
    # course?}; drug_id (catalog id) is filled from drug_name when missing (Issue #2297);
    # course is ACUTE_COURSE for a short course of an acute illness.
    # renal_crcl_ml_min / renal_dose_adjusted: the clearance at discharge of an
    # item with an oral renal band and whether it lowered the dose (Issue #4176).

    def __post_init__(self) -> None:
        from clinosim.codes.drugs import drug_ref

        for item in self.items:
            if isinstance(item, dict) and not item.get("drug_id") and item.get("drug_name"):
                item["drug_id"] = drug_ref(str(item["drug_name"]))


@dataclass
class Order:
    """A clinical order (lab test, imaging, medication, procedure, consultation) placed during an encounter, with its
    status and result."""

    order_id: str = ""
    encounter_id: str = ""
    patient_id: str = ""
    order_type: OrderType = OrderType.LAB
    order_code: str = ""
    # Code-system key of ``order_code`` (``loinc`` / ``cpt`` / ``rxnorm`` /
    # ``yj``); ``""`` when ``order_code`` is empty or not a code (Issue #2378).
    order_code_system: str = ""
    display_name: str = ""
    urgency: str = "routine"
    clinical_intent: str = ""
    # Parallel Japanese display of ``clinical_intent`` (Issue #871). CIF
    # canonical is EN (``clinical_intent``); downstream parsers keep reading
    # the EN field verbatim (``modules.order.route.determine_route`` /
    # ``_sr_intent_from_clinical_intent`` / ``validator.consistency`` /
    # ``medications.py`` behavior gates all substring-match against the EN
    # form). This JA slot is display-only and consumed exclusively by the
    # FHIR ``ServiceRequest.reasonCode.text`` emitter (JP output) — same
    # writer/reader split as ``Encounter.chief_complaint`` /
    # ``Encounter.chief_complaint_ja`` (Issue #360 G1). Empty string means
    # "no JA authored" and the emit path falls back to ``clinical_intent``.
    clinical_intent_ja: str = ""
    ordered_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    ordered_by: str = ""
    status: OrderStatus = OrderStatus.PLACED
    result: OrderResult | None = None
    # Structured medication fields (populated when order_type=MEDICATION)
    dose_quantity: float | None = None  # numeric dose value
    dose_unit: str = ""  # "mg" | "g" | "mL" | "unit"
    frequency: str = ""  # "BID" | "TID" | "q8h" | "once" | "continuous"
    frequency_per_day: int | None = None  # times per day for FHIR timing
    route: str = ""  # "PO" | "IV" | "SC" | "IM" | "SL" | "topical"
    duration_days: int | None = None
    reason_condition: str = ""  # ICD code or condition reference
    # Issue #2615: the order this one replaces (same drug, new dose or
    # frequency); emitted as MedicationRequest.priorPrescription. Issue #4614:
    # the one "this order replaces that order" link, whatever the drug (a class
    # switch, the subcutaneous insulin after the infusion, the therapeutic
    # anticoagulant after the prophylaxis).
    prior_order_id: str = ""
    # Issue #2611: a one-time dose (e.g. a 30 mL/kg fluid bolus) — given once
    # on the day it is ordered, not on every day of the stay.
    single_dose: bool = False
    # Issue #3002: first day a scheduled order is given — the maintenance
    # order written with a loading dose starts the day after the load.
    # ``None``: from the day it is ordered.
    administer_from: datetime | None = None
    # Issue #4088: the time a lead-in order stops (the heparin infusion before
    # the switch to the oral anticoagulant); no dose at or after it. ``None``:
    # the order runs to its stated course in days, its stop or discharge.
    administer_until: datetime | None = None
    # Issue #4088: the first dose is charted at ``administer_from`` itself (the
    # switch from a lead-in), the following doses one dosing interval apart at
    # its clock time (Issue #4440, ``mar_schedule.anchored_dose_times``).
    first_dose_at_start: bool = False
    # Issue #3865: the maximum written with the dose ("60U/kg bolus (max
    # 4000U)"), in the dose's mass or activity unit (an infusion rate's
    # maximum is per hour or minute); ``None``: no maximum written.
    dose_max_quantity: float | None = None
    # Issue #3638: the creatinine clearance (mL/min) an antibiotic order's renal
    # dose was decided on, at its first dose (``None``: not yet decided or not
    # applicable), and whether the dose or interval was changed for it.
    renal_crcl_ml_min: float | None = None
    renal_dose_adjusted: bool = False
    # Issue #2606: when a medication order ended (its last administration, or
    # discharge when it was never given); set once the stay is over.
    end_datetime: datetime | None = None
    # PR1: Panel-aware grouping for ServiceRequest emission.
    # Empty = stand-alone test (1 SR per Order). Non-empty = panel name
    # ("CBC"/"BMP"/"LFT"/"ABG"/"Lipid"/"Coag"/"UA") — Orders sharing the same
    # (encounter_id, panel_key, ordered_datetime) tuple emit a single ServiceRequest.
    panel_key: str = ""
    # Imaging-only fields (imaging chain). For LAB / MED and every
    # other ``OrderType`` these remain at the defaults ("" / []) and
    # do not affect FHIR output (no-op safe).
    imaging_modality: str = ""  # DCM code(CR/CT/MR/US/NM/...)
    imaging_body_site_code: str = ""  # SNOMED body structure
    imaging_views: list[str] = field(default_factory=list)
    imaging_spec_meta: dict[str, Any] = field(default_factory=dict)  # abnormal_rate_by_severity etc. (Task 4)
    # Issue #349 Phase 2: medication_intent carries "empirical" or "narrowed"
    # for antibiotic regimens. Empty for non-antibiotic orders.
    medication_intent: str = ""  # "empirical" | "narrowed" (antibiotic regimens only)
    # Issue #476: localized dose instruction text for cases where the dose is
    # not a numeric expression but a clinical instruction ("Resume or initiate
    # controller therapy", "Per established regimen"). Set from disease-YAML
    # `dose_ja` / `dose_en` fields at Order creation time (only where the
    # authored instruction exists — empty on the vast majority of Orders).
    # Consumed by `_fhir_common.build_dosage_instruction` as a country-scoped
    # text fallback: JP MedicationRequest gets `dosageInstruction.text = dose_text_ja`
    # when structured `dose_quantity` is None. The pre-existing `display_name`
    # text fallback was removed in Issue #467 (it stuffed the drug name into
    # the dosage field); `dose_text_{ja,en}` restores the ability to emit an
    # authored instruction without repeating the drug name.
    dose_text_ja: str = ""  # JP dose instruction (authored, not term-translated)
    dose_text_en: str = ""  # EN dose instruction (authored, mirror slot for US)
    # Issue #1066 (drug_safety): free-form note dicts attached by the
    # CPOE-style contraindication gate for moderate DDI cases. Each entry
    # is already MR.note-shaped (``{"text": ..., "authorReference":
    # {"display": <order_intent.interaction_check_author>}}``) so downstream FHIR
    # MedicationRequest emit can pass them through verbatim. Empty on all
    # orders that did not trigger a moderate-severity gate finding.
    notes: list[dict] = field(default_factory=list)
    # Catalog drug id of a medication order, resolved from display_name when
    # the order is created; "" for other order types or an uncatalogued drug
    # (Issue #2297).
    drug_id: str = ""
    # Issue #3242: the order set the order was written in
    # (``modules._shared.ORDER_SET_*``): ``"admission_initial"`` for the
    # initial workup and first treatment of an admission, ``"admission_care"``
    # for ward care written with it, ``""`` for every other order (home
    # medications continued, later and ED-visit orders).
    order_set: str = ""
    # Issue #3557: structured limits of a permissive-hypertension order
    # (``modules.order.permissive_hypertension.PermissiveHypertension``: systolic
    # limit, limit once a thrombolytic is ordered, window in hours), copied
    # from the protocol's supportive item; empty on every other order.
    permissive_hypertension: dict[str, float] = field(default_factory=dict)
    # Issue #4180: the typed stop event of a stop marker (``DISCONTINUE: <drug>``),
    # written only by ``modules.order.stop_marker.stop_marker_order``.
    # ``stops_order_id``: the order the marker stops, the running order of its
    # drug when the marker was written (``order.medication_course.running_order``);
    # ``""`` on every other order, and on a marker of a drug no order of which
    # runs yet (the planned VTE prophylaxis held by a bleed, ordered after the
    # stay's loop). ``stop_reason``: why, a key of ``stop_marker.STOP_REASONS``
    # (``archetype_switch``, ``antithrombotic_plan``, ``complication_hold``,
    # ``complication_stop``). Issue #4353: a stopped order records why too,
    # written only by ``stop_marker.stop_order``: the reason of the decision
    # that stopped it (``superseded``, ``oral_intake_resumed``, ``de_escalation``,
    # ...; the marker's reason when a marker ends it); ``""`` on every other order.
    stops_order_id: str = ""
    stop_reason: str = ""
    # Issue #4337: the complication stop action (a key of
    # ``complication_actions.yaml`` ``stop_actions``, e.g.
    # ``hold_antithrombotics``) whose stop marker this is, written only by
    # ``stop_marker.stop_marker_order``: by a complication's stop, and (Issue
    # #4429) by an archetype's stop that names the action it is
    # (``treatment_modifications.day_N.stop_action``); ``""`` on every other order.
    # Simulator-internal: the discharge reads it in the same run, and the CIF
    # writer does not write it (``output.cif_writer.cif_record_dict``).
    stop_action: str = ""
    # Issue #4179: the first dose of a renally adjusted antibiotic whose label
    # fixes it apart from the adjusted regimen (``first_dose_unchanged``: US
    # vancomycin 15 mg/kg, Issues #3961 / #3971), recorded when the order is placed
    # (``order.renal_placement.decide_renal_dose_at_placement``): the dose given
    # and the order's name as written. The MAR gives it as the first dose and
    # the adjusted regimen after it. ``""`` on every other order.
    renal_first_dose: str = ""
    renal_first_dose_name: str = ""
    # Issue #4316: the regimen as written before a renal dose band rewrote it
    # (dose, unit, maximum, frequency, name, intent notes), recorded when the
    # band adjusts the order (``renal_antibiotic_dose``), so a later creatinine
    # that moves the patient into another band (or out of every band) changes
    # the regimen from what was written. Empty on every order the band did
    # not rewrite.
    renal_written_regimen: dict[str, Any] = field(default_factory=dict)
    # Issue #4398: the regimen of a supportive IV-fluid order, the ``regimen`` its
    # protocol line states (``maintenance``, ``bolus``, ``titrated``,
    # ``resuscitation``, ``other``; ``reference_data/maintenance_iv_fluid.yaml``
    # ``fluid_regimens``), read by the maintenance-fluid stop rule instead of the
    # order's name. ``""`` on every other order. Simulator-internal: the CIF
    # writer does not write it (``output.cif_writer.cif_record_dict``).
    fluid_regimen: str = ""
    # Issue #4398: the ``type`` (category) of the protocol's supportive line the
    # order was placed from (``IV_fluid``, ``pain_management``, ...), for every
    # order of ``place_admission_orders``' supportive loop; ``""`` on every other
    # order. An order is no longer named ``<type>: <detail>`` throughout (a fluid
    # medication is named by its fluid and rate), so the category is read from
    # here (``simulator.mixed_condition``). Simulator-internal, not written to the CIF.
    supportive_type: str = ""
    # Issue #4657: the dose in mg the label gives after each hemodialysis session
    # in addition to the regimen (the hemodialysis row of a renally dosed
    # antibiotic, ``renal_antibiotic_dose``), recorded when the band applies the
    # row; the MAR step charts it after each session of the stay
    # (``order.post_dialysis_dose``). ``None`` on every other order.
    # Simulator-internal: the CIF writer does not write it.
    hemodialysis_supplemental_dose_mg: float | None = None

    def __post_init__(self) -> None:
        if not self.drug_id and self.order_type == OrderType.MEDICATION and self.display_name:
            from clinosim.codes.drugs import drug_ref

            self.drug_id = drug_ref(self.display_name)


@dataclass
class VitalSignRecord:
    """One set of vital signs taken at one time: temperature in degrees Celsius, heart and respiratory rate per minute,
    blood pressure in mmHg, oxygen saturation (SpO2) in percent, pain score, consciousness level (AVPU), oxygen therapy
    and the NEWS2 and Glasgow Coma Scale scores derived from them."""

    timestamp: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    temperature_celsius: float | None = None
    heart_rate: int | None = None
    systolic_bp: int | None = None
    diastolic_bp: int | None = None
    respiratory_rate: int | None = None
    spo2: float | None = None
    pain_score: int | None = None
    consciousness_level: str = "A"  # AVPU: A=Alert, V=Voice, P=Pain, U=Unresponsive (NEWS2)
    on_supplemental_oxygen: bool | None = False  # None = oxygen not measured in this row (Issue #3644)
    oxygen_flow_rate_lpm: float | None = None  # liters per minute, if on O2
    oxygen_delivery_device: str = (
        ""  # "nasal_cannula" | "simple_mask" | "venturi" | "non-rebreather" | "HFNC" | "BiPAP" | "ventilator"  # noqa: E501
    )
    nursing_note: str = ""  # brief nursing assessment
    measured_by: str = ""  # nurse staff_id
    # "manual" | "device_auto" | "ed_triage" (ED arrival set of a via-ED admission, Issue #3243)
    data_source: str = "manual"
    news2_score: int | None = None  # NEWS2 aggregate (0-20), derived from this vital set
    gcs_score: int | None = None  # Glasgow Coma Scale total (3-15)


@dataclass
class ADLAssessment:
    """Activities of Daily Living assessment (Barthel Index, scored 0-100)."""

    date: date = field(default_factory=lambda: _UNSET_DATE)
    barthel_score: int = 100  # 0=totally dependent, 100=fully independent
    feeding: int = 10  # 0/5/10
    bathing: int = 5  # 0/5
    grooming: int = 5  # 0/5
    dressing: int = 10  # 0/5/10
    bowel_control: int = 10  # 0/5/10
    bladder_control: int = 10  # 0/5/10
    toilet_use: int = 10  # 0/5/10
    transfers: int = 15  # 0/5/10/15
    mobility: int = 15  # 0/5/10/15
    stairs: int = 10  # 0/5/10


@dataclass
class NursingRiskAssessment:
    """Daily nursing risk assessment: Braden (pressure ulcer) + Morse (fall) scales."""

    date: date = field(default_factory=lambda: _UNSET_DATE)
    braden_total: int = 23  # 6-23; lower = higher pressure-ulcer risk
    braden_sensory: int = 4  # 1-4
    braden_moisture: int = 4  # 1-4
    braden_activity: int = 4  # 1-4
    braden_mobility: int = 4  # 1-4
    braden_nutrition: int = 4  # 1-4
    braden_friction: int = 3  # 1-3
    morse_total: int = 0  # 0-125
    # Issue #2692: the six Morse items (sum = morse_total).
    morse_history: int = 0  # 0/25
    morse_secondary_dx: int = 0  # 0/15
    morse_ambulatory_aid: int = 0  # 0/15/30
    morse_iv: int = 0  # 0/20
    morse_gait: int = 0  # 0/10/20
    morse_mental: int = 0  # 0/15
    fall_risk_level: str = "low"  # "low" | "moderate" | "high"


@dataclass
class IntakeOutputRecord:
    """Daily fluid balance record (nursing documentation)."""

    date: date = field(default_factory=lambda: _UNSET_DATE)
    intake_iv_ml: int = 0  # IV fluid
    intake_oral_ml: int = 0  # oral intake
    intake_other_ml: int = 0  # blood products, tube feeding
    output_urine_ml: int = 0
    output_drain_ml: int = 0  # surgical drain, NG tube
    output_other_ml: int = 0  # stool, emesis and the estimated insensible loss (Issue #3271)
    net_balance_ml: int = 0  # intake - output


@dataclass
class ImmunizationRecord:
    """A completed immunization (vaccine history). FHIR Immunization (AD-55 Base).

    CIF stores the CVX code only; display resolved at output via clinosim.codes (AD-30).

    RM-3: `lot_number` + `administered_by` fields added so FHIR
    Immunization.lotNumber and .performer[].actor can be populated from real
    CIF data instead of a builder-side stub.
    """

    vaccine_cvx: str = ""
    occurrence_date: date = field(default_factory=lambda: _UNSET_DATE)
    status: str = "completed"
    primary_source: bool = True
    dose_number: int | None = None
    lot_number: str = ""  # manufacturer lot ID; empty when unrecorded
    administered_by: str = ""  # staff_id of nurse/physician who administered
    # Issue #1184 F4 / #1186 F6 CIF-layer align (#1197 verify 2nd-pass root
    # fix): the FHIR emit-time bridge could not populate Immunization.
    # encounter because the CIF scheduler picked occurrence_date on an
    # age-anchored calendar independent of the encounter calendar (~4/1969
    # same-day overlap). The immunization enricher now runs an alignment
    # pass after both immunizations and encounters exist per-record,
    # snapping the occurrence_date to a nearby pediatric_visit encounter
    # and stamping this field with that encounter's id. Empty when no
    # nearby encounter was found (silence beats fabrication, AD-30).
    encounter_id: str = ""
