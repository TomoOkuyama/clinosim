# clinosim Module Map

A single-page overview of clinosim's **41 modules** (counting rule:
top-level packages under `clinosim/modules/`; non-package files like
`_shared.py` excluded, and `nursing_assignment` shares
`clinosim/modules/nursing/` with the observation-layer nursing
flowsheet enricher). Read this first if you are new to the project.

**Per-module deep dives**: every module ships its own `README.md` +
`README.ja.md` following the canonical 11-section structure
(Purpose / Scope / Public API / Determinism / Dependencies /
Constants and configuration / Directory contents / Enricher wiring /
Output surfaces / Testing / Ownership) — see the module index at
[`clinosim/modules/README.md`](clinosim/modules/README.md).

## How to read this document

| Goal | Read |
|---|---|
| First time here | top to bottom |
| Find a specific module | "Module inventory" table |
| Change existing code | "Typical change impact" |
| Add a new module | [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md) + [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md) |
| Choose how to verify a PR | [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md) "PR verification guide" |

## TL;DR

clinosim is a population-driven, physiology-based synthetic EHR data
simulator, organized into **41 themed modules** (packages under
`clinosim/modules/`) across four layers:

1. **Foundation** — `clinosim/codes/` + `clinosim/locale/` +
   `clinosim/types/` (they import no domain module and no simulator; the foundation packages do import each other: `codes`, `locale` and `types` use `countries` and `country_profile`, and `codes` and `locale` use each other).
2. **Simulation** — physiology → observation → order →
   clinical_course → encounter / patient activation.
3. **Enrichment** — POST_POPULATION / POST_ENCOUNTER / POST_RECORDS
   passes registered in `clinosim/simulator/enrichers.py`.
4. **Output** — `clinosim/modules/output/` adapters consume CIF and
   emit FHIR R4 Bulk Data NDJSON, CIF-JSON, or CSV.

Data flow: `population → patient activation → encounter loop →
enrichers → CIF (canonical intermediate format) → output adapter`.

**Project goal**: convert CIF data into **FHIR R4 + JP Core compliant**
output while preserving clinical realism and JP localisation quality.
The AD-60 audit framework (six registered per-module plug-ins today:
`antibiotic`, `document`, `hai`, `imaging`, `order`, `triage`; plus a
stand-alone `drug_safety` audit helper that is not registered) is the
load-bearing verification gate that protects this goal.

## Layered architecture

