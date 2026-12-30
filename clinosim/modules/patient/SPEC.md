# patient — Layer 1→2 Activation & Clinical Detail

## Purpose
Turn a lightweight Layer 1 person record into a full Layer 2 clinical patient profile when the person needs a clinical record. The activator draws the hidden physiological constitution (organ reserves, drug-metabolism phenotype, susceptibilities), the baseline vital signs, the expanded chronic conditions with stage and severity, the home medications, and the contact, insurance and demographic fields of the profile.

This page describes what the code does. Constants live in `_patient_activator_thresholds.py`, `_severity_activation.py` and `reference_data/stage_severity.yaml`; the module [`README.md`](README.md) lists the public API and the files.

## Inputs
- `PersonRecord`: the Layer 1 record from the population module (age, sex, BMI, chronic condition codes, longitudinal history, allergies set by the `allergy` enricher, carried medications, identity, emergency-contact and guardian fields).
- `rng`: the caller's `np.random.Generator` (the simulator derives one per person, see "Determinism").
- `demo`: the country's demographics dict (`clinosim/locale/<cc>/demographics.yaml`, plus `_country`).
- `as_of_year` (optional): the encounter year, used to read the year's stage, BMI and SBP from the longitudinal history.
- `master_seed` (keyword, default 0): the run seed for the baseline-vitals stream.

## Outputs
- `PatientProfile`: the Layer 2 profile (`clinosim/types/patient.py`).

## Dependencies
- `population` (the `PersonRecord`, `pediatric_height_params`, `person_identity` for contact names and phones, `sample_active_chemo_regimen`)
- `longitudinal` (stage, BMI and SBP latents of the year)
- `drug_safety` (home-medication gate), `observation` (`pediatric_vital_range`), `locale` loaders

---

## Implementation

### Entry point and activation

There is one entry point, `activator.activate_patient(person, rng, demo, as_of_year=None, *, master_seed=0)`. The simulator calls it through `simulator/_setup.py::_activate_cached_person`, which keeps one profile per `(person_id, as_of_year)` and activates on a cache miss. There is no separate "reactivation" path: a later year is a new activation that reads what the person already holds (longitudinal stage, race, ethnicity, marital status, emergency contact) and draws nothing for those.

Steps, in order:

1. **Height and weight.** A child below `age_bands.pediatric_upper_age_years` (18) draws height from the growth-chart mean and SD for the country, sex and age (`pediatric_height_params`). An adult draws from `demographics.yaml` `physiology.height_cm.<male|female>` (`mean`, `std`); when the key is absent the code defaults are used (male 170.0, female 157.5 cm, SD 5.5), and above age 60 the height is reduced by `(age - 60) / 10 * shrinkage_per_decade_after_60` (default 0.5 cm). Both draw one `rng.normal`. The BMI is the Layer 1 BMI, or, when the person's longitudinal history carries a BMI latent (seeded from the Layer 1 BMI), the latent of `as_of_year` (`longitudinal/anthropometry/bmi_drift.yaml`). Weight = BMI x (height in m)².
2. **Physiological profile** (table below).
3. **Chronic conditions**, one `ChronicCondition` per code on the person (see below).
4. **Maintenance dialysis marker** for CKD stage G5 (`dialysis_marker.py`), see below.
5. **Allergies** are copied from `person.allergies` (set by the `allergy` POST_POPULATION enricher); without the enricher (the debug test-encounter path) the list is empty. The activator draws no allergies.
6. **Baseline vitals** (below).
7. **Name**, with the written order from the country profile (family name first for JP).
8. **Home medications** (below).
9. **Address, marital status, emergency contact / guardian, preferred language, employment, insurance, race and ethnicity, health literacy.**

### Physiological profile

