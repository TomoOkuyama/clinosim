"""Patient types — profile, physiological profile, baseline vitals."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from clinosim.types.allergy import Allergy  # noqa: F401 — re-exported for callers
from clinosim.types.drug_safety import SafetySkipEntry
from clinosim.types.identity import IdentityTimeline

# Issue #1066 (drug_safety): SafetySkipEntry imported unconditionally (no
# clinosim deps in verdict.py, no cycle) so Pydantic TypeAdapter[CIFPatientRecord]
# can resolve the forward reference. The prior TYPE_CHECKING guard broke
# test_incremental_snapshot_workflow (Pydantic runtime resolution).
_ = SafetySkipEntry  # keep import referenced under `from __future__` semantics


@dataclass
class TemporalStatePeriod:
    """A time-boxed clinical or biographical state a person passes through.

    Introduced by META #957 pregnancy-lifecycle refactor (Incr 1) as the
    canonical replacement for "chronic condition entries that actually
    represent a lifecycle" — currently pregnancy (Z34 + Z37 past-birth
    marker), later cancer active-treatment, warfarin courses, remission,
    etc.

    Semantics:
      * ``start_date`` inclusive; ``end_date`` inclusive when set; ``None``
        end_date means the period is still open (e.g., ongoing pregnancy).
      * ``outcome`` is populated when the period closes ("delivered" /
        "aborted" / "completed" / …); empty while still open.
      * ``metadata`` carries state-specific structured fields (e.g., for
        pregnancy: ``lmp``, ``edd``, ``delivery_date``). Callers must not
        rely on unknown keys; only the state's dedicated generator writes
        or reads them.
      * ``period_seq`` is 0-indexed per (person, state_type). A woman with
        two delivered pregnancies has ``period_seq=0`` and ``period_seq=1``.
    """

    state_type: str
    start_date: date
    end_date: date | None = None
    outcome: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    period_seq: int = 0

    def is_active_at(self, day: date) -> bool:
        """Return True iff ``day`` falls inside this period (inclusive)."""
        if day < self.start_date:
            return False
        if self.end_date is None:
            return True
        return day <= self.end_date

    def overlaps_year(self, year: int) -> bool:
        """Return True iff the period intersects the calendar ``year``."""
        year_start = date(year, 1, 1)
        year_end = date(year, 12, 31)
        if self.end_date is not None and self.end_date < year_start:
            return False
        if self.start_date > year_end:
            return False
        return True


@dataclass
class PatientPhysiologicalProfile:
    """Hidden constitutional parameters. Determined once, stable across visits."""

    immune_reactivity: float = 0.5
    drug_metabolism_rate: str = "normal"  # "poor" | "normal" | "rapid" | "ultra_rapid"
    renal_reserve: float = 0.8
    cardiac_reserve: float = 0.8
    hepatic_reserve: float = 0.85
    treatment_sensitivity: float = 1.0
    symptom_reporting_bias: float = 1.0
    delirium_susceptibility: float = 0.2
    dvt_susceptibility: float = 0.2
    # Issue #4539: the cardiac reserve a person of the same age without chronic
    # cardiac disease has on average (the mean of the reserve draw at activation).
    # The physiology module turns it into the healthy perfusion reference that
    # tells a chronic perfusion shortfall from the normal spread of reserve.
    # None = not recorded: the patient's own reserve is the reference.
    cardiac_reserve_expected: float | None = None


@dataclass
class BaselineVitals:
    """This person's normal values when healthy."""

    temperature: float = 36.5
    heart_rate: int = 72
    systolic_bp: int = 120
    diastolic_bp: int = 75
    respiratory_rate: int = 16
    spo2: float = 97.5
    # Issue #2988: the age in months a child's heart and respiratory rate were
    # set for (registration, or birth); each visit carries them to the age at
    # that visit, keeping the child's centile. ``None`` for an adult.
    reference_age_months: int | None = None


@dataclass
class Address:
    """Postal address."""

    postal_code: str = ""
    state: str = ""  # US: state, JP: prefecture
    city: str = ""
    line1: str = ""  # street address
    line2: str = ""  # apt/unit
    country: str = "US"


