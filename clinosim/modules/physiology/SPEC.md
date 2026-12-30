# physiology — Physiological State Variables & State Space

## Purpose
Define the hidden physiological state variables that represent a patient's clinical condition, manage their evolution over time, and provide the mapping from state variables to observable values (lab results, vital signs). This is the core realism engine: all clinical observations are derived from this state, not generated independently.

This page describes what the code does. The public API and the file list are in [`README.md`](README.md); every constant is in `_coupling_coefficients.py`, `_state_coupling_thresholds.py`, `_lab_derivation_thresholds.py`, `_vital_signs_thresholds.py` or `reference_data/`.

## Inputs
- `PatientPhysiologicalProfile` (organ reserves, from the `patient` module) and the patient's chronic conditions with `severity_score` and stage: the baseline state.
- `StateChangeDirective` (daily deltas per variable) from `clinical_course`, and the disease onset impact (`initial_state_impact` of the disease YAML).
- Scenario and medication flags (`scenario_flags_from_protocol`, `medication_flags_from_context`).

## Outputs
- `PhysiologicalState` (`clinosim/types/clinical.py`): the snapshot of all state variables.
- `derive_lab_values(...)` returns a plain dict of true lab values (consumed by the `observation` module); `derive_vital_signs(...)` and `derive_observed_vitals(...)` return plain dicts of vital signs.

## Dependencies
- `patient` (profile, baseline vitals), `clinical_course` (drives the daily changes), `observation` (pediatric ranges, medication-effect shares), `longitudinal` (HbA1c and LDL latents).

---

## Internal Design

### State variables

