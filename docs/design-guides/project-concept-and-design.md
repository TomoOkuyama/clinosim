# clinosim Project Concept & Design — catch-up doc

**Status:** Active (since 2026-07-03).
**Audience:** any new developer or implementation agent reading
their first "what is this project and how is it built"
overview. The rulebook lives in
[`implementation-rules.md`](implementation-rules.md); the detailed
architecture lives in [`../architecture/`](../architecture/README.md) (design principles, architecture notes and the full ADR set).

---

## 1. Project concept (the goal)

**clinosim is a high-quality generator of EHR / EMR sample datasets.**
Every judgment axis is **data quality, clinical coherence, and
realism of the data.**

The 9 confirmed user requirements (verified at the 2026-07-02 grand
design review):

1. High-quality EHR / EMR dataset generation is the goal (sample
   data for research, development, product demos).
2. Output is multi-format by design, **FHIR R4 first** (Bulk Data
   NDJSON); CSV is also available. SS-MIX2 and HL7 v2 are not implemented.
3. Data is born from an event-driven **forward simulation**:
   demographics → outpatient / disease scenario firing → hospital
   visit event firing → labs / interview / procedure → condition
   change.
4. Main pipeline + module composition. **Module responsibilities
   are clearly decomposed** so that adding a module alone can
   generate a new kind of data.
5. The intermediate representation **CIF** (Clinical Intermediate
   Format) is a **two-layer split: structural CIF + narrative CIF**.
   FHIR is generated from both.
6. **Narrative is swappable**: template generation → later regenerate
   with Bedrock / local LLM → regenerate FHIR — each stage runs
   independently (narrative is versioned).
7. Narrative has a per-information-type prompt and is generated
   through a **unified interface** whose input is patient profile /
   scenario / structural CIF.
8. **Data-driven**: static definitions (vital-sign values, codes,
   etc.) are not written in Python — they live in YAML.
9. **Multi-country**: US default + JP already implemented. Country-
   specific information (My Number, insurance, care conventions) is
   defined in YAML / JSON so that other countries can be added
   through the same shape.

## 2. Pipeline overview

```
 population (demographics / households)                   Layer 0-1: reference YAML
   └→ scenario firing (36 diseases / 47 encounters)         (disease / encounter protocols,
        └→ encounter simulation (inpatient / ED / outpatient) locale, codes)
             ├ physiology-state transition (daily loop)
             ├ orders / labs / vitals / MAR / procedures
             ├ POST_ENCOUNTER enrichers (device → prophylaxis → hai → antibiotic → imaging → … → triage → nursing_assignment → document)
             └→ POST_RECORDS enrichers (nursing flowsheet, immunization, …)
   ↓
 ★ CIF (the sole simulation output, AD-17)
   ├ cif/structural/patients/<enc>.json   … Stage 1, structural, immutable
   └ cif/narratives/<version>/documents/… … Stage 2, narrative, versioned + swappable (AD-65)
   ↓
 format adapters (read only from CIF)
   ├ FHIR R4 NDJSON (the fhir_r4/<theme>/ builders, registry-registered) ← the current primary output
   └ CSV
```

- **Three-stage CLI (AD-37)**: `clinosim simulate` (→ structural CIF)
  → `clinosim narrate --provider template|mock|ollama|bedrock|vllm|openai_compatible` (→
  `narratives/<version>/`) → `clinosim export-fhir --narrative-version X`.
  That is the concrete embodiment of requirement 6 (swappability).
- **Determinism (AD-16)**: every random draw comes from a hierarchical
  sub-seed. The same options give byte-identical output (no code path reads the wall clock).
- **★ For the detailed version of this diagram** (an end-to-end
  trace with actual file and function names), see
  [`data-generation-walkthrough.md`](data-generation-walkthrough.md).
  New contributors should grasp the overview here first, then follow
  the walkthrough to trace one patient's generation concretely.

## 3. Layers and responsibility split

