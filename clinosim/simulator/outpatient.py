"""Outpatient visit simulation."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import numpy as np

from clinosim.age_bands import age_in_years
from clinosim.codes.hl7_encounter import ActPriority, AdmitSource, DischargeDisposition
from clinosim.codes.procedures import country_procedure_code
from clinosim.codes.valuesets import concept_group
from clinosim.countries import lang_for
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_dose_text
from clinosim.locale.i18n import t
from clinosim.locale.loader import (
    chronic_followup_vitals,
    load_ambulatory_visit_length,
    load_chronic_followup,
    order_test_display,
    visit_vitals,
    well_child_vitals,
)
from clinosim.locale.localized import localized
from clinosim.modules.drug_safety.hyperkalemia import (
    POTASSIUM_LAB,
    holds_for_hyperkalemia,
    is_potassium_recheck_due,
    note_potassium,
    potassium_at,
    potassium_resulted_at,
)
from clinosim.modules.encounter.engine import create_inpatient_encounter
from clinosim.modules.metabolic import statin_monitoring
from clinosim.modules.observation.engine import (
    anticoagulation_indication,
    canonical_lab_name,
    determine_flag,
    generate_lab_result,
    get_lab_unit,
    is_qualitative_test,
    lab_panel_components,
)
from clinosim.modules.observation.true_labs import patient_true_labs, relate_egfr_to_creatinine
from clinosim.modules.order.dose_text import phased_dose_on
from clinosim.modules.order.engine import enrich_medication_order
from clinosim.modules.patient.medication_timeline import medications_at_encounter
from clinosim.modules.pediatric.calendar import Presentation, pediatric_presentation
from clinosim.modules.physiology.chemo_myelosuppression import MarrowSuppression
from clinosim.modules.population.condition_mutex import principal_code_for_problem_list
from clinosim.modules.staff.engine import (
    FALLBACK_PHYSICIAN_ID,
    StaffRoster,
    assign_staff,
)
from clinosim.simulator._parameters import load_outpatient_visit
from clinosim.simulator.diagnosis_rules import fallback_visit_code, post_discharge_visit_code, visit_purpose_code
from clinosim.simulator.encounter_setup import (
    attach_orders,
    encounter_diagnosis,
    extend_visit_to_procedures,
    finalize_encounter,
)
from clinosim.simulator.held_replacement import end_as_replaced, replacing_verdict
from clinosim.simulator.medication_pipeline import is_allergy_blocked
from clinosim.simulator.outpatient_oncology import chemo_cycle, radiation_therapy, visit_marrow_suppression
from clinosim.simulator.outpatient_order_timing import outpatient_order_time
from clinosim.simulator.perinatal import epds_screening_cutoff, sample_epds_score
from clinosim.simulator.prescription_supply import note_supply, supply_covers
from clinosim.simulator.sleep_study import sleep_study_result_order
from clinosim.types.clinical import ConditionEvent, PhysiologicalState
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import (
    ACUTE_COURSE,
    Encounter,
    EncounterStatus,
    EncounterType,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
    PrescriptionRecord,
    VitalSignRecord,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile


def _log_pregnancy_substitution(
    patient: PatientProfile,
    encounter: Any,
    original_med: Any,
    substitution_entry: dict,
    visit_date: datetime,
) -> None:
    """Issue #1403: record a pregnancy-driven med substitution on the
    patient's ``safety_skip_log`` so narrative_seed_bundle's Rule 2
    ``considered_but_not_prescribed`` context surface can render the
    swap ("妊娠中のため Amlodipine を Methyldopa に切替 (ACOG 2019)").

    Pre-fix the substitution was silent — the LLM saw only the
    resulting substitute in the Rx list and could either (a) drop
    Methyldopa entirely from A&P, or (b) fabricate Amlodipine as a
    continued chronic med. Both are clinically misleading.

    The verdict shell is synthesized (severity="major",
    rule_id="pregnancy-teratogen") since pregnancy substitution does
    not go through the pair-rule engine.
    """
    from clinosim.modules.drug_safety.verdict import (
        SafetySkipEntry,
        SafetyVerdict,
    )

    # META #1804 Phase 2.c: prefer catalog drug_id when present; fall
    # back to legacy substitute / substitute_ja fields.
    sub_drug_id = str(substitution_entry.get("substitute_drug_id") or "")
    if sub_drug_id:
        from clinosim.codes.drugs import resolve_drug

        _rec = resolve_drug(sub_drug_id)
        substitute = _rec.names.get("en", "") or ""
        substitute_ja = _rec.names.get("ja", "") or substitute
    else:
        substitute = str(substitution_entry.get("substitute") or "")
        substitute_ja = str(substitution_entry.get("substitute_ja") or substitute)
    rationale = substitution_entry.get("rationale") or {}
    rationale_en = localized(rationale, "en") or t("safety_text.pregnancy_substitution", "en")
    rationale_ja = localized(rationale, "ja") or t("safety_text.pregnancy_substitution", "ja")
    verdict = SafetyVerdict(
        severity="major",
        rule_id="pregnancy-teratogen",
        matched_classes=None,
        matched_active_drug="active pregnancy",
        rationale_en=rationale_en,
        rationale_ja=rationale_ja,
        substitution_hint=substitute,
    )
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter.encounter_id,
            candidate_drug=original_med.drug_name or "",
            candidate_drug_ja=original_med.drug_name_ja or original_med.drug_name or "",
            active_conflict=t("safety_text.active_pregnancy", "en"),
            active_conflict_ja=t("safety_text.active_pregnancy", "ja"),
            verdict=verdict,
            substituted_with=substitute or None,
            substituted_with_ja=substitute_ja or None,
            context_hint=rationale_en,
            timestamp=visit_date.isoformat(),
            event_type="substitute",
        )
    )


# Issue #1137 — PHQ-9 / GAD-7 severity-band → score baseline map.
# Each band maps to the midpoint of its clinical score range so the
# cohort distribution spans Kroenke 2001 / Spitzer 2006 reality
# instead of clustering around a single fixed value. The noise
# pipeline (BIOLOGICAL_CV 0.20) then produces a plausible per-visit
# score inside the band.
_PHQ9_BAND_BASELINE: dict[str, float] = {
    "PHQ-9 none": 2.0,  # 0-4 range midpoint
    "PHQ-9 mild": 7.0,  # 5-9
    "PHQ-9 moderate": 12.0,  # 10-14
    "PHQ-9 moderately severe": 17.0,  # 15-19
    "PHQ-9 severe": 23.0,  # 20-27 (midpoint)
}

_GAD7_BAND_BASELINE: dict[str, float] = {
    "GAD-7 minimal": 2.0,  # 0-4
    "GAD-7 mild": 7.0,  # 5-9
    "GAD-7 moderate": 12.0,  # 10-14
    "GAD-7 severe": 18.0,  # 15-21 (midpoint)
}

# Issue #1137 cluster axis 7 — C-SSRS ideation severity (0-5)
# derived from PHQ-9 band. Clinical correlation: Simon 2013
# (Psychiatric Services 64:1195) PHQ-9 item 9 ↔ C-SSRS mapping;
# Posner 2011 (Am J Psychiatry 168:1266) C-SSRS validation.
# PHQ-9 moderately severe / severe cohorts have substantially
# elevated active-ideation rates vs mild/moderate.
_CSSRS_BAND_BASELINE: dict[str, float] = {
    "PHQ-9 none": 0.0,  # no ideation
    "PHQ-9 mild": 0.0,  # no ideation
    "PHQ-9 moderate": 1.0,  # passive wish-to-be-dead
    "PHQ-9 moderately severe": 2.0,  # non-specific active ideation
    "PHQ-9 severe": 3.0,  # active ideation with method, no plan/intent
}


# Issue #3751: the postpartum depression screen (Edinburgh Postnatal Depression
# Scale total score), listed by the Z39 postpartum visit and drawn by
# ``simulator.perinatal.sample_epds_score`` rather than from a baseline.
EPDS_LAB_NAME = "EPDS"


# Dispatch table for ``_mental_health_score_baseline``:
# canonical analyte → (chronic-code prefixes to scan,
# band → baseline map). Adding a fourth score (e.g. PCL-5 for
# PTSD) is a single-row addition here rather than a new elif
# branch in the function body.
_MENTAL_HEALTH_SCORE_CONFIG: dict[str, tuple[tuple[str, ...], dict[str, float]]] = {
    "PHQ-9": (("F32", "F33"), _PHQ9_BAND_BASELINE),
    "GAD-7": (("F41",), _GAD7_BAND_BASELINE),
    "C-SSRS": (("F32", "F33"), _CSSRS_BAND_BASELINE),
}


def _mental_health_score_baseline(canon: str, patient: PatientProfile) -> float | None:
    """Return the severity-conditioned baseline for a PHQ-9 / GAD-7
    / C-SSRS emission.

    Scans ``patient.chronic_conditions`` for an F32 / F33 (PHQ-9,
    C-SSRS) or F41.1 (GAD-7) code that carries a staged severity
    band, then maps the band to its clinical score midpoint.
    Returns ``None`` when the patient has no staged mental-health
    chronic — the caller then falls back to the generic fixed
    baseline.

    The ``.stage`` attribute is populated by the activator's
    ``_generate_stage`` branch for F32 / F33 / F41.1 (Issue #1137
    cluster axis 4, PR #1620). C-SSRS is also keyed on the F32/F33
    PHQ-9 severity band (axis 7) because the Columbia scale is a
    safety-planning instrument administered to F32/F33 cohorts;
    GAD-7 does not drive C-SSRS emission.
    """
    config = _MENTAL_HEALTH_SCORE_CONFIG.get(canon)
    if config is None:
        return None
    prefixes, band_map = config
    for cc in patient.chronic_conditions:
        if not any(cc.code.startswith(p) for p in prefixes):
            continue
        baseline = band_map.get(cc.stage)
        if baseline is not None:
            return float(baseline)
    return None


def _sample_ambulatory_visit_length_minutes(
    visit_type: str,
    country: str,
    rng: np.random.Generator,
    length_key: str = "",
) -> int:
    """Sample an outpatient (AMB) encounter length in minutes (Issue #927).

    Distribution: triangular(min, mode, max), parameters looked up per
    (country, visit_type) from ``locale/<country>/ambulatory_visit_length.yaml``.
    Sample is rounded to the nearest integer minute and clamped to at
    least 1 minute.

    One ``rng.random()`` draw from the visit's ``rng``.

    Implementation note: triangular inverse-CDF uses one ``rng.random()``
    plus one ``math.sqrt``. ``math.sqrt`` is IEEE-754 correctly rounded,
    so the result is bit-identical across CPU architectures without
    needing an ``mpmath`` shim (see ``clinosim/determinism.py`` docstring
    for the transcendental-only rationale).
    """
    cfg = load_ambulatory_visit_length(country)
    # Issue #2870: a screening protocol may have its own length (a
    # colonoscopy with recovery takes longer than an annual exam).
    visit_types = cfg.get("visit_types", {})
    bucket = (visit_types.get(length_key) if length_key else None) or visit_types.get(visit_type) or cfg["default"]
    lo = float(bucket["min"])
    mode = float(bucket["mode"])
    hi = float(bucket["max"])

    u = float(rng.random())
    # Triangular inverse CDF (Devroye 1986, ch. IX.1). One rng.random() +
    # one math.sqrt — no libm transcendentals, so bit-identical across
    # ARM/x86.
    fc = (mode - lo) / (hi - lo) if hi > lo else 0.0
    if u < fc:
        sample = lo + math.sqrt(u * (hi - lo) * (mode - lo))
    else:
        sample = hi - math.sqrt((1.0 - u) * (hi - lo) * (hi - mode))
    minutes = int(round(sample))
    return max(1, minutes)


def _visit_chief_complaint(
    spec: dict,
    chronic_code: str,
    post_discharge_disease: str,
    country: str,
    *,
    home_medications: list,
) -> tuple[str, str | dict]:
    """The visit's chief complaint for ``country``, and the raw (possibly
    bilingual) value it was resolved from (empty when none was authored).

    Issue #3253: a follow-up whose spec names a ``medication_class`` uses
    ``visit_reason_without_medication`` when none of ``home_medications``
    belongs to that class."""
    from clinosim.codes.drugs import medication_matches
    from clinosim.locale.text import resolve_text

    # Build visit reason from YAML spec or disease-specific post-discharge reason
    raw_chief: str | dict = ""  # captured for the JP-side resolution below (Issue #360 G1)
    if spec.get("visit_reason"):
        raw_chief = spec["visit_reason"]
        med_class = spec.get("medication_class")
        if (
            med_class
            and spec.get("visit_reason_without_medication")
            and not any(medication_matches(m, classes=(med_class,)) for m in home_medications)
        ):
            raw_chief = spec["visit_reason_without_medication"]
        chief = resolve_text(raw_chief, lang_for(country))
    elif post_discharge_disease:
        # Look up disease-specific post-discharge reason
        fu = load_chronic_followup()
        disease_fu = fu.get("_post_discharge_by_disease", {}).get(post_discharge_disease, {})
        # Fallback dict (en/ja) — snake_case leak fix (#1182): the previous
        # `f"Post-discharge follow-up: {snake_case}"` string emitted raw
        # `bacterial_pneumonia` into JP chief_complaint. When a disease
        # has no explicit visit_reason in chronic_followup.yaml, fall back
        # to a generic bilingual phrase so JP callers get a JA string.
        raw_chief = disease_fu.get(
            "visit_reason",
            {
                "en": t("encounter_intent.post_discharge_followup", "en"),
                "ja": t("encounter_intent.post_discharge_followup", "ja"),
            },
        )
        chief = resolve_text(raw_chief, lang_for(country))
    else:
        # Try encounter protocol YAML for chief complaint
        try:
            from clinosim.modules.encounter.protocol import load_encounter_condition

            enc_proto = load_encounter_condition(chronic_code)
            raw_chief = enc_proto.get(
                "chief_complaint",
                {
                    "en": t("encounter_intent.followup", "en", code=chronic_code),
                    "ja": t("encounter_intent.followup", "ja", code=chronic_code),
                },
            )
            chief = resolve_text(raw_chief, lang_for(country))
        except FileNotFoundError:
            chief = t("encounter_intent.followup", lang_for(country), code=chronic_code)

    return chief, raw_chief


def _open_visit_encounter(
    patient: PatientProfile,
    visit_type: str,
    visit_date: datetime,
    chief: str,
    raw_chief: str | dict,
    department_id: str,
    country: str,
    rng: np.random.Generator,
    length_key: str = "",
) -> Encounter:
    from clinosim.locale.text import resolve_text

    encounter = create_inpatient_encounter(
        patient.patient_id,
        visit_date,
        chief_complaint=chief,
        department_id=department_id,
        visit_number=0,  # constant — id disambiguated by patient_id + visit_date hash (F1)
    )
    # Issue #360 G1 (iris4h-ai 2026-07-22): store JP chief_complaint alongside
    # so JP FHIR emission has a Japanese fallback for reasonCode.text when
    # ICD-10 code_lookup can't resolve a Japanese display.
    if raw_chief:
        _chief_ja = resolve_text(raw_chief, language="ja")
        _chief_en = resolve_text(raw_chief, language="en")
        if _chief_ja and _chief_ja != _chief_en:
            encounter.chief_complaint_ja = _chief_ja
    encounter.encounter_type = EncounterType.OUTPATIENT
    encounter.status = EncounterStatus.COMPLETED
    # Issue #957: chemo_visit encounters are the oncology service line.
    # Marked here so the document dispatcher (document_enricher, encounter_once
    # branch) can substitute the generic outpatient LOINC 34131-3 for the
    # oncology-appropriate LOINC 34133-9 ("Summary of episode note"). Other
    # visit_types leave service_line empty (no distinguishing service line).
    if visit_type == "chemo_visit":
        encounter.service_line = "oncology"
    # Issue #927: per-visit-type triangular length, drawn from the visit's rng.
    encounter.discharge_datetime = visit_date + timedelta(
        minutes=_sample_ambulatory_visit_length_minutes(visit_type, country, rng, length_key)
    )

    return encounter


def _record_visit_vitals(
    patient: PatientProfile,
    visit_type: str,
    chronic_code: str,
    visit_date: datetime,
    roster: StaffRoster,
    rng: np.random.Generator,
    presentation: Presentation | None = None,
    encounter_id: str = "",
) -> tuple[VitalSignRecord, PhysiologicalState, str]:
    """The visit's vital-sign set, the comorbidity-adjusted state it was
    derived from (reused for labs) and the measuring nurse.

    An acute pediatric visit (``presentation``, Issue #2873) measures its own
    vital set from a state carrying the illness (fever on a febrile visit)."""
    # Vitals (subset depends on visit type and chronic condition). The
    # follow-up set is the condition's `vitals` list in chronic_followup.yaml
    # (Issue #2287); default profile: BP + HR.
    followup_vitals = chronic_followup_vitals(chronic_code)
    if visit_type == "post_discharge":
        # Post-discharge: full vital set
        fields = {"temp", "hr", "bp", "rr", "spo2"}
    elif followup_vitals is not None:
        fields = set(followup_vitals)
    elif (condition_vitals := visit_vitals(chronic_code) if chronic_code else None) is not None:
        # Issue #3464: a vaccination visit records the pre-vaccination check.
        fields = set(condition_vitals)
    elif visit_type in ("health_screening", "protocol_visit"):
        fields = {"temp", "hr", "bp", "rr", "spo2"}
    elif presentation is not None:
        fields = set(presentation.vitals)
    elif visit_type == "pediatric_visit":
        # #760 pass 2 — well-child visits measure growth-chart vitals
        # (temperature + heart rate; weight/height are typed elsewhere on
        # the patient record). No spo2 in a well-child visit; a child aged 3 or
        # over also has the blood pressure and respiratory rate measured
        # (Issue #3653, `_well_child_vitals` of chronic_followup.yaml).
        from clinosim.modules.observation.pediatric_ranges import age_in_completed_months as _age_months

        months = _age_months(patient.date_of_birth, visit_date)
        fields = set(well_child_vitals(chronic_code, None if months is None else months // 12) or {"temp", "hr"})
    else:
        fields = {"hr", "bp"}

    # Vitals — physiology-driven via the same derivation path as inpatient/ED (AD-57):
    # true values from the comorbidity-adjusted state, then measurement noise. The
    # measured subset (`fields`) still depends on visit type / chronic condition.
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
    from clinosim.modules.physiology._vital_signs_thresholds import PAIN_SCORE_SCALE
    from clinosim.modules.physiology.discharge_carry import carry_discharge_state
    from clinosim.modules.physiology.engine import (
        apply_disease_onset,
        derive_observed_vitals,
        initialize_state,
    )

    baseline = patient.baseline_vitals
    _state = initialize_state(patient.physiological_profile, patient.chronic_conditions, patient.patient_id)
    # The acute offsets left from the patient's last discharge, decayed (Issue #4544).
    carry_discharge_state(_state, patient, visit_date)
    _state.state_datetime = visit_date
    if presentation is not None:
        # The fever is a stateless function of the encounter id (re-derived by the visit's note).
        _state = apply_disease_onset(_state, presentation.visit_state(encounter_id), presentation.state_impact)
    vit_time = visit_date + timedelta(minutes=load_outpatient_visit().vital_signs_offset_minutes)
    raw = derive_observed_vitals(
        _state,
        baseline,
        vit_time,
        rng,
        age_months=age_in_completed_months(patient.date_of_birth, vit_time),
        # A URI / otitis fever does not involve the lung (Issue #2987).
        pulmonary_inflammation=presentation is None or presentation.pulmonary_involvement,
    )
    opd_nurse_id = assign_staff("medication_administration", "primary_care", roster, rng).get("administering_nurse", "")
    vital = VitalSignRecord(
        recorded_datetime=vit_time,
        temperature_celsius=round(raw["temperature"], 1) if "temp" in fields else None,
        heart_rate=int(round(raw["heart_rate"])) if "hr" in fields else None,
        systolic_bp=int(round(raw["systolic_bp"])) if "bp" in fields else None,
        diastolic_bp=int(round(raw["diastolic_bp"])) if "bp" in fields else None,
        respiratory_rate=int(round(raw["respiratory_rate"])) if "rr" in fields else None,
        spo2=round(raw["spo2"], 1) if "spo2" in fields else None,
        # Chronic pain (e.g. osteoarthritis) is scored at the visit (Issue #2061).
        pain_score=int(round(_state.pain_level * PAIN_SCORE_SCALE)) if _state.pain_level else None,
        consciousness_level="",  # not assessed at clinic visits (Issue #2081)
        measured_by=opd_nurse_id,
        data_source="manual",
    )

    return vital, _state, opd_nurse_id


def _lab_result_offset(spec: dict) -> timedelta:
    """When the visit's labs are reported after the arrival: hours later, or (a
    cytotoxic chemotherapy cycle, whose blood count comes before the drugs,
    Issue #3568) the regimen's ``pretreatment.result_minutes``."""
    minutes = (spec.get("pretreatment") or {}).get("result_minutes")
    return (
        timedelta(minutes=float(minutes))
        if minutes
        else timedelta(hours=load_outpatient_visit().lab_result_offset_hours)
    )


def _visit_true_labs(
    patient: PatientProfile,
    state: PhysiologicalState,
    visit_date: datetime,
    marrow_suppression: MarrowSuppression | None = None,
) -> dict[str, float]:
    """The true lab values of ``patient`` at an outpatient visit (draws no
    randomness): the visit's labs and a visit drug's lab condition (Issue
    #4655) read the same values. ``marrow_suppression`` is a chemotherapy
    visit's effect on its blood count (Issue #4687)."""
    from clinosim.modules.physiology.engine import (
        medication_flags_from_context,
        scenario_flags_from_protocol,
    )

    # J5 (Phase 2a): outpatient follow-ups carry no acute scenario flag by
    # design — causes_vte / causes_myocardial_injury describe acute events
    # (ED / inpatient presentations), not chronic-disease monitoring visits.
    # Explicit None makes the intent visible and pins the contract.
    # Phase 2b (2026-06-24): medication flags merged. Outpatient = chronic-
    # context only — medication_orders=None / current_day=None so only the
    # chronic warfarin detection runs (post-PE/DVT/embolic-CI on chronic AC).
    flags = {
        **scenario_flags_from_protocol(None),
        **medication_flags_from_context(patient),
        "marrow_suppression": marrow_suppression,
    }
    return patient_true_labs(state, patient, visit_date, flags)


def _result_followup_labs(
    patient: PatientProfile,
    spec: dict,
    encounter: Encounter,
    visit_date: datetime,
    state: PhysiologicalState,
    lab_tech_id: str,
    country: str,
    rng: np.random.Generator,
    screening: bool = False,
) -> tuple[list[Order], list[OrderResult]]:
    orders: list[Order] = []
    lab_results: list[OrderResult] = []

    # Labs (if specified in followup schedule).
    # Comorbidity-aware true values via the same physiology path as inpatient (AD-57);
    # reuses the state the vitals were derived from.
    from clinosim.modules.observation.engine import BASELINE_LAB_NORMALS

    # Issue #4687: a chemotherapy visit's blood count carries its cycle day's marrow suppression.
    marrow = visit_marrow_suppression(patient, spec, visit_date.year, rng)
    _true_labs = _visit_true_labs(patient, state, visit_date, marrow)
    # Reference-normal fallback for analytes physiology doesn't model (HbA1c, WBC, CRP, etc.
    # are physiology-modeled and resolve via _true_labs first). DET-6 single source.
    baseline_values = BASELINE_LAB_NORMALS
    lab_tests = spec.get("labs", [])
    # Issue #2870: a panel (e.g. "Lipid") is ordered as its component labs,
    # grouped under the panel; a screening visit's orders say so.
    intent_key = "encounter_intent.screening_workup" if screening else "encounter_intent.outpatient_followup"
    lab_items: list[tuple[str, str, str]] = []
    for i, name in enumerate(lab_tests):
        components = lab_panel_components(name)
        if components:
            panel = canonical_lab_name(name)
            lab_items.extend((f"OPD-L{i:02d}-{comp}", comp, panel) for comp in components)
        else:
            lab_items.append((f"OPD-L{i:02d}", name, ""))

    for order_suffix, test_name, panel_key in lab_items:
        # Skip non-quantitative diagnostics (e.g. ECG) misfiled under labs — they are
        # not lab analytes and must not get a fabricated value (AD-57 cleanup).
        # Qualitative tests (urinalysis, ...) have no numeric baseline but are
        # real results (Issue #2138 in the ED; Issue #2527 here).
        canon = canonical_lab_name(test_name)
        if canon not in _true_labs and canon not in baseline_values and not is_qualitative_test(canon):
            continue
        order_id = f"ORD-{encounter.encounter_id}-{order_suffix}"
        # Issue #3751: the postpartum depression screen is an instrument score
        # drawn from the visit's generator, not a measured value with lab noise; a
        # country without a configured screen records none.
        epds_score = sample_epds_score(country, rng) if canon == EPDS_LAB_NAME else None
        if canon == EPDS_LAB_NAME and epds_score is None:
            continue
        order = Order(
            order_id=order_id,
            patient_id=patient.patient_id,
            order_type=OrderType.LAB,
            display_name=test_name,
            urgency="routine",
            clinical_intent=t(intent_key, "en", test=test_name),
            # Issue #871: JA display for the JP `reasonCode.text` emit path.
            # `test_name` is the analyte name (e.g. "Creatinine") — kept as-is
            # so consumers can still string-match; the shell is translated.
            clinical_intent_ja=t(intent_key, "ja", test=order_test_display(test_name, "ja")),
            ordered_datetime=outpatient_order_time(visit_date, encounter.discharge_datetime),
            ordered_by=encounter.attending_physician_id,
            status=OrderStatus.PLACED,
            panel_key=panel_key,
        )
        orders.append(order)

        # Comorbidity-aware true value: physiology if modeled, else baseline normal.
        true_val = _true_labs.get(canon, baseline_values.get(canon, 1.0))
        # Issue #1137 — mental-health cluster axis 5: PHQ-9 / GAD-7
        # scores are severity-conditioned, not fixed. If the patient
        # carries a staged mental-health chronic condition, derive
        # the baseline from the band midpoint so cohort distributions
        # span clinical reality (Kroenke 2001 / Spitzer 2006 bands)
        # rather than clustering around a single fixed value. See
        # ``_mental_health_score_baseline`` below.
        if canon in ("PHQ-9", "GAD-7", "C-SSRS"):
            band_baseline = _mental_health_score_baseline(canon, patient)
            if band_baseline is not None:
                true_val = band_baseline
        observed = generate_lab_result(canon, true_val, rng)
        # Issue #4372: outside a stay the chronic condition names the indication.
        flag = determine_flag(
            canon,
            observed,
            sex=patient.sex,
            country=country,
            medications=patient.current_medications,
            age=patient.age,
            indication=anticoagulation_indication(chronic_conditions=patient.chronic_conditions),
        )
        if epds_score is not None:
            # A positive screen (the country's cutoff) is flagged H.
            observed = float(epds_score)
            flag = "H" if epds_score >= int(epds_screening_cutoff(country) or 0) else None
        result = OrderResult(
            result_datetime=visit_date + _lab_result_offset(spec),
            performed_by=lab_tech_id,
            lab_name=canon,
            value=observed,
            unit=get_lab_unit(canon),
            flag=flag,
        )
        order.result = result
        order.status = OrderStatus.RESULTED
        lab_results.append(result)

    # Issue #3019: an eGFR is the equation on the creatinine drawn with it.
    dropped = {id(r) for r in relate_egfr_to_creatinine(orders, patient, country)}
    return orders, [r for r in lab_results if id(r) not in dropped]


def _resume_held_medications(
    patient: PatientProfile,
    encounter: Encounter,
    visit_date: datetime,
    lab_results: Sequence[OrderResult],
    country: str,
    decided_at: datetime | None = None,
) -> list[Any]:
    """Issue #4288: restart each held home medication whose restart is due at
    this visit (``disease.discharge_holds.resumption_due``, the holding
    protocol's ``resume`` rule): the drug with its home regimen becomes a
    current medication again, so the renewal prescription carries it, and the
    hold ends on the visit day with the outcome ``resumed``. A drug that must
    not be combined with one the patient takes now is not restarted: the hold
    ends with the outcome ``replaced`` (``held_replacement``, Issue #4764). A drug the
    patient's active allergies rule out, or one whose class
    (``held_drug_keys``) the patient takes already, is not restarted (the
    hold stays open).

    Issue #4350: a rule on renal recovery (``when: renal_recovered``, the holds
    of an acute kidney injury) reads the visit's creatinine
    (``_visit_creatinine``); the restart also needs the discharge's renal rules
    not to withhold the drug at this visit (``_renal_rule_at_visit``, whose
    dose, lowered by a clearance band, becomes the restarted dose), and the
    hold records the creatinine (``resumed_creatinine``).

    Issue #4435: the decision is made at ``decided_at`` (default: when the
    visit's creatinine is reported, ``_visit_creatinine_result_time``) and reads
    only a creatinine resulted by then. Returns the restarted medications.
    Draws nothing."""
    import dataclasses

    from clinosim.codes.drugs import drug_key
    from clinosim.modules import drug_safety
    from clinosim.modules.disease.discharge_holds import held_drug_keys, is_resumption_due, resume_rule
    from clinosim.types.patient import RESUME_WHEN_RENAL_RECOVERED

    day = visit_date.date()
    if decided_at is None:
        decided_at = _visit_creatinine_result_time(visit_date, lab_results)
    creatinine = _visit_creatinine(lab_results, decided_at)
    restarted: list[Any] = []
    for hold in patient.held_medications:
        if not is_resumption_due(hold, day, patient.chronic_conditions, creatinine=creatinine):
            continue
        med = hold.medication
        rule = resume_rule(hold)
        renal = rule is not None and rule.when == RESUME_WHEN_RENAL_RECOVERED
        dose = med.dose
        if renal:
            verdict = _renal_rule_at_visit(med, patient, encounter, visit_date, lab_results, country, decided_at)
            if verdict is None or verdict[0]:
                count("held_medication.resume.renal_rule_withholds")
                continue
            dose = verdict[1]
        if drug_safety.allergy_skip_verdict(med.drug_name, list(patient.allergies or [])) is not None:
            count("held_medication.resume.allergy_blocked")
            continue
        if drug_safety.pregnancy_skip_verdict(med.drug_name, patient, visit_date) is not None:
            count("held_medication.resume.pregnancy_blocked")  # Issue #5083
            continue
        taking = {drug_key(m.drug_name) for m in patient.current_medications if m.drug_name}
        if held_drug_keys(hold) & taking:
            # Another drug of the held class is taken already: no second one.
            count("held_medication.resume.class_already_taken")
            continue
        if (other := replacing_verdict(med.drug_name, patient.current_medications)) is not None:
            end_as_replaced(hold, other, patient, encounter.encounter_id, decided_at)  # Issue #4764
            continue
        restarted.append(dataclasses.replace(med, dose=dose))
        patient.current_medications = [*patient.current_medications, restarted[-1]]
        hold.hold_end_date = day
        hold.outcome = "resumed"
        if renal:
            hold.resumed_creatinine = creatinine
            count("held_medication.resumed.renal_recovered")
        count("held_medication.resumed")
    return restarted


def _visit_creatinine_result_time(visit_date: datetime, lab_results: Sequence[OrderResult]) -> datetime:
    """When the visit's creatinine is reported (``aki_response.yaml``
    ``creatinine_lab``; the latest when there are several): ``visit_date``
    plus the visit's lab turnaround, the earliest time a decision that reads it
    can be made (Issue #4435). ``visit_date`` for a visit without one."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    lab = load_aki_response_rules().creatinine_lab
    times = [
        r.result_datetime
        for r in lab_results
        if r.lab_name == lab and isinstance(r.value, (int, float)) and r.result_datetime is not None
    ]
    return max([visit_date, *times])


def _visit_creatinine(lab_results: Sequence[OrderResult], decided_at: datetime) -> float | None:
    """The creatinine (``aki_response.yaml`` ``creatinine_lab``, mg/dL) the
    visit had resulted by ``decided_at``, the latest when there are several;
    ``None`` without one (Issue #4435: a result reported after the decision is
    not read, and no later result stands in). The one creatinine both
    visit-time re-evaluations of a held medication read (``_renal_rule_at_visit``,
    Issue #4331; the renal recovery of an acute kidney injury hold, Issue
    #4350)."""
    from clinosim.modules.renal.renal_antibiotic_dose import creatinine_resulted_by

    return creatinine_resulted_by(lab_results, decided_at)


def _renal_rule_at_visit(
    med: Any,
    patient: PatientProfile,
    encounter: Encounter,
    visit_date: datetime,
    lab_results: Sequence[OrderResult],
    country: str,
    decided_at: datetime | None = None,
) -> tuple[bool, str] | None:
    """Issue #4331: the discharge's renal rules for the held home medication
    ``med``, re-evaluated with the visit's own creatinine: ``None`` when the
    visit had resulted no creatinine by ``decided_at`` (default: when the
    visit's creatinine is reported; Issue #4435: no later result stands in) or
    the value a rule reads cannot be computed, else
    ``(withheld, dose)``. The insert's clearance limit
    (``renal.oral_band_decision``, the oral discharge band of the drug in
    ``country``) reads the Cockcroft-Gault clearance of the visit's creatinine
    (``renal.creatinine_clearance``, the weight charted on the visit) and may
    lower the dose; a drug of the renal hold list (``discharge_rx.renal_hold_drugs``)
    is decided by ``drug_safety.renal_list_hold`` as the discharge decides it
    (Issues #4394, #4548): the label's limit at the eGFR or the clearance of
    the visit's creatinine, as the label states it; the visit's unitless renal
    state is not read. Draws nothing."""
    from clinosim.codes.drugs import drug_key
    from clinosim.modules.drug_safety.admission_holds import has_renal_list_hold, renal_hold_limit
    from clinosim.modules.order.engine import parse_dose_string
    from clinosim.modules.renal.renal_antibiotic_dose import (
        clearance_of_creatinine,
        estimated_gfr_of_creatinine,
        has_oral_band,
        is_on_maintenance_dialysis,
        oral_band_decision,
        treats_venous_thromboembolism,
    )
    from clinosim.simulator.discharge_rx import renal_hold_drugs

    if decided_at is None:
        decided_at = _visit_creatinine_result_time(visit_date, lab_results)
    creatinine = _visit_creatinine(lab_results, decided_at)
    if not country or creatinine is None:
        return None
    key = med.drug_id or drug_key(med.drug_name)
    dose = str(med.dose or "")
    banded = has_oral_band(key, country)
    listed = key in renal_hold_drugs()
    crcl = (
        clearance_of_creatinine(patient, encounter.encounter_id, visit_date, creatinine, country)
        if banded or listed
        else None
    )
    if banded:
        if crcl is None:
            return None
        per_day = parse_dose_string(f"{dose} {med.frequency or ''}".strip()).get("frequency_per_day")
        decision = oral_band_decision(
            key,
            country,
            dose,
            per_day,
            crcl,
            vte=treats_venous_thromboembolism(patient),
            dialysis=is_on_maintenance_dialysis(patient),
        )
        if decision is not None and decision.withhold:
            return True, dose
        if decision is not None:
            dose = decision.dose
    if listed:
        limit = renal_hold_limit(key, country)
        values = {
            "crcl": crcl,
            "egfr": (
                estimated_gfr_of_creatinine(patient, visit_date, creatinine, country)
                if limit is not None and limit[0] == "egfr"
                else None
            ),
        }
        if limit is not None and values[limit[0]] is None:
            # The visit cannot judge the label's value: the hold stays open.
            return None
        if has_renal_list_hold(key, country, values.__getitem__):
            return True, dose
    return False, dose


def _restart_renal_holds(
    patient: PatientProfile,
    encounter: Encounter,
    visit_date: datetime,
    lab_results: Sequence[OrderResult],
    country: str,
    decided_at: datetime | None = None,
) -> list[Any]:
    """Issue #4331: end each open renal hold (``RENAL_HOLD_REASON``) whose
    drug the discharge's renal rules no longer withhold at this visit
    (``_renal_rule_at_visit``): the drug becomes a current medication again
    with its home regimen (the dose the clearance band gives, when it lowers
    it), so the renewal prescription carries it, and the hold ends on the
    visit day with the outcome ``resumed``. A visit without a creatinine, a
    drug the rules still withhold, or one the patient's active allergies rule
    out keeps the hold open. The decision is made at ``decided_at`` and reads
    only a creatinine resulted by then (Issue #4435). Returns the restarted
    medications. Draws nothing."""
    import dataclasses

    from clinosim.modules import drug_safety
    from clinosim.types.patient import RENAL_HOLD_REASON

    day = visit_date.date()
    if decided_at is None:
        decided_at = _visit_creatinine_result_time(visit_date, lab_results)
    restarted: list[Any] = []
    for hold in patient.held_medications:
        if hold.hold_end_date is not None or hold.reason != RENAL_HOLD_REASON:
            continue
        med = hold.medication
        verdict = _renal_rule_at_visit(med, patient, encounter, visit_date, lab_results, country, decided_at)
        if verdict is None:
            count("held_medication.renal.not_evaluated")
            continue
        withheld, dose = verdict
        if withheld:
            count("held_medication.renal.still_withheld")
            continue
        if drug_safety.allergy_skip_verdict(med.drug_name, list(patient.allergies or [])) is not None:
            count("held_medication.resume.allergy_blocked")
            continue
        if drug_safety.pregnancy_skip_verdict(med.drug_name, patient, visit_date) is not None:
            count("held_medication.resume.pregnancy_blocked")  # Issue #5083
            continue
        if (other := replacing_verdict(med.drug_name, patient.current_medications)) is not None:
            end_as_replaced(hold, other, patient, encounter.encounter_id, decided_at)  # Issue #4764
            continue
        restarted.append(dataclasses.replace(med, dose=dose))
        patient.current_medications = [*patient.current_medications, restarted[-1]]
        hold.hold_end_date = day
        hold.outcome = "resumed"
        count("held_medication.renal.resumed")
    return restarted


def _is_held_for_potassium(drug_name: str, potassium: float | None) -> bool:
    """Issue #4759: True when the renewal leaves ``drug_name`` out because the
    patient's last potassium is at or above the inpatient response's threshold
    (``hyperkalemia_response.yaml``: the ``hold_classes`` — ACE inhibitors,
    ARBs, potassium-sparing diuretics). The drug stays a current medication;
    the visit rechecks the potassium and the renewal resumes once it is below
    the threshold."""
    from clinosim.modules.drug_safety.hyperkalemia import holds_outpatient_renewal

    if not holds_outpatient_renewal(drug_name, potassium):
        return False
    count("outpatient_hyperkalemia.renewal_held")
    return True


def _renewal_prescription(
    patient: PatientProfile,
    spec: dict,
    encounter: Encounter,
    visit_date: datetime,
    *,
    lab_results: Sequence[OrderResult],
    country: str,
    post_discharge: bool,
) -> PrescriptionRecord | None:
    """The visit's renewal prescription. Before it is built, the held home
    medications due for a restart become current medications again: by the
    holding protocol's rule (``_resume_held_medications``, Issue #4288) and,
    for a renal hold, when the visit's creatinine (``lab_results``) no longer
    meets the renal rule that withheld the drug in ``country`` (``_restart_renal_holds``,
    Issue #4331).

    Issue #4350: the held medications are re-evaluated at a visit that renews
    prescriptions and at the post-discharge visit (``post_discharge``), the
    creatinine recheck the discharge instruction announces after an acute
    kidney injury. A post-discharge visit that restarts a drug renews the
    prescription (the current medications with the restarted drug); one that
    restarts nothing writes none, as before.

    Issue #4435: a restart reads the visit's creatinine, which is reported after
    the arrival (``_lab_result_offset``), so the decision is made when it is
    reported (``_visit_creatinine_result_time``) and a prescription that carries
    a restarted drug is issued then, not at ``visit_date``: it never reads a
    result that does not yet exist. A renewal that restarts nothing keeps
    ``visit_date``."""
    visit_values = load_outpatient_visit()
    from clinosim.modules import drug_safety

    # Prescription renewal.
    # Issue #452 PR 2: `patient.current_medications` is `list[HomeMedication]`
    # (introduced in PR #498). Thread `route` / `dose` / `frequency` through
    # from the HomeMedication into the prescription item so downstream FHIR
    # emits a correct `route.coding` for inhaled (Tiotropium/Salbutamol/ICS
    # inhalers) and subcutaneous (Sliding scale insulin) drugs — before this
    # PR both types silently landed with an empty route (100% of outpatient
    # rxopd-* MedicationRequest at JP p=200 seed=42).
    rx = None
    renews = bool(spec.get("prescriptions_renewed"))
    issued_at = visit_date
    if renews or post_discharge:
        decided_at = _visit_creatinine_result_time(visit_date, lab_results)
        restarted = [
            *_resume_held_medications(patient, encounter, visit_date, lab_results, country, decided_at),
            *_restart_renal_holds(patient, encounter, visit_date, lab_results, country, decided_at),
        ]
        renews = renews or bool(restarted)
        if restarted:
            issued_at = decided_at
    if renews and any(holds_for_hyperkalemia(med.drug_name) for med in patient.current_medications if med.drug_name):
        # Issue #4873: a renewal that carries a potassium-raising drug is written once the visit's own
        # potassium is resulted, and reads it; a renewal without one does not wait for it.
        k_resulted = potassium_resulted_at(lab_results)
        if k_resulted is not None:
            issued_at = max(issued_at, k_resulted)
    potassium = potassium_at(patient, lab_results, issued_at)
    if renews and patient.current_medications:
        # Issue #452 PR 3: readers now access `HomeMedication.drug_name` directly.
        # The `_normalize_home_medications` shim previously called here (PR 2)
        # is retired — every writer of `current_medications` (activator +
        # helpers) now emits `HomeMedication` instances, and the __post_init__
        # shim on the two container types still handles fixture-time
        # `list[str]` construction. Attribute-assigned test fixtures were
        # migrated to `HomeMedication(drug_name=...)` in this PR.
        #
        # Issue #1321 (META #1392 Cluster A part 5): pregnancy-safe
        # substitution. When the patient is currently in an active
        # pregnancy ``TemporalStatePeriod`` at the visit date and the
        # chronic med matches ``pregnancy_substitutions.yaml``, the
        # substitute drug is emitted in place of the original for the
        # duration of the pregnancy period (post-Z39 postpartum reverts
        # automatically because the substitution is applied per-visit,
        # not persisted to ``patient.current_medications``). ACOG 2019
        # first-line pregnancy HTN targets Methyldopa.
        from clinosim.locale.loader import load_pregnancy_substitutions

        _preg_subs = load_pregnancy_substitutions()
        # ``is_active_at`` expects ``datetime.date``; ``visit_date`` is a
        # ``datetime`` in the outpatient signature, hence the ``.date()``.
        _visit_day = visit_date.date() if hasattr(visit_date, "date") else visit_date
        _in_pregnancy = _preg_subs and any(
            getattr(p, "state_type", "") == "pregnancy" and p.is_active_at(_visit_day)
            for p in getattr(patient, "state_periods", []) or []
        )

        def _pregnancy_blocks(drug_name: str) -> bool:
            return drug_safety.pregnancy_skip_verdict(drug_name, patient, visit_date) is not None

        def _apply_pregnancy_substitution(med: Any) -> dict:
            entry = _preg_subs.get(med.drug_name) if _in_pregnancy else None
            if entry:
                # Issue #1403: log the silent swap so the narrative
                # `considered_but_not_prescribed` context surface can
                # narrate "妊娠中のため Amlodipine を Methyldopa に切替".
                # ACOG 2019 first-line pregnancy HTN.
                _log_pregnancy_substitution(patient, encounter, med, entry, visit_date)
                # META #1804 Phase 2.c: prefer the catalog's resolve_drug
                # when the entry carries substitute_drug_id; fall back to
                # the legacy substitute / substitute_ja fields for
                # hand-crafted / not-yet-migrated entries. The catalog is
                # the display SoT.
                sub_drug_id = str(entry.get("substitute_drug_id") or "")
                if sub_drug_id:
                    from clinosim.codes.drugs import resolve_drug

                    _rec = resolve_drug(sub_drug_id)
                    sub_en = _rec.names.get("en", "") or med.drug_name
                    sub_ja = _rec.names.get("ja", "") or sub_en
                else:
                    sub_en = str(entry.get("substitute") or med.drug_name)
                    sub_ja = str(entry.get("substitute_ja") or med.drug_name_ja)
                return {
                    "drug_name": sub_en,
                    "drug_name_ja": sub_ja,
                    "dose": str(entry.get("dose") or med.dose),
                    "route": str(entry.get("route") or med.route),
                    "frequency": str(entry.get("frequency") or med.frequency),
                    "duration_days": visit_values.prescription_duration_days,
                }
            left = _course_days_left(med, visit_date)
            return {
                "drug_name": med.drug_name,
                "drug_name_ja": med.drug_name_ja,
                "dose": phased_dose_on(med.dose, med.regimen_start, visit_date.date()),
                "route": med.route,
                "frequency": med.frequency,
                # Issue #4762: a bounded course is renewed for the supply, never past its end.
                "duration_days": visit_values.prescription_duration_days
                if left is None
                else min(visit_values.prescription_duration_days, left),
                **({"course": ACUTE_COURSE, "course_end": med.course_end} if left is not None else {}),
            }

        # Issue #1318: PRN inhalers (Salbutamol, other SABAs) + other PRN
        # rescue meds are NOT refilled at every routine follow-up visit.
        # A real Salbutamol pMDI canister lasts 200 puffs (~2-3 months of
        # 4-8 puffs/day PRN wheeze use); real refill cadence is 1-4/year
        # via a standalone refill request, not per-visit renewal. Pre-fix
        # the outpatient renewal loop emitted a fresh community-category
        # MR for every PRN med at every visit — 14 Salbutamol MRs/year
        # for top-user COPD patients on JP p=500 s=356. Filter drops
        # anything the chronic-med YAML flags ``frequency: "prn"``. The
        # med stays on ``patient.current_medications`` and continues to
        # surface as a home-med marker in inpatient admission orders /
        # discharge Rx / narrative — only the routine per-visit refill
        # stops firing.
        def _is_prn(med: Any) -> bool:
            # Issue #2613: any as-needed frequency, as the prescription timing
            # reads it; the note's medication comparison shares the predicate
            # (Issue #3878).
            from clinosim.modules.order.frequency import is_as_needed_frequency

            return is_as_needed_frequency(getattr(med, "frequency", ""))

        rx = PrescriptionRecord(
            prescription_id=f"RX-{patient.patient_id}-OPD",
            prescriber_id=encounter.attending_physician_id,
            issue_datetime=issued_at,
            # Issue #2710: two pregnancy-unsafe drugs substituted by the same
            # drug (Methyldopa) are one item.
            items=unique_items_by_drug(
                [
                    _apply_pregnancy_substitution(med)
                    for med in patient.current_medications
                    if not _is_prn(med)
                    # Issue #4762: a visit renews a bounded course only inside it.
                    and _course_days_left(med, visit_date) != 0
                    # Issue #4785: a drug whose supply runs past the refill margin is reviewed, not renewed.
                    and not supply_covers(patient.visit_ledger, med.drug_name, med.dose, visit_date.date())
                    and not _is_held_for_potassium(med.drug_name, potassium)
                    # Issue #5083: a drug the pregnancy rules out is not renewed, unless the substitution table
                    # above swaps it for a pregnancy-safe one.
                    and (med.drug_name in _preg_subs or not _pregnancy_blocks(med.drug_name))
                    and not is_allergy_blocked(
                        patient, med.drug_name, encounter_id=encounter.encounter_id, timestamp=visit_date
                    )
                ]
            ),
        )
        # Issue #4785: nothing is written when every drug's supply still runs; the supply of each item is recorded.
        if not rx.items:
            return None
        note_supply(patient.visit_ledger, rx.items, issued_at.date())

    return rx


def _course_days_left(med: Any, visit_date: datetime) -> int | None:
    """Issue #4762: the days a bounded home course (``HomeMedication.course_end``) has left on the visit
    day; None for a medication with no end, 0 once it has ended."""
    from clinosim.timeutil import parse_iso_date

    end = parse_iso_date(getattr(med, "course_end", ""))
    if end is None:
        return None
    return max(0, (end - visit_date.date()).days)


def _acute_visit_prescription(
    patient: PatientProfile, presentation: Presentation, encounter: Encounter, visit_date: datetime
) -> PrescriptionRecord | None:
    """The take-home short course of an acute pediatric visit (Issue #2873):
    each ``prescriptions`` item of the presentation, its course length by the
    child's age at the visit. The dose is per kg of body weight."""
    if not presentation.prescriptions:
        return None
    from clinosim.codes.drugs import resolve_drug

    age = _age_on(patient, visit_date)
    items = []
    for spec in presentation.prescriptions:
        names = resolve_drug(spec.drug_id).names
        chosen = spec
        if is_allergy_blocked(
            patient,
            names.get("en", ""),
            encounter_id=encounter.encounter_id,
            timestamp=visit_date,
            substituted_with=_allergy_safe_alternative(patient, spec),
        ):
            # Ruled out by an active allergy (Issue #3828): the protocol's
            # alternative, or nothing when it declares none (or that is ruled
            # out too).
            if _allergy_safe_alternative(patient, spec) is None:
                continue
            chosen = spec.alternative  # type: ignore[assignment]
            names = resolve_drug(chosen.drug_id).names
        items.append(
            {
                "drug_name": names.get("en", ""),
                "drug_name_ja": names.get("ja", "") or names.get("en", ""),
                "drug_id": chosen.drug_id,
                "dose": chosen.dose,
                "route": chosen.route,
                "frequency": chosen.frequency,
                "duration_days": chosen.course_days(age),
                "course": ACUTE_COURSE,
            }
        )
    return PrescriptionRecord(
        prescription_id=f"RX-{patient.patient_id}-{encounter.encounter_id}",
        patient_id=patient.patient_id,
        prescriber_id=encounter.attending_physician_id,
        issue_datetime=visit_date,
        items=items,
    )


def _allergy_safe_alternative(patient: PatientProfile, spec: Any) -> str | None:
    """The English name of ``spec``'s declared alternative when the patient's
    active allergies do not rule it out too, else None."""
    from clinosim.codes.drugs import resolve_drug
    from clinosim.modules import drug_safety

    alt = spec.alternative
    if alt is None:
        return None
    name = resolve_drug(alt.drug_id).names.get("en", "")
    if drug_safety.allergy_skip_verdict(name, getattr(patient, "allergies", None) or []) is not None:
        return None
    return name or None


def _age_on(patient: PatientProfile, when: datetime) -> int:
    """The patient's age in completed years on ``when`` (the profile age when
    the date of birth is unknown)."""
    dob = patient.date_of_birth
    years = age_in_years(dob, when)
    return int(patient.age) if years is None else years


def home_medication_continuation_items(
    patient: PatientProfile, encounter: Encounter, when: datetime, *, exclude_drugs: frozenset[str] = frozenset()
) -> list[dict]:
    """The patient's home medications carried on in a discharge prescription
    (Issue #3463): maintenance renewal shape (name, dose, route, frequency,
    ``prescription_duration_days`` of ``outpatient_visit.yaml``), drugs the patient is allergic
    to left out, a drug named in ``exclude_drugs`` (already on the
    prescription) not repeated. No pregnancy substitution: the pregnancy is
    over at a delivery discharge."""
    skip = {d.strip().lower() for d in exclude_drugs}
    return unique_items_by_drug(
        [
            {
                "drug_name": med.drug_name,
                "drug_name_ja": med.drug_name_ja,
                "dose": med.dose,
                "route": med.route,
                "frequency": med.frequency,
                "duration_days": load_outpatient_visit().prescription_duration_days,
            }
            for med in patient.current_medications
            if med.drug_name.strip().lower() not in skip
            and not is_allergy_blocked(patient, med.drug_name, encounter_id=encounter.encounter_id, timestamp=when)
        ]
    )


def unique_items_by_drug(items: list[dict]) -> list[dict]:
    """Keep the first prescription item per drug (Issue #2710)."""
    seen: set[str] = set()
    out = []
    for item in items:
        key = str(item.get("drug_name", "") or "").strip().lower()
        if key and key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _visit_diagnosis_code(
    chronic_code: str, post_discharge_disease: str, visit_type: str, patient: PatientProfile | None = None
) -> str:
    # Determine diagnosis code — prefer encounter YAML, fall back to chronic/Z-code
    dx_code = ""

    # First priority: encounter YAML icd10_code (for screenings, vaccinations, etc.)
    if chronic_code:
        try:
            from clinosim.modules.encounter.protocol import load_encounter_condition

            enc_proto = load_encounter_condition(chronic_code)
            # Issue #4693: a visit scheduled by a chronic condition (knee
            # injection for M17) is coded by that condition, like a chronic
            # follow-up; a protocol with no such trigger keeps its icd10_code.
            schedule = enc_proto.get("condition_schedule") or {}
            dx_code = schedule.get("chronic_condition") or enc_proto.get("icd10_code", "")
        except FileNotFoundError:
            pass

    # Second priority: chronic condition ICD code directly
    if not dx_code and chronic_code:
        # Check if it looks like an ICD code (letter + digit)
        if len(chronic_code) >= 2 and chronic_code[0].isalpha() and chronic_code[1].isdigit():
            dx_code = chronic_code

    # Third priority: post-discharge follow-up
    if not dx_code and post_discharge_disease:
        dx_code = post_discharge_visit_code()

    # Fourth priority: the visit purpose's Z-family code (Issue #1186 F2 /
    # #1189 F4), so e.g. a pediatric vaccination visit's reasonCode matches
    # its chief complaint instead of the generic follow-up Z09.
    if not dx_code:
        dx_code = visit_purpose_code(visit_type, chronic_code or "")

    # Final fallback
    if not dx_code:
        dx_code = fallback_visit_code()

    # Issue #3873: the follow-up of a patient with a diabetic complication is
    # for the complication, not for E11.9 ("without complications"); the visit
    # spec of E11.9 still drives the visit (the CIF keeps it as the driver).
    if patient is not None:
        dx_code = principal_code_for_problem_list(dx_code, getattr(patient, "chronic_conditions", None) or [])

    return dx_code


def _own_followup_block(code: str) -> dict:
    """The chronic follow-up block of a condition code (the exact code, else
    its three-character category), ``{}`` when the condition has none."""
    from clinosim.locale.loader import load_chronic_followup

    table = load_chronic_followup()
    return table.get(code) or table.get(code.split(".")[0]) or {}


def _indication_code(patient: PatientProfile, owner: str) -> str:
    """The patient's chronic-condition code a follow-up procedure is done for
    (Issue #3868): ``owner`` when the patient carries it, else empty (a visit
    reason that is not a condition, e.g. a vaccination, indicates nothing)."""
    for c in getattr(patient, "chronic_conditions", []) or []:
        code = getattr(c, "code", None) or str(c)
        if code and code.split(".")[0] == owner.split(".")[0]:
            return str(code)
    return ""


def _own_visit_follows(patient: PatientProfile, visit_date: datetime, owner: str, visit_code: str) -> bool:
    """Whether the specialty follow-up visit of the condition ``owner`` comes
    right after this chronic visit (Issue #3868). The calendar adds one visit
    per specialty and cadence period after the first chronic visit of the
    period (``_specialty_fanout_tick``), for the condition the route matches;
    until that visit is emitted (the ledger's ``specialty_visits``), a
    procedure of the condition is left to it. A visit that starts no specialty
    follow-up (a flu vaccination) leaves nothing pending."""
    from clinosim.locale.loader import load_specialty_routing
    from clinosim.modules.immunization.visits import FLU_VISIT_CONDITION

    if visit_code == FLU_VISIT_CONDITION:
        return False
    chronic_codes = [
        str(getattr(c, "code", None) or (c if isinstance(c, str) else ""))
        for c in getattr(patient, "chronic_conditions", []) or []
    ]
    chronic_codes = [c for c in chronic_codes if c]
    emitted = patient.visit_ledger.specialty_visits
    for route in load_specialty_routing():
        if _route_matching_code(route, chronic_codes) != owner:
            continue
        specialty, cadence = str(route.get("specialty") or ""), str(route.get("cadence") or "")
        slot = _specialty_period_slot(cadence, visit_date.month)
        if not specialty or slot is None:
            continue
        return (specialty, visit_date.year, slot[0]) not in emitted
    return False


def _followup_procedures(
    patient: PatientProfile,
    spec: dict,
    chronic_code: str,
    visit_type: str,
    encounter: Encounter,
    visit_date: datetime,
    country: str,
) -> list:
    visit_values = load_outpatient_visit()
    procedures_list: list = []

    # Phase 4d (#1701 partial) — emit chronic_followup.yaml procedures:
    # entries on this visit. Each entry carries {code, snomed, name: {en, ja},
    # frequency} where frequency is one of:
    #   'every_visit'   — chronic ongoing therapy (CPAP). Fires each visit.
    #   'baseline_only' — one-shot per patient (polysomnography).
    #   'annual'        — fires at most once per calendar year per patient
    #                     per procedure (Phase 4e — oncology surveillance,
    #                     e.g. C50 mammography).
    #   'semi_annual'   — fires at most once per calendar half-year
    #                     (H1 Jan-Jun / H2 Jul-Dec) per patient per procedure
    #                     (Phase 4f — NCCN HCC semi-annual US, e.g. C22
    #                     abdominal ultrasound).
    # Dedup is tracked on the patient's ``visit_ledger`` (OutpatientVisitLedger).
    #
    # Phase 4e cycle-2 (#1701 partial) — union ``procedures:`` from EVERY
    # chronic_followup block the patient's ``chronic_conditions`` qualify
    # for, not just the visit's primary ``spec``. Pre-fix a C34 lung
    # patient whose chronic_visit landed on primary=I10 (yaml-order first
    # chronic_followup match) never emitted CT 71250 because the I10 block
    # has no ``procedures:``; surfaced by the p=2000 US seed=42 5y audit
    # (C34 CT fired 0× across 10 patient-years while C50 / C18 / C16 / C22
    # fired at ~70-100 %). ProcedureRecord construction consumes no
    # draws from ``rng``, so the union only adds records on affected visits.
    # Issue #3868: each procedure is paired with the chronic code of the block
    # that owns it (its indication when that block is not the visit's own).
    _chronic_procedures: list[tuple[dict, str]] = (
        [(p, chronic_code) for p in (spec.get("procedures") or [])] if chronic_code else []
    )
    _on_followup = bool(chronic_code) and visit_type == "chronic_followup"
    # Issue #3868: a specialty follow-up visit (the oncology survivorship visit
    # the calendar adds after a chronic visit) carries no procedures in its
    # spec; it takes the procedures of its own condition's follow-up block.
    if _on_followup and spec.get("fanout") and not _chronic_procedures:
        _own = _own_followup_block(chronic_code)
        _chronic_procedures = [(p, chronic_code) for p in (_own.get("procedures") or [])]
    # Phase 4e cycle-2 union is scoped to chronic_followup visits so a
    # mammography_screening / annual_health_screening / pediatric_visit
    # (which already share this dispatcher) does not accidentally fire a
    # survivorship Procedure under a screening-event banner. A specialty
    # follow-up visit of another specialty is not an opportunity either
    # (Issue #3868).
    if _on_followup and not spec.get("fanout"):
        _seen_snomeds = {str(p.get("snomed") or "") for p, _owner in _chronic_procedures}
        from clinosim.locale.loader import load_chronic_followup as _load_chronic_followup

        _fu_all = _load_chronic_followup()
        for _cc in getattr(patient, "chronic_conditions", []) or []:
            _cc_code = getattr(_cc, "code", None) or str(_cc)
            if not _cc_code or _cc_code == chronic_code:
                continue
            _other_spec = _fu_all.get(_cc_code)
            if not _other_spec:
                continue
            # Issue #3868: a condition's procedures belong to its own visit when
            # one follows this visit; only without one are they done here.
            if _own_visit_follows(patient, visit_date, _cc_code, chronic_code):
                continue
            for _other_proc in _other_spec.get("procedures") or []:
                _other_snomed = str(_other_proc.get("snomed") or "")
                if _other_snomed and _other_snomed not in _seen_snomeds:
                    _chronic_procedures.append((_other_proc, _cc_code))
                    _seen_snomeds.add(_other_snomed)
    if _chronic_procedures:
        from clinosim.types.procedure import ProcedureRecord

        _ledger = patient.visit_ledger
        _baseline_set = _ledger.baseline_procedures
        _annual_map = _ledger.annual_procedures
        _semi_annual_map = _ledger.semi_annual_procedures
        _visit_year = visit_date.year
        # H1 = Jan-Jun (months 1-6), H2 = Jul-Dec (months 7-12). Keyed as
        # (year, half) so a C22 patient re-fires in H2 of the same year.
        _visit_half_key = (_visit_year, 1 if visit_date.month <= 6 else 2)
        for _proc, _owner in _chronic_procedures:
            _snomed = str(_proc.get("snomed") or "")
            _frequency = str(_proc.get("frequency") or "")
            if _frequency == "baseline_only" and _snomed in _baseline_set:
                continue
            if _frequency == "annual" and _visit_year in _annual_map.get(_snomed, set()):
                continue
            if _frequency == "semi_annual" and _visit_half_key in _semi_annual_map.get(_snomed, set()):
                continue
            _code_us = str(_proc.get("code") or "")
            # Issue #2870: a protocol procedure carries its JP code and length.
            _code_jp = str(_proc.get("jp_code") or "")
            # Issue #3193: the primary code is the country's own procedure
            # code system only; a JP procedure with no K-code stays uncoded
            # (SNOMED CT + code.text in FHIR), never CPT.
            _proc_start = visit_date + timedelta(minutes=visit_values.lab_order_offset_minutes)
            _record = ProcedureRecord(
                procedure_id=f"PROC-{encounter.encounter_id}-{_snomed}",
                patient_id=patient.patient_id,
                encounter_id=encounter.encounter_id,
                procedure_type=localized(_proc.get("name") or {}, "en"),
                procedure_code=country_procedure_code(country, {"k-codes": _code_jp, "cpt": _code_us}),
                procedure_code_jp=_code_jp,
                procedure_code_us=_code_us,
                start_datetime=_proc_start,
                end_datetime=_proc_start
                + timedelta(minutes=int(_proc.get("duration_minutes") or visit_values.procedure_default_minutes)),
                primary_surgeon_id=encounter.attending_physician_id,
                anesthesia_type=str(_proc.get("anesthesia") or ""),
                indication_code=_indication_code(patient, _owner) if _on_followup else "",
            )
            _record.sync_duration()  # Issue #4622: the length of the period, not the 90-minute default
            procedures_list.append(_record)
            if _frequency == "baseline_only":
                _baseline_set.add(_snomed)
            elif _frequency == "annual":
                _annual_map.setdefault(_snomed, set()).add(_visit_year)
            elif _frequency == "semi_annual":
                _semi_annual_map.setdefault(_snomed, set()).add(_visit_half_key)

    return procedures_list


def _visit_imaging_orders(
    patient: PatientProfile, spec: dict, encounter: Encounter, visit_date: datetime
) -> list[Order]:
    """The imaging studies of a screening visit (Issue #2870): one order per
    ``spec["imaging"]`` entry, read by the imaging enricher (modality and body
    site from the study name, report from the visit protocol's templates)."""
    orders: list[Order] = []
    for i, item in enumerate(spec.get("imaging") or []):
        test = str(item["test"])
        orders.append(
            Order(
                order_id=f"ORD-{encounter.encounter_id}-OPD-I{i:02d}",
                encounter_id=encounter.encounter_id,
                patient_id=patient.patient_id,
                order_type=OrderType.IMAGING,
                display_name=test,
                urgency="routine",
                clinical_intent=t("encounter_intent.screening_workup", "en", test=test),
                clinical_intent_ja=t("encounter_intent.screening_workup", "ja", test=order_test_display(test, "ja")),
                ordered_datetime=outpatient_order_time(visit_date, encounter.discharge_datetime),
                ordered_by=encounter.attending_physician_id,
                status=OrderStatus.PLACED,
                imaging_spec_meta={"abnormal_rate_by_severity": dict(item.get("abnormal_rate_by_severity") or {})},
            )
        )
    return orders


def _visit_treatment_drugs(
    patient: PatientProfile,
    spec: dict,
    state: PhysiologicalState,
    encounter: Encounter,
    visit_date: datetime,
    opd_nurse_id: str,
) -> tuple[list[Order], list]:
    """The drugs of a visit's standing treatment (Issue #4655: the circuit
    heparin and the epoetin of a hemodialysis session): one order and one
    administration per ``spec["treatment_drugs"]`` entry, given when the
    procedure starts by the nurse who took the vitals (no staff draw). An
    entry with a ``given_when`` is given only when the visit's true value of
    that lab is below its limit."""
    from clinosim.codes.drugs import resolve_drug
    from clinosim.types.encounter import MedicationAdministration

    drugs = spec.get("treatment_drugs") or []
    if not drugs:
        return [], []
    true_labs = _visit_true_labs(patient, state, visit_date) if any(d.get("given_when") for d in drugs) else {}
    given_at = visit_date + timedelta(minutes=load_outpatient_visit().lab_order_offset_minutes)
    orders: list[Order] = []
    mars: list = []
    for i, drug in enumerate(drugs):
        gate = drug.get("given_when")
        if gate is not None:
            value = true_labs.get(canonical_lab_name(gate["lab"]))
            if value is None or value >= float(gate["below"]):
                continue
        rec = resolve_drug(drug["drug_id"])
        name = rec.names.get("en", "") or drug["drug_id"]
        name_ja = rec.names.get("ja", "") or name
        dose, route = str(drug.get("dose") or ""), str(drug["route"])
        purpose = drug.get("purpose") or {}
        order_id = f"ORD-{encounter.encounter_id}-OPD-T{i:02d}"
        intent_en = t(
            "encounter_intent.visit_treatment", "en", drug=name, dose=dose, purpose=localized(purpose, "en")
        ).strip()
        intent_ja = t(
            "encounter_intent.visit_treatment",
            "ja",
            drug=name_ja,
            dose=localize_dose_text(dose, "ja"),
            purpose=localized(purpose, "ja"),
        ).strip()
        order = Order(
            order_id=order_id,
            encounter_id=encounter.encounter_id,
            patient_id=patient.patient_id,
            order_type=OrderType.MEDICATION,
            display_name=name,
            urgency="routine",
            clinical_intent=intent_en,
            clinical_intent_ja=intent_ja,
            ordered_datetime=given_at,
            ordered_by=encounter.attending_physician_id,
            status=OrderStatus.RESULTED,
            dose_text_en=dose,
            dose_text_ja=localize_dose_text(dose, "ja"),
            route=route,
            frequency="once",
            frequency_per_day=1,
            duration_days=1,
        )
        enrich_medication_order(order, dose_str=dose)
        orders.append(order)
        mars.append(
            MedicationAdministration(
                order_id=order_id,
                drug_name=name,
                scheduled_datetime=given_at,
                actual_datetime=given_at,
                status="given",
                dose=dose,
                route=route,
                administered_by=opd_nurse_id,
            )
        )
    return orders, mars


def _procedural_sedation(
    patient: PatientProfile,
    spec: dict,
    encounter: Encounter,
    visit_date: datetime,
    department_id: str,
    roster: StaffRoster,
    rng: np.random.Generator,
    opd_nurse_id: str,
) -> tuple[list[Order], list]:
    """The sedation drugs of a procedure visit (Issue #2870): one order and
    one administration per ``spec["procedural_sedation"]`` entry, given when
    the procedure starts. Draws the administering nurse only when there is
    sedation."""
    from clinosim.codes.drugs import resolve_drug
    from clinosim.types.encounter import MedicationAdministration

    drugs = spec.get("procedural_sedation") or []
    if not drugs:
        return [], []
    nurse = assign_staff("medication_administration", department_id, roster, rng).get(
        "administering_nurse", opd_nurse_id
    )
    given_at = visit_date + timedelta(minutes=load_outpatient_visit().lab_order_offset_minutes)
    orders: list[Order] = []
    mars: list = []
    for i, drug in enumerate(drugs):
        rec = resolve_drug(drug["drug_id"])
        name = rec.names.get("en", "") or drug["drug_id"]
        name_ja = rec.names.get("ja", "") or name
        dose, route = str(drug.get("dose") or ""), str(drug["route"])
        order_id = f"ORD-{encounter.encounter_id}-OPD-M{i:02d}"
        order = Order(
            order_id=order_id,
            encounter_id=encounter.encounter_id,
            patient_id=patient.patient_id,
            order_type=OrderType.MEDICATION,
            display_name=name,
            urgency="routine",
            clinical_intent=t("encounter_intent.procedural_sedation", "en", drug=name, dose=dose).strip(),
            clinical_intent_ja=t(
                "encounter_intent.procedural_sedation", "ja", drug=name_ja, dose=localize_dose_text(dose, "ja")
            ).strip(),
            ordered_datetime=given_at,
            ordered_by=encounter.attending_physician_id,
            status=OrderStatus.RESULTED,
            dose_text_en=dose,
            dose_text_ja=localize_dose_text(dose, "ja"),
            route=route,
            frequency="once",
            frequency_per_day=1,
            duration_days=1,
        )
        enrich_medication_order(order, dose_str=dose)
        orders.append(order)
        mars.append(
            MedicationAdministration(
                order_id=order_id,
                drug_name=name,
                scheduled_datetime=given_at,
                actual_datetime=given_at,
                status="given",
                dose=dose,
                route=route,
                administered_by=nurse,
            )
        )
    return orders, mars


def _protocol_visit_prescription(
    patient: PatientProfile,
    spec: dict,
    encounter: Encounter,
    protocol_id: str,
    country: str,
) -> PrescriptionRecord | None:
    """The take-home prescription of a calendar protocol visit (Issue #4692): the protocol's
    ``discharge_prescriptions`` through the gates of the ED take-home prescription
    (``_ed_discharge_prescription``: probability draw, choose-one groups, allergy, drug-drug and
    pregnancy checks). The draws come from a hash of the encounter, so no random stream moves; the return
    visit of a calendar visit (``spec["return_visit"]``) writes none."""
    from clinosim import determinism
    from clinosim.modules.encounter.protocol import load_encounter_condition
    from clinosim.simulator.emergency import _ed_discharge_prescription

    if spec.get("return_visit"):
        return None
    protocol = load_encounter_condition(protocol_id)
    if not protocol.get("discharge_prescriptions"):
        return None
    indications = [str(protocol["icd10_code"])] if protocol.get("icd10_code") else []
    for chronic in patient.chronic_conditions:
        code = getattr(chronic, "code", None) or getattr(chronic, "icd10_code", None)
        if code:
            indications.append(str(code))
    seed_key = f"clinosim:protocol-visit-rx:v1|{encounter.encounter_id}"
    rng = determinism.default_rng(determinism.sha_index(seed_key, 2**32))
    return _ed_discharge_prescription(protocol, patient, encounter, indications, country, protocol_id, rng)


def _simulate_outpatient_visit(
    patient: PatientProfile,
    visit_type: str,
    visit_date: datetime,
    roster: StaffRoster,
    rng: np.random.Generator,
    chronic_code: str = "",
    followup_spec: dict | None = None,
    post_discharge_disease: str = "",
    *,
    country: str,
    config: SimulatorConfig | None = None,
    department_id: str = "internal_medicine",
) -> CIFPatientRecord:
    """Simulate a single outpatient visit (chronic follow-up or post-discharge).

    Generates: 1 encounter, 0-3 lab orders, 1 vital sign set, prescription renewal.

    ``department_id`` is the resolved available-hospital department this
    follow-up attaches to; callers should compute it via
    ``simulator.outpatient_dept.resolve_outpatient_department`` so that
    post-discharge visits inherit the prior inpatient service, chronic
    cardiac follow-ups land in cardiology, colonoscopy screening in
    gastroenterology, etc. The ``"internal_medicine"`` default preserves
    legacy behavior for callers that have not yet been migrated.
    """
    # Issue #3262: the home medications at the visit, before its renewal or
    # statin titration changes patient.current_medications.
    home_medications_at_visit = medications_at_encounter(patient, visit_date)
    spec = followup_spec or {}
    chief, raw_chief = _visit_chief_complaint(
        spec, chronic_code, post_discharge_disease, country, home_medications=home_medications_at_visit
    )
    encounter = _open_visit_encounter(
        patient,
        visit_type,
        visit_date,
        chief,
        raw_chief,
        department_id,
        country,
        rng,
        str(spec.get("visit_length_key") or ""),
    )

    staff = assign_staff("rounds", department_id, roster, rng)
    encounter.attending_physician_id = staff.get("attending_physician", FALLBACK_PHYSICIAN_ID)

    presentation = pediatric_presentation(chronic_code) if visit_type == "pediatric_visit" else None
    vital, visit_state, opd_nurse_id = _record_visit_vitals(
        patient, visit_type, chronic_code, visit_date, roster, rng, presentation, encounter.encounter_id
    )
    # Issue #2870: a visit whose protocol takes no vital signs (a screening
    # mammogram) records none; the state still drives its labs.
    vitals: list[VitalSignRecord] = [vital] if spec.get("vitals", True) else []

    # Pre-assign a lab tech for outpatient labs
    lab_tech_assignment = assign_staff("lab_collection", "laboratory", roster, rng)
    lab_tech_id = lab_tech_assignment.get("performing_technician", "")
    # Issue #2877: statin monitoring — titrate on the last lipid panel, then
    # order the panel when due. RNG-free.
    statin_monitored = statin_monitoring.is_statin_monitoring_visit(patient, visit_type, spec)
    titration = statin_monitoring.titrate_statin(patient, visit_date, country) if statin_monitored else None
    # Issue #2942: on maximal statin therapy with the LDL still above the
    # add-on threshold, add ezetimibe (only when the statin was not stepped up).
    if statin_monitored and titration is None:
        statin_monitoring.add_lipid_add_on(patient, visit_date, country)
    if statin_monitored and statin_monitoring.is_lipid_panel_due(patient, visit_date):
        spec = {**spec, "labs": statin_monitoring.lipid_panel_labs(list(spec.get("labs", [])))}
    # Issue #4759: a visit whose renewal leaves a drug out for the last potassium rechecks it.
    if (spec.get("prescriptions_renewed") or visit_type == "post_discharge") and is_potassium_recheck_due(patient):
        labs = list(spec.get("labs", []))
        if all(canonical_lab_name(lab) != POTASSIUM_LAB for lab in labs):
            spec = {**spec, "labs": [*labs, POTASSIUM_LAB]}
            count("outpatient_hyperkalemia.recheck_ordered")
    orders, lab_results = _result_followup_labs(
        patient,
        spec,
        encounter,
        visit_date,
        visit_state,
        lab_tech_id,
        country,
        screening=visit_type == "health_screening",
        rng=rng,
    )
    orders.extend(_visit_imaging_orders(patient, spec, encounter, visit_date))
    if statin_monitored:
        statin_monitoring.note_lipid_panel(patient, visit_date, lab_results)
    rx = _renewal_prescription(
        patient,
        spec,
        encounter,
        visit_date,
        lab_results=lab_results,
        country=country,
        post_discharge=visit_type == "post_discharge",
    )
    note_potassium(patient, lab_results)  # Issue #4759: read by the next visit's renewal
    if rx is None and presentation is not None:
        rx = _acute_visit_prescription(patient, presentation, encounter, visit_date)
    statin_monitoring.annotate_titration(rx, titration)
    # Issue #4435: a prescription timed at the result of the visit's creatinine
    # is issued within the visit, so the visit lasts until then.
    if rx is not None and encounter.discharge_datetime is not None and rx.issue_datetime > encounter.discharge_datetime:
        encounter.discharge_datetime = rx.issue_datetime

    attach_orders(orders, encounter)
    finalize_encounter(
        encounter, admit_source=AdmitSource.OUTP, disposition=DischargeDisposition.HOME, priority=ActPriority.R
    )
    if rx is None and visit_type == "protocol_visit":
        rx = _protocol_visit_prescription(patient, spec, encounter, chronic_code, country)

    dx_code = _visit_diagnosis_code(chronic_code, post_discharge_disease, visit_type, patient)
    condition_event = ConditionEvent(
        condition_id=f"COND-{patient.patient_id}-OPD",
        condition_type="chronic_followup" if chronic_code else "post_discharge_followup",
        ground_truth_diseases=[dx_code] if dx_code else [],
        visit_type=visit_type,
        visit_condition_id=chronic_code or post_discharge_disease,
        chemo_cycle=int(spec.get("chemo_cycle") or 0) if visit_type == "chemo_visit" else 0,
    )
    clinical_diagnosis = encounter_diagnosis(dx_code, country)

    procedures_list = _followup_procedures(patient, spec, chronic_code, visit_type, encounter, visit_date, country)
    # Issue #3837: the baseline polysomnography is reported with its AHI.
    sleep_study = sleep_study_result_order(
        patient, encounter, procedures_list, lab_tech_id, _lab_result_offset(spec), rng
    )
    if sleep_study is not None:
        orders.append(sleep_study[0])
        lab_results.append(sleep_study[1])
    sedation_orders, sedation_mars = _procedural_sedation(
        patient, spec, encounter, visit_date, department_id, roster, rng, opd_nurse_id
    )
    orders.extend(sedation_orders)
    treatment_orders, treatment_mars = _visit_treatment_drugs(
        patient, spec, visit_state, encounter, visit_date, opd_nurse_id
    )
    orders.extend(treatment_orders)
    chemo_procedures, chemo_orders, chemo_mars = chemo_cycle(
        patient,
        spec,
        visit_type,
        encounter,
        visit_date,
        country,
        department_id,
        roster,
        rng,
        opd_nurse_id,
        lab_results=lab_results,
    )
    procedures_list.extend(chemo_procedures)
    orders.extend(chemo_orders)
    procedures_list.extend(radiation_therapy(patient, spec, chronic_code, encounter, visit_date, country, rng))
    # Issue #2863: a visit that includes a procedure lasts until it is done.
    extend_visit_to_procedures(encounter, procedures_list)

    record = CIFPatientRecord(
        patient=patient,
        encounters=[encounter],
        orders=orders,
        vital_signs=vitals,
        lab_results=lab_results,
        procedures=procedures_list,
        # Issue #957 Tier-3-A per-cycle chemo MAR emit — only populated on
        # chemo_visit encounters; other outpatient visits keep the default
        # empty list.
        medication_administrations=list(chemo_mars) + sedation_mars + treatment_mars,
        condition_event=condition_event,
        clinical_diagnosis=clinical_diagnosis,
        discharge_prescription=rx,
        home_medications_at_admission=home_medications_at_visit,
        physiological_states=[],
    )

    # POST_ENCOUNTER stage for outpatient encounters (α-min-2 Task 14 fix)
    # document_enricher (order=95) dispatches OUTPATIENT_SOAP for OUTPATIENT encounters.
    # Only fires when config is provided (engine.py passes it; cli test-ed does not).
    if config is not None:
        from clinosim.simulator.enrichers import POST_ENCOUNTER, run_stage
        from clinosim.types.enricher import EnricherContext

        # Issue #2870: a screening's imaging reads with its protocol's report
        # templates (the imaging enricher's transient ``_disease_id`` key).
        if spec.get("imaging"):
            record.extensions["_disease_id"] = chronic_code
        try:
            count("enricher.context.post_encounter.outpatient")
            run_stage(
                POST_ENCOUNTER,
                EnricherContext(
                    config=config,
                    master_seed=config.random_seed,
                    records=[record],
                    roster=roster,
                ),
            )
        finally:
            record.extensions.pop("_disease_id", None)

    return record


# ---------------------------------------------------------------------
# Phase 1 of #1698 — specialty routing fan-out helper.
# ---------------------------------------------------------------------
#
# Called from the engine's chronic_followup dispatcher right after
# ``patient_records.append(opd_record)`` to compute which specialty
# encounters to synthesise additively on top of the primary care /
# internal medicine visit stream. Returns a list of
# ``SpecialtyTick`` tuples (``specialty, cadence, period_key,
# chronic_code``; Issue #3659: the code is the patient's condition that
# routed them to the specialty, which codes the specialty visit) that the
# caller then fans out into fresh ``_simulate_outpatient_visit`` calls with
# the resolved specialty department.
#
# Dedup state lives on the patient's ``visit_ledger.specialty_visits``, a
# ``set[tuple[specialty_name, year, period_slot | None]]`` where
# ``period_slot`` is ``None`` for annual, ``1|2`` for semi_annual
# (H1 Jan-Jun / H2 Jul-Dec), ``1..4`` for quarterly (Q1-Q4).
#
# RNG neutral: no draws here — the caller consumes RNG inside the
# downstream ``_simulate_outpatient_visit`` call. Patients with zero
# matching routes see an empty return, so the engine performs zero
# additional emits and their byte-identity is preserved.
class SpecialtyTick(NamedTuple):
    """One specialty visit to synthesise at a chronic follow-up tick.

    ``chronic_code`` is the first of the patient's chronic conditions that the
    route matched (``requires_chronic``, ``requires_chronic_prefix`` or
    ``requires_concept_group``): the visit is coded and treated for it
    (Issue #3659)."""

    specialty: str
    cadence: str
    period_key: tuple[int, int | None]
    chronic_code: str


def _route_matching_code(route: dict[str, Any], chronic_codes: list[str]) -> str:
    """The first of ``chronic_codes`` that ``route`` matches, "" for none."""
    requires = list(route.get("requires_chronic") or [])
    prefix = list(route.get("requires_chronic_prefix") or [])
    group = route.get("requires_concept_group")
    vs = concept_group(str(group)) if group else None
    for code in chronic_codes:
        if code in requires or any(code.startswith(p) for p in prefix) or (vs is not None and vs.contains(code)):
            return code
    return ""


def _specialty_period_slot(cadence: str, month: int) -> tuple[int | None] | None:
    """The period slot of a specialty cadence in a month (``None`` slot for
    annual, 1|2 half-year, 1..4 quarter), wrapped in a 1-tuple; ``None`` for an
    unknown cadence."""
    if cadence == "annual":
        return (None,)
    if cadence == "semi_annual":
        return (1 if month <= 6 else 2,)
    if cadence == "quarterly":
        return ((month - 1) // 3 + 1,)
    return None


def _specialty_fanout_tick(patient: PatientProfile, chronic_event_time: datetime) -> list[SpecialtyTick]:
    """Return the ``SpecialtyTick`` list to synthesise at this chronic_followup
    tick. Updates per-patient dedup tracker in place."""
    from clinosim.locale.loader import load_specialty_routing

    routes = load_specialty_routing()
    if not routes:
        return []

    chronic_codes = []
    for c in getattr(patient, "chronic_conditions", []) or []:
        code = getattr(c, "code", None) or (c if isinstance(c, str) else "")
        if code:
            chronic_codes.append(str(code))
    if not chronic_codes:
        return []

    emitted = patient.visit_ledger.specialty_visits

    year = chronic_event_time.year
    month = chronic_event_time.month

    out: list[SpecialtyTick] = []
    seen_specialty_this_tick: set[str] = set()
    for route in routes:
        matched_code = _route_matching_code(route, chronic_codes)
        if not matched_code:
            continue
        specialty = str(route.get("specialty") or "")
        cadence = str(route.get("cadence") or "")
        if not specialty or not cadence:
            continue
        # Multi-cancer-family (C50 + C18) must not double-emit oncology on
        # the same tick — guard before computing period_key.
        if specialty in seen_specialty_this_tick:
            continue
        slot = _specialty_period_slot(cadence, month)
        if slot is None:
            continue
        period_slot = slot[0]
        key = (specialty, year, period_slot)
        if key in emitted:
            continue
        emitted.add(key)
        seen_specialty_this_tick.add(specialty)
        out.append(SpecialtyTick(specialty, cadence, (year, period_slot), matched_code))
    return out