```
┌─ Foundation (no modules / simulator imports) ────────────┐
│  clinosim/codes/       international code systems        │
│  clinosim/locale/      country-specific data             │
│  clinosim/types/       shared data types                 │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Simulation (physiology-driven) ─────────────────────────┐
│  physiology   patient state + lab/vital derivation       │
│  observation  result generation (panels, microbiology,   │
│               nursing scores)                            │
│  order        lab/medication/imaging order placement     │
│  clinical_course  daily evolution + complications        │
│  diagnosis    Bayesian differential diagnosis            │
│  procedure    surgical + bedside procedures + rehab      │
│  encounter    inpatient/ED/outpatient YAML protocols     │
│  disease      36 disease YAML protocols                  │
│  renal        antibiotic renal dose bands + AKI + RRT    │
│  critical_care  oxygen course + ICU escalation           │
│  drug_safety  contraindication gate + substitution       │
│  longitudinal year-indexed chronic trajectories          │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Population & activation ────────────────────────────────┐
│  population   demographics + life events + mortality     │
│  patient      Layer 1 → Layer 2 activation               │
│  identity     insurance + national ID (default on)       │
│  pediatric    pediatric encounter emission               │
│  staff        roster + practitioner assignment           │
│  facility     hospital operational state + queueing      │
│  healthcare_system  country-scoped operational params    │
│  family_history  first-degree relative disease history   │
│  sdoh         smoking + alcohol reference (data-only)    │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Enrichment ─────────────────────────────────────────────┐
│  POST_POPULATION stage (per-patient, post-demographics): │
│  allergy(10)      15% overall + category-weighted allergen│
│  identity(10)     insurance + national ID (JP opt-out)   │
│  metabolic(15-18) E66 / E88.81 / K76.0 / G47.30 from BMI │
│                                                          │
│  POST_ENCOUNTER stage (per-encounter, post-loop):        │
│  device(70)       CVC / catheter / ventilator placement  │
│  prophylaxis(75)  DVT/VTE chemoprophylaxis (stay ≥ 48 h) │
│  hai(80)          CLABSI / CAUTI / VAP + WBC/CRP lift    │
│  antibiotic(85)   HAI empirical + narrow de-escalation   │
│  imaging(90)      ImagingStudy metadata chain (AD-62)    │
│  newborn(90)      birth-admission workup (Vit K, screens)│
│  discontinue_flip(91)  DISCONTINUE marker → STOPPED      │
│  supersede_orders(91)  superseded / discharge → closed   │
│  triage(93)       JTAS/ESI level + arrival_mode (ED-only)│
│  lab_derived_dx(94)  KDIGO-3 Cr → N17.9 working dx       │
│  nursing_assignment(94)   primary nurse                  │
│  document(95)     ClinicalDocument stubs + ClinicalImpression│
│                                                          │
│  POST_RECORDS stage (cross-record, post-all):            │
│  nursing(20)      NEWS2 / GCS / Braden / Morse           │
│                   (this is observation-layer nursing_flowsheets,│
│                   NOT nursing_assignment)                │
│  immunization(30) CVX vaccine history                    │
│  family_history(40) first-degree relative history        │
│  code_status(50)  DNR / Full Code resuscitation status   │
│  resuscitation(55) CPR + epinephrine of a full-code death│
│  care_level(60)   JP 要介護度 (JP only)                  │
│  medication_monitoring(65) chronic-med → labs            │
│  health_checkup(70) JP 事業者健診 (JP only, opt-in)      │
│  stage_refresh(900) chronic stages from the latest labs  │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Output ─────────────────────────────────────────────────┐
│  output       CIF → FHIR R4 NDJSON / CSV adapters        │
│  llm_service  optional narrative generation (Stage 2)    │
│  validator    realism benchmarks + consistency checks    │
└──────────────────────────────────────────────────────────┘
```

## Module inventory

41 modules total (top-level packages under `clinosim/modules/`; the
table below additionally lists the `codes` / `locale` foundation
packages). Every entry links to the per-module README (which follows
the canonical 11-section structure).

