# `clinosim.modules.document.narrative` — Stage 2 narrative generation pipeline

## Purpose

Implements the AD-65 Stage 2 narrative pass. `NarrativePass` walks
structural CIF (produced by
[`clinosim.modules.document`](../README.md) as stubs with
`narrative=None`) in (doc_type, language) group order and hands each
document to a `NarrativeGenerator`. Two generators exist:

- **`TemplateNarrativeGenerator`** — Stage 1 deterministic renderer;
  the default `TemplateNarrativePass` uses it and it also serves as
  the base layer inside the LLM path.
- **`LLMNarrativeGenerator`** — wraps the template generator and
  replaces `DocumentTypeSpec.llm_enabled_sections` with LLM output
  via `LLMService.complete_prompt` (AD-11 — all LLM calls through
  [`clinosim.modules.llm_service`](../../llm_service/README.md)).
  Provider failure falls back per document to template output. Opt-in
  is the explicit CLI choice
  `clinosim narrate --provider bedrock|ollama|vllm|openai_compatible|mock`
  — no env gate.

`NarrativeCache` is the layer-1 in-memory cache (clinical-context +
template-seed-hash key) for cross-patient section reuse; the layer-2
disk `PromptCache` lives inside `llm_service`.

## Scope

- **In scope**: two-pass architecture (`NarrativePass` abstract +
  `TemplateNarrativePass` + `LLMNarrativePass`); the two generators;
  `apply_replacement_strategy` per-section dispatch (`template_only`
  / LLM-driven); prompt-construction pipeline
  (`context.py` CIF→ctx factory + helpers, `scenario_spine.py`
  disease / encounter protocol → NarrativeSpine, `fact_extractor.py`
  FactTag materialisation (AD-65 E2), `section_extractor.py`
  per-COMPOSITION-section slicing (AD-65 E3)),
  `template_generator.py` + `renderers/` placeholder engine and
  per-document / per-section renderers (vitals / discharge /
  home-med / hedging placeholder resolution),
  chronic-disease SOAP resolver (`_chronic_soap.py` — the disease
  YAMLs cover acute inpatient only; chronic conditions
  appear as ICD-10 codes and need a separate SOAP template
  library; a plan names a drug class as continued only through the
  entry's `plan_medications`, for a class the patient has an active
  prescription of, Issue #4875), hedging phrase pool (`_hedging.py` — enforces
  "Template = adequate density on its own"), narrative-interpretation
  thresholds (`_narrative_interpretation_thresholds.py`), narrative
  cache (`cache.py`), semantic-check gate (`semantic_check.py` —
  the verification gate for non-deterministic LLM output where
  byte-diff no longer applies), `DocumentTypeSpec` registry
  ([`registry.py`](registry.py) — 6-layer validated document-type
  spec loader + `specs_for_country` + `specs_for_encounter_type`
  filters + `AD-64` `encounter_types_supported` empty-tuple
  gotcha).
- **Out of scope**: LLM provider I/O
  ([`llm_service`](../../llm_service/README.md)); stub emission
  ([`document`](../README.md)); FHIR
  `Composition` / `DocumentReference` serialisation
  ([`output/fhir_r4/documents/`](../../output/fhir_r4/documents/README.md)).

## Public API

Package `__init__.py` re-exports four symbols; the rest are
imported from submodules by callers that need them:

```python
from clinosim.modules.document.narrative import (
    TemplateNarrativeGenerator,   # Stage 1 deterministic
    LLMNarrativeGenerator,        # template base + per-section LLM replacement
    NarrativeCache,               # layer-1 in-memory cache
    apply_replacement_strategy,   # section-level replacement dispatch
)
from clinosim.modules.document.narrative.passes import (
    NarrativePass,                # abstract
    TemplateNarrativePass,        # default (Stage 1)
    LLMNarrativePass,             # narrate --provider {bedrock|ollama|mock}
)
from clinosim.modules.document.narrative.registry import (
    DocumentTypeSpec,
    load_document_type_specs,     # () -> {DocumentType: DocumentTypeSpec}
    specs_for_country,            # (country) -> list[DocumentTypeSpec]
    specs_for_encounter_type,     # (encounter_type) -> list[DocumentTypeSpec]
)
from clinosim.modules.document.narrative.context import build_narrative_context
    # (record, encounter, document_type, day_index, country, ...) -> NarrativeContext
    # (unit-test factory; NarrativePass builds its ctx inline and shares
    #  _build_safety_skips / _build_newborn_workup with it)
from clinosim.modules.document.narrative.scenario_spine import build_narrative_spine
    # (disease_protocol, encounter_protocol, archetype) -> NarrativeSpine | None
from clinosim.modules.document.narrative.fact_extractor import extract_all_facts
    # (patient_dict, encounter_dict, ctx) -> list[FactTag]
from clinosim.modules.document.narrative.section_extractor import extract_for_composition
    # (ctx, spec) -> {section_key: SectionFacts}
from clinosim.modules.document.narrative.semantic_check import check_narratives, load_expectations
```