@dataclass
class ContactInfo:
    """Patient contact information."""

    phone_home: str = ""  # household landline
    phone_mobile: str = ""  # personal mobile
    phone_primary: str = ""  # which one to use (home or mobile)
    email: str = ""
    emergency_contact_name: str = ""
    emergency_contact_phone: str = ""
    emergency_contact_relationship: str = ""
    # Issue #3599: the contact's sex ("M"/"F"), the specific v3-RoleCode of the
    # relationship (MTH/FTH/BRO/SIS/SON/DAU/HUSB/WIFE) and the name parts, so
    # the FHIR RelatedPerson carries gender, the role and family/given.
    emergency_contact_sex: str = ""
    emergency_contact_role: str = ""
    emergency_contact_family_name: str = ""
    emergency_contact_given_name: str = ""


@dataclass
class PersonName:
    """Country-appropriate name representation (AD-25)."""

    family_name: str = ""
    given_name: str = ""
    display_name: str = ""
    name_script: str = "en"
    phonetic: str | None = None


@dataclass
class ChronicCondition:
    """A chronic condition of a patient: code and code system, onset date, severity and whether it is controlled."""

    code: str = ""
    system: str = "icd-10-cm"  # code system key (lookup via clinosim.codes)
    onset_date: date | None = None
    severity: str = "mild"
    controlled: bool = True
    severity_score: float = 0.3
    stage: str = ""  # e.g., "CKD G3a", "NYHA II", "HbA1c 7.2%"
    glycemic_control: float | None = None  # E11/E10 only; 1.0=excellent .. 0.0=very poor


@dataclass(frozen=True)
class HomeMedication:
    """A single active home medication with the structured fields the upstream
    YAML actually carries (Issue #452).

    A value: it cannot be changed, so visits, profiles and persons can hold the same one, and a change of
    dose or route is a new one (``dataclasses.replace``).

    Pre-#452, `current_medications` was `list[str]` (drug name only), which
    silently discarded `route` / `frequency` / `dose` at the two producer
    sites (`activator.derive_home_medications` reading
    `chronic_medications.yaml`, and `helpers._deactivate_to_layer1` reading
    the previous encounter's `discharge_prescription.items`). Losing `route`
    was the root of the "PO hardcoded on inhaled and SC drugs" cascade —
    the drug name string was left to carry dose by embedding, which is
    exactly what #442 catches.

    #452 PR 3 retired the reader-side back-compat shims (`__str__`, `lower`,
    `__contains__`): every reader now accesses `.drug_name` / `.route` / etc.
    explicitly.
    """

    drug_name: str = ""  # canonical drug identifier (matches chronic YAML `drug`)
    drug_name_ja: str = ""  # optional JP display (from the drug catalog, Issue #2271)
    route: str = ""  # PO | IV | SC | INH | NEB | ... — validated by #458's clinosim.codes.route.KNOWN_ROUTE_VOCABULARY
    dose: str = ""  # freeform text carried through to Order.dose
    dose_quantity: float | None = None
    dose_unit: str = ""
    frequency: str = ""  # daily | bid | tid | qid | prn
    # Catalog drug id (codes/data/drugs.yaml), resolved from drug_name when
    # the record is created; "" for an uncatalogued drug (Issue #2297).
    drug_id: str = ""
    # Issue #4762: the ISO date a bounded course (a discharge item of ``course: acute``) ends; "" for a
    # medication with no end. The drug is a home medication until that day, is not renewed by a visit,
    # and leaves the list from it on (``medication_timeline.expire_ended_courses``).
    course_end: str = ""
    # Issue #4899: the ISO date a phased regimen ("15mg PO BID x21 days, then 20mg PO daily") began, so a
    # later prescription states the phase in force that day; "" for a regimen with no phases.
    regimen_start: str = ""

    def __post_init__(self) -> None:
        if not self.drug_id and self.drug_name:
            from clinosim.codes.drugs import drug_ref

            object.__setattr__(self, "drug_id", drug_ref(self.drug_name))

    def __deepcopy__(self, memo: dict[int, Any]) -> HomeMedication:
        """A copy of a value is the value."""
        return self