| Module | Role | Layer | Sub-seed | Enricher stage / order |
|---|---|---|---|---|
| [codes](clinosim/codes/) | international code lookup (LOINC/SNOMED/ICD/RxNorm/JLAC10/CVX/JJ1017 K-code) | foundation | — | — |
| [locale](clinosim/locale/) | country-specific data (names / addresses / reference ranges / code_mapping) | foundation | — | — |
| [physiology](clinosim/modules/physiology/README.md) | multi-variable physiology state + lab/vital derivation | simulation | — (uses caller RNG) | — |
| [observation](clinosim/modules/observation/README.md) | lab / vital / microbiology + nursing flowsheet (NEWS2/GCS/Braden/Morse) | simulation | nursing `0x4E55` (shared) | POST_RECORDS 20 (`nursing`) |
| [order](clinosim/modules/order/README.md) | lab / medication / imaging order placement + AD-60 audit | simulation | — | POST_ENCOUNTER 91 (`discontinue_flip` + `supersede_orders`) + audit registered |
| [renal](clinosim/modules/renal/README.md) | antibiotic renal dose bands + AKI response + renal replacement | simulation | — (RNG-free) | — |
| [critical_care](clinosim/modules/critical_care/README.md) | oxygen course + ICU step-down + airway / shock / ICU escalation predicates | simulation | — (RNG-free) | — |
| [clinical_course](clinosim/modules/clinical_course/README.md) | trajectory archetype + daily `StateChangeDirective` | simulation | — (uses caller RNG) | — |
| [diagnosis](clinosim/modules/diagnosis/README.md) | Bayesian differential + non-specific codes | simulation | — | POST_ENCOUNTER 94 (`lab_derived_dx`, RNG-free) |
| [procedure](clinosim/modules/procedure/README.md) | surgery + bedside + rehab generation | simulation | — (uses caller RNG) | — |
| [encounter](clinosim/modules/encounter/README.md) | encounter registry (48 YAML) + inpatient daily-cycle timeline | simulation | — | — |
| [disease](clinosim/modules/disease/README.md) | disease registry (36 YAML) + severity + acuity + drug-vocabulary | simulation | — | — |
| [longitudinal](clinosim/modules/longitudinal/README.md) | year-indexed trajectory engine (AR(1) HbA1c / Markov stage ladders / event firing: chronic evolution) | simulation | — (uses caller RNG per `advance_one_year`) | POST_RECORDS 900 (`stage_refresh`: chronic stages restated from the latest labs, no random draw) |
| [population](clinosim/modules/population/README.md) | demographics + life events (Layer 1) + annual aging / community mortality (`aging.advance_population` + `mortality.py`; the former `natural_death` module is part of `population`) | population | — (pipeline head) | — |
| [patient](clinosim/modules/patient/README.md) | Layer 1 → Layer 2 activation + chronic meds | population | — (caller-owned cache) | — |
| [identity](clinosim/modules/identity/README.md) | insurance + national ID (on by default; JP can opt out with `--no-jp-insurance`) | population | `540054` (decimal, grandfathered) | POST_POPULATION 10 (JP opt-out) |
| [pediatric](clinosim/modules/pediatric/README.md) | pediatric encounter emission | population | — (population calendar hook) | — |
| [staff](clinosim/modules/staff/README.md) | roster + `assign_staff` per-event dispatch | population | — (uses caller RNG) | — |
| [facility](clinosim/modules/facility/README.md) | hospital operational state + M/M/1-style queueing | population | — | — |
| [healthcare_system](clinosim/modules/healthcare_system/README.md) | country-config loader (leaf) | population | — | — |
| [metabolic](clinosim/modules/metabolic/README.md) | BMI-derived chronic conditions (E66 obesity / E88.81 syndrome / K76.0 NAFLD / G47.30 OSA) | enrichment | `0x4D45` ("ME") | POST_POPULATION 15-18 (4 axes) |
| [family_history](clinosim/modules/family_history/README.md) | first-degree relative disease history | enrichment | `0x4648` ("FH") | POST_RECORDS 40 |
| [sdoh](clinosim/modules/sdoh/README.md) | smoking + alcohol SNOMED reference (data-only) | enrichment | — | — |
| [allergy](clinosim/modules/allergy/README.md) | SNOMED-coded allergy sampling (15% overall gate) | enrichment | `0x414C` ("AL") | POST_POPULATION 10 |
| [device](clinosim/modules/device/README.md) | ICU device placement | enrichment | `0x4445` ("DE") | POST_ENCOUNTER 70 |
| [hai](clinosim/modules/hai/README.md) | CLABSI / CAUTI / VAP + WBC/CRP lift + AD-60 audit | enrichment | `0x4841` ("HA") | POST_ENCOUNTER 80 |
| [antibiotic](clinosim/modules/antibiotic/README.md) | HAI empirical + narrow ladder + AD-60 audit | enrichment | `0x4142` ("AB") | POST_ENCOUNTER 85 |
| [imaging](clinosim/modules/imaging/README.md) | ImagingStudy metadata chain + AD-60 audit (AD-62) | enrichment | `0x4947` ("IG") | POST_ENCOUNTER 90 |
| [triage](clinosim/modules/triage/README.md) | JTAS / ESI triage sampling + AD-60 audit (ED-only, AD-64) | enrichment | `0x5452` ("TR") | POST_ENCOUNTER 93 |
| [newborn](clinosim/modules/newborn/README.md) | birth-admission clinical workup (Vitamin K, newborn screens) | enrichment | `0x4E42` ("NB") | POST_ENCOUNTER 90 |
| [nursing](clinosim/modules/nursing/README.md) (`nursing_assignment`) | primary nurse assignment (inpatient/ICU/rehab; AD-64) | enrichment | `0x4E55` ("NU") | POST_ENCOUNTER 94 |
| [document](clinosim/modules/document/README.md) | stub emission + AD-60 audit + Stage 2 narrative subpackage | enrichment | `0x444F` ("DO") | POST_ENCOUNTER 95 |
| [immunization](clinosim/modules/immunization/README.md) | CVX adult vaccine history | enrichment | `0x494D` ("IM") | POST_RECORDS 30 |
| [code_status](clinosim/modules/code_status/README.md) | DNR / Full Code SNOMED resuscitation status | enrichment | `0x4353` ("CS") | POST_RECORDS 50 |
| [resuscitation](clinosim/modules/resuscitation/README.md) | CPR procedure + epinephrine doses ending a full-code in-hospital death | enrichment | `0x5253` ("RS") | POST_RECORDS 55 |
| [care_level](clinosim/modules/care_level/README.md) | JP 要介護度 (JP only) | enrichment | `0x434C` ("CL") | POST_RECORDS 60 (JP-gated) |
| [monitoring](clinosim/modules/monitoring/README.md) | chronic-med → monitoring labs | enrichment | `0x4D4D` ("MM") | POST_RECORDS 65 |
| [health_checkup](clinosim/modules/health_checkup/README.md) | JP 事業者健診 (JP-only opt-in) | enrichment | `0x4843` ("HC") | POST_RECORDS 70 |
| [drug_safety](clinosim/modules/drug_safety/README.md) | class-based contraindication gate + alternative substitution | simulation (library) | — (deterministic lookup) | — (library, not an enricher) |
| [prophylaxis](clinosim/modules/prophylaxis/README.md) | DVT/VTE chemoprophylaxis for IMP ≥ 48 h | enrichment | `0x5052` ("PR") | POST_ENCOUNTER 75 |
| [output](clinosim/modules/output/README.md) | CIF → FHIR R4 NDJSON / CSV adapter registry | output | — | — |
| [llm_service](clinosim/modules/llm_service/README.md) | single LLM gateway (AD-11) for narrative Stage 2 | output | — | — |
| [validator](clinosim/modules/validator/README.md) | realism benchmarks + consistency checks | output | — | — |

