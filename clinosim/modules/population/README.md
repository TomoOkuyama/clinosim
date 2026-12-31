# `clinosim.modules.population` — catchment-area sampling + healthcare life-events

## Purpose

Generates the initial catchment-area population (households + persons
with demographics, addresses, phones, anthropometrics, lifestyle,
chronic conditions), then drives the year-scale healthcare calendar
(monthly acute-disease events, chronic-follow-up visits, screening,
pediatric visits — merged from
[`clinosim.modules.pediatric`](../pediatric/README.md)). This module
is the head of the simulation pipeline; every downstream module
consumes the `PopulationRegistry` it returns.

## Scope

- **In scope**: household + person construction with country-appropriate
  age × sex sampling, chronic-condition prevalence (with optional
  `sex: M`/`F` filter), name / address / phone generation via
  `clinosim.locale`, anthropometrics (BMI, height with age-based
  shrinkage over `HEIGHT_SHRINKAGE_AGE_THRESHOLD`), lifestyle
  attributes (smoking, alcohol, care-seeking threshold),
  deterministic per-person Rh-factor derivation
  (`_derive_rh_factor` via SHA-256 hash of person_id + country), monthly acute-disease event sampling with
  seasonal / lifestyle / occupation risk multipliers, annual
  healthcare-calendar generation (chronic follow-ups, mammography /
  colonoscopy / diabetic retinopathy / flu-vaccine screening,
  pediatric visits, the **pregnancy lifecycle** for women aged 15–49 —
  an annual conception Bernoulli against
  `shared/perinatal.yaml::lifecycle.annual_conception_rate`, then prenatal
  visits, delivery + postpartum visits or an abortion event, via
  `_pregnancy.py::_pregnancy_lifecycle_events` — and **chemotherapy
  cycle** LifeEvents for oncology-marker patients at each regimen's
  cycle interval via `_chemo.py::_chemo_cycle_events` reading
  `clinosim/locale/shared/chemo_regimens.yaml`); the annual aging
  step (`aging.py::advance_population`), forward community mortality
  (`mortality.py`), death bookkeeping (`vital_status.py`) and newborn
  registration / inheritance (`newborn.py`, `person_init.py`,
  `inheritance.py`, `single_gene_inheritance.py`).
- **In scope (chronic-prevalence schema)**: two `chronic_prevalence`
  entry forms are supported per condition — the historical single-sex
  form (`sex: M|F` + `bands`) for codes locked to one sex (e.g. `N40`
  BPH, `Z34` pregnancy, `C61` prostate), and the `by_sex` form
  (`by_sex: {F: {bands}, M: {bands}}`) which activates the primary
  sex as usual plus an opposite-sex `augment_sex_bands` sub-population
  drawn in a second pass from the same population stream. Male breast cancer (~1 % of C50) is
  the canonical `by_sex` consumer; the two forms MUST NOT be mixed on
  the same code.
- **Out of scope**: name / address / phone raw data
  ([`clinosim/locale/<country>/`](../../locale/)), disease-protocol
  definitions ([`clinosim.modules.disease`](../disease/README.md)),
  patient activation into an encounter
  ([`clinosim.modules.patient.activator`](../patient/README.md)),
  identity / insurance numbering
  ([`clinosim.modules.identity`](../identity/README.md)), the
  encounter simulator itself
  ([`clinosim.simulator`](../../simulator/)), pediatric visit
  emission (this module delegates to
  [`clinosim.modules.pediatric.calendar.generate_pediatric_events`](../pediatric/README.md)).

## Population lifecycle (as implemented)

The simulation advances month by month in one forward loop
(`clinosim/simulator/phases/_forward_loop.py`):

1. **Initial cohort** — `generate_population` builds households and persons
   at the window start; POST_POPULATION enrichers add identity, allergies
   and metabolic codes. The population engine measures BMI for everyone but
   codes no E66 Condition: the metabolic `e66_bmi` enricher records it at the
   documented coding rate of the BMI class (Issue #4776).
2. **Year boundary** — `aging.advance_population`: one forward
   **community-death** draw per person over the part of the year from the
   window start (`window_start`) to 31 December, for the whole calendar
   year whatever the run's end date, while they are alive (`mortality.py`: life-table qx × comorbidity SMR (obesity read from the measured BMI, not the E66 Condition, Issue #4776) /
   the mean SMR of the same age band and sex × the locale's
   `community_death_share`), the aging passes (stroke sequela, allergy
   drift) and the longitudinal stage / onset step. The forward loop then
   generates and queues the year's healthcare calendar.
