# `clinosim.simulator` — main simulation engine and CLI

## Purpose

`clinosim.simulator` is the top-level entry point that turns a
population definition and a set of enabled modules into a complete
synthetic EHR cohort. It orchestrates population generation, a
single forward month loop that advances every phase (life events,
healthcare calendar, ED visits, readmissions, post-discharge
follow-ups) in date order, day-by-day patient trajectories,
encounter simulation (inpatient, outpatient, ED), pipeline steps for
labs / vitals / medications,
discharge-gate logic, enricher passes, output serialisation, and the
`clinosim` CLI subcommands: `simulate` (canonical; `generate` remains
as a deprecation alias), `test-disease`, `test-encounter`, `validate`,
`list-diseases`, `narrate`, `export-fhir`, `enumerate`, `diff`,
`regenerate-goldens`, `check-narratives`, `catalog-codes`,
`terminology`, `load`, plus the delegated subparsers `audit`, `dataset`, `eval`,
and `benchmark` wired in from their respective packages.

## Scope

- **In scope**: end-to-end simulation orchestration, CLI subcommands,
  disease-protocol loading, per-encounter DES-lite event scheduling,
  inpatient / outpatient / emergency simulators, discharge-gate
  logic, enricher orchestration, per-behavior threshold constants,
  RNG seeding + memoisation, unknown-condition handling. (The
  structured simulation log is the foundation module
  [`clinosim/log.py`](../log.py).)
- **Out of scope**: individual disease physiology (in
  [`clinosim/modules/physiology/`](../modules/physiology/README.md)),
  clinical-content authoring (in `clinosim/modules/*/reference_data/`),
  FHIR / CIF / CSV serialisation (in
  [`clinosim/modules/output/`](../modules/output/README.md)), audit
  gates (in [`clinosim/audit/`](../audit/README.md)), evaluation
  gates (in [`clinosim/eval/`](../eval/README.md)), preset dataset
  building (in [`clinosim/dataset/`](../dataset/README.md)).

## Public API

```python
from clinosim.simulator import (
    run_beta,                     # main population-driven entry
    run_forced,                   # deterministic single-scenario run
    run_alpha,                    # backward-compat single-patient run
    main,                         # CLI entry (`clinosim` console_scripts)
    load_all_disease_protocols,   # protocol registry loader
)
```

The five names are resolved on first access (PEP 562 module `__getattr__`),
so `import clinosim.simulator` loads no simulator submodule and
`from clinosim.simulator import daily_loop` (or any other submodule) loads
only that submodule and what it imports. Each module of the package imports
on its own, in any order; a registry that fills at import time is filled by
the import of its own module, never by `clinosim.simulator` being imported
first (guard: `tests/unit/simulator/test_lazy_package_init_3988.py`).

Typical use:

```python
from clinosim.types.config import SimulatorConfig
from clinosim.simulator import run_beta

config = SimulatorConfig(
    country="JP",
    catchment_population=1000,
    random_seed=42,
    time_range=("2026-01-01", "2026-03-31"),
)
result = run_beta(config)
```

CLI use:

```bash
clinosim simulate -p 10000 -o ./output --format cif csv fhir
clinosim test-disease bacterial_pneumonia --archetype treatment_resistant -n 5
```

## Determinism

**Determinism invariant — this is the load-bearing guarantee
for the entire project.** Every random draw inside `clinosim.simulator`
must derive from the master seed through a keyed sub-seed
(`derive_phase_rng` / `derive_sub_seed` in `clinosim/seeding.py`) or
from a `numpy.random.Generator` passed in by the caller. The forward
loop keys each event's sub-RNG on the event itself, so an event's own
randomness depends on the event, not on the order of dispatch.
Introducing `random.random()`, `numpy.random.default_rng()` at call
sites, wall-clock reads, or a globally-shared RNG is a review-blocker.

Concrete consequences:

- Given the same `SimulatorConfig` (country, population, seed, date
  range) and the same enabled-modules registry, `run_beta` produces a
  byte-identical CIF cohort on every run and on every platform that
  agrees on IEEE-754 semantics.
- [`clinosim/seeding.py`](../seeding.py) (package-level, not inside
  `clinosim.simulator`) derives the per-phase / per-entity sub-RNGs
  (`derive_sub_seed`, `derive_phase_rng`); `memoize.py` provides F4
  snapshot memoisation (`--cache-dir`, deprecated: use `--resume`). New randomness draws from the RNG
  in scope (the stay's for a stay decision, the visit's for an ED or
  outpatient visit); a change may move the values of other stays, which is
  allowed as long as the same options give the same data.
- Integration tests under `tests/integration/` pin byte-diff
  determinism at fixed seeds for representative populations.

## Dependencies

- `numpy` — only via passed-in `numpy.random.Generator` (see the determinism section above).
- `pyyaml` — reference-data loading.
- `httpx` — `clinosim load` only (`fhir_load.py`, `fhir_import.py`).
- `clinosim.types` — `SimulatorConfig`, `PatientProfile`, `Encounter`,
  and every other CIF shape.
- `clinosim.modules.*` — disease / observation / medication /
  encounter / output / … providers loaded through their public
  registries.
