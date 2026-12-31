# population — Catchment Area Population & Life Events

## Purpose
Generate and maintain the population of the hospital's catchment area as households and individuals (Layer 1), and drive the year-by-year events of that population: aging, community deaths, acute-disease onsets, the calendar of chronic follow-up, screening, vaccination, pediatric, pregnancy and chemotherapy visits, and newborns. This module is the origin of all hospital encounters: no patient arrives without first existing in the population.

This page describes what the code does. The public API, the file list and the lifecycle summary are in [`README.md`](README.md); every constant is in `_household_thresholds.py`, `_population_thresholds.py`, `_population_workflow_thresholds.py`, the locale files under `clinosim/locale/` and `reference_data/`.

## Inputs
`generate_population(size, country, rng, start_date=None, demo=None)` takes the head count, the country, the random generator and the first day of the simulation window (the simulator passes the start of `time_range`; `None` takes the start of the default window of `SimulatorConfig`); the demographics come from `clinosim/locale/<country>/demographics.yaml` (age distribution, sex ratio, chronic prevalence, lifestyle, disease incidence and the other tables named below), names and addresses from the locale name and address files. The later functions take the registry, the year (and month) and a derived random generator.

## Outputs
- `PopulationRegistry` (`engine.py`): `households` (list of `Household`), `persons` (dict of `PersonRecord` by id) and `initial_person_ids`, the set of ids present at the end of initial generation (a person added later, such as a newborn, is not in it).
- `Household`: `household_id` (`HH-000001`, ...), `members`, `region` and `identity_latent` (the household latent the identity enricher uses for the correlation of insurance-card holding among members).
- `PersonRecord`, `HospitalizationSummary` and `LifeEvent` (`clinosim/types/population.py`).
- Lists of `LifeEvent` from `generate_monthly_events` and `generate_healthcare_calendar`.

## Dependencies
- `locale` loaders (demographics, names, addresses, chronic follow-up, perinatal, chemotherapy regimens, life table, mortality SMR, single-gene diseases), `disease` (`load_disease_protocol`, `sample_severity`), `pediatric` (`generate_pediatric_events`), `immunization` (flu-vaccine rules), `encounter` (screening schedules), `longitudinal` (`initial_snapshot`, `advance_one_year`), `allergy` and `identity` (allergy drift, newborn identity).
- The module imports neither `healthcare_system` nor `facility`: the catchment size is the `size` argument of the run.

---

## Initial population

### Households and persons

