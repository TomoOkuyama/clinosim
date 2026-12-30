"""Clinical state types — physiological state, state changes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

# Deliberately obvious non-real sentinel — replaces the former datetime.now()/
# date.today() default that made byte-diff output depend on wall-clock
# execution time (determinism chain, 2026-07-04). Fields using this default
# are either always overridden by the caller or never read downstream; if
# this value surfaces in real output, that indicates a missing override.
_UNSET_DATETIME = datetime(1970, 1, 1)
_UNSET_DATE = date(1970, 1, 1)


@dataclass
class PhysiologicalState:
    """Snapshot of all hidden state variables at a point in time."""

    state_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    patient_id: str = ""

    inflammation_level: float = 0.03  # 0.0–1.0
    renal_function: float = 1.0  # 0.0–1.0
    # Issue #4542: the patient's chronic renal function (renal reserve and the
    # CKD coupling), set once by initialize_state. renal_function is the value
    # readers see; its distance below this baseline is the acute offset, and a
    # recovery stops at the baseline. None = no baseline recorded (a state not
    # built by initialize_state): recovery is not bounded.
    renal_baseline: float | None = None  # 0.0–1.0
    cardiac_function: float = 1.0  # 0.0–1.0
    hepatic_function: float = 1.0  # 0.0–1.0
    anemia_level: float = 0.0  # 0.0–1.0
    # Issue #4543: the chronic anemia (the anemia of severe CKD), set once by
    # initialize_state; the natural and the coupling recovery stop at it.
    # None = not recorded.
    anemia_baseline: float | None = None  # 0.0–1.0
    # Issue #4674: the person is on maintenance dialysis (set once by
    # initialize_state); the blood count then centres on the registry
    # hemoglobin of treated dialysis patients for either sex.
    on_maintenance_dialysis: bool = False
    coagulation_status: float = 0.0  # 0.0–1.0
    volume_status: float = 0.0  # -1.0–+1.0
    perfusion_status: float = 1.0  # 0.0–1.0
    # Issue #3962: the patient's chronic perfusion (from the chronic cardiac
    # function and volume state, set by initialize_state). Lactate follows the drop
    # of perfusion_status below this baseline, so a stable chronic patient has a
    # normal lactate. 1.0 (the default) = no chronic reduction recorded.
    perfusion_baseline: float = 1.0  # 0.0–1.0
    # Issue #4539: the chronic perfusion a patient of the same age without chronic
    # cardiac disease has (set by initialize_state). The shortfall of
    # perfusion_baseline below it is the chronic hypoperfusion the acute readers do
    # not count again (physiology SPEC "Readers of perfusion_status"). None = no
    # reference recorded (a state not built by initialize_state): no shortfall.
    perfusion_healthy_reference: float | None = None  # 0.0–1.0
    # Issue #3962: the acute perfusion deficit authored by disease onsets, course
    # trajectories and complications (perfusion_status deltas), kept apart so the
    # coupling rule adds it on top of the cardiac / volume perfusion instead of
    # overwriting it. Negative = deficit; recovery deltas shrink it toward 0.
    perfusion_acute_offset: float = 0.0  # -1.0 - 0.0
    ph_status: float = 0.0  # -1.0–+1.0  (acid-base disturbance magnitude; neg = acidemia)
    # Routes the ph_status disturbance between the metabolic (HCO3) and respiratory (pCO2)
    # axes: 0.0 = purely metabolic (e.g. DKA, lactic acidosis, uremia), 1.0 = purely
    # respiratory (e.g. COPD/asthma CO2 retention). Set from the disease scenario's
    # acid_base_type or the patient's chronic respiratory conditions. AD-57.
    respiratory_fraction: float = 0.0  # 0.0–1.0
    # Anion gap axis. Distinct from ph_status (acid-base magnitude) and
    # respiratory_fraction (metabolic vs respiratory routing). Drives the Cl
    # axis only — does NOT mutate pH/HCO3/pCO2 or feed apply_coupling_rules.
    #  0.0 = normal AG (8-12 mEq/L), Cl follows HCO3 1:1 when HCO3 drops
    #        (default healthy and most non-acid-base diseases)
    # +1.0 = high-AG metabolic acidosis (DKA/sepsis/uremia/lactic). Unmeasured
    #        anion (ketone/lactate/SO4/PO4) absorbs the HCO3 deficit, so Cl
    #        stays near normal even with low HCO3.
    # -1.0 = non-AG hyperchloremic acidosis (diarrhea, RTA, saline-induced).
    #        Cl rises 1:1 with HCO3 deficit to maintain electroneutrality.
    anion_gap_status: float = 0.0  # -1.0 to +1.0
    # Acute glycemic state: 0.0 = euglycemia, positive = hyperglycemia (DKA/HHS drives this
    # up, e.g. 0.6 ≈ 300–500 mg/dL), negative = hypoglycemia. Distinct from the chronic
    # diabetes baseline (has_diabetes). Set from the disease scenario. AD-57.
    glucose_status: float = 0.0  # -1.0–+1.0
    sodium_status: float = 0.0  # -1.0–+1.0  (neg = hyponatremia, pos = hypernatremia)
    # Issue #4783: the acute potassium shift not explained by renal function or pH,
    # (+ = efflux out of the cells with insulin deficiency, - = the intracellular
    # shift and kaliuresis of insulin, fluid and acidosis correction in DKA / HHS).
    # 0.0 = no shift; serum K moves by POTASSIUM_STATUS_SCALE per unit.
    potassium_status: float = 0.0  # -1.0–+1.0
    # Issue #4543: the chronic sodium (the dilutional hyponatremia of heart
    # failure and cirrhosis), set once by initialize_state; a delta moving
    # sodium back toward it stops at it (plus the dehydration shift).
    # None = not recorded.
    sodium_baseline: float | None = None  # -1.0–+1.0
    # Issue #2053 axes (0.0 = absent; default contributes nothing to derivations).
    # Sympathetic over-activity (withdrawal, anxiety, hypoglycemia): HR / BP / RR / temp up.
    sympathetic_activation: float = 0.0  # 0.0–1.0
    # Pain intensity (pain score = 10 x pain_level); also adds part of the sympathetic drive.
    pain_level: float = 0.0  # 0.0–1.0
    # Gas-exchange impairment (bronchospasm, V/Q mismatch, shunt): SpO2 down, RR / HR up.
    oxygenation_impairment: float = 0.0  # 0.0–1.0
    # Reduced level of consciousness: >= 0.25 V, >= 0.5 P, >= 0.75 U on AVPU.
    consciousness_impairment: float = 0.0  # 0.0–1.0
    respiratory_depression: float = 0.0  # 0.0–1.0  (opioid / sedative hypoventilation, Issue #2154)
    # Chronic glycemic control for diabetics: 1.0 = excellent (HbA1c ~6%), 0.0 = very poor
    # (HbA1c ~12%). None = non-diabetic. Patient-stable; seeded from the E11 ChronicCondition
    # by initialize_state and NOT moved by acute disease onset (HbA1c is a ~3-month average).
    glycemic_control: float | None = None
    # Issue #3355: the part of the renal-function loss caused by the current
    # perfusion deficit (pre-renal), kept apart from intrinsic injury so it can
    # resolve when perfusion recovers. Already subtracted from renal_function.
    prerenal_loss: float = 0.0  # 0.0 - 0.15
    # Issue #4545: the part of sodium_status caused by the current free-water
    # deficit (dehydration below HYPERNATREMIA_THRESHOLD), a level that follows
    # the deficit. Already added to sodium_status.
    dehydration_sodium_shift: float = 0.0  # 0.0 - 1.0
    # Issue #3830: the share of the kidney failure cleared by the latest renal
    # replacement session (0.0 = none). It lifts the effective renal function and
    # the acid-base balance the potassium, bicarbonate, creatinine and urea are
    # derived from, and wears off day by day (modules/renal/renal_replacement.py).
    dialysis_clearance: float = 0.0  # 0.0 - 1.0


@dataclass
class StateChangeDirective:
    """Instruction to update physiological state variables."""

    effective_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    patient_id: str = ""
    source: str = ""  # "disease_progression" | "treatment_effect" | "complication"
    changes: dict[str, float] = field(default_factory=dict)
    reason: str = ""


@dataclass
class ConditionEvent:
    """What actually happens to the patient (hidden ground truth). AD-28.

    This is the TRUE cause of the patient's condition, which may or may not
    be correctly identified by the clinical process.
    """

    condition_id: str = ""
    # "known_disease" | "mixed" | "unknown" for an illness; for any other visit its kind, for example
    # "ed_visit", "chronic_followup", "vaccination_visit" or "health_checkup".
    condition_type: str = "known_disease"

    # For known_disease / mixed: the actual diseases driving state changes
    ground_truth_diseases: list[str] = field(default_factory=list)

    # For unknown: the symptom pattern without identified cause
    symptom_pattern: str = ""  # "fever_unknown" | "weight_loss" | "malaise"

    # Combined state impact from all causes (applied to physiology)
    state_impacts: dict[str, float] = field(default_factory=dict)

    # Presenting symptoms (what the patient reports)
    presenting_symptoms: list[dict] = field(default_factory=list)

    # Outpatient visits (Issue #3249): the kind of visit the simulator ran
    # ("chronic_followup" | "chemo_visit" | "post_discharge" |
    # "health_screening" | "pediatric_visit") and the condition it was for
    # (the chronic ICD code, the screening / pediatric schedule / encounter
    # condition id, or the index disease of a post-discharge visit). Empty
    # for every other encounter.
    visit_type: str = ""
    visit_condition_id: str = ""
    # Chemotherapy visits (Issue #3568): the 1-based cycle of the regimen's
    # course the visit gives (0 = not a chemotherapy cycle visit).
    chemo_cycle: int = 0


@dataclass
class ClinicalDiagnosis:
    """What the hospital concludes (may differ from ground truth). AD-28.

    This is the diagnosis as recorded in the EHR — the clinical output,
    not the hidden truth. CIF stores ONLY codes; display text is resolved
    at output time via the clinosim.codes module.
    """

    admission_diagnosis_code: str = ""  # ICD at admission (often vague: R50.9, J18.9)
    admission_diagnosis_system: str = "icd-10-cm"  # code system key
    working_diagnoses: list[dict] = field(default_factory=list)  # [{code, day, confidence}]
    discharge_diagnosis_code: str = ""  # ICD at discharge
    discharge_diagnosis_system: str = "icd-10-cm"
    # Issue #3258: the secondary external-cause code of an injury admission
    # (US: ICD-10-CM V00-Y99 with the 7th character); "" when none is recorded.
    external_cause_code: str = ""
    # Issue #3258: further coded secondary diagnoses of the stay, e.g. the
    # extent of a burn (T31.x) beside the principal burn site.
    secondary_diagnosis_codes: list[str] = field(default_factory=list)
    # Issue #3905: a coded complication whose category the stay already carries
    # adds no working diagnosis; it is recorded here with the code that carries
    # it: [{"name": token, "carrying_code": code, "carrier": "stay" | "chronic"
    # | "complication"}].
    carried_complications: list[dict] = field(default_factory=list)

    # Hidden fields (in CIF, not in clinical output)
    diagnosis_correct: bool = True  # does discharge dx match ground truth?
    missed_diagnoses: list[str] = field(default_factory=list)  # ground truth not identified
    overcalled_diagnoses: list[str] = field(default_factory=list)  # diagnosed but not present


@dataclass
class ClinicalDocumentNarrative:
    """Narrative subtree of a ClinicalDocument (AD-65).

    Serialization boundary:
      - Written to cif/narratives/<version>/documents/<enc>/<doc_type>.json
      - NEVER written to structural CIF (cif_writer strips this)
      - Loaded and merged by CIFReader at FHIR emit time.
    """

    text: str = ""
    sections: dict[str, str] = field(default_factory=dict)
    structured: dict = field(default_factory=dict)
    generator: str = "none"
    generator_metadata: dict = field(default_factory=dict)
    generated_at: str = ""
    facts_used: list[str] = field(default_factory=list)


@dataclass
class ClinicalDocument:
    """Two-pass lifecycle (AD-65):
    1. document_enricher (POST_ENCOUNTER) creates stub with narrative=None.
    2. TemplateNarrativePass populates `narrative`.
    3. CIFReader merges structural + narrative before FHIR emit.
    """

    document_id: str = ""
    task_type: str = ""  # LLMTaskType value
    loinc_code: str = ""  # document LOINC (document_type_specs.yaml)
    patient_id: str = ""
    encounter_id: str = ""
    author_practitioner_id: str = ""
    related_procedure_id: str = ""  # set for operative_note / procedure_note
    authored_datetime: str = ""  # ISO 8601
    period_start: str = ""
    period_end: str = ""
    language: str = "en"
    # Issue #343: FHIR R4 ``Attachment.contentType`` has a required
    # binding to IANA Media Types (``urn:ietf:bcp:13``), which lists
    # bare MIME types only (no ``charset`` parameter from the HTTP
    # ``Content-Type`` header). A previous value of ``"text/plain;
    # charset=utf-8"`` fell outside the MimeType value set and
    # produced 23,600 validator errors in v14gen (2026-07-21). The
    # value is now the bare ``"text/plain"``; UTF-8 is the FHIR-wide
    # default so no semantic loss.
    content_type: str = "text/plain"
    format_type: str = ""
    # Neutral nursing shift key ("night" / "day" / "evening") for
    # ``daily_3shift`` documents; empty string for all other
    # frequencies. Metadata only — localised labels (日勤 / 準夜 /
    # 深夜 in JP) are resolved by the narrative generator at render
    # time (AD-30 spirit: no display text in structural CIF).
    shift: str = ""
    # JP-eCheckup health-checkup category. Empty string for every
    # document type except ``HEALTH_CHECKUP_REPORT`` stubs. Values:
    #   ``"occupational"``   → 事業者健診 (sections 01031 / 01032)
    #   ``"specific"``       → 特定健診 (sections 01011 / 01012)
    #   ``"regional_union"`` → 広域連合健診 (sections 01021 / 01022)
    # Selected deterministically by the ``health_checkup`` enricher
    # from the patient's age.
    checkup_type: str = ""
    narrative: ClinicalDocumentNarrative | None = None


@dataclass
class NarrativeVersionManifest:
    """cif/narratives/<version>/manifest.json shape."""

    version_id: str
    generator: str
    generator_config: dict
    generated_at: str
    encounter_count: int
    document_count: int
    document_counts_by_type: dict[str, int]
    doc_types_enabled: list[str]
    languages_used: list[str]
    llm_cost_report: dict
    # chain 1b T3: regex passed via `narrate --patient-filter` ("" =
    # full cohort). Recorded so a partial version is self-describing —
    # `regenerate-goldens` refuses filters, and consumers can detect that a
    # version does not cover the whole cohort.
    patient_filter: str = ""
    # chain 1b adv-1 I-1: True ⇔ patient_filter was set for this run.
    # Cheap partial-version detection for downstream consumers (export
    # guards, tooling) without inspecting the regex string.
    partial: bool = False


@dataclass
class ClinicalImpressionRecord:
    """Daily working diagnosis update(Tier 1 #3 α-min-1).

    FHIR ClinicalImpression resource への source data。
    入院 daily emit、CIFPatientRecord.extensions["clinical_impressions"]
    に格納(AD-55 Module pattern)。
    """

    impression_id: str = ""  # "ci-{enc}-{day}"
    encounter_id: str = ""
    # Issue #821 (N-7): allow datetime so ClinicalImpression.effectiveDateTime
    # can carry time-of-day. `date` is still accepted for backwards compat
    # (audit path synthetic records) and downgrades to date-only in the FHIR
    # builder's `to_fhir_datetime()`.
    date: date | datetime = field(default_factory=lambda: _UNSET_DATE)
    day_index: int = 0
    description: str = ""  # 英語版短い要約(AD-30: CIF は EN が canonical)
    description_ja: str = ""  # 日本語版(JP output で ClinicalImpression.description に注入)
    summary: str = ""  # 詳細
    investigation_refs: list[str] = field(default_factory=list)  # Observation id refs
    finding_refs: list[str] = field(default_factory=list)  # Condition id refs
    prognosis: str = ""
    practitioner_id: str = ""  # 主治医
    # AD-32 snapshot semantics: True only for the current (latest) day of an in-progress
    # encounter. All prior days remain "completed" (clinical picture was fully documented).
    # Drives ClinicalImpression.status "in-progress" vs "completed" in fhir_r4/conditions/clinical_impression.py.
    is_in_progress: bool = False
    # session-88j P1-12: LOINC visit-type code for
    # ClinicalImpression.code (was null for 7,764/7,764 in v14 review).
    # Populated by document/engine.py per encounter phase:
    #   brief admission / admission workup → 34117-2 (H&P)
    #   pre-discharge review               → 18842-5 (Discharge summary)
    #   progress days                      → 11506-3 (Progress note)
    # Empty string ⇒ builder omits `code` (backwards compatible).
    code_loinc: str = ""
    code_loinc_display: str = ""  # English LOINC display of the code (never a translation)
