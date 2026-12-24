# Determinism and random numbers — specification

Status: **normative**. Every change that draws a random number, derives a seed, reads a clock, or adds a step that runs inside the simulation follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md). Background and the cross-platform story: [`docs/development/reproducibility.md`](../development/reproducibility.md). The summary in [`implementation-rules.md`](implementation-rules.md) §3 points here.

## 1. Principles

1. **Same options, same data.** A run is a pure function of its options (seed, population, dates, country, knobs, provider). The same options give byte-identical output across runs, machines and CPU architectures (AD-16, AD-74). That is the whole definition of determinism here. A change to code, YAML or options may change the data of other patients, stays and orders; it is not required to leave them as they were (§4).
2. **One generator factory.** Every random generator is created by `clinosim.determinism.default_rng`. Nothing else creates a numpy generator, and nothing uses Python's `random` module or global RNG state.
3. **One seed derivation.** Every seed comes from `clinosim/seeding.py`: a registered module offset or a named seed function. Seeds never come from Python's `hash()`, the clock, object ids or iteration order of a set.
4. **Draw from the stream in scope.** New randomness draws from the generator already in scope: the cohort stream for population work, the person's stream for one person's values, the stay's phase stream inside a stay. A stream of its own is created only for a reason listed in §3.1, not to keep other outputs from moving. Earlier versions of this document required per-feature isolated streams (AD-59); AD-74 retires that requirement.
5. **No clock on the generation path.** Simulated time comes from the configuration and the simulated events. The wall clock is read only for run metadata (§5).
6. **Every rule has a guard.** Each rule below names the test that enforces it; a rule without one is listed in §8.
7. **The end date stops the clock.** Nothing in the forward simulation reads the end date (`--end`, the snapshot date). The end date ends the day loop and selects the output view (`clinosim/simulator/snapshot_view.py`, `view_records_at`), which cuts the finished records once, before the post-record passes. A stay is simulated to its planned end, community deaths are drawn for whole calendar years, and a run to an earlier end date holds the first part of the records of a run to a later one. The guard `tests/unit/simulator/test_end_date_guard.py` lists, in its `ALLOWED` set with a reason each, the only modules that may read the end date: the output writers and summaries, the view and the `encounter_setup` helper it calls, the loop bounds (`engine`, `_setup`), the command line, the cache manifest (`memoize`, the snapshot a cached run was taken at), the enumeration helper, the config and metadata types, the hospital-infection cut the view calls (`hai/snapshot.py`), the antibiotic audit (its own fixed configs) and the post-record enrichers (immunization, health checkup); `tests/integration/simulator/test_end_date_independence.py` runs two end dates and compares the records up to the earlier one.

## 2. Drawing random numbers

| Rule | Canonical code | Guard |
|---|---|---|
| A generator is created only by `determinism.default_rng(seed)`. It is a proxy over numpy's PCG64. It draws `normal` / `standard_normal` / `beta` / `exponential` with bit-reproducible algorithms (`mpmath` at fixed precision) and delegates every other method (`random`, `integers`, `choice`, ...) to numpy, whose integer arithmetic is already identical everywhere. | `clinosim/determinism.py` (`default_rng`, `normal`, `beta`, `exponential`) | `tests/unit/core/test_rng_through_determinism_2529.py` (no `np.random.default_rng` outside `determinism.py`), `tests/unit/core/test_determinism.py` |
| Python's `random` module is not imported on the generation path. | — | `tests/unit/docs/test_determinism_spec_guards.py::test_no_stdlib_random` |
| A probability vector read from YAML goes through `normalize_probabilities(p, fallback="raise")` before `rng.choice(p=...)`. | `clinosim/modules/_shared.py::normalize_probabilities` | `implementation-rules.md` §4 (review) |
| A value that several layers must recompute identically from an id alone (a stable "random-looking" pick of a nurse, a side or a time in the FHIR emit or the narrative pass) uses a hash, not a generator. These helpers draw nothing, so every layer derives the same value. | `determinism.sha_quantile` / `sha_bernoulli` / `sha_normal` / `sha_lognormal` / `sha_weighted_choice` / `sha_index`; `seeding.rendezvous_pick` / `id_hashes`; `seeding.morse_fall_history_unit` | `tests/unit/core/test_hash_draws_use_determinism_2837.py` (no inline `sha256` → `int.from_bytes` draw outside `determinism.py` / `seeding.py`, ratchet list; `sha_index` / `sha_quantile` formulas), `tests/unit/modules/order/test_mar_hash_draws_2815.py` (`sha_*` draws), `tests/unit/simulator/test_ed_slot_stable_pick_2357.py` (`rendezvous_pick`), `tests/unit/modules/observation/test_morse_items_2692.py` (`morse_fall_history_unit`) |

