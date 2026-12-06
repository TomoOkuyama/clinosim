# disease — Disease Definitions & Event Scheduling

> **Status: design document.** Parts of this file are the original design
> and describe more than the code implements. The implemented API, files
> and consumers are in [`README.md`](README.md). The schema of a disease
> YAML is the `DiseaseProtocol` Pydantic model in `protocol.py`
> (`extra="forbid"`). Symbols named only here — `DiseaseEvent`,
> `ChronicManagementProtocol`, `SeasonalConditionProfile`,
> `ComplicationCascade`, `get_monthly_incidence` — do not exist.

## Purpose
Manage per-disease definitions as structured YAML data: incidence model, severity distribution, clinical course archetypes, lab/treatment protocols, complication rules, and discharge criteria. Provides protocol definitions consumed by encounter, diagnosis, treatment, order, observation, and clinical_course modules.

## Inputs
- `PatientProfile`: Patient attributes (age, comorbidities, risk factors, physiological profile)
- `HealthcareSystemConfig`: Country-specific parameters (lab frequency multiplier, target LOS, etc.)
- `LifeEvent`: The triggering event from the population module

## Outputs
- `DiseaseEvent`: Onset event with disease type, severity, archetype, presenting symptoms
- `DiseaseProtocol`: Complete protocol definition for the encounter duration
- `ChronicManagementProtocol`: Outpatient management protocol for chronic conditions (visit interval, routine labs, medication renewal rules)
- `SeasonalConditionProfile`: Seasonal symptom patterns for allergic/chronic conditions
- `ComplicationCascade`: Secondary event rules applicable during hospitalization

## Dependencies
- `patient` (risk factors adjust severity, archetype selection)
- `healthcare_system` (country-specific protocol parameters)
- `population` (incidence rates used by life event engine)

---

## Internal Design

### Folder structure

```
modules/disease/
├── SPEC.md
├── README.md / README.ja.md
├── __init__.py                          ← empty
├── protocol.py                          ← DiseaseProtocol Pydantic model (extra="forbid") + loaders + import-time validators
├── severity.py                          ← severity categories / score ranges / sampler / modifier vocabulary
├── acuity.py                            ← acuity-tier canonical disease sets
├── localization.py                      ← country → YAML key, chief complaint, department, target LOS
└── reference_data/
    └── <disease_id>.yaml                ← 36 flat files, one per disease (e.g. bacterial_pneumonia.yaml,
                                            heart_failure_exacerbation.yaml, hip_fracture.yaml)
```

There is no separate schema YAML: the schema is the `DiseaseProtocol`
Pydantic model in `protocol.py`. There are no `pregnancy_complications/`,
`neonatal/` or `complications/` sub-directories; the pregnancy and neonatal
protocol tables below are design targets that are not implemented as
disease YAMLs (perinatal delivery / newborn / abortion encounters are driven
by `clinosim/locale/shared/perinatal.yaml` instead).

### YAML Protocol Schema

The source of truth for a disease YAML is the `DiseaseProtocol` Pydantic
model in `protocol.py` (`extra="forbid"`: an unknown top-level key fails
the load). The loader drops the `metadata:` header block before
validation. Required keys are `disease_id`, `icd_codes` and `severity`;
every other block is optional.

A disease YAML holds no incidence: the population module reads the incidence,
the seasonal curve and the risk multipliers of a disease from
`locale/<cc>/demographics.yaml` (`disease_incidence`, `seasonal_modifiers`,
`disease_risk_multipliers`) only. The `incidence` block the disease YAMLs once
carried was never read and had drifted from the locale values; it was deleted in
Issue #4483, which moved its entries with no locale counterpart
(`vaccine_protection`, `time_of_day_pattern`, a probabilistic `prerequisite`)
under `planned.incidence`.

Below is a trimmed copy of
`reference_data/bacterial_pneumonia.yaml` (`…` marks removed entries):