Sub-seed offsets are the values in
[`clinosim/seeding.py`](clinosim/seeding.py) `ENRICHER_SEED_OFFSETS`.

## Dependency tree

The tree below is generated from the import graph with `python -m tests.unit.module_edges --tree`. It counts every import of a module: module level under `modules:`, in-function (lazy) imports under `lazy:`, foundation packages under `L0:` and every other `clinosim` package under `also:`. No module imports `simulator` any more (the boundary ratchet, `tests/unit/module_boundaries.py`, counts any that would return); the `audit` entries under `also:` are the AD-60 audit plug-in registration, which is not a dependency to declare in a README. The foundation packages at the end are counted by the same walk (the L0 files of the boundary ratchet). The `## Dependencies` section of every module README is checked against this graph by `tests/unit/docs/test_module_dependencies_declared.py`.

<!-- BEGIN GENERATED: python -m tests.unit.module_edges --tree -->
```
allergy/           └── lazy: population
                       L0: age_bands, codes, countries, datafiles, determinism, seeding, types
antibiotic/        └── modules: hai, observation, order, renal
                       L0: datafiles, determinism, types; also: audit, fired_counters
care_level/        └── (no other module)
                       L0: age_bands, country_profile, datafiles, determinism, seeding
clinical_course/   └── modules: critical_care, disease, drug_safety, observation, order, physiology, renal; lazy: prophylaxis
                       L0: age_bands, codes, countries, datafiles, locale, types; also: decision_log, fired_counters
code_status/       └── (no other module)
                       L0: age_bands, codes, countries, datafiles, determinism, seeding
critical_care/     └── modules: disease, observation, physiology
                       L0: datafiles, types; also: fired_counters
device/            └── modules: clinical_course, physiology; lazy: critical_care
                       L0: codes, datafiles, timeutil, types; also: fired_counters
diagnosis/         └── lazy: observation
                       L0: codes, datafiles, types; also: fired_counters
disease/           └── modules: clinical_course, order; lazy: physiology, renal
                       L0: codes, countries, country_profile, datafiles, locale, types; also: fired_counters
document/          └── modules: clinical_course, disease, drug_safety, encounter, llm_service, metabolic, observation, order, output, population, triage; lazy: health_checkup, imaging, immunization, longitudinal, newborn, nursing, pediatric, renal
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, reference_data, timeutil, types; also: audit, fired_counters
drug_safety/       └── modules: observation, order; lazy: allergy, disease, renal
                       L0: codes, countries, country_profile, datafiles, locale, types; also: fired_counters
encounter/         └── lazy: observation, population
                       L0: age_bands, codes, countries, country_profile, datafiles, locale, types; also: fired_counters
facility/          └── (no other module)
                       L0: datafiles
family_history/    └── (no other module)
                       L0: age_bands, countries, datafiles, determinism, seeding, types
hai/               └── modules: antibiotic, observation, physiology; lazy: clinical_course, device
                       L0: codes, datafiles, determinism, locale, seeding, types; also: audit, fired_counters, next_change
health_checkup/    └── modules: document, immunization, observation, physiology; lazy: order, patient, population
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, types; also: next_change
healthcare_system/ └── (no other module)
                       L0: country_profile, types
identity/          └── (no other module)
                       L0: age_bands, countries, country_profile, determinism, locale, seeding, types; also: fired_counters
imaging/           └── modules: output; lazy: clinical_course, disease, document
                       L0: codes, datafiles, determinism, locale, reference_data, seeding, types; also: audit
immunization/      └── modules: pediatric; lazy: document, encounter, observation, physiology, population, staff
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, seeding, types; also: next_change
llm_service/       └── lazy: document
                       L0: codes, datafiles, types
longitudinal/      └── modules: clinical_course; lazy: drug_safety, observation, patient, physiology, population, renal
                       L0: age_bands, codes, datafiles, determinism, locale, seeding, timeutil, types
metabolic/         └── modules: longitudinal, order, population; lazy: drug_safety
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, types; also: fired_counters
monitoring/        └── modules: immunization, observation, patient; lazy: physiology
                       L0: codes, datafiles, determinism, locale, seeding, types
newborn/           └── lazy: order, output
                       L0: codes, countries, datafiles, determinism, locale, seeding, timeutil, types
nursing/           └── lazy: staff
                       L0: datafiles, determinism, seeding, types
observation/       └── modules: disease, order, physiology; lazy: clinical_course
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, timeutil, types; also: fired_counters
order/             └── modules: disease, drug_safety, facility, imaging, observation, output, renal, staff; lazy: population
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, timeutil, types; also: audit, fired_counters, next_change
output/            └── modules: allergy, clinical_course, code_status, diagnosis, disease, document, identity, imaging, immunization, newborn, observation, order, patient, pediatric, population, sdoh, staff, triage; lazy: encounter, family_history
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, reference_data, timeutil, types; also: fired_counters, next_change
patient/           └── modules: population; lazy: disease, drug_safety, longitudinal, observation
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, seeding, timeutil, types; also: fired_counters
pediatric/         └── lazy: immunization, physiology, population
                       L0: age_bands, codes, datafiles, determinism
physiology/        └── modules: observation, order; lazy: longitudinal
                       L0: codes, countries, country_profile, datafiles, determinism, types; also: fired_counters
population/        └── modules: allergy, clinical_course, disease, encounter, immunization; lazy: identity, longitudinal, pediatric
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, seeding, types; also: fired_counters, next_change
procedure/         └── modules: disease, encounter; lazy: document, imaging
                       L0: codes, countries, datafiles, determinism, locale, types; also: fired_counters
prophylaxis/       └── modules: order; lazy: drug_safety, population, renal
                       L0: age_bands, codes, datafiles, locale, types; also: fired_counters
renal/             └── modules: observation, order, procedure; lazy: drug_safety, physiology, population
                       L0: age_bands, codes, countries, datafiles, locale, types; also: fired_counters
resuscitation/     └── lazy: code_status, order
                       L0: codes, datafiles, determinism, locale, seeding, types
sdoh/              └── (no other module)
                       L0: codes, datafiles
staff/             └── (no other module)
                       L0: country_profile, locale, seeding, types
triage/            └── modules: observation, physiology; lazy: disease, drug_safety, encounter, staff
                       L0: country_profile, datafiles, determinism, seeding, types; also: audit, fired_counters
validator/         └── modules: clinical_course, observation; lazy: disease, encounter, pediatric
                       L0: codes, countries, datafiles, types; also: fired_counters

foundation packages (the L0 files of the boundary ratchet):
age_bands/         └── datafiles, timeutil
codes/             └── , countries, country_profile, datafiles, locale
countries/__init__/└── country_profile, datafiles
country_profile/   └── codes, datafiles
locale/            └── codes, countries, country_profile, datafiles
log/               └── fired_counters
modules/_shared/   └── countries
reference_data/    └── datafiles
seeding/           └── determinism
types/             └── codes, country_profile
```
<!-- END GENERATED: python -m tests.unit.module_edges --tree -->

