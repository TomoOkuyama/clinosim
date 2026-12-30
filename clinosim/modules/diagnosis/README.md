# `clinosim.modules.diagnosis` — Bayesian differential-diagnosis engine

## Purpose

Maintains a Bayesian differential diagnosis over an encounter's
timeline: initialises a per-encounter differential from disease-YAML
priors, updates candidate probabilities as new labs / vitals /
imaging results arrive (likelihood-ratio Bayesian update), and
resolves a current working / confirmed / discharge diagnosis code.
Also owns the named canonical constants for non-specific / fallback
ICD-10 codes (Issue #551 sweep) that used to be inlined at half a
dozen sites, the ICD-10 code-class predicates the FHIR emit layer
gates on (Z-chapter visit-reason codes, never-principal codes), and
one RNG-free POST_ENCOUNTER enricher that appends a lab-derived AKI
(N17.9) working diagnosis (`lab_derived_dx.py`, Issue #1326).

## Scope

- **In scope**: `initialize_differential` (seed from the disease
  protocol's `diagnostic.differential` list, falling back to the
  built-in table keyed by disease id); `update_differential`
  (likelihood-ratio update per batch of `(finding, is_positive)`
  findings; a finding's ratio counts once per differential, at its
  first result, because serial results of one test are not independent
  evidence — Issue #3820); `get_current_diagnosis_code` (resolves the working
  diagnosis — or the top candidate when none is set — through the
  confidence-keyed `diagnosis_progression` table — sepsis has no
  confidence rows: its severity code is set from the stay's physiology by
  `simulator/sepsis_severity.py`, Issue #3269, and recorded as a
  secondary code after the A41.x infection, never as the discharge
  diagnosis, Issue #3448 — skips candidates
  sex-locked for the patient (Issue #947), and returns the
  `UNRESOLVED_DIAGNOSIS_ICD` sentinel when nothing resolves);
  `discharge_diagnosis_code` (the inpatient discharge diagnosis, Issue
  #3258 — the candidate of the ground-truth disease, never another
  candidate of the differential; a disease without such a candidate, e.g.
  a trauma protocol on the built-in default differential, discharges with
  its own progression or primary code). A progression row may only be the
  stay's primary code, a code extending it or a refinement declared in the
  protocol's `icd_codes.discharge_refinements`
  (`discharge_code_is_admissible`, Issue #3448); named
  non-specific / fallback codes (`UNRESOLVED_DIAGNOSIS_ICD = "R69"`,
  `ICD_COUGH = "R05"`; R50.9 / R53.1 / R68.8 / Z09 are tracked for a
  follow-up sweep and not yet extracted); ICD-10 predicates
  `is_visit_reason_zcode` (Issue #916), `is_never_principal_dx`
  (Issue #2157) and `encounter_primary_dx_code` (Issue #1215); the
  `lab_derived_dx` enricher (Creatinine peak >= 4.0 mg/dL on an
  inpatient encounter with no N17.x and no CKD 4-5 / ESRD baseline
  → N17.9 `working_diagnoses` entry).
- **Out of scope**: disease-protocol definitions
  ([`clinosim.modules.disease`](../disease/README.md)); the ICD /
  SNOMED code registries ([`clinosim/codes/`](../../codes/)); FHIR
  `Condition` / `ClinicalImpression` emission
  ([`clinosim.modules.output`](../output/README.md)); diagnosis
  feedback into trajectory (that runs in
  [`clinosim.modules.clinical_course`](../clinical_course/README.md)).

## Public API

`__init__.py` is empty; consumers import directly from the
submodules:

```python
from clinosim.modules.diagnosis.engine import (
    initialize_differential,         # (disease_id, age, protocol_diagnostic=None) -> DifferentialDiagnosis
    update_differential,             # (diff, findings, confirmation_threshold=0.90, protocol_lr_table=None) -> DifferentialDiagnosis
    get_current_diagnosis_code,      # (diff, protocol_progression=None, patient_sex=None) -> (icd_code, display)
    discharge_diagnosis_code,        # (diff, *, disease_id, primary_code, protocol_progression=None, patient_sex=None) -> (icd_code, display)
    discharge_code_is_admissible,    # (code, primary, declared_refinements=None) -> bool — a progression row may be the stay's discharge code
)
from clinosim.modules.diagnosis.organism_code import (
    isolate_refined_code,            # (disease_id, code, microbiology) -> str — organism-specific pneumonia / sepsis code from the stay's isolate
)
from clinosim.modules.diagnosis.visit_diagnosis_refinement import (
    visit_code_refines_problem,      # (code) -> bool — a specific visit code beside a general problem-list entry
)
from clinosim.modules.diagnosis.nonspecific_codes import (
    UNRESOLVED_DIAGNOSIS_ICD,        # "R69"
    ICD_COUGH,                       # "R05" — real symptom, NEVER a wrong-dx sentinel
    is_visit_reason_zcode,           # (code) -> bool — Z-chapter visit-reason (Issue #916)
    is_never_principal_dx,           # (code) -> bool — Z37 / R65 (Issue #2157)
    encounter_primary_dx_code,       # (record_dict, encounter_id) -> str (Issue #1215)
)
from clinosim.modules.diagnosis.lab_derived_dx import (
    enrich_lab_derived_dx,           # POST_ENCOUNTER enricher (Issue #1326)
)
from clinosim.modules.diagnosis.sex_gating import (
    is_sex_locked_for,               # (code, patient_sex) -> bool — ICD-10 anatomy lock (Issue #947)
    select_sex_compatible_dx_code,     # (candidates, patient_sex, *, icd_attr="icd_code") -> candidate | None
    SexRestrictionRules,             # Pydantic model of icd10_sex_restrictions.yaml (Issue #2956)
)
from clinosim.modules.diagnosis._diagnosis_thresholds import (
    MIN_WORKING_DIAGNOSIS_PROBABILITY,      # 0.5 — "more likely than not" cutoff
    # …plus DEFAULT_CONFIRMATION_THRESHOLD (0.90), ELDERLY_HF_PRIOR_AGE_THRESHOLD (75),
    # ELDERLY_HF_PRIOR_MULTIPLIER (1.5), NEUTRAL_LIKELIHOOD_RATIO (1.0)…
)
```

## Determinism

Not applicable — the module makes no random draws. Differential
initialisation and Bayesian updates are pure functions of the
observation stream + prior probabilities. `get_current_diagnosis_code`
is a deterministic walk over the probability-sorted candidate list.
`enrich_lab_derived_dx` is a pure lab-value walk (no RNG, no seed
offset).

## Dependencies

- `clinosim.codes` — `lookup` (ICD-10-CM display resolution).
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`
  (`engine.py`, `sex_gating.py`).
- `clinosim.fired_counters` — `count` (`sex_gating.py`; counters for the
  refactoring proof, no output).
- `clinosim.modules.diagnosis.sex_gating` — `is_sex_locked_for`,
  `select_sex_compatible_dx_code` (the engine imports them lazily, only
  when `patient_sex` is passed). Every Condition dispatch site calls
  `is_sex_locked_for`: the simulator's `helpers.py`
  (`chronic_code_from_discharge`) and `implied_chronic.py`
  (`implied_chronic_codes_to_add`) import it from here.
- `clinosim.types.enricher` — `EnricherContext`
  (`lab_derived_dx.py`).
- `clinosim.modules.diagnosis._diagnosis_thresholds` — every
  working / confirmed cutoff, age-prior adjustment, neutral-LR
  fallback (Issue #637).
- `clinosim.modules.diagnosis.nonspecific_codes` — Issue #551 named
  fallback / non-specific ICD-10 constants.
- `clinosim.types.diagnosis` — `DifferentialDiagnosis`,
  `DiagnosisCandidate`.
- `yaml`.
- `clinosim.modules.observation` — `antibiotic_loinc_lookup` (lazy, in-function import).

## Constants and configuration

- Reference YAML validated by model `_DifferentialsConfig` in
  `engine.py` (`_load_reference_data`); a malformed
  `builtin_differentials.yaml` raises at load.
- **Thresholds** ([`_diagnosis_thresholds.py`](_diagnosis_thresholds.py),
  Issue #637 sweep):
  - Family 1 — working / confirmed cutoffs
    (`MIN_WORKING_DIAGNOSIS_PROBABILITY = 0.5` — "more likely than not";
    `DEFAULT_CONFIRMATION_THRESHOLD = 0.90` — top candidate at or
    above it sets `diff.confirmed = True`).
  - Family 2 — age-based prior adjustment (age >=
    `ELDERLY_HF_PRIOR_AGE_THRESHOLD = 75` multiplies the
    `heart_failure` prior by `ELDERLY_HF_PRIOR_MULTIPLIER = 1.5`
    before normalisation).
  - Family 3 — neutral fallbacks for missing likelihood-ratio
    entries (extracted so the Bayesian neutrality is grep-able
    rather than hidden inside a `dict.get(default=1.0)`).
- **Non-specific codes** ([`nonspecific_codes.py`](nonspecific_codes.py),
  Issue #551): named constants that quote the ICD-10 title verbatim so a
  rename triggers an `ImportError` rather than silent drift. The
  file docstring documents the historical `R05` (Cough) vs `R69`
  (Ill-defined and unknown cause) confusion that used to silently
  mark legitimate cough presentations as wrong-diagnosis.
- **Reference data**:
  [`reference_data/builtin_differentials.yaml`](reference_data/builtin_differentials.yaml)
  — built-in tables keyed by disease id: `differentials`,
  `diagnosis_progression` and `lr_table` (fallbacks when the disease
  YAML omits its `diagnostic.differential` / progression / LR data;
  an unknown disease id falls back to the `bacterial_pneumonia`
  differential).
- **Sex gating** ([`sex_gating.py`](sex_gating.py), Issue #947):
  `is_sex_locked_for` and `select_sex_compatible_dx_code` read the lock
  table [`reference_data/icd10_sex_restrictions.yaml`](reference_data/icd10_sex_restrictions.yaml)
  (`male_only` / `female_only` ICD-10 codes, validated by
  `SexRestrictionRules` with `extra="forbid"`). The candidate walk
  consumes no RNG.
- **Lab-derived AKI** ([`lab_derived_dx.py`](lab_derived_dx.py)):
  `CREATININE_KDIGO_STAGE3_ABSOLUTE_MG_DL = 4.0`,
  `LAB_DERIVED_AKI_DIAGNOSIS_CODE = "N17.9"`, source tag
  `lab_derived_aki_kdigo_stage3`.

## A specific visit diagnosis beside a general problem-list entry (Issue #4891)

A visit diagnosis and a problem-list entry of the same three-character category are matched by one rule (`is_general_code`, `_matching_chronic_index` and `specific_problem_code` in `output/fhir_r4/conditions/primary_ref.py`). A code is general when it is the three-character category itself (`N18`) or the unspecified `.9` (`F32.9`).

| Visit code | Problem list | Result |
|---|---|---|
| General (`I50.9`, `N18`) | The same code, or a code of the same family | The visit is about that problem-list Condition. Inpatient and outpatient references point at it, and when the entry is more specific (`N18.6`, `F32.2`) the reason for the visit names that code too (Issue #4879) |
| Specific (`J44.1`, `F32.2`, `E11.10`, `N18.3`) | A general entry (`J44`, `F32`, `E11`, `N18`) | The visit has a Condition with its own code. `Encounter.diagnosis` (discharge diagnosis), `reasonReference` and the references of procedures, orders and documents point at it, and no extra Condition is made for the admission diagnosis |

The problem-list entry stays as it is. Which kind of Condition a specific visit code is comes from `reference_data/visit_diagnosis_refinement.yaml`: an *episode* (the default: an acute exacerbation of COPD `J44.1`, a severe depressive episode `F32.2`, ketoacidosis `E11.10`; resolved when the stay ends) or a *refinement* of the ongoing disease (a CKD stage `N18.x`, the chronic complications of diabetes `E11.2` to `E11.5`, the type of heart failure `I50`, chronic ischemic heart disease `I25`, the type of atrial fibrillation `I48`; still active after the stay). Add to `refines_problem` only prefixes that name a lasting state of the disease. A Condition has one code, so the problem-list entry is not re-coded (the same reason as for the end-stage renal disease problem, Issue #4648). Test: `tests/unit/output/test_specific_visit_diagnosis_4891.py`.

## `Encounter.diagnosis` has one entry per code and role (Issue #4911)

`_set_diagnoses` (`output/fhir_r4/encounters/encounter.py`) looks at the code after it is converted to the country's code system and lists one entry per code and role. When the code of the discharge diagnosis is also on the problem list under another source code (ICD-10-CM M54.50 and M54.59 are both M54.5 in Japan), it is listed as the discharge diagnosis only. A general comorbidity (`generalises` in `primary_ref.py`: `F32.9`, `J44.9`, `E11.9`, the unspecified `J45.909`) beside a more specific code of the discharge diagnosis or of a comorbidity (`F32.2`, `J44.1`, `E11.10`, `J45.901`) is not listed (it stays on the problem list). A general admission diagnosis (`A41.9`) with a specific discharge diagnosis (`A41.81`) keeps both: the roles differ, and the diagnosis became more specific during the stay. Only problem-list comorbidities are left out, so every encounter-diagnosis Condition is still referenced from its Encounter (Issue #3597). Test: `tests/unit/output/test_encounter_diagnosis_roles.py`.

## Directory contents

```
clinosim/modules/diagnosis/
  __init__.py                    empty
  engine.py                      initialize_differential + update_differential + get_current_diagnosis_code
  nonspecific_codes.py           Issue #551 named ICD-10 fallback constants
  _diagnosis_thresholds.py       working / confirmed cutoffs + age priors + neutral LR fallbacks (Issue #637)
  organism_code.py               `isolate_refined_code`: the organism-specific pneumonia and sepsis codes follow an isolate of the stay's cultures, never the confidence alone (Issues #3645, #3833)
  lab_derived_dx.py              POST_ENCOUNTER enricher: Creatinine peak -> N17.9 working dx (Issue #1326)
  visit_diagnosis_refinement.py  visit_code_refines_problem: reads the table below (Issue #4891)
  sex_gating.py                  ICD-10 sex gating: is_sex_locked_for, select_sex_compatible_dx_code, SexRestrictionRules (Issue #947)
  reference_data/
    builtin_differentials.yaml   built-in differential library
    icd10_sex_restrictions.yaml  ICD-10 codes locked to one sex (sex_gating.py)
    organism_pneumonia_codes.yaml  isolate (SNOMED organism) -> J13 / J14 / J15.x for a pneumonia stay (Issue #3645)
    visit_diagnosis_refinement.yaml  a specific visit code beside a general problem-list entry: an episode or a refinement of the ongoing disease (Issue #4891; rule in SPEC.md)
    organism_sepsis_codes.yaml     blood-culture isolate -> A40.x / A41.x for a sepsis stay, A41.9 with no isolate; S. aureus by its cefazolin result (Issue #3833)
  SPEC.md                        extended design reference (not runtime)
```

The module has **no `enricher.py`, no `audit.py`** (its one enricher
lives in `lab_derived_dx.py`).

## Enricher wiring

The differential engine is invoked imperatively by the encounter
simulator. `register_builtin_enrichers`
([`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py))
registers one enricher from this module:

| Name | Stage | Order | Seed offset |
|---|---|---|---|
| `lab_derived_dx` | `POST_ENCOUNTER` | 94 (ties with `nursing_assignment`; sorted by name → runs first) | none (RNG-free) |

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Calls `initialize_differential` at admission + `get_current_diagnosis_code` at discharge time. |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | Calls `update_differential` per new observation. |
| FHIR Condition / Encounter / Procedure emit | [`clinosim/modules/output/fhir_r4/`](../output/fhir_r4/) (`conditions/conditions.py`, `encounters/encounter.py`, `procedures/procedures.py`, `procedures/oxygen_therapy.py`, `lib/inline_bb.py`) | Gate on `is_visit_reason_zcode` / `is_never_principal_dx` / `encounter_primary_dx_code`. |
| FHIR Condition emit | `working_diagnoses` walker in `conditions/conditions.py` | Renders the N17.9 entry appended by `lab_derived_dx`. |
| Wall-clock sentinel test | [`tests/unit/types/test_wallclock_sentinel_defaults.py`](../../../tests/unit/types/test_wallclock_sentinel_defaults.py) | Imports the `DifferentialDiagnosis` sentinel defaults. |

## Testing

```bash
pytest tests/unit -k "diagnosis or r05_cough" -q
```

Individual files:

- [`tests/unit/modules/diagnosis/test_diagnosis.py`](../../../tests/unit/modules/diagnosis/test_diagnosis.py)
  — `initialize_differential` + `update_differential` behaviour.
- [`tests/unit/codes/test_diagnosis_code_coverage.py`](../../../tests/unit/codes/test_diagnosis_code_coverage.py)
  — differential ICD-code coverage.
- [`tests/unit/codes/test_diagnosis_code_mapping.py`](../../../tests/unit/codes/test_diagnosis_code_mapping.py)
  — code → display mapping.
- [`tests/unit/modules/clinical_course/test_diagnosis_feedback.py`](../../../tests/unit/modules/clinical_course/test_diagnosis_feedback.py)
  — diagnosis feedback into
  `clinosim.modules.clinical_course` (cross-module integration).
- [`tests/unit/types/test_types_diagnosis.py`](../../../tests/unit/types/test_types_diagnosis.py)
  — dataclass shape.
- [`tests/unit/simulator/test_r05_cough_not_wrong_diagnosis.py`](../../../tests/unit/simulator/test_r05_cough_not_wrong_diagnosis.py)
  — Issue #551 guard: an `R05` (Cough) presentation MUST NOT be
  marked as a wrong diagnosis by simply comparing to a stale
  sentinel.
- [`tests/unit/modules/diagnosis/test_sex_gating.py`](../../../tests/unit/modules/diagnosis/test_sex_gating.py)
  and [`test_sex_gating_home.py`](../../../tests/unit/modules/diagnosis/test_sex_gating_home.py)
  — the sex gating, and its import without `clinosim.simulator`.
- [`tests/unit/modules/diagnosis/test_sex_restriction_yaml_model.py`](../../../tests/unit/modules/diagnosis/test_sex_restriction_yaml_model.py)
  — `icd10_sex_restrictions.yaml` and its model reject unknown keys.
- [`tests/unit/modules/diagnosis/test_lab_derived_dx_1326.py`](../../../tests/unit/modules/diagnosis/test_lab_derived_dx_1326.py)
  — `lab_derived_dx` enricher.
- `tests/unit/output/test_fhir_condition_zcode_visit_reason_916.py`,
  `test_principal_dx_ranking_2157.py`,
  `test_fhir_encounter_reason_code_per_encounter_1215.py` —
  `nonspecific_codes` predicates at the FHIR emit layer.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