# ``HeldMedication.reason`` of a home medication the discharge prescription
# withheld for renal function (Issue #4331); a protocol hold's reason is the
# holding disease id.
RENAL_HOLD_REASON = "renal"
# ``HeldMedication.reason`` of a home medication the discharge prescription
# held because the stay's final creatinine still met the acute kidney injury
# definition (the AKI course, ``renal/reference_data/aki_response.yaml``;
# Issue #4350).
AKI_HOLD_REASON = "aki"
# The ``when`` vocabulary of a held medication's restart rule (Issue #4350):
# restart at a visit whose creatinine no longer meets the AKI definition
# against the hold's baseline creatinine, or never (the drug stays stopped).
ResumeWhen = Literal["renal_recovered", "never"]
RESUME_WHEN_RENAL_RECOVERED: ResumeWhen = "renal_recovered"
RESUME_WHEN_NEVER: ResumeWhen = "never"
# ``HeldMedication.reason`` of a home medication (metformin) the discharge
# prescription held because the stay's final lactate was at or above the hold
# threshold (``lactate_hold`` of ``renal/reference_data/aki_response.yaml``;
# Issue #4434).
LACTATE_HOLD_REASON = "lactate"
# ``HeldMedication.baseline_creatinine_source``: which creatinine a hold whose
# rule is ``RESUME_WHEN_RENAL_RECOVERED`` carries as its baseline (Issue
# #4433): the patient's usual creatinine (``physiology.engine.baseline_creatinine``)
# or, for a patient without a physiological profile, the stay's lowest one.
BASELINE_CREATININE_USUAL = "usual"
BASELINE_CREATININE_STAY_MINIMUM = "stay_minimum"
# ``HeldMedication.reason`` of a home anticoagulant or antiplatelet the discharge
# prescription left off because an intracranial bleed of the stay held it
# (Issue #4337); no rule restarts it, a follow-up decides.
BLEED_HOLD_REASON = "bleed"
# The reasons whose hold is stated by its logged reason text (``reason_text``),
# not by a disease protocol (Issues #4331, #4337, #4350, #4434).
LOGGED_REASON_HOLD_REASONS: frozenset[str] = frozenset(
    {RENAL_HOLD_REASON, BLEED_HOLD_REASON, AKI_HOLD_REASON, LACTATE_HOLD_REASON}
)


