# encounter — Encounter Types, Condition Protocols and Timing Primitives

## Purpose
Hold what is shared by every kind of encounter: the encounter type and status vocabulary, the stable encounter id, the registry of short ED and outpatient condition protocols, the discharge outcome of a stay, the placement of timed items in an encounter's window, and the table of items that may follow the end of an encounter. The encounter flow itself (arrival, work-up, daily inpatient loop, discharge) is simulated in `clinosim/simulator/` ([`README.md`](../../simulator/README.md)); the rules every encounter follows (one way to open and close an encounter, snapshot at export, record invariants) are in [`encounter-lifecycle-and-export-spec.md`](../../../docs/design-guides/encounter-lifecycle-and-export-spec.md). The file layout, public API and consumers of this module are in [`README.md`](README.md).

## Inputs
- A patient id, an admission time, a chief complaint, a department and a visit number, for an encounter id.
- A condition id, for a condition protocol (`reference_data/<condition_id>.yaml`).
- A finished inpatient encounter (and whether the person died in hospital), for the discharge outcome.
- A time and an `EncounterWindow`, for placement.

## Outputs
- `Encounter` objects (`clinosim/types/encounter.py`) created with `create_inpatient_encounter`; the simulator fills the rest.
- Validated condition protocols as dicts.
- The discharge outcome key of a stay; a time placed in a window; the temporal allowance table.

## Dependencies
- `clinosim.types.encounter` (`Encounter`, `EncounterStatus`, `EncounterType`), `pydantic`, `yaml`, `clinosim.datafiles`, `clinosim.fired_counters`, and lazily `clinosim.codes`, `clinosim.locale.loader` and `clinosim.modules.observation.engine` for the validation of protocol entries (route vocabulary, procedure codes, lab names).

## Internal Design

```
modules/encounter/
├── SPEC.md / SPEC.ja.md
├── README.md / README.ja.md
├── __init__.py                     ← temporal allowance table and reference-id helpers
├── engine.py                       ← create_inpatient_encounter, daily-cycle skeleton
├── protocol.py                     ← EncounterConditionProtocol and loaders
├── timing.py                       ← EncounterWindow, place_in_window
├── discharge_outcome.py            ← discharge_outcome
├── temporal_allowances.py          ← allowance table model and loader
├── reference_ids.py                ← known_condition_ids, encounter_yaml_path
└── reference_data/
    ├── <condition_id>.yaml         ← 47 condition protocols
    └── rules/temporal_allowances.yaml
```

---

## Confirmed Specifications

### 1. Encounter types and status

`EncounterType` has the members `outpatient`, `emergency`, `inpatient`, `icu`, `day_surgery`, `rehab_inpatient`, `prenatal_visit`, `delivery`, `nicu` and `checkup`. `EncounterStatus` is `planned`, `in_progress`, `completed` or `cancelled`. The simulator creates encounters of four types:

- `inpatient`: an admission (a known disease, an unknown condition, a mixed admission, a delivery and the newborn's birth admission). An ICU stay, a transfer to the ICU and the step-down are recorded inside the inpatient encounter (the ICU transfer and discharge items of the stay), not as encounters of their own.
- `emergency`: an ED visit that is not admitted (an ED condition protocol whose `encounter_type` is `emergency`). A stay admitted through the ED is one inpatient encounter with the ED physician recorded on it.
- `outpatient`: scheduled and follow-up visits, prenatal and postpartum visits, screening, dialysis and rehabilitation visits, chemotherapy visits, and an ED condition protocol whose `encounter_type` is `outpatient`.
- `checkup`: the Japanese health checkup, produced only when the `health_checkup` module is enabled and the country is JP.

The members `icu`, `day_surgery`, `rehab_inpatient`, `prenatal_visit`, `delivery` and `nicu` exist in the enum but no code creates an encounter of those types (a delivery is an inpatient admission and an abortion an outpatient visit, both configured in `clinosim/locale/shared/perinatal.yaml`). `TIME_RESOLUTION` in `clinosim/types/encounter.py` gives each type a time step (snapshot for outpatient, prenatal, checkup; 30 minutes emergency and day surgery; 1 hour inpatient; 15 minutes ICU and NICU; 5 minutes delivery; 1 day rehab) and an `Encounter` copies it into `time_resolution` at creation; no loop reads it.

### 2. Encounter id

`create_inpatient_encounter(patient_id, admission_datetime, chief_complaint, department_id, visit_number)` returns an `Encounter` in status `in_progress` of type `inpatient`, with a time resolution of 1 hour and no attending yet. Its ids are `ENC-<patient_id>-<n>` and `EP-<patient_id>-<n>` with the same 12-digit `n`, and `DE-<patient_id>-001` for the disease event. The suffix `n` is the first 6 bytes of the SHA-256 of `patient_id|admission_datetime (ISO)|chief_complaint|department_id|visit_number`, as an integer modulo 10^12. It depends on that encounter's own identity only, so two runs that differ in the snapshot date, or in how many other encounters were created before it, produce the same id; the id needs to be unique only within a patient. The simulator uses this function for every kind of encounter it builds on the inpatient pattern (ED visits and perinatal visits as well); it then sets the type, status and the other fields.

### 3. Daily-cycle skeleton (not used by the simulator)

`generate_daily_cycle(encounter, day_number)` returns seven `DailyCycleEvent`s at fixed clock times (06:00 morning vitals, 06:30 morning labs, 09:00 rounds, 14:00 afternoon vitals, 18:00 evening vitals, 18:30 evening meds, 22:00 night check). `generate_encounter_timeline(encounter, total_days)` adds `admission` (at the admission time), `admission_assessment` (+30 minutes), `admission_orders` (+1 hour), the daily cycles of days 0 to `total_days - 1` (events earlier than the admission time dropped), and `discharge_decision` (10:00) and `discharge` (14:00) on day `total_days`, sorted by time. Both are pure (no random draws). They are defined and exported but called by no simulator code: the day-by-day loop of a stay is `clinosim/simulator/daily_loop.py`, whose times come from the vital-sign schedule, lab and order timing constants of the simulator.

### 4. Condition protocols (`protocol.py`)

`reference_data/<condition_id>.yaml` holds one protocol per short ED or outpatient condition: 47 files (35 with `encounter_type: emergency`, 12 with `outpatient`; the outpatient ones include the screening and scheduled-visit protocols). `EncounterConditionProtocol` requires `condition_id`, `chief_complaint` (a string or an `{en, ja}` map), `encounter_type`, `department`, and exactly one of `icd10_code` and `diagnosis_variants` (weighted per-country codes of a diagnosis that varies per visit, optionally with a `site` and a SNOMED CT body site). Every other key it accepts is declared, and an unknown key fails validation (`extra="forbid"`). The declared groups are:

- the ED draw: `probability` (base weight, default 0.05), `min_age` / `max_age`, `age_distribution`, `seasonal` month multipliers, `severity_distribution`, `requires_chronic_prefix`, `triage_level_min` / `triage_level_max`, `triage_temperature_c`, the neonatal fields (`min_age_days`, `max_age_days`, `incidence_per_1000_births`, `procedures_by_age_days`), `admitted_with_inpatient_unit`;
- the visit content: `ed_stay_hours`, `initial_state_impact`, `acid_base_type`, `workup` (labs and imaging with `probability`, abnormal rates by severity, country and site filters and `required_if` red flags), `treatment`, `discharge_prescriptions` (each with a dose), `disposition` and `disposition_by_severity`, `by_chronic_prefix`;
- the discharge text: `discharge_instructions`, `follow_up`, `follow_up_by_closure`;
- the scheduled visits: `screening_schedule`, `screening_labs`, `procedures`, `recurring_schedule`, `condition_schedule`, `preadmission_schedule`, `scheduled_after`;
- the notes: `narrative` (`EncounterNarrativeSpec`: outpatient SOAP, ED note and ED triage templates).

A `planned:` block holds authored data for behaviour that is not modelled yet; the loaders validate the file and return it without that block, so no generator reads it.

`load_encounter_condition(condition_id)` (cached for 64 ids) validates one file and checks every `route:` value against the shared route vocabulary (`clinosim/codes/route.py`); `load_all_encounter_conditions()` (cached) does the same for all files and names the offending file on failure. `known_condition_ids()` lists the ids from the file names without loading anything. Helpers read parts of a protocol: `screening_schedule`, `recurring_schedule`, `condition_schedule`, `preadmission_schedule`, `scheduled_after`, `protocol_min_age`, `discharge_instructions_for_age`, `visit_follow_up`, `ordered_treatment_names`, `study_in_country`, `study_in_site`, `imaging_red_flag`.

### 5. Discharge outcome (`discharge_outcome`)

`discharge_outcome(encounter, deceased=...)` returns the discharge outcome of a finished stay, as the Japanese DPC form records it, one of `improved`, `remission`, `unchanged`, `worsened`, `death_from_condition`, `death_other`, `other`. It walks the ordered rules of `clinosim/locale/shared/discharge_outcomes.yaml` (a rule matches on `deceased`, the admission diagnosis prefix, the discharge destination, the course archetype and whether the facility discharge was decided from the record) and returns the first match; the last rule is the unconditional default (`improved`). The FHIR Encounter output codes it through each country's `code_mapping_discharge_disposition.yaml`.

### 6. Window placement (`timing.py`)

`EncounterWindow(start, end=None)` is the window of an encounter (`end` of `None` leaves it open). `place_in_window(when, window, policy="clamp")` returns `when` held inside the window: a time before the start becomes the start, a time after a closed end becomes the end, and each moved time is counted as the fired counter `encounter.window.clamped`. The time is placed after it was drawn (an anchor plus a normal offset), so the random stream does not change. `clamp` is the only policy; another raises `ValueError`. The callers are the ED lab, imaging and treatment orders (window start = the arrival), the admission work-up orders (the ED arrival for a stay admitted through the ED, else the admission) and the co-disease orders of a mixed admission.

### 7. Temporal allowances

`reference_data/rules/temporal_allowances.yaml` lists the timed item classes that may follow the end of their encounter. Each row has an `item_class` (one of `TIMED_ITEM_CLASSES`, or `document.<task>`), `after_end_hours` (greater than 0), `basis` (`modelling` for the simulator's own behaviour, `source` when a source is cited), a `reason`, an optional `source` and optional `encounter_types`. A class that is not listed gets no allowance. The table is read by the record invariants under `tests/invariants/`, not by generation. It is in a subdirectory because every `*.yaml` directly under `reference_data/` is loaded as a condition protocol.

### 8. Discharge readiness (in the simulator)

For context, the state-based discharge gate of an inpatient stay is `simulator/discharge_gate.py::_check_discharge_ready`: the patient is ready when the inflammation level is below `inflammation_max`, perfusion above `perfusion_min`, renal function above `renal_min`, the absolute volume status below `volume_abs_max`, the absolute pH status below `ph_abs_max`, anemia below the transfusion trigger and the state is safe for home. The thresholds are per country in `clinosim/locale/<cc>/care_practice.yaml`: JP 0.05 / 0.8 / 0.6 / 0.2 / 0.15 (stricter, which makes the Japanese stay longer), US 0.10 / 0.7 / 0.5 / 0.3 / 0.2. The named reasons that keep a patient regardless of the state (vasoactive support, unresolved AKI or fever, ventilation, an uncontrolled ventricular rate) are the criteria of `modules/clinical_course/discharge_criteria.py`.

## Not implemented

Earlier drafts of this specification described a larger encounter module. None of the following exists:

- the types `DiseaseEvent`, `HospitalProfile`, `EncounterEvent`, `EncounterTransition`, `DocumentationRequirement`, `ConsentRecord` and `LLMClinicalContext`, and state machines walked by this module (the flow is in the simulator; the pseudocode `staff.assign_*`, `nursing.*`, `order.place_*` calls of the draft are not function names);
- separate ICU, day-surgery, rehabilitation, prenatal, delivery and NICU encounter types with their own state machines and time resolutions (see §1);
- encounter types and workflows driven by life events such as `CHRONIC_MANAGEMENT_VISIT`, `PRENATAL_CHECKUP` and `SEASONAL_ALLERGY_FLARE`;
- a timing model with per-transition distributions and night/weekend modifiers (`StateTransitionTiming`);
- consent records (`admission_general`, `informed_consent_procedure`, `blood_transfusion`, `restraint_consent` and the others);
- Mode 2 resource-constrained encounters (bed assignment by occupancy, ED waits by volume);
- the design of country-specific discharge criteria as a per-patient function with social-delay rules (the gate of §8 is the implemented form);
- LLM calls inside the encounter module (documents are written by the narrative pass, see [`llm_service`](../llm_service/SPEC.md)).

## Design Notes
- An encounter id is a function of the encounter's own identity so that runs differing only in the snapshot date, or in unrelated encounters, agree on the id.
- Time placement is done after the draw so the random stream is never changed by the clamp.
- A condition protocol is data: a new ED or outpatient condition is a new YAML file that passes the model, with no code change; the guard tests over all protocols check lab names, treatment amounts, doses and placeholders.
