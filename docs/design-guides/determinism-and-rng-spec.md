# Determinism and random numbers — specification

Status: **normative**. Every change that draws a random number, derives a seed, reads a clock, or adds a step that runs inside the simulation follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md). Background and the cross-platform story: [`docs/development/reproducibility.md`](../development/reproducibility.md). The summary in [`implementation-rules.md`](implementation-rules.md) §3 points here.

## 1. Principles

1. **Same input, same output.** A run is a pure function of its configuration (population, seed, dates, country, provider). The output is byte-identical across runs, machines and CPU architectures (AD-16).
2. **One generator factory.** Every random generator is created by `clinosim.determinism.default_rng`. Nothing else creates a numpy generator, and nothing uses Python's `random` module or global RNG state.
3. **One seed derivation.** Every seed comes from `clinosim/seeding.py`: a registered module offset or a named seed function. Seeds never come from Python's `hash()`, the clock, object ids or iteration order of a set.
4. **Local streams.** Each decision draws from a stream keyed by the entity it concerns (patient, encounter, order, day). A change to one decision therefore cannot shift the draws of another (AD-59).
5. **No clock on the generation path.** Simulated time comes from the configuration and the simulated events. The wall clock is read only for run metadata (§5).
6. **Every rule has a guard.** Each rule below names the test that enforces it; a rule without one is listed in §8.

## 2. Drawing random numbers

| Rule | Canonical code | Guard |
|---|---|---|
| A generator is created only by `determinism.default_rng(seed)`. It is a proxy over numpy's PCG64. It draws `normal` / `standard_normal` / `beta` / `exponential` with bit-reproducible algorithms (`mpmath` at fixed precision) and delegates every other method (`random`, `integers`, `choice`, ...) to numpy, whose integer arithmetic is already identical everywhere. | `clinosim/determinism.py` (`default_rng`, `normal`, `beta`, `exponential`) | `tests/unit/core/test_rng_through_determinism_2529.py` (no `np.random.default_rng` outside `determinism.py`), `tests/unit/core/test_determinism.py` |
| Python's `random` module is not imported on the generation path. | — | `tests/unit/docs/test_determinism_spec_guards.py::test_no_stdlib_random` |
| A probability vector read from YAML goes through `normalize_probabilities(p, fallback="raise")` before `rng.choice(p=...)`. | `clinosim/modules/_shared.py::normalize_probabilities` | `implementation-rules.md` §4 (review) |
| A choice that needs no stream (a stable "random-looking" pick of a nurse, a side, a time) uses a hash, not a generator. These helpers draw nothing, so adding them never shifts a stream. | `determinism.sha_quantile` / `sha_bernoulli` / `sha_normal` / `sha_weighted_choice` / `sha_index`; `seeding.rendezvous_pick` / `id_hashes`; `seeding.morse_fall_history_unit` | `tests/unit/core/test_hash_draws_use_determinism_2837.py` (no inline `sha256` → `int.from_bytes` draw outside `determinism.py` / `seeding.py`, ratchet list; `sha_index` / `sha_quantile` formulas), `tests/unit/modules/order/test_mar_hash_draws_2815.py` (`sha_*` draws), `tests/unit/simulator/test_ed_slot_stable_pick_2357.py` (`rendezvous_pick`), `tests/unit/modules/observation/test_morse_items_2692.py` (`morse_fall_history_unit`) |

## 3. Deriving seeds