| Field | Draw | Notes |
|---|---|---|
| `immune_reactivity` | `Beta(5, 5)` | centred on 0.5; no condition adjustment |
| `drug_metabolism_rate` | categorical `poor / normal / rapid / ultra_rapid` from `locale/<cc>/population_genetics.yaml` `drug_metabolism_phenotypes` | JP 0.15 / 0.65 / 0.15 / 0.05; US 0.07 / 0.70 / 0.15 / 0.08 |
| `renal_reserve`, `cardiac_reserve` | `max(0.1, Beta(30, 2) - age_penalty)` | `RESERVE_FLOOR` = 0.1 |
| `hepatic_reserve` | `max(0.1, Beta(30, 2) - 0.7 * age_penalty)` | `AGE_PENALTY_HEPATIC_RATIO` = 0.7 |
| `cardiac_reserve_expected` | `max(0.1, 30/32 - age_penalty)` | no draw; the healthy reference a chronic shortfall is measured from |
| `treatment_sensitivity` | `Normal(1.0, 0.15)` | |
| `symptom_reporting_bias` | `Normal(1.0, 0.25)` | not adjusted by sex or health literacy |
| `delirium_susceptibility` | `Beta(2, 8)` + 0.15 if age >= 75 + 0.25 if dementia + 0.10 if Parkinson (G20) | not clamped |
| `dvt_susceptibility` | `Beta(2, 8)` + 0.10 if age >= 70 | not clamped |

`age_penalty = max(0, (age - 40) * 0.005)`. The reserve Beta is `(30, 2)` (median about 0.92), chosen so that healthy young adults land inside the laboratory reference bands. The reserves are not reduced further by CKD, heart failure or cirrhosis here: those conditions act through the physiology engine's stage-severity branches (`physiology/engine.py`, `initialize_state` takes the reserves as initial renal, cardiac and hepatic function).

### Chronic conditions

For each code on `person.chronic_conditions`, `_derive_chronic_conditions` consumes a fixed set of draws and builds a `ChronicCondition`:

- **Onset date**: `years_back` uniform in 1-14 before the anchor year (the first simulated year in a simulation run; 2024 otherwise; never before 1950), month 1-12, day 1-28. A condition added during the run is dated the year before it first appears on the problem list. The onset is clamped to the birth date plus the condition's minimum onset age (`locale/shared/chronic_onset_min_age.yaml`); a person still younger than that at the anchor does not carry the condition. The onset is stored once on `person.chronic_onset` so every later profile has the same date.
- **Severity** `mild` with probability 0.6, else `moderate`; **controlled** with probability 0.7.
- **Stage**: for diabetes the HbA1c stage text is read from the longitudinal history of the year; for a disease whose stage the longitudinal engine owns (a Markov stage YAML) the stage is read from the history; otherwise `_generate_stage` draws it from the per-code weight tuples of `_severity_activation.py` (CKD, NYHA, GOLD, asthma, hypertension stage 1/2 at 0.6/0.4, CCS, CDR, Child-Pugh, Hoehn and Yahr, AF, EDSS, mRS, PHQ-9, GAD-7). Codes without a stage scale get an empty stage.
- **Severity score**: `STAGE_SEVERITY[code][stage]` (from `reference_data/stage_severity.yaml`, scores in 0-1) when the stage is on the table; otherwise a uniform draw in 0.1-0.4.

### Baseline vitals