## Determinism

- **`TemplateNarrativeGenerator` is byte-deterministic** — the entire
  Stage 1 output is a pure function of the structural CIF + template
  seed. `TemplateNarrativePass` is the default and preserves
  byte-diff across runs.
- **`LLMNarrativeGenerator` is non-deterministic** on real backends.
  `semantic_check.check_narratives(cif_dir, version_id, …)` is the
  β-JP-1 verification gate that replaces byte-diff for the LLM path.
- **NarrativeCache seed_hash** (N-chain adv-1 C-1) — the cache key
  includes `sha256` of the template seed text so cross-patient reuse
  is structurally sound (a wrong-patient hit would change the seed
  hash and miss the cache).
- **Group walk order** (AD-65) — `NarrativePass` walks documents
  grouped by (doc_type, language) so a single prompt prefix is
  reused for a batch → the Bedrock prompt-cache 5-minute TTL hits
  maximally. `LLMNarrativePass` inherits the same walk order for
  drop-in cache friendliness.
- **fact-first data** (AD-65 E2) — `NarrativePass` populates
  `ctx.materialized_facts` (and `ctx.section_facts` for Composition
  specs) on every context. No code currently reads these fields to
  reject LLM numbers that are absent from them; the LLM-path
  guard is `check_narratives`.

## Dependencies

- `clinosim.modules.llm_service` — `LLMService.complete_prompt` +
  `LLMTaskType` / `LLMResponse` (LLM path only).
- `clinosim.modules.document` — `specs_for_country`,
  `DocumentType` re-export, `reference_data_loaders`, a few
  `engine` helpers (`SHIFT_HOURS` / `SHIFT_SCHEDULE`,
  `_compute_los_days`; not `document_enricher` itself) and the
  `audit` JA-char constants (`semantic_check.py`).
- `clinosim.modules._shared` — `get_attr_or_key`, `is_jp`,
  `practitioner_name`.