## 3. Deriving seeds

| Rule | Canonical code | Guard |
|---|---|---|
| A module's stream is `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS[<module>], <entity key>)`. The offset is registered once, as a two-letter ASCII mnemonic of the module name stored as a 16-bit value (`"IM"` → `0x494D`, below `0x10000`), unique across modules. `identity` and `microbiology` keep their grandfathered decimal values. | `seeding.derive_sub_seed`, `seeding.ENRICHER_SEED_OFFSETS` | `tests/unit/core/test_enricher_seed_offsets.py` (unique, 16-bit, grandfathered values), `tests/unit/core/test_seeding.py` (`derive_sub_seed` formula pinned) |
| A simulation phase's stream is `derive_phase_rng(master_seed, PHASE_<name>, key)`. The phase salts are registered in `_PHASE_OFFSETS`. | `seeding.derive_phase_rng`, `PHASE_LIFE_EVENT` / `PHASE_INPATIENT_SIM` / `PHASE_READMISSION` / `PHASE_OUTPATIENT_CAL` / `PHASE_ED_VISIT` / `PHASE_DEATH_DEFERRAL` / `PHASE_ROSTER` | `tests/unit/core/test_seeding.py` |
| A recurring per-entity stream has a named seed function, so every caller derives it the same way (only the person- and stay-coherence seeds remain, see the final-state note below this table). | `seeding.py`: `baseline_vitals_seed`, `chronic_medication_seed`, `chemotherapy_regimen_seed`, `longitudinal_stage_seed`, the emergency / guardian contact and phone seeds, `marital_status_seed`, `enumeration_case_seed`, `identity_person_seed` | exercised by their callers' tests (§8) |
| A seed is computed with `hashlib.sha256`, never with `hash()` (salted per process by `PYTHONHASHSEED`). | `seeding.derive_sub_seed` | `tests/unit/docs/test_determinism_spec_guards.py::test_no_builtin_hash_call` |
| A complication action kind (a handler of `clinical_course.complication_handlers`) draws no seed of its own: the staff draw of the doses it charts (`ComplicationActionContext.chart(orders)`) is made on the stay's RNG, and a kind that needs another random number draws it through a method of the context, on the same stream (AD-72, AD-74). | `clinosim/modules/clinical_course/complication_handlers/context.py` (`chart`), `simulator/daily_loop.py::_StayComplicationActions` | `tests/unit/simulator/test_complication_treatment_3864.py::test_the_staff_draw_of_the_doses_is_made_on_the_stays_stream` |
| A person's baseline vital signs and the vital lifts of their chronic conditions are drawn from `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))`, not from the activation stream, so a condition added between two yearly profiles does not move the person's resting heart rate, blood pressure or SpO2; every caller of `activate_patient` passes its run seed as `master_seed`; the activation stream makes no draw for them. | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |
| The first stage of a chronic code that joins a person's problem list after the person's snapshots were drawn is a function of the person and the code: a simulated stay and the write-back of a replayed (cached) stay both seed it and must agree. | `seeding.longitudinal_stage_seed(person_id, icd_base)`, `longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |

Final state. AD-74 retired per-feature isolation, and the removal of every named seed function that existed only for it has landed: the population, longitudinal, activation, stay-level, clinical and perinatal decisions now draw from the generator in scope (the cohort stream, the year's life-event stream, a person's own stream, the stay's or visit's stream, an enricher's stream), and `text_seed`, the `rng_isolated` YAML flags, the `generate_monthly_events(master_seed=)` argument and the burns (draws made and discarded to keep a stream the same length) are gone. Do not add a new named seed function, a new `rng_isolated` flag or a new burn. The named seeds that remain are the ones that give one value to every place that needs it, which is coherence of one person or one stay and not isolation: `baseline_vitals_seed`, `chronic_medication_seed`, `chemotherapy_regimen_seed`, `longitudinal_stage_seed`, the emergency and guardian contact (and phone) seeds, `marital_status_seed`, `identity_person_seed` and `enumeration_case_seed`. The yearly activation recomputes a person's medication on the person's own stream, so `_required_coverage_fills` keeps its SHA-salted choice (a draw there would move the later drugs when a stage changes). The refusal and the timing jitter of a medication administration (`order/mar.py`) stay hashes of the administration, because the renal dose review charts an order alone to read its dose times (`renal_placement._doses_at`) and they must equal the times the stay's MAR charts. The roster is generated once before the population from its own stream, `derive_phase_rng(master_seed, PHASE_ROSTER, "roster")`. Several values stay hashes of an id because several layers or several yearly passes recompute them: the echo phenotype and LVEF of a stay (`imaging/cardiac_report.py`, several echo orders of one stay must agree), the ventricular rate of an arrhythmia stay (ED vitals and stay vitals), the encounter anthropometry (`encounter_anthropometry.py`, recomputed by the FHIR emit, the narrative and the checkup), the JP copay income quantile (a person trait shown at every visit), the once-only fixed-age pediatric visit day and attendance (evaluated again every year, so the answer must not change) and the shift-note author (`nursing/engine.py`, a pure planning function of the document module). The decision to decline intubation is drawn once, at the first airway escalation, and kept on the run (`_Run.airway_decided`) because several steps ask for it, and the resuscitation duration, drawn after the stay by an enricher, uses `ENRICHER_SEED_OFFSETS["resuscitation"]` like `code_status`.

### 3.1 What stays, and why

| Kept | Why |
|---|---|
| `clinosim/determinism.py` (`default_rng` proxy, `normal` / `beta` / `exponential`) | Cross-platform bit-reproducibility, the one part of the definition that needs special code (AD-16). |
| `--cache-dir` (F4 memoize of the person cache), `derive_phase_rng` and the `PHASE_*` streams | The cache and the phase streams make a cohort cheap to regenerate and keep stay-level work independent of how many people came before it. They are a structure of the run, not a per-feature isolation. |
| Enricher sub-seeds (`derive_sub_seed`, `ENRICHER_SEED_OFFSETS`, `api.py`) | An enricher's stream is keyed by the entity it enriches, so enrichers that run after the stay need no shared cursor. |
| `rng.spawn(len(persons))` per-person streams | One person's draws come from the person's own stream. |
| Per-person streams that keep one person's values the same across that person's yearly re-activation: baseline vitals, chronic medication, chemotherapy regimen, emergency and guardian contact, marital status | The same person must not change resting heart rate, regimen, contact or marital status from one year's profile to the next. This is person coherence, not isolation from other features. Marital status is drawn once from its own seed and then stored, so the stored value (not the seed) keeps it fixed across years. |
| `sha_*` and other stateless id-derived values that the FHIR emit, the narrative pass or several layers recompute | Layers that cannot share a stream must derive the same value from the same id. |
| Ordering helpers: `rendezvous_pick`, `id_hashes`, sorted iteration (§7) | Stable order and stable pool membership; they draw nothing. |
| Wall-clock guards (§5) | The generation path reads no clock. |
| `scripts/reproduce.sh` and the refactor-diff tooling (§6) | They check the definition and prove that a refactor changes nothing. |
| `enumeration_case_seed` | An enumerated case is named by its seed so it can be replayed. |

## 4. Changing outcomes

A change to code, YAML or options may change the output of patients, stays and orders it does not target. This is allowed, because determinism is "same options, same data" (§1), not "other outputs stay as they were". A new feature, field, module or fix therefore:

1. **Draws from the stream in scope** (§1.4). It needs no new stream, hash or discarded draw to protect other outputs.
2. **Derives instead of drawing** where the value follows from data already generated (the side of a paired imaging study, the side of a stroke, the Morse fall-history item). That is a modelling choice, not an isolation measure.
3. **States in the PR which outputs moved and why**: the changed paths (e.g. `orders[].result`, `persons[]` chronic conditions), the number of patients that differ, and the reason (a model change, or the same fact now drawn from another stream). The comparison is of cohorts built from the same base commit (§6).
4. **A refactor-only PR still shows a CIF and FHIR byte-diff of 0** against master built from the same base commit (§6). A refactor is the one kind of change that may not move any output.

## 5. Clocks

| Rule | Canonical code | Guard |
|---|---|---|
| Generation reads no wall clock. Simulated times come from `--start` and the events; `--end` only stops the loop and selects the output view (§1.7). A dataclass default for a required time is the sentinel `_UNSET_DATETIME` (1970-01-01), never `datetime.now()`. | `clinosim/types/clinical.py`, `clinosim/types/encounter.py` (`_UNSET_DATETIME`) | `tests/unit/types/test_wallclock_sentinel_defaults.py`, `tests/unit/output/test_fhir_bundle_no_wallclock.py` |
| The wall clock is read only for run metadata: the Bulk Data manifest `transactionTime`, `_generator_metadata.json`, the CIF metadata `generation_timestamp`, the narrative version's `generated_at`, CLI defaults (`--end` defaults to yesterday) and reports. These values are not part of the byte-diff. | the files allowed in the guard | `tests/unit/docs/test_determinism_spec_guards.py::test_wall_clock_only_in_run_metadata` |

## 6. Verifying

- `bash scripts/reproduce.sh` reproduces a run and compares sha256 of every output file.
- A refactor-only change shows a CIF and FHIR byte-diff of 0 against master built from the same base commit (US and JP).
- A refactoring is shown with `scripts/refactor-diff.sh <base> <head>`, which adds the forced-scenario corpus (`tests/refactor_corpus/`) to the US and JP cohorts and prints how often each moved path fired (`docs/development/testing.md`). The fired counters (`clinosim/fired_counters.py` `count`) draw nothing and are written into neither CIF nor FHIR, so a counter call never draws; guard: `tests/unit/core/test_fired_counters_3976.py`. `ForcedScenario.force_complications` is read by `run_forced` only, never by a population run (`tests/unit/simulator/test_forced_complications_3976.py`).
- A change that alters outcomes compares cohorts from the same base commit. The PR lists the changed paths (e.g. `orders[].result`, `microbiology`) and the number of patients that differ (§4), so a reviewer sees what moved.
- A test reaches a path by forcing it, not by choosing a seed (`tests/factories/stays.py::build_stay`, the `stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` hands the stay a population death date; the mortality draw is made as before) and `ForcedScenario.force_alive_through_day` (no release before the day, the stay ceiling past it, a mortality draw that is made and ignored up to it; `daily_loop._dies_today`) are read by `run_forced` only and are unset in every population run, so a run with them unset is byte-identical to one without the fields; guard: `tests/unit/factories/test_stay_factory_4591.py`.
- The per-patient decision log (`clinosim/decision_log.py`, `clinosim simulate --decision-log`, Issue #4594) is observability like the fired counters: off by default, it draws no random number, no simulation code reads it, and it is written to `<output-dir>/decisions.log`, a name that ends in `.log` so that neither `tests/refactor_corpus/run_corpus.py` `compare` nor the hash of `scripts/reproduce.sh` (every `*.json` and `*.ndjson`) sees it; guard: `tests/unit/log/test_decision_log_4594.py`.

## 7. Iteration order and caches

- A walk over a set or dict that feeds a draw is sorted first. The order of an unsorted set depends on string hashing.
- The return value of an `@lru_cache` loader is shared; it is never mutated (`implementation-rules.md` §3).
- Enricher order (`stage` + `order`) and the `NarrativePass` walk order are fixed; changing them changes the output (§4).

## 8. Gaps

Known exceptions and rules that no test enforces. A new exception is added here with its guard allow-list entry.

| Gap | Where |
|---|---|
| Three inline hash draws predate the `sha_*` helpers and keep their own formulas, because switching would change existing output: `modules/population/encounter_anthropometry.py`, `modules/document/narrative/_narrative_utils.py`, `modules/population/_demographics.py`. Two more ratchet entries (`modules/imaging/engine.py`, `modules/encounter/engine.py`) build identifiers from a hash and draw nothing. | `_RATCHET` in `tests/unit/core/test_hash_draws_use_determinism_2837.py` (shrink-only) |
| `normalize_probabilities(p, fallback="raise")` on every YAML-sourced vector (§2) has no complete guard. `tests/unit/modules/population/test_fallback_raise_callsites.py` covers ten known call sites; a new call site is checked in review. | review |
| The named seed functions (§3) have no pinned formula. | review |
| A cached loader's return value is never mutated (§7). | review |