| Layer | Contents | Location |
|---|---|---|
| 0 | International code systems (LOINC / ICD / RxNorm / JLAC10 …, EN-first) | `clinosim/codes/` |
| 1 | Reference-data YAML (disease / lab / locale / hospital config) | `modules/*/reference_data/`, `locale/`, `config/` |
| 2 | Loader (cached + fail-loud validation) | inside each module |
| 3 | CIF generation (simulator + 41 modules) | `simulator/`, `modules/` |
| 4 | Output adapter (FHIR builders and others) | `modules/output/` |

- **41 modules** (see `MODULES.md` for the map). They split into
  always-on (mandatory in the clinical cascade: device → hai →
  antibiotic / imaging / document / triage / nursing_assignment,
  etc.) and opt-in.
- Inter-module dependencies are limited to those declared in a
  module's README `Dependencies` block plus `types/` / `codes/` /
  `locale/`. Writes into CIF go through `extensions[<module>]` (a
  new typed field on a core type is Base-only).
- **Extension goes through three registries** (AD-56 / AD-58):
  adding a FHIR resource = `register_bundle_builder`; adding an
  output format = `register_output_adapter`; adding a generation
  pass = `register_enricher`. The dispatch body itself is never
  edited.

## 4. Narrative generation design (the concrete form of requirements 5–7)

```
 Stage 1 (inside simulation, document module):
   Emits only the ClinicalDocument stub (metadata + author + encounter
   binding, narrative=None).

 Stage 2 (post-simulation, narrate CLI):
   NarrativePass (ABC; walk = (doc_type, language) → patients in sorted
   order = optimal for the LLM cache)
     ├ TemplateNarrativePass … generator = TemplateNarrativeGenerator
     └ LLMNarrativePass      … generator = LLMNarrativeGenerator
           └ apply_replacement_strategy(spec.stage2_strategy)
                ├ template_only  → template output as-is
                ├ template_seed  → each section listed in
                │                  spec.llm_enabled_sections, one LLM
                │                  call per section; the template text
                │                  is the seed the LLM rewrites
                └ template_seed_bundle (what every LLM-enabled document
                                   type of the shipped YAML uses) → the
                                   same seeds in ONE call per document;
                                   on a JSON parse failure it falls back
                                   to per-section replacement
                     └ LLMService.complete_prompt()  ← the sole seam
                                                       for LLM calls
                                                       (AD-11)
                          ├ prompt: llm_service/prompts/{en,ja}/*.yaml (AD-40)
                          ├ retry + PromptCache (disk, prompt-hash)
                          └ NarrativeCache (in-memory, clinical-key + seed hash)
```

- **Unified input IF** = `NarrativeContext` (patient / encounter /
  labs / vitals / meds / diagnoses / disease_protocol / severity /
  archetype / day_index / narrative_spine / materialized_facts).
  Stage 2 assembles it from the structural CIF.
- **Generator contract** = the `NarrativeGenerator` Protocol
  (`types/document.py`), injected into the Pass.
- **Document type** is defined in `document_type_specs.yaml`
  (YAML-driven: LOINC / sections / encounter_types_supported /
  generation_frequency / stage2_strategy). Currently 18 doc types
  (H&P, progress, discharge, three nursing types including the
  3-shift shift note, outpatient SOAP, two ED types, admission care
  plan, nutrition care plan, rehabilitation plan, referral note,
  death certificate, death discharge summary, health checkup report,
  operative note, procedure note).
- **Verification**: template / mock = golden byte-diff (AD-66).
  Real LLM = `check-narratives` (a 5-axis semantic check: structure
  / facts_used / prohibited patterns / expected phrases / numbers).
- **Real LLM generation can run on a separate server**; the runbook is
  `docs/design-notes/2026-07-03-remote-llm-narrative-workflow.md`.

## 5. Multi-country design (requirement 9)

- Strict separation between `codes/` (international standards,
  locale-independent, EN required) and `locale/<country>/` (names /
  addresses / reference intervals / code_mapping) — AD-35.