- `clinosim.modules.clinical_course` — the complication vocabulary: `complications` (event schema, `build_complication`, `complication_names`), `complication_dx` (coded complication diagnoses) and `delirium` (derived delirium); `complication_labels.complication_label` (the label written into complication order text); `complication_actions` (the decisions of the actions a complication declares, Issue #4145).
- `clinosim.modules.renal` — renal care decisions: `renal_antibiotic_dose` (`RenalDoseContext`, `creatinine_clearance`, `oral_band_decision`, `has_oral_band`, `oral_withhold_reason`), `aki_response` (`AkiCourse`, `LactateCourse`, `aki_course`, `lactate_course`, `date_aki_complications`, `has_unresolved_discharge_findings`, `load_aki_response_rules`, `holds_for_aki`, `holds_for_lactate`: the AKI course, the AKI and lactate holds, the discharge gate) and `renal_replacement` (`load_renal_replacement_rules`, `renal_replacement_step`, `decay_dialysis_clearance`: hemodialysis).
- `clinosim.modules.critical_care` — organ support: `oxygen_course` (`OxygenCourse`, `load_oxygen_course_rules`, `round_oxygen_flow`), `icu_step_down` (`day_has_icu_support`, `step_down_day`), `escalation` (`is_airway_escalation_needed`, `is_in_shock`, `is_icu_escalation_needed`) and the oxygen-therapy thresholds `_oxygen_therapy_thresholds` (a `_<topic>_thresholds` module, imported across packages by rule).
- `clinosim.locale` — country-specific data.
- `clinosim.codes` — code lookup at emit time.
- `clinosim.log` — the structured JSONL simulation log (`simulator.log`; Issue #3993): `configure`, `info`, `debug`, `record_stage_call`, `flush_stage_totals` (`engine.py`, `enrichers.py`, `cli_simulate.py`, `phases/_forward_loop.py`).
- `clinosim.modules.clinical_course.complication_handlers` — the complication action handlers (`run_complication_handlers`; `context.ComplicationActionContext`, `ComplicationActionEvent`, `OXYGEN_SUPPORT_NIV`), run by `daily_loop._apply_complications` over `_StayComplicationActions` (Issue #4183).
- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `complication_stop_orders`, `log_anticoagulation_withhold`, `localize_complication_name`, called by the treatment handler (handler 20, `TREATMENT`; Issue #4185) with the stay's `_StayComplicationActions`.
- `_StayComplicationActions` (`daily_loop.py`) implements the handler context: `encounter_id`, `patient_id`, `country`, `attending_id`, `patient`, `admission_datetime`, `lab_results`, `active_complications`, `principal_icd_code`, `running` (`has_placed_order`), `is_still_running` (`running_order(...) is not None`), `running_medication_names`, `dvt_prophylaxis_planned`, `protocol_drugs`, `log_safety_skip`, `chart` (over `chart_new_orders`), `encounter_weight_kg` (over `population.encounter_anthropometry.encounter_weight_kg`), `creatinine_clearance` (over `renal.renal_antibiotic_dose.creatinine_clearance`), `gate_medication_orders_against` and `gate_medication_orders` (both over `medication_pipeline.apply_drug_safety_gate_to_orders`; the second adds the home medications). `daily_loop._apply_complications` makes one `run_complication_handlers(event, actions)` call.
- `clinosim.modules.order.mar` (Issue #4206) — `generate_mar`, the daily MAR (moved from `medication_pipeline.py`), called by `daily_loop._run_daily_loop`, `daily_loop.chart_new_orders` and `unknown_condition._simulate_unknown_condition`.
- `clinosim.modules.order.medication_course` (Issue #4187) — `running_order` and `has_placed_order`, the stay's running-order questions over `run.orders` (they replace the removed private `_running_order` and `_running_drug`); `_StayComplicationActions.is_still_running` is `running_order(...) is not None` and `_StayComplicationActions.running` is `has_placed_order`.
- `clinosim.modules.order.dose_placement` and `clinosim.modules.order.renal_placement` — the dose decided when an order is placed: `dose_placement.decide_dose_at_placement` (`daily_loop._decide_dose_at_placement`, called at each placement site of the day and by `_StayComplicationActions.decide_doses_at_placement`), `renal_placement.renal_dose_changes` (`daily_loop`), `renal_placement.decide_renal_dose_at_placement` (`unknown_condition._simulate_unknown_condition`) and `renal_placement.decide_home_medication_renal_dose` (`medication_pipeline._generate_home_medication_orders`).
- `clinosim.modules.clinical_course.sustained_complication` and `clinosim.modules.clinical_course.terminal_course` (Issue #4188) — the sustained complication holds (`SustainedHold`, `start_holds`, `advance_holds`, `inflammation_push_hold`, read by `daily_loop`) and the terminal course before an in-hospital death (`apply_terminal_course`, `drop_results_after_death`, `drop_orders_after_death`, called by `daily_loop._record_terminal_course` and `_drop_orders_after_death`), moved from `simulator/`; `vitals_pipeline` reads `o2_for`, `o2_target` and `spo2_on_oxygen` from `clinosim.modules.critical_care.oxygen_therapy`, and the seven `TERMINAL_*` constants left `_daily_loop_thresholds.py` for `clinical_course/_clinical_course_thresholds.py`.
- `clinosim.modules.drug_safety` (Issue #4249) — `drugs_yielding_to`, `yield_stop_intent`, `yield_stop_entry`, `canonical_name`, `japanese_display`: `daily_loop._gate_medication_orders` (now given the stay's `run`) does not check a started drug against the running drug a pair rule lets go for it (`keeps`), and `_stop_yielding_drugs` stops that drug with a marker and a `switch` safety-skip entry once the start is accepted.
- `clinosim.modules.drug_safety` (Issue #4258) — `drugs_yielding_to`, `yield_stop_entry`: `medication_pipeline.apply_drug_safety_gate_to_orders` does not check an admission order against a home medication a pair rule lets go for it (`keeps`), and once the order is accepted it does not place that home medication's continuation order and logs its admission hold (`_hold_leaving_continuations`).
- `clinosim.modules.drug_safety.admission_holds` and `clinosim.modules.drug_safety.vital_holds` (Issue #4207) — the admission renal holds `load_renal_medication_rules`, `renal_admission_hold_reason` and `has_renal_list_hold` (read by `medication_pipeline._generate_home_medication_orders`; `discharge_rx.renal_hold_drugs` reads `load_renal_medication_rules`) and the vital-sign dose holds `apply_vital_holds` (called by `daily_loop._run_daily_loop` and `unknown_condition._simulate_unknown_condition`), moved from `medication_pipeline.py` with `renal_medication_rules.yaml` (now `drug_safety/reference_data/`).
- `clinosim.modules.clinical_course.complication_actions` and `clinosim.modules.clinical_course.complication_handlers` (Issue #4302) — `load_complication_action_rules`, `run_complication_handlers`: `daily_loop._start_archetype_treatments` runs the complication handlers for an archetype day that names a `complication_treatment` (the fracture's pulmonary embolism), with `_ArchetypeComplicationActions` (a `_StayComplicationActions` that leaves the charting of the onset day to the day's medication record).
- `clinosim.modules.order.step_down` (Issue #4113) — `step_down_days_left`, the days left at discharge of an oral step-down course begun in hospital (the asthma exacerbation's oral corticosteroid after the IV course), counted by `inpatient._finalize_discharge` from the stay's administrations and passed to `discharge_rx.build_discharge_rx` (`course_days_left`): the `discharge_oral` entry of that drug is prescribed for those days and left off once the course ended in hospital (`discharge.step_down.course_ended_in_hospital`).
- `clinosim.modules.clinical_course.complication_actions` (Issue #4385) — `has_complication_hold_on`: `daily_loop._place_medication_orders` does not place a medication of a drug class a complication's hold or stop marker dated before it holds.

## Constants and configuration

- **Runtime configuration** loaded from `clinosim/config/*.yaml` via
  [`SimulatorConfig`](../types/config.py). See
  [`clinosim/config/README.md`](../config/README.md) for the YAML
  schema.
- **CLI flag defaults** live in `cli.py` and each `cli_*.py`
  subcommand handler; documented via `clinosim <subcommand> --help`
  and in
  [`docs/getting-started/configuration.md`](../../docs/getting-started/configuration.md).
- **Per-behavior values** — the tunable values of the inpatient,
  emergency and outpatient simulators (charting and draw times, discharge
  limits, readmission and mortality rates, ED timings and release
  criteria, visit timing) are data in `reference_data/` YAML files, loaded
  and checked by `_parameters.py`. The coefficients and cut-points of the
  model formulas, and the constants of ADL, intake / output, scheduling,
  forced scenarios and unknown conditions, stay in the
  `_<area>_thresholds.py` modules (10 files, listed under Directory
  contents).

## Directory contents

Simulation orchestration:

```
clinosim/simulator/
  __init__.py            public API (5 exports)
  cli.py                 argparse entry, top-level subcommand dispatch
  engine.py              run_alpha / run_beta / run_forced
  forced_complications.py  test-only forcing of a protocol complication on a stated day for
                         run_forced (ForcedScenario.force_complications; the refactoring corpus,
                         Issue #3976)
  _setup.py              run setup / pre-flight helpers (re-exported by engine)
  _dispatch.py           hospital-event dispatch + overlap handling
                         (`_dispatch_hospital_events`)
  daily_loop.py          per-day loop extracted from engine
  hospital_ops.py        hospital operations orchestration
  inpatient.py           inpatient encounter simulator
  outpatient.py          outpatient encounter simulator
  held_replacement.py    a held home medication against a drug that must not be combined with it: not restarted
                         (`replaced`), and the second drug not started before the kidneys recover (Issue #4764)
  emergency.py           ED encounter simulator
  discharge_gate.py      discharge-timing decision logic
  oral_intake.py         nil by mouth while the AVPU level is P / U or the patient is ventilated:
                         NPO diet and the oral-route doses held then; no RNG (Issue #3552;
                         reference_data/oral_intake.yaml)
  _parameters.py        loads and checks the tunable values of the inpatient, emergency and outpatient simulators from reference_data/ (Issue #4753)
  outpatient_order_timing.py  when an outpatient order is placed inside its visit: the 10-minute offset capped at a fraction of a short visit (Issue #3918;
                         reference_data/outpatient_order_timing.yaml)
  outpatient_oncology.py   the oncology steps of an outpatient visit: the chemotherapy cycle (procedure, drug orders, administrations) and radiation therapy (Issue #4198)
  dialysis_visits.py       outpatient hemodialysis visits of a patient on maintenance dialysis: the weekly schedule as calendar events (Issue #4645)
  inpatient_dialysis.py    the hemodialysis Procedure of a maintenance-dialysis patient on the session days of an inpatient stay (Issues #4656, #4662)
  rehab_courses.py         outpatient rehabilitation courses after a home discharge, planned as calendar events (Issue #4680)
  stroke_onset.py        last known well of an acute stroke admission: arrival minus a hash-drawn
                         onset-to-arrival interval, no RNG stream (Issue #3558;
                         reference_data/stroke_onset_to_arrival.yaml)
  vasoactive_support.py  vasopressor / inotrope weaning (MAP target met and
                         out of shock) and the observation day off support
                         before discharge (Issue #3270)
  mixed_condition.py     the co-disease of a mixed admission (condition_type "mixed"):
                         coded as a secondary diagnosis, its protocol's admission
                         orders merged into the stay's (from the admission, or from
                         hospital day 1-3 when recognised late), and its onset axes
                         returned to baseline over the days after treatment starts
                         (Issue #3392)
  vasopressor_initiation.py  starts a vasopressor from the recorded mean arterial
                         pressure (low despite fluids) instead of a fixed day
                         (Issue #3332)
  discharge_rx.py        discharge-time prescription builder
  antithrombotic_plan.py in-stay and discharge antithrombotic regimen of a
                         stroke (protocol `antithrombotic_plan`, Issue #3277)
  enrichers.py           enricher registry (post-population / post-encounter / post-records)
  snapshot_view.py       the view at the end date: stays are simulated whole and `view_records_at` cuts the records
                         once, before the post-records passes and the output (stays open at the end date, late results)
  fhir_load.py           sends a generated FHIR cohort to a FHIR server with transaction / batch Bundles (`clinosim load`;
                         settings in clinosim/config/fhir_load.yaml)
  fhir_import.py         `clinosim load --method import`: the FHIR Bulk Data `$import` operation
  load_cleanup.py        removes the output of a run after all of it was loaded (`clinosim load --delete-after-load`)
  golden_tokens.py       replaces owner-licensed terminology names in the stored reference narratives with system and
                         code (reference_data/owner_text_policy.yaml)
  outpatient_dept.py     outpatient follow-up department resolver
  prescription_supply.py the supply a patient holds of each home medication, so a renewing visit skips a drug whose supply still runs (Issue #4785)
  perinatal.py           delivery encounter + newborn emission (the mother's discharge Rx = analgesics + her maintenance home medications; the cesarean and vaginal delivery order sets are `perinatal.yaml` `cesarean.intraoperative_orders` / `vaginal.intrapartum_orders`, Issue #4199)
  _perinatal_complications.py  what a delivery complication leaves in the record: the
                         blood-pressure override, lab results and drug orders from
                         `perinatal.yaml complications.effects` (Issues #3661/#3662)
  unknown_condition.py   handling for chronic conditions without a
                         disease protocol
  encounter_setup.py     shared steps for building and finishing an
                         encounter (order linking, admit source /
                         disposition / priority)
  ed_procedures.py       timing of bedside procedures within an ED visit
  screening_visit.py     scheduled screening visits run from their
                         encounter protocol (workup + screening labs)
  adl_ceiling.py         premorbid Barthel item ceilings of staged chronic
                         conditions (dementia CDR stage)
  sleep_study.py         apnea-hypopnea index of the baseline polysomnography of an OSA patient
                         (Issue #3837)
  diagnosis_rules.py     diagnosis-coding rule tables of the encounter
                         simulators (loads reference_data/diagnosis_rules.yaml)
  chronic_reconcile.py   makes a patient's chronic-condition onsets agree with their encounters (Issue #3263)
  implied_chronic.py     chronic conditions a stay implies; one rule for the encounter profile and the person record (Issue #3263;
                         reference_data/implied_chronic_prevalence.yaml)
  injury_coding.py       coding of an injury admission from the disease YAML: diagnosis, operation, external cause (Issue #3258)
  sepsis_severity.py     severity code of a sepsis discharge diagnosis
                         (septic shock / severe sepsis / sepsis) from the
                         stay's vitals, MAR and labs (Issue #3269); the
                         R65.2x severity is a secondary diagnosis code after
                         the A41.x infection (Issue #3448)
  emergency.py (work-up) an ED visit's orders come from three named steps called in this order on the
                         visit stream: _ed_lab_orders (lab orders and their results), _ed_imaging_orders, _ed_treatment_orders (Issue #4197)
```

Forward loop and phases (`phases/`, 7 modules + `__init__.py`):

```
  phases/_forward_loop.py        ForwardContext, EventQueue, run_forward_loop —
                                 the single month-by-month loop run_beta runs
  phases/_healthcare_calendar.py calendar_events_for_year / newborn_calendar_events /
                                 dispatch_calendar_event
  phases/_ed_slot.py             EDSlotSampler / dispatch_ed_slot
  phases/_readmission.py         schedule_readmission / dispatch_readmission
  phases/_post_discharge.py      schedule_post_discharge / dispatch_post_discharge
  phases/_preoperative.py        the outpatient pre-operative assessment visit held before an elective admission, whose results the admission reuses (Issues #4681, #4701)
  phases/_wound_followup.py      the wound-check / suture-removal visit after a sutured laceration ED visit (Issue #4682)
```

A clinic visit is never held while the patient is admitted (Issue #2996):
`dispatch_calendar_event` moves a calendar visit dated inside a stay to the
same clock time on the day after discharge (re-queued; dropped when that
leaves the calendar year or the patient is still admitted at the snapshot),
and `dispatch_post_discharge` drops a follow-up that falls inside a later
stay, which queues its own. `_dispatch.InpatientStayIndex` answers the
"admitted at this time?" check. An ED visit slot that falls inside a stay is
likewise skipped, not deferred (Issue #3393): `dispatch_ed_slot` checks it
before the person is activated.

Scheduled outpatient care is held on clinic days (Issue #3018): a calendar
clinic visit (chronic follow-up, pediatric / vaccination, chemotherapy,
screening) planned on a closed day is queued on the next clinic day (the
previous one when that would leave the calendar year), and a post-discharge
follow-up moves to the next clinic day. Closed days come from
`locale/<country>/clinic_calendar.yaml` through
`clinosim.locale.clinic_calendar` (JP: Sundays, national holidays, 29 Dec -
3 Jan; US: Sundays and federal holidays). The event keeps its planned date for
its RNG key, so no stream moves; ED visits are not affected.

A cancer's surveillance procedure (colonoscopy, mammography, ... from the
`procedures:` of its `chronic_followup.yaml` block) is done for that cancer
(Issue #3868): `ProcedureRecord.indication_code` carries the condition. The
oncology survivorship visit the calendar adds after a chronic visit
(`_specialty_fanout_tick`, flagged `fanout` in its spec) takes the procedures of
its own condition's block; an unrelated chronic visit leaves a condition's
procedures to its specialty visit while that visit is still to come in the
period (`_own_visit_follows`, read from the ledger's `specialty_visits`) and
otherwise keeps the earlier behaviour of doing them on the visit, with the
condition as indication. No RNG is drawn.

Pipelines (3 files):

```
  lab_pipeline.py        lab order → sample → result pipeline
  vitals_pipeline.py     vitals cadence + capture pipeline
  medication_pipeline.py medication order → administration pipeline
```

Determinism and instrumentation (2 files):

```
  memoize.py             F4 snapshot memoisation (`--cache-dir`, deprecated)
  diff.py                snapshot diff → FHIR Bundle transaction (`clinosim diff`)
```

Helpers (2 files):

```
  helpers.py             backward-compat re-export facade (incl.
                         load_all_disease_protocols from modules/disease)
  enumerate.py           exhaustive enumeration mode (`clinosim enumerate`)
```

CLI subcommand handlers (14 files):

```
  cli_common.py          shared CLI utilities
  cli_simulate.py        `clinosim simulate` subcommand (+ `generate` alias)
  cli_validate.py        `clinosim validate` subcommand
  cli_list_diseases.py   `clinosim list-diseases` subcommand
  cli_diff.py            `clinosim diff` subcommand
  cli_enumerate.py       `clinosim enumerate` subcommand
  cli_export_fhir.py     `clinosim export-fhir` subcommand
  cli_narrate.py         `clinosim narrate` / `check-narratives` subcommands
  cli_regenerate.py      `clinosim regenerate-goldens` subcommand
  cli_test_disease.py    `clinosim test-disease` subcommand
  cli_test_encounter.py  `clinosim test-encounter` subcommand
  cli_catalog_codes.py   `clinosim catalog-codes` subcommand (catalog of every code a release can emit, Issue #3763)
  cli_terminology.py     `clinosim terminology` subcommand (show, fetch and import the external terminologies and FHIR packages)
  cli_load.py            `clinosim load` subcommand (send the FHIR output to a server)
```

Reference data (`reference_data/`, 19 YAMLs):

```
  reference_data/adl_functional_ceilings.yaml  premorbid Barthel ceiling by dementia CDR stage (adl_ceiling.py)
  reference_data/chronic_propagation.yaml     chronic-condition propagation (helpers.py)
  reference_data/diagnosis_rules.yaml         diagnosis-coding rules (diagnosis_rules.py)
  reference_data/sleep_study.yaml             AHI severity bands of the polysomnography result (sleep_study.py)
  reference_data/vasopressor_initiation.yaml  starting a vasopressor from low pressure after fluids (vasopressor_initiation.py)
  reference_data/vasoactive_weaning.yaml      vasopressor / inotrope weaning and the discharge gate after it (vasoactive_support.py)
  reference_data/outpatient_order_timing.yaml when an outpatient order is placed inside its visit (outpatient_order_timing.py)
  reference_data/oral_intake.yaml             nil by mouth while the AVPU level is P / U or the patient is ventilated, and the oral doses held then (oral_intake.py)
  reference_data/mixed_condition.yaml         late recognition, recovery and order merge of a mixed admission's co-disease (mixed_condition.py)
  reference_data/implied_chronic_prevalence.yaml  prevalence of the chronic conditions a stay implies (implied_chronic.py)
  reference_data/stroke_onset_to_arrival.yaml onset-to-arrival interval of an acute stroke by country (stroke_onset.py)
  reference_data/post_discharge_rehab.yaml   which diseases' home discharges attend a rehabilitation course, with participation, start delay and session bands (rehab_courses.py)
  reference_data/vitals_schedule.yaml        charting days, clock hours, monitoring hours and nursing-note triggers (_parameters.py)
  reference_data/discharge_gate.yaml          safety limits of discharge; readmission and mortality rates, multipliers and age tiers (_parameters.py)
  reference_data/daily_loop.yaml              morning draw times, lab frequency, day jitter, diet cut-offs, airway hour (_parameters.py)
  reference_data/stay.yaml                    admission and discharge hours (_parameters.py)
  reference_data/ed_workflow.yaml             emergency-department timings, default panel, procedure order, release criteria (_parameters.py)
  reference_data/outpatient_visit.yaml        outpatient visit timing and prescription length (_parameters.py)
  reference_data/owner_text_policy.yaml       which terminology names a stored golden may not carry (golden_tokens.py)
```

Extracted threshold constants (10 files, `_<area>_thresholds.py`):

```
  _adl_thresholds.py
  _daily_io_thresholds.py
  _daily_loop_thresholds.py
  _discharge_gate_thresholds.py
  _ed_thresholds.py
  _forced_scenario_thresholds.py
  _scheduling_thresholds.py
  _stay_thresholds.py
  _unknown_condition_thresholds.py
  _vitals_schedule_thresholds.py
```

The discharge prescription (`discharge_rx.py`, Issue #4189): `build_discharge_rx` builds one `_DischargeDraft` (the call's arguments, the drug keys a hold may name, the protocol's discharge holds, the home medications, and the items, dedup keys and queued holds so far) and passes every candidate item to module-level check functions that take it as their first argument: `_append_item` (allergy, stopped class, renal hold, AKI hold, protocol hold, dedup, triple antithrombotic, reconciliation, dose), `_has_allergy_conflict` (substitutes the alternative through `_append_item`), `_has_aki_hold`, `_has_reconcile_conflict` and `_record_hold`. Each check counts itself when it removes or substitutes an item (`discharge.hold.renal`, `discharge.hold.protocol`, `discharge.hold.aki`, `discharge.hold.allergy`, `discharge.reconcile.dropped`, `discharge.reconcile.evicted`; `clinosim/fired_counters.py`). The checks draw nothing; the only random draws are the stay's RNG passed to `build_discharge_rx`, drawn by `sample_with_exclusive_classes` in two of the source steps below.

The sources of the discharge prescription (Issue #4190) are module-level steps over the same draft, called by `build_discharge_rx` in this order: `_add_protocol_discharge_oral` (the protocol's `discharge_oral` entries, at most one per exclusive class; draws from the stay's RNG), `_add_chronic_continuation` (the baseline and current home medications, 28 days, the home regimen), `_add_continue_at_discharge` (the protocol categories flagged `continue_at_discharge`: a stroke protocol's antithrombotic plan, else the category's oral entries; draws from the same sub-RNG, after the first step), `_add_complication_continuation` (the anticoagulant a complication started, the triple-antithrombotic limit `discharge.triple_antithrombotic.checked`, and the decision on each home anticoagulant a bleed held), `_dose_for_child` (a minor's weight-based doses, `order.child_dosing.discharge`) and `_log_pending_holds` (the queued holds whose drug the final list lacks). Only the two sampling steps receive the generator. The protocol and continue-at-discharge items, the complication's anticoagulant and an allergy substitute pass every check of `_append_item`; a continued home medication passes the renal, AKI, protocol discharge hold (`_has_protocol_hold`, Issue #4221), allergy, dedup and reconciliation checks only (not the stopped-class hold).

An inpatient stay (`inpatient._simulate_patient`) runs in phases. The admission phase is `inpatient._admit` (Issue #4204): severity and archetype, the physiological state with readmission carry-over and disease onset, the encounter with its admission time, department, staff, ward and bed, the LOS, the admission orders and imaging, the co-disease orders, the home medications with the admission drug-safety gate and reconciliation, surgery, bedside procedures, the differential and the implied chronic conditions. It runs them as five steps in that order (`_admission_state`, `_admission_encounter`, `_admission_orders`, `_admission_home_medications`, `_admission_procedures`) and returns a frozen `inpatient._Admission`; the daily loop (`daily_loop._run_daily_loop`) then continues the stay's `rng` where the admission left it, so the draws keep their order.

The record assembly phase after the daily loop is `inpatient._assemble_record` (Issue #4205): it receives the `_Admission` and the loop's `daily_loop.DailyLoopResult`, adds the derived delirium and the escalation procedures, and runs four steps in this order: `_record_diagnosis` (the final diagnosis, the coded complications and the ground truth), `_record_discharge` (the discharge hour, `_finalize_discharge` with the discharge prescription and the missed single doses), `_record_procedures` (the procedure and rehabilitation fits, the echo alignment and microbiology) and `_record_death` (an in-hospital death becomes the patient's death); then it builds the `CIFPatientRecord` and runs the post-encounter stage (`_run_post_encounter_stage`). It draws from the stay's `rng` only for the final diagnosis and then the discharge hour, which stays directly before `_finalize_discharge`.

The time of an ED order (lab, imaging, treatment), of an admission work-up order and of a co-disease order is placed in its encounter window by `encounter.timing.place_in_window` (Issue #4202; the `clamp` policy holds a drawn time that falls before the window start at the start, after the draw, and counts it as `encounter.window.clamped`), and the admission records the id of the ED bridge encounter of a via-ED stay with `triage.engine.ed_bridge_encounter_id`.

The write-back of a stay to the person (`helpers._deactivate_to_layer1`) replaces the current medications with the discharge prescription and, through `_note_held_medications` (Issue #4243), keeps each home medication the stay's disease protocol held at discharge (`disease.discharge_holds.held_home_medications`) as a `HeldMedication` on `PersonRecord.held_medications`, synced to every cached profile; an open hold whose drug the new prescription carries ends on the discharge date (`held_medication.recorded`, `held_medication.ended.prescribed`). An open hold also ends when the new prescription carries another drug of the class it covers (`disease.discharge_holds.held_drug_keys`, Issue #4288). A later year's profile leaves out every drug an open hold covers (`patient.activator`, `held_medication.kept_off.derived`, Issue #4288). Draws nothing.

The outpatient renewal restarts a held home medication by rule (Issue #4288): at a visit that renews prescriptions, `outpatient._resume_held_medications` asks `disease.discharge_holds.is_resumption_due` for each open hold (the holding protocol's `resume` rule: an intracerebral hemorrhage's home anticoagulant 49 days after the first day of the stay, with atrial fibrillation); a due drug with its home regimen becomes a current medication again, so `_renewal_prescription` carries it, and the hold ends on the visit day with the outcome `resumed` (`held_medication.resumed`; a drug an active allergy rules out stays held, `held_medication.resume.is_allergy_blocked`). Draws nothing. A held drug that must not be combined with a long-term drug the patient takes now (the reconciliation decision, `drug_safety.reconciliation_drops_candidate`; e.g. an ARB beside an ACE inhibitor started meanwhile) is not restarted by either restart path: the hold ends with the outcome `replaced`, the skip is logged on `safety_skip_log` and the FHIR `MedicationStatement` is `stopped` (`held_replacement`, Issue #4764). While a hold still waits for the renal recovery and the stay's last creatinine does not show it, a discharge restarts neither the held drug itself (from the baseline list) nor such a second drug that the AKI hold list covers too; a discharge that does start it ends the hold as `replaced`.

What the stay's complications decide for the discharge prescription reaches it as one value (Issue #4201): `_finalize_discharge` calls `clinical_course.complication_handlers.complication_discharge_effects` for a stay that does not end in death and passes the `ComplicationDischargeEffects` (the entries to add, the classes ruled out and spared, the home anticoagulants a bleed held) to `build_discharge_rx(complication_effects=)`, which keeps it on the `_DischargeDraft`; the class check of `_append_item` and `_add_complication_continuation(state)` read its fields. A new discharge consequence of a complication action is a `discharge_effects` of its handler in `clinical_course`, with no edit of `inpatient.py` or `discharge_rx.py`.
The discharge prescription reads the creatinine clearance of the stay (Issue #4176): `_record_discharge` passes the daily loop's results to `_finalize_discharge(lab_results=)`, which hands them with the country to `build_discharge_rx(renal=RenalDoseContext(...))`. After every source step, `_dose_for_renal` doses each item of a drug with an oral discharge band (`renal.renal_antibiotic_dose.oral_band_decision`, bands in `renal/reference_data/renal_antibiotic_dosing.yaml` `discharge_oral`) for the clearance at the discharge time (`creatinine_clearance`, the inpatient antibiotic dose's function): the clearance is recorded on the item (`renal_crcl_ml_per_minute`), a lowered dose replaces the item's dose and its authored dose texts (`renal_dose_adjusted`), and a drug the label rules out at that clearance is left off and logged as a discharge hold (`renal.discharge_dose.adjusted`, `renal.discharge_dose.withheld`).
A drug `_dose_for_renal` leaves off for the clearance is logged whether or not the patient took it (Issue #4266): its hold passes no `taken` and the rule id `DISCHARGE_RENAL_WITHHOLD_RULE` (`modules/_shared.py`), and the discharge summary's hospital course states it with the reason and what the follow-up decides. Every other discharge hold still names only a drug the patient took (Issue #2992).
The clinical course of a stay still open at the snapshot ends at it (Issue #4298). Every stay is simulated to its planned end, whatever the end date is; `engine.finish_run` (and `run_forced`) then call `snapshot_view.view_records_at`, whose `cut_open_stay_course_at_snapshot` drops the complications, working diagnoses and physiological states dated after the snapshot day and the recorded resolution of a complication that resolves after it (spec: `docs/design-guides/encounter-lifecycle-and-export-spec.md` section 3).
`_dose_for_renal` reads the final item list, so a continued home medication passes the same renal rule as a protocol or plan drug (Issue #4285): in Japan a home apixaban or warfarin, and the stroke plan's warfarin, below the inserts' clearance limit are withheld and logged (`renal.discharge_dose.withheld_home_medication` for a home one); no other anticoagulant is substituted.

The same cut ends the ICU course of an open stay (Issue #4343): an ICU discharge day after the snapshot day is dropped (the patient is still in the ICU, and FHIR `Encounter.classHistory` ends with an open ICU period), and an ICU transfer day after it is dropped with the transfer (spec: `docs/design-guides/encounter-lifecycle-and-export-spec.md` section 3).

The discharge reconciliation keeps the agent the patient takes for a rule listed in `drug_safety.discharge_reconciliation_keeps_taken` (Issue #4284: two DOACs): `_has_reconcile_conflict` calls `_keep_taken_agent`, which keeps the current home medication whichever came first and leaves the protocol's agent off, logging it whether or not it was given under `DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE` (`modules/_shared.py`; `discharge.reconcile.taken_agent_kept`); the discharge summary's hospital course states it with the anticoagulant that continues.
A bleed's hold of an antithrombotic reaches the discharge prescription through its stop markers (Issue #4294): `complication_discharge_effects` gives `held_antithrombotics` (`clinical_course.complication_actions.held_antithrombotics`: the anticoagulants and antiplatelets an oral or complication-treatment order of which a `complication_hold` marker stopped and nothing restarted). `_add_continue_at_discharge` passes `hemorrhage=` to the plan's `discharge_specs`, which then gives no anticoagulant and no antiplatelet, and `_hold_bleed_antithrombotics` queues each held drug that is not a home medication as a discharge hold under `DISCHARGE_BLEED_WITHHOLD_RULE` (`discharge.hold.bleed`), which the discharge summary and the discharge instructions state.

`_dose_for_renal` tells the renal rule whether the prescription's anticoagulant treats venous thromboembolism (`renal.renal_antibiotic_dose.treats_venous_thromboembolism`: a pulmonary embolism or deep vein thrombosis stay, or such a chronic condition), and `_generate_home_medication_orders` passes the stay's disease to the admission order's decision (Issue #4285): the Japanese apixaban and rivaroxaban inserts contraindicate that indication below a clearance of 30 mL/min, the US rivaroxaban label below 15 mL/min.

The in-hospital order of a continued home medication of a drug with an oral renal band is decided by the same band (Issue #4319): after the label-dose step, `_generate_home_medication_orders` calls `order.renal_placement.decide_home_medication_renal_dose` (the band function of `oral_band_decision`, through `renal.renal_antibiotic_dose.oral_renal_dose_at_placement`) for the clearance of the patient's usual creatinine at the order time; a lowered dose is ordered with an intent that names it and the home dose (`order_intent.home_med_renal_label_dose`), a clearance the label rules out leaves the drug unordered and logs it like a renal admission hold (`renal.home_medication_dose.withheld`), and the order records the clearance (`renal.home_medication_dose.clearance_recorded`).

A home medication the discharge withheld for renal function is a held medication too (Issue #4331): `helpers._note_held_medications` records each home medication at admission that the stay's safety-skip log holds for renal function (`_renal_withheld_home_medications`: the rule id `DISCHARGE_RENAL_WITHHOLD_RULE`, or the renal-impairment reason of the renal hold list) with the reason `renal` and the logged reason text, so the yearly profile leaves it out and no visit renews it. At a visit that renews prescriptions, `outpatient._restart_renal_holds` re-evaluates the discharge's renal rules with the visit's creatinine (`_renal_rule_at_visit`; the visit passes its lab results to `_renewal_prescription`; Issue #4548: the visit's renal state is not read) and restarts the drug only when no rule withholds it; a visit without a creatinine keeps the hold.

A home anticoagulant or antiplatelet an intracranial bleed held is a held medication too (Issue #4337): `discharge_rx._hold_bleed_antithrombotics` takes it off the discharge prescription and logs it under `DISCHARGE_BLEED_WITHHOLD_RULE` when the complication effects name its hold as kept at discharge (`discharge_held`), and `helpers._note_held_medications` records each home medication at admission so logged (`_bleed_withheld_home_medications`, the shared `_logged_home_medication_holds` of the renal holds) with the reason `bleed` and the logged reason text. No visit restarts it (the hemorrhagic stroke protocol's restart rule is not applied to a hemorrhagic transformation); a later discharge prescription that carries the drug ends the hold.

A home medication held at discharge for acute kidney injury restarts when a creatinine recheck shows recovery (Issue #4350): `helpers._note_held_medications` also records a home medication the AKI course held at discharge (`_aki_held_home_medications`, the reason `aki`) and gives each hold whose restart rule reads the renal recovery the patient's usual creatinine as its baseline, the stay's lowest creatinine only for a patient without a physiological profile (`_note_baseline_creatinine`, Issue #4433). `outpatient._renewal_prescription` re-evaluates the held medications at a visit that renews prescriptions and at the post-discharge visit (`post_discharge`, the recheck the discharge instruction announces); `_resume_held_medications` passes the visit's creatinine (`_visit_creatinine`, also read by `_renal_rule_at_visit`) to `disease.discharge_holds.is_resumption_due` and restarts a `renal_recovered` drug only when the discharge's renal rules do not withhold it at the visit. A post-discharge visit that restarts a drug renews the prescription (`held_medication.resumed.is_renal_recovered`, `held_medication.resume.renal_rule_withholds`, `held_medication.recorded.aki`).

A visit that renews prescriptions writes a drug only when its supply runs out (Issue #4785): `prescription_supply` (`OutpatientVisitLedger`) records, per drug, the end of the discharge prescription's or last renewal's supply and its dose (`prescription_supply.note_supply`, from `helpers._deactivate_to_layer1` and `_renewal_prescription`), and `supply_covers` leaves out a drug whose supply runs more than `chronic_followup.yaml::_prescription_renewal.refill_margin_days` past the visit (`outpatient_renewal.supply_covered`); a drug with no supply on record, a changed dose or a supply within the margin is renewed, and a visit with nothing to renew writes no prescription. Draws nothing.

The day loop names a hospital day with one clock (Issue #4385): `daily_loop.loop_day_order_time` times every order of the archetype work-up, stop and start, the day-3 escalation and the stroke plan step of a loop day (day 0 two hours after admission, day N >= 1 between 10:00 and noon of its calendar date), so a complication of that day (noon onset, markers at 13:00) comes after the day's course change in time as in call order and its hold stops it. `daily_loop._place_medication_orders` does not place a medication of a drug class a complication held or stopped earlier in the stay (`clinical_course.complication_actions.has_complication_hold_on`).

The complication an archetype day's `complication_treatment` treats is recorded (Issue #4400): `daily_loop._start_archetype_treatments` records it through `daily_loop._record_complication`, the writer `_apply_complications` uses for a drawn complication (onset day, noon-of-day onset, `source="daily_loop"`), unless the stay already has it, and `_apply_complications` neither records nor treats again a drawn complication the record already has (`_has_complication`); the draws of the stay are unchanged.

The discharge day is charted up to the discharge (Issue #4430): the loop charts hospital days `0 .. actual_los - 1`, and the discharge falls on the calendar day `actual_los`, so after the loop `daily_loop._discharge_day_doses` starts that day (vasoactive wean, ketoacidosis transition, maintenance IV-fluid stop) and charts the orders still running with the stay's holds (the staff draw is on the stay's RNG); `DailyLoopResult.discharge_day_mars` carries the whole calendar day, and `inpatient._record_discharge` keeps the doses at or before the drawn discharge time (`medication_pipeline.doses_before_discharge`) before `missed_single_doses` runs. Nothing is charted after a death; the view at the end date (`snapshot_view.py`) drops what an open stay would have after the snapshot.

The stay's intracranial-bleed hold is recorded once in the daily loop (Issue #4457): `daily_loop._stop_archetype_medications` records it for a course archetype's stop that names an action keeping its hold at discharge, `_StayComplicationActions.record_bleed_hold` for a complication's, whether or not an order was there to hold (`complication_actions.record_stay_bleed_hold`). `_apply_antithrombotic_plan` starts nothing from its time on, `_place_medication_orders` places no medication of a class it holds (`has_complication_hold_on(..., run.bleed_hold)`, Issue #4385), the complication handlers read it through the context (`bleed_hold`), and `inpatient._finalize_discharge` passes `DailyLoopResult.bleed_hold` to the complication discharge effects, which `discharge_rx._hold_bleed_antithrombotics` and the stroke plan's discharge step read (`classes_held_for_stay`).

## Saved state (`state/`)

`clinosim/simulator/state/` saves and restores the engine state between the forward loop and the finishing steps: `checkpoint.py` (the checkpoint file that names the clinosim version and commit, the configuration and the end date), `store.py` (the state as one SQLite file with a row per person, per record and per day of queued events, each with its own hash; a resume reads the rows it needs and `save_changes` writes the rows that changed into a new directory), `engine_state.py` (`save_engine_state` for the state a forward loop left), `affected.py` (which patients a resume recomputes) and `home.py` (the dataset home `HOME/state`, `HOME/state.new`, `HOME/state.prev` and `HOME/deltas/<end>`, and the replacement of the state), `ledger.py` (the per-patient digests of everything written so far, and each patient's next change date from `clinosim/next_change.py`), `delta.py` (the delta of a run against that ledger), `record_extract.py` (what the output of a patient's other records reads of a record, kept in the ledger so that a finished visit is not built again), `loaded.py` (which delta each FHIR server has acknowledged, for `clinosim load`) and `resume.py` (the settings a resumed run takes from the checkpoint and the options that conflict with it). `clinosim simulate --save-state HOME` uses them; `clinosim simulate --resume HOME` restores that state and continues the run from the day after its saved end, so the result equals one run over the whole period; see [Incremental generation](../../docs/reference/incremental-generation.md).

## Testing

```bash
pytest tests/unit -k simulator -q          # unit tests
pytest tests/integration -q                # end-to-end + byte-diff
```

About 600 test files reference `clinosim.simulator`.
Integration tests cover full-run byte-diff determinism at pinned
seeds; unit tests focus on individual pipeline stages, discharge-gate
edge cases, and threshold-constant behavior.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