| Rule | Canonical code | Guard |
|---|---|---|
| A module's stream is `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS[<module>], <entity key>)`. The offset is registered once, as a two-letter ASCII mnemonic of the module name stored as a 16-bit value (`"IM"` → `0x494D`, below `0x10000`), unique across modules. `identity` and `microbiology` keep their grandfathered decimal values. | `seeding.derive_sub_seed`, `seeding.ENRICHER_SEED_OFFSETS` | `tests/unit/core/test_enricher_seed_offsets.py` (unique, 16-bit, grandfathered values), `tests/unit/core/test_seeding.py` (`derive_sub_seed` formula pinned) |
| A simulation phase's stream is `derive_phase_rng(master_seed, PHASE_<name>, key)`. The phase salts are registered in `_PHASE_OFFSETS`. | `seeding.derive_phase_rng`, `PHASE_LIFE_EVENT` / `PHASE_INPATIENT_SIM` / `PHASE_READMISSION` / `PHASE_OUTPATIENT_CAL` / `PHASE_ED_VISIT` | `tests/unit/core/test_seeding.py` |
| A recurring per-entity stream has a named seed function, so every caller derives it the same way. | `seeding.py`: `panel_specimen_seed` (lab panel), `individual_lab_seed` (lab order), `chronic_medication_seed`, `discharge_prescription_seed`, `ambulatory_visit_length_seed`, `issue939_procedure_seed`, `chronic_augment_sex_seed`, `chronic_isolated_seed`, `longitudinal_event_seed`, `perinatal_delivery_seed`, `chemotherapy_regimen_seed`, `daily_output_seed`, `text_seed`, `radiation_therapy_seed`, `avpu_day_seed`, `newborn_seed`, `pregnancy_outcome_seed`, `newborn_conditions_seed`, `enumeration_case_seed`, `identity_person_seed` | `tests/unit/core/test_seeding.py` (formula pinned for `panel_specimen_seed`), `tests/unit/core/test_rng_through_determinism_2529.py` (`text_seed` formula pinned); the other named seeds are exercised only by their callers' tests (§8) |
| A seed is computed with `hashlib.sha256`, never with `hash()` (salted per process by `PYTHONHASHSEED`). | `seeding.derive_sub_seed`, `seeding.text_seed` | `tests/unit/docs/test_determinism_spec_guards.py::test_no_builtin_hash_call` |
| A complication action kind's randomness (a handler of `clinical_course.complication_handlers`) comes from a generator seeded by `complication_action_seed(kind, encounter_id, day, complication)`, the `text_seed` of `complication-action:{kind}:{encounter_id}:{day}:{complication}`: the salt names the kind, so a new kind adds no entry to `seeding.py`, and no handler draws from the stay's RNG (AD-72). The antibiotic and treatment steps keep `complication_antibiotic_seed` and `complication_treatment_seed`. | `clinosim/modules/clinical_course/complication_handlers/context.py` (`complication_action_seed`) | `tests/unit/modules/clinical_course/test_complication_handlers_4183.py::test_a_new_kind_seed_is_a_named_digest_of_the_kind` (formula pinned) |
| A person's baseline vital signs and the vital lifts of their chronic conditions are drawn from `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))`, not from the activation stream, so a condition added between two yearly profiles does not move the person's resting heart rate, blood pressure or SpO2; every caller of `activate_patient` passes its run seed as `master_seed`; the activation stream still makes (and discards) the draws it made for them, so no other draw of the person moves. | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |
| The first stage of a chronic code that joins a person's problem list after the person's snapshots were drawn comes from a person-scoped generator, never from a shared stream. | `seeding.longitudinal_stage_seed(person_id, icd_base)`, `longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |

## 4. Keeping changes RNG-neutral

A new feature, field, module or fix must not move the draws of anything it does not change. In order of preference:

1. **Draw nothing.** Derive the value from data already generated, or from a hash (§2 last row). Examples: the side of a paired imaging study (`imaging_laterality`), the side of a stroke (`disease.laterality.stroke_weakness_side`; the lesion side `stroke_lesion_side` is its opposite, one value per stay shared by the admission exam and the head imaging reports), the nurse giving a placed-order dose (`placed_order_mar.stable_nurse`), the Morse fall-history item.
2. **Draw from a new local stream.** Key a sub-seed by the entity (`derive_sub_seed(seed, offset, f"{encounter_id}:{specimen}:{n}")`). Register a new offset for a new module.
3. **Never insert a draw into an existing stream**, reorder its draws, or make a draw conditional on new data. All three shift every later draw of that stream. They also shift every patient cached behind it (F4 memoization of the person cache).

When a change must alter outcomes (a model change), the PR states which streams moved and shows the cohort effect (§6).

## 5. Clocks

| Rule | Canonical code | Guard |
|---|---|---|
| Generation reads no wall clock. Simulated times come from `--start` / `--end` and the events. A dataclass default for a required time is the sentinel `_UNSET_DATETIME` (1970-01-01), never `datetime.now()`. | `clinosim/types/clinical.py`, `clinosim/types/encounter.py` (`_UNSET_DATETIME`) | `tests/unit/types/test_wallclock_sentinel_defaults.py`, `tests/unit/output/test_fhir_bundle_no_wallclock.py` |
| The wall clock is read only for run metadata: the Bulk Data manifest `transactionTime`, `_generator_metadata.json`, the CIF metadata `generation_timestamp`, the narrative version's `generated_at`, CLI defaults (`--end` defaults to yesterday) and reports. These values are not part of the byte-diff. | the files allowed in the guard | `tests/unit/docs/test_determinism_spec_guards.py::test_wall_clock_only_in_run_metadata` |

## 6. Verifying

- `bash scripts/reproduce.sh` reproduces a run and compares sha256 of every output file.
- A change that should be output-neutral shows a CIF and FHIR byte-diff of 0 against master built from the same base commit (US and JP).
- A refactoring is shown with `scripts/refactor-diff.sh <base> <head>`, which adds the forced-scenario corpus (`tests/refactor_corpus/`) to the US and JP cohorts and prints how often each moved path fired (`docs/development/testing.md`). The fired counters (`clinosim/fired_counters.py` `count`) draw nothing and are written into neither CIF nor FHIR, so a counter call is always RNG-neutral; guard: `tests/unit/core/test_fired_counters_3976.py`. `ForcedScenario.force_complications` is read by `run_forced` only, never by a population run (`tests/unit/simulator/test_forced_complications_3976.py`).
- A change that alters outcomes compares cohorts from the same base commit. The PR lists the changed paths (e.g. `orders[].result`, `microbiology`) and the number of patients that differ, so an unexpected stream shift is visible.
- A test reaches a path by forcing it, not by choosing a seed (`tests/factories/stays.py::build_stay`, the `stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` hands the stay a population death date; the mortality draw is made as before) and `ForcedScenario.force_alive_through_day` (no release before the day, the stay ceiling past it, a mortality draw that is made and ignored up to it; `daily_loop._dies_today`) are read by `run_forced` only and are unset in every population run, so a run with them unset is byte-identical to one without the fields; guard: `tests/unit/factories/test_stay_factory_4591.py`.
- The per-patient decision log (`clinosim/decision_log.py`, `clinosim simulate --decision-log`, Issue #4594) is observability like the fired counters: off by default, it draws no random number, no simulation code reads it, and it is written to `<output-dir>/decisions.log`, a name that ends in `.log` so that neither `tests/refactor_corpus/run_corpus.py` `compare` nor the hash of `scripts/reproduce.sh` (every `*.json` and `*.ndjson`) sees it; guard: `tests/unit/log/test_decision_log_4594.py`.

## 7. Iteration order and caches

- A walk over a set or dict that feeds a draw is sorted first. The order of an unsorted set depends on string hashing.
- The return value of an `@lru_cache` loader is shared; it is never mutated (`implementation-rules.md` §3).
- Enricher order (`stage` + `order`) and the `NarrativePass` walk order are fixed; changing them is a stream change (§4).

## 8. Gaps

Known exceptions and rules that no test enforces. A new exception is added here with its guard allow-list entry.

| Gap | Where |
|---|---|
| Three inline hash draws predate the `sha_*` helpers and keep their own formulas, because switching would change existing output: `modules/output/fhir_r4/labs/anthropometrics.py`, `modules/document/narrative/_narrative_utils.py`, `modules/population/_demographics.py`. Two more ratchet entries (`modules/imaging/engine.py`, `modules/encounter/engine.py`) build identifiers from a hash and draw nothing. | `_RATCHET` in `tests/unit/core/test_hash_draws_use_determinism_2837.py` (shrink-only) |
| `normalize_probabilities(p, fallback="raise")` on every YAML-sourced vector (§2) has no complete guard. `tests/unit/modules/population/test_fallback_raise_callsites.py` covers ten known call sites; a new call site is checked in review. | review |
| The named seed functions other than `panel_specimen_seed` and `text_seed` (§3) have no pinned formula. | review |
| A cached loader's return value is never mutated (§7). | review |