@dataclass
class HeldMedication:
    """A home medication a disease protocol held at a discharge (Issue #4243).

    The discharge prescription replaces the person's current medications, so
    a held drug is not a current medication and no visit renews it; this
    record keeps it on the patient's record instead: the drug with its home
    regimen, the discharge date (``hold_date``), the stay (``encounter_id``)
    and the reason, the disease id whose protocol holds it at discharge
    (``medication_holds`` with ``applies_at_discharge``). While open
    (``hold_end_date`` is ``None``) whether and when to restart it is decided at a
    follow-up visit. ``hold_end_date`` is the day the drug is a current medication
    again and ``outcome`` says how (Issue #4288): ``"resumed"`` when an
    outpatient visit restarted it by the holding protocol's ``resume`` rule
    (``disease.discharge_holds.resumption_due``), ``"prescribed"`` when a
    later discharge prescription carries it, and ``"replaced"`` when it is not
    restarted because the patient takes a drug that must not be combined with it
    (``simulator.held_replacement``, Issue #4764: the drug is then not taken
    again, and ``hold_end_date`` is the day that was decided). ``admission_date`` is the first day
    of the stay, the day the rule counts from (the bleed, for an intracerebral
    hemorrhage). A later year's profile does not derive a drug with an open
    hold again.

    Issue #4331: a home medication the discharge prescription withheld for
    renal function (the insert's clearance limit, ``discharge-renal-withhold``,
    or the renal hold list below the renal function threshold) is the same
    record with the reason ``RENAL_HOLD_REASON`` and the reason the discharge
    logged (``reason_text``, ``reason_text_ja``: the clearance for the insert's
    limit). Its hold ends when a prescription carries the drug because the
    renal rule no longer withholds it: a later discharge prescription
    (``"prescribed"``) or an outpatient renewal that re-evaluates the rule
    with the visit's creatinine (``"resumed"``).

    Issue #4337: a home anticoagulant or antiplatelet the discharge prescription
    left off because an intracranial bleed of the stay held it
    (``discharge-bleed-withhold``) is the same record with the reason
    ``BLEED_HOLD_REASON`` and the logged reason. No rule restarts it (no source
    gives a restart timing after a hemorrhagic transformation); its hold ends
    when a later discharge prescription carries the drug (``"prescribed"``).

    Issue #4350: a home medication held for acute kidney injury (the acute
    kidney injury protocol's holds, or the AKI course's discharge hold with
    the reason ``AKI_HOLD_REASON``) whose restart rule is
    ``RESUME_WHEN_RENAL_RECOVERED`` carries a baseline creatinine
    (``baseline_creatinine``, mg/dL), the baseline the AKI definition is read
    against at a visit; ``resumed_creatinine`` is the visit's creatinine
    (mg/dL) that restarted it. Issue #4433: the baseline is the patient's usual
    creatinine, or the stay's lowest creatinine for a patient without a
    physiological profile; ``baseline_creatinine_source`` says which
    (``BASELINE_CREATININE_USUAL``, ``BASELINE_CREATININE_STAY_MINIMUM``;
    empty without a baseline)."""

    medication: HomeMedication = field(default_factory=HomeMedication)
    hold_date: date | None = None
    encounter_id: str = ""
    reason: str = ""
    hold_end_date: date | None = None
    admission_date: date | None = None
    outcome: str = ""
    reason_text: str = ""
    reason_text_ja: str = ""
    baseline_creatinine: float | None = None
    resumed_creatinine: float | None = None
    baseline_creatinine_source: str = ""


@dataclass
class DischargeState:
    """The acute offsets a patient left a stay with (Issue #4544).

    ``acute_offsets``: per axis with a chronic baseline (physiology
    ``CHRONIC_BASELINE_AXES``), the distance of the value at discharge from
    the patient's chronic baseline, in the worsening direction only.
    ``own_offsets``: the part of it the stay itself added beyond the offset
    carried into it at admission; the largest of these over the person's stays
    caps what a later encounter carries, so offsets do not stack over
    repeated readmissions. Built by ``physiology.discharge_carry``.
    """

    discharge_date: date
    acute_offsets: dict[str, float] = field(default_factory=dict)
    own_offsets: dict[str, float] = field(default_factory=dict)