```
simulator/  (top-level orchestration)
  ├── population/       (Layer 1)
  ├── patient/          (Layer 2 activation)
  ├── encounter/        (ED/outpatient YAML)
  ├── disease/          (inpatient YAML)
  ├── physiology/       (state + directive application)
  ├── observation/      (labs / vitals)
  ├── order/            (orders / MAR + panel_grouping)
  ├── clinical_course/  (daily evolution)
  ├── diagnosis/        (working dx)
  ├── procedure/        (surgical / bedside / rehab)
  ├── staff/            (assignment)
  ├── facility/         (beds / wards / queueing)
  ├── enrichers.py      (POST_POPULATION + POST_ENCOUNTER + POST_RECORDS registrations)
  └── modules/output/   (CIF → FHIR / CSV)
```

## Typical call chains

### Chain 1: Population + patient activation

```
simulator/engine.py: run_beta()
  ↓ generate_population()      ─ population/engine.py
  ↓ run_stage(POST_POPULATION) ─ allergy_enricher() (order=10), assign_identities() (order=10, JP-gated), metabolic (15-18)
  ↓ run_forward_loop()         ─ simulator/phases/_forward_loop.py (one month at a time)
      ├── advance_population()        ─ population/aging.py (each January: aging + community mortality via population/mortality.py)
      ├── calendar_events_for_year()  ─ phases/_healthcare_calendar.py → population/engine.py generate_healthcare_calendar()
      ├── generate_monthly_events()   ─ population/engine.py (per month)
      ├── EDSlotSampler               ─ phases/_ed_slot.py (per-month ED slots)
      └── EventQueue dispatch → activate_patient()  ─ patient/activator.py (per person, exactly-once via cache)
            ├── derive_home_medications()  ─ locale/shared/chronic_medications.yaml
            └── PatientProfile populated (chronic_conditions, smoking_status, alcohol_use, …)
```

