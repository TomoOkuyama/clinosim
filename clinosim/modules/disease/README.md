# `clinosim.modules.disease` — disease-protocol registry + severity + acuity constants

## Purpose

Owns the disease-protocol registry — one YAML file per disease under
[`reference_data/`](reference_data/), loaded through a validated
Pydantic `DiseaseProtocol` model — plus the canonical severity /
acuity / drug-vocabulary constants and helpers that the simulator
reads when it drives a patient through admission, daily rounds,
imaging, orders, and discharge. Adding a new disease is a YAML-only
edit; no engine code changes.

Despite the name, the registry covers every **admission / encounter
protocol**: internal diseases (pneumonia, HF, MI, stroke, DKA, …),
trauma (crush injury, MVA hand fracture, …), and occupational injury
(industrial burn, electrocution, fall from height). Short outpatient
/ ED-only protocols live in a sibling registry under
[`clinosim.modules.encounter`](../encounter/README.md).

### Longitudinal cancer service line

Ten cancer sites — **C15** (esophagus), **C16** (stomach), **C18**
(colon), **C22** (liver), **C25** (pancreas), **C34** (lung),
**C50** (breast), **C61** (prostate), **C67** (bladder), **C71**
(brain) — are dispatched from the population's `chronic_prevalence`
marker into a longitudinal treatment chain rather than being
represented only as a chronic Condition. The chain crosses several
modules:
[`clinosim.modules.population`](../population/README.md) schedules
`chemo_visit` LifeEvents on the year calendar using
[`clinosim/locale/shared/chemo_regimens.yaml`](../../locale/shared/chemo_regimens.yaml)
regimens (e.g. FOLFOX q14d, CarboPem q21d, Trastuzumab q3w, LHRH q28d,
GemNabP, BCG intravesical, Temozolomide Stupp; C22 has no chemo regimen
yet and is treated through chronic oral TKIs);
[`clinosim.modules.order`](../order/README.md) emits per-cycle
MedicationRequest + MedicationAdministration for each Day-1 drug in
the regimen's `cycle_orders`;
[`clinosim.modules.procedure`](../procedure/README.md) emits
radiation-therapy Procedure resources; and lab derivation emits
tumor-marker labs (CEA, CA19-9, AFP, PIVKA-II, CA15-3, PSA). This
module retains ownership of the acute admission YAMLs; the 10
cancer codes above are chronic markers, not admission YAMLs.

**Male breast cancer (~1 % of C50)**: C50's female-only sex lock
is lifted (C51–C58 stay locked). The
[`clinosim.modules.population`](../population/README.md) sampler
consumes the `by_sex: {F: {bands}, M: {bands}}` prevalence schema
for `chronic_prevalence[C50]` and augments the male sub-population
in a second pass from the same population stream. US ICD-10-CM splits C50 into female-side (`C50.919`)
and male-side (`C50.929`) unspecified-site leaves; the diagnosis
adapter routes via
`map_diagnosis_code(code, country, sex=…)`. JP keeps identity
mapping `C50 → C50`.

Full schema (encounter shape, config layout, sub-seeds, follow-up
slice list): [`docs/reference/oncology-obstetric-service-lines.md`](../../../docs/reference/oncology-obstetric-service-lines.md).

## Scope