- `clinosim.modules.observation.pediatric_ranges` —
  `age_in_completed_months`, `pediatric_vital_range` (a child's
  heart-rate limit in the outpatient SOAP Assessment, Issue #2986).
- `clinosim.modules.health_checkup.engine` — `checkup_lab_names`
  (lazy import in `renderers/section_builders/jp_clins.py`).
- `clinosim.log` — the simulation log (`passes.py`).
- `clinosim.modules.renal.aki_response` — `aki_active_from_records`,
  `fever_persists_from_records`, `metabolic_findings_unresolved_from_records`
  (the discharge-instruction gates, `renderers/_resolvers.py`),
  `discharge_findings_unresolved_from_records` (the nursing discharge line,
  `renderers/section_builders/nursing.py`).
- `clinosim.modules.clinical_course.complications` —
  `complication_names`, `normalized_complications` (`passes.py`,
  `context.py`); `clinosim.modules.clinical_course.complication_dx` —
  `complication_diagnosis_code`, `diagnosis_category`
  (`renderers/section_builders/discharge_summary.py`);
  `clinosim.modules.clinical_course.complication_labels` —
  `complication_label` (the display label of a complication token, used by
  the hospital-course, ICU-stay, progress-note, discharge-summary and
  outpatient builders; the narrative package no longer defines it).
- `clinosim.locale` (`i18n.t`, `loader`, `localized`, `free_text`),
  `clinosim.countries`, `clinosim.codes` — localization and
  code-display lookups.
- `clinosim.datafiles` — `load_data_yaml`;
  `clinosim.reference_data` — `load_reference_yaml`.
- `clinosim.modules.disease.protocol` — `load_disease_protocol` for
  scenario spine extraction.
- `clinosim.modules.encounter.protocol` —
  `load_encounter_condition` for outpatient / ED templates.
- `clinosim.types.document` — `NarrativeContext`, `NarrativeOutput`,
  `DocumentType`, `FormatType`, plus `NarrativeGenerator` Protocol.
- `clinosim.types.clinical` — `ClinicalDocumentNarrative`,
  `NarrativeVersionManifest`.
- `hashlib.sha256` — cache key derivation.
- `yaml`.

## Constants and configuration

- **`_narrative_interpretation_thresholds.py`** — every scalar the
  template generator uses when narrativising a lab or vital value
  (`"BP is slightly elevated"` vs `"markedly elevated"`) is lifted
  here with a clinical citation (Issue #637 sweep).
- **`_hedging.py`** — hedging-phrase pool with the "SCENARIO-derived
  (未確定) information" contract: the template MUST hedge on values
  it did not observe directly.
- **Document-type spec YAML** — lives in
  [`../reference_data/document_type_specs.yaml`](../reference_data/document_type_specs.yaml)
  (owned by the parent `document` package but loaded from here). The
  registry loader `_validate_document_type_specs` runs the standard
  6-layer defense.
- **`DocumentTypeSpec.stage2_strategy`** — `"template_only"` skips
  the LLM entirely; other values dispatch to
  `apply_replacement_strategy` per section.
- **`DocumentTypeSpec.llm_enabled_sections`** — allowlist of
  section keys the LLM path is permitted to replace; any section
  not in the list stays as template output.
- **`DocumentTypeSpec.encounter_types_supported`** — AD-64 α-min-2
  empty-tuple gotcha: an EMPTY tuple means "matches ALL encounter
  types", so inpatient-only specs MUST declare
  `[inpatient, icu, rehab_inpatient]` explicitly to prevent
  outpatient / ED leakage.

## Template-time value resolution (Issue #819 chain, PRs #828/#831/#832/#833)

The template layer feeds the LLM. Any raw enum, staff-id, or
untranslated token that appears in the template output is preserved
verbatim by the LLM (the prompt requires it), so those tokens end up
in the deployed FHIR narrative unless the template resolves them
first. Two symmetric defenses coexist:

- **Source fix (preferred, template layer)** — the template rewrites
  raw values BEFORE the LLM sees them.
  - `NarrativeContext.roster_map` (added PR #831) is `{staff_id:
    staff_dict}` loaded from `hospital.json` by
    `NarrativePass._load_roster()` and threaded into every ctx.
    `template_generator._resolve_staff_name(staff_id, roster_map)`
    maps `DR-CA-002` → `加瀬 幸男`. Falls back to the raw id when
    unknown — never fabricates. The role suffix is omitted because
    every outer template already carries the role indicator
    (`Assigned nurse: {name}`, `Primary surgeon: {surgeon}`); prior
    to Phase 1d-71 the composed line stated the role twice (e.g.
    `Assigned nurse: George York (physician)`).
  - Lang-aware localizer wrappers (Phase 1d-61/62 unified-i18n
    API) let callers drop the outer `if lang == "ja":` gate around
    per-locale data-pipeline lookups (drug names,
    oxygen devices). Each is a no-op when the target locale has
    no lookup table (today: any `lang != "ja"`):
    - `clinosim.locale.free_text.localize_free_text(name, lang)` —
      the free-text name translator (locale layer, Issue #2367).
    - `_replacement_localization.localize_oxygen_device(device,
      lang)` (re-exported from `replacement_strategy`) — the clinical
      label of `locale.loader.oxygen_device_label` (`llm_prompt_labels.yaml`
      `oxygen_device`, else the device's SNOMED CT display), the same
      label the FHIR device concept carries in `text` (Issue #3023).
    - `_replacement_localization.localize_token(raw, section, lang)` —
      severity / arrival-mode / risk-level / Barthel-band tokens.
    - `_replacement_localization.localize_lab_names_in_sections(sections,
      lang)` — the LLM-output post-processor that swaps English prose lab
      names for their names in `lang`.
    Every helper takes the document language; none is fixed to Japanese
    (Issue #3196). Adding a new locale is a data-only extension of the
    underlying YAML (see `clinosim/locale/shared/llm_prompt_labels.yaml`)
    — no code change.
- **Backstop (post-hoc walker)** — `_localize_practitioner_ids_in_text`
  in `output/fhir_r4/documents/composition.py` (PR #828). Regex-
  substitutes any surviving staff-id in `Composition.section[].text.div`
  at FHIR-emit time. Kept as defence-in-depth for pathways that
  bypass the template layer (e.g. LLM output that drifted from
  verbatim-preservation).

Add a new resolver / localizer at both layers when a new raw token
class shows up in the deploy — the template fix eliminates the leak
at the source, the walker catches drift.

## Directory contents

```
clinosim/modules/document/narrative/
  __init__.py                              re-exports 4 symbols (2 generators + NarrativeCache + apply_replacement_strategy)
  passes.py                                NarrativePass ABC + TemplateNarrativePass + LLMNarrativePass
  registry.py                              DocumentTypeSpec + loader + filters (6-layer validated)
  context.py                               build_narrative_context (CIF → NarrativeContext) + _build_safety_skips / _build_newborn_workup
  scenario_spine.py                        build_narrative_spine (protocol → NarrativeSpine, AD-65 E1)
  fact_extractor.py                        extract_all_facts (FactTag list, AD-65 E2)
  section_extractor.py                     extract_for_composition (per-COMPOSITION section, AD-65 E3)
  template_generator.py                    TemplateNarrativeGenerator + placeholder engine (per-document rendering split into renderers/)
  renderers/                               per-document renderers (progress_note / nursing_shift_note / ed_triage_note / composition_sections + shared helpers) and section_builders/ (one module per Composition section family)
  renderers/_disease_exam.py               admission_exam / exam_findings — the exam of the disease the patient is admitted for (Issue #3245)
  renderers/_exam_agreement.py             agreeing_clauses / arrival_vital_states — an exam clause dropped when the arrival reading contradicts it (Issues #3243, #3245)
  lab_timeseries.py                        lab time-series helpers for narrative rendering; group_draws (rows of one analyte close in time are one draw, Issue #3457); select_notable_labs (the abnormal labs a note cites, Issue #3230)
  _notable_labs.py                         notable_lab_entries: wording of those labs for the template Assessment and the LLM context
  _hospital_course.py                      sentences of the discharge-summary hospital course (treatments, procedures, complications, significant results, medication changes, condition at discharge, readmission; Issue #3246)
                                           bleed_withheld_sentence — an anticoagulant or antiplatelet a bleed held in hospital, not prescribed at discharge (Issue #4294)
  _drug_names.py                           administered_drug_key / administered_drug_label / administered_drug_name — the one reading of a drug named from a medication row, shared by MAR, discharge and outpatient notes (Issue #3560)
  _icu_stay.py                             ICU-stay statements of the progress note, nursing shift note and discharge summary course (Issue #3555)
  _localization.py                         JA/EN narrative-token localization helpers (META #1633 P6 slice 1)
  _template_helpers.py                     Template-rendering primitives (_label / _resolve_staff_name / _render_home_med_name / _pick_localized / _fill_template_placeholders / vital-placeholder resolution / fallback constants — META #1633 P6 slice 2)
  _narrative_utils.py                      Miscellaneous narrative helpers (nursing-content lookup / vitals-for-day / SHA-driven autopsy gate / age-at / ISO-datetime parse / chief-complaint keyword / encounter-salted pool pickers / PE clause rewrite — META #1633 P6 slice 3)
  llm_generator.py                         LLMNarrativeGenerator (template base + per-section LLM replacement)
  replacement_strategy.py                  apply_replacement_strategy dispatch (strategy applicators only; helpers extracted to the four files below)
  _replacement_localization.py             Severity / oxygen-device / arrival-mode / Barthel-band token lookups + LLM-output lab-name post-processor (English prose name → document language) (lab names from `lab_display.yaml`) (META #1633 P6 replacement slice 1)
  _replacement_renderers.py                Per-section rendering helpers (chronic list / newborn workup / vitals-for-day / supplemental-O2 / med lists / abnormal labs / lab trend / lab carry-forward / key procedures / stay-phase — META #1633 P6 replacement slice 2)
  _patient_info_renderers.py               Patient demographics / biometrics / health-literacy renderers + _localize_token enum lookup (META #1633 P6 replacement slice 3)
  _extra_context_builder.py                _build_extra_context + _writing_day_of — composes every renderer into the LLM-prompt context dict (META #1633 P6 replacement slice 4)
  _prescription_line.py                    prescription_bits — the dose / route / frequency / days of a prescription line, shared by the ED take-home Rx, discharge summary and outpatient SOAP (Issue #3389)
  _safety_skips.py                         safety_skip_line — one phrasing of drug-safety skip events for template + LLM paths (Issue #2519); progress_note_safety_skips — the in-stay events a daily note states, one hold per drug and each avoidance once per drug identity; an interaction below contraindicated severity is worded as an interaction risk; a switch dated after the note's own hospital day is not stated yet (`known_by_hospital_day`; a stop is stated only in the note whose period holds its stop order, by `drug_stop_status`, Issue #3963; also applied to the LLM prompt of every document by its writing day, the whole-stay documents keeping every event; Issues #3411, #3458, #3914, #3943)
  _vitals_line.py                          format_vitals_line — one formatter for vital-signs one-liners across narrative styles (Issue #2523)
  _as_of.py                                in_force_at / recorded_by / results_known_at / results_after / procedures_started_by / procedures_after — filter records to a document's authored time (Issues #3236, #3241, #3396, #3468)
  cache.py                                 NarrativeCache (layer-1 in-memory, seed_hash keyed)
  semantic_check.py                        check_narratives (β-JP-1 verification gate)
  _hedging.py                              hedging phrase pool
  _chronic_soap.py                         chronic-disease SOAP resolver (v9 density fix)
  _visit_reason.py                         visit_kind / kind_lines / vital_findings / next_visit_line / join_sentences / known_conditions_tail — outpatient SOAP by visit reason (Issues #3249, #3251, #3252); join_sentences joins sentences without doubling a terminator (Issue #3410)
  _medication_plan.py                      note_medications / drug_stop_status / ranked_medication_names / cap_names — the drugs a daily note's plan names, by tier (Issue #3247); the stop orders as of the note's time, one source of the continue / stopped lists and the stop lines (Issue #3963)
                                           + renal_dose_changes_in_period — the renal dose changes of the note's period, stated with their new regimen; a dose change is not a stop (Issue #4316)
  _nursing_shift_items.py                  nursing_shift_item_lines — the ordered registry of nursing-shift-note items (Issues #3478 and after)
  _progress_course.py                      post_procedure_line / lab_course_lines / diet_line / rehab_line / discharge_planning_line — the hospital course in the daily note
  _progress_state.py                       finding_states — one state per vital finding of a daily note, with a borderline band between the entry limit and the `exit_margin` (Issue #3964)
  _progress_exam.py                        progress_exam_findings / course_line / consciousness_assessment_line / agreeing_clauses — the daily note's exam and course against the period's vitals
  _progress_symptoms.py                    respiratory_symptom_line — the breathing course in the daily note's Subjective, new / resolved by the same `finding_states` as the Objective (Issue #4016)
  _state_change.py                         Transition / classify_transition — the course words of the notes (new, persisting, improving, worsening, resolved, stable, ...) and the named rules that choose them: FindingCourseRule, LabFlagTrendRule, LabMeaningfulChangeRule, RespiratoryDirectionRule (Issue #4503)
  _outpatient_results.py                   known_labs / latest_lab_stage / note_time — the results and chronic stages known at an outpatient note
  _interval_events.py                      interval_event_line — the admissions and ED visits since the previous visit (Issue #3407)
  _next_visit.py                           next_visit_days — the scheduled next visit (Issue #3465)
  _ros_contradictions.py                   contradicted — the ROS negatives the record contradicts (Issue #3391)
  _narrative_interpretation_thresholds.py  interpretation cutoff scalars (Issue #637)
  reference_data/
    chief_complaint_variants.yaml          chief-complaint phrasing variants (load_chief_complaint_variant_rules)
```

Chief-complaint variants may carry visit conditions (`min_age`, `max_age`, `onset_types`, `encounter_types`); only the variants the visit meets are picked, by a SHA-256 index of patient and encounter id (Issue #3275).

The subpackage has **no `audit.py` and no `enricher.py`**; apart
from `chief_complaint_variants.yaml`, reference data lives in the
parent `document` package.

## Enricher wiring

Not applicable — the passes are invoked by the CLI (`narrate`
subcommand) after the encounter loop completes, not via
`register_builtin_enrichers`. The parent `document` package's
`document_enricher` produces the stubs the passes consume.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| CLI `narrate` subcommand | [`clinosim/simulator/cli_narrate.py`](../../../simulator/cli_narrate.py) | Instantiates `TemplateNarrativePass` (default) or `LLMNarrativePass` (per `--provider`) with `cif_dir` / `version_id` / `country` and calls `.run()`. |
| Document package | [`clinosim/modules/document/__init__.py`](../__init__.py) | Re-exports `DocumentTypeSpec` + spec loader / filters from `registry`. |
| FHIR document builders | [`clinosim/modules/output/fhir_r4/documents/`](../../output/fhir_r4/documents/README.md) | Read `ClinicalDocumentNarrative.sections` / `text` (populated by these passes) into `Composition.section[].text.div`. |
| Semantic-check CLI | `clinosim check-narratives` ([`cli_narrate.py`](../../../simulator/cli_narrate.py) `_run_check_narratives`) | Calls `check_narratives` (5 axes, optional expectations YAML) over a narrative version. |

## Testing

```bash
pytest tests/unit -k narrative -q
pytest tests/unit -k template_narrative -q
pytest tests/integration -k document_chain -q
```

Fixture golden narratives live under
`tests/fixtures/patient_profiles/<profile>/llm-mock/<document_id>.json`
(one file per document) — the mock provider replays them deterministically so `LLMNarrativePass`
tests stay I/O-free.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