### Chain 2: Lab derivation (most-touched code path)

```
simulator/daily_loop.py: _run_daily_loop()   (ED, outpatient and unknown-condition visits and the monitoring enricher call the same helper)
  ↓ scenario_flags_from_protocol(protocol)             ─ physiology/engine.py
  ↓ medication_flags_from_context(patient, all_orders, admission_date, day)
                                                        ─ physiology/engine.py
  ↓ flags = {**scenario_flags, **medication_flags}
  ↓ patient_true_labs(state, patient, at, flags)        ─ observation/true_labs.py
      ↓ derive_lab_values(state, sex, age, **flags)     ─ physiology/engine.py
  ↓ noise / specimen draws from the stay's RNG          ─ simulator/lab_pipeline.py
  ↓ OrderResult populated → patient_record.lab_results
```

### Chain 3: FHIR export

```
CLI: clinosim export-fhir --cif-dir <cif-dir>   (or `simulate --format fhir-r4`)
  ↓ output/fhir_r4/builder.py: convert_cif_to_fhir()
  ↓ for each CIF patient:
    ↓ build BundleContext (record + country + roster + narrative merge)
    ↓ for each builder in _BUNDLE_BUILDERS:
        builder(ctx) → list[dict]  (FHIR resources)
    ↓ post_process pipeline (datetime → specimen → profile → populate → strip)
    ↓ write each resource to <ResourceType>.ndjson + sort by id
  ↓ manifest.json + _generator_metadata.json emitted
```