The vitals are drawn from the stream `seeding.baseline_vitals_seed(master_seed, person_id)`, so adding a condition between two yearly profiles does not move them (the caller's `rng` makes the same draws and discards them).

| Vital | Mean | SD |
|---|---|---|
| Temperature (C, 1 decimal) | 36.4 | 0.2 |
| Heart rate | 72 (male) / 78 (female) | 8 |
| SBP | `110 + 0.5 * max(0, age - 30)` | 10 |
| DBP | `70 + 0.2 * max(0, age - 30)` | 7 |
| Respiratory rate | 16 | 2 |
| SpO2 (%, 1 decimal) | 97.5, capped at 99 | 1.0 |

A child's heart rate, SBP, DBP and respiratory rate are centred on the age-band median of `observation.pediatric_ranges` (age in months = `age * 12 + 6`) instead of the adult formula; the child's SpO2 mean is 99.0 with ceiling 100. `reference_age_months` records the age the child's heart and respiratory rate were set for, so later measurements follow the age at the visit. The SD of a child's SBP and DBP draw is `(high - median) / 1.645` of the age band (`PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z`; the upper limit is taken as the 95th centile, so about 1 child in 20 is above the range for the age) instead of the adult 10 and 7 (Issue #5328).

The two pressures are drawn apart, so after the hypertension adjustment below the DBP is lowered, where it is above it, to `SBP - ceil(0.25 * SBP)`: the usual pulse pressure is at least a quarter of the SBP (`BASELINE_MIN_PULSE_PRESSURE_RATIO`, Issue #5332). It draws nothing.

Condition adjustments (all draws are taken whether or not the condition applies elsewhere in the stream):

- Hypertension (`I10`): SBP + `round(8 + 20 * severity_score)` and DBP + `round(4 + 10 * severity_score)` (severity 0.30 for stage 1, 0.60 for stage 2 when the condition record has none). When the person has an SBP latent for the year (`longitudinal/vitals/sbp_trajectory.yaml`), the baseline SBP is drawn around that latent and the SBP lift is not added.
- Atrial fibrillation (`I48`): heart rate + uniform integer 5-19.
- COPD (`J44`): SpO2 is the lower of the draw and `Normal(94.0, 1.5)`.
- Asthma (`J45`): respiratory rate + uniform integer 0-2.
- Hypothyroidism (`E03`): heart rate - uniform integer 3-7.

### Home medications

`derive_home_medications` builds the list from `clinosim/locale/shared/chronic_medications.yaml` (keyed by ICD code, exact code first, then base code). It uses a per-patient stream (`seeding.chronic_medication_seed(patient_id)`), so editing the YAML does not move other patients. Per condition block:

- Entries listing the patient's country in `locale_exclude` are removed; entries with `min_age` / `max_age` apply only inside the age band (asthma: budesonide 2-5 y, fluticasone propionate 6-11 y, fluticasone/salmeterol from 12 y); for depression and anxiety (`F32`, `F33`, `F41`) `requires_stage_in` limits a drug to the listed severity bands.
- Drugs of an `exclusive_classes` class are one categorical draw (at most one drug of the class); the others are independent Bernoulli draws with the entry's `probability` (default 1.0). A stage the guidelines treat with a drug (`required_coverage`) gets one without a random draw.
- For a cancer code (`C..`) an active chemotherapy regimen from `chemo_regimens.yaml` switches off an oral drug of an overlapping drug class.
- Each candidate is checked by `drug_safety` against the drugs already picked, the patient's chronic conditions (stage-aware) and recorded allergies; a candidate with a skip verdict is dropped and logged on `safety_skip_log`. When a pair rule has a kept side (an anticoagulant against an NSAID), the kept drug stays whichever was derived first and the other is removed.
- The derived list is merged with the medications the person already carries (by drug name; a drug of a class the person already takes is not added back), open holds (`held_medications`) are removed, medications the patient is allergic to are removed, and a triple antithrombotic combination is reduced (`drug_safety.limit_triple_antithrombotic`).
- Prenatal supplements (the `Z34` entry) are derived only while a pregnancy is open or within `perinatal.yaml` `lifecycle.prenatal_supplement_postpartum_days` after it ended, evaluated per `as_of_year`.
- The activation-time list is also stored as `baseline_chronic_medications` (used by the renal-hold restart logic).

### Contact, marital status and demographics

- **Marital status** is drawn once per person from the census table `locale/<cc>/marital_status.yaml` (by sex and age band) with a person-scoped stream and kept on the person. A person below the table's `adult_min_age` gets the table's minor code.
- **Emergency contact** (adults): drawn once from a person-scoped stream (`seeding.emergency_contact_seed`), conditional on marital status (no spouse for a never-married, divorced or widowed person), and kept on the person; it carries name, sex, a v3-RoleCode and family/given parts. The contact's mobile phone comes from its own stream.
- **Guardian** (minors): a minor names a parent (`emergency_contact.minor_relationships`), drawn once from `seeding.guardian_contact_seed` and kept on the person's `guardian_contact_*` fields; a child born in the simulation keeps its mother.
- **Employment status**: empty below 6 years, `student` from 6 to 17 (`employment_status.minor` of `demographics.yaml`), `retired` from 65, else `employed`.
- **Insurance type**: one `rng.choice` over the weights of the `insurance_distribution` age band; for a person with an identity record, the identity's current enrollment category overrides it.
- **Race and ethnicity**: stored on the person and read; drawn from `race_distribution` / `ethnicity_distribution` of `demographics.yaml` only for a hand-built person without them.
- **Health literacy**: `Normal(0.6, 0.15)` rounded to 2 decimals (not clamped).
- **Smoking, alcohol, occupation, blood type, Rh factor** are carried from the person.

### Maintenance dialysis marker

A person whose `N18` stage is `CKD G5` is marked as on maintenance dialysis with the country's share (`locale/<cc>/maintenance_dialysis_share.yaml`). Which person is marked is a SHA-256 value of the person id and a salt, so no random stream moves; the mark is sticky. A marked person gets a `Z99.2` status condition beside the CKD problem. The number of marked people follows from the `N18` prevalence and the starting stage mix; Japan has its own starting mix (`locale/jp/stage_initial_distribution.yaml`, about 60 % `CKD G5`) because its diagnosed CKD prevalence is low and about half of those patients are on dialysis (Issue #5065). The US likewise carries diagnosed CKD (about 2.4 % of adults) and has its own starting mix (`locale/us/stage_initial_distribution.yaml`, about 14 % `CKD G5`) so that the dialysis population stays at the national count (Issue #5069).

### Determinism

The profile is a function of the person, the caller's `rng`, `as_of_year` and `master_seed`. The simulator derives the caller's stream per person (`derive_phase_rng(master_seed, PHASE_INPATIENT_SIM, "activate|<person_id>")`). The vitals, home medications, marital status, emergency contact, guardian and dialysis mark have streams of their own, so a condition added in a later year does not change them.

---

## Cross-module notes

- **physiology**: `initialize_state` takes `renal_reserve`, `cardiac_reserve` and `hepatic_reserve` as the initial organ function and applies the `STAGE_SEVERITY` score of each chronic condition in its per-condition branches.
- **clinical_course**: `immune_reactivity` and `treatment_sensitivity` scale the course deltas; the delirium and DVT complication rules read `delirium_susceptibility` and `dvt_susceptibility`.
- **order / drug_safety**: `allergies`, `current_medications` and `drug_metabolism_rate` constrain drug selection.
- **observation**: `baseline_vitals` are the reference for the vital signs of a visit.

## Not implemented

The earlier design of this page described several things that the code does not do, listed here so that nobody looks for them:

- A separate reactivation algorithm (age-driven reserve decay on a returning patient). A later year is a fresh activation.
- `generate_physiological_profile`, `generate_body_metrics`, `derive_baseline_vitals`, `apply_pregnancy_adjustments` and `create_newborn` as functions of this module. Pregnancy does not adjust the baseline vitals or the profile here; newborns are built by `simulator/perinatal.py::_build_newborn_patient` and registered with `population/newborn.py::register_newborn`.
- Condition-specific reserve multipliers (CKD, heart failure, cirrhosis), the immune-reactivity adjustment for autoimmune or immunosuppressed patients, sex and literacy effects on symptom-reporting bias, a venous-thromboembolism or BMI increment of DVT susceptibility, and a beta-blocker or age adjustment of baseline vitals.
- Allergy sampling and family history in the activator: allergies come from the `allergy` module and family history from the `family_history` module.
- Referral context, prior-encounter import and the pediatric profile fields `guardian_required` and `vaccination_history`.
- Dose adjustment by CYP2C19 phenotype and a formulary preference by country in the home-medication assignment (the YAML only excludes drugs by country and age).