3. **Each month** — life events, the month's ED visits, and every queued
   event (admissions, readmissions, follow-ups, calendar visits, deliveries)
   are dispatched in date order.
4. **Death** — recorded once per person (`PersonRecord.record_death`,
   `death_place` = `hospital` or `community`). An in-hospital death comes
   from the inpatient simulator and keeps its time (`death_datetime`, the
   expired encounter's discharge), which `Patient.deceasedDateTime` emits; a
   community death needs no hospital visit and is known by date alone
   (`deceasedDateTime` at 23:59:59 of that day). Every later event is gated
   by `in_population_at(date)`. A death date never falls inside a survivor
   stay: a stay that runs up to a known community death date ends as an
   in-hospital death on that date (the daily loop takes
   `population_death_date`; the usual mortality draw is made either way), and
   a stay without a death course (unknown condition) moves the death to 1-30
   days after the discharge (`vital_status.defer_death_past_stay`, a
   dedicated sub-seed; Issue #3633). A death after the snapshot (or window
   end) is not known to the record, in hospital or not: the stay stays in
   progress, and the patient has no death date, flag or death documents
   (Issue #3759).
5. **Birth** — a delivery registers the newborn (`newborn.register_newborn`);
   the newborn enrolls the day after the birth-stay discharge
   (`PersonRecord.enrollment_start`), gets a rest-of-year calendar, and from
   then on ages, accrues conditions, visits and can die like everyone else.

Migration (move-in / move-out) is not modelled.

## Public API

```python
from clinosim.modules.population import (
    PersonRecord,                       # dataclass (types.population)
    HospitalizationSummary,             # dataclass (types.population)
    LifeEvent,                          # dataclass (types.population)
    generate_population,                # (size, country, rng, start_date=None, demo=None) -> PopulationRegistry
    generate_monthly_events,            # (registry, year, month, rng, country, demo=None,
                                        #  inpatient_departments=None) -> list[LifeEvent]
    generate_healthcare_calendar,       # (registry, year, country, rng) -> list[LifeEvent]
    BMI_OVERWEIGHT_THRESHOLD,           # float constants (_population_thresholds)
    BMI_OBESE_THRESHOLD,
    BMI_MORBID_OBESITY_THRESHOLD,
    FLU_VAX_MONTHS,                     # flu-vaccination months (_population_workflow_thresholds)
    is_flu_vaccination_candidate,       # (age, chronic_condition_count) -> bool
)
```

Submodule entry points used by the simulator (imported by path, not
re-exported): `engine.generate_elective_bookings(registry, year, month,
master_seed, country, ...)`, the scheduled admissions of one month, booked
ahead of it, `aging.advance_population(registry, year, locale, *,
window_start, rng)`, `mortality.sample_community_death` /
`annual_death_probability`, `vital_status.record_hospital_death` /
`sync_profile_death_dates` / `death_counts_by_place`,
`newborn.register_newborn`, and
`encounter_anthropometry.encounter_weight_kg(patient, encounter_id,
encounter_datetime, country)` / `encounter_anthropometrics(...)` — the
height / weight / BMI charted at one encounter (growth-curve percentile
for children), the single derivation behind the FHIR body-measurement
Observations and the weight-based ED doses (Issue #2990);
`growth_percentiles(...)` — a child's percentile of each of those
measurements on the same growth model (the well-child note, Issue #3252).

Public submodule names other packages import (by path, not re-exported;
Issue #4005): `person_identity.load_name_data(country)`,
`person_identity.sample_given_name(name_data, sex, rng)`,
`person_identity.generate_phone(addr_data, phone_type, rng)`,
`person_identity.DEVELOPMENTAL_STAGES` (the occupation slugs of a child
below working age), `pediatric_anthropometry.load_anthropometric_reference`,
`pediatric_anthropometry.pediatric_height_params` /
`pediatric_bmi_params` (the growth-chart accessors) and
`encounter_anthropometry.parse_encounter_datetime(raw)`. The pregnancy
outcome of a conception, `_pregnancy.resolve_pregnancy_outcome(mother_age,
rng)`, is internal to the module: it draws from the mother's calendar
stream and is called by the pregnancy lifecycle scheduler only.

Internal helpers (not re-exported) worth knowing about:
`Household` + `PopulationRegistry` dataclasses in `engine.py`;
`ChronicConditionSpec` frozen dataclass for parsed chronic
prevalence (`_chronic.py`); `_derive_rh_factor(person_id, country)`
for the Rh-factor SHA-256 derivation (Issue #795 pattern,
`_demographics.py`); the many `_sample_*` helpers
(`_sample_age_band`, `_sex_ratio_male_probability`,
`_sample_blood_type` in `_demographics.py`; `_sample_surname`,
`sample_given_name`, `_sample_occupation` in `person_identity.py`).

## Cohort skew vs sampled population

`demographics.yaml → age_distribution` is the **input sampling target**
for the synthetic general population, matching each country's public
Census (US Census Bureau 2020 / 総務省統計局 2020 国勢調査). It is
**not** the target for the emitted patient cohort.

The pipeline drops non-visiting persons at two stages:

1. **`care_seeking` threshold** (per-person random draw, elderly more
   likely to seek care) — filters out persons who never contact a
   provider in the simulated window.
2. **Encounter-emission gate** — persons with zero encounters in the
   window are excluded from Patient.ndjson output.

The compound effect is an elderly-heavy patient cohort. For JP
p=1000 s=42 the observed 65+ share is ~48%, compared with 30% in
the sampled population — matching MHLW 患者調査 2020 (65+ ≈ 56%
of total hospital patients) far more closely than 国勢調査 (65+ ≈ 30%
of the general population).

**Do not "correct" `age_distribution`** to make the emitted cohort
match Census. The general-population sampling contract is depended on
by demographics-conditional risk calculations (life expectancy,
comorbidity correlations, seasonal event risk) that expect a Census-
shaped input. Cohort skew audits should compare against the hospital
patient survey benchmark, not the general Census.

See [`scripts/audit_realworld_stats_jp.py`](../../../scripts/audit_realworld_stats_jp.py)
for the correct comparison metric.

## Marginal-preserving prevalence

`chronic_prevalence[code][band]` in each locale's `demographics.yaml` is
semantically the **target marginal prevalence in the sampled synthetic
population** (the input to the pipeline), not a per-patient conditional
probability. The **emitted patient cohort** (after downstream
care-seeking + encounter-emission filters) skews sicker than the sampled
population by design — see "Cohort skew vs sampled population" above.

The engine samples each chronic code as:

```
scaled_base = base_prev / E[compound multiplier over (age, sex)]
final_prev  = min(1, scaled_base * corr_mult(patient) * life_mult(patient))
```

where `E[compound]` is the population-expected product of comorbidity
correlation and lifestyle (BMI + smoking) multipliers a fresh draw for
this code would experience given the age × sex population. Because
`E[corr_mult(patient) * life_mult(patient)] ≈ E[compound]` (independence
of BMI × smoking × prior-code sampling), the population marginal
converges to `base_prev` while the multipliers still shape WHICH
patients get the condition.

The marginal-preserving rescale covers the chronic prevalence only. The
monthly acute-event rates (`disease_incidence`) multiply the BMI and smoking
factors per person without rescaling, so a change of `physiology.bmi` or
`lifestyle_distribution.smoking` moves those admissions in proportion to
`E[multiplier]`. Rescale the adult bands of the affected `age_rates` by
`E_old[multiplier] / E_new[multiplier]` in the same change (Issue #4773 did
this for pneumonia, COPD exacerbation, MI and stroke).

JP has its own `lifestyle_distribution` (Issue #4880: current smoking 24.5 % of men and
6.5 % of women, MHLW National Health and Nutrition Survey 2024; `heavy` alcohol =
lifetime ICD-10 alcohol dependence 1.9 % / 0.2 %, Osaki et al. 2016). JP models only
the chronic smoking x COPD multiplier, which the rescale above keeps marginal-preserving
(the J44 prevalence target is unchanged, only who carries it shifts); the draw count
per person is unchanged, so no RNG stream shifts. The never/former and none/social
splits are not sourced and keep the former generic proportions.

Helper functions in `_chronic.py` (all pure, no new tunable constants — everything is
derived from yaml `chronic_prevalence`, `comorbidity_correlations`,
`lifestyle_risk_multipliers`, `physiology.bmi`, and
`lifestyle_distribution.smoking`):

- `_target_prev_at_age_legacy(spec, age)` — looks up the primary-sex
  band that contains `age` (ignores `augment_sex_bands`); returns 0 if
  none.
- `_bmi_category_probabilities(demo, sex_key)` — analytical Normal CDF
  on `(mean, std)` against the `overweight` / `obese` thresholds.
- `_smoking_status_probabilities(demo, sex_key, age)` — the probabilities
  the declared attribute is drawn with (`attributes.category_probabilities`);
  `{never:1.0}` under the `min_age` of the declaration.
- `_expected_lifestyle_multiplier(demo, code, sex_key, age)` —
  `E[bmi_mult] * E[smoking_mult]`.
- `_expected_comorbidity_multiplier(chronic_data, code, age, sex,
  comorbidity_cfg)` — `Π (1 + P_prior * (m_prior→code - 1))` over
  earlier codes in `chronic_data` iteration order.

This replaces the earlier "reduce base_prev to compensate for the
multiplicative pipeline" Issue #739 workaround. The Issue #739 downscales
in `chronic_prevalence` are removed from the locale `demographics.yaml`.

## Determinism

- **No sub-seed offset in `ENRICHER_SEED_OFFSETS`**. This module is
  the head of the pipeline; the CLI provides the master seed and
  every downstream enricher derives its own sub-seed against that
  master (AD-16). `generate_population` uses the master `rng`
  directly; the forward loop passes `generate_monthly_events` a
  per-month RNG (`generate_elective_bookings` derives its own from the master
  seed per person, disease and month) and `generate_healthcare_calendar` a per-year RNG
  (per-person for a newborn's rest-of-year calendar), all from
  `clinosim.seeding.derive_phase_rng`.
- **Yearly aging**: `aging.advance_population(registry, year, locale, *,
  window_start, rng)` (`window_start` is the first day of the run, the only
  date it reads: the end date is not an argument) spawns one child generator per person from the
  year's life-event stream (by position in the registry, so adding a
  newborn at the end moves no earlier person's child) and runs the
  community-death draw, the aging passes and the longitudinal step from
  it in that order. The birth-year death draw and the care-seeking
  threshold of a newborn registered mid-run (`person_init`) come from
  the generator of the delivery that registers it (`register_newborn(...,
  rng=)`), as do its blood type and single-gene inheritance.
- **Stable id-derived fields**: the Rh factor is computed from
  `sha256(person_id + salt)`; race, ethnicity, single-gene carrier
  status and CKD below 60 are drawn once from the population stream and
  stored on the person.
- **Per-patient seed kept**: `chemotherapy_regimen_seed(patient_id,
  cancer_code)` picks a chemo regimen from `chemo_regimens.yaml` and the
  cycle-1 start date; the calendar and the activator both derive it, so
  it is a function of the patient and the code. The pregnancy lifecycle
  and its outcome draw from the person's calendar stream; newborn
  perinatal-condition sampling (P59.9 / P07.3 → P22.0 / L22 / L20.9)
  routes through per-patient seeds owned in
  [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py).
- Monthly event and calendar generation consume their `rng` sequentially
  in a deterministic person / disease / order — YAML edits that add
  or reorder incidence entries can shift downstream stream position;
  this is expected and documented at the caller boundary.

## Dependencies

- `clinosim.modules._shared` — `is_jp`, `normalize_probabilities`
  (with `fallback="raise"` at every callsite).
- `clinosim.modules.clinical_course.risk_factors` — `compile_risk_factors`,
  `RiskFactors`: the `risk_factors` list of a `disease_incidence` entry
  (decision point `acute_incidence`).
- `clinosim.modules.disease.protocol` — `load_disease_protocol` for
  the acute-event dispatch.
- `clinosim.modules.disease.severity` — `sample_severity` at
  hospitalization-decision time.
- `clinosim.modules.population._household_thresholds` — household
  size distribution, address / phone digit ranges, apartment
  probabilities, wife-keeps-maiden-name probability, blood-type
  default distribution.
- `clinosim.modules.population._population_thresholds` — BMI /
  height defaults + clamps, care-seeking threshold defaults,
  smoking / alcohol fallback labels + probs, mobile-phone min age.
- `clinosim.modules.population._population_workflow_thresholds` —
  screening probabilities + minimum ages (mammography, colonoscopy,
  diabetic retinopathy, flu vaccine), chronic-visit month cap,
  event-day jitter ranges, unknown-condition rate parameters,
  mixed-conditions probability, prior-hospitalization recurrence
  multiplier.
- `clinosim.locale.loader` — `load_demographics`, `load_names`,
  `load_addresses`, `load_naming_rules`, `load_chronic_followup`,
  `load_perinatal_config`, `load_chemo_regimens`,
  `load_actuarial_life_table`, `load_condition_mortality_smr`,
  `load_comorbidity_progression_multipliers`,
  `load_single_gene_diseases`; `clinosim.locale.loaders.clinical` —
  `load_ckd_under60_prevalence`.
- `clinosim.modules.longitudinal.engine` — `initial_snapshot`,
  `advance_one_year`.
- `clinosim.modules.allergy.engine`, `clinosim.modules.identity.assign`
  — allergy drift and newborn identity.
- `clinosim.log` — `info` (the `perinatal.yearly_stage_counts` event of the calendar).
- `clinosim.seeding` — `chemotherapy_regimen_seed`; `clinosim.fired_counters` — the path
  counters of the refactoring proof (observability only).
- `clinosim.modules.pediatric.calendar` — `generate_pediatric_events`
  (imported inside `generate_healthcare_calendar`).
- `clinosim.types.population` — `PersonRecord`,
  `HospitalizationSummary`, `LifeEvent`.
- `hashlib.sha256` — per-person Rh-factor derivation.
- `numpy` — `np.random.Generator`.
- `clinosim.modules.allergy` — also `load_allergen_config`.
- `clinosim.modules.encounter` — `screening_schedule` (lazy, in-function import).
- `clinosim.modules.identity` — also `assign_identity_for_person`, `is_identity_enabled` (lazy, in-function import).
- `clinosim.modules.immunization` — `is_flu_vaccine_licensed_on`, `seasonal_flu_coverage`.

## Constants and configuration

- **Threshold tables** live in the three sibling `_*_thresholds.py`
  files (Issue #637 sweep); every scalar that used to sit inline
  was lifted with a docstring naming its purpose + provenance:
  - `_household_thresholds.py`: household + address + phone shape
    (US + JP), naming rules, blood-type default distribution.
  - `_population_thresholds.py`: BMI / height / care-seeking
    defaults, smoking + alcohol fallback distributions,
    `MOBILE_PHONE_MIN_AGE`, `HEIGHT_SHRINKAGE_AGE_THRESHOLD`.
  - `_population_workflow_thresholds.py`: monthly-event day jitter,
    chronic-visit and screening scheduling, `LEGAL_ADULT_AGE`,
    unknown-condition sampling, `PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER`.
- **Module reference data**:
  [`reference_data/anthropometric_reference.yaml`](reference_data/anthropometric_reference.yaml)
  — pediatric height / BMI growth-chart medians (CDC for US,
  MHLW / MEXT for JP), loaded by
  `pediatric_anthropometry.load_anthropometric_reference` and
  validated by the `_AnthropometricReference` Pydantic model; also
  read by the FHIR anthropometric Observation emit.
  [`reference_data/condition_mutex.yaml`](reference_data/condition_mutex.yaml)
  — the chronic-code mutex rules (F31 drops F32 / F33, F33 drops F32; the
  E11.9 emit rule), validated at import by `_ConditionMutexTable` and applied
  by `condition_mutex.py`.
- **Locale-driven data** (everything else data-shaped lives under
  `clinosim/locale/`):
  - `demographics.yaml` — age distribution, sex ratio, chronic
    prevalence (with optional `sex` filter), disease incidence,
    seasonal modifiers, disease risk multipliers, lifestyle risk
    multipliers, unknown-condition patterns.
  - `names.yaml`, `addresses.yaml`, `naming_rules.yaml` —
    person / household name and address pools.
  - `chronic_followup.yaml` (locale-shared) — chronic-visit
    follow-up cadence per condition.
  - `shared/actuarial_life_table.yaml` (qx by locale / sex / 5-year
    band, plus `community_death_share` per locale) and
    `shared/condition_mortality_smr.yaml` (`smr_table`,
    `combine_method`) — forward community mortality.
  - `shared/perinatal.yaml` (`lifecycle`), `shared/chemo_regimens.yaml` —
    pregnancy lifecycle and chemotherapy cycles.

## Directory contents

```
clinosim/modules/population/
  __init__.py                          re-exports Person/Life/Hospitalization + 3 generators + BMI thresholds + flu-vaccination helpers
  engine.py                            registry construction + monthly events + calendar
  aging.py                             advance_population — yearly mortality draw + aging passes + longitudinal step
  mortality.py                         forward community mortality (life-table qx × relative SMR × community share)
  vital_status.py                      in-hospital death recording + profile death-date sync + death counts
  newborn.py                           register_newborn — newborn PersonRecord from the delivery
  person_init.py                       newborn biology / identity / care-seeking + birth-year death draw
  inheritance.py                       newborn blood type / Rh inheritance
  single_gene_inheritance.py           single-gene carrier status (initial cohort + newborn)
  condition_mutex.py                   mutually exclusive chronic-code rules; the E11.9-beside-a-complication emit resolver (Issue #3873)
  _chronic.py                          ChronicConditionSpec + marginal-preserving prevalence helpers
  _demographics.py                     age / sex / race / blood-type / care-seeking sampling
  person_identity.py                   name / occupation / address / phone sampling (public names listed under Public API)
  attributes.py                        draws a declared person attribute whose numbers are a table by sex (smoking status, alcohol use; Issue #5362)
  _pregnancy.py                        pregnancy lifecycle scheduler + the pregnancy outcome (delivery or abortion) of a conception
  _chemo.py                            chemotherapy regimen pick + cycle events
  _condition_visits.py                 yearly calendar visits of a person with a fixed attribute (smoking cessation for a current smoker, orthopedic injection for knee osteoarthritis; Issue #4679)
  condition_follow_up.py               the return visit of a held calendar visit whose protocol gives a `follow_up` (`condition_follow_up_event`, Issue #4692)
  _ckd_under60.py                      CKD (N18) assignment under age 60
  pediatric_anthropometry.py           pediatric height / BMI reference lookup
  encounter_anthropometry.py           height / weight / BMI charted at one encounter
  _household_thresholds.py             household / address / phone / naming defaults
  _population_thresholds.py            anthropometrics + lifestyle + care-seeking defaults
  _population_workflow_thresholds.py   screening / chronic-visit / event-day scheduling
  reference_data/
    anthropometric_reference.yaml      pediatric growth-chart medians (validated by _AnthropometricReference)
    condition_mutex.yaml               mutually exclusive chronic-code rules (validated by _ConditionMutexTable)
  SPEC.md                              what the module does (generation, yearly steps); SPEC.ja.md is the Japanese version
```

The module has **no `enricher.py` and no `audit.py`** — locale YAML
plus `reference_data/anthropometric_reference.yaml` are the data
sources, and the pipeline
head is called directly by the simulator rather than through
`register_builtin_enrichers`.

## Enricher wiring

Not applicable — this module is the head of the simulation pipeline,
not an enricher. It is not registered with
`register_builtin_enrichers` and has no seed offset in
`ENRICHER_SEED_OFFSETS`. The simulator boot calls
`generate_population` with the CLI's master RNG; the forward loop
calls `advance_population`, `generate_monthly_events` and (via
`phases/_healthcare_calendar.py`) `generate_healthcare_calendar`
directly with derived RNGs.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Simulator boot | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | Calls `generate_population` once; after the loop, `sync_profile_death_dates` + `death_counts_by_place`. |
| Forward loop | [`clinosim/simulator/phases/_forward_loop.py`](../../simulator/phases/_forward_loop.py), [`_healthcare_calendar.py`](../../simulator/phases/_healthcare_calendar.py) | `advance_population` + calendar at each year boundary, `generate_monthly_events` each month. |
| Inpatient death | [`clinosim/simulator/_dispatch.py`](../../simulator/_dispatch.py), [`phases/_readmission.py`](../../simulator/phases/_readmission.py) | `record_hospital_death` for stays that end in death. |
| Perinatal | [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py) | `register_newborn` at delivery; sets `enrollment_start` to the day after the birth-stay discharge. |
| Inpatient / discharge encounters | [`clinosim/simulator/{inpatient,discharge_gate,unknown_condition}.py`](../../simulator/) | Read `PersonRecord` + `HospitalizationSummary` fields (chronic conditions, prior hospitalizations, care-seeking threshold, lifestyle). |
| Enumeration / CLI single-encounter driver | [`clinosim/simulator/enumerate.py`](../../simulator/enumerate.py), [`cli_test_encounter.py`](../../simulator/cli_test_encounter.py) | Build `PersonRecord`s directly for forced / smoke cases (no `PopulationRegistry`). |
| Body measurements / weight-based dosing | [`clinosim/modules/output/fhir_r4/labs/anthropometrics.py`](../output/fhir_r4/labs/anthropometrics.py), [`clinosim/simulator/emergency.py`](../../simulator/emergency.py) | `encounter_anthropometrics` for the body-measurement Observations; `encounter_weight_kg` for a child's ED dose. |
| Pediatric integration | [`clinosim/modules/pediatric/calendar.py`](../pediatric/calendar.py) | Called by `generate_healthcare_calendar` to append pediatric visits per (person, year). |

## Testing

```bash
pytest tests/unit -k population -q
pytest tests/integration -k population -q
```

Individual files:

- [`tests/unit/modules/population/test_population_types.py`](../../../tests/unit/modules/population/test_population_types.py)
  — dataclass shape.
- [`tests/unit/modules/population/test_population_demographics.py`](../../../tests/unit/modules/population/test_population_demographics.py)
  — demographic sampler invariants.
- [`tests/unit/modules/population/test_population_engine_sampling.py`](../../../tests/unit/modules/population/test_population_engine_sampling.py)
  — chronic prevalence + baseline vitals sampling.
- [`tests/unit/modules/population/test_population_minor_smoking_alcohol_gate.py`](../../../tests/unit/modules/population/test_population_minor_smoking_alcohol_gate.py)
  — `LEGAL_ADULT_AGE` gate on smoking / alcohol sampling.
- [`tests/unit/modules/population/test_us_alcohol_use_disorder_share_4766.py`](../../../tests/unit/modules/population/test_us_alcohol_use_disorder_share_4766.py)
  — the US `heavy` drinker share equals the NSDUH 2024 alcohol use disorder prevalence by sex (Issue #4766).
- [`tests/unit/modules/population/test_us_obesity_and_smoking_shares_4773.py`](../../../tests/unit/modules/population/test_us_obesity_and_smoking_shares_4773.py)
  — the US BMI distribution gives the NHANES 2021-2023 obesity prevalence and the `current` smoking share the NHIS 2022 rate, by sex (Issue #4773).
- [`tests/unit/modules/population/test_population_occupation_age_gate.py`](../../../tests/unit/modules/population/test_population_occupation_age_gate.py)
  — developmental-stage occupation labels for minors
  (`_sample_occupation` age brackets).
- [`tests/unit/simulator/test_cli_population_no_sentinel.py`](../../../tests/unit/simulator/test_cli_population_no_sentinel.py)
  — CLI ensures no sentinel leakage.
- [`tests/integration/test_population_severity_source.py`](../../../tests/integration/test_population_severity_source.py)
  — severity sampled via `clinosim.modules.disease.severity`, not
  hard-coded here.
- [`tests/integration/test_bug_d_explicit_population.py`](../../../tests/integration/test_bug_d_explicit_population.py)
  — explicit-population regression guard.
- [`tests/unit/modules/population/test_death_record_2166.py`](../../../tests/unit/modules/population/test_death_record_2166.py)
  — `record_death` / `is_alive` / `vital_status` death bookkeeping.
- [`tests/unit/modules/population/test_forward_mortality_2167.py`](../../../tests/unit/modules/population/test_forward_mortality_2167.py)
  — forward community-mortality draw in `advance_population`.
- [`tests/unit/modules/immunization/test_newborn_enrollment_2168.py`](../../../tests/unit/modules/immunization/test_newborn_enrollment_2168.py)
  — newborn enrollment at birth-stay discharge.
- [`tests/integration/test_forward_loop_lifecycle_2169.py`](../../../tests/integration/test_forward_loop_lifecycle_2169.py)
  — forward-loop lifecycle invariants (no encounter after death,
  newborn joins the population).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