Authored data for behavior that is intended but not yet modelled goes under a
top-level `planned:` block, at the path it will have once modelled (for example
`planned: {order_protocols: {trigger_orders: [...]}}`; Issue #4482, configuration
spec §2). The model accepts any content there (`DiseaseProtocol.planned`, left out
of `model_dump()`), no generator code reads it (guard:
`tests/unit/docs/test_configuration_spec_guards.py::test_no_generator_reads_the_planned_block`),
and `clinosim.datafiles.planned_keys` / `planned_keys_report` list the dotted paths
of its leaves per file. An unknown key outside `planned:` still fails the load.

```yaml
metadata: {kind: protocol, name: bacterial_pneumonia, source: clinosim}

disease_id: bacterial_pneumonia
chief_complaint: {en: "Fever, cough, dyspnea", ja: "発熱・咳嗽・呼吸困難"}
department: pulmonology
encounter_type: medical          # "medical" | "surgical" | "trauma"
requires_surgery: false
readmission_eligible: true

icd_codes:
  primary: "J18.9"
  variants:
    - {code: "J13", name: "Pneumonia due to Streptococcus pneumoniae", probability: 0.25}
    - …

severity:
  distribution: {mild: 0.30, moderate: 0.55, severe: 0.15}
  modifiers:                       # condition names must be in KNOWN_MODIFIER_CONDITIONS
    - {condition: "age_over_75", mild_multiplier: 0.6, severe_multiplier: 1.8}
    - …

initial_state_impact:              # state deltas at onset, per severity (canonical state vars only)
  moderate:
    oxygenation_impairment: 0.16
    inflammation_level: 0.50
    volume_status: -0.20
    …

order_protocols:
  admission_orders:
    labs:       [{test: CRP, urgency: stat}, …]
    imaging:    [{test: Chest_Xray_PA_Lateral, urgency: stat}]
    supportive: [{type: IV_fluid, drug_id: normal_saline, detail: "NS 80-125 mL/h"}, …]
                # one supportive `detail` is one concrete instruction. Write no
                # "A or B" alternative: the order engine keeps only A, and only
                # for "<drug A> or <drug B> <dose>" (B one name + the dose) does
                # the dose carry over to A (Issue #3427); pick one measure instead.
  daily_monitoring:                # only the labs are read (order engine); the other rules are under planned:
    labs:   [{test: CRP, frequency: daily}, …]

likelihood_ratios:                 # some YAMLs nest this under `diagnostic:` instead
  chest_xray_consolidation:
    bacterial_pneumonia: {positive_LR: 8.0, negative_LR: 0.3}
    …

expected_lab_distributions:        # the key admission lab names: the progress note's lab course follows them
  admission: [CRP, WBC, PCT, Albumin, Creatinine, BUN, Glucose, Lactate]

drugs:                             # blocks per role, then per locale
  first_line:
    japan:
      - drug_id: ampicillin_sulbactam
        dose: "3g IV q6h"
        route: IV
        renal_adjustment: {eGFR_30_60: "1.5g IV q6h", eGFR_below_30: "1.5g IV q12h"}
        pregnancy_safe: true
    us: […]
  alternative_penicillin_allergy: {_indication_tag: antimicrobial_penicillin_class, japan: […], us: […]}
  escalation: {…}
  discharge_oral: {…}

target_los:
  japan: {mild: {mean: …}, moderate: {mean: 14, sd: 4, min: 8, max: 25}, severe: {…}}
  us:    {mild: {…}, moderate: {mean: 5, sd: 2, min: 3, max: 8}, severe: {…}}

imaging_orders:                    # ImagingOrderSpec
  - {modality: CR, body_site: chest, views: [PA], urgency: routine, clinical_indication: "…", day: 0}

outcome_benchmarks:                # read: in-hospital mortality (daily loop), 30-day readmission (discharge gate)
  japan: {in_hospital_mortality: 0.07, thirty_day_readmission: 0.17}
  us: {in_hospital_mortality: 0.05, thirty_day_readmission: 0.18}

course_archetypes:                 # archetype → probability + per-day state deltas
  smooth_recovery:
    probability: 0.61
    description: "Steady improvement from Day 1-2 after treatment initiation"
    trajectory:                    # state var → {day: delta}
      inflammation_level: {0: 0.05, 1: -0.02, 2: -0.08, 3: -0.08, 5: -0.06, 7: -0.06, 10: -0.04, 14: -0.02}
      …
    order_modifications: {}
    treatment_modifications: {}
    # optional `daily_trajectory` (per-day authored SOAP text) is supported by the resolver but currently
    # unused: a generic string there overrides the composed S/A/P in Japanese progress notes (Issue #3400,
    # guarded by tests/unit/modules/disease/test_narrative_yaml.py)
  dip_then_recovery:
    …
    order_modifications:           # day_N → add_labs / add_imaging (placed that day, daily loop)
      day_2:
        add_labs: ["Lactate", "Blood_culture_repeat_x2", "ABG"]
        add_imaging: ["Chest_Xray_portable"]
    treatment_modifications:       # day_N → start / stop (+ stop_action) / complication_treatment
      day_1: {}                    # a day whose keys are all planned stays (see below)
      day_2:
        start:                     # keyed by `all` (every country) and/or a country slot (`japan`, `us`);
          all: [{drug_id: norepinephrine, dose: "0.05-0.1 ug/kg/min"}]   # `all` entries come first (Issue #3325)
                                   # any other start key fails protocol validation
        # a vasopressor listed in `start` (or in an escalation block) is not started on its day: it starts when the
        # recorded MAP is low despite fluids (simulator/vasopressor_initiation.py, Issue #3332); a second one only on
        # persisting hypotension while a vasopressor runs
      # day_N may instead name the treatment of a complication the course models (Issue #4302):
      #   complication_treatment: {complication: pulmonary_embolism, actions: [start_anticoagulation]}
      # run by the complication handlers (regimen, oral switch, discharge item as for the complication);
      # every action is a `treatment_actions` key of clinical_course complication_actions.yaml
  # also: plateau_then_recovery, treatment_resistant, gradual_deterioration, sudden_deterioration

archetype_modifiers:
  - {condition: "immune_reactivity < 0.3", effect: {treatment_resistant: …, smooth_recovery: …}}

complications:
  - name: parapneumonic_effusion
    probability_per_day: 0.008
    onset_day_range: [2, 7]
    risk_factors: [{condition: severity_severe, multiplier: 3.0}, …]
    state_impact: {volume_status: 0.05, inflammation_level: 0.03}
    actions: [order_chest_xray, consider_thoracentesis]
    sustained_state:               # optional: effect held while its driver lasts (Issue #3827)
      coagulation_status: {level: 0.85, driver: inflammation_level, release_below: 0.30, full_days: 3}
    monitoring_labs: [DIC_panel]   # optional: labs drawn with the morning labs while the complication is active (Issue #4175)
  - name: empyema                  # a child fires only while its parent is active
    parent_complication: parapneumonic_effusion
    probability_given_parent: 0.15
    …

narrative:                         # NarrativeSpec
  hpi_template:                    # HPI onset (Issue #3228)
    onset_type: subacute           # injury | acute | subacute | gradual | elective; selects the generic
                                   # onset sentence (narrative_phrases hpi.onset_by_type) when onset_pattern is empty
    onset_pattern: {mild: "…", moderate: "…", severe: "…"}   # optional authored onset per severity (JA)
    trigger_options: ["上気道感染後に発症"]   # sentence clauses; the first follows the onset. Never 急性発症 (use onset_type)
  physical_exam_findings: {smooth_recovery: {day_0: …, day_3: …}}
  discharge_instructions: {follow_up: {en: "…", ja: "…"}, …}

implied_chronic_codes: ["J44"]

planned:                           # intended, not modelled; no generator code reads it (Issue #4483)
  incidence:
    vaccine_protection:
      pneumococcal: {effectiveness: 0.45, duration_days: 1825}
      …
  expected_lab_distributions:      # calibration targets of the admission labs, and the discharge values
    admission:
      CRP: {unit: mg/L, median: 80, iqr: [30, 150], range: [5, 400]}
      …
    discharge: {…}
  expected_vital_distributions: {admission: {…}}
  drug_interactions:               # seed of a planned FHIR DetectedIssue resource
    - {drug_a: Levofloxacin, drug_b: Warfarin, severity: major, effect: "…", action: "…"}
  outcome_benchmarks:              # benchmark targets no code compares yet
    japan: {median_los: 14, los_iqr: [10, 18], icu_transfer_rate: 0.07, …}
    us: {…}
  order_protocols:                 # rules no code evaluates yet (Issue #4484)
    daily_monitoring:
      vitals: {stable: q4h, unstable: q1h}
      imaging: […]
    trigger_orders:
      spo2_below_90:
        condition: "SpO2 < 90% on supplemental O2"
        actions: [{type: lab, test: ABG}, …]
    discharge_criteria:            # free text per country
      japan: ["Afebrile (< 37.0C) for 48 hours", …]
      us: […]
  course_archetypes:
    treatment_resistant:
      triggers:                    # day, state condition or free text, action names
        - {day: 3, condition: "inflammation_level > 0.5", actions: [escalate_antibiotic, order_ct, …]}
    dip_then_recovery:             # day-step keys no code reads (Issue #4485)
      order_modifications:
        day_3: {add_consult: [infectious_disease]}
      treatment_modifications:
        day_1: {add_fluid: {detail: "Additional crystalloid 1000mL bolus"}}
        day_2: {action: icu_transfer}
  complications:                   # keyed by the complication name (Issues #4486, #4155)
    parapneumonic_effusion:
      detection: {test: chest_xray, finding: pleural_effusion}
      cascade: [empyema]
    empyema:
      onset_days_after_parent: [2, 5]
```

