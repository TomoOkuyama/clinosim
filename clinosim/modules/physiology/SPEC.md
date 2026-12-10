# physiology — Physiological State Variables & State Space

> **Status: design document.** Parts of this file are the original design
> and describe more than the code implements. The implemented API, files
> and consumers are in [`README.md`](README.md). Symbols named only here —
> `InterventionEffect`, `DerivedLabValues`, `DerivedVitalSigns`, a
> `treatment` module — do not exist: `derive_lab_values` /
> `derive_vital_signs` return plain dicts, and medication effects on labs
> come from `medication_flags_from_context`.

## Purpose
Define the hidden physiological state variables that represent a patient's clinical condition, manage their evolution over time, and provide the mapping from state variables to observable values (lab results, vital signs). This is the core realism engine — all clinical observations are derived from this state, not generated independently.

## Inputs
- `PatientProfile`: Baseline state and individual-difference parameters
- `StateChangeDirective` from `clinical_course`: Disease progression, treatment effects, complications
- `InterventionEffect` from `treatment`: Immediate effects of medications, fluids, procedures

## Outputs
- `PhysiologicalState`: Snapshot of all state variables at a given point in time
- `DerivedLabValues`: Lab values computed from current state (consumed by observation module)
- `DerivedVitalSigns`: Vital signs computed from current state (consumed by nursing module)

## Dependencies
- `patient` (determines baseline values)
- `clinical_course` (drives state changes via disease trajectory)
- `treatment` (immediate intervention effects)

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

