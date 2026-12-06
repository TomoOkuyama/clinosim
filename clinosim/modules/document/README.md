# `clinosim.modules.document` — clinical-document stubs + ClinicalImpression

## Purpose

Tier 1 #3 α-min-1 always-on AD-55 module. POST_ENCOUNTER enricher
(`document_enricher`) that emits **stub `ClinicalDocument` records**
(admission H&P / progress notes / discharge summary /
operative note / procedure note / referral note / nurse notes /
ED_NOTE / ED_TRIAGE_NOTE / HEALTH_CHECKUP_REPORT, etc.) plus
`ClinicalImpression` daily records for inpatient / ICU / rehab
encounters. Each stub has `narrative=None`; the two-pass
[`narrative`](narrative/README.md) subpackage fills the narrative
content during the Stage 2 pass (AD-65). Also owns the canonical
FHIR resource ID prefixes every consumer imports.

## Scope

- **In scope**: `document_enricher` (POST_ENCOUNTER order=95, always-on);
  `DocumentTypeSpec` + spec loaders / filters (from
  [`narrative/registry`](narrative/registry.py)); document-type +
  format-type re-exports from `clinosim.types.document`; canonical
  ID prefix constants (`DOC_REFERENCE_ID_PREFIX = "doc-"`,
  `COMPOSITION_ID_PREFIX = "comp-"`, `ALLERGY_ID_PREFIX =
  "allergy-"`, `CLINICAL_IMPRESSION_ID_PREFIX = "ci-"`);
  `NURSING_LOINCS` frozenset (AD-65 Bug B — nursing-authored
  documents dispatch author to `encounter.primary_nurse_id`
  instead of `attending_physician_id`); reference-data loaders
  ([`reference_data_loaders.py`](reference_data_loaders.py) —
  `load_physical_exam_findings`, `load_discharge_instructions`
  with 6-layer validators, plus `load_hpi_pertinent_negatives`,
  `load_chief_complaint_variant_rules`, `load_bedside_procedure_codes`,
  `load_nursing_content`); per-encounter document-type dispatch
  (`_pick_document_author`, `_plan_discharge_referral`,
  `_enc_type_value`, `_enc_status_value`, `_compute_los_days`,
  `_PLANNERS` per generation frequency + `_build_documents`).
- **In scope (audit)**: [`audit.py`](audit.py) — fifth per-module
  AD-60 plug-in (after hai / antibiotic / order / imaging).
  49-check `lift_firing_proof` guards canonical constants
  (`DOC_REFERENCE_ID_PREFIX` / `COMPOSITION_ID_PREFIX` /
  `ALLERGY_ID_PREFIX` / `CLINICAL_IMPRESSION_ID_PREFIX` /
  `CARE_TEAM_ID_PREFIX`), emission counts, ID-prefix invariants,
  CIF → FHIR no-drop matrix (Section 3.4), the LOINC 54094-8
  dispatch gate, the AD-65 Bug A `us_admission_hp_zero_ja_chars`
  invariant, and the α-min-3 3-shift extensions.
  `clinical_acceptance` covers per-encounter doc count +
  ClinicalImpression daily emission + AllergyIntolerance
  distribution + CareTeam/triage/nursing/outpatient/ED
  per-encounter targets (13 keys total).
- **Out of scope**: narrative content assembly / template rendering
  ([`narrative`](narrative/README.md) subpackage owns the Stage 2
  passes and the LLM/template dispatch); LLM gateway
  ([`llm_service`](../llm_service/README.md)); FHIR
  `DocumentReference` / `Composition` / `ClinicalImpression` /
  `CareTeam` emission
  ([`output/fhir_r4/documents/`](../output/fhir_r4/documents/README.md)).

## Public API