- **In scope**: `DiseaseProtocol` schema + child models
  (`HpiTemplate`, `PhysicalExamSystemFindings`,
  `PhysicalExamDayFindings`, `DischargeInstructions`, `NarrativeSpec`,
  `ImagingOrderSpec`, `DailyTrajectoryEntry`); the two loaders
  (per-disease and full-registry, both `@lru_cache`); severity
  distribution sampling with condition-based modifiers and minimum
  clamping; canonical severity category ↔ score mapping; canonical
  acuity-tier disease sets (`EMERGENCY_PRIORITY_DISEASES`,
  `CRITICAL_MONITORING_DISEASES`);
  drug-block route + duration validation (Issue #455 / #437 family);
  chief-complaint / target-LOS / department localization helpers.
- **In scope (import-time validation)**: every YAML is round-tripped
  through Pydantic (`extra="forbid"`) and additional
  `_validate_drug_*` passes reject dose ↔ route contradictions
  (fallback-relative), invalid escalation `type` values, missing
  duration in long-interval doses, localised-dose-key typos, and
  `route:` values outside the shared route vocabulary. The loader also
  fails loud on invalid severity blocks (`severity._validate_severity_block`),
  `archetype_modifiers` / `course_archetypes` / complication risk-factor
  vocabulary (validators in `clinosim.modules.clinical_course.engine`),
  and unknown state-var keys in `initial_state_impact` / `complications`
  (validators in `clinosim.modules.physiology.engine`). Last, it checks the
  nested protocol blocks against the models of `protocol_blocks.py`
  (`validate_blocks`): an unknown key or a wrong type at
  any depth names the file and the key path, and the protocol keeps the
  blocks as the dicts written.
- **Out of scope**: the physiology-state update mechanics that read
  a protocol at simulation time
  ([`clinosim.modules.physiology`](../physiology/README.md)),
  clinical-course trajectory selection
  ([`clinosim.modules.clinical_course`](../clinical_course/README.md)),
  outpatient / ED short-protocol data
  ([`clinosim.modules.encounter`](../encounter/README.md)), narrative
  templating ([`clinosim.modules.document.narrative`](../document/narrative/README.md)),
  disease-driven encounter emission logic
  ([`clinosim.simulator`](../../simulator/)).

## Public API

`__init__.py` exports the two reference-file accessors; consumers import everything else directly from the
submodules:

```python
# Reference-file accessors (file names only: nothing is loaded; safe in import-time validators)
from clinosim.modules.disease import (
    known_disease_ids,            # () -> tuple[str, ...]: every disease id with a reference YAML, in file-name order
    disease_yaml_path,            # (disease_id) -> Path of that id's reference YAML
)

# Schema + loaders
from clinosim.modules.disease.protocol import (
    DiseaseProtocol,
    HpiTemplate,
    PhysicalExamSystemFindings,
    PhysicalExamDayFindings,
    DischargeInstructions,
    NarrativeSpec,
    ImagingOrderSpec,
    DailyTrajectoryEntry,
    load_disease_protocol,        # (disease_id) -> DiseaseProtocol  (lru_cache=64)
    load_all_disease_protocols,   # () -> dict[str, DiseaseProtocol]  (lru_cache=1)
    # Drug-vocabulary helpers
    DRUG_BLOCK_ROUTE_FALLBACKS,
    ROUTE_DOSE_TOKENS,
    dose_route_tokens,
    dose_contradicts_fallback,
    dose_names_long_interval,
    # Alternative-drug lookup (drug_safety.suggest_alternative)
    alternatives_by_indication,   # (protocol, indication_tag, country) -> list[dict]
)

# Severity model
from clinosim.modules.disease.severity import (
    SEVERITY_CATEGORIES,          # ("mild", "moderate", "severe")
    SEVERITY_SCORE_RANGES,        # canonical half-open ranges
    category_from_score,          # (score) -> "mild"|"moderate"|"severe"
    sample_severity_category,     # (distribution, modifiers, person, rng, minimum) -> str
    sample_severity,              # (protocol, person, rng) -> (category, score)
    evaluate_condition,           # (condition, person) -> bool (modifier / risk-factor vocabulary)
    EVALUABLE_CONDITIONS,
    RESERVED_INTRINSIC_CONDITIONS,
    KNOWN_MODIFIER_CONDITIONS,
)

# Acuity-tier canonical disease sets
from clinosim.modules.disease.acuity import (
    EMERGENCY_PRIORITY_DISEASES,      # Encounter.priority = "EM"
    CRITICAL_MONITORING_DISEASES,     # q1-2h vitals
)

# Localization helpers (country → YAML key, chief complaint, department)
from clinosim.modules.disease.localization import (
    target_los_config,
    disease_chief_complaint,
    disease_chief_complaint_ja,
    disease_department,
)

# Discharge holds of home medications (Issue #4243)
from clinosim.modules.disease.discharge_holds import (
    discharge_hold_drug_keys,     # (protocol) -> frozenset of drug keys held at discharge (applies_at_discharge)
    held_home_medications,        # (protocol, home_medications, prescribed) -> home medications the hold kept off
    held_drug_keys,               # (hold) -> drug keys the hold covers (its protocol entry's class, Issue #4288)
    hold_resume_rule,             # (protocol, drug_name) -> HoldResumeSpec | None (Issue #4288)
    is_resumption_due,               # (hold, visit_day, chronic_conditions, *, creatinine) -> bool: restart due at this visit (Issue #4288; renal recovery, Issue #4350)
    resume_rule,                  # (hold) -> HoldResumeSpec | None: the restart rule of a held medication (protocol entry or AKI course, Issue #4350)
)
```

`load_disease_protocol` returns the same cached instance across calls
(treat as read-only). `load_all_disease_protocols` is a one-shot
convenience; both raise `ValueError` / Pydantic `ValidationError` on
any schema or validation failure.

## Determinism

- Severity sampling (`sample_severity_category`, `sample_severity`)
  is deterministic in `rng`; the callers (`clinosim.modules.population`
  hospitalization gate via `sample_severity`, and the ED path in
  `clinosim/simulator/emergency.py` via `sample_severity_category`)
  own the seed derivation. No sub-seed offset is registered because this
  module is not an enricher — it is imported directly by whoever
  needs the sampler.
- Everything else (loaders, validators, drug-vocabulary helpers,
  acuity sets, localization) is pure.

## Dependencies

- `pydantic` — schema + `extra="forbid"` validation.
- `yaml` — YAML parser.
- `numpy` — `np.random.Generator` for severity sampling.
- `clinosim.modules._shared` — `normalize_probabilities`
  (`fallback="raise"`).
- Lazy (in-function) imports used by the loader-time validators and
  localization: `clinosim.modules.clinical_course.engine`
  (`validate_course_archetypes`, `validate_archetype_modifiers`,
  `FALLBACK_PROBABILITIES`), `clinosim.modules.physiology.engine`
  (`validate_initial_state_impact`,
  `validate_complications_state_impact`),
  `clinosim.codes.route` (`iter_route_values`,
  `validate_yaml_route_value`), `clinosim.locale.text`
  (`resolve_text`).
- No dependency on `clinosim.simulator` (strict one-way boundary —
  simulator reads disease, never the other way).
- `clinosim.modules.clinical_course` — also `validate_complication_risk_factors` and `validate_complication_entries` (lazy, in-function imports).
- `clinosim.modules.order` — `START_DOSE_RULES`, `resolve_protocol_dose_ranges` (lazy, in-function import).
- `clinosim.codes.drugs` — `drug_key` (`discharge_holds.py`).
- `clinosim.codes.valuesets` — `concept_group`, `iter_chronic_codes` (`discharge_holds.py`), `patient_condition_names` (`protocol.py`, lazy; Issue #4288).
- `clinosim.modules.renal` — `aki_hold_resume_when`, `is_renal_recovered` (`discharge_holds.py`, lazy, in-function import; Issue #4350).
- `clinosim.modules.clinical_course.modifier_conditions` — `SEVERITY_MODIFIER_PREDICATES`, `PERSON_CONDITIONS`, `evaluate_person_condition` and `clinosim.modules.clinical_course.predicates` (`PLANNED`) (`severity.py`, module-level import: the severity-modifier vocabulary is a named-predicate registry of the clinical-course module, Issue #4489); `clinosim.modules.disease.reference_ids` (`disease_yaml_path`, to name the file of a rejected modifier).
- `clinosim.modules.order.permissive_hypertension` — `PermissiveHypertension` (`protocol_blocks.py`, module-level import: the model of a supportive item's `permissive_hypertension` block, Issue #4494); `clinosim.modules.clinical_course.modifier_conditions` — `SEVERITY_MODIFIER_PREDICATES` (`protocol_blocks.py`, the condition check of a severity modifier, Issue #4492).
- `clinosim.modules.order` — also `load_antibiotic_step_down_rules`, `step_down_entry`, `supportive_detail_raw`, `load_maintenance_iv_fluid_rules`, `classify_inpatient_supportive`, `load_volume_gate_rules` (`protocol.py`, `protocol_blocks.py`, lazy, in-function imports: the rule loaders of the protocol blocks they check). `clinosim.modules.clinical_course.modifier_conditions` — also `ARCHETYPE_HISTORY_NAMES`, `expected_severity_multiplier` (`severity.py`). `clinosim.modules.renal.aki_response` — also `lactate_hold_resume_when`. `clinosim.modules._shared` — also `get_attr_or_key` (`discharge_holds.py`).

## Constants and configuration

- **Disease YAML registry**: [`reference_data/`](reference_data/) —
  36 files today (one per disease id; filename = disease_id +
  `.yaml`). Each carries country-specific epidemiology, severity
  distribution + modifiers, presenting symptoms, physiology impact,
  daily trajectory archetypes, complications, order protocols
  (labs / vitals / imaging / medications), differentials +
  likelihood ratios + code progressions, drug protocols per country
  × role (`first_line`, `alternative_penicillin_allergy`,
  `mrsa_coverage`, `escalation`, `post_op`, `discharge_oral`,
  `hyperkalemia_management`, `alternative_beta_blocker_contraindicated`,
  …), target LOS + discharge benchmarks.
- **Severity canonical model** (`severity.py`):
  - `SEVERITY_CATEGORIES = ("mild", "moderate", "severe")`.
  - `SEVERITY_SCORE_RANGES = {"mild": (0.0, 0.3), "moderate":
    (0.3, 0.7), "severe": (0.7, 1.0)}` — half-open (upper-inclusive
    on `severe`). `category_from_score` is exactly consistent so a
    uniform draw inside a range re-derives its category.
  - `EVALUABLE_CONDITIONS` — modifier conditions this module knows
    how to evaluate against a `person` (ICD-prefix membership +
    age-threshold set); `RESERVED_INTRINSIC_CONDITIONS` — modifier
    tokens intentionally left to the caller
    (e.g. `anterior_wall_MI`); `KNOWN_MODIFIER_CONDITIONS =
    EVALUABLE_CONDITIONS | RESERVED_INTRINSIC_CONDITIONS`. YAML
    modifier keys outside this union raise at load time, naming the
    file and `severity.modifiers[i].condition`. Since Issue #4489 the
    three sets are derived from the registry
    `clinical_course.modifier_conditions.SEVERITY_MODIFIER_PREDICATES`
    (the reserved names are its `planned` entries) and
    `evaluate_condition` is a lookup in it.
- **Acuity-tier canonical sets** (`acuity.py`, Issue #563):
  two overlapping read-only sets, derived since Issue #4499 from the
  protocols' `traits` (`emergency_priority`, `critical_monitoring_days`;
  `traits.py`) — a disease's trait is a load-bearing clinical fact.
  Setting / removing a trait is a data-quality PR, not a refactor. The prior
  `subdural_hematoma` inconsistency (in `EMERGENCY_PRIORITY_DISEASES`
  but missing from `CRITICAL_MONITORING_DISEASES`) was the drift
  Issue #563 caught.
- **Drug-vocabulary helpers** (`protocol.py`, Issue #455 family):
  - `DRUG_BLOCK_ROUTE_FALLBACKS = {"discharge_oral": "PO",
    "escalation": "IV"}` — the two blocks whose readers substitute
    a default route when the entry omits `route`. Blocks with no
    substituting reader (`first_line`, `post_op`,
    `alternative_penicillin_allergy`, `mrsa_coverage`, …) are
    deliberately not validated to avoid failing the build on data
    that never reaches output.
  - `ROUTE_DOSE_TOKENS` — every route abbreviation the fallback
    check tokenises inside a free-text `dose`
    (`PO`, `IV`, `SC`, `IM`, `SL`, `PR`, `NG`, `TD`, `INH`, `NEB`).
    Word-boundary regex `_ROUTE_DOSE_RE` is load-bearing — a
    substring match false-positives on `PR` inside `PRN` and `NG`
    inside `remaining`.
  - `dose_contradicts_fallback(dose, fallback)` — returns True when
    the dose names routes AND the fallback is not among them.
  - Long-interval helper `dose_names_long_interval` — recognises
    `q<N><unit>` patterns beyond a threshold for
    `_validate_drug_block_duration_days`.

## Directory contents

```
clinosim/modules/disease/
  __init__.py                     known_disease_ids / disease_yaml_path (file names only)
  reference_ids.py                known_disease_ids, disease_yaml_path: the reference-file accessors
  laterality.py                   stroke_weakness_side / stroke_lesion_side (one side per stay, from a hash of the encounter id)
  protocol.py                     DiseaseProtocol + child models + loaders + drug validators
  severity.py                     severity categories / ranges / sampler / modifier evaluator
  protocol_blocks.py              typed models of the nested protocol blocks, checked at load (validate_blocks; Issues #4491-#4495)
  acuity.py                       EMERGENCY_PRIORITY / CRITICAL_MONITORING sets, derived from the traits
  traits.py                       DiseaseTraits (the `traits:` block read by core code), traits_of (Issue #4499)
  localization.py                 country → YAML key + chief complaint + department + target_los
  authored_steps.py               authored_step_los_floor: the shortest stay that reaches an archetype's last authored step, also the earliest day the state-based release may open (Issues #4551, #4633)
  discharge_holds.py              drug keys held at discharge + the home medications such a hold kept off (Issue #4243) + the restart rule of a held drug (Issue #4288)
  reference_data/
    <disease_id>.yaml             36 files (one per disease)
  SPEC.md                         extended design reference (not runtime)
```

The module has **no `enricher.py`, no `audit.py`**. It is not an
enricher.

## Enricher wiring

Not applicable — this module is a data + helpers layer, not an
enricher. It is not registered with `register_builtin_enrichers` and
has no seed offset in `ENRICHER_SEED_OFFSETS`. Every consumer imports
what it needs directly.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Simulator boot | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | Loads `load_all_disease_protocols()` once per run (imported via the `simulator/helpers.py` re-export). |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Reads `DiseaseProtocol` for admission orders, daily trajectory, drug protocols, target LOS; consults the acuity-tier sets to gate `Encounter.priority` and vitals sampling frequency. |
| Emergency / daily loop / vitals | [`clinosim/simulator/{emergency,daily_loop,vitals_pipeline}.py`](../../simulator/) | ED severity draw (`sample_severity_category`), `DiseaseProtocol` reads in the daily loop, the `critical_monitoring_days` / `respiratory_monitoring` traits (`traits_of`) for vitals frequency and continuous SpO2. |
| Discharge gate + rx | [`clinosim/simulator/{discharge_gate,discharge_rx}.py`](../../simulator/) | Uses `DiseaseProtocol.outcome_benchmarks` (`thirty_day_readmission`) + `discharge_oral` drug block; the authored free-text discharge criteria are under `planned:` and not read (Issue #4484). |
| Simulator helpers | [`clinosim/simulator/helpers.py`](../../simulator/helpers.py) | Backward-compat re-export of `disease.localization` helpers + `load_all_disease_protocols` (Issue #544). |
| Population | [`clinosim/modules/population/engine.py`](../population/engine.py) | `sample_severity` for the hospitalization gate. |
| Drug safety | [`clinosim/modules/drug_safety/engine.py`](../drug_safety/engine.py) | `alternatives_by_indication` for `suggest_alternative`. |
| Clinical course / procedure | [`clinosim/modules/clinical_course/engine.py`](../clinical_course/engine.py), [`clinosim/modules/procedure/engine.py`](../procedure/engine.py) | Modifier-condition vocabulary: since Issue #4489 it lives in `clinical_course/modifier_conditions.py`, which `severity.py` imports. |
| Narrative | [`clinosim/modules/document/narrative/{passes,template_generator}.py`](../document/narrative/) | Reads `DiseaseProtocol.narrative` templates + `HpiTemplate` + `DischargeInstructions`. |

## Testing

```bash
pytest tests/unit -k disease -q
```

Individual files:

- [`tests/unit/modules/disease/test_disease_yaml_drug_code_consistency.py`](../../../tests/unit/modules/disease/test_disease_yaml_drug_code_consistency.py)
  — every drug entry's code resolves in `clinosim/codes/`.
- [`tests/unit/modules/disease/test_disease_yaml_key_coverage.py`](../../../tests/unit/modules/disease/test_disease_yaml_key_coverage.py)
  — canonical key coverage across the 36 YAMLs.
- [`tests/unit/modules/disease/test_disease_protocol_extra_forbid.py`](../../../tests/unit/modules/disease/test_disease_protocol_extra_forbid.py)
  — Pydantic `extra="forbid"` guard on unknown keys.
- [`tests/unit/simulator/test_cli_test_disease_format.py`](../../../tests/unit/simulator/test_cli_test_disease_format.py)
  — CLI disease-format helper.
- [`tests/unit/modules/test_disease_acuity_sets.py`](../../../tests/unit/modules/test_disease_acuity_sets.py)
  — the two acuity sets stay consistent (Issue #563 guard).
- [`tests/unit/modules/disease/`](../../../tests/unit/modules/disease/)
  — module-scoped unit tests (severity sampler, drug validators, and
  localization helpers).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).

## Implied chronic conditions (Issue #3263)

A disease YAML's `implied_chronic_codes` are added to the admission's problem list and to the person record, so later encounters keep them. A code only some patients carry has a share in `simulator/reference_data/implied_chronic_prevalence.yaml` (known atrial fibrillation before an ischemic stroke, 22%; heart failure among atrial fibrillation patients, 33%), drawn once per patient from a hash of the ids. See `SPEC.md`.

The side of an acute stroke (`cerebral_infarction`, `hemorrhagic_stroke`) is one value per stay, derived from a hash of the encounter id without a random draw (`laterality.py`, Issue #3557). `stroke_weakness_side` is the side of the focal weakness written by the admission exam; `stroke_lesion_side` is the opposite hemisphere (right weakness with left gaze deviation is a left MCA territory lesion) and is the `{side}` of the head imaging reports.

The time an acute stroke patient was last known well (`Encounter.last_known_well_datetime`, Issue #3558) is the arrival at the hospital (the admission time minus the ED stay of a via-ED admission) minus an onset-to-arrival interval. The interval is a log-normal draw per country (`simulator/reference_data/stroke_onset_to_arrival.yaml`: US median 155 min from the AHA Get With The Guidelines-Stroke registry; Japan median 285 min fitted to the 38% of ischemic stroke patients admitted within 3 h in the Japan Standard Stroke Registry Study), taken from a hash of the encounter id without a random draw (`simulator/stroke_onset.py`). The admission H&P and the ED note state it ("Last known well: 2026-06-20 14:30." / 「最終健常確認時刻: …」), and the primary Condition's `onsetDateTime` is that time (`recordedDate` stays the admission time). Thrombolysis is not modelled, so no treatment decision depends on it.

Once the records are complete, `simulator/chronic_reconcile.py` moves the onset of a chronic condition that an earlier encounter of the same patient did not list to the day after that encounter (first documented later), so no encounter contradicts an onset.

## Source of the weight-based heparin regimen (Issue #4349)

The unfractionated heparin entries "80 U/kg IV bolus, then 18 U/kg/h" in `pulmonary_embolism.yaml`, `deep_vein_thrombosis.yaml` and `atrial_fibrillation_rvr.yaml` (the pulmonary embolism complication action reuses the pulmonary embolism protocol's regimen), and the 18 U/kg/h rate of `locale/shared/iv_infusion_defaults.yaml`, follow the weight-based nomogram of Raschke RA et al., Ann Intern Med 1993;119:874-881 (PMID 8214998): "starting dose, 80 units/kg body weight bolus, 18 units/kg per hour infusion", with aPTT checked every 6 hours and a therapeutic range of 1.5 to 2.3 times control. The adult table of the US Heparin Sodium Injection label (section 2.4, Table 1) is fixed doses "based on 150 lb (68 kg) patient" (5,000 units IV, then 20,000 to 40,000 units/24 hours by infusion), with aPTT 1.5 to 2 times normal (section 2.3); its per-kg doses are pediatric. The Japanese package insert (ヘパリンナトリウム注N1万単位/10mL「YD」, 6. 用法及び用量) gives 10,000 to 30,000 units in 1,000 mL and a whole-blood aPTT of 2 to 3 times the pre-dose value, with no per-kg adult dose. The protocols follow the trial; no dose value is taken from the label or the insert.