@dataclass
class OutpatientVisitLedger:
    """Per-patient outpatient bookkeeping carried from one visit to the next.

    Simulator-internal state: it is not part of the CIF patient record (the
    CIF writer drops it), so it lives here only because it must last as long
    as the patient object does.
    """

    # Phase 4d (#1701): ``baseline_only`` follow-up procedures already emitted, by SNOMED.
    baseline_procedures: set[str] = field(default_factory=set)
    # Phase 4e: ``annual`` follow-up procedures, SNOMED -> calendar years emitted.
    annual_procedures: dict[str, set[int]] = field(default_factory=dict)
    # Phase 4f: ``semi_annual`` follow-up procedures, SNOMED -> (year, half) emitted (H1 Jan-Jun, H2 Jul-Dec).
    semi_annual_procedures: dict[str, set[tuple[int, int]]] = field(default_factory=dict)
    # Phase 1 of #1698: specialty visits emitted, as (specialty, year, period slot);
    # the slot is None for annual, 1|2 for semi_annual, 1..4 for quarterly.
    specialty_visits: set[tuple[str, int, int | None]] = field(default_factory=set)
    # Issue #2877 (modules/metabolic/statin_monitoring.py): the last lipid panel of a
    # statin-monitoring visit (date, LDL, the statin taken then as
    # "drug_id dose"), and the statin the clinic last titrated to, with the date.
    lipid_panel_date: date | None = None
    lipid_panel_ldl: float | None = None
    lipid_panel_statin: str = ""
    titrated_statin: HomeMedication | None = None
    statin_change_date: date | None = None
    # Issue #2942: the non-statin add-on (ezetimibe) the clinic started on the
    # measured LDL, with the date.
    lipid_add_on: HomeMedication | None = None
    lipid_add_on_date: date | None = None
    # Issue #3199 (modules/patient/medication_timeline.py): the home
    # medications the patient takes from the end of each encounter on
    # (end datetime, medications after the encounter), in simulation order,
    # and those of the first activated profile — so a later reader (the
    # health-checkup enricher) can take the medications in effect on a day.
    medication_timeline: list[tuple[datetime, tuple[HomeMedication, ...]]] = field(default_factory=list)
    medications_at_activation: tuple[HomeMedication, ...] | None = None
    # Issue #4544: the state of each live discharge of the person, in
    # simulation order (the same objects as ``HospitalizationSummary.
    # discharge_state``); every later encounter starts from the chronic
    # baseline plus the decayed offsets of the last one
    # (``physiology.discharge_carry``).
    discharge_states: list[DischargeState] = field(default_factory=list)
    # Issue #4665 (modules/order/chemo_count_dose.py): the blood-count band of each chemotherapy
    # visit whose dose follows the count, by (regimen, year, ruleset name, cycle, cycle day), so a
    # later day of the cycle reads the band of Day 8 of the same course (cycle numbers restart each
    # year; Issue #4704).
    chemo_count_bands: dict[tuple[str, int, str, int, int], str] = field(default_factory=dict)
    # Issue #4689 (modules/order/chemo_count_dose.py): the dose level of the last dose given in each
    # cycle of a course, by (regimen, year, ruleset name, cycle), so a later cycle starts from the
    # level a toxicity left (the cycle's reductions carry); a day-1 visit whose dose was delayed
    # for a low count (``chemo_day1_delayed``, read by the calendar dispatch that queues the
    # re-check); and the days the cycles of a course have moved by waiting for recovery, by
    # (protocol source, disease, year), so the cycle days still to come follow the moved Day 1.
    chemo_dose_levels: dict[tuple[str, int, str, int], int] = field(default_factory=dict)
    chemo_day1_delayed: bool = False
    chemo_cycle_shift_days: dict[tuple[str, str, int], int] = field(default_factory=dict)
    # Issue #4687 (physiology/chemo_myelosuppression.py): the patient's two standard-normal
    # sensitivity scores (neutrophils, platelets) of a chemotherapy course, by (regimen, year),
    # drawn at the course's first visit so the whole course has one patient's sensitivity.
    chemo_marrow_scores: dict[tuple[str, int], tuple[float, float]] = field(default_factory=dict)
    # Issue #4641: the person's earlier stays (the ``HospitalizationSummary`` entries of
    # ``PersonRecord.hospitalization_history``, in simulation order), so an admission can read what the
    # person's earlier stays hold (archetype-modifier history conditions); a stay is added when it ends.
    hospitalizations: list[Any] = field(default_factory=list)
    # Issue #4759 (modules/drug_safety/hyperkalemia.py): the latest non-hemolyzed potassium
    # (resulted at, mmol/L) of the person's outpatient visits, read by the next visit's renewal.
    last_potassium: tuple[datetime, float] | None = None
    # Issue #4785 (simulator/prescription_supply.py): per drug (``drug_key``), the day the supply of
    # the latest prescription ends and the dose it was written for, so a renewing visit leaves out a
    # drug whose supply still runs past the refill margin.
    prescription_supply: dict[str, tuple[date, str]] = field(default_factory=dict)
    # Issue #4677: the history names (``prior_history_prevalence.yaml``) already decided for the person, so the draw
    # of a name is made once, at the first admission of a patient of its disease.
    prior_history_decided: set[str] = field(default_factory=set)


