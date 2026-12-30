# disease — Disease Definitions & Event Scheduling

> The schema of a disease YAML is the `DiseaseProtocol` Pydantic model in
> `protocol.py` (`extra="forbid"`). The implemented API, files and consumers
> are in [`README.md`](README.md). Intended behaviour that no code models yet
> is kept under the YAML's `planned:` block and is not specified here.

## Purpose
Manage per-disease definitions as structured YAML data: severity distribution and modifiers, clinical course archetypes, admission and monitoring orders, drug blocks, complication rules, target length of stay, outcome benchmarks and narrative text. The protocols are consumed by the simulator (encounter, daily loop, discharge), `order`, `diagnosis`, `clinical_course`, `observation` and `document`.

## Inputs
- the disease YAML files in `reference_data/<disease_id>.yaml`, validated at load by `DiseaseProtocol` (`protocol.py`) and the nested block models of `protocol_blocks.py`
- a person record, for the severity modifiers (`severity.py`)

## Outputs
- `DiseaseProtocol`: the validated protocol (`load_disease_protocol`)
- a severity category and a continuous severity score (`severity.sample_severity`)
- `known_disease_ids()` and `disease_yaml_path()` (`__init__.py`)

## Dependencies
- `clinical_course` (the course archetype, archetype-modifier and complication vocabularies the loader checks)
- `codes` and `locale` (country keys, reference ids)

---

## Internal Design

### Folder structure

```
modules/disease/
├── SPEC.md
├── README.md / README.ja.md
├── __init__.py                          ← known_disease_ids / disease_yaml_path
├── reference_ids.py                     ← the reference-file accessors
├── protocol_blocks.py                   ← typed models of the nested protocol blocks (validate_blocks)
├── traits.py                            ← DiseaseTraits (the `traits:` block) + traits_of
├── laterality.py, authored_steps.py, discharge_holds.py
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
    - {code: "J13", probability: 0.25}
    - …

severity:
  distribution: {mild: 0.30, moderate: 0.55, severe: 0.15}
  modifiers:                       # condition names must be in KNOWN_MODIFIER_CONDITIONS
    - {condition: "age >= 75", mild_multiplier: 0.6, severe_multiplier: 1.8}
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
are read even when their block is empty: the last `treatment_modifications` or
`order_modifications` day sets a length-of-stay floor for every archetype
(`simulator/inpatient.py`, Issue #4551) and the `treatment_modifications` day sets the day the treatment response starts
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
`diagnosis_progression`, `diagnostic_difficulty`; `confirmation_threshold` is accepted but not read),
`sequela_code`, `minimum_severity`, `external_cause` and `secondary_diagnosis` (weighted ICD-10 codes drawn per stay),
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
group (`is_resumption_due`). Only the hemorrhagic stroke anticoagulant entry has one (49
days, atrial fibrillation; 2022 AHA/ASA ICH guideline 9.1.3, recommendation 4).
Issue #4350: a rule may instead be `resume: {when: renal_recovered}` (restart at a visit
whose creatinine is below 1.5 times the patient's usual creatinine (Issue #4433; the
stay's lowest creatinine without a physiological profile), the KDIGO 2012 AKI
definition no longer met, unless the discharge's renal hold rule still withholds the
drug; a clinosim modelling choice, the guideline gives no restart criterion) or
`resume: {when: never}` (the drug stays stopped). The acute kidney injury entries carry
`renal_recovered` (metformin, ACE inhibitors, ARBs) and `never` (NSAIDs).

---

### Severity

`severity.sample_severity(protocol, person, rng)` draws a category from `severity.distribution`: each modifier of `severity.modifiers` whose `condition` holds for the person multiplies the weights of the categories it names (`mild_multiplier`, `moderate_multiplier`, `severe_multiplier`); the weight of a category is then divided by the expected multiplier of the history-kind modifiers (`clinical_course/reference_data/severity_modifier_expectation.yaml`) so the disease's severity mix stays the authored one; categories below `minimum_severity` get weight 0; the weights are normalised and a category is drawn, then a uniform score inside the category's range (`SEVERITY_SCORE_RANGES`). A modifier condition must be a name of the severity-modifier registry (`KNOWN_MODIFIER_CONDITIONS`); an unknown name fails the load, a reserved name is accepted and always false (see the clinical_course SPEC).

### Archetype selection and the state trajectory

These are in `clinical_course`, not here (`sample_archetype`, `_apply_archetype_modifiers`, `get_daily_directive`, `_interpolate`; see the [clinical_course SPEC](../clinical_course/SPEC.md)). The disease YAML supplies the inputs: `course_archetypes` (probability and `trajectory`: state variable -> `{day: delta}`, linearly interpolated between the key days, deltas added to the current state) and `archetype_modifiers` (an active modifier adds its `effect` delta to the probability of each archetype it names; for a condition with a known prevalence share the delta is centred, so the disease's archetype mix stays the authored one; the probabilities are then normalised).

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

### → order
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
- `readmission_eligible` and `outcome_benchmarks.<country>.thirty_day_readmission` → the discharge gate (`simulator/discharge_gate.py::_evaluate_readmission`) draws a 30-day readmission at the benchmark rate, raised by the final inflammation, age, the number of chronic conditions and a missed diagnosis and capped at a multiple of the benchmark

---

### Pregnancy and newborn conditions

There are no disease YAMLs for the conditions of pregnancy or the newborn. A delivery encounter is driven by `locale/shared/perinatal.yaml`: its `complications` block draws gestational diabetes in pregnancy (O24.9, 6%), pre-eclampsia (O14.9, 5%), premature rupture of membranes (O42.9, 5%), preterm labour (O60.1, 10%, below 37 weeks) and obstructed labour (O64.9, 4%, cesarean only) and gives the first three their vitals, labs and orders; `newborn_conditions` draws neonatal jaundice (P59.9, derived from the bilirubin reading), preterm newborn (P07.3, 7%, with respiratory distress syndrome P22.0 in 35% of them) and atopic dermatitis (L20.9, 15%); `abortion` gives the share of pregnancies that end in abortion by age. For a pregnant patient the prescription renewal at outpatient visits substitutes pregnancy-safe drugs (`locale/shared/pregnancy_substitutions.yaml`, `simulator/outpatient.py`).

Not implemented: protocols for placenta previa, ectopic pregnancy, postpartum hemorrhage, hyperemesis gravidarum, neonatal sepsis and neonatal abstinence syndrome, pregnancy-specific physiological adjustments (heart rate, blood pressure, physiological anemia) and a monthly pregnancy-complication check in the population module.

## Design Notes
- Adding a new disease = creating a new YAML protocol file. No code changes are needed if the schema is followed.
- `bacterial_pneumonia.yaml` is the reference example; every other disease YAML follows the same schema with disease-specific content.
- State trajectory deltas are additive to the current state, not absolute values. This allows the patient's baseline (from chronic conditions) to be preserved.
- Clinical decision points that are not yet modelled (for example "Day 3 no improvement -> change antibiotic") are authored under `planned:` and are not evaluated; the days of `treatment_modifications` are the only data-driven treatment changes.