| Variable | Range | Description | Key lab correlates |
|---|---|---|---|
| `inflammation_level` | 0.0–1.0 | 0 = normal, 1 = critical | CRP, WBC, PCT, ESR, Albumin, Ferritin |
| `renal_function` | 0.0–1.0 | 1 = eGFR > 90, 0 = anuria | Creatinine, BUN, eGFR, K, Ca, P, HCO3 |
| `cardiac_function` | 0.0–1.0 | 1 = EF > 60%, 0 = shock | BNP/NT-proBNP, troponin (if acute), EF |
| `hepatic_function` | 0.0–1.0 | 1 = normal, 0 = failure | AST, ALT, ALP, GGT, T-Bil, Albumin, PT-INR |
| `anemia_level` | 0.0–1.0 | 0 = normal, 1 = severe | Hb, Hct, RBC, MCV, reticulocyte |
| `coagulation_status` | 0.0–1.0 | 0 = normal, 1 = DIC | PT-INR, aPTT, fibrinogen, D-dimer, platelets |
| `volume_status` | -1.0–+1.0 | -1 = dehydration, +1 = overload | BUN/Cr ratio, urine specific gravity, Na, Hct (hemoconcentration) |
| `perfusion_status` | 0.0–1.0 | 1 = normal, 0 = shock | Lactate (acute drop below `perfusion_baseline`), base excess, urine output |
| `ph_status` | -1.0–+1.0 | -1 = acidosis, +1 = alkalosis | pH, pCO2, HCO3, base excess, anion gap |
| `sympathetic_activation` | 0.0–1.0 | 0 = none, 1 = maximal autonomic hyperactivity | HR, BP, RR, temperature |
| `pain_level` | 0.0–1.0 | 0 = none, 1 = worst pain (NRS ≈ 10 × value) | pain score; HR / BP above 0.4 |
| `oxygenation_impairment` | 0.0–1.0 | 0 = normal gas exchange, 1 = severe hypoxemia | SpO2, pO2, RR, HR, pCO2 (hyperventilation) |
| `consciousness_impairment` | 0.0–1.0 | 0 = alert, 1 = unresponsive | AVPU (→ GCS, NEWS2, Braden, Morse), JCS phrases |
| `respiratory_fraction` | 0.0–1.0 | routes `ph_status` between metabolic (0) and respiratory (1) axes | HCO3 vs pCO2 |
| `glucose_status` | -1.0–+1.0 | acute glycemic drive (+ = hyperglycemia, e.g. DKA / HHS) | Glucose |
| `sodium_status` | -1.0–+1.0 | - = hyponatremia, + = hypernatremia | Na, Cl, Ca |
| `anion_gap_status` | -1.0–+1.0 | -1 = non-AG hyperchloremic, +1 = high-AG acidosis | Cl (anion gap) |
| `potassium_status` | -1.0–+1.0 | acute potassium shift: + = efflux out of the cells (insulin deficiency), - = the intracellular shift and kaliuresis of insulin / fluid / acidosis correction (Issue #4783) | K |
| `respiratory_depression` | 0.0–1.0 | opioid / sedative hypoventilation (Issue #2154) | RR |

The 19 variables above are the canonical set returned by
`engine.canonical_state_vars()`; their ranges live in
`reference_data/state_variable_ranges.yaml`. `PhysiologicalState` also
carries `glycemic_control: float | None` (chronic diabetic control, not
a delta-driven axis).

Glucose rule (Issue #4547): a diabetic's baseline fasting glucose is
`dm_best + (1 - control) * dm_span` (`chronic_glycemic_thresholds.yaml`,
122 and 150 mg/dL), where the control is the protocol's forced
`glycemic_control` (DKA / HHS) when set, else
`glycemic_control_from_hba1c` of the patient's HbA1c latent at the encounter
(the inverse of `hba1c_from_glycemic_control`), else
`default_glycemic_control`. The line is fitted to the ADAG fasting glucose
by HbA1c group (Wei, Zheng and Nathan, Diabetes Care 2014;37:1048-51): about
122 mg/dL at HbA1c 6 % and 24.9 mg/dL per HbA1c %.

Potassium rule (Issue #4783): serum K is `4.0 + (1 - renal) * 2.2 + max(0, -ph) * 0.8 + potassium_status * 2.5` (`_lab_derivation_thresholds.py`), clamped to 2.5-8.0 mmol/L. `potassium_status` is the part of the potassium that neither the renal function nor the pH carries: the disease YAML sets a positive onset value for diabetic ketoacidosis (the efflux of insulin deficiency; most patients present with a normal or high K) and authors a trajectory that takes it negative in the first two days (insulin, volume expansion, acidosis correction and kaliuresis), then back toward 0. Source: ADA/EASD 2024 hyperglycemic crises consensus (Umpierrez et al., Diabetes Care 2024;47:1257-1275), "Within 48 h of admission, potassium levels typically decline by 1-2 mmol/l during treatment of DKA, HHS and mixed DKA/HHS"; hypokalaemia (<3.5 mmol/l) occurred in about 55 % of DKA stays. Renal failure keeps the K higher at the same shift because the renal term is additive. At 0 (every other disease) the derivation is unchanged.

#### Symptom axes (Issue #2052 and follow-ups)

The four symptom axes default to 0, are clamped to their range by `state_variable_ranges.yaml`, and contribute nothing at 0.

- **Set by**:
  - disease / encounter YAML `initial_state_impact` (by severity)
  - `course_archetypes[].trajectory` deltas
  - complication `state_impact`
  - chronic baselines in `initialize_state` (hip / knee osteoarthritis → `pain_level = 0.1 + 0.8 × severity`)
- **Recovery**: `natural_recovery_directive` lowers them daily (`SYMPTOM_AXIS_DAILY_RECOVERY`: pain and sympathetic 0.12, oxygenation 0.08, consciousness 0.05). The daily loop keeps them at or above the chronic baseline captured before the acute impact (`apply_symptom_floor`).
- **Vitals** (`_vital_signs_thresholds.py`):
  - sympathetic → HR +35, SBP +30, DBP +15, RR +6, T +0.8 °C at 1.0
  - pain adds `0.8 × max(0, pain − 0.4)` to the sympathetic drive, so mild / chronic pain does not raise HR / BP
  - oxygenation → SpO2 −25, RR +14, HR +20 at 1.0
  - `room_air_saturation()` is shared by the SpO2 vital and blood-gas pO2 (Severinghaus inversion); oxygenation also lowers pCO2 (hyperventilation) unless CO2 is retained. `pulmonary_inflammation=False` (a pediatric URI / otitis media visit, Issue #2987) keeps inflammation from lowering SpO2
  - On supplemental oxygen or the ventilator at the draw, the blood-gas pO2 follows the saturation on oxygen (`derive_lab_values(sao2_pct=...)`, set by the daily loop from the stay's oxygen course via `oxygen_saturation_for_lab`), so a gas drawn next to a charted SpO2 of 98% is not below 55 mmHg (Issue #3649). Off oxygen, and on the admission-day labs before oxygen starts, it is the room-air value.
- **Observations**:
  - pain score = max(noise draw, round(10 × pain_level)) for inpatient / ED; outpatient records it when set; FHIR LOINC 72514-3
  - AVPU = consciousness + N(0, 0.12) mapped to V ≥ 0.25, P ≥ 0.5, U ≥ 0.75 (inpatient and ED; clinic visits do not assess it)
  - perfusion fallback (Issue #3519): without a consciousness driver, perfusion (the acute reading, Issue #4539) < 0.4 (and < 0.6 in neuro diseases) reduces AVPU only on hospital day 0 (the admission day); refractory shock (perfusion < 0.2) reduces it on any day, so a compensated plateau is not drowsiness
  - delirium (Issue #3519): a patient with `delirium_susceptibility` >= 0.3 whose AVPU stays at Voice or Pain for 2 or more days (`clinical_course/reference_data/delirium_derivation.yaml`) gets a `delirium` complication (onset, duration, resolution; ICD-10-CM / ICD-10 F05 as a secondary diagnosis), see `clinical_course/delirium.py`
- **Decisions**:
  - discharge is unsafe while sympathetic ≥ 0.25, oxygenation > baseline + 0.12, consciousness ≥ baseline + 0.25 or perfusion (the acute reading, Issue #4539) < 0.5; the stay extends to the protocol maximum, then discharge goes to SNF
  - oxygen starts below SpO2 92% (88% for COPD) and raises the recorded SpO2
  - ED release requires reassessment within limits
  - complication risk factors accept `<axis> <op> <value>`
  - airway / ICU escalation at consciousness ≥ 0.62 or oxygenation ≥ 0.6

### Readers of `perfusion_status` (Issues #4539, #4540, #4541)

`perfusion_status` is a baseline-plus-offset variable. `initialize_state` records three values for a stay:

- `perfusion_baseline`: the patient's chronic perfusion (cardiac reserve, the chronic cardiac couplings of heart failure `I50`, ischaemic heart disease `I25` and atrial fibrillation `I48`, and the chronic volume state), `cardiac × 0.8 + 0.2 (+ volume terms)`;
- `perfusion_healthy_reference`: the chronic perfusion of a patient of the same age without chronic cardiac disease. It is `perfusion_healthy_reference(profile)`: the same formula, euvolemic, at the mean cardiac reserve of that age, `PatientPhysiologicalProfile.cardiac_reserve_expected` (patient `activator.expected_reserve`: the mean `a / (a + b)` of the reserve draw `Beta(30, 2)`, 0.9375, less the age penalty `0.005 × (age − 40)` past 40, floored at 0.1). A patient without a chronic cardiac code has a baseline drawn around this reference (the normal spread of reserve); only a chronic cardiac code lowers the baseline below the spread. When the profile has no expected reserve, the patient's own reserve is the reference (no shortfall from the spread);
- the acute deficit (`perfusion_acute_offset`, authored deltas).

Every reader of `perfusion_status` reads one of four quantities:

| Reads | Function | Value |
|---|---|---|
| `level` | the attribute | `perfusion_status` |
| `acute` | `perfusion_acute_reading` | `perfusion_status + max(0, perfusion_healthy_reference − perfusion_baseline)`: the chronic shortfall below the healthy reference is added back, so a chronic reduction is not counted again; a patient whose baseline lies in the healthy spread reads the level. Equal to the level when no reference is recorded |
| `own_baseline` | `perfusion_relative_to_baseline` | `perfusion_status + (1 − perfusion_baseline)`: 1 minus the drop below the patient's own baseline (Issue #3962) |
| `lactate_deficit` | `lactate_perfusion_deficit` | `max(0, perfusion_baseline − perfusion_status) / perfusion_baseline`, 0..1 (Issue #3962) |

Three reader classes:

- **acute** readers decide on the acute illness and read the acute drop (`acute`). "Chronic" means a shortfall below the healthy reference of the patient's age, not the normal spread of reserve in people without heart disease. The shock check and the lactate read the drop below the patient's own baseline (Issue #3962) and keep it: their thresholds were set on that reading.
- **chronic** readers describe function and read the level (`level`): a chronic reduction belongs in them.
- **coupling** readers (couplings and rate laws) are decided per rule with a source; a rule kept on the level without one is marked "needs source".

`state` rows read the value only to build or move the state itself; they are not decisions.

| Reader | Reads | Class | Decision and reason |
|---|---|---|---|
| `clinosim/modules/observation/avpu.py::avpu_from_state` | acute | acute | consciousness level from perfusion (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::monitoring_tier` | acute | acute | vitals round frequency (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::is_unsafe_for_home` | acute | acute | hypoperfusion unsafe for home; SNF disposition and stay extension (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | acute | acute | country discharge criterion `min_perfusion` (Issue #4539) |
| `clinosim/modules/device/engine.py::_evaluate_indications` | acute | acute | device indication `hypoxia` (Issue #4539) |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | acute | acute | HR, SBP and DBP: the chronic level is in `BaselineVitals`, so the shortfall is not counted twice (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | acute | acute | acuity of the acute-illness ADL penalty after day 0, with the oxygenation above the stay's chronic floor (Issue #4541) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | level | chronic | Barthel perfusion penalty (Issue #4541) |
| `clinosim/modules/critical_care/escalation.py::is_in_shock` | own_baseline | acute | shock and ICU escalation (Issue #3962) |
| `clinosim/modules/physiology/engine.py::_add_perfusion_labs` | lactate_deficit | acute | lactate (Issue #3962) |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | lactate_deficit | coupling | lactic-acid term of `ph_status`, the deficit the lactate reads; lactic acidosis is a raised lactate with a low pH or bicarbonate (Issue #4540) |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | level | coupling | pre-renal renal loss below 0.5; kept on the level, needs source (Issue #4540) |
| `clinosim/modules/observation/fluid_balance_model.py::urine_mean_ml` | level | coupling | oliguria below `perfusion_oliguria_below`; kept on the level, needs source (Issue #4540) |
| `clinosim/simulator/discharge_gate.py::_evaluate_mortality` | level | coupling | in-hospital mortality multiplier below `MORTALITY_LOW_PERFUSION_THRESHOLD`, a daily hazard on the current state; kept on the level, needs source (Issue #4540) |
| `clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES` | level | coupling | complication risk factors `cardiogenic_shock` and `perfusion_status <op> <n>` (hazard multipliers); kept on the level, needs source |
| `clinosim/modules/device/engine.py::_peak_state_for_encounter` | level | state | the worst state of the stay, carrying the baseline and reference for `_evaluate_indications` |
| `clinosim/modules/clinical_course/terminal_course.py::terminal_state` | level | state | perfusion capped at death |
| `clinosim/simulator/emergency.py::ed_treatment_response` | level | state | ED treatment response |

The disease archetypes' `triggers` (`condition: "perfusion_status < 0.3"`) are not read by the simulator. The guard test `tests/unit/modules/physiology/test_perfusion_readers_4539.py` finds every read of `perfusion_status` and every call of the three reading functions in `clinosim/` and fails when one is not in this table with the reading it uses.

The pH coupling (Issue #4540) is two rules. The lactic-acid term is a level, like the lactate it agrees with: it sets a floor `min(ph_status, lactic_acid × PH_COMBINED_ACID_SCALE)` that follows the current deficit, as the coagulation coupling does (Issue #2237); at a constant deficit a second call changes nothing. Renal acid retention stays a rate law: it is added at each coupling call (once per daily update and once at a disease onset), because acid the failing kidney does not excrete accumulates day after day; the rate is a modelling choice and needs a source. The constants are unchanged; their size is a modelling choice without a source.


### Axes with a chronic baseline (Issues #4542, #4543)

`renal_function` (Issue #4542), `anemia_level` and `sodium_status` (Issue #4543) are baseline-plus-offset variables . `initialize_state` records each patient's chronic value once, after the clamp:

| Axis | Baseline | Chronic contributions | Recovery direction |
|---|---|---|---|
| `renal_function` | `renal_baseline` | renal reserve, CKD (`N18`) | up |
| `anemia_level` | `anemia_baseline` | the anemia of severe CKD (`CKD_SEVERE_ANEMIA_BUMP`) | down |
| `sodium_status` | `sodium_baseline` | the dilutional hyponatremia of heart failure and cirrhosis (`K74`) | toward 0 (a toward-zero axis) |

`hepatic_function` keeps no baseline: no stay ended with a hepatic function above its chronic value in Japan and two did in the United States in the measurement of Issue #4543, within noise, so it was left out. `cardiac_function` keeps no baseline yet: in the Japanese cohort 15 of 53 stays with chronic heart failure, ischaemic heart disease or atrial fibrillation ended with a cardiac function above the chronic value (the heart-failure course authors more recovery than its onset deficit), but in a measurement run that stopped that recovery at the chronic value, Japanese heart-failure stays were held toward the stay limit (median length of stay 29 days for 18 stays against 18 days for 21 stays without it; skilled-nursing discharges 9 against 5): an old patient at the chronic cardiac function does not reach the Japanese discharge criterion `min_perfusion` 0.8 (the healthy perfusion reference of the age falls below 0.8 from about age 78), and the course's diuresis leaves the volume below −0.7 at discharge in most of these stays. The axis is added once those two are settled. The attribute stays the value every reader sees; the acute offset is its distance from the baseline and is not stored apart, so a writer that sets the attribute directly (the transfusion of anemia, the offset carried from the last discharge, Issue #4544) moves the offset with it.

Rules (`engine.py::apply_state_delta`, table `CHRONIC_BASELINE_AXES`):

- A delta in the axis' recovery direction shrinks the acute offset and stops at the recovery target; it never moves the value past it. A delta that worsens the axis is applied in full. For `sodium_status` the recovery direction is toward 0 from the current side: a chronic hyponatremia is not corrected in the stay (a delta toward normal at the baseline changes nothing), a deeper hyponatremia or a hypernatremia is applied in full, and its recovery stops at the baseline.
- The recovery target is the baseline, except that it leaves out the part a coupling holds and takes back itself, so a recovery cannot spend that part a second time: `renal_baseline − prerenal_loss` (the pre-renal loss of the perfusion coupling, Issue #3355) and `sodium_baseline + dehydration_sodium_shift` (the dehydration shift, Issue #4545).
- The daily natural anemia recovery (`clinical_course.natural_recovery_directive`, marrow erythropoiesis) and the coupling's recovery of the anemia of inflammation stop at `anemia_baseline`; the transfusion lift (`simulator/inpatient.py`) is a treatment and is not bounded.
- The offset changes only by the authored deltas of the course, complications, procedures and onsets, the daily natural recovery and the couplings named above, which net as before; it does not decay through another variable (the perfusion offset still shrinks with inflammation, Issue #3962). Until sources on the recovery courses are read (AKI; acute blood loss anemia against the anemia of CKD; hyponatremia correction in heart failure and cirrhosis), the authored sums and rates are the recovery budget: the same recovery, applied to the offset, stopping at the baseline. No rate is changed.
- A state not built by `initialize_state` has no baseline (`None`) and recovers as before.

Every reader of the axis reads the attribute (`level`). Classes as for `perfusion_status`: an **acute** decision should read the drop below the baseline; a **chronic** reader (labs, drug dosing, the indication of renal replacement) reads the function itself, where a chronic reduction belongs; a **coupling** reader is decided per rule and kept on the level without a source; `state` rows build or move the state. `acute_pending` marks an acute decision that still reads the level; changing it moves stays, so it is a follow-up and the row gives its count.

| Reader | Axis | Reads | Class | Decision and reason |
|---|---|---|---|---|
| `clinosim/modules/physiology/engine.py::_add_renal_labs` | renal_function | level | chronic | creatinine, BUN, eGFR, K and Na measure the function; at the baseline the creatinine is the home creatinine (`baseline_creatinine`) |
| `clinosim/modules/physiology/engine.py::_add_electrolyte_labs` | renal_function | level | chronic | phosphate, magnesium and calcium follow the function |
| `clinosim/modules/physiology/engine.py::_add_cardiac_labs` | renal_function | level | coupling | renal clearance term of troponin; kept on the level, needs source |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | renal_function | level | coupling | renal acid retention below `PH_RENAL_ACID_RENAL_THRESHOLD` (a rate law) and the pre-renal loss it writes; kept on the level, needs source |
| `clinosim/modules/physiology/engine.py::initialize_state` | renal_function | level | state | sets the chronic value and `renal_baseline` |
| `clinosim/modules/observation/fluid_balance_model.py::intake_is_restricted` | renal_function | level | chronic | fluid restriction below the renal threshold: a patient with chronic kidney disease is restricted too |
| `clinosim/modules/observation/fluid_balance_model.py::urine_mean_ml` | renal_function | level | coupling | urine output from the excretion capacity; kept on the level, needs source |
| `clinosim/modules/renal/renal_replacement.py::is_renal_replacement_due` | renal_function | level | chronic | a dialysis session needs the function below `renal_function_below` with the indication present |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | renal_function | level | acute_pending | country criterion `min_renal` (US 0.5, JP 0.6) is a "no acute organ dysfunction" check, but a patient whose chronic value is at or below it never meets it; follow-up (Issue #4542 measured the stays, see the pull request) |
| `clinosim/simulator/inpatient.py::_finalize_discharge` | renal_function | level | chronic | discharge prescription renal holds read the function at discharge |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | renal_function | level | chronic | Barthel renal penalty |
| `clinosim/simulator/vitals_pipeline.py::_generate_daily_io` | renal_function | level | coupling | base urine volume; kept on the level, needs source |
| `clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES` | renal_function | level | coupling | complication risk factor `renal_impairment` (below 0.6), a hazard multiplier; kept on the level, needs source |
| `clinosim/modules/physiology/engine.py::_add_blood_count_labs` | anemia_level | level | chronic | Hb and Hct measure the anemia, the chronic part included |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | anemia_level | level | coupling | anemia of inflammation above 0.5 (a rate law) and its recovery below 0.2, which stops at `anemia_baseline`; needs source |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | anemia_level | level | coupling | heart-rate rise with anemia (`HR_ANEMIA_SCALE`); the chronic anemia is not in `BaselineVitals`, so the level is not counted twice; needs source |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | anemia_level | level | chronic | discharge needs Hb above the transfusion trigger (`discharge.anemia_below` of `discharge_gate.yaml`), an absolute safety limit that a chronic anemia below it fails too |
| `clinosim/modules/validator/consistency.py::_check_discharge_hgb` | anemia_level | level | chronic | validator: no live discharge with Hb below 7.0 g/dL |
| `clinosim/simulator/daily_loop.py::_give_transfusion` | anemia_level | level | state | the transfusion lift |
| `clinosim/modules/physiology/engine.py::initialize_state` | anemia_level | level | state | sets the chronic value and `anemia_baseline` |
| `clinosim/modules/physiology/engine.py::_add_renal_labs` | sodium_status | level | chronic | Na measures the sodium, the chronic hyponatremia included |
| `clinosim/modules/physiology/engine.py::_add_electrolyte_labs` | sodium_status | level | chronic | chloride and calcium follow the sodium |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | sodium_status | level | state | the dehydration shift it holds and takes back (Issue #4545) |
| `clinosim/modules/physiology/engine.py::initialize_state` | sodium_status | level | state | clamps the chronic value and sets `sodium_baseline` |

The guard test `tests/unit/modules/physiology/test_chronic_baseline_readers_4542.py` finds every read of an axis of `CHRONIC_BASELINE_AXES` in `clinosim/` and fails when one is not in this table, or when the table lists a reader the code does not have.

### Discharge state carried into later encounters (Issue #4544)

A stay can end with an acute offset left: a creatinine still above the home value, a hemoglobin still below it. Before Issue #4544 the next encounter started again from the chronic state (a patient discharged with an unresolved AKI had the home creatinine at the clinic a week later), and a readmission got fixed values instead (`inflammation_level` at least 0.05, `renal_function` at most 0.9, for every readmitted patient). The code replaces both with the decayed offsets of the last discharge (`discharge_carry.py`, `reference_data/discharge_carry.yaml`):

- **Recorded at a live discharge** (`discharge_state`, called by the stay's write-back `simulator/helpers.py::_deactivate_to_layer1`): for each axis of `CHRONIC_BASELINE_AXES`, the offset of the last state from its baseline when it is in the worsening direction (renal function below, anemia above, sodium anywhere but between the baseline and 0), and the part of it the stay added beyond the offset carried into it at admission. It is kept on `HospitalizationSummary.discharge_state` and, for the encounters, on the person's `visit_ledger.discharge_states` (simulator bookkeeping, not written to the CIF). A death records nothing.
- **Carried into every encounter that starts from the chronic state** (`carry_discharge_state`, right after `initialize_state`): the inpatient admission (`simulator/inpatient.py::_admission_state`, any admission after a discharge, not only a scheduled readmission), the unknown-condition stay, the ED presentation, the outpatient visit, the monitoring labs injected into an outpatient record and the vitals of a vaccination encounter. The offsets are those of the last discharge on or before the encounter day, times `0.5 ** (days / half_life_days)` in whole days since that discharge, and nothing after `window_days`. The value is the baseline plus the offset (clamped); the baseline is unchanged, so an in-stay recovery of the carried part stops at the baseline as any other.
- **Cap**: the carried size of an axis is at most the largest offset a single stay of the person added on its own; offsets carried over repeated readmissions do not stack beyond the worst single stay (unit test `tests/unit/modules/physiology/test_discharge_carry_4544.py`).
- **Not carried**: `inflammation_level` (no chronic baseline: the fixed readmission floor is removed and the readmission's inflammation comes from its own onset), and the axes without a baseline.

| Axis | `half_life_days` | `window_days` | Source |
|---|---|---|---|
| `renal_function` | 14 | 90 | window: the ADQI 16 consensus report (Nat Rev Nephrol 2017, doi:10.1038/nrneph.2017.2), abstract: AKI is a decrease "occurring over 7 days or less", CKD "the persistence of kidney disease for a period of >90 days"; a reduction lasting longer is chronic, which the baseline models. Half-life: modelling choice, needs source (Kellum et al. 2017, PMID 27635668, abstract: 26.5 % of AKI episodes had no reversal by discharge and 9.7 % reversed after day 7, so an unresolved AKI at discharge is common, but no post-discharge rate is given) |
| `anemia_level` | 60 | 365 | window: Warner et al., JAMA Netw Open 2020;3(9):e2017843 (PMID 32970158), abstract: anemia prevalence after critical illness 56 % at 3 months, 52 % at 6 months, 45 % at 12 months. Half-life: modelling choice, needs source |
| `sodium_status` | 3 | 90 | modelling choice, needs source |

---

### Dialysis hemoglobin and chemotherapy marrow suppression (Issues #4670, #4674, #4687, #4688)

- **Anemia of kidney disease** (`ckd_anemia.py`, `reference_data/ckd_anemia.yaml`): `initialize_state` lifts `anemia_level` of a person with a CKD problem by the lift of the problem's stage; a person on maintenance dialysis (CKD G5 with the `Z99.2` problem, flag `on_maintenance_dialysis`) takes the dialysis lift instead. The blood-count derivation puts such a person at one registry hemoglobin, `maintenance_dialysis_hb_g_dl` (10.9 g/dL, the midpoint of the USRDS and JSDT means), for either sex. Draws nothing.
- **Marrow suppression of a chemotherapy cycle** (`chemo_myelosuppression.py`, `reference_data/chemo_myelosuppression.yaml`): a regimen's profile gives the depth of suppression on each cycle day; a patient's sensitivity (two standard-normal scores the caller draws once per course) turns it into the factors the neutrophil, platelet and other white-cell counts are multiplied by. `neutrophil_count.py` (`reference_data/neutrophil_fraction.yaml`) gives the neutrophil share of the white-cell count for the absolute neutrophil count. Neither module draws.

---

### Baseline state initialization

`initialize_state(profile, conditions, patient_id="")` builds the chronic state of a patient before any acute illness:

- `renal_function`, `cardiac_function` and `hepatic_function` start at the profile's `renal_reserve`, `cardiac_reserve` and `hepatic_reserve`.
- Every chronic condition then adjusts the state with its `severity_score` `s` (the coefficients are in `_coupling_coefficients.py`). All multiplicative terms combine by multiplication, then the three organ functions are clamped to a floor of 0.05:

| Condition (ICD prefix) | Effect |
|---|---|
| CKD (`N18`) | `renal_function *= 1 - 0.9 s`; when `s > 0.5`: `anemia_level` + the stage lift of `ckd_anemia.yaml` (0.15 for G4 and G5, 0.32 on maintenance dialysis, 0.15 for an unstaged problem) and `ph_status -= 0.1 s` |
| Heart failure (`I50`) | `cardiac_function *= 1 - 0.4 s`; when `s > 0.3`: `volume_status += 0.3 s`; `sodium_status -= 0.30 s` |
| Cirrhosis (`K74`) | `hepatic_function *= 1 - 0.5 s`; `coagulation_status += 0.2 s`; `sodium_status -= 0.40 s` |
| Fatty liver / alcohol use (`K76.0`, `F10`) | `hepatic_function *= 1 - 0.9 s` |
| COPD (`J44`) | `ph_status -= 0.05 s`; `respiratory_fraction = 1` |
| Asthma (`J45`) | `ph_status -= 0.02 s`; `respiratory_fraction = 1` |
| Hip / knee osteoarthritis (`M16`, `M17`) | `pain_level += 0.1 + 0.8 s` |
| Ischemic heart disease (`I25`) | `cardiac_function *= 1 - 0.2 s` |
| Atrial fibrillation (`I48`) | `cardiac_function *= 1 - 0.1 s` |
| Hypothyroidism (`E03`), diabetes | no state change (diabetes acts through the HbA1c and glucose rules) |

- `perfusion_status` is set from the cardiac function (`cardiac * 0.8 + 0.2`); `perfusion_baseline`, `perfusion_healthy_reference` and the chronic baselines of the three baseline axes are recorded (see the sections above). `inflammation_level` starts at 0.03 (a trace) and all other variables at their neutral value (0, or 1 for `renal_function`, `cardiac_function`, `hepatic_function` before the profile sets them).

The disease then adds its effect: `apply_disease_onset(state, severity, initial_impact, acid_base_type)` applies the disease's `initial_state_impact` for the severity, sets `respiratory_fraction` from the scenario's acid-base type (`metabolic` 0, `mixed` 0.5, `respiratory` 1), and calls the coupling rules. `update(state, directive, time_step)` applies a directive's daily deltas scaled by the step (a fraction of a day), shrinks the acute perfusion offset by the fraction the inflammation fell, and calls the coupling rules. `apply_state_delta` clamps each variable to its range (`state_variable_ranges.yaml`) and applies the chronic-baseline rule above.

### Inter-variable coupling rules

`apply_coupling_rules(state)` runs after each onset and each update. Order matters (constants in `_state_coupling_thresholds.py`):

1. **Perfusion** = `clamp(cardiac * 0.8 + 0.2 + volume_effect + perfusion_acute_offset, 0, 1)`, where `volume_effect` is `0.3 * volume_status` below `volume_status` -0.5, and -0.1 above +0.5 when `cardiac_function < 0.5`.
2. **Pre-renal loss** of the renal function follows the current perfusion deficit: `deficit_loss = max(0, 0.5 - perfusion) * 0.3`; the loss deepens at once and, once perfusion recovers, the held loss falls by 40 % of the gap per call (`prerenal_loss`). At a constant deficit a call changes nothing.
3. **pH**: when `renal_function < 0.3`, `ph_status` falls by `(0.3 - renal) * 0.5 * 0.1` per call (renal acid retention, a rate law). The lactic term sets a floor `min(ph_status, -(0.4 - lactic_perfusion) * 0.6 * 0.1)` when `lactic_perfusion = 1 - lactate_perfusion_deficit` is below 0.4.
4. **Coagulation** has two floors: `(inflammation - 0.7) * 1.0` when inflammation is above 0.7 (DIC), and `(0.4 - hepatic) * 1.0` when `hepatic_function < 0.4`.
5. **Anemia**: above inflammation 0.5, `anemia_level` rises by `(inflammation - 0.5) * 0.005` per call; below inflammation 0.2 and above anemia 0.05 it falls by 0.005 per call, stopping at `anemia_baseline`.
6. **Dehydration and sodium**: below `volume_status` -0.35 the sodium shift is `(|volume| - 0.35) * 1.2`, held in `dehydration_sodium_shift`, and removed again as the volume recovers.

### State to lab values (`derive_lab_values`)

`derive_lab_values(state, sex, age, ...)` returns true values (no noise; only the HbA1c measurement noise of 0.20 uses the optional `rng`). Core formulas, with constants from `_lab_derivation_thresholds.py` (`infl` is the inflammation level, plus the optional healthcare-associated-infection lift for CRP and WBC):

| Analyte | Formula |
|---|---|
| CRP (mg/L) | `0.3 + 400 * infl^3` |
| WBC (/uL) | `7000 + 12000 * infl` below infl 0.8; above it `max(1500, 7000 + 9600 - (infl - 0.8) * 30000)`; then the diurnal factor (see the observation page) |
| PCT (ng/mL) | `0.03 * exp(7 * infl)` |
| Albumin (g/dL) | `max(1.0, 4.69375 - 2.0 * infl - 1.5 * (1 - hepatic))` |
| Creatinine (mg/dL) | `base / renal` for `renal > 0.5`, else `base / 0.5 + (0.5 - renal) * 6.5`; `base` 0.80625 (male), 0.5859375 (female) |
| BUN (mg/dL) | `15 / max(renal, 0.1)`, times `1 + 0.5 * |volume|` when `volume_status < -0.3` |
| eGFR | the country's equation on the creatinine (`egfr.py`, applied in `observation.true_labs`); the engine's own value is the placeholder `120 * renal` |
| K (mmol/L) | `4.0 + (1 - renal) * 2.2 + max(0, -ph) * 0.8 + potassium_status * 2.5`, 2.5-8.0 |
| Na (mmol/L) | `140 + 14 * sodium_status - 3 * (1 - renal)`, 120-160 |
| BNP (pg/mL) | `15 * exp(2 * (1 - cardiac) + 5 * max(0, volume) * (1 - cardiac))`; for a person with chronic heart failure, the NYHA class level of `chronic_heart_failure_bnp.yaml` plus the rise of this formula above 15 (`chronic_bnp.py`, passed in by `observation.true_labs`) |
| AST, ALT (U/L), T-Bil (mg/dL) | `25 / 20 / 0.8` + `hep_injury` x `500 / 400 / 15`, with `hep_injury = max(0, 0.7 - hepatic) / 0.7` |
| Hb (g/dL) | `base * (1 - 0.7 * anemia)`, base 15 (male) / 13 (female), floor 3; Hct = 3 x Hb |
| Lactate (mmol/L) | `1.0 + 12 * lactate_perfusion_deficit` |
| HCO3, pCO2, pH | metabolic gain 31 on the metabolic share of `ph_status`; respiratory gain on the respiratory share (`respiratory_fraction`); Winter's-formula compensation (80 %) for a metabolic disturbance and renal compensation (0.35 per mmHg) for a respiratory one; pH from Henderson-Hasselbalch |
| Glucose (mg/dL) | non-diabetic baseline 95; diabetic baseline `122 + (1 - control) * 150`; plus glucose-status drive (500 per unit up, 55 per unit down), stress (50 * infl) and the post-meal lift |

Further analytes (Troponin I and CK-MB, the liver enzymes ALP, GGT, TP and LDH, the lipid panel, PT-INR with warfarin, the coagulation panel, electrolytes, HbA1c, platelets and the differential with chemotherapy marrow suppression) are derived in the same module; see `engine.py` and the threshold files. A child's creatinine, Hb, WBC and ALP are scaled to the age-banded pediatric interval of `observation/reference_data/pediatric_reference_ranges.yaml` (`pediatric_lab_scale`).

Medication effects enter through `medication_flags_from_context`: `on_warfarin` with `warfarin_effect` (the share of the effect on the day), and `ldl_reduction` from a statin and ezetimibe. A direct-acting oral anticoagulant does not change the INR in the model. The INR a patient on warfarin is managed to is the middle of the therapeutic range of the country, age and indication (`observation.true_labs`, Issue #5141).

### State to vital signs (`derive_vital_signs`, `derive_observed_vitals`)

`derive_vital_signs(state, baseline, timestamp, ...)` starts from the patient's `BaselineVitals` and adds (constants in `_vital_signs_thresholds.py`; `perf` is the acute perfusion reading, `symp` the sympathetic drive including pain above 0.4):

| Vital | Terms |
|---|---|
| Temperature (C) | baseline + inflammation lift `3.0 * infl` (below infl 0.5 `3.0 * infl^2 / 0.5`) + diurnal `-0.3 * cos((hour - 4) * pi / 12)` + `0.8 * symp`; 35-42 |
| Heart rate | baseline + `10 * max(0, T - 37)` + `40 * (1 - perf)` + `15 * anemia` + `55 * max(0, -volume)` + `35 * symp` + `20 * oxygenation`; the higher of it and an arrhythmia's ventricular rate; 40-180 |
| SBP | baseline + `15 * volume` - `40 * (1 - perf)` - `60 * max(0, infl - 0.7)` + `30 * symp`; 60-220 |
| DBP | baseline + `8 * volume` - `20 * (1 - perf)` - 0.6 x the distributive drop + `15 * symp`; 30-130 |
| Respiratory rate | baseline + `10 * max(0, -ph)` + `4 * infl` + `8 * (volume - 0.5)` above volume 0.5 + `6 * symp` + `14 * oxygenation` - respiratory depression; 8 to an age-dependent ceiling (45 for adults) |
| SpO2 (%) | `room_air_saturation`: baseline - `10 * (infl - 0.3)` above infl 0.3 (not for an inflammation outside the lung) - `5 * (volume - 0.3)` above volume 0.3 - `25 * oxygenation`; 60-100 |

A child's baseline heart and respiratory rate follow the child's age at the visit (`reference_age_months`). `derive_observed_vitals` adds measurement noise (Gaussian, SD 0.5 for temperature and 2.0 for the other vitals) and re-clamps each value; it is the one path shared by inpatient, ED and outpatient vitals.

### Time handling

`state_at(pre, post, fraction)` interpolates every numeric variable linearly between two states; `state_during_stay(day_states, admission_datetime, when)` returns the state at a time of the stay (hospital day 0 runs from admission to midnight, later days midnight to midnight; `day_states[k]` is the state at the start of day `k`). `lab_state_lag(lab_name)` gives CRP a 24-hour lag (`CRP_STATE_LAG_HOURS`: serum CRP rises above 5 mg/L by about 6 hours, peaks around 48 hours and has a half-life of about 19 hours; Pepys and Hirschfield, J Clin Invest 2003;111:1805-12) and every other analyte none. The daily loop derives a day's labs from the state at the draw time and each vital-sign reading from the state at its time.

### Cross-module notes
- **observation**: calls `derive_lab_values` (through `true_labs.patient_true_labs`) and `derive_observed_vitals`; adds the lab noise, flags and specimen effects described in the observation page.
- **clinical_course**: drives the state with `StateChangeDirective` deltas from the disease archetype trajectory, the natural recovery, complications and procedures.
- **patient**: supplies the organ reserves, the `BaselineVitals` and the chronic conditions.
- **simulator**: the daily loop, discharge gate and vitals pipeline read the state (see the reader tables above) and apply treatment effects as deltas to it (fluid, transfusion, vasopressors, diuretics and oxygen are handled in the simulator and clinical-course code, not by an intervention function of this module).

## Not implemented

The earlier design of this page described several things that the code does not have:

- An `apply_intervention` function with immediate effects of fluid boluses, transfusions, vasopressors, diuretics and intubation, an `InterventionEffect` type and a `treatment` module. The simulator applies such effects itself.
- `DerivedLabValues` and `DerivedVitalSigns` types (the derivations return plain dicts), `apply_circadian_variation` (only the WBC and temperature diurnal terms exist), and `get_effective_state_for_lab` with per-marker rise and fall lags for WBC, PCT, ESR, albumin, creatinine, BNP, lactate and troponin (only CRP has a lag).
- Multiple chronic conditions on one variable are combined by multiplication as in the table above; there are no `condition.category` names (the code matches ICD prefixes), no pregnancy offsets at initialization (`initialize_state` has no pregnancy argument), and no cortisol, iron or testosterone diurnal rhythms.
- A pediatric baseline-vitals function (`get_baseline_vitals_pediatric`) and a pediatric lab adjustment function by age band: a child's baseline vitals come from the patient activator and `observation.pediatric_ranges`, and the lab scaling is `pediatric_lab_scale` for four analytes.
- Pediatric disease protocols, drug dosing and encounter rules are owned by the `disease`, `order` and `encounter` modules, not this one.
