# Data Generation Walkthrough — "how a patient record is born"

**Status:** Active (since 2026-07-06).
**Audience:** developers and implementation agents new to clinosim.
Traces **how the project assembles one patient record** end-to-end
with actual file names, function names, and data structures.
**Reading order:** `README.md` (index) →
`project-concept-and-design.md` (concept) → **this document** →
`implementation-rules.md` (invariants). Detailed HOW-TO lives in
`../CONTRIBUTING-modules.md`.

> In one sentence: **build a population → fire hospital-visit events
> from that population → simulate physiology, labs, procedures, and
> documents daily per visit into the intermediate representation
> CIF → build FHIR from CIF.**
> Every random draw is seed-derived and deterministic (same seed =
> identical output).

---

## 0. Three-stage CLI = three artefacts

Data generation splits into three independent CLI stages (AD-37).
Each stage reads only the previous stage's artefact.

```
clinosim simulate      →  CIF (structural)   cif/structural/patients/<enc>.json
        ↓                                    + cif/hospital.json / metadata.json
clinosim narrate       →  CIF (narrative)    cif/narratives/<version>/documents/<enc>/<doc>.json
        ↓
clinosim export-fhir   →  FHIR R4 NDJSON     fhir_r4/<ResourceType>.ndjson + manifest.json
```

- **Why three stages**: to make the narrative (natural-language
  interviews and progress notes) **swappable after the fact**. You
  can build narratives with the template first, later regenerate
  with `narrate --provider bedrock`, then rebuild FHIR with
  `export-fhir --narrative-version <id>` — each step runs
  independently (requirement 6).
- **CIF is the sole simulation output** (AD-17). FHIR / CSV adapters
  read only from CIF and never touch simulation internals.
- Other subcommands: `test-disease <id>` (single-disease debug
  generation with printed output) / `test-encounter` / `audit run`
  (4-axis verification) / `validate` / `regenerate-goldens` /
  `check-narratives` / `list-diseases` / `enumerate` / `diff` /
  `eval`.
- `clinosim generate` remains as a deprecated alias for
  `clinosim simulate`.

---

## 1. Stage 1 = `simulate`: population → events → encounter simulation → CIF

Entry point: `clinosim/simulator/engine.py:run_beta()`. It advances
through the following steps.

### 1a. Population generation (Layer 1) — `modules/population`