Some YAMLs also hold `presenting_symptoms` under `planned:`.

`order_protocols` holds what the order engine places: `admission_orders.labs`,
`imaging` and `supportive` (`order.engine.place_admission_orders`) and
`daily_monitoring.labs` (`order.engine.place_daily_lab_orders`). Nothing evaluates
the trigger orders, the free-text discharge criteria (the discharge decision uses the
country's `care_practice` criteria and the named criteria of
`clinical_course/discharge_criteria.py`), the other monitoring and admission items
(vitals frequency, daily imaging, assessments, fluid balance, procedures, consults,
pulmonary function tests) or the `triggers` of a course archetype; they are kept
under `planned.order_protocols` and `planned.course_archetypes.<name>.triggers`
(Issue #4484). Implementing them is a new clinical rule set, per disease and with
sources.

A course archetype's day steps hold what the daily loop acts on:
`order_modifications.day_N.add_labs` / `add_imaging`
(`simulator.daily_loop._add_archetype_workup`) and
`treatment_modifications.day_N.start`, `stop`, `stop_action` and
`complication_treatment` (`_start_archetype_treatments`,
`_stop_archetype_medications`). The other day-step keys (consults, procedures,
actions such as `icu_transfer`, notes, fluids, transfusions, adjustments,
evaluations) are not evaluated; they are kept under
`planned.course_archetypes.<name>.<section>.day_N` (Issue #4485). The day keys
are read even when their block is empty: the last `treatment_modifications` day
sets a length-of-stay floor for the `plateau`, `treatment_resistant`,
`gradual_deterioration` and `sudden_deterioration` archetypes (`simulator/inpatient.py`) and the day the treatment response starts
(`clinical_course.engine`), and an `order_modifications` day key decides the
±1-day jitter of the day steps (`simulator/daily_loop.py`). A day whose keys are
all planned therefore stays as `day_N: {}`; whether an empty day should keep
these effects is a separate, behavior-changing question.

A complication block has no `detection` key: the test that reveals a
complication and what it shows is clinical intent that no code models (nothing
orders the test when the complication starts), so it is kept under
`planned.complications.<name>.detection`, keyed by the complication's `name`
because `complications:` is a list (Issue #4486). A detection test the block
already draws as `monitoring_labs` is not repeated. Likewise `cascade` (the
follow-on complications a block can lead to), `onset_days_after_parent` and
`note` are read by no code and are kept under `planned.complications.<name>`
(Issue #4155): a child complication fires only while the complication named by
its own `parent_complication` is active (`clinical_course.engine.evaluate_complications`),
and its onset window is its `onset_day_range`. A planned `cascade` may name a
complication the protocol does not define (intent, not a live reference).
`ComplicationEntry` keeps `extra="forbid"`, so any of these keys written in a
live block fails at load.

`implied_chronic_codes` are chronic conditions a stay surfaces. A code carried by
only part of the disease's patients is listed in
`simulator/reference_data/implied_chronic_prevalence.yaml` (disease -> ICD base
code -> share, with its source); each patient is drawn once from a hash of
`(patient_id, disease_id, code)`, and a code not listed is carried by every
patient. Implied codes are added to the encounter's problem list and to the
person record, so the person's later encounters keep them (Issue #3263). After
the forward loop `simulator/chronic_reconcile.py` moves a chronic onset that
precedes an earlier encounter which did not list the condition to the day after
that encounter (capped at the first encounter that lists it), so no encounter
contradicts an onset.

Other optional `DiseaseProtocol` fields used by some YAMLs:
`diagnostic` (`differential`, `likelihood_ratios`,
`diagnosis_progression`, `confirmation_threshold`, `diagnostic_difficulty`),
`sequela_code`, `minimum_severity`,
`state_based_discharge`, `admission_route` (`emergency` | `elective`),
`procedure`, `medication_holds`, `causes_myocardial_injury`, `causes_vte`,
`acid_base_type`, `chronic_glycemic_control`, `ventricular_rate` (see below), `antithrombotic_plan` (see below), `acs_antithrombotic_plan`
(acute coronary syndrome: the in-stay antiplatelets of a patient on an oral
anticoagulant follow the drug_safety `triple_therapy_after_acs` plan). There are no `display_name`,
`category`, `reimbursement` (DPC / DRG) or `readmission` blocks;
readmission is driven by `readmission_eligible` and the simulator.

Each `medication_holds` entry is `{drugs: [...], reason: "...", applies_at_discharge: bool}`.
The hold gates the home medications of the stay; with `applies_at_discharge: true` it is
applied again when the discharge prescription is built (the default, omitted, is
admission only, e.g. the oral to IV diuretic change of acute heart failure). A discharge
hold is logged on `safety_skip_log` (`discharge-medication-hold`, stamped with the
discharge time) only for a drug that the final discharge prescription does not contain.
A discharge hold applies to every source of a discharge item, the patient's home
medications included (Issue #4221).
`discharge_holds.py` states this rule once (`discharge_hold_drug_keys`) and names the
home medications it kept off a discharge prescription (`held_home_medications`): the
simulator keeps them on the patient's record as held medications, with the restart
decided at a follow-up visit, and the discharge documents name them (Issue #4243).
An entry that applies at discharge may carry `resume: {after_days, indication}` (Issue
#4288; validated with the entry by `MedicationHoldSpec` / `HoldResumeSpec`): a held home
drug of that entry is restarted at the first outpatient visit at least `after_days` after
the first day of the stay, for a patient with a chronic condition of the `indication`
group (`resumption_due`). Only the hemorrhagic stroke anticoagulant entry has one (49
days, atrial fibrillation; 2022 AHA/ASA ICH guideline 9.1.3, recommendation 4).
Issue #4350: a rule may instead be `resume: {when: renal_recovered}` (restart at a visit
whose creatinine is below 1.5 times the patient's usual creatinine (Issue #4433; the
stay's lowest creatinine without a physiological profile), the KDIGO 2012 AKI
definition no longer met, unless the discharge's renal hold rule still withholds the
drug; a clinosim modelling choice, the guideline gives no restart criterion) or
`resume: {when: never}` (the drug stays stopped). The acute kidney injury entries carry
`renal_recovered` (metformin, ACE inhibitors, ARBs) and `never` (NSAIDs).

---

### Severity Determination Algorithm

Design pseudocode. Implemented by `severity.py::sample_severity` /
`sample_severity_category` (adds a `minimum_severity` clamp and the
fail-loud modifier vocabulary `KNOWN_MODIFIER_CONDITIONS`).

```python
def determine_severity(patient: PatientProfile, disease_protocol: dict) -> str:
    base_dist = disease_protocol["severity"]["distribution"]  # {mild: 0.30, moderate: 0.55, severe: 0.15}
    
    # Apply patient-specific modifiers
    adjusted = base_dist.copy()
    for modifier in disease_protocol["severity"]["modifiers"]:
        if evaluate_condition(modifier["condition"], patient):
            for key in ["mild_multiplier", "moderate_multiplier", "severe_multiplier"]:
                if key in modifier:
                    level = key.split("_")[0]
                    adjusted[level] *= modifier[key]
    
    # Normalize
    total = sum(adjusted.values())
    adjusted = {k: v / total for k, v in adjusted.items()}
    
    return weighted_choice(adjusted)
```

### Archetype Selection Algorithm

Design pseudocode. Implemented by
`clinosim/modules/clinical_course/engine.py::select_archetype`, which
also adjusts `mild` severity and reads its multipliers from named
constants rather than the literals shown here.

```python
def select_archetype(patient: PatientProfile, severity: str, disease_protocol: dict) -> str:
    base_probs = {a["name"]: a["probability"] for a in disease_protocol["course_archetypes"]}
    
    # Apply patient-specific modifiers
    for modifier in disease_protocol["archetype_modifiers"]:
        if evaluate_condition(modifier["condition"], patient):
            for archetype, delta in modifier["effect"].items():
                base_probs[archetype] = max(0, base_probs[archetype] + delta)
    
    # Severity adjustment: severe patients more likely to deteriorate
    if severity == "severe":
        base_probs["gradual_deterioration"] *= 2.0
        base_probs["sudden_deterioration"] *= 2.0
        base_probs["smooth_recovery"] *= 0.6
    
    # Normalize and select
    total = sum(base_probs.values())
    base_probs = {k: v / total for k, v in base_probs.items()}
    return weighted_choice(base_probs)
```

### State Trajectory Interpolation

Design pseudocode. Implemented by
`clinosim/modules/clinical_course/engine.py::_interpolate`.

The archetype defines state changes at specific day markers. Between markers, values are interpolated:

```python
def interpolate_state_trajectory(archetype_trajectory: dict, current_day: float, 
                                  patient_profile: PatientPhysiologicalProfile) -> dict:
    """
    Returns state variable deltas for the current day.
    Archetype provides daily deltas at key days; interpolate for in-between days.
    Patient profile modulates amplitude.
    """
    deltas = {}
    for variable, day_map in archetype_trajectory.items():
        # Find surrounding key days
        days = sorted(day_map.keys())
        before = max(d for d in days if d <= current_day)
        after = min((d for d in days if d > current_day), default=before)
        
        if before == after:
            delta = day_map[before]
        else:
            # Linear interpolation
            frac = (current_day - before) / (after - before)
            delta = day_map[before] * (1 - frac) + day_map[after] * frac
        
        # Patient modulation
        if variable == "inflammation_level":
            delta *= patient_profile.immune_reactivity  # high reactivity → bigger swings
        if "function" in variable:
            delta *= (1 / patient_profile.treatment_sensitivity)  # high sensitivity → faster recovery
        
        deltas[variable] = delta
    
    return deltas
```

### Incidence Rate Interface with Population Module

The locale demographics are the incidence source. The population module's
`generate_monthly_events` reads the incidence by age and sex, the seasonal
modifiers and the chronic-condition risk multipliers of each disease from
`locale/<cc>/demographics.yaml` (`disease_incidence`, `seasonal_modifiers`,
`disease_risk_multipliers`); the disease module provides no incidence and has no
`get_monthly_incidence` function. Vaccine protection against a disease is not
modelled; the authored effectiveness and duration per vaccine are kept under
`planned.incidence.vaccine_protection` of the disease YAML (Issue #4483).

---

### Cross-Module Impact Notes

### → encounter
The disease protocol's `order_protocols` define what the encounter module orders at each stage:
- `admission_orders` (`labs`, `imaging`, `supportive`) → placed when encounter enters ADMISSION state
- `daily_monitoring.labs` → the daily cycle's morning labs
- the trigger orders, discharge criteria, vitals frequency and other monitoring items are not evaluated; they are under `planned.order_protocols` (Issue #4484)

### → diagnosis
- `diagnostic.differential` → initial prior probabilities for Bayesian engine
- `diagnostic.likelihood_ratios` → LR table consumed by diagnosis module
- `diagnostic.diagnosis_progression` → how the diagnosis code evolves over time

### → clinical_course
- `course_archetypes` with `trajectory` → drives the `StateChangeDirective` generation
- `archetype_modifiers` → modified by patient's physiological profile
- the `triggers` of a course archetype are not evaluated; they are under `planned.course_archetypes` (Issue #4484)
- a course archetype's day steps are evaluated for `add_labs` / `add_imaging` and `start` / `stop` / `stop_action` / `complication_treatment` only; the other day-step keys are under `planned.course_archetypes.<name>.<section>.day_N`, and an emptied day stays as `day_N: {}` (it still sets the length-of-stay floor, the treatment-response start and the day jitter; Issue #4485)

### → treatment
- `drugs.first_line` / `drugs.alternative_*` → first-line and alternative drugs. Every first-line entry is ordered unless the block sets `select: one_of`: the entries are then alternatives in order of preference, and the admission drug-safety gate gives the first one that passes (`order.engine.first_line_alternative_groups`; Issue #3274). A parenteral first-line entry with `duration_days` may name its oral step-down (`step_down`: the `drug_id` of an oral `drugs.discharge_oral` entry of the same country with `duration_days`, load-time validation): the oral drug is ordered with the course and given in hospital from its first scheduled dose on the day after the course's last day, and the discharge prescription continues the days left (`order.step_down`; Issue #4113, the asthma exacerbation's IV methylprednisolone)
- `drugs.escalation` → escalation / de-escalation drugs
- `drugs.discharge_oral` → oral switch for discharge. An entry's dose is stated, never a placeholder: `home_dose: resume` continues the patient's home regimen of the drug (dose / route / frequency), and `start_dose` (`{dose, route, frequency}` or `{rule: basal_insulin}`) is started for a patient without one; an entry with an empty `dose` must carry `start_dose` or `dose_text` (load-time validation; Issues #3461, #3462)

### → observation
- The state trajectory defines how state variables change → observation module converts these to lab values
- `ventricular_rate` (arrhythmia presentations; Issue #3274) → the heart rate of the stay follows the ventricular response: `presenting_bpm` by severity until the first given dose of a `rate_control_classes` drug, then a linear fall to `controlled_bpm` over `hours_to_control` (by course archetype). Each rate is a hash draw keyed on the encounter (`modules/observation/ventricular_rate.py`); the vitals record the higher of it and the physiology-derived rate. The stay is not discharged while the rate is at or above `discharge_below_bpm`, and is extended a day at a time up to the maximum LOS
- `antithrombotic_plan` (ischemic stroke; Issue #3277) → the antithrombotic regimen of the stay and of the discharge prescription (`simulator/antithrombotic_plan.py`). It names the `drugs` blocks of the antiplatelet and the anticoagulant (`antiplatelet_block`, `anticoagulant_block`; entries carry the maintenance `dose`, an optional `loading_dose`, and `dapt_addon: true` on the second agent of short-term DAPT), the chronic ICD-10 prefixes that indicate an oral anticoagulant (`oac_indication_codes`, matched against the patient's own chronic conditions only; the protocol's `implied_chronic_codes` reach them through the per-disease share in `implied_chronic_prevalence.yaml`, 22% for I48, so a stroke patient without AF gets aspirin, not an anticoagulant), the severities treated as a minor stroke (`dapt_severities`) and `dapt_days`, and by country (`by_country`) the in-stay start days: `antiplatelet_start_day`, `dapt_start_day`, `anticoagulant_start_day` by severity. Validated at load (blocks exist for every country, every severity has an anticoagulant start day). A patient without an indication gets aspirin (loading dose, then maintenance), plus clopidogrel for a minor stroke; one with an indication gets aspirin until the anticoagulant starts, then the anticoagulant alone; one on a home anticoagulant gets nothing added; hemorrhagic transformation stops running agents. The discharge prescription carries the anticoagulant or the aspirin (never both for the same indication), the stay's anticoagulant by a hash of the patient and encounter ids, and maintenance doses only
- Lab ordering frequency affects how many data points are generated

### → population
- Incidence: none in the disease YAML; the population module's life event engine reads it from the locale demographics (Issue #4483)
- `readmission` model → after discharge, readmission event may be generated

---

### → patient (pregnancy)
- Pregnancy physiological adjustments (increased HR, lower BP in 2nd trimester, physiological anemia) are applied by the patient module at Layer 2 activation
- Drug contraindications in pregnancy are enforced by the treatment module using pregnancy state

### Pregnancy Complication Protocols

Pregnancy complications follow the same YAML protocol schema but are **triggered by pregnancy state** rather than by population-level incidence:

| Complication | Incidence | Risk factors | Gestational age | Hospital encounter |
|---|---|---|---|---|
| Gestational diabetes (GDM) | 5–10% of pregnancies | Obesity, age > 35, family hx DM, prior GDM | Screened at 24–28 weeks | Outpatient management; diet → metformin → insulin if needed |
| Preeclampsia | 3–5% | Primipara, age > 35, chronic HT, obesity, multiple pregnancy | > 20 weeks | Admission if severe; delivery if > 37 weeks |
| Preterm labor | 5–10% | Prior preterm, cervical insufficiency, infection, multiple pregnancy | 22–37 weeks | Emergency admission; tocolytics, steroids (< 34 weeks) |
| Placenta previa | 0.3–0.5% | Prior cesarean, prior previa, multiple pregnancy | Detected at 20-week US | Admission if bleeding; planned cesarean at 36–37 weeks |
| Ectopic pregnancy | 1–2% of pregnancies | Prior ectopic, PID, IUD, tubal surgery | 4–10 weeks | Emergency; surgical or medical (methotrexate) |
| Postpartum hemorrhage | 3–5% of deliveries | Uterine atony, retained placenta, coagulopathy | Delivery/postpartum | Emergency; uterotonics, transfusion, surgery |
| Hyperemesis gravidarum | 0.3–2% | First pregnancy, multiple, molar pregnancy | 6–20 weeks | Admission for dehydration if severe |

Each complication is checked monthly during the population module's pregnancy event processing. If triggered, it generates the appropriate encounter type.

### Neonatal Condition Protocols

| Condition | Incidence | Risk factors | Timing | Encounter |
|---|---|---|---|---|
| Neonatal jaundice | 60% of neonates (visible), 5–10% requiring treatment | Preterm, ABO incompatibility, breastfeeding | Day 2–5 | Phototherapy; readmission if post-discharge |
| Respiratory distress syndrome | 1% of all; 30% of < 34 weeks | Preterm, no antenatal steroids | Birth–24h | NICU; surfactant therapy |
| Neonatal sepsis | 1–5 per 1000 live births | Preterm, maternal GBS+, prolonged rupture of membranes | Day 0–28 | NICU; IV antibiotics |
| Neonatal abstinence syndrome | Rare in JP; 7 per 1000 US | Maternal opioid use | Day 1–5 | NICU; symptom management |

## Open Questions
- [ ] Phase 2 disease priority order (global open #21)
- [ ] Epidemic/outbreak modeling (influenza year-to-year variability)
- [ ] How to express archetype state trajectories for diseases with fundamentally different patterns (e.g., surgical: pre-op stable → surgery → acute post-op → recovery)
- [ ] Multi-pathogen pneumonia: how to handle pathogen-specific trajectories (S. pneumoniae vs. Legionella vs. atypical)
- [ ] Heart failure and hip fracture protocols: need same level of detail as pneumonia
- [ ] Pregnancy complication protocols: need full YAML detail level (same as pneumonia)
- [ ] Neonatal physiology model: separate from adult model (different vital sign ranges, different lab normals)

## Design Notes
- Adding a new disease = creating a new YAML protocol file. No code changes required if the schema is followed.
- The pneumonia protocol above is the reference implementation. Heart failure and hip fracture will follow the same schema with disease-specific content.
- State trajectory deltas are additive to the current state, not absolute values. This allows the patient's baseline (from chronic conditions) to be preserved.
- The trigger system allows clinical decision points to be data-driven: "Day 3 no improvement → change antibiotic" is defined in YAML, not hardcoded.