```python
from clinosim.modules.document import (
    # Types (re-exported from clinosim.types.document)
    DocumentType,
    FormatType,
    NarrativeContext,
    NarrativeOutput,

    # Registry
    DocumentTypeSpec,
    load_document_type_specs,       # () -> list[DocumentTypeSpec]
    # clinosim.modules.document.narrative.registry.document_loinc(doc_type) -> str
    #   the document type's LOINC code (its one definition; Issue #2344)
    specs_for_country,              # (country) -> list[DocumentTypeSpec]
    specs_for_encounter_type,       # (encounter_type) -> list[DocumentTypeSpec]

    # Reference-data loaders
    load_physical_exam_findings,    # () -> dict (@lru_cache, 6-layer validated)
    load_discharge_instructions,    # () -> dict (@lru_cache, 6-layer validated)
    load_hpi_pertinent_negatives,   # () -> {disease: [HpiPertinentNegative]} (@lru_cache)

    # Canonical ID prefixes
    DOC_REFERENCE_ID_PREFIX,        # "doc-"
    COMPOSITION_ID_PREFIX,          # "comp-"
    ALLERGY_ID_PREFIX,              # "allergy-"
    CLINICAL_IMPRESSION_ID_PREFIX,  # "ci-"

    # Author dispatch
    NURSING_LOINCS,                 # frozenset (AD-65 Bug B)
)
from clinosim.modules.document.engine import document_enricher
```

## Determinism

