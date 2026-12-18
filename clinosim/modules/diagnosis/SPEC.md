# diagnosis — Diagnostic Reasoning Engine

## Purpose
Maintain a Bayesian differential diagnosis over an encounter: seed the candidates from the disease protocol's priors, update them as findings arrive, and resolve the working, confirmed and discharge diagnosis codes. Module overview and public API: [`README.md`](README.md).

## Inputs
- The disease id, the patient's age and sex, and the protocol's `diagnostic` section (`differential`, `diagnosis_progression`, likelihood ratios), with the built-in tables in `reference_data/builtin_differentials.yaml` as the fallback.
- Findings as `(finding name, is_positive)` pairs from the observation stream (`update_differential`).
- The stay's cultures, for the organism-specific pneumonia and sepsis codes.

## Outputs
- `DifferentialDiagnosis` (`clinosim/types/diagnosis.py`): the candidates with their probabilities and evidence, the working diagnosis, `confirmed`, and the findings already counted.
- An `(ICD-10 code, display)` pair for the current working diagnosis (`get_current_diagnosis_code`) and for the inpatient discharge diagnosis (`discharge_diagnosis_code`).
- No random draw; nothing is written to CIF directly (the simulator stores the results).

## Dependencies
- `clinosim.codes` (ICD display), `clinosim.datafiles`, `clinosim.types.diagnosis`. The module does not import the patient, disease, observation (except the antibiotic LOINC lookup of the isolate code) or healthcare-system modules: the disease protocol is passed in by the caller.

## Confirmed Specifications

### Diagnostic process
1. Hypothesis generation: `initialize_differential` seeds the candidates from the protocol's `diagnostic.differential` list (or the built-in table keyed by disease id) and normalises the priors. The only age adjustment is for `heart_failure` (age >= 75, prior x1.5).
2. Hypothesis testing: `update_differential` multiplies each candidate's probability by the positive or negative likelihood ratio of a finding, then normalises. A finding's ratio is applied once per differential, at its first result (`DifferentialDiagnosis.applied_findings`), because serial results of one test are not independent evidence.
3. Convergence: the top candidate at or above the confirmation threshold (0.90) sets `confirmed`; at or above 0.5 it becomes the working diagnosis.
4. Code evolution: `get_current_diagnosis_code` walks the confidence-keyed `diagnosis_progression` table of the protocol (more specific codes as the confidence grows) and skips candidates locked to the other sex.

### Not implemented
Referral-based prior adjustment, therapeutic trials, simulated misdiagnosis / dual-pathology / incidental-finding drift, a `review_status()` call at follow-up and LLM reasoning narratives are not part of the engine.

### Inpatient discharge diagnosis

The inpatient discharge diagnosis comes from `discharge_diagnosis_code(diff, *, disease_id, primary_code, ...)`, which restricts the walk to the ground-truth disease's candidate: the differential's top candidate may be another disease and is never the discharge diagnosis.

### Progression rows refine, never replace

Every code of a
`diagnosis_progression` table (built-in or protocol) is admissible for a stay
admitted as `icd_codes.primary` only if it is that primary, extends it (the
same characters plus more, `S72.0` -> `S72.00`) or is listed in the
protocol's `icd_codes.discharge_refinements` (organism, etiology or severity
that adds specificity: `I50.9` -> `I50.0`; for a bacterial pneumonia the
organism-specific `J13` / `J14` / `J15.x` follow an isolate of the stay's
cultures, not the confidence: `organism_code.isolate_refined_code`, Issue
#3645; likewise a sepsis `A41.9` is refined to `A40.3` / `A41.x` by the
blood-culture isolate, Issue #3833). A less specific
or different condition (DKA -> hyperglycemia, acute pyelonephritis -> UTI
site not specified) is not. `discharge_code_is_admissible` is the canonical
predicate: the guard test
`tests/unit/simulator/test_discharge_progression_refines_primary_3448.py`
checks every protocol, and `_derive_final_diagnosis` falls back to the
admitted code when a walked code is not admissible. Sepsis severity
(R65.20 / R65.21) is an additional code sequenced after the systemic
infection (ICD-10-CM Official Guidelines FY2026, I.C.1.d.3: a code from
R65.2 can never be a principal diagnosis), so the discharge diagnosis stays
the infection code and the severity is a secondary diagnosis code.

### A specific visit diagnosis beside a general problem-list entry (Issue #4891)

A visit diagnosis and a problem-list entry of the same 3-character family are compared by one rule (`output/fhir_r4/conditions/primary_ref.py`: `is_general_code`, `_matching_chronic_index`, `specific_problem_code`). A code is *general* when it is the bare category (`N18`) or the unspecified `.9` form (`F32.9`).

| Visit code | Problem list holds | Result |
|---|---|---|
| general (`I50.9`, `N18`) | same code or any code of the family | the visit is about that problem-list Condition; the stay's references point at it, and when the entry is more specific (`N18.6`, `F32.2`) the visit's reason names that code (Issue #4879) |
| specific (`J44.1`, `F32.2`, `E11.10`, `N18.3`) | a general entry (`J44`, `F32`, `E11`, `N18`) | the visit keeps its own Condition with the visit's code; `Encounter.diagnosis` (discharge diagnosis), `reasonReference` and the references of procedures, orders and notes point at it, and no extra admitting Condition is made |

The problem-list entry stays beside it. The reference data `reference_data/visit_diagnosis_refinement.yaml` decides what kind of Condition the specific visit code is: an *episode* (the default: a COPD exacerbation `J44.1`, a severe depressive episode `F32.2`, ketoacidosis `E11.10`; it is resolved when the stay ends) or a *refinement* of the ongoing disease (a CKD stage `N18.x`, a chronic diabetic complication `E11.2` to `E11.5`, heart failure type `I50`, chronic ischaemic heart disease `I25`, atrial fibrillation type `I48`; it stays active after the stay). Add a code prefix to `refines_problem` only for a lasting state of the disease. A Condition keeps one code, so the problem-list entry is not re-coded (the same reason as the end-stage kidney problem, Issue #4648). Guard: `tests/unit/output/test_specific_visit_diagnosis_4891.py`.

### One diagnosis per code and role in `Encounter.diagnosis` (Issue #4911)

`_set_diagnoses` (`output/fhir_r4/encounters/encounter.py`) lists one entry per code and role, judged on the codes as emitted in the country's system (after the country's code mapping):

| Case | Result |
|---|---|
| the discharge diagnosis's code also on the problem list under another source code (ICD-10-CM M54.50 and M54.59 are both M54.5 in JP) | listed once, as the discharge diagnosis |
| a generic comorbidity (`generalises` in `primary_ref.py`: `F32.9`, `J44.9`, `E11.9`, the unspecified `J45.909`) beside a more specific code of its family that the stay carries as discharge diagnosis or comorbidity (`F32.2`, `J44.1`, `E11.10`, `J45.901`) | the generic comorbidity is not listed; the problem list keeps it |
| a generic admitting diagnosis (`A41.9`) beside a specific discharge diagnosis (`A41.81`) | both listed: the roles differ and the diagnosis became more specific during the stay |

Only problem-list comorbidities are left out, so every encounter-diagnosis Condition stays referenced from its Encounter (Issue #3597). Guard: `tests/unit/output/test_encounter_diagnosis_roles.py`.