Adding a FHIR resource: register a new builder via
`register_bundle_builder()` (AD-56) — never edit `_BUNDLE_BUILDERS`
directly. See
[`clinosim/modules/output/fhir_r4/README.md`](clinosim/modules/output/fhir_r4/README.md).

## Typical change impact

| Change | Affects | Notes |
|---|---|---|
| Add scenario flag (`causes_X`) | `physiology.engine` + the 5 `patient_true_labs` call sites | Helper-mediated via `scenario_flags_from_protocol`; see [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.md) |
| Add medication-driven lab effect | `physiology.engine` + the 5 `patient_true_labs` call sites | Helper-mediated via `medication_flags_from_context`; see [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.md) |
| Add new code (LOINC/SNOMED/ICD/…) | `codes/data/<system>.yaml` (`en` + optional `ja`) | See [`clinosim/codes/README.md`](clinosim/codes/README.md) |
| Add new FHIR resource type | New builder file under `output/fhir_r4/<domain>/` + `register_bundle_builder()` | See [`clinosim/modules/output/fhir_r4/README.md`](clinosim/modules/output/fhir_r4/README.md) |
| Add new disease | New disease YAML + register in `locale/<country>/demographics.yaml` | See [`clinosim/modules/disease/README.md`](clinosim/modules/disease/README.md) |
| Add new module | Copy [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md); register per [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md) | Follow the canonical 11-section README structure |

> **Project goal: FHIR R4 / JP Core compliance + clinical coherence + JP
> language quality.** PR verification (byte-diff vs 3-axis DQR vs
> `clinosim audit run`) is documented in
> [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md)
> "PR verification guide".

## Adding a new module (5-step quick start)

1. **Decide Base vs opt-in Module** →
   [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md)
   "Decision: Base or Module?".
2. **Copy template** →
   [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md)
   to `clinosim/modules/<name>/README.md`; add `README.ja.md` mirror.
3. **Create files per canonical layout** → `__init__.py` +
   `engine.py` + `reference_data/*.yaml` +
   `_<name>_thresholds.py` when the module has any numeric scalar
   (lift rule of the documentation policy) + `audit.py` when the module ships an
   AD-60 audit plug-in.
4. **If enricher**: register the sub-seed offset in
   [`clinosim/seeding.py`](clinosim/seeding.py)
   `ENRICHER_SEED_OFFSETS` (16-bit hex-ASCII convention, e.g.
   `0x4142 = "AB"`) and add the `register_enricher(...)` call in
   `clinosim/simulator/enrichers.py`.
5. **Update this `MODULES.md`** inventory table with the new row.

## Where to read next

| Doc | Purpose |
|---|---|
| [`README.md`](README.md) / [`README.ja.md`](README.ja.md) | User-facing overview |
| [`AGENTS.md`](AGENTS.md) | AI-agent rules + project conventions (`CLAUDE.md` is a thin pointer to this file) |
| [`DESIGN.md`](DESIGN.md) | Landing pointer → `docs/architecture/` (design principles / architecture notes / ADR history) |
| [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.md) | Module-author playbook + PR verification guide |
| [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md) | Boilerplate for new module READMEs |
| [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.md) | Scenario / medication flag central reference |
| [`docs/roadmap.md`](docs/roadmap.md) | Roadmap (GitHub Issues board) |
| [`clinosim/modules/README.md`](clinosim/modules/README.md) | Module index (this file's per-module counterpart) |

Japanese counterpart: [`MODULES.ja.md`](MODULES.ja.md).