- `document_enricher` draws no random numbers. Whether a
  discharge emits a referral note is rule-based (Issue #3460): only a living
  discharge whose disposition moves care to another provider
  (`reference_data/referral_recipients.yaml`, `transfer_dispositions`); a
  discharge home is followed up in the hospital's own clinic. The recipient
  institution is a stable sha256 pick of the country's external-organization
  catalog (`referral_recipient.pick_external_hospital`), shared by the
  narrative and the FHIR Composition, so no RNG stream is consumed (AD-16).
- A sub-seed offset `0x444F` (`"DO"`) is registered as
  `ENRICHER_SEED_OFFSETS["document"]` in
  [`clinosim/seeding.py`](../../seeding.py), but no code reads it.
- Two-pass contract (AD-65): `document_enricher` produces stubs
  with `narrative=None`; populating narrative during the same
  simulation pass would silently no-op the Stage 2 differ. The
  contract is guarded by
  `tests/unit/modules/document/test_document_enricher_stub_only.py`
  (`test_enricher_produces_stub_with_narrative_none`).

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`.
- `clinosim.countries` — `lang_for`; `clinosim.locale.i18n` — `t`.
- `clinosim.codes.loinc` — `loinc_display`;
  `clinosim.codes.snomed_concepts` — `SURGICAL_PROCEDURE`.
- `clinosim.modules.document.narrative.registry` — spec loaders +
  filters + `document_loinc`.
- `clinosim.modules.document.reference_data_loaders` — physical
  exam findings + discharge instructions + other cached loaders.
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`;
  `clinosim.reference_data` — `load_reference_yaml`.
- `clinosim.types.document` — `DocumentType`, `FormatType`,
  `NarrativeContext`, `NarrativeOutput`.
- `clinosim.types.clinical` — `ClinicalDocument`,
  `ClinicalImpressionRecord`.
- `clinosim.types.encounter` — encounter types + primary_nurse_id
  / attending_physician_id fields.
- `pydantic` — reference-data YAML models.
- `audit.py` only: `clinosim.audit.registry` (AD-60 audit
  registration), `clinosim.modules.output.cif_reader`
  (`resolve_current_narrative_dir`), `clinosim.modules.output.cif_writer`,
  `clinosim.modules.output.fhir_r4.*` (`CARE_TEAM_ID_PREFIX` and the
  `_bb_*` bundle builders for the CIF → FHIR no-drop matrix),
  `clinosim.modules.triage.audit` (`build_triage_severity_proof`),
  `clinosim.modules.document.narrative.passes`
  (`TemplateNarrativePass`).
- `clinosim.modules.clinical_course` — `complication_diagnosis_code`, `complication_label`, `complication_names`, `diagnosis_category`, `normalized_complications`.
- `clinosim.modules.disease` — `stroke_weakness_side`, `target_los_config`, `working_diagnosis_code`; `load_disease_protocol` (lazy, in-function import).
- `clinosim.modules.drug_safety` — `rule_kind`.
- `clinosim.modules.encounter` — `discharge_instructions_for_age`, `ordered_treatment_names`; `DEFAULT_SYMPTOM_ONSET`, `load_encounter_condition`, `matching_diagnosis_variant_indices`, `visit_follow_up` (lazy, in-function import).
- `clinosim.modules.health_checkup` — `checkup_lab_names` (lazy, in-function import).
- `clinosim.modules.imaging` — `imaging_exam_display`, `imaging_report_is_abnormal`, `load_body_sites` (lazy, in-function import).
- `clinosim.modules.immunization` — `vaccine_administration` (lazy, in-function import).
- `clinosim.modules.llm_service` — `LLMService`, `LLMTaskType`.
- `clinosim.modules.longitudinal` — `ckd_g_category`, `creatinine_egfr`, `stage_from_labs_rules` (lazy, in-function import).
- `clinosim.modules.metabolic` — `ldl_risk_threshold`, `ldl_target`, `on_maximal_statin`, `statin_monitoring_rules`.
- `clinosim.modules.newborn` — `load_newborn_config` (lazy, in-function import).
- `clinosim.modules.nursing` — `shift_note_author` (lazy, in-function import).
- `clinosim.modules.observation` — `HEMOLYZED_FLAGS`, `age_in_completed_months`, `compute_news2`, `news2_urgent_response_threshold`, `pediatric_vital_range`, `reported_lab_results`; `PRECISION`, `canonical_lab_name`, `format_lab_value`, `panic_side`, `reported_lab_value` (lazy, in-function import).
- `clinosim.modules.order` — `frequency.is_as_needed_frequency`, `is_stop_marker`, `is_stop_order_id_lenient`, `stopped_drug`.
- `clinosim.modules.output` — also `BundleContext`, `write_cif` (lazy, in-function import).
- `clinosim.modules.pediatric` — `load_pediatric_schedule` (lazy, in-function import).
- `clinosim.modules.population` — `without_redundant_uncomplicated_diabetes`; `encounter_anthropometrics`, `growth_percentiles` (lazy, in-function import).
- `clinosim.modules.renal` — `aki_active_from_records`, `discharge_findings_unresolved_from_records`, `fever_persists_from_records`, `metabolic_findings_unresolved_from_records` (lazy, in-function import).
- `clinosim.modules.triage` — also `ed_arrival`.
- `clinosim.modules.disease` — also `known_disease_ids`.
- `clinosim.modules.disease` — also `held_home_medications` (lazy, in-function import; Issue #4243).
- `clinosim.modules.clinical_course.predicates` — `ROS_CONTRADICTION`, `named_conditions` (`reference_data_loaders.py`, module-level import: the `contradicted_by` rule names are entries of the condition-name registry, Issue #4490); `clinosim.fired_counters` — `count` (`narrative/_ros_contradictions.py`).

## Constants and configuration

- **Canonical ID prefixes** (writer-owned; every FHIR builder
  imports these): `DOC_REFERENCE_ID_PREFIX`,
  `COMPOSITION_ID_PREFIX`, `ALLERGY_ID_PREFIX`,
  `CLINICAL_IMPRESSION_ID_PREFIX`. The FHIR builders in
  `output/fhir_r4/documents/` (`documents.py`, `composition.py`) and
  `output/fhir_r4/conditions/` (`allergy_intolerance.py`,
  `clinical_impression.py`) pass them to `derive_opaque_id`.
- **`NURSING_LOINCS`** (frozenset, loaded via `_load_nursing_loincs`
  from `engine.py`) — LOINC codes for nursing-authored documents.
  `_pick_document_author` dispatches to
  `encounter.primary_nurse_id` when the document's LOINC is in the
  set, else to `attending_physician_id` (AD-65 Bug B fix).
  A spec with `author_role: triage_nurse` (the ED triage note,
  Issue #3703) is dispatched to `encounter.triage_nurse_id` (the ED
  nurse who charted the triage vitals), falling back to the attending.
  A spec with `author_role: ed_physician` (the ED physician note,
  Issue #3874) is dispatched to `encounter.ed_physician_id` (the
  emergency physician of a stay admitted through the ED), falling back
  to the attending (an ED visit's attending is the ED physician).
- **Document-type specs**
  ([`reference_data/document_type_specs.yaml`](reference_data/document_type_specs.yaml))
  — per-document-type registry entries (`DocumentTypeSpec` in
  `clinosim/types/document.py`). Each carries `loinc_code`,
  `format_type` (`"free_text"` / `"composition"` /
  `"questionnaire_response"`), `countries_supported`,
  `generation_frequency`, composition sections, `stage2_strategy`,
  `encounter_types_supported` allowlist (AD-64 α-min-2 — an EMPTY
  tuple means "matches ALL encounter types", so specs for
  inpatient-only documents MUST declare
  `[inpatient, icu, rehab_inpatient]` explicitly to avoid leaking
  into outpatient / ED encounters). Author dispatch is by LOINC
  (`NURSING_LOINCS`), not a spec field.
- **Reference-data YAML models** (Task 5 pattern) — the Pydantic
  models `PhysicalExamFindings`, `DischargeInstructions`,
  `ChiefComplaintVariants`, `BedsideProcedureCodes` and
  `NursingContent` in `reference_data_loaders.py` check empty-top /
  missing-key / per-bucket / required-key / per-entry required-field
  shapes before the loader returns; a YAML typo raises at load.
- **Chronic SOAP + hedging** reference YAMLs
  (`chronic_soap_templates.yaml`, `hedging_phrases.yaml`) are read
  from within [`narrative`](narrative/README.md) submodules but
  live in this package's `reference_data/`.

## Directory contents

```
clinosim/modules/document/
  __init__.py                        public API + canonical ID prefixes
  engine.py                          document_enricher + doc-stub helpers + NURSING_LOINCS
  reference_data_loaders.py          load_physical_exam_findings + load_discharge_instructions (6-layer) + other cached loaders
  audit.py                           AD-60 audit plug-in #5 — 49-check lift_firing_proof
  referral_recipient.py              pick_external_hospital — the named recipient of a referral letter (reference_data/referral_recipients.yaml), shared by narrative and FHIR
  reference_data/
    document_type_specs.yaml         per-document-type registry (the ed_note and outpatient_soap specs have authored_at: period_end, so the ED physician note and the outpatient visit note are authored at the end of the visit and quote only what existed by then, the visit's own vitals included (Issue #3650); nutrition_care_plan is authored 8 h after admission, after the day-0 diet order, so its diet and supply route follow the active diet order via narrative/_progress_course.py diet_order_at)
    section_catalog.yaml             Composition section slug catalog (narrative/registry.py, composition.py)
    physical_exam_findings.yaml      per-disease PE findings (baseline + newborn set + override)
    disease_exam.yaml                admission exam per disease in English and Japanese (the findings of the systems the disease affects), the consciousness clause by AVPU, the atrial-fibrillation rhythm rule the acute-stroke deficit / NIHSS bands and the obstetric exam of a delivery admission by mode of delivery, antepartum before the delivery procedure ends and postpartum after (Issue #3403) (load_disease_exam)
    ed_note_admitted.yaml            ED note of a via-ED admission: adult arrival-vital limits, the persistent-low-consciousness rule (Assessment problem + work-up), and the exam terms that state a vital (day-0 exam clauses the arrival reading contradicts are left out), ambulance-arrival HPI phrases checked against the triage arrival mode (load_ed_note_admitted)
    hpi_pertinent_negatives.yaml     HPI pertinent negatives per disease: text and denied symptom terms per language (hpi_pertinent_negatives(disease_id, lang), English fallback); a negative that denies a chief-complaint symptom is skipped
    administered_drug_name.yaml      how an administered drug is read from a medication row's order text: the cuts that drop a monitoring-target clause (narrative/_drug_names.py)
    bedside_procedure_codes.yaml     bedside procedure codes (load_bedside_procedure_codes)
    death_cause_chain.yaml           death-certificate cause sequence: immediate-cause complications, terminal-course mechanisms, lab-defined onsets, sequel codes, contributing categories (load_death_cause_chain)
    death_course.yaml                death-summary circumstances and course: not-for-resuscitation codes, life support at death, CPR detection, list lengths, hours/day/week boundaries and known-onset disease types (load_death_course)
    nutrition_care_plan.yaml         nutrition care plan / admission care plan nutrition fields: restricted-diet conditions and swallowing-related diagnosis categories the forms read (load_nutrition_care_plan)
    narrative_extras_whitelists.yaml narrative extra-context whitelists (narrative/_extra_context_builder.py)
    ja_only_fallback_sections.yaml   sections exempt from the US H&P JA-char audit (audit.py)
    clinosim-discharge-instruction.yaml  discharge instructions (load_discharge_instructions; was discharge_instructions.yaml, #1862); entries may carry an `applies_when` gate (sex, smoking / alcohol status, condition groups, discharge drugs filling `{drugs}`, `aki_at_discharge` for a final creatinine that still meets the AKI definition, #3281, `fever_at_discharge` for a stay that ended still febrile, #3637, `metabolic_at_discharge` for a final potassium or total CO2 still that of unrecovered kidney failure, #3830, and `age_min` / `age_max` for the asthma exacerbation peak-flow, controller and control-review texts, #3264) evaluated by renderers/_resolvers.py resolve_discharge_instructions, which also drops repeated sentences (#3254); a `setting` gate (home / facility discharge disposition) and a `drug_course: chronic` gate (a fixed-days prescription is not a drug taken every day), and top-level `slots` that let one entry per slot (emergency, diet) show whichever layer it comes from, with facility-addressed entries for a nursing-facility discharge (#3554); the `neonatal` and `obstetric` (#3663, a `delivery_mode` gate selects perineal or incision care) sets replace `baseline` for a newborn and for the mother of a delivery stay
                                     (a `withheld_for_bleed` gate: an anticoagulant or antiplatelet a bleed held and the discharge prescription left off, its drugs filling `{drugs}`, #4294)
    clinosim-nursing-content.yaml    nursing-note content per acute disease (diagnoses, goal + OP/TP/EP care plan, education) / chronic ICD-10 comorbidity (load_nursing_content)
    cc-pe-consistency-keywords.yaml  chief-complaint ↔ physical-exam consistency rails (narrative/_narrative_utils.py)
    asthma-control-instruments.yaml  asthma control instrument by age: ACT 12+, Childhood ACT 4-11, caregiver symptom review under 4 (Issue #3264, GINA 2024); the wording states that a review was done and claims no ACT / C-ACT score, which a visit does not record (Issue #3652)
    chronic-med-class-hints.yaml     chronic-assessment medication-class hints (narrative/renderers/section_builders/outpatient_soap.py)
    chronic_soap_templates.yaml      chronic-condition SOAP note templates (the visit diagnosis's entry; findings, not instructions; no home log, symptom denial or examination finding the record does not hold)
    visit_reason_soap.yaml           outpatient SOAP by visit reason: visit kinds, per-kind S/O/A/P lines, vital-sign findings with plan lines, vaccine record, well-child development and guidance, prenatal and postpartum visit lines (narrative/_visit_reason.py)
    interval_events.yaml             admissions / emergency visits an outpatient note states since the previous visit (narrative/_interval_events.py)
    (the plan's next visit is read by narrative/_next_visit.py)
    outpatient_results.yaml          outpatient SOAP results: prior-lab analytes, CKD G categories, screening scores (narrative/_outpatient_results.py)
    hedging_phrases.yaml             narrative hedging phrase pool
    drug_plan_priority.yaml          progress-note plan drug ranking tiers, one-time frequencies, list cap (narrative/_medication_plan.py)
    progress_vitals.yaml             progress-note vitals period summary: trend changes, self-report AVPU, printed extremes (finding names of observation clinical_findings.yaml), pain sites (narrative/renderers/_composers.py)
    progress_exam.yaml               progress-note exam follows the period's vitals: vital limits as finding names of observation clinical_findings.yaml (a child's low systolic limit is the PALS hypotension threshold), vital-stating terms, findings added for abnormal readings, course items, the persistent-low-consciousness rule, sentence-final verb forms for a sentence that lost its trailing clause, patient-specific limit overrides (a COPD patient's SpO2 floor 88 %), the newborn sustained-low rule (`sustained_low`: a single borderline systolic reading is not hypotension or worsening; Issue #3563); "now" statements use the latest reading (narrative/_progress_exam.py)
    nursing_shift_items.yaml         ordered nursing items of a shift note (pain, fever, desaturation, consciousness, NEWS2, held/refused doses, previous-day intake/output, devices in place, meals, skin, mobility/ADL, surgical site, fall risk, newborn care) with CIF source and rule (narrative/_nursing_shift_items.py)
    progress_course.yaml             progress-note course: post-procedure types, key-lab limit, discharge-planning window, complication-management order window (narrative/_progress_course.py)
    progress_symptoms.yaml           progress-note Subjective respiratory group: diseases whose breathing course is stated (narrative/_progress_symptoms.py)
    hospital_course.yaml             discharge-summary hospital course: treatment list caps, abnormal-result treatments, medication-change cap (narrative/_hospital_course.py)
    referral_recipients.yaml         external hospitals a referral letter is addressed to, and the transfer dispositions
    notable_labs.yaml                abnormal-lab selection rules a note cites (narrative/_notable_labs.py, lab_timeseries.select_notable_labs)
    chronic_control_targets.yaml     per-country chronic-control targets (BP, LDL) read by narrative/_narrative_interpretation_thresholds.chronic_control_targets
  narrative/                         narrative subpackage (Stage 2 pipeline) — see narrative/README.md
```

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
(`register_builtin_enrichers`):

- `name="document"`, `stage=POST_ENCOUNTER`, `order=95`,
  `enabled=lambda c: True`. Runs LAST in POST_ENCOUNTER (after
  imaging=90, triage=93, nursing_assignment=94) so it can consume
  every upstream extension slot.
- `audit.py` registers with the AD-60 audit framework at import
  time.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_ENCOUNTER order=95 registration. |
| Audit registry | [`clinosim/modules/document/audit.py`](audit.py) | AD-60 audit plug-in — 49-check lift_firing_proof + clinical_acceptance. |
| Narrative Stage 2 | [`clinosim/modules/document/narrative/passes.py`](narrative/passes.py) | Fills `narrative.sections` on every stub emitted here. |
| FHIR document builders | [`clinosim/modules/output/fhir_r4/documents/`](../output/fhir_r4/documents/README.md) | Emit `DocumentReference` / `Composition` / `ClinicalImpression` from the stubs + populated narratives. |

## Testing

```bash
pytest tests/unit -k "document" -q
pytest tests/integration -k "document_chain" -q
clinosim audit run -d <cohort_dir> --module document_chain
```

Coverage: extensive — search `tests/unit -k document` for the
per-spec / per-encounter / per-country tests, and see
`tests/integration/test_document_chain.py` for the end-to-end
CIF → FHIR chain guard.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