Shipped glucose rule (Issue #4547): a diabetic's baseline fasting glucose is
`dm_best + (1 - control) * dm_span` (`chronic_glycemic_thresholds.yaml`,
122 and 150 mg/dL), where the control is the protocol's forced
`glycemic_control` (DKA / HHS) when set, else
`glycemic_control_from_hba1c` of the patient's HbA1c latent at the encounter
(the inverse of `hba1c_from_glycemic_control`), else
`default_glycemic_control`. The line is fitted to the ADAG fasting glucose
by HbA1c group (Wei, Zheng and Nathan, Diabetes Care 2014;37:1048-51): about
122 mg/dL at HbA1c 6 % and 24.9 mg/dL per HbA1c %. The pseudo-code glucose
block below is the original design.

Shipped potassium rule (Issue #4783): serum K is `4.0 + (1 - renal) * 2.2 + max(0, -ph) * 0.8 + potassium_status * 2.5` (`_lab_derivation_thresholds.py`), clamped to 2.5-8.0 mmol/L. `potassium_status` is the part of the potassium that neither the renal function nor the pH carries: the disease YAML sets a positive onset value for diabetic ketoacidosis (the efflux of insulin deficiency; most patients present with a normal or high K) and authors a trajectory that takes it negative in the first two days (insulin, volume expansion, acidosis correction and kaliuresis), then back toward 0. Source: ADA/EASD 2024 hyperglycemic crises consensus (Umpierrez et al., Diabetes Care 2024;47:1257-1275), "Within 48 h of admission, potassium levels typically decline by 1-2 mmol/l during treatment of DKA, HHS and mixed DKA/HHS"; hypokalaemia (<3.5 mmol/l) occurred in about 55 % of DKA stays. Renal failure keeps the K higher at the same shift because the renal term is additive. At 0 (every other disease) the derivation is unchanged.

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
  - delirium (Issue #3519): a patient with `delirium_susceptibility` >= 0.3 whose AVPU stays below Alert for 2 or more consecutive days gets a `delirium` complication (onset, duration, resolution; ICD-10-CM / ICD-10 F05 as a secondary diagnosis), see `clinical_course/delirium.py`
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

Three reader classes (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` §7.1):

- **acute** readers decide on the acute illness and read the acute drop (`acute`). "Chronic" means a shortfall below the healthy reference of the patient's age, not the normal spread of reserve in people without heart disease. The shock check and the lactate read the drop below the patient's own baseline (Issue #3962) and keep it: their thresholds were set on that reading.
- **chronic** readers describe function and read the level (`level`): a chronic reduction belongs in them.
- **coupling** readers (couplings and rate laws) are decided per rule with a source; a rule kept on the level without one is marked "needs source".

`state` rows read the value only to build or move the state itself; they are not decisions.

| Reader | Reads | Class | Decision and reason |
|---|---|---|---|
| `clinosim/modules/observation/avpu.py::avpu_from_state` | acute | acute | consciousness level from perfusion (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::monitoring_tier` | acute | acute | vitals round frequency (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::unsafe_for_home` | acute | acute | hypoperfusion unsafe for home; SNF disposition and stay extension (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | acute | acute | country discharge criterion `perfusion_min` (Issue #4539) |
| `clinosim/modules/device/engine.py::_evaluate_indications` | acute | acute | device indication `hypoxia` (Issue #4539) |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | acute | acute | HR, SBP and DBP: the chronic level is in `BaselineVitals`, so the shortfall is not counted twice (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | acute | acute | acuity of the acute-illness ADL penalty after day 0, with the oxygenation above the stay's chronic floor (Issue #4541) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | level | chronic | Barthel perfusion penalty (Issue #4541) |
| `clinosim/modules/critical_care/escalation.py::in_shock` | own_baseline | acute | shock and ICU escalation (Issue #3962) |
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

`renal_function` (Issue #4542), `anemia_level` and `sodium_status` (Issue #4543) are baseline-plus-offset variables (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` §7.2 item 4). `initialize_state` records each patient's chronic value once, after the clamp:

| Axis | Baseline | Chronic contributions | Recovery direction |
|---|---|---|---|
| `renal_function` | `renal_baseline` | renal reserve, CKD (`N18`) | up |
| `anemia_level` | `anemia_baseline` | the anemia of severe CKD (`CKD_SEVERE_ANEMIA_BUMP`) | down |
| `sodium_status` | `sodium_baseline` | the dilutional hyponatremia of heart failure and cirrhosis (`K74`) | toward 0 (a toward-zero axis) |

`hepatic_function` keeps no baseline: no stay ended with a hepatic function above its chronic value in Japan and two did in the United States in the measurement of Issue #4543, within noise, so it was left out. `cardiac_function` keeps no baseline yet: in the Japanese cohort 15 of 53 stays with chronic heart failure, ischaemic heart disease or atrial fibrillation ended with a cardiac function above the chronic value (the heart-failure course authors more recovery than its onset deficit), but in a measurement run that stopped that recovery at the chronic value, Japanese heart-failure stays were held toward the stay limit (median length of stay 29 days for 18 stays against 18 days for 21 stays without it; skilled-nursing discharges 9 against 5): an old patient at the chronic cardiac function does not reach the Japanese discharge criterion `perfusion_min` 0.8 (the healthy perfusion reference of the age falls below 0.8 from about age 78), and the course's diuresis leaves the volume below −0.7 at discharge in most of these stays. The axis is added once those two are settled. The attribute stays the value every reader sees; the acute offset is its distance from the baseline and is not stored apart, so a writer that sets the attribute directly (the transfusion of anemia, the offset carried from the last discharge, Issue #4544) moves the offset with it.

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
| `clinosim/modules/renal/renal_replacement.py::renal_replacement_due` | renal_function | level | chronic | a dialysis session needs the function below `renal_function_below` with the indication present |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | renal_function | level | acute_pending | country criterion `renal_min` (US 0.5, JP 0.6) is a "no acute organ dysfunction" check, but a patient whose chronic value is at or below it never meets it; follow-up (Issue #4542 measured the stays, see the pull request) |
| `clinosim/simulator/inpatient.py::_finalize_discharge` | renal_function | level | chronic | discharge prescription renal holds read the function at discharge |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | renal_function | level | chronic | Barthel renal penalty |
| `clinosim/simulator/vitals_pipeline.py::_generate_daily_io` | renal_function | level | coupling | base urine volume; kept on the level, needs source |
| `clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES` | renal_function | level | coupling | complication risk factor `renal_impairment` (below 0.6), a hazard multiplier; kept on the level, needs source |
| `clinosim/modules/physiology/engine.py::_add_blood_count_labs` | anemia_level | level | chronic | Hb and Hct measure the anemia, the chronic part included |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | anemia_level | level | coupling | anemia of inflammation above 0.5 (a rate law) and its recovery below 0.2, which stops at `anemia_baseline`; needs source |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | anemia_level | level | coupling | heart-rate rise with anemia (`HR_ANEMIA_SCALE`); the chronic anemia is not in `BaselineVitals`, so the level is not counted twice; needs source |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | anemia_level | level | chronic | discharge needs Hb above the transfusion trigger (`DISCHARGE_ANEMIA_MAX`), an absolute safety limit that a chronic anemia below it fails too |
| `clinosim/modules/validator/consistency.py::_check_discharge_hgb` | anemia_level | level | chronic | validator: no live discharge with Hb below 7.0 g/dL |
| `clinosim/simulator/inpatient.py::_admission_procedures` | anemia_level | level | state | the transfusion lift |
| `clinosim/modules/physiology/engine.py::initialize_state` | anemia_level | level | state | sets the chronic value and `anemia_baseline` |
| `clinosim/modules/physiology/engine.py::_add_renal_labs` | sodium_status | level | chronic | Na measures the sodium, the chronic hyponatremia included |
| `clinosim/modules/physiology/engine.py::_add_electrolyte_labs` | sodium_status | level | chronic | chloride and calcium follow the sodium |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | sodium_status | level | state | the dehydration shift it holds and takes back (Issue #4545) |
| `clinosim/modules/physiology/engine.py::initialize_state` | sodium_status | level | state | clamps the chronic value and sets `sodium_baseline` |

The guard test `tests/unit/modules/physiology/test_chronic_baseline_readers_4542.py` finds every read of an axis of `CHRONIC_BASELINE_AXES` in `clinosim/` and fails when one is not in this table, or when the table lists a reader the code does not have.

### Discharge state carried into later encounters (Issue #4544)

A stay can end with an acute offset left: a creatinine still above the home value, a hemoglobin still below it. Before Issue #4544 the next encounter started again from the chronic state (a patient discharged with an unresolved AKI had the home creatinine at the clinic a week later), and a readmission got fixed values instead (`inflammation_level` at least 0.05, `renal_function` at most 0.9, for every readmitted patient). Design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` §7.2 item 5 replaces both with the decayed offsets of the last discharge (`discharge_carry.py`, `reference_data/discharge_carry.yaml`):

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

> **Implementation status.** The pseudo-code from here to "Temporal lag
> model" is the original design. Shipped signatures (`engine.py`):
> `initialize_state(profile, conditions, patient_id="")` (no
> `pregnancy` argument; chronic couplings are applied inline from
> `_coupling_coefficients.py`, there is no `apply_chronic_condition`),
> `derive_lab_values(state, sex, age, has_diabetes=False, rng=None,
> hour=6, myocardial_injury=False, causes_vte=False, on_warfarin=False,
> warfarin_effect=1.0, hai_inflammation_lift=0.0, has_dyslipidemia=False, hba1c_latent=None,
> ldl_reduction=0.0, sao2_pct=None, ldl_latent=None)`
> (circadian variation is applied inside it), `derive_vital_signs(state,
> baseline, timestamp)` and `derive_observed_vitals(state, baseline,
> timestamp, rng)`. `apply_circadian_variation`, `apply_intervention`,
> `get_effective_state_for_lab`, `get_baseline_vitals_pediatric` and
> `derive_lab_values_pediatric_adjustment` do not exist. See
> [`README.md`](README.md).

```python
def initialize_state(profile: PatientPhysiologicalProfile, 
                     conditions: list[ChronicCondition],
                     pregnancy: PregnancyState | None) -> PhysiologicalState:
    state = PhysiologicalState()
    
    # Start from organ reserves
    state.renal_function = profile.renal_reserve
    state.cardiac_function = profile.cardiac_reserve
    state.hepatic_function = profile.hepatic_reserve
    
    # Chronic condition adjustments
    for c in conditions:
        state = apply_chronic_condition(state, c)
    
    # Healthy baseline for other variables
    state.inflammation_level = 0.03       # trace CRP ~0.5 mg/L
    state.anemia_level = 0.0
    state.coagulation_status = 0.0
    state.volume_status = 0.0
    state.perfusion_status = min(1.0, state.cardiac_function * 1.1)  # tracks cardiac
    state.ph_status = 0.0
    
    # Pregnancy adjustments (if applicable)
    if pregnancy:
        state = apply_pregnancy_offsets(state, pregnancy)
    
    return state

def apply_chronic_condition(state, condition):
    severity = condition.severity_score  # 0.0–1.0
    
    match condition.category:
        case "CKD":
            state.renal_function *= (1.0 - severity * 0.5)
            # CKD causes secondary effects
            if severity > 0.5:  # stage 4+
                state.anemia_level += 0.15      # renal anemia
                state.ph_status -= severity * 0.1  # metabolic acidosis tendency
        case "heart_failure":
            state.cardiac_function *= (1.0 - severity * 0.4)
            if severity > 0.3:
                state.volume_status += severity * 0.3  # fluid overload tendency
        case "cirrhosis":
            state.hepatic_function *= (1.0 - severity * 0.5)
            state.coagulation_status += severity * 0.2  # coagulopathy
            state.anemia_level += severity * 0.1
        case "anemia":
            state.anemia_level = severity * 0.6
        case "COPD":
            state.ph_status -= severity * 0.05  # chronic respiratory acidosis compensation
        case "diabetes":
            pass  # affects labs directly (glucose, HbA1c) but not state variables much
        case "atrial_fibrillation":
            state.cardiac_function *= 0.9  # mildly reduced efficiency
    
    return state
```

### Multiple chronic conditions affecting the same variable

**Resolution rule: multiplicative, then clamp.**

```python
# Example: patient with CKD stage 3 + diabetes nephropathy + dehydration on admission
# CKD: renal_function *= 0.75
# Diabetes nephropathy: already reflected in CKD severity
# Dehydration (volume_status = -0.3): causes pre-renal component → handled by coupling rules
# Result: renal_function = base_reserve * 0.75, then coupling further reduces based on perfusion
```

This avoids double-counting while allowing multiple conditions to compound.

---

### Inter-variable coupling rules

After each `update()` call, coupling rules propagate changes between state variables. These represent physiological dependencies that are always active.

```python
def apply_coupling_rules(state: PhysiologicalState):
    """
    Apply physiological coupling between state variables.
    Order matters: upstream variables affect downstream ones.
    """
    
    # === Perfusion depends on cardiac function and volume ===
    # Low cardiac output or severe dehydration → poor perfusion
    volume_effect = 0.0
    if state.volume_status < -0.5:      # severe dehydration
        volume_effect = state.volume_status * 0.3  # negative → reduces perfusion
    elif state.volume_status > 0.5:     # severe overload with failing heart
        if state.cardiac_function < 0.5:
            volume_effect = -0.1        # pulmonary edema worsens perfusion
    
    # Issue #3962: + state.perfusion_acute_offset (the authored perfusion_status
    # deltas, <= 0; recovery deltas and the fall of inflammation shrink it).
    state.perfusion_status = clamp(
        state.cardiac_function * 0.8 + 0.2 + volume_effect + state.perfusion_acute_offset,
        0.0, 1.0
    )
    
    # === Renal function depends on perfusion (pre-renal) ===
    # Poor perfusion → pre-renal injury, a function of the CURRENT deficit
    # (Issue #3355): it deepens at once and resolves over days once perfusion
    # recovers (state.prerenal_loss holds the part already taken), so a
    # constant deficit takes nothing more at the next call. Intrinsic injury
    # recovers at the course archetype's rate.
    deficit_loss = max(0.0, 0.5 - state.perfusion_status) * 0.3
    held = state.prerenal_loss
    new_loss = deficit_loss if deficit_loss >= held else held - (held - deficit_loss) * 0.4
    state.renal_function = clamp(state.renal_function + held - new_loss, 0.0, 1.0)
    state.prerenal_loss = new_loss
    
    # === pH depends on renal function and perfusion ===
    # Poor renal function → metabolic acidosis (can't excrete acid)
    # Poor perfusion → lactic acidosis
    renal_acid = 0.0
    if state.renal_function < 0.3:
        renal_acid = -(0.3 - state.renal_function) * 0.5
    
    # Issue #4540: the lactic term reads the deficit the lactate reads
    # (lactate_perfusion_deficit: the drop below the patient's own baseline as a
    # fraction of it).
    # Renal acid retention accumulates (a rate law, once per daily update);
    # the lactic term is a level like the lactate: a floor that tracks it.
    if renal_acid:
        state.ph_status = clamp(state.ph_status + renal_acid * 0.1, -1.0, 1.0)
    lactic_perfusion = 1.0 - lactate_perfusion_deficit(state)
    if lactic_perfusion < 0.4:
        lactic_acid = -(0.4 - lactic_perfusion) * 0.6
        state.ph_status = clamp(min(state.ph_status, lactic_acid * 0.1), -1.0, 1.0)
    
    # === Coagulation worsens with severe inflammation (DIC pathway) ===
    if state.inflammation_level > 0.7:
        dic_drive = (state.inflammation_level - 0.7) * 0.15
        state.coagulation_status = clamp(state.coagulation_status + dic_drive, 0.0, 1.0)
    
    # === Hepatic function affects coagulation ===
    if state.hepatic_function < 0.4:
        state.coagulation_status = clamp(
            state.coagulation_status + (0.4 - state.hepatic_function) * 0.1,
            0.0, 1.0
        )
    
    # === Severe inflammation causes anemia (anemia of chronic disease) ===
    # This is a slow effect — only matters over days
    if state.inflammation_level > 0.5:
        state.anemia_level = clamp(
            state.anemia_level + (state.inflammation_level - 0.5) * 0.005,  # very gradual
            0.0, 1.0
        )

    # === Dehydration concentrates sodium (hypernatremia), Issue #4545 ===
    # A level that follows the CURRENT free-water deficit, held apart in
    # state.dehydration_sodium_shift like the pre-renal loss: at a constant
    # deficit a call changes nothing; rehydration takes the shift back.
    shift = (abs(state.volume_status) - 0.35) * 1.2 if state.volume_status < -0.35 else 0.0
    state.sodium_status = clamp(state.sodium_status - state.dehydration_sodium_shift + shift, -1.0, 1.0)
    state.dehydration_sodium_shift = shift   # the part actually taken when the range caps it
```

The dehydration-to-sodium coupling (Issue #4545) used to add its shift to `sodium_status` at every coupling call, so sodium kept rising at an unchanged volume deficit (Na 151-156 mmol/L in Japanese dehydration stays). It is now a level, as the coagulation coupling (Issue #2237) and the lactic term of the pH coupling (Issue #4540) are: `HYPERNATREMIA_SODIUM_SCALE` (1.2) times the deficit below `HYPERNATREMIA_THRESHOLD` (-0.35), on top of the onset or chronic sodium, removed as the volume recovers. Both constants are unchanged modelling choices without a source.

### Coupling dependency graph

```
cardiac_function ──→ perfusion_status ──→ renal_function ──→ ph_status
                           ↑                                      ↑
                     volume_status                         (lactic acid from perfusion)
                                                                  
inflammation_level ──→ coagulation_status ←── hepatic_function
                  └──→ anemia_level (slow)
```

---

### State → Lab Value Derivation (Layer 2 mapping)

The observation module calls `derive_lab_values(state, patient)` to get observable lab results from hidden state. Here are the key mappings:

```python
def derive_lab_values(state: PhysiologicalState, patient: PatientProfile,
                      timestamp: datetime) -> dict[str, float]:
    labs = {}
    
    # === INFLAMMATION ===
    infl = state.inflammation_level
    
    # CRP: exponential relationship with inflammation
    # Normal: 0–0.3 mg/dL. Peak in severe sepsis: 30+ mg/dL
    labs["CRP"] = 0.1 * math.exp(infl * 5.8)  # 0→0.1, 0.5→9, 0.8→50, 1.0→180
    
    # WBC: 4,000–10,000 normal. Rises with inflammation, but can drop in severe sepsis
    if infl < 0.8:
        labs["WBC"] = 7000 + infl * 12000  # up to ~16,600
    else:
        # Severe sepsis: may see leukopenia
        labs["WBC"] = 7000 + 0.8 * 12000 - (infl - 0.8) * 30000  # drops
        labs["WBC"] = max(1500, labs["WBC"])
    
    # Procalcitonin: highly specific for bacterial infection
    # Normal: < 0.05 ng/mL. Bacterial sepsis: 2–100+
    labs["PCT"] = 0.03 * math.exp(infl * 7)  # steeper curve than CRP
    
    # Albumin: drops with inflammation (negative acute phase reactant) and hepatic dysfunction
    labs["Albumin"] = 4.2 - infl * 2.0 - (1 - state.hepatic_function) * 1.5
    labs["Albumin"] = max(1.0, labs["Albumin"])
    
    # === RENAL ===
    renal = state.renal_function
    
    # Creatinine: inversely related to renal function
    # Normal: 0.6–1.1 (M), 0.4–0.8 (F). Renal failure: 5–15+
    base_cr = 0.9 if patient.sex == "M" else 0.7
    if renal > 0.5:
        labs["Creatinine"] = base_cr / renal  # 1.0→0.9, 0.5→1.8
    else:
        labs["Creatinine"] = base_cr / 0.5 + (0.5 - renal) * 15  # accelerates in failure
    
    # BUN: rises with renal dysfunction, also with dehydration
    labs["BUN"] = 15 / max(renal, 0.1)  # 1.0→15, 0.5→30, 0.2→75
    if state.volume_status < -0.3:  # dehydration elevates BUN disproportionately
        labs["BUN"] *= 1.0 + abs(state.volume_status) * 0.5
    
    # eGFR: the country's equation on the creatinine (Issue #3019,
    # physiology/egfr.py; applied in observation/true_labs.patient_true_labs
    # and to the reported creatinine by relate_egfr_to_creatinine)
    labs["eGFR"] = estimated_gfr(labs["Creatinine"], age, sex, height_cm, country)
    
    # Potassium: rises with renal failure, acidosis; potassium_status * 2.5 (Issue #4783)
    labs["K"] = 4.0 + (1 - renal) * 3.0 + max(0, -state.ph_status) * 1.0
    labs["K"] = clamp(labs["K"], 2.5, 8.0)
    
    # === CARDIAC ===
    cardiac = state.cardiac_function
    
    # BNP: ventricular wall stress = volume/pressure load ON a stressed ventricle.
    # The volume term is gated by cardiac dysfunction, so HF (low cardiac x high volume)
    # rises sharply while uncomplicated MI (low cardiac, normal volume) stays moderate.
    labs["BNP"] = 30 * math.exp((1 - cardiac) * 2.0 + max(0, volume) * (1 - cardiac) * 5.0)
    # HF exacerbation (cardiac~0.27, volume~0.56) -> ~1000; MI (cardiac~0.19) -> ~150; normal -> ~37
    
    # === HEPATIC ===
    hepatic = state.hepatic_function
    
    # AST/ALT: rise with hepatic damage
    labs["AST"] = 25 + (1 - hepatic) * 500  # normal ~25, liver failure ~500
    labs["ALT"] = 20 + (1 - hepatic) * 400
    labs["T_Bil"] = 0.8 + (1 - hepatic) * 15  # normal ~0.8, failure ~15
    
    # PT-INR: affected by both hepatic and coagulation
    labs["PT_INR"] = 1.0 + (1 - hepatic) * 2.0 + state.coagulation_status * 1.5
    
    # === ANEMIA ===
    anemia = state.anemia_level
    
    # Hemoglobin
    base_hb = 15.0 if patient.sex == "M" else 13.0
    labs["Hb"] = base_hb * (1 - anemia * 0.7)  # 0→15, 0.5→9.75, 1.0→4.5
    labs["Hct"] = labs["Hb"] * 3  # approximate
    
    # === PERFUSION ===
    perfusion = state.perfusion_status
    
    # Lactate: rises with poor perfusion
    # Issue #3962: lactate follows the ACUTE perfusion deficit — the drop of
    # perfusion below the patient's chronic baseline (state.perfusion_baseline, set
    # by initialize_state) as a fraction of that baseline. A stable chronic patient
    # keeps ~1.0; zero perfusion still gives ~13 whatever the baseline.
    base = state.perfusion_baseline
    deficit = max(0.0, base - perfusion) / base if base > 0 else 0.0
    labs["Lactate"] = 1.0 + min(deficit, 1.0) * 12  # normal ~1.0, shock ~13
    
    # === pH / BLOOD GAS ===
    ph = state.ph_status
    
    labs["pH"] = 7.40 + ph * 0.20  # -1→7.20, 0→7.40, +1→7.60
    labs["HCO3"] = 24 + ph * 12    # -1→12, 0→24, +1→36
    
    # === GLUCOSE (from patient conditions, not a state variable) ===
    if patient.has_condition("diabetes"):
        dm_control = patient.get_condition("diabetes").controlled
        if dm_control:
            labs["Glucose"] = Normal(130, 30).sample()  # controlled but not perfect
        else:
            labs["Glucose"] = Normal(200, 60).sample()
    else:
        labs["Glucose"] = Normal(95, 10).sample()
    # Stress hyperglycemia from inflammation
    labs["Glucose"] += state.inflammation_level * 50
    
    # === Apply temporal modifiers ===
    labs = apply_circadian_variation(labs, timestamp)
    
    return labs
```

### State → Vital Signs Derivation

```python
def derive_vital_signs(state: PhysiologicalState, patient: PatientProfile,
                        baseline: BaselineVitals, timestamp: datetime) -> VitalSignRecord:
    
    infl = state.inflammation_level
    perf = state.perfusion_status
    vol = state.volume_status
    
    # Temperature: driven by inflammation + circadian rhythm
    circadian = 0.3 * math.sin((timestamp.hour - 4) * math.pi / 12)  # peak at 16:00, nadir at 04:00
    # Issue #3818: below 0.5 the lift grows with infl**2 (fever settles
    # before CRP); at or above 0.5 it is linear, so presenting fevers stay.
    lift = infl if infl >= 0.5 else infl * infl / 0.5
    temperature = baseline.temperature + lift * 3.0 + circadian
    temperature = clamp(temperature, 35.0, 42.0)
    
    # Heart rate: rises with fever, low perfusion, pain, anemia
    temp_effect = max(0, (temperature - 37.0)) * 10  # +10 bpm per °C above 37
    perfusion_effect = max(0, (1.0 - perf)) * 40     # compensatory tachycardia
    anemia_effect = state.anemia_level * 15           # compensatory
    hr = baseline.heart_rate + temp_effect + perfusion_effect + anemia_effect
    hr = int(clamp(hr, 40, 180))
    
    # Blood pressure: drops with poor perfusion and dehydration, rises with overload
    sbp = baseline.systolic_bp
    sbp += vol * 15               # fluid overload raises, dehydration lowers
    sbp -= (1 - perf) * 40        # shock drops BP
    sbp = int(clamp(sbp, 60, 220))
    
    dbp = baseline.diastolic_bp
    dbp += vol * 8
    dbp -= (1 - perf) * 20
    dbp = int(clamp(dbp, 30, 130))
    
    # Respiratory rate: rises with acidosis, inflammation, fluid overload
    rr = baseline.respiratory_rate
    rr += max(0, -state.ph_status) * 10    # acidosis → compensatory hyperventilation
    rr += infl * 4                          # inflammation/fever
    if vol > 0.5:
        rr += (vol - 0.5) * 8              # pulmonary edema
    rr = int(clamp(rr, 8, 45))
    
    # SpO2: drops with lung pathology (inflammation in pneumonia), fluid overload, anemia
    spo2 = baseline.spo2
    # Pneumonia-specific: inflammation directly affects gas exchange
    if infl > 0.3:
        spo2 -= (infl - 0.3) * 10          # moderate pneumonia: SpO2 93-95
    if vol > 0.3:
        spo2 -= (vol - 0.3) * 5            # pulmonary edema
    spo2 = clamp(spo2, 60, 100)
    
    return VitalSignRecord(
        temperature_celsius=round(temperature, 1),
        heart_rate=hr,
        systolic_bp=sbp,
        diastolic_bp=dbp,
        respiratory_rate=rr,
        spo2=round(spo2, 1),
    )
```

### Circadian variation overlay

```python
def apply_circadian_variation(labs: dict, timestamp: datetime) -> dict:
    hour = timestamp.hour
    
    # Cortisol: peak 06–08, nadir midnight
    if "Cortisol" in labs:
        cortisol_factor = 1.0 + 0.5 * math.cos((hour - 7) * math.pi / 12)
        labs["Cortisol"] *= cortisol_factor
    
    # WBC: lower morning, higher afternoon (~15% variation)
    labs["WBC"] *= (1.0 + 0.07 * math.sin((hour - 6) * math.pi / 12))
    
    # Iron: higher morning
    if "Iron" in labs:
        labs["Iron"] *= (1.0 + 0.15 * math.cos((hour - 8) * math.pi / 12))
    
    return labs
```

---

### Treatment intervention immediate effects

Some treatments have immediate effects on state variables that don't wait for the daily clinical_course cycle:

```python
def apply_intervention(state: PhysiologicalState, intervention: InterventionEffect):
    """Called by encounter/treatment when an intervention has an immediate physiological effect."""
    
    match intervention.type:
        case "iv_fluid_bolus":
            # 500mL NS bolus: immediate volume effect
            state.volume_status += 0.15
            # If dehydrated, also improves perfusion
            if state.volume_status < 0:
                state.perfusion_status = clamp(state.perfusion_status + 0.05, 0, 1)
        
        case "blood_transfusion":
            # 1 unit RBC: Hb rises ~1 g/dL → anemia_level decreases
            state.anemia_level = clamp(state.anemia_level - 0.07, 0, 1)
        
        case "vasopressor_start":
            # Norepinephrine: immediate perfusion improvement
            state.perfusion_status = clamp(state.perfusion_status + 0.15, 0, 1)
        
        case "diuretic_dose":
            # Furosemide: volume reduction over 2-4 hours
            state.volume_status -= 0.10  # immediate effect; further reduction over time
        
        case "oxygen_therapy":
            # SpO2 improvement is handled in vital sign derivation (not state variable)
            pass
        
        case "antibiotic_start":
            # No immediate state change — effect comes through clinical_course over 24-72h
            pass
        
        case "intubation":
            # Mechanical ventilation: immediate gas exchange support
            # Handled in vital sign derivation (SpO2 improvement)
            state.ph_status = clamp(state.ph_status + 0.05, -1, 1)  # improved ventilation
    
    # Always reapply coupling after intervention
    apply_coupling_rules(state)
```

---

### Temporal lag model for lab markers

> **Implementation status (Issue #4546).** Shipped: `state_at(pre, post,
> fraction)` (every numeric variable linear between the states before and
> after a step), `state_during_stay(day_states, admission_time, when)`
> (hospital day 0 runs from the admission to midnight, every later day from
> midnight to midnight; `day_states[k]` is the state at the start of day `k`),
> and `lab_state_lag(lab_name)` — CRP only, 24 hours
> (`CRP_STATE_LAG_HOURS`; serum CRP rises above 5 mg/L by about 6 hours,
> peaks around 48 hours, half-life about 19 hours: Pepys and Hirschfield, J
> Clin Invest 2003;111:1805-12). The daily loop derives a day's labs from the
> state at the draw time (the admission on day 0, the morning draw after it)
> and each vital-sign reading from the state at its time. The per-marker
> rise / fall lags below are design only.

Different lab markers respond to physiological changes at different speeds:

```python
LAB_TEMPORAL_LAGS = {
    # marker: (rise_lag_hours, fall_lag_hours)
    "WBC":       (6, 24),       # rises in 6-12h, normalizes over days
    "CRP":       (24, 72),      # rises in 24-48h, slow to normalize
    "PCT":       (3, 24),       # fastest inflammatory marker
    "ESR":       (48, 168),     # slowest to rise, slowest to normalize
    "Albumin":   (72, 168),     # drops slowly, recovers very slowly
    "Creatinine": (12, 48),     # reflects GFR with ~12h delay
    "BNP":       (4, 48),       # relatively rapid response
    "Lactate":   (1, 4),        # nearly real-time perfusion marker
    "Troponin":  (3, 72),       # rises 3-6h after myocardial injury, peaks at 12-24h
}
```

The observation module uses these lags when generating lab values. For example, if `inflammation_level` dropped at 08:00, the CRP value at 10:00 still reflects the higher inflammation from 24 hours ago, not the current lower state.

```python
def get_effective_state_for_lab(lab_name: str, current_time: datetime,
                                 state_history: list[PhysiologicalState]) -> float:
    """Look back in state history by the lag amount to find the effective state for this lab."""
    lag_hours = LAB_TEMPORAL_LAGS.get(lab_name, (0, 0))
    # Use rise_lag if state is worsening, fall_lag if improving
    # (simplified: use average lag)
    avg_lag = (lag_hours[0] + lag_hours[1]) / 2
    target_time = current_time - timedelta(hours=avg_lag)
    
    # Find closest state snapshot to target_time
    return interpolate_state_at_time(state_history, target_time)
```

---

### Open Questions resolved / remaining

- [x] ~~Time step granularity (global open #2)~~: **Resolved** — variable per encounter type
- [x] ~~Inter-variable coupling rules~~: **Resolved** — see coupling rules above
- [x] ~~Multiple chronic conditions on same variable~~: **Resolved** — multiplicative then clamp
- [ ] State variable granularity (global open #1): current organ-level design works for Phase 1 diseases. May need subdivision for Phase 2 (e.g., separate systolic/diastolic cardiac function for AMI)
- [ ] ICU-specific rapid interventions: 15-min steps + `apply_intervention()` for immediate effects should be adequate. Validate with ICU physician.
- [ ] Full quantitative validation of state→lab mapping coefficients against clinical reference ranges
- [ ] Pregnancy-specific lab reference ranges in observation module (not in physiology, but flagged here)

## Design Notes
- Baseline state is computed once at encounter start by combining patient constitution with chronic condition impact
- The disease event then _adds_ its effect on top of this baseline (e.g., pneumonia raises inflammation_level from the patient's starting point)
- Time resolution is a property of the encounter, not the physiology module itself
- The temporal lag model is critical for realism: CRP peaking 48h after infection onset, not immediately, is one of the strongest realism signals
- Lab derivation functions use exponential curves for most markers because the relationship between organ function and lab values is typically nonlinear (small dysfunction = small lab change; severe dysfunction = dramatic lab change)

### Cross-module impact
- **observation**: Calls `derive_lab_values()` and `derive_vital_signs()`. Must also apply Layer 3 noise (measurement error, missingness) on top of derived values. Must use `get_effective_state_for_lab()` for temporal lag.
- **nursing**: Calls `derive_vital_signs()` for vital sign measurement events. The temporal pattern of vitals (fever curve, HR trend) comes directly from the state trajectory.
- **clinical_course**: Drives state changes via `StateChangeDirective`. The archetype trajectory (from disease module) produces daily deltas that feed into `update()`.
- **treatment**: Calls `apply_intervention()` for immediate effects (fluid bolus, transfusion, vasopressor). Longer-term treatment effects (antibiotics) go through clinical_course.
- **validator**: Uses state history to verify that generated lab values are consistent with the state trajectory. If observation module produces a CRP of 5 but inflammation_level is 0.8, that's a bug.

### Pediatric physiological model

Children are NOT small adults. Lab values, vital signs, and physiological responses differ fundamentally by age.

#### Age-dependent baseline vitals

| Age | HR (bpm) | RR (/min) | SBP (mmHg) | Temp (C) |
|---|---|---|---|---|
| Neonate (0-28d) | 120-160 | 30-60 | 60-80 | 36.5-37.5 |
| Infant (1-12m) | 100-150 | 25-40 | 70-90 | 36.5-37.5 |
| Toddler (1-3y) | 90-130 | 20-30 | 80-100 | 36.5-37.5 |
| Preschool (4-5y) | 80-120 | 18-25 | 85-105 | 36.5-37.5 |
| School age (6-12y) | 70-110 | 16-22 | 90-115 | 36.5-37.5 |
| Adolescent (13-17y) | 60-100 | 14-20 | 100-130 | 36.5-37.5 |

#### Age-dependent lab reference ranges

| Lab | Neonate | Infant | Child (1-12y) | Adolescent |
|---|---|---|---|---|
| WBC (/uL) | 9,000-30,000 | 6,000-17,000 | 5,000-14,000 | 4,500-13,000 |
| Hb (g/dL) | 14-24 (drops to 10 at 2m) | 10-14 | 11.5-14.5 | 12-16 |
| Creatinine (mg/dL) | 0.2-0.5 | 0.2-0.4 | 0.3-0.7 | 0.5-1.0 |
| ALP (U/L) | 100-400 | 100-400 | 100-350 | 50-400 (growth spurt) |
| Glucose (mg/dL) | 40-100 | 60-100 | 70-100 | 70-100 |

The `derive_lab_values()` and `derive_vital_signs()` functions check `patient.age` and apply pediatric ranges when age < 18.

```python
def get_baseline_vitals_pediatric(age_years: int, sex: str) -> BaselineVitals:
    if age_years < 1:
        return BaselineVitals(temperature=37.0, heart_rate=130, systolic_bp=75,
                               diastolic_bp=45, respiratory_rate=35, spo2=97)
    elif age_years < 4:
        return BaselineVitals(temperature=37.0, heart_rate=110, systolic_bp=90,
                               diastolic_bp=55, respiratory_rate=25, spo2=97)
    elif age_years < 12:
        return BaselineVitals(temperature=36.8, heart_rate=90, systolic_bp=100,
                               diastolic_bp=65, respiratory_rate=20, spo2=98)
    else:  # adolescent
        return BaselineVitals(temperature=36.6, heart_rate=80, systolic_bp=110,
                               diastolic_bp=70, respiratory_rate=16, spo2=98)

def derive_lab_values_pediatric_adjustment(labs: dict, age_years: int) -> dict:
    """Adjust adult-derived lab values for pediatric normal ranges."""
    if age_years >= 18:
        return labs  # no adjustment for adults
    
    # Creatinine: much lower in children (less muscle mass)
    if age_years < 1:
        labs["Creatinine"] *= 0.3
    elif age_years < 6:
        labs["Creatinine"] *= 0.5
    elif age_years < 12:
        labs["Creatinine"] *= 0.7
    
    # WBC: higher normal in young children
    if age_years < 1:
        labs["WBC"] *= 1.5  # higher baseline
    elif age_years < 5:
        labs["WBC"] *= 1.3
    
    # Hb: varies significantly (physiological nadir at 2 months)
    if age_years < 1:
        labs["Hb"] = max(10.0, labs["Hb"] * 0.8)  # lower baseline
    
    return labs
```

#### Pediatric drug dosing
- All medications use mg/kg (or mg/m2 for some chemotherapy)
- Max dose capped at adult dose
- Many adult drugs are contraindicated (fluoroquinolones, tetracyclines in < 8y)
- Formulation matters: liquid for children who cannot swallow tablets

#### Pediatric disease mix

The diseases that bring children to the hospital are fundamentally different:

| Disease | Age group | Incidence pattern |
|---|---|---|
| Acute upper respiratory infection | All pediatric | Extremely common, usually outpatient |
| Acute gastroenteritis | 0-5y | Common, admission if dehydrated |
| Bronchiolitis (RSV) | 0-2y | Winter seasonal, admission ~3% of cases |
| Asthma exacerbation | 3-15y | Common, admission if severe |
| Febrile seizure | 6m-5y | ~3% of children experience at least once |
| Kawasaki disease | 6m-5y | JP: 300/100k < 5y (highest in world); US: 25/100k |
| Acute otitis media | 1-5y | Very common, usually outpatient |
| Croup | 6m-3y | Fall/winter, usually outpatient |
| Appendicitis | 5-15y | Surgical |
| Fractures | All (peak 10-14y) | Sports/play injuries |

These would require pediatric disease protocol YAMLs; none exist yet (disease YAMLs are flat files in `disease/reference_data/`, with no sub-directories).

#### Pediatric encounter differences
- Parent/guardian always present (consent, history, decision-making)
- Pediatric wards (not mixed with adults)
- Child life specialist involvement
- Pain assessment: FLACC scale (pre-verbal) vs. NRS (older children)
- JP: 乳幼児医療費助成 (child medical expense subsidy) → near-zero copay
