# Data-Model & Completeness Conventions — cross-session compliance rules

**Status:** Active (since 2026-07-06).
**Audience:** any session or implementation agent working on one of
the chains in the FHIR completeness fix-point registry
(`docs/design-notes/2026-07-06-fix-point-registry.md`).
**Positioning:** a supplement to
[`implementation-rules.md`](implementation-rules.md) (whole-project
invariants) and
[`fhir-data-generation-logic.md`](fhir-data-generation-logic.md)
(Layer 4). This file adds only the rules that are specific to
completeness fixes — existing rules are **not restated; they are
cross-linked** (duplication is against this project's own conventions).
When in doubt, apply the four judgment axes: **data quality,
clinical coherence, maintainability, conceptual fit**.

---

## 0. Read first (prerequisites)

1. [`implementation-rules.md`](implementation-rules.md) — the
   whole-project invariants (canonical helpers, determinism,
   silent-no-op defense, verification gates). **The rules in this
   supplement do not override them; they add to them.**
2. [`../design-notes/2026-07-06-fhir-completeness-and-data-model-unification.md`](../design-notes/2026-07-06-fhir-completeness-and-data-model-unification.md) — background and goals (why this convention set is needed).
3. `docs/design-notes/2026-07-06-fix-point-registry.md` — status,
   dependencies, and verification steps for the FP you are about to
   tackle.

---

## 1. FHIR Completeness Contract (the project's new first principle)

Promote **"the clinical intent an author wrote in a YAML file must
reach the FHIR output"** to an invariant. Three classes of
incompleteness are defined (background doc §1); none may be
introduced anew:

- **C1 Silent-drop forbidden.** A YAML key that is silently defaulted
  or discarded before being read is disallowed.
- **C2 Degenerate forbidden.** A FHIR element that ships as a no-op,
  a placeholder, or a value identical across every patient is
  disallowed.
- **C3 Missing-structure forbidden.** A resource or event expected by
  the disease / encounter definition and not emitted is disallowed.

Every new feature or fix must prove for itself that it introduces no
new C1 / C2 / C3 (see the §6 checklist).

---

## 2. YAML key lifecycle rules (C1 defense)

### 2.1 "Do not ship a YAML key that is never read"

When you add a new YAML key, either wire the consumer code in the
**same PR** or do not add the key. This is the YAML analogue of
`implementation-rules.md` §9-5 "no aspirational scaffolding".

### 2.2 Make `extra="forbid"` the default for YAML-loaded Pydantic models

- `PatientProfile` (`clinosim/types/config.py::PatientProfile`) is the reference. Every new
  YAML-loaded `BaseModel` gets `model_config = ConfigDict(extra="forbid")`
  **from the start**.
- `extra="ignore"` (i.e. silent-drop) is not used; `DiseaseProtocol`
  is `extra="forbid"`.
- `extra="allow"` is not used either: an open map is a typed
  `dict[str, X]` field (`EncounterConditionProtocol` moved to
  `extra="forbid"` in issue #2845; the guard is
  `test_configuration_spec_guards.py::test_no_extra_allow_models`).

### 2.3 Defend the raw-dict path too

`extra="forbid"` on `DiseaseProtocol` rejects an unknown **top-level**
key only. Nested containers typed `dict[str, Any]` (drug entries,
complication entries, and the like) are read with `.get()`, so a typo
inside them would be silently dropped. Two defences cover them: the
nested blocks that have a model in
`clinosim/modules/disease/protocol_blocks.py` are validated at load,
and `tests/unit/modules/disease/test_disease_yaml_key_coverage.py`
keeps a key allowlist for the complication entries and the encounter
YAMLs. A new nested key lands in the model or the allowlist first; the
diff on it is the review point.

### 2.4 Record intent even when deleting a key

If an orphan key cites clinical literature (TIMI, ACC-AHA, Tokyo
Guidelines, etc.), record "why we deleted rather than wired" in the
commit message or in an ADR before removing it. Do not let the
intent behind the data asset disappear.

---

## 3. Severity single-source-of-truth rules (FP-SEV-MODEL / finalised in AD-67)

- The canonical source of severity is the **disease YAML
  `severity.distribution` × `modifiers`**. The owner is
  `clinosim/modules/disease/severity.py`. The locale-side
  `severity_beta` / `severity_minimum` have been removed —
  **do not resurrect them** (`test_completeness_invariants.py`
  enforces zero readers).
- Sampling uses `sample_severity(protocol, person, rng) -> (category, score)`
  (inpatient — also returns the continuous score) and
  `sample_severity_category(distribution, modifiers, person, rng, minimum) -> category`
  (ED shared). The category ↔ score boundaries are **defined once**
  in `SEVERITY_SCORE_RANGES` + `category_from_score`.
- **Forbidden**: hard-coded 0.3 / 0.7 thresholds at call sites
  (`category_from_score` is the single source). Do not carry the
  minimum in two places (it lives in the protocol's
  `minimum_severity` and is applied inside `sample_severity_category`).
- Inpatient (`population/engine` → `inpatient`) and ED
  (`emergency`) ride the same primitive.
- Modifier conditions split into person-derived (EVALUABLE) and
  disease-intrinsic (RESERVED_INTRINSIC, currently skipped). An
  unknown condition raises at load time via
  `_validate_severity_block`.

---

## 4. Do not create "generated but non-functional" (C2 defense)

### 4.1 Wire stage / severity together with the physiology consumer

Graded-stage diseases (the codes keyed in
`modules/patient/reference_data/stage_severity.yaml`: `N18` CKD, `I50`
HF, `J44` COPD, `J45` asthma, `I25` IHD, `I10`, and the other staged
chronic codes) **may not** add a `STAGE_SEVERITY` entry alone. You must land all four together:
(1) the stage → severity_score mapping,
(2) the `physiology/engine.py:initialize_state` consumer branch,
(3) the ripple through vitals / labs / prescriptions,
(4) the appropriate FHIR resource code.
"A severity_score no one reads" is C2.

### 4.2 The as-of-age pattern (FP-AGE reference implementation)

To render or compute time-dependent attributes (like age) correctly
across a multi-year simulation, use the **as-of-date function**
`_age_on(dob, on, fallback)` (`immunization/engine.py`; other sites
compute the as-of age locally). The call site passes the event date
(`event.timestamp`).

- **Group that does not touch the seed path** (output / narrative /
  LLM / labs): as-of-ifying only produces a display-value diff in
  the goldens → low risk.
- **Group that touches the seed path** (incidence decisions — RNG
  branches change): full golden regeneration + an ADR note is
  mandatory → separate phase.
- Groups that legitimately freeze at snapshot time (identity /
  household / height shrinkage) are not as-of-ified.

**Generalise this "does it touch the seed path?" two-phase split to
every determinism-touching change.**

### 4.3 Do not overload the wrong FHIR code

Forbidden: reusing a `Condition.stage` SNOMED type — for example,
"Tumor stage finding" (385356007) — for hypertension because "it's
close enough". If the correct code is not in the codes YAML, verify
against an authoritative source (NLM / WHO) and add it
(`implementation-rules.md` §6 — no fabrication).

### 4.4 A code that the problem list contradicts is resolved at emit, through one function

`E11.9` ("type 2 diabetes mellitus without complications") is contradicted by the patient's own `E11.2` / `E11.3` / `E11.4` ... entry (Issue #3873). The CIF keeps `E11.9` in `chronic_conditions` because it drives the diabetes follow-up spec (exact-code lookup), the base regimen and `has_condition(..., "diabetes")`; deleting it would change what the simulation does. Every *emit* site resolves through `clinosim/modules/population/condition_mutex.py` (`redundant_uncomplicated_diabetes_indices`, `without_redundant_uncomplicated_diabetes`, `principal_code_for_problem_list`): the FHIR Condition list (indices are kept, so other ids do not move), `Encounter.diagnosis`, the primary-condition match, the outpatient visit's principal diagnosis (`_visit_diagnosis_code`: the complication code) and the narrative problem lists (past medical history, the ordered problem list of the Assessment and Plan, the JP-CLINS history, the death-certificate comorbidities, the LLM chronic list). A new emit site that lists `chronic_conditions` calls the same function; no site re-implements the rule. A record written before the complication was first recorded has no complication in its own snapshot and still lists `E11.9`; the Condition builder marks that problem-list entry `inactive` with `abatementDateTime` = the first record that carries a complication code (`first_seen`), so no active `E11.9` stands beside the complication. Guard: `tests/unit/output/test_e119_diabetes_mutex_3873.py`.

The mutex rules (F31 drops F32 / F33, F33 drops F32; the E11.9 emit rule) are a reference-data table, `clinosim/modules/population/reference_data/condition_mutex.yaml`, validated at import by a Pydantic model; the functions above read it and a new code pair is a table row, not a branch. Guard: `tests/unit/modules/population/test_condition_mutex_table_4194.py`.

### 4.5 Maintenance dialysis is a typed marker

A CKD stage G5 person on maintenance dialysis carries a typed marker, `PersonRecord.maintenance_dialysis` / `PatientProfile.maintenance_dialysis` (Issue #4644; the CIF writes it only when true, so the record of any other patient is unchanged). `modules/patient/dialysis_marker.py::mark_maintenance_dialysis` sets it when the person has an `N18` problem at stage `CKD G5` and the person's own draw (`sha_bernoulli` of `patient.maintenance_dialysis.v1|<person id>`, no random stream) falls below the country's share (`locale/<country>/maintenance_dialysis_share.yaml`: US 0.62 from USRDS 2018 ADR dialysis prevalence over dialysis plus NHANES G5; JP 0.81 from the JSDT working-group estimate of 290,661 dialysis patients and 67,000 non-dialysis G5 in 2009); the mark is sticky. The profile then lists `Z99.2` beside the CKD problem and a record that lists it emits the `N18` problem as `N18.6` (JP folds it to `N18.5` through `locale/jp/code_mapping_diagnosis.yaml`; Issue #4648 makes it a Condition of its own from the dialysis onset). The marker is the only thing the outpatient dialysis visits (`dialysis_session` protocol) and the hemodialysis dose rows read to tell a dialysis patient: they do not re-derive it from the stage. Guard: `tests/unit/modules/patient/test_maintenance_dialysis_marker_4644.py`.

### 4.6 A record is coded by the stage the patient had then

A record states what was true at that record's time, so the CKD problem is coded by the stage the patient had then (Issues #4648, #4649). The staged `N18` problem takes its stage from the longitudinal history for the record's year, and for a year before the first snapshot of the run (the snapshot is seeded at the population's base year, which can follow the first simulated year) a person who already carries the problem takes the stage of the first snapshot instead of an empty one (`patient/activator.py::_stage_at_year`; the same rule for every staged code, Issue #4668). The end-stage diagnosis is a Condition of its own, not a re-coding of the CKD Condition: a Condition has one code, and the problem keeps one id across the patient's records (read by the encounter references), so a re-coding would state end stage disease in the records before it began (FHIR R4 Condition defines `code` as the identification of the condition, problem or diagnosis and `onset[x]` / `abatement[x]` as when it began and resolved, so a diagnosis with its own code and onset is its own Condition). The dialysis dependence entry `Z99.2` is dated from when the dependence began (`patient/dialysis_marker.py::dialysis_onset`: the first day of the year of the first G5 snapshot when an earlier snapshot held a lower stage, else the CKD onset). A record that lists `Z99.2` states the `N18` problem as `N18.6` (JP `N18.5`), keyed and referenced by that code with the `Z99.2` onset as its onset (`output/fhir_r4/conditions/conditions.py::_end_stage_problem_list`, `conditions/primary_ref.py::end_stage_aware_codes`, the one place a list is turned into ids, so the Condition, the encounter diagnosis and the procedure references stay consistent); a record before it keeps the staged `N18` Condition, which is inactive with its abatement at the first record that carries the end-stage one. Guards: `tests/unit/modules/patient/test_end_stage_condition_history_4648.py`, `tests/unit/modules/patient/test_ckd_stage_before_first_snapshot_4649.py`.

## 5. Clinical authoring rules (C3 defense)

### 5.1 Think of `course_archetypes` and `complications` together

When adding `course_archetypes` to an acute disease, the source of
worsening events (ICU transfer, DVT, delirium, SSI) is the
`complications:` block (course archetype = trajectory shape,
complications = discrete events). Trauma / post-op diseases have a
fallback trajectory tuned for inflammatory internal medicine that
is clinically incoherent for them, so write **`complications`
first, or together with `course_archetypes`** — never after. Template:
the `course_archetypes:` and `complications:` blocks of
`bacterial_pneumonia.yaml`.

### 5.2 Per-disease verification for disease authoring

Once you write new `course_archetypes` / `complications`, generate
that disease's cohort and grep the real output for
(a) worsening courses firing at non-zero rate and (b) the additional
Observation / narrative appearing on worsening days. Green tests
alone cannot catch C3 (`implementation-rules.md` §8 "grep real
output").

---

## 6. Implementation-session checklist (completeness-fix specific)

In addition to the workflow in `implementation-rules.md` §0:

1. **Before starting**: confirm the FP's Status and dependencies in
   the registry. If a dependency FP is not DONE, respect the order
   (especially FP-YAML-1 → 2 → 3, and FP-SEV-MODEL →
   archetype_modifiers / I10).
2. **C1 check**: every key in the YAMLs you touched is consumed
   (top-level and nested keys). Every existing YAML still loads under a
   model you added or enabled `extra="forbid"` on.
3. **C2 check**: the FHIR element you added is non-degenerate in
   the cohort (distributed across patients, not a default fallback).
4. **C3 check**: the resource that the disease / encounter expects
   actually shows up in the real output (grep).
5. **Determinism**: decide whether you touched the seed path →
   declare "byte-preserving refactor" or "new-feature with golden
   regeneration".
6. **On DONE**: update the registry's Status to DONE + append the
   PR / commit. Keep the completeness gate (FP-COMPLETENESS-GATE,
   `tests/unit/output/test_completeness_invariants.py`) green.

---

## 7. I / O interface at a glance (the boundaries this fix set touches)

| Boundary | Input | Output | Canonical seam |
|---|---|---|---|
| Disease YAML → simulation | `reference_data/*.yaml` | `DiseaseProtocol` | `load_disease_protocol` (top-level keys: `extra="forbid"`; nested keys: `protocol_blocks.py` models and the key-coverage test) |
| Severity decision | `event.severity` (float) / protocol distribution | `"mild|moderate|severe"` + score | `sample_severity` / `category_from_score` (`disease/severity.py`, FP-SEV-MODEL) |
| Age reference | `dob` + event date | as-of age (int) | `_age_on` (`immunization/engine.py`, FP-AGE) |
| code → display | `(system, code, lang)` | display string | `display(system, code, lang)` + an explicit fallback / `system_key_for` (code-mapping spec §4) |
| CIF → FHIR | structural + narrative CIF | FHIR R4 NDJSON | `fhir_r4/<theme>/` builders (registry-registered, existing) |
| Completeness verification | CIF / reference data | test result | `tests/unit/output/test_completeness_invariants.py` (FP-COMPLETENESS-GATE; the cohort-statistics audit axis is not implemented) |

Japanese counterpart: [`data-model-and-completeness-conventions.ja.md`](data-model-and-completeness-conventions.ja.md).
