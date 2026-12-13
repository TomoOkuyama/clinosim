# diagnosis — Diagnostic Reasoning Engine

## Purpose
Simulate the clinical diagnostic process: generate a differential diagnosis list, update probabilities via Bayesian reasoning as test results arrive, and converge (or fail to converge) on a final diagnosis.

## Inputs
- `PatientProfile`: Age, sex, medical history, presenting symptoms
- `DiseaseProtocol`: Prior probabilities and likelihood ratios from disease definitions
- `ObservationResults`: Lab results, imaging findings, culture results as they become available
- `HealthcareSystemConfig`: Country-specific diagnostic behavior (defensive medicine, test ordering patterns)

## Outputs
- `DifferentialDiagnosis`: Probability distribution over candidate diagnoses at each time step
- `DiagnosticDecision`: Confirmed/working diagnosis with timestamp and basis
- `TestOrderRequest`: Ordered tests with clinical intent (sent to observation module)
- `DiagnosticNarrative`: Evolving diagnosis codes over time (e.g., "Pneumonia, unspecified" → "Pneumonia due to S. pneumoniae")

## Dependencies
- `patient` (patient context for prior probability adjustment)
- `disease` (likelihood ratio tables, diagnostic criteria)
- `observation` (receives test results)
- `healthcare_system` (country-specific diagnostic behavior)

## Confirmed Specifications

### 3-phase diagnostic process

#### Phase 1: Hypothesis generation (differential diagnosis list)
- Enumerate candidate diseases from chief complaint
- Set prior probability for each candidate
  - Adjusted by age, sex, season, medical history, exposure history

#### Phase 2: Hypothesis testing (Bayesian update)
- Update each disease's probability as test results arrive:
```
P(Disease|Test) ∝ P(Test|Disease) × P(Disease)
                   ↑ likelihood ratio   ↑ prior
```

#### Phase 3: Diagnostic convergence
- Diagnosis is confirmed when probability exceeds a threshold (or remains unconfirmed if never reached)

### Therapeutic trial

| Trial | Indication | Evaluation window | Positive meaning |
|---|---|---|---|
| Antibiotic trial | Suspected pneumonia, unknown pathogen | 72 hours | Likely bacterial infection |
| Diuretic trial | Heart failure vs. pneumonia unclear | 4–6 hours | Cardiogenic pulmonary edema |
| Steroid trial | Unexplained inflammation/fever | 48–72 hours | Suggests autoimmune/inflammatory disease |

### Diagnostic "drift" patterns

| Pattern | Probability | Example |
|---|---|---|
| Initial misdiagnosis → correction | 15% | Pneumonia → lung cancer with obstructive pneumonia (CT reveals mass) |
| Multiple concurrent diseases | 20% | Pneumonia + heart failure exacerbation (common in elderly) |
| Unresolved diagnosis at discharge | 10% | Fever workup incomplete → continued in outpatient |
| Incidental finding | 8% | Renal mass found on CT during pneumonia admission |

### Impact on generated data
- Test ordering has traceable intent (Day 0: broad screening → Day 3: confirmatory tests)
- Treatment changes have documented triggers ("no improvement in 3 days → antibiotic switch")
- Diagnosis codes evolve over time
- Narrative records align with test results

---

## Internal Design