Households are the unit of generation. Households open in order until `size` persons exist: `n_households = size / average_household_size` (the demographics value, default 2.5) is only a starting estimate. For each household the generator draws, in this order, an address (shared by members), a landline (with the locale's household landline probability), a household surname, and a size from `(1, 2, 2, 3, 3, 4)` (so 1 to 4 members, weighted towards 2 and 3). Person ids are `POP-000001`, ... in generation order. No household type (single elderly, nuclear family, three-generation and so on) is modelled: a household is a set of 1 to 4 persons whose ages and sexes are drawn independently. Members share the address and landline; the surname rule of the country decides whether members share the household surname.

### Person draw order

`_generate_person` draws from the one master generator in this fixed order: age, sex, date of birth, blood type, BMI, lifestyle (smoking and alcohol), given name, surname, chronic conditions, care-seeking threshold, mobile phone, occupation, race, ethnicity; then the single-gene status, CKD below 60 and the longitudinal initialisation. A change to the order or the number of draws shifts every later person.

- **Age and sex**: an age band from `age_distribution` (the input target is the general census population, not the emitted patient cohort, see the README), a uniform integer age in the band, the male probability from `sex_ratio` (an optional age-conditional table, else a single value). The date of birth is a uniform month and day placed so that the age on the start date is exactly the drawn age (the birthday year is `start.year - age` when that month and day is on or before the start's month and day, otherwise one year earlier; a 29 February birthday in a year without one becomes 28 February). An age-0 person is therefore born in the twelve months up to the start, so every initial-cohort person is already born at the start. The stored age is the age on the start date; it is not advanced during the run, so on a later event date it can lag the age from `birthDate` by one year.
- **Blood type** from the locale's distribution; **Rh factor** is derived from `sha256(person_id + country salt)`, not drawn.
- **BMI**: `Normal(mean, std)` of `demographics.yaml` `physiology.bmi.<M|F>` clamped to `physiology.bmi.clamp`; a child below the pediatric age (18) uses the growth-chart mean and SD for the country, sex and age (`pediatric_anthropometry`). The height is not stored on the person (the patient activator draws it).
- **Lifestyle**: smoking and alcohol are drawn from the sex-specific `lifestyle_distribution` for a person aged 20 or more (`LEGAL_ADULT_AGE`); a younger person is `never` / `none` with no draw.
- **Names, phone, occupation**: a sex-appropriate given name and a surname by the country's naming rule; a mobile phone for age 15 and over (`MOBILE_PHONE_MIN_AGE`); an occupation from `occupation_distribution`, with developmental-stage labels for a minor (`infant` below 3, `preschool` 3-5, `elementary_student` 6-11, `middle_school_student` 12-14, `high_school_student` 15-17, `retired` from 65).
- **Care-seeking threshold**: `Normal(mean, sd)` with the mean from the locale `care_seeking` table by age band and `threshold_sd` (default 0.12), clamped to 0.05-0.90. A person seeks hospital care for an event when the event's severity exceeds the threshold.
- **Race and ethnicity** are drawn once from the locale distributions (empty where the locale has none) and stored on the person.

### Chronic conditions

Each code of `chronic_prevalence` is drawn as a Bernoulli trial against a marginal-preserving probability (see "Marginal-preserving prevalence" in the README): `min(1, base_prevalence / E[compound multiplier] * comorbidity multiplier * lifestyle multiplier)`, with the multipliers from `comorbidity_correlations` (earlier drawn codes raise later codes) and `lifestyle_risk_multipliers` (BMI class, smoking). A code may be restricted to one sex, or use the `by_sex` form with an opposite-sex augmentation. After the draws: the depression mutex (`condition_mutex.yaml`: F31 drops F32 and F33, F33 drops F32) is applied; a current smoker gets `F17.210` and a heavy drinker `F10.20` (no draw); no E66 problem is coded here (the `e66_bmi` enricher codes obesity at a documented rate). Single-gene diseases get a carrier status (`single_gene_inheritance`, affected persons receive the disease code), and CKD below age 60 is assigned from `ckd_under60_prevalence.yaml`. Japanese CKD (`N18`) follows the diagnosed prevalence of the MHLW Patient Survey 2023 table 159 (0.34 / 0.97 / 1.35 % at ages 40-59 / 60-69 / 70 and over), which holds the dialysis patients, so Japan has its own starting stage mix with a large `CKD G5` share (`locale/jp/stage_initial_distribution.yaml`); the stage model owns the stages, the locale owns the rates, including the yearly CKD onset rate (`locale/jp/chronic_onset_rates.yaml`, 0.015 % a year at ages 18-59 instead of the shared 0.2 %). US CKD likewise follows the diagnosed prevalence (NHIS 2018 2.4 % of adults, at the age shape of the CDC prevalence: 1.0 / 2.0 / 5.0 % at ages 18-39 / 40-59 / 60+), with its own starting stage mix (`locale/us/stage_initial_distribution.yaml`) and onset rate (`locale/us/chronic_onset_rates.yaml`, 0.05 % a year at ages 18-59), Issue #5069. The longitudinal history is seeded in the year of `start_date` (an adult's BMI latent starts at the person's BMI).

### Person record

The Layer 1 record is `clinosim/types/population.py::PersonRecord` (re-exported by `clinosim.modules.population`):

```python
@dataclass
class PersonRecord:
    # Identity / demographics
    person_id: str
    household_id: str
    age: int
    sex: str                               # "M" | "F"
    date_of_birth: date
    family_name: str = ""
    given_name: str = ""
    phonetic: str | None = None
    blood_type: str = "A"                  # "A" | "B" | "O" | "AB"
    rh_factor: str = "+"                   # "+" | "-"
    race: str = ""                         # US only; "" when unassigned
    ethnicity: str = ""
    # Address and contact (household level)
    postal_code: str = ""
    state: str = ""
    city: str = ""
    address_line: str = ""
    phone_home: str = ""
    phone_mobile: str = ""
    guardian_contact_name: str = ""        # newborn: the mother as guardian contact
    guardian_contact_phone: str = ""
    guardian_contact_relationship: str = ""
    guardian_contact_sex: str = ""         # newborn: the mother's sex / v3-RoleCode / name parts (Issue #3599)
    guardian_contact_role: str = ""
    guardian_contact_family_name: str = ""
    guardian_contact_given_name: str = ""
    emergency_contact_name: str = ""       # adult: chosen at the first adult activation, reused after
    emergency_contact_relationship: str = ""
    emergency_contact_sex: str = ""        # the contact's sex, specific v3-RoleCode and name parts (Issue #3599)
    emergency_contact_role: str = ""
    emergency_contact_family_name: str = ""
    emergency_contact_given_name: str = ""
    marital_status: str = ""               # adult: drawn at the first adult activation from locale marital_status.yaml, reused after
    # Health summary
    chronic_conditions: list[str]          # ICD codes only
    chronic_tracked_from: int | None = None   # first simulated year the aging step ran
    chronic_first_year: dict[str, int]     # code → first simulated year it was held
    current_medications: list[HomeMedication]
    occupation: str = "other"
    bmi: float = 22.0
    smoking_status: str = "never"          # "never" | "former" | "current"
    alcohol_use: str = "none"              # "none" | "social" | "heavy"
    allergies: list[Allergy] | None = None # None = allergy enricher not run yet
    atopic_predisposition: float = 1.0
    carrier_status: dict[str, str]         # single-gene ICD → "normal" | "carrier" | "affected"
    longitudinal_history: list[YearSnapshot]
    state_periods: list[TemporalStatePeriod]  # e.g. state_type="pregnancy"
    chronic_onset: dict[str, date]         # code → the one onset date every record of the person shows
    held_medications: list[HeldMedication] # home medications a disease protocol held at a discharge
    maintenance_dialysis: bool = False     # CKD G5 person on maintenance dialysis (sticky)
    # Vital status / enrollment
    date_of_death: date | None = None      # written only by record_death()
    death_place: str | None = None         # "hospital" | "community"
    death_datetime: datetime | None = None # time of an in-hospital death (expired discharge); None if known by date alone
    enrollment_start: date | None = None      # newborn: day after birth-stay discharge
    # Healthcare engagement / hospital history
    care_seeking_threshold: float = 0.3
    has_visited_hospital: bool = False
    visit_count: int = 0
    last_discharge_date: date | None = None
    last_encounter_id: str | None = None
    last_disease_id: str | None = None
    hospitalization_history: list[HospitalizationSummary]
    identity: IdentityTimeline | None = None
    visit_ledger: OutpatientVisitLedger    # outpatient bookkeeping shared across yearly profiles

    # Derived / methods
    is_alive -> bool                       # read-only property: date_of_death is None
    def record_death(self, when: date, place: str, at: datetime | None = None) -> None   # earliest death wins
    def is_alive_at(self, when: date) -> bool
    def in_population_at(self, when: date) -> bool           # alive and enrolled
    def in_population_during(self, start: date, end: date) -> bool
    def note_chronic_conditions(self, year: int) -> None     # fills chronic_first_year
    def get_active_state(...), has_active_state(...), state_history(...)
```


`PersonRecord` has no employment status, insurance type or health literacy (those live on the Layer 2 `PatientProfile`; insurance lives in `identity`), and pregnancy is a `TemporalStatePeriod` in `state_periods`, not a separate state object.

---

## The simulated years

The forward loop (`clinosim/simulator/phases/_forward_loop.py`) calls the functions below; the README "Population lifecycle (as implemented)" gives the order of the loop.

### Year boundary (`aging.advance_population`)

For every person alive on 1 January, from that person's own child generator of the year's life-event stream: one community-death draw over the part of the year in the simulation window, the stroke-sequela promotion and the allergy drift, and the longitudinal step (`advance_one_year`: chronic onset and stage progression, using the comorbidity progression multipliers). The first yearly pass records `chronic_tracked_from` and `chronic_first_year`.

### Community mortality (`mortality.py`)

The annual probability of a community death is `q = qx(age, sex) * SMR_i / mean(SMR of the same age band and sex alive on 1 January) * community_death_share`, with `qx` from `locale/shared/actuarial_life_table.yaml` (5-year bands, by locale and sex; a locale without a block uses the US block), `SMR_i` the geometric mean of the person's condition SMRs from `condition_mortality_smr.yaml` (an adult at BMI 30 or more is given the obesity SMR from the measured BMI, not from the E66 problem), and `community_death_share` the part of all-cause deaths that happen outside this hospital's stays (per locale). The probability is capped at 0.95; for a partial year of exposure (the start of the window, a birth) it is `1 - (1 - q)^fraction` and the death day is uniform over the exposure. In-hospital deaths come from the inpatient simulator; both are recorded by `PersonRecord.record_death`, and the earliest death wins.

### Monthly events (`generate_monthly_events`)

For every person in the population on the 15th of the month (`is_in_population_at`), and for every entry of the locale `disease_incidence`. An entry with `event_type: elective_admission` (a scheduled admission) is not drawn here: `generate_elective_bookings(registry, year, month, master_seed, country, ...)` draws it by the same steps on a stream of its own per person, disease and month, and the forward loop books it two months ahead, so that the pre-operative visit before it can be held on its own day (Issue #5211).

1. skip the entry when it needs an inpatient ward the hospital lacks (`requires_inpatient_ward`) or a prerequisite condition (`prerequisite_condition`, any one of the listed codes) the person lacks;
2. the monthly rate is `age_rate / 100000 / 12`, where `age_rate` is the value of the highest `age_rates` band whose lower age the person has reached, times `sex_ratio_female` for a woman, times the month's `seasonal_modifiers`;
3. times the multiplier of every line of the entry's `risk_factors` that applies to the person, in the order written (a condition of the person vocabulary such as `ckd` or `obesity`, or one multiplier by the person's `occupation` or `smoking_status`; `docs/design-guides/decision-points-spec.md` §3), divided, when a line says `keeps_overall_rate: true`, by the mean product of such lines over the people of the same age band and sex, then times 1.5 when the person was hospitalised for the same disease before (`PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER`);
4. one `rng.random()` against the rate decides the event; the severity is sampled from the disease protocol (`sample_severity`);
5. the event requires hospital care when the disease is `always_hospitalize`, else when the severity exceeds the person's care-seeking threshold, multiplied by the age-band and flat threshold modifiers of the incidence entry.

An "unknown-cause" condition fires for persons of `unknown_conditions.min_age` (default 40) or more with probability `base_rate * (1 + (age - min_age) * age_factor)` (defaults 0.00008 and 0.005), with a pattern from the table and a `Beta(2, 3)` severity. Afterwards a known-disease event that requires hospital care becomes a `mixed` event with probability 0.18 for a person aged 70 or more with at least 2 chronic conditions (the defaults of the locale's `mixed_conditions` table). Emergency visits that are not admissions are drawn by the simulator's ED-slot phase, not here.

### Yearly healthcare calendar (`generate_healthcare_calendar`)

For each person in the population during the year, from a child generator of the year's calendar stream:

- pediatric visits (`pediatric.calendar.generate_pediatric_events`);
- the pregnancy lifecycle (below);
- chronic follow-up visits for a person with a condition that has a `chronic_followup` schedule: the shortest interval of the person's conditions (a country's own interval for a code, `locale/<cc>/chronic_followup_interval.yaml`, replaces the shared one; Japan sets 1 month for hypertension, diabetes, dyslipidemia and COPD and 2 months for heart failure, atrial fibrillation and coronary disease, Issues #5057 and #5062), at most 6 visits (`CHRONIC_VISITS_MAX_PER_YEAR`; Japan's file sets 12), the first in a random month from January up to the shorter of the interval and March;
- an annual health screening for ages 40-89 in April-October, with the locale's `annual_screening_participation`;
- flu vaccination in October-December for a person aged 65 or more or with 2 or more chronic conditions, at the immunization schedule's per-season coverage by age and sex (else `flu_vaccination_probability`, default 0.5), and only from the age the vaccine is licensed (6 months);
- colonoscopy and mammography screening by their protocols' `screening_schedule` (eligible age and sex, annual uptake, interval; the cycle phase of a person is a hash so a 10-yearly screening recurs in the same slot);
- diabetic retinopathy screening for a person with `E11.9`;
- the visits of a person with a fixed attribute (smoking cessation for a current smoker, an orthopedic injection for knee osteoarthritis);
- chemotherapy cycles for a cancer code with a regimen in `chemo_regimens.yaml`: the regimen is picked by a per-patient stream (`chemotherapy_regimen_seed`), so the calendar and the patient activator agree, and the cycles repeat at the regimen's interval from a random start, capped at `course_cycles` and at the cycles that fit in a year.

### Pregnancy lifecycle

For a woman aged 15-49 with no active pregnancy: a Bernoulli trial against the age-banded `annual_conception_rate` of `shared/perinatal.yaml` (country-specific). On conception the last menstrual period is a uniform day of the year, the due date is LMP + 280 days (`gestation_days`), and `resolve_pregnancy_outcome` decides delivery or abortion by the mother's age (`abortion.probability_by_age`; an abortion is induced with `induced_share_by_age`, discharge diagnosis `O04.5`, else spontaneous `O03.9`). An abortion is one event about 10 weeks after the LMP (70 days, plus or minus 14) and closes the period as `aborted`. A delivery opens a `TemporalStatePeriod(state_type="pregnancy")` with the planned delivery date (due date plus a jitter of -7 to +7 days) and the complications drawn from `complications.bernoulli_draws`. In each year of the pregnancy the calendar emits prenatal visits at 12, 24 and 36 weeks, and in the year of the planned delivery the delivery and two postpartum visits (7 and 28 days after); the period then closes as `delivered`. A woman with an active pregnancy draws nothing for conception.

### Death, newborns and enrollment

- **Death** is recorded once per person (`record_death`, place `hospital` or `community`); an in-hospital death keeps its time. The rules for a death date that falls inside a stay, or after the end of the window, are in the README.
- **Newborns**: `newborn.register_newborn` promotes the delivery-side newborn profile to a `PersonRecord` in the mother's household; blood type and Rh factor are inherited from the parents (`inheritance.py`), single-gene status from the parents (`single_gene_inheritance.py`), the care-seeking threshold and the birth-year death draw come from the delivery's generator (`person_init.py`). The newborn is enrolled the day after the birth-stay discharge (`enrollment_start`).
- Migration (move-in, move-out) is not modelled.

---

## Not implemented

The earlier design of this page described several things that the code does not have:

- Household types (single elderly, couple, nuclear family, three-generation, single parent and the like) with their proportions, and within-household correlation of risk factors, infections or health literacy. Households are 1 to 4 independently drawn persons.
- Catchment sizing by hospital scale: the population size is the `size` argument.
- `CareSeekingDecision`, `ReferralContext`, `TransientVisitor`, habitual hospital visiting, referral-pathway probabilities, visit-time constraint delays and the self-care escalation model. The only care-seeking rule is "the severity exceeds the person's threshold" in the monthly events; the region, distance and primary-care clinic of a household are not stored.
- Household-level life events (a spouse's death, a birth as a household change) and the `disease.get_monthly_incidence` function: incidence comes from the locale `demographics.yaml`.
- Historical record seeding (prior hospital history at the start) and a pre-sampled community death date for the whole window: community deaths are drawn year by year.
- Fields of the original person record that `PersonRecord` does not have: `employment_status`, `insurance_type`, `health_literacy`, `cause_of_death`, `pregnancy_state`, `checkup_compliance`, `checkup_type`, `primary_care_clinic_id`, `visit_time_constraint`, `last_visit_date`, `active_patient_record_id`.