`generate_population(size, country, rng, start_date)` (`population/engine.py`)
builds the **catchment area's residents** in household units. The population is
built for the first day of the window (the start of `time_range`): the stored
age is the age on that day and the date of birth (`birthDate`) is placed to
match (Issue #5044). Each
`PersonRecord` (`types/population.py`) is lightweight: age, sex,
address, **chronic conditions (a list of ICD codes)**, BMI,
smoking / alcohol, care-seeking thresholds. The epidemiological data
(age distribution, chronic-condition prevalence, disease incidence
rate) is read from `locale/<country>/demographics.yaml` (no
epidemiology values hard-coded in code).

### 1b. The forward month loop and life events — `run_forward_loop` / `generate_monthly_events`

`run_beta` hands the months of `time_range` (default 1 year) to
`run_forward_loop` (`simulator/phases/_forward_loop.py`). **One
loop advances every phase month by month**; each month runs these
steps in order:

1. **Year boundary** (January, and the window's first month):
   `advance_population` (`population/aging.py`) runs the aging
   passes (stroke-sequela promotion, allergy drift), draws this
   year's **community deaths** forward (`population/mortality.py`:
   life-table `qx` × the person's chronic-condition SMR, normalised
   within age band × sex), and advances the longitudinal state
   (adult chronic onset). Then the year's healthcare calendar
   (§1b.2) is generated and queued.
2. **Monthly life events**: `generate_monthly_events(registry,
   year, month, rng, country,
   inpatient_departments=…)` (below); events that need the hospital
   are queued.
3. **ED visits**: the month's ED slots are drawn from the persons in
   the population that month. The volume is
   `ed_visit_not_admitted.rate_per_1000_person_years` in
   `locale/<country>/demographics.yaml` (JP 150, US 380), so it
   follows the population as it grows and shrinks.
4. **Dispatch**: queued events dated in the month are simulated in
   date order (admissions lead their day). Dispatch queues new
   events: an index admission or readmission queues its
   post-discharge follow-up, an index admission queues its
   readmission when one fires (and, after a qualifying home
   discharge, outpatient rehabilitation sessions), an elective
   admission, booked two months ahead, has its preoperative visit queued on its
   own day, and a **delivery registers a
   newborn**, who joins the population the day after the birth-stay
   discharge (`PersonRecord.enrollment_start`) and gets a rest-of-year
   calendar.

**Lifecycle.** Every death — in-hospital (recorded when the stay is
dispatched) or community — goes through
`PersonRecord.record_death(when, place)` (the earliest death wins;
`is_alive` is derived from it). Every event is gated on
`in_population_at(<event date>)` (alive and enrolled), so nobody has
an encounter after death, and a newborn takes part in everything
from enrollment on. All draws use event-keyed sub-RNGs
(`derive_phase_rng`), so dispatch order does not shift any event's
own randomness.

**Life events.** For each person in the population on the month's
event date, `generate_monthly_events` evaluates disease incidence
(rate × age × seasonality × lifestyle risk) and decides disease
onset via `rng.random() < rate` on the month's life-event stream. On onset:

- **Severity** is decided by
  `disease.severity.sample_severity(load_disease_protocol(disease_id), person, rng)`
  (AD-67). The disease YAML's `severity.distribution × modifiers`
  (adjusted for age and comorbidity) yields a category and a
  continuous score. ← **The single source of severity is the
  disease YAML** (the old `severity_beta` has been removed).
- **Whether hospitalisation is required** is decided from the
  continuous score and the care-seeking threshold
  (`severity > care_seeking_threshold`, scaled by the incidence
  entry's `hospitalization_threshold_modifier[_by_age]`; entries
  with `always_hospitalize` always admit).
- Emits a `LifeEvent` (`person_id` / `disease_id` / `event_date` /
  `severity` / `requires_hospital`).

"Patients are born from the population" — every patient starts as a
resident and becomes a hospital encounter only when an event
crosses the threshold. This is what keeps epidemiology correctly
scaled at the population level.

### 1b.2. Healthcare-calendar event firing — `generate_healthcare_calendar`

Acute disease events are population-wide (§1b). Alongside them,
`generate_healthcare_calendar(registry, year, country, rng)`
(`population/engine.py`) emits a separate stream of
**calendar-driven encounters** that a real patient sees regardless
of any acute onset — chronic-condition management visits, screening,
vaccinations, cycle-based chemotherapy, delivery. Each fires from
a **per-person independent RNG stream** so an edit to one person's
schedule cannot cascade into unrelated patients' timelines
(`rng.spawn(len(persons))`).

**Event catalog:**

| `event_type` | Fires for | Cadence source | Dispatch target |
|---|---|---|---|
| `chronic_visit` | Anyone with a chronic condition present in `locale/shared/chronic_followup.yaml` (29 chronic codes, plus the Z34 / Z39 pregnancy entries) + flu vaccination (age ≥ 65 or ≥ 2 chronic conditions, Oct-Dec, at the immunization schedule's per-season coverage for the person's age / sex, else the locale's `preventive_care.flu_vaccination_probability`) + diabetic retinopathy screening (persons with `E11.9`, 60 %/yr) | `follow_up_interval_months` per chronic entry (a country may set its own interval); capped at 6/year (Japan: 12) | `_simulate_outpatient_visit(visit_type="chronic_followup")` |
| `pediatric_visit` | Anyone with an active well-child schedule item (`modules/pediatric/calendar.py`) | Age-conditional per JP MHLW / US CDC well-child schedule | `_simulate_outpatient_visit(visit_type="pediatric_visit")` |
| `health_screening` | Age 40-89 (annual, gated by the locale's `preventive_care.annual_screening_participation`) + colonoscopy age 45-75 (due every 10 years, 65 % uptake in a due year) + female age 40-74 mammography (yearly, 40 % uptake) | Annual exam: population thresholds in `_population_workflow_thresholds`; colonoscopy / mammography: each protocol's `screening_schedule` (`modules/encounter/reference_data/colonoscopy_screening.yaml`, `mammography_screening.yaml`) | `_simulate_outpatient_visit(visit_type="health_screening")` |
| `chemo_visit` | Chronic-cancer carriers whose per-(patient, cancer_code) sub-RNG assigns an active regimen from `chemo_regimens.yaml` | `cycle_interval_days` per regimen (7 regimens, e.g. FOLFOX q14d / CarboPem q21d / Trastuzumab q3w / LHRH q28d), capped by `course_cycles` | `_simulate_outpatient_visit(visit_type="chemo_visit")` — emits Encounter + `chemotherapy_administration` Procedure |
| `chronic_visit` (`condition_type="prenatal_visit"`, `disease_id="Z34"`) | Women 15-49 with an active `TemporalStatePeriod(state_type="pregnancy")` | Gestational weeks 12 / 24 / 36 from LMP, from `perinatal.yaml::lifecycle.prenatal_visit_gestational_weeks` | `_simulate_outpatient_visit(visit_type="chronic_followup")` routed to `obstetrics_gynecology` via `_CHRONIC_DISEASE_SPECIALTY` |
| `delivery` | Women whose active pregnancy period's `planned_delivery_date` (EDD ± 7 d jitter) falls in the sim year — opened by an annual conception Bernoulli against `perinatal.yaml::lifecycle.annual_conception_rate.{jp,us}` | One event per delivered pregnancy period, drawn from the person's calendar stream | `simulator/perinatal.py::simulate_delivery_encounter` — emits IMP Encounter with `O80` (`O82` for a cesarean) admission dx / `Z37.0` discharge dx + delivery Procedure + newborn Patient chain |
| `chronic_visit` (`condition_type="postpartum"`, `disease_id="Z39"`) | Same delivered pregnancy periods | 7 d + 28 d after `delivery_date`, from `perinatal.yaml::lifecycle.postpartum_visit_offsets_days` | `_simulate_outpatient_visit(visit_type="chronic_followup")` routed to `obstetrics_gynecology` |
| `abortion` | Same lifecycle generator, when the per-mother-year abortion outcome roll succeeds (age-banded 15-19 40 % → 35-44 7 %) | Gestational week ~10 (LMP + 70 ± 14 d), closes the period with `outcome="aborted"` | `simulator/perinatal.py::simulate_abortion_encounter` — outpatient day-surgery, discharge dx `O03.9` / `O04.5` |
| `protocol_visit` | A current smoker aged 18 or more (`smoking_cessation`) and a person with `M17` (`orthopedic_injection`), one draw per person-year; the draw is a hash of the person, the protocol and the year (no random stream moves), and two injections are never closer than the protocol's `min_interval_days` (Issue #4679). A country may have its own yearly chance (`locale_annual_probability`, Issue #4694: smoking cessation in Japan). A held visit of a protocol with `follow_up` queues one return visit on a clinic day (Issue #4692) | The protocol's `condition_schedule` (`annual_probability`, `min_interval_days`, with the quoted source) in `modules/encounter/reference_data/<protocol>.yaml` | `_simulate_outpatient_visit(visit_type="protocol_visit")` with the protocol's own workup, drugs and procedures (`screening_visit_spec`); the first visit writes the protocol's `discharge_prescriptions` (`outpatient._protocol_visit_prescription`, Issue #4692: one of a nicotine patch or varenicline, and no varenicline in Japan while it could not be supplied; the return visit writes none); an inpatient stay replaces the visit like any clinic visit |
| `protocol_visit` (`preoperative_assessment`) | Not drawn by the calendar: an elective admission (`event_type: elective_admission`) is booked two months ahead by the forward loop (`generate_elective_bookings`), which queues the visit on its own day; for a disease whose protocol has `admission_route: elective`, one visit is held 14 to 30 days before the admission day, on the latest clinic day not after the drawn day; not held before the window start, inside a stay, or for a person not in the population that day (Issue #4681) | `preadmission_schedule` (`min_lead_days`, `max_lead_days`, `attendance`, with the quoted source) in `modules/encounter/reference_data/preoperative_assessment.yaml` | `simulator/phases/_preoperative.py::hold_preoperative_visit`, then the same dispatch as any `protocol_visit` with the protocol's own workup |

**Pregnancy is not a chronic condition.** Z34 is not appended to `chronic_conditions` (the sampling loop consumes the Bernoulli draw as a no-op to keep the rng cursor); instead the pregnancy-lifecycle generator opens a `TemporalStatePeriod(state_type="pregnancy")` on `PersonRecord.state_periods` on conception and closes it on delivery (or abortion). Cross-year pregnancies carry via `state_periods`; year N+1's generator call short-circuits the conception Bernoulli via `get_active_state`. See [`architecture-notes.md` §9](../architecture/architecture-notes.md) (AD-71).

**Randomness of the calendar events.** The pregnancy lifecycle draws from the person's own calendar stream (the `prng` that `generate_healthcare_calendar` spawns per person). The chemotherapy regimen and cycle offset are a per-(patient, cancer code) value (`chemotherapy_regimen_seed`), because the activator derives the same regimen again when it builds the patient.

Each kind of event has its own criteria in `generate_healthcare_calendar`.
Only the chronic follow-up visits need a condition listed in
`chronic_followup.yaml`; the pediatric and pregnancy-lifecycle events,
the annual screening, flu vaccination, colonoscopy and mammography are
drawn for every person who meets their age / sex criteria, and the
retinopathy screening and the chemotherapy cycles for persons with the
matching chronic condition.

Full schema + slice scope for the oncology + obstetric events:
[`../reference/oncology-obstetric-service-lines.md`](../reference/oncology-obstetric-service-lines.md).

### 1c. Patient hydration — `modules/patient`

Residents whose hospitalisation / visit fires are thickened by
`activate_patient(person, rng, demo)`
(`patient/activator.py`) from Layer 1 into Layer 2 `PatientProfile`:
height / weight, **chronic-condition staging** (`_generate_stage`:
CKD G3a, NYHA II, hypertension stage 2, …), **stage-derived
physiology parameters** (`STAGE_SEVERITY` maps stage → severity_score,
which drives baseline vitals and physiology — e.g. hypertension
stage 2 → high baseline blood pressure), routine
medications, allergies, baseline vitals.

### 1d. Encounter simulation (daily loop) — `simulator/inpatient.py` and siblings

Dispatch by visit type:
- **Inpatient**: `inpatient.py:_simulate_patient()` →
  `inpatient.py:_admit()` (the admission phase: steps 1-2 below, then the
  encounter, admission orders and procedures) →
  `daily_loop.py:_run_daily_loop()`.
- **ED**: `emergency.py`. **Outpatient**: `outpatient.py`.

The inpatient daily loop is the heart of the data. Roughly:

1. **Severity → course selection**: `event.severity` (continuous
   score) becomes mild / moderate / severe via `category_from_score`.
   `sample_archetype(severity, profile, rng, protocol_archetypes=…,
   protocol_modifiers=…, patient=…)`
   (`clinical_course/engine.py`) draws **that patient's course
   archetype** (smooth_recovery / dip_then_recovery / … /
   sudden_deterioration) from the disease YAML's `course_archetypes`
   (probabilities over the 6 canonical archetypes + adjustments
   from `archetype_modifiers` based on patient risk factors,
   AD-68).
2. **Initial physiological state**: `apply_disease_onset(state,
   severity, protocol.initial_state_impact, …)` reflects the
   disease onset into the physiology state
   (`inflammation_level` / `volume_status` / `perfusion_status` /
   `renal_function` / `cardiac_function` / …).
3. **Advance state daily**: `get_daily_directive(archetype, day, …)`
   interpolates the archetype's `trajectory` (per-state-variable
   daily deltas) and updates the state.
4. **Complications**: `evaluate_complications(day, state, patient,
   protocol.complications, …, severity=…)` evaluates the disease
   YAML's `complications` (incidence, risk factors, state_impact,
   actions). A complication whose `actions` include
   `["icu_transfer"]` fires and triggers ICU transfer, and one that
   declares `start_antibiotic` (or `start_broad_spectrum_antibiotic`)
   gets the first-line antibiotic of its empirical-regimen protocol at
   onset; one that declares `intubation` / `mechanical_ventilation`
   secures the airway at onset through the state-driven path
   (ventilator, ICU, procedure); the anticoagulation / acid-suppression
   treatment actions and the stop actions (hold an anticoagulant, stop
   an interacting NSAID) are executed too. Only the actions named in
   `modules/clinical_course/reference_data/complication_actions.yaml`
   run; any other action string is a clinical note.
5. **Orders / labs / vitals / meds**: physiology state drives
   `derive_lab_values` for lab values, vitals, and
   `place_admission_orders` / `place_daily_lab_orders`
   (panel-aware) / imaging (`place_imaging_orders`) / MAR
   generation.
6. **Discharge / death**: the sampled LOS (disease YAML
   `target_los`) and `outcome_benchmarks` (mortality) set the planned
   end. `discharge_gate.py` holds the state-based criteria, and the loop
   defers a discharge one day at a time while the patient is not
   ready: vasopressor or inotrope support on the last day or the
   observation day after it (`vasoactive_support.py`), AKI not
   recovering or a persisting fever (up to the `max_extension_days` of
   `aki_response.yaml`), or an AF ventricular rate not controlled
   (`observation/ventricular_rate.py`, up to the disease's maximum LOS). A stay that
   runs past `--end` (snapshot) is simulated whole and shown as in progress by
   the output view (AD-32). The loop also
   runs per-day rules such as the redraw of a hemolysed specimen, the
   vasopressor start and the ketoacidosis transition; see
   `simulator/README.md`.

Result: 1 patient = 1 `CIFPatientRecord`. **Scenario / severity /
course / complications / labs are all disease-YAML driven** — the
engine code hard-codes no clinical values.

### 1e. Enrichers (module extensions) — `simulator/enrichers.py`

Around the Base encounter simulation, **opt-in / always-on
modules** run in three stages:

- **POST_POPULATION** (after population generation, before
  simulation): `allergy(10)` / `identity(10)` (JP My Number /
  insurance) / `e66_bmi(15)` / `e88_81_syndrome(16)` /
  `k76_0_nafld(17)` / `g47_30_osa(18)`.
- **POST_ENCOUNTER** (right after one visit's daily loop, inside
  the encounter simulator): the clinical cascade. Order is fixed:
  `device(70) → prophylaxis(75) → hai(80) → antibiotic(85) →
  imaging(90) → newborn(90) → discontinue_flip(91) →
  supersede_orders(91) → triage(93) →
  lab_derived_dx(94) → nursing_assignment(94) → document(95)`
  (ties sort by name). Later stages read `extensions[X]` written by
  earlier ones (no HAI without a device, etc.).
- **POST_RECORDS** (after all patients are simulated): cross-record.
  `nursing(20)` flowsheet / `immunization(30)` /
  `family_history(40)` / `code_status(50)` / `resuscitation(55)` /
  `care_level(60)` / `medication_monitoring(65)` /
  `health_checkup(70)` / `stage_refresh(900)`.

Modules write only into `CIFPatientRecord.extensions[<module>]`
(new typed fields on core types are Base-only). Adding a module =
registering the enricher in the registry (the dispatch body is
never edited — AD-56).

### 1f. Writing CIF

Each patient's structural data is written immutably to
`cif/structural/patients/<encounter_id>.json`. At this point the
`document` module has emitted **only the `ClinicalDocument` stub**
(metadata + author + encounter binding, `narrative=None`). The
actual free text arrives in Stage 2 (AD-65).

---

## 2. Stage 2 = `narrate`: narrative generation (the swappable layer)

`narrate --provider template|mock|ollama|bedrock|vllm|openai_compatible --version-id <id>`
writes `cif/narratives/<version>/documents/<enc>/<doc>.json`.

- `NarrativePass` (`document/narrative/passes.py`, an ABC) reads
  structural CIF and derives the narrative from patient profile /
  labs / conditions / medications / scenario spine as input.
- **Walk order = `(doc_type, language)` groups** — the same
  prompt-prefix batches are processed sequentially → LLM prompt-
  cache hit rate is maximised (do not change).
- Template and LLM share the **same base class**. The LLM path has
  `LLMService.complete_prompt()` as its sole LLM call site (AD-11);
  prompts live in `llm_service/prompts/{en,ja}/*.yaml`.
- Because it is versioned, you can create another version later and
  rebuild FHIR with it.

---

## 3. Stage 3 = `export-fhir`: CIF → FHIR R4

`export-fhir --narrative-version <id>` merges structural + narrative
via `CIFReader`, and the per-theme builders under
`modules/output/fhir_r4/` (`conditions/`, `labs/`, `medications/`,
`encounters/`, `documents/`, …) assemble FHIR resources.

- **Bulk Data Access** (AD-31): 1 NDJSON per resource type +
  `manifest.json`. Not wrapped in a Bundle.
- Builders **read CIF only**. Display is resolved via
  `display(system, code, lang)` with an explicit fallback
  (code-mapping spec §4); URIs via `get_system_uri`;
  country → code system via `system_key_for` (hard-coding
  forbidden).
- Adding a FHIR resource = register a builder with
  `register_bundle_builder` (AD-56 — do not edit the dispatch).
- Adding an output format = `register_output_adapter` (CSV is the
  reference implementation).

The resource types written include (Patient / Encounter / Condition /
Observation / MedicationRequest / MedicationAdministration /
Procedure / DiagnosticReport / ServiceRequest / ImagingStudy /
DocumentReference / Composition / ClinicalImpression / CareTeam /
AllergyIntolerance / Immunization / FamilyMemberHistory / Coverage
/ Device / Specimen / Organization / Location / Practitioner /
PractitionerRole / Endpoint / …).

---

## 4. Trace one inpatient (concrete example)

```
run_beta(config)                                   # simulator/engine.py
 └ generate_population(40000, "US", rng)            # 40k people in a catchment
     → PersonRecord(age=78, chronic=["I10","N18"])  # a 78-year-old with hypertension + CKD
 └ run_forward_loop(ctx, months)                    # simulator/phases/_forward_loop.py
 └ generate_monthly_events(...) each month          # population/engine.py
     → incidence evaluation → acute_mi onset
     → sample_severity(acute_mi protocol, person)   # disease YAML distribution × modifiers (elderly → skew to severe)
        = ("severe", 0.82)
     → requires_hospital = 0.82 > threshold = True
     → LifeEvent(acute_mi, severe, requires_hospital)
 └ activate_patient(person)                          # patient/activator.py
     → PatientProfile(stage: "CKD G3a" / "HT Stage 2", baseline BP ↑ by stage)
 └ dispatch on the event date → _simulate_patient(event)   # _dispatch.py → inpatient.py
     → category_from_score(0.82) = "severe"
     → sample_archetype("severe", …, acute_mi.course_archetypes, .archetype_modifiers)
        = "dip_then_recovery"
     → apply_disease_onset(state, "severe", acute_mi.initial_state_impact)
     └ _run_daily_loop(...)  per day                 # state → labs / vitals / orders / MAR daily
         → derive_lab_values(...)  troponin ↑ CK-MB ↑ Cr ↑ (CKD baseline)
         → evaluate_complications(...)               # acute_mi.complications
         → POST_ENCOUNTER enrichers: device → … → document (§1e)
     → CIFPatientRecord(orders, labs, vitals, mar, documents(stub), extensions{...})
 └ write cif/structural/patients/ENC-....json
--- narrate ---
 └ TemplateNarrativePass  → cif/narratives/template/documents/ENC-.../<document_id>.json (H&P body)
--- export-fhir ---
 └ conditions/conditions.py → Condition(acute_mi I21, stage "CKD G3a" …)
    labs/observations.py → Observation(troponin, Cr, …)
    medications/medications.py → MedicationRequest / Administration
    … → fhir_r4/*.ndjson
```

---

## 5. Where to enter when adding / fixing data

| What you want to do | Where to touch |
|---|---|
| New disease | Add `modules/disease/reference_data/<id>.yaml` (use an existing disease as template) + incidence entry in locale + register diagnosis codes in `codes/data/`. No engine code change. See `CONTRIBUTING-modules.md`. |
| New ED / outpatient condition | `modules/encounter/reference_data/<id>.yaml` |
| New lab-value analyte | `derive_lab_values` (`physiology/engine.py`) + code_mapping + `codes/data/loinc.yaml` |
| New FHIR resource | builder in `modules/output/fhir_r4/<theme>/` + `register_bundle_builder` (§3) |
| New output format | `OutputAdapter` + `register_output_adapter` |
| New data kind (module) | `modules/<name>/` + enricher registration (§1e) + write into `extensions[<name>]` |
| Code → display name | `codes/data/<system>.yaml` (`en` required, `ja` optional). Resolve via `display(...)` with an explicit fallback. |

**Invariants you must obey** (see `implementation-rules.md` for
detail): determinism (every RNG is seed-derived) / CIF holds codes
only (display resolved at output time) / unknown keys in disease
YAML raise at load time via `extra="forbid"` / severity, course,
complications are disease-YAML driven / silent-no-op defense
(canonical constants + `_validate_*` + completeness-invariant
tests).

---

## 6. Why this shape (the design spine)

- **Population-driven**: to scale epidemiology correctly at the
  population level and to track readmissions / outpatient follow-up
  under the same `person_id`.
- **YAML-driven**: instead of embedding clinical values in Python,
  disease / lab / locale / code definitions live in YAML so that
  "just add a module or a disease" produces new data (requirements
  4 and 8).
- **CIF two layers + three-stage CLI**: narrative quality can be
  improved independently after the fact (template → LLM), fulfilling
  requirements 5 and 6.
- **Determinism**: same seed = byte-identical output. Refactor
  byte-diff verification and regression goldens depend on it.
- **Silent-no-op defense**: "it looks like it ran but actually did
  not fire" is the biggest enemy of this
  project. Multi-layer protection through canonical constants,
  fail-loud validation, firing counters, and completeness-
  invariant tests (`implementation-rules.md` §9).

Japanese counterpart: [`data-generation-walkthrough.ja.md`](data-generation-walkthrough.ja.md).