> **Implementation status.** The pseudo-code below is the original
> design. The shipped engine (`engine.py`) differs: the signatures are
> `initialize_differential(disease_id, age, protocol_diagnostic=None)`,
> `update_differential(diff, findings, confirmation_threshold=0.90,
> protocol_lr_table=None)` with `findings: list[(name, is_positive)]`
> (each finding's likelihood ratio is applied once per differential, at
> its first result; `DifferentialDiagnosis.applied_findings` records the
> applied names, Issue #3820),
> and `get_current_diagnosis_code(diff, protocol_progression=None,
> patient_sex=None)`, which walks a confidence-keyed
> `[(threshold, icd)]` progression table and sex-gates candidates.
> The age adjustment applies only to `heart_failure` (age >= 75, x1.5);
> referral-based prior adjustment, therapeutic trials,
> `apply_diagnostic_drift`, `review_status()` and the LLM integration
> points are not implemented. The inpatient discharge diagnosis comes from
> `discharge_diagnosis_code(diff, *, disease_id, primary_code, ...)`
> (Issue #3258), which restricts the walk to the ground-truth disease's
> candidate: the differential's top candidate may be another disease and is
> never the discharge diagnosis. See [`README.md`](README.md).
>
> **Progression rows refine, never replace (Issue #3448).** Every code of a
> `diagnosis_progression` table (built-in or protocol) is admissible for a stay
> admitted as `icd_codes.primary` only if it is that primary, extends it (the
> same characters plus more, `S72.0` -> `S72.00`) or is listed in the
> protocol's `icd_codes.discharge_refinements` (organism, etiology or severity
> that adds specificity: `I50.9` -> `I50.0`; for a bacterial pneumonia the
> organism-specific `J13` / `J14` / `J15.x` follow an isolate of the stay's
> cultures, not the confidence: `organism_code.isolate_refined_code`, Issue
> #3645; likewise a sepsis `A41.9` is refined to `A40.3` / `A41.x` by the
> blood-culture isolate, Issue #3833). A less specific
> or different condition (DKA -> hyperglycemia, acute pyelonephritis -> UTI
> site not specified) is not. `discharge_code_is_admissible` is the canonical
> predicate: the guard test
> `tests/unit/simulator/test_discharge_progression_refines_primary_3448.py`
> checks every protocol, and `_derive_final_diagnosis` falls back to the
> admitted code when a walked code is not admissible. Sepsis severity
> (R65.20 / R65.21) is an additional code sequenced after the systemic
> infection (ICD-10-CM Official Guidelines FY2026, I.C.1.d.3: a code from
> R65.2 can never be a principal diagnosis), so the discharge diagnosis stays
> the infection code and the severity is a secondary diagnosis code.

### Bayesian update engine

```python
def initialize_differential(patient: PatientProfile, disease_event: DiseaseEvent,
                             referral: ReferralContext | None,
                             disease_protocol: dict) -> DifferentialDiagnosis:
    """Create initial differential from disease protocol + patient context."""
    
    candidates = []
    for dx in disease_protocol["diagnostic"]["differential"]:
        prior = dx["prior"]
        
        # Adjust prior by patient demographics
        if patient.age >= 75:
            # Elderly: higher probability of multiple concurrent diseases
            if dx["disease"] in ["heart_failure_pulmonary_edema", "lung_cancer_with_obstruction"]:
                prior *= 1.5
        
        # Referral data adjusts priors
        if referral and referral.prior_findings:
            for finding in referral.prior_findings:
                lr = get_lr(dx["disease"], finding, disease_protocol)
                if lr:
                    prior *= lr["positive_LR"] if finding_is_positive(finding) else lr["negative_LR"]
        
        candidates.append(DiagnosisCandidate(
            disease_code=dx["disease"],
            icd_code=get_icd(dx["disease"]),
            display_name=get_display_name(dx["disease"]),
            probability=prior,
            evidence=[],
        ))
    
    # Normalize
    total = sum(c.probability for c in candidates)
    for c in candidates:
        c.probability /= total
    
    return DifferentialDiagnosis(
        candidates=sorted(candidates, key=lambda c: -c.probability),
        working_diagnosis=candidates[0].disease_code if candidates[0].probability > 0.5 else None,
        confirmed=False,
    )

def update_differential(current: DifferentialDiagnosis, new_results: list[OrderResult],
                         disease_protocol: dict) -> DifferentialDiagnosis:
    """Bayesian update on new test results."""
    
    lr_table = disease_protocol["diagnostic"]["likelihood_ratios"]
    
    for result in new_results:
        finding_key = result_to_finding_key(result)  # e.g., "chest_xray_consolidation"
        
        if finding_key not in lr_table:
            continue  # no LR data for this finding
        
        is_positive = interpret_result(result)  # True/False
        
        for candidate in current.candidates:
            dx = candidate.disease_code
            if dx in lr_table[finding_key]:
                lr = lr_table[finding_key][dx]
                if is_positive:
                    candidate.probability *= lr["positive_LR"]
                else:
                    candidate.probability *= lr["negative_LR"]
                
                candidate.evidence.append(f"{finding_key}: {'(+)' if is_positive else '(-)'}")
    
    # Normalize
    total = sum(c.probability for c in current.candidates)
    if total > 0:
        for c in current.candidates:
            c.probability /= total
    
    # Sort by probability
    current.candidates.sort(key=lambda c: -c.probability)
    
    # Check confirmation
    threshold = disease_protocol["diagnostic"]["confirmation_threshold"]  # e.g., 0.90
    if current.candidates[0].probability >= threshold:
        current.confirmed = True
        current.working_diagnosis = current.candidates[0].disease_code
    elif current.candidates[0].probability >= 0.5:
        current.working_diagnosis = current.candidates[0].disease_code
    
    return current
```

### Diagnosis code evolution

As confidence increases, the diagnosis code becomes more specific:

```python
def get_current_diagnosis_code(differential: DifferentialDiagnosis, 
                                disease_protocol: dict) -> tuple[str, str]:
    """Returns (ICD code, display name) based on current confidence."""
    
    progression = disease_protocol["diagnostic"]["diagnosis_progression"]
    confidence = differential.candidates[0].probability if differential.candidates else 0
    
    if differential.confirmed:
        # Use most specific code
        stage = progression[-1]  # e.g., {"code": "J13", "name": "Pneumonia due to S. pneumoniae"}
    elif confidence > 0.7:
        stage = progression[1]   # e.g., {"code": "J18.1", "name": "Lobar pneumonia, unspecified"}
    else:
        stage = progression[0]   # e.g., {"code": "J18.9", "name": "Pneumonia, unspecified"}
    
    return stage["code"], stage["name"]
```

### A specific visit diagnosis beside a general problem-list entry (Issue #4891)

A visit diagnosis and a problem-list entry of the same 3-character family are compared by one rule (`output/fhir_r4/conditions/primary_ref.py`: `is_general_code`, `_matching_chronic_index`, `specific_problem_code`). A code is *general* when it is the bare category (`N18`) or the unspecified `.9` form (`F32.9`).

| Visit code | Problem list holds | Result |
|---|---|---|
| general (`I50.9`, `N18`) | same code or any code of the family | the visit is about that problem-list Condition; the stay's references point at it, and when the entry is more specific (`N18.6`, `F32.2`) the visit's reason names that code (Issue #4879) |
| specific (`J44.1`, `F32.2`, `E11.10`, `N18.3`) | a general entry (`J44`, `F32`, `E11`, `N18`) | the visit keeps its own Condition with the visit's code; `Encounter.diagnosis` (discharge diagnosis), `reasonReference` and the references of procedures, orders and notes point at it, and no extra admitting Condition is made |

The problem-list entry stays beside it. The reference data `reference_data/visit_diagnosis_refinement.yaml` decides what kind of Condition the specific visit code is: an *episode* (the default: a COPD exacerbation `J44.1`, a severe depressive episode `F32.2`, ketoacidosis `E11.10`; it is resolved when the stay ends) or a *refinement* of the ongoing disease (a CKD stage `N18.x`, a chronic diabetic complication `E11.2` to `E11.5`, heart failure type `I50`, chronic ischaemic heart disease `I25`, atrial fibrillation type `I48`; it stays active after the stay). Add a code prefix to `refines_problem` only for a lasting state of the disease. A Condition keeps one code, so the problem-list entry is not re-coded (the same reason as the end-stage kidney problem, Issue #4648). Guard: `tests/unit/output/test_specific_visit_diagnosis_4891.py`.

### One diagnosis per code and role in `Encounter.diagnosis` (Issue #4911)

`_set_diagnosis` (`output/fhir_r4/encounters/encounter.py`) lists one entry per code and role, judged on the codes as emitted in the country's system (after the country's code mapping):

| Case | Result |
|---|---|
| the discharge diagnosis's code also on the problem list under another source code (ICD-10-CM M54.50 and M54.59 are both M54.5 in JP) | listed once, as the discharge diagnosis |
| a generic comorbidity (`generalises` in `primary_ref.py`: `F32.9`, `J44.9`, `E11.9`, the unspecified `J45.909`) beside a more specific code of its family that the stay carries as discharge diagnosis or comorbidity (`F32.2`, `J44.1`, `E11.10`, `J45.901`) | the generic comorbidity is not listed; the problem list keeps it |
| a generic admitting diagnosis (`A41.9`) beside a specific discharge diagnosis (`A41.81`) | both listed: the roles differ and the diagnosis became more specific during the stay |

Only problem-list comorbidities are left out, so every encounter-diagnosis Condition stays referenced from its Encounter (Issue #3597). Guard: `tests/unit/output/test_encounter_diagnosis_roles.py`.

### Diagnostic "drift" implementation

```python
def apply_diagnostic_drift(differential: DifferentialDiagnosis, patient: PatientProfile,
                            hospital_day: int) -> DifferentialDiagnosis:
    """Simulate misdiagnosis, dual pathology, incidental findings."""
    
    # Initial misdiagnosis → correction (15% probability, typically discovered Day 3-7)
    if hospital_day >= 3 and not differential.confirmed:
        if random() < 0.03:  # ~15% spread over days 3-7
            # Reveal the "true" diagnosis was different
            # Swap top two candidates or introduce a new one
            pass  # implementation depends on specific drift pattern
    
    # Dual pathology (20% in elderly)
    if patient.age >= 70 and hospital_day == 0:
        if random() < 0.20:
            # Add second active diagnosis
            secondary = generate_secondary_diagnosis(patient)
            differential.secondary_diagnosis = secondary
    
    # Incidental finding (8%)
    if hospital_day >= 2:
        if random() < 0.02:  # spread across hospital days
            incidental = generate_incidental_finding(patient)
            differential.incidental_findings.append(incidental)
    
    return differential
```

## Open Questions
- [ ] Confirmation threshold: 90% for pneumonia, but may be lower for empiric treatment decisions
- [ ] LR database: populated per disease YAML. Need comprehensive LR values from clinical literature.
- [ ] Dual pathology interaction: how two concurrent diseases affect each other's state trajectories

## Design Notes
### Call timing (from encounter module)
- `initialize_differential()`: Called at admission (inpatient) or assessment (ED). Receives patient context + presenting symptoms + referral data.
- `update()`: Called during daily morning rounds (inpatient) or when new results arrive (ED). Receives new lab/imaging results.
- `review_status()`: Called at outpatient follow-up. Reviews current diagnosis state against latest data.
- The encounter module determines WHEN these are called; the diagnosis module determines WHAT happens at each call.

### LLM integration points
All LLM calls below are made via `llm_service.request()`. See `llm_service/SPEC.md` for the centralized LLM interface.
- **Diagnostic reasoning narrative** (model: medium): At each `update()` call, the rule engine updates probabilities. The LLM then generates a clinical reasoning text explaining WHY the differential changed ("CXR shows lobar consolidation (LR+ 8.0), raising bacterial pneumonia probability from 45% to 78%"). This becomes the assessment section of the progress note.
- **Ambiguous differential resolution** (model: large): When the rule engine cannot clearly distinguish between top candidates (e.g., pneumonia 52% vs. heart failure 38%), the LLM is consulted via `ClinicalJudgmentRequest` to decide which additional tests to order and provide reasoning that reflects real clinical thinking.
- **Template mode fallback**: Without LLM, diagnostic reasoning is expressed as structured text: "Updated differential: Pneumonia 78% (↑ from 45% based on CXR consolidation)."