@dataclass
class PatientProfile:
    """Full Layer 2 clinical profile."""

    patient_id: str = ""
    household_id: str = ""  # carried from Layer 1; links family members (AD-54)
    name: PersonName = field(default_factory=PersonName)
    age: int = 0  # kept for backward compat; derived from date_of_birth in output
    sex: str = "M"
    date_of_birth: date | None = None
    # seed=400 verification: mortality logic in the inpatient
    # simulator (helpers._evaluate_mortality) was firing (74 expired IMP at
    # seed=400) but the flag never propagated to Patient FHIR emit. Setting
    # this at the moment of in-hospital death lets `_fhir_patient` emit
    # `deceasedDateTime` matching the Encounter dischargeDisposition="expired".
    date_of_death: date | None = None
    # Issue #2984: documented time of death (the expired encounter's
    # discharge for an in-hospital death); ``None`` when the death is known
    # by date alone. ``Patient.deceasedDateTime`` emits it when present.
    death_datetime: datetime | None = None
    blood_type: str = "A"
    rh_factor: str = "+"
    height_cm: float = 170.0
    weight_kg: float = 65.0
    bmi: float = 22.5

    address: Address = field(default_factory=Address)
    contact: ContactInfo = field(default_factory=ContactInfo)

    marital_status: str = ""  # "S" | "M" | "D" | "W" | "U" (HL7 v3-MaritalStatus)
    preferred_language: str = ""  # BCP-47 code: "en-US" | "ja-JP"

    employment_status: str = "retired"
    # Occupation category (drives work-related injury risk):
    # "manufacturing" | "construction" | "agriculture" | "healthcare" |
    # "service" | "office" | "transportation" | "education" |
    # "homemaker" | "student" | "retired" | "unemployed" | "other"
    occupation: str = "other"
    insurance_type: str = "NHI_employee"
    # Resident identifier & insurance enrollment (AD-54). Carried from Layer 1.
    # NOTE: identity.national.national_id is for internal use only — output adapters
    # MUST NOT emit it (privacy chokepoint).
    identity: IdentityTimeline | None = None
    race: str = ""  # OMB race category — US only: "white"|"black"|"asian"|"native_american"|"other"
    ethnicity: str = ""  # "hispanic" | "not_hispanic" — US only
    health_literacy: float = 0.7

    chronic_conditions: list[ChronicCondition] = field(default_factory=list)
    # Issue #4644: on maintenance dialysis (copied from ``PersonRecord``); written
    # to the CIF only when true. N18.6 + Z99.2 are emitted for such a patient.
    maintenance_dialysis: bool = False
    # Issue #1699: perinatal-episode codes that do not persist as chronic.
    # Holds Z38.x (liveborn admission dx), P07.x (preterm), P22.x (RDS),
    # P59.x (neonatal jaundice) etc. Populated by
    # ``clinosim.simulator.perinatal._build_newborn_patient`` and
    # downstream readers (narrative birth-history summary, audit) consume
    # it instead of ``chronic_conditions``. FHIR Condition emit does NOT
    # walk this list — Z38 lives on the delivery Encounter.diagnosis;
    # P-chapter codes are perinatal history that survives on the record
    # for narrative lineage but not as active problem-list items.
    perinatal_history: list[ChronicCondition] = field(default_factory=list)
    allergies: list[Allergy] = field(default_factory=list)
    current_medications: list[HomeMedication] = field(default_factory=list)
    # Issue #1066 (drug_safety): per-patient log of medication candidates that
    # were skipped by the contraindication gate. Populated by
    # ``clinosim.modules.patient.activator`` during home-med derivation and by
    # ``clinosim.simulator.medication_pipeline`` during per-encounter emit.
    # NOT emitted into FHIR structured resources — matches real CPOE workflow
    # where blocked orders leave no chart trace. Consumed by narrative context
    # so the physician's avoidance reasoning surfaces in progress notes.
    safety_skip_log: list[SafetySkipEntry] = field(default_factory=list)
    # Issue #433 C1: immutable snapshot of the patient's baseline chronic
    # medications, captured at Layer 1 → Layer 2 activation. `current_medications`
    # is a dynamic view that mutates across encounters (renal-hold at discharge,
    # hospital-started drug propagation, etc.); `baseline_chronic_medications`
    # preserves the original list so that a drug held during an AKI admission
    # can be re-emitted at discharge after renal function recovers, and so that
    # `build_discharge_rx` can distinguish "held this admission" from
    # "chronic drug permanently discontinued". Populated by `activate_patient`
    # as a shallow copy of `current_medications` at activation time; never
    # mutated after that. Empty until the activator runs.
    baseline_chronic_medications: list[HomeMedication] = field(default_factory=list)
    # Issue #4243: the home medications a disease protocol held at a discharge
    # (``PersonRecord.held_medications``, the same entries); written to the
    # CIF only when not empty.
    held_medications: list[HeldMedication] = field(default_factory=list)
    # Issue #4764: the patient id of the mother of a child born during the run
    # (``PersonRecord.mother_person_id``); written to the CIF only when not empty.
    mother_patient_id: str = ""
    smoking_status: str = "never"
    alcohol_use: str = "none"

    physiological_profile: PatientPhysiologicalProfile = field(default_factory=PatientPhysiologicalProfile)
    baseline_vitals: BaselineVitals = field(default_factory=BaselineVitals)
    # META #957 Incr 1: time-boxed lifecycle states (pregnancy for now).
    # Mirrors ``PersonRecord.state_periods`` and is copied through by the
    # patient activator so that FHIR emit adapters (Z37 past-birth marker
    # via ``state_history("pregnancy")``) can read it from the record dict.
    state_periods: list[TemporalStatePeriod] = field(default_factory=list)
    # Phase 1 longitudinal subsystem (Issue #1695): mirror of
    # ``PersonRecord.longitudinal_history`` copied through by
    # ``activate_patient`` so per-encounter lab / stage emit on the
    # simulator side (which only has `patient: PatientProfile`, not
    # `person: PersonRecord`) can look up the year-matched HbA1c
    # latent via ``clinosim.modules.longitudinal.engine.state_at``.
    # The engine's ``state_at`` is duck-typed on ``.longitudinal_history``
    # so both PersonRecord and PatientProfile work as inputs.
    longitudinal_history: list[Any] = field(default_factory=list)
    # Test-only knob of a forced scenario (``patient: {anticoagulant_choice: warfarin}``): the ``drug_id`` of the
    # stroke plan's anticoagulant the stay uses instead of the hash choice. ``None`` (and not written to the CIF)
    # in every other run.
    anticoagulant_choice: str | None = field(default=None, compare=False, repr=False)
    # Outpatient follow-up / specialty visit dedup state (not written to the CIF).
    visit_ledger: OutpatientVisitLedger = field(default_factory=OutpatientVisitLedger, compare=False, repr=False)
    # Issue #3037: the person's chronic onset dates (``PersonRecord.chronic_onset``,
    # shared by every profile of the person; not written to the CIF). A
    # condition an encounter adds to the profile (an implied chronic condition)
    # is dated here once, so every record of the person shows one onset.
    chronic_onset: dict[str, date] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        """Issue #452 PR 1 migration shim: accept legacy `list[str]` fixtures
        for `current_medications` and lift each string into a bare
        `HomeMedication(drug_name=s)`. Remove in PR 3 once all fixtures use
        `HomeMedication` directly."""
        self.current_medications = _normalize_home_medications(self.current_medications)


def _normalize_home_medications(items: list) -> list[HomeMedication]:
    """Accept legacy `list[str]` and current `list[HomeMedication]`. Any
    string is promoted to `HomeMedication(drug_name=s)`. Empty strings and
    Nones are dropped (matches the pre-#452 filter in activator.py:308)."""
    out: list[HomeMedication] = []
    for item in items or []:
        if item is None or item == "":
            continue
        if isinstance(item, HomeMedication):
            out.append(item)
        elif isinstance(item, str):
            out.append(HomeMedication(drug_name=item))
        elif isinstance(item, dict):
            # Rare but has appeared in test fixtures — build from keys.
            out.append(
                HomeMedication(
                    drug_name=str(item.get("drug_name") or item.get("drug") or ""),
                    drug_name_ja=str(item.get("drug_name_ja") or ""),
                    route=str(item.get("route") or ""),
                    dose=str(item.get("dose") or ""),
                    frequency=str(item.get("frequency") or ""),
                )
            )
        else:
            raise TypeError(f"current_medications item must be HomeMedication / str / dict, got {type(item).__name__}")
    return out