- CIF is language-neutral (codes only, AD-30). Display is resolved
  at output time via `display(system, code, lang)` with an explicit
  fallback (code-mapping spec §4).
- Country dispatch goes through `is_jp()` / `lang_for()`;
  country → code-system dispatch through `system_key_for()` (single
  source).
- JP-specific: insurance / My Number (identity module, on by default; JP can opt out with `--no-jp-insurance`),
  long-term-care level, JLAC10 / YJ / K-code, JP-Core-compliant
  FHIR. The audit enforces **zero Japanese in US output; every JP
  display in Japanese for JP output**.
- Adding a new country = locale directory + language key added to
  the codes YAMLs + demographics YAML — that is the shape of the
  extension surface.

## 6. Quality-assurance machinery (the project's defining feature)

| Mechanism | Role |
|---|---|
| `pytest tests/unit` / `tests/integration` / `tests/e2e` | The three ordinary test tiers (selected by path) |
| `pytest tests/regression -m regression` | Narrative goldens byte-diff for the 6 canonical patient profiles (template + llm-mock, AD-66) |
| byte-diff | The merge gate for refactor PRs (FHIR NDJSON + narratives sha256 match) |
| `clinosim audit run` (AD-60) | 4-axis audit: structural / clinical / jp_language / **silent_no_op** (`lift_firing_proof` = proof that the feature actually fired) |
| `check-narratives` | The semantic gate for real LLM narratives |

**Silent-no-op — "it looks like it ran but it did not fire" — is the
biggest enemy of this project.** Past incidents drove a three-layer defense across the codebase: fail-loud
validation, canonical constants, and firing counters. Details:
`implementation-rules.md` §9.

## 7. Current state

- **Version**: the released version is `clinosim.__version__` (history in `CHANGELOG.md`; changes since the last release are in its `[Unreleased]` section). The generator covers 36 diseases and 47 outpatient / ED conditions, 41 modules, and emits up to 33 FHIR R4 resource types (some only for a US cohort). Longitudinal service lines (oncology and obstetrics: cancer chronic markers, chemo regimen cycles with per-cycle drug MedicationRequest / MedicationAdministration, radiation therapy Procedure, a time-boxed `TemporalStatePeriod` pregnancy lifecycle from conception through prenatal visits at gestational weeks 12/24/36 and the delivery encounter to postpartum, the newborn Patient chain, abortion outcome, and a Z37 past-birth problem-list-item derived from the state history) are described in `docs/reference/oncology-obstetric-service-lines.md` and in AD-71 (`docs/architecture/architecture-notes.md` §9).
- **MHLW forms**: the inpatient care plan, the nursing-need evaluation forms (A, B and C items; there is officially no "D table" form), the nutrition-management plan and the rehabilitation-implementation plan are generated.
- **FHIR completeness**: the number of incompleteness states in the final FHIR output (C1 silent-drop, C2 degenerate, C3 missing-structure) is driven to zero through the severity single source (disease YAML canonical, `disease/severity.py`), wired `archetype_modifiers`, `DiseaseProtocol` `extra="forbid"`, and a completeness-invariant gate (AD-67 / 68 / 69). Conventions: [`data-model-and-completeness-conventions.md`](data-model-and-completeness-conventions.md).
- **Not implemented**: output formats other than FHIR R4 and CSV (SS-MIX2, HL7 v2). Deferred items are tracked on the GitHub Issues board (see `docs/roadmap.md`).

## 8. Glossary

| Term | Meaning |
|---|---|
| CIF | Clinical Intermediate Format. The sole simulation output (two layers: structural + narrative). |
| Golden | The expected-output JSON for a canonical patient profile (for byte-diff regression). |
| lift_firing_proof | The mechanism in the audit's silent_no_op axis that proves "the feature actually fired" as an equality. |
| Scenario spine / facts | The set of fact tags extracted from structural CIF for narrative generation (the basis of hallucination prevention). |

Japanese counterpart: [`project-concept-and-design.ja.md`](project-concept-and-design.ja.md).
