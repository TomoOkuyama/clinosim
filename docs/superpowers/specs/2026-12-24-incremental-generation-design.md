# Incremental generation — design

Status: approved by the maintainer on 2026-12-24. Baseline: `origin/master` at `dd4ccd38f`. Every `path:line` refers to that commit. **(verified)** = re-read in the code for this design. **(reported)** = from a read-only survey of the engine, not re-read. No cohort and no test was run for this design.

---

## 1. Intent

A user generates a dataset for a period, loads it into a FHIR server and deletes the files. Later they generate the next period for **the same patients**: from the day after the previous end date to a given date, or by default to yesterday. They load only what is new or changed. They repeat this, for example once a year or once a month.

Example:

```
clinosim simulate --country US --seed 42 --start 2025-01-01 --end 2025-12-31 --save-state -o out/2025
clinosim load out/2025/fhir_r4 --server ... --delete-after-load
clinosim simulate --resume out/2025 -o out/2026-06          # to yesterday
clinosim load out/2026-06/fhir_r4 --server ... --delete-after-load
```

The maintainer chose, among two approaches (section 4), to **save the complete engine state** at the end date and continue the computation from it.

## 2. Goals, non-goals, anti-goals

Goals
- G1. `simulate --resume <previous output>` continues the simulation from the saved state to `--end` (default: yesterday), without re-simulating the earlier period.
- G2. **Equivalence** (the maintainer's requirement). Example: data generated for 2024-01-01 to 2024-12-31 and then incrementally generated to 2025-12-31 is the same as data generated for 2024-01-01 to 2025-12-31 in one run. In general: for the same options, generating `[S, E1]` and then resuming to `E2` gives the same data as generating `[S, E2]` in one run. Concretely: the FHIR output of the long run equals the FHIR output of the first run with the resume delta applied (new and changed resources upserted, removed resources deleted), resource by resource, byte for byte, apart from run metadata (Bundle ids, `transactionTime`, manifests). A test enforces this (section 8).
- G3. The resume run writes a **delta** in every format: for FHIR the resources that are new or whose content changed since the previous run and the ids of resources that no longer exist; for CIF and CSV the new and changed records and the keys of records to replace or delete (5.5). The used-codes catalog of the resume run describes the delta.
- G4. `clinosim load --delete-after-load` deletes the loaded output once every resource loaded without error, and keeps the saved state.
- G5. A resume can itself be resumed (a chain of any length).

Non-goals
- Resuming with a different clinosim version, seed, country, population, start date, hospital configuration or set of formats. The resume refuses with a clear message; the user regenerates from the start.
- A portable or documented state format. The state is an internal file of one clinosim version.
- Changing the period of a past run (back-filling).
- Replacing the existing `--cache-dir` (F4 memoize). It stays as it is. Section 10 notes the overlap.

Anti-goals (a failure even if it "works")
- A resume that silently differs from the long run. Any difference the equivalence test finds is a bug, not an accepted drift. There is no exclusion list like the one in `tests/unit/simulator/test_engine_cross_cursor.py`.
- A resume that loses or duplicates clinical facts at the boundary: a stay open at `E1` that never gets a discharge, a follow-up visit or readmission that disappears, a pregnancy that restarts, a person aged twice in one year.
- Lowering the quality of ordinary (non-incremental) runs to make resume possible.

## 3. Constraints found in the code

C1. **The simulation reads the end date today, so its course depends on it.** A run ending `E1` and a run ending `E2` already differ before `E1`:
- Events after the cutoff are dropped from the queue, not kept: monthly life events, ED slots, each year's healthcare calendar (generated in January), post-discharge follow-ups, rehabilitation sessions, readmissions, newborn calendars, delayed-chemotherapy rechecks and wound-care visits. See `in_window` and its callers at `clinosim/simulator/phases/_forward_loop.py:155-212` **(verified)**.
- A stay whose planned discharge is after the snapshot is cut while it is simulated: status `IN_PROGRESS`, no discharge, no death, no discharge prescription (`clinosim/simulator/inpatient.py:1494-1554` **(verified)**, similarly in `unknown_condition.py` and `perinatal.py` **(reported)**). The consequences are then never applied to the person: discharge medications, `last_discharge_date`, the in-hospital death, the bed release in `_DispatchState.active_discharges` and the follow-ups (`_dispatch.py:342-354`, `_post_discharge.py:33-35` **(reported)**).
- `known_death_date(person, cutoff)` hides from a stay a death drawn for after the cutoff (`clinosim/modules/population/vital_status.py:79-89` **(reported)**).
- The community-death draw of the last year uses the exposure up to the window end: `p = 1-(1-q)^(span/year_days)` (`clinosim/modules/population/aging.py:~447-486`, `mortality.py:180-206` **(reported)**). A newborn's birth-year death reads the window too (`person_init.py:~139` **(reported)**).
- A preoperative visit dated before the window start is skipped (`phases/_preoperative.py:~79-95` **(reported)**). After a resume, the visit for an admission just after `E1` would be lost.

C2. **No random stream needs saving.** Every draw comes from a sub-generator derived from the seed and an event key (`clinosim/seeding.py:49, 200-231` **(reported)**). Streams that advance are scoped to one month, one year or one event (`month_rng`, `rng.spawn(len(persons))` in the aging pass and the healthcare calendar, `EDSlot.rng`, the stay RNG). What must be saved is the mutable world those streams read.

C3. **The world state is large and shared by reference.** It has to be saved with object identity intact:
- `PopulationRegistry`: households share `PersonRecord` objects with `persons`. **(reported)**
- `patient_cache` profiles: every `CIFPatientRecord.patient` is the cached profile object. Profiles share `visit_ledger` with their person. **(reported)**
- `patient_records`, `HospitalState` (including its `_pending` heap), `_DispatchState`, `visit_day_spans`. **(reported)**
- The loop-local `EventQueue` (whose `post_discharge` payloads reference records), the `EDSlotSampler` (`carry`, `prefix_share`) and `known_persons` (`_forward_loop.py:151-153` **(verified)**).
- The module-level `newborn.engine._PERINATAL_BASELINE_EMITTED`. **(reported)**

C4. **Work that runs only at the start of a run** must not run again on resume:
- `generate_population` for the first day of the window (Issue #5044).
- `initial_snapshot` of the longitudinal history (it raises if a history exists).
- The POST_POPULATION enrichers (allergy, identity, the BMI and the three condition enrichers).
- The `i == 0` clause of the loop, which ages a window that starts mid-year (`_forward_loop.py:186` **(verified)**). This clause also generates the year's calendar, which opens pregnancy periods and is not idempotent.
**(reported, except the loop clause)**

C5. **Passes after the loop read and rewrite the whole record set**, so earlier records change when later data arrives. These are:
- `sync_profile_death_dates`
- `reconcile_chronic_onsets`
- the POST_RECORDS enrichers: immunization (as-of the snapshot), medication monitoring, health checkup, stage refresh and others
- the narrative pass (for example the "next visit" sentence)
- the FHIR conversion, through whole-cohort tables such as `prescription_closures`, `first_seen_by_patient`, the problem-list Conditions, the Coverage status against the snapshot, Goal status, and the drops after death and after the snapshot

These passes must run over **all** records on resume, not only the new ones. **(reported)** These passes also mutate the shared objects, so the state must be saved **before** they run.

C6. The FHIR conversion reads the CIF files from disk and keeps the first written `(type, id)` (`builder.py:234-262` **(reported)**). Resource ids are stable hashes of structural keys (`fhir_r4/lib/ids.py:82-118` **(reported)**). A resource's id therefore stays the same across runs, and only its content can change. This makes a delta by `(type, id)` possible.

## 4. Approaches

Two approaches were put to the maintainer:

1. **Save the complete engine state** at the end date, and resume the same computation from it. Equivalence with a long run is testable byte for byte. The state is valid for one clinosim version only and grows with the population and the history. **Chosen.**
2. **Carry over only the clinical state** (living persons, chronic conditions and stages, ongoing medications, scheduled visits, open stays, id mapping) in a defined format, and rebuild the population from it. This might survive version upgrades and is smaller. But it can never equal a long run, and every boundary artefact would need its own check. Not chosen.

Within approach 1, there are two ways to deal with C1:

- 1a. **Make the simulation independent of the end date** (chosen, section 5.1). The engine always simulates as if the run went on. The end date decides only where the loop stops dispatching and what the output shows. A run to `E1` is then exactly the first part of a run to `E2`, so equivalence follows by construction.
- 1b. Keep the end-dependent simulation and "repair" the boundary on resume: re-simulate the open stays, re-draw the last year's deaths, re-queue the dropped events. Every repair is a place where resume and the long run can differ, and C1 lists at least six. Rejected.

## 5. Design

### 5.1 The end date stops the clock; it does not change the course

Rule: **nothing in the forward simulation reads the end date or the snapshot.** The end date has exactly two effects:
- (a) the loop dispatches events dated up to and including the end day, and then stops;
- (b) the output is a view of the records at the end date.

The `ctx.cutoff` value, `snapshot_dt` and `config.snapshot_date` are then read only by the loop's stop condition and by output-view code. A guard test (section 8) enforces this. It checks the signatures, or a grep of the simulation modules, for reads of the snapshot.

Changes:
1. **Queue, do not drop.** Every event the loop would have dropped as "after the cutoff" is pushed to the queue. These include monthly life events, ED slots, the calendar, follow-ups, rehabilitation sessions, readmissions, newborn calendars, rechecks and wound care. `pop_through` stops at `min(month end, end day)`. What remains in the queue is the future. `in_window` keeps only its lower bound (the window start).
2. **Mid-month end.** The month's life events and ED slots are drawn for the whole month, as today. The ones after the end day stay in the queue. On resume, the loop continues inside that month without drawing the month again. Year-start work (aging, calendar) runs only at January. On resume it never runs for a year already started (the C4 `i == 0` case applies only to a fresh run).
3. **Stays are simulated whole.** The `planned_discharge > snapshot_dt` branch and the cut helpers (`cut_open_stay_at_snapshot`, `cut_open_stay_course_at_snapshot`, `withhold_results_after_snapshot`, `hai.snapshot.cut_at_snapshot`) move from the simulation into the output view (5.4). The dispatch applies a stay's consequences from the whole stay, whatever the end date. These consequences are discharge medications, the death, the bed release and the follow-ups, and every one is dated, so date-gated logic (`in_population_at`) still sees them only from their own date.
4. **Deaths are drawn for the whole year.** The community-death exposure covers the calendar year from `max(Jan 1, window start, birth)`. It is not cut at the window end. The newborn birth-year death is the same. `known_death_date` no longer takes a cutoff: a stay sees the person's drawn death, as it would in a long run. The output view hides a death after the end date, as `sync_profile_death_dates(as_of=...)` does today.
5. **Look-back visits after a resume.** The preoperative visit (and the ED phase of an admission through the ED) is created with its admission. It is kept if it falls on or after the window start of the **first** run. It is not tested against the current run's start.

Effect on ordinary runs: records near the end date change. Examples are a stay open at the end date whose course before the end date differed because the death or discharge was hidden, and last-year death dates. The first PR of section 9 measures how many records change, and why, on US and JP p=1000. It is a MINOR version change (CIF changes). The maintainer approved this change to ordinary runs on 2026-12-24. The quality argument is that the data before the end date no longer depends on when the run happens to stop.

**Post-record passes follow the same rule for what they date.** The immunization history is built by a post-record pass that reads the end date, and the delta of 5.5 is small only if the doses up to an earlier end date stay as they were. The rule (issue #5163): for any E1 < E2, the doses dated on or before E1 (vaccine, date, lot, status, dose number, encounter, administering person) are the same whether the run ends at E1 or E2. Each dose slot draws from its own stream; reference dates are the window start, not the end; a dose moves only to a visit on or before its date (the earliest one of the 120 days up to it), and a vaccination visit takes only a dose due on or after it; the list is cut at the end date after every dose has its final date. Details: `clinosim/modules/immunization/README.md`.

### 5.2 The saved state

- **Where.** `HOME/state/` (5.9), holding the core, the patient store (5.10) and `checkpoint.json`. The JSON holds: clinosim version, seed, country, catchment population, first start date, end date, hospital configuration hash, format list, terminology identity, a content hash of the pickle, and the chain of previous end dates.
- **When.** Only with `--save-state`, and always on a resume run (so the chain continues).
- **Taken** at the end of the forward loop, before `sync_profile_death_dates`, `reconcile_chronic_onsets`, POST_RECORDS and any output (C5). The engine keeps that raw state and runs the post-loop passes on a deep copy for output.

  Builder's call: copy the records instead if profiling shows the deep copy is the cost. A cheaper alternative is pickling the state to disk first and running the passes on the live objects.
- **Contents.** Split into a core and patient partitions as described in 5.10. Together they hold the following, with shared references surviving (C3):
  - `population`
  - `patient_cache`
  - `patient_records`
  - `hospital_state`
  - `dispatch_state`
  - `visit_day_spans`
  - `inpatient_stays`, or rebuilt from the records
  - the event queue, as `(date, kind_order, datetime, seq, event)` tuples plus the next sequence number, not the `itertools.count`
  - the ED sampler's `carry`, `n_slots` and `prefix_share`
  - `known_persons`
  - the counters `n_life_events` and `n_hospital_events`
  - `_PERINATAL_BASELINE_EMITTED`
  - the FHIR ledger (5.5)

  Objects that are regenerated from configuration are not saved. These are the roster (from `PHASE_ROSTER`), `hospital_ops`, protocols and loaded YAML.
- **Format.** `pickle` with gzip. It is the only format that keeps object identity without writing a serializer for every dataclass. Loading a pickle runs code, so the docs state that a user should resume only from a state they produced themselves, and the loader checks the content hash in `checkpoint.json` first. Builder's call: a faster compressor if gzip dominates.
- **Size.** Unknown. It grows with the population and the length of history, because all records are kept (C5 needs them). The first state PR measures it at p=1000, 10000 and 100000 for one year and reports it in the docs.

### 5.3 Resume

`clinosim simulate --resume <previous output dir> [-o DIR] [--end DATE]`
1. Read `checkpoint.json`. Refuse with a clear message if the clinosim version or the terminology identity differs, or if the user passes an option that conflicts with the saved ones (seed, country, population, start, hospital config, formats). Options not given are taken from the state. `--end` must be after the saved end date. Its default is yesterday, as for a fresh run.
2. Load the pickle, rebuild the regenerated objects (roster, protocols, configuration), restore the module-level state, and rebuild `ForwardContext` with the saved run state.
3. Skip population generation and POST_POPULATION.
4. Continue `run_forward_loop` from the day after the saved end date, with the saved queue and sampler. The loop gets a "resume" entry that starts inside the saved month and does no year-start work unless it reaches a new January.
5. Save the new state (5.2).
6. Run the post-loop passes over all records (on a copy), write CIF, run the narrative pass and the format exports as today. Then write the delta (5.5).

The window start stays the first run's start for everything that reads it (immunization `_sim_window_start`, the preoperative rule, the config hash). `config.time_range` becomes `(first start, new end)`.

### 5.4 Output view at the end date

All snapshot cuts live in one place. A pure function maps a whole record and the end date to the record as known at the end date. Today these cuts are spread over the simulation and the FHIR builder. Moving them makes the output of a run to `E` equal to the long run's records viewed at `E`.

The function covers:
- the open-stay status;
- dropping orders, results, administrations, vitals and notes after the end date;
- hiding results after the end date;
- cutting the hospital course, complications and HAI after the end date;
- hiding a death after the end date.

The FHIR snapshot reconcilers (`_reconcile_encounters_at_snapshot`, `_reconcile_conditions_at_snapshot`, `_drop_entries_after_snapshot`) stay where they are. The view feeds them.

Builder's call: apply the view in the CIF writer or just before it. Either way, the CIF that is written must be the view, so CIF and FHIR agree with each other.

### 5.5 Delta output

- The FHIR export runs over all records, as today, into a working directory.
- A **ledger** in the state maps each `(resourceType, id)` written so far to a hash of the canonical JSON of the resource, excluding `meta.lastUpdated` and any field the builder fills from the wall clock.
- On resume, the exported resources are compared with the ledger:
  - Resources that are new or whose hash changed go to `fhir_r4/<Type>.ndjson`.
  - Ids in the ledger that the new export no longer contains go to `fhir_r4/_deleted.ndjson`, one `{"resourceType": ..., "id": ...}` per line.
  - The ledger is then replaced.
- The first run (with `--save-state`) writes the full output and creates the ledger.
- **The ledger is per patient** (settled in step 4). It is one SQLite file of the state (`ledger.sqlite`), separate from the unit store: the units are written when the forward loop stops, the ledger only after the export. Its rows are `fhir(type, id, patient, digest)`, `records(key, patient, digest)` and `patients(patient, contribution)`, read and written row by row, with 32-byte digests.
- **Exporting a subset** (settled in step 4). The finishing steps, the narrative pass and the CIF, CSV and FHIR writers take a set of patients and give them exactly the output of a full export. A subset is always whole patients. No finishing step reads another patient's records today (the maternal history of a newborn is in the baby's own birth record). The run's ledger replaces the rows of those patients in the previous ledger, in one transaction on a copy in `state.new/`, and only their resources and records can be reported as deleted.
- **Resources of no patient.** `Organization`, `Location`, `Practitioner`, `PractitionerRole` and the facility's devices belong to no patient, whichever patient's record emitted them; their content does not depend on which one did. A subset run adds or updates them and never deletes them, because a patient it did not export may still refer to them. A full export (a first run, and `--full-recompute`) deletes the ones nobody refers to any more. Every other resource belongs to the patient whose record emitted it.
- **Cohort totals.** The cohort summary, the record and patient totals and the narrative manifest counts of a subset run are added up from the stored per-patient contributions. The delta carries `summary/cohort-summary.json`.
- `manifest.json` gains `"incremental": {"base_end": ..., "end": ..., "new": n, "changed": n, "deleted": n}`.
- The used-codes catalog is computed from the delta resources.
- **CIF and CSV are incremental too** (maintainer's direction, 2026-12-24), at the granularity of a CIF record (one `structural/patients/<record key>.json` file, one care episode). A record can change after it was first written (a stay that was open at the previous end, a death, a status), so pure appending would leave stale rows; the delta therefore replaces whole records:
  - CIF: the resume output holds the record files that are new or whose content changed, the narrative documents of those records, `metadata.json` and `hospital.json`, and `structural/_deleted_records.txt` listing record keys that no longer exist. A consumer that keeps a CIF directory applies it by copying the files over and deleting the listed ones.
  - CSV: every CSV row gains a `record_id` column (the CIF record key; an added column, part of the MINOR change of PR 1 or PR 4). The resume output holds, per table, the rows of the new and changed records, plus `_replaced_records.csv` listing every record key whose earlier rows must be removed before the new rows are appended (changed and deleted records). `patients.csv` is keyed by `patient_id` and written for every patient with a new or changed record.
  - The ledger (above) also holds a hash per CIF record, so "changed" is decided the same way for CIF, CSV and FHIR.
  - The full, current CIF is always in `state/` (it is part of the saved records), so nothing is lost when the output is deleted after loading.

### 5.6 Narrative

The template narrative is deterministic, but earlier notes change when later visits arrive (the "next visit" sentence). A resume runs the narrative pass over the affected patients only, with all of their records, and the delta holds the records whose files differ (5.5). The other patients' documents are neither rendered nor sent again. There is no separate narrative ledger: the digest of a record in the ledger covers its narrative files, and the ledger's per-patient counts give the narrative manifest of the whole cohort.

LLM narratives made with `clinosim narrate` are outside the resume. The delta holds template narratives, and applying it points the dataset back at the template version. An LLM version is brought up to date by running `narrate` again on the whole dataset and exporting it (see the guide); narrating the delta alone is not enough, because a note draws on the patient's other encounters. The prompt cache keeps unchanged prompts from being sent again.

### 5.7 Loader

`clinosim load ... --delete-after-load`
- After a load in which every Bundle succeeded, delete the loaded `fhir_r4/` files and the sibling `cif/` and `csv/` directories of the same output. Delete `state/` never.
- A load with any failure deletes nothing and says so.
- The deletion uses exact paths from the manifest (no recursive wildcard).

`_deleted.ndjson` is sent as `DELETE [type]/[id]` entries in transaction Bundles, after all upserts. Servers that refuse a delete are reported per resource like any other failure.

### 5.8 Settled details

- **Boundary convention.** The end date is inclusive and the cutoff is the last second of the end day, as today (`snapshot_end_of_day`, `clinosim/simulator/encounter_setup.py:113` **(verified)**). A resume continues from 00:00:00 of the next day. The loop dispatches every event dated on or before the end day; the view keeps what happened at or before 23:59:59 of it. Nothing is lost or doubled at the boundary because the queue, not the dates, carries the remaining events.
- **What counts as changed.** Every resource whose content differs from the previous run is in the delta, including earlier resources whose status or text changes because time moved on. Examples: an Encounter open at the previous end that has finished, a Coverage that ended, a Goal or MedicationRequest whose status changed, the problem-list Condition, the "next visit" sentence of the last visit, a death that is now past. Leaving any of these out would leave the server different from a long run (G2). The delta is therefore new records plus a band of earlier resources. PR 4 measures its size for one month and one year of resume at p=1000 and reports it.
- **Narrative modes.** The equivalence gate runs in template narrative mode. In LLM narrative mode, structural resources follow the gate. Narrative text follows the existing rule for LLM output: unchanged documents are taken from the narrative ledger, and new documents are generated as in any run.
- **Formats.** `fhir_r4/`, CIF and CSV are all incremental (5.5). FHIR is one directory for US and JP alike. The used-codes catalog describes the FHIR delta.
- **Deletes.** `_deleted.ndjson` is sent after all upserts, in reverse of the load order the loader already uses, so a referencing resource is deleted before the resource it references. A failed DELETE counts as a load failure, so `--delete-after-load` deletes nothing. Deletions are expected to be rare. PR 4 counts them in the equivalence runs.
- **State compatibility inside one version.** `checkpoint.json` also stores a fingerprint of the saved classes: the qualified name and the field names and types of every dataclass and pydantic model reachable from the state. A resume refuses when the version, the commit (when known) or the fingerprint differs. `--save-state` is off by default, and CI turns it on only in the tests that need it.

### 5.9 Daily operation from cron

The main use is a daily cron job that generates the next day and loads it, every day, with no inconsistency on the server (maintainer, 2026-12-24). This adds requirements that a one-off resume does not have.

- **One dataset home.** The chain lives in one directory, `HOME`, instead of a new output directory per run that the next run must find:
  - `HOME/state/` holds the current state and ledgers;
  - `HOME/deltas/<end date>/` holds each run's output (`fhir_r4/`, `cif/`, `csv/`, catalog).
  
  The first run is `simulate ... --save-state HOME`, and each later run is `simulate --resume HOME`. `-o` overrides the delta directory.
- **Atomic state.** A run writes the new state to `HOME/state.new/` and renames it over `HOME/state/` only after every output is written. The previous state is kept as `HOME/state.prev/`. A run that fails or is killed leaves the last good state untouched, and the next cron run simply starts again from it.
- **Missed days catch up.** `--end` defaults to yesterday, so a run after a missed day covers every day since the saved end.
- **Re-runs are harmless.** If the saved end is already yesterday (or the given `--end`), the run does nothing, says so and exits 0.
- **A failed load is caught up, not lost** (settled in step 5, Issue #5205). Generation does not know what was loaded: every delta is computed against the last written state, whether or not anything loads it. The **loaded ledger** is `HOME/loaded.json`, one end date per server: the newest delta whose resources that server has all acknowledged. `clinosim load` of a later delta first loads every delta after that date, oldest first, then the one named, and moves the date forward after each one that loaded without error. The server therefore converges to the long-run data.
  - Its cost is in proportion to the deltas not yet loaded, never to the history: the ledger is one date per server, and the pending deltas are found by following each `base_end` back to `HOME/deltas/<base_end>/`.
  - A load that was killed after the server accepted data and before the date was written is repeated whole. A `PUT` of the same content and a `DELETE` of an absent resource change nothing.
  - An output belongs to a home through `<output>/dataset.json` (`home`: the home relative to the output directory, `base_end`, `end`). It is not in the FHIR manifest, so that `fhir_r4/` stays byte-identical to a run without a home. A delta written with `-o` is found by that entry when it is loaded itself; as a base of a later one it must be in `HOME/deltas/<end>/`.
  - The loader refuses a delta older than the one already loaded (it would move the server back in time), and a delta whose base the server does not have and HOME cannot supply.
  - With `--delete-after-load` each delta is deleted after its date is recorded.
  - A first version of this section computed each delta against the loaded ledger instead. It was dropped: it needs a second copy of the digests of the whole history and the content of resources of patients a resume does not export, and it changes what a home that never loads writes.
- **No overlap.** A lock on `HOME/lock` (an operating-system file lock, released when its process ends, so a killed run blocks nothing) stops a second run (or a load) while one is running. The second run exits with a clear message and a non-zero code.
- **Exit codes and logs** suitable for cron:
  - 0 = done or nothing to do;
  - non-zero = failed, with the last good state kept.
  
  A resume prints the counts of new, changed and deleted items on one line and ends with one line of the dates and the elapsed time.
- **Docs** give a cron example: `simulate --resume HOME && load HOME/deltas/latest --server ... --delete-after-load`, with `HOME/deltas/latest` a symlink to the newest delta (`docs/reference/incremental-generation.md`).
- **Daily cost** is the subject of 5.10: it must not grow with the length of the history.

### 5.10 No population limit

The maintainer does not want a population limit: a daily run must work at 100,000 or 1,000,000 people (2026-12-24). Two things then cannot be done the simple way of 5.2-5.5:
- loading and re-saving one pickle of the whole history every day;
- re-running the post-loop passes, the narrative and the export over every record every day.

Both grow with population times history length, so a daily run at 1,000,000 people after a few years would take longer than a day. This section replaces those parts. A daily run must cost in proportion to the population (the daily simulation itself iterates over everyone) plus the day's activity. It must not cost in proportion to the stored history.

**Partitioned state.** The state is split into:
- a **core**, loaded in full every run. It holds:
  - the persons (`PersonRecord`, which every month's life events and the ED sampler read);
  - households, as lists of person ids, rebuilt into object references on load;
  - `hospital_state`, `dispatch_state`, the event queue, the ED sampler state and the counters.
- **patient partitions**, loaded only when needed. One unit per patient holds:
  - the patient's profiles and records;
  - the patient's FHIR, CIF and CSV ledger entries (kept in `ledger.sqlite`, keyed by patient; see 5.5);
  - the patient's rendered narrative documents.

  The units are stored in SQLite, one row per patient. References from a unit to objects in the core, such as a profile's `visit_ledger` shared with its person, are written as persistent references with `pickle`'s `persistent_id` and `persistent_load`, so identity survives across the split.

  A record created during the run lives in memory until the run saves it into its patient's unit. Event-queue payloads that reference records, such as `post_discharge`, store the record key and are resolved through the store.

**Stable names, hashes and partial save** (settled in #5172, `simulator/state/store.py`).
- A person is referenced by id. Every other object of the core that a unit or the queue holds (visit ledger, longitudinal history, identity, chronic onsets, allergies, home, held and ledger medications, state periods, and whatever is added to a person later) gets a name `(person id, field, number)` the first time it is referenced. The core stores the table of names together with the objects, so a name does not depend on a position in a list and stays valid when the person drops the object. A full save keeps only the names in use; a partial save keeps all of them.
- A mutable object that two of core, queue and units reach without a name fails the save ("has no stable name"): pickle would otherwise copy it silently. Records and profiles are never shared across patients.
- A record key is `(patient id, first encounter id, number among that patient's records with that id)`. Records are only appended, so keys do not change.
- Each unit has a SHA-256 and a digest of its layout; `checkpoint.json` records the digest of the unit index. A damaged unit is refused naming the patient: by `load_state` and `--full-recompute` before anything is unpickled, by a default resume when it reads the unit (#5201). The checkpoint schema is 3; an older state is refused.
- `save_state_partial` writes into a new directory: it copies the unit store, replaces the given units in one transaction and writes the core and queue whole. The source directory is only read, and replacing `state/` by rename (5.9) stays the commit point, so a killed save leaves the previous state. It refuses a unit that gained, lost or moved an entry without being listed; a change inside an entry is the caller's responsibility to list (the digests of the affected-patient step). Copying the store is still proportional to its size; it involves no unpickling or compression.
- The resume calls the partial save (#5192). A caller must keep the name table of the loaded `EngineState` (`shared`, `source`) up to the save.

**Affected patients** (settled in #5192, `simulator/state/affected.py`). A daily run finishes, renders and exports only affected patients. A patient with records is affected when:
1. anything the state holds about the patient changed in the forward loop: the person, the records, the profiles, the visit day spans or the newborn tracker entry. A SHA-256 of these objects, pickled together, is taken before and after the loop. This is the one place that marks a patient as touched. A new record, a disease merged into a running stay, a companion record's `partOf` rewritten, a value shared with the person (the end of a pregnancy period), a community death and the yearly aging of January are all covered without a list of the steps that make them. An object rebuilt with equal content costs a recompute and nothing else.
2. the patient's **next change date** is on or before the new end date: the earliest end date on which the patient's output would differ without any new or modified record. It is stored per patient in the ledger.
   - The dates are not kept as a list. Each place that hides or changes something because of the end date reports the date itself (`clinosim/next_change.py`, `report(patient_id, when)`): the output view and the HAI cut, the death sync, the immunization and checkup enrichers, the CIF writer's baby anthropometry, the FHIR gates and reconcilers, Coverage status, prescription closure by supply, pharmacy fills and Provenance times. A new date-dependent view reports in the same place it hides.
   - A date that is too early only costs a recompute; a date that is too late leaves the output stale. A value that moves with every end date (a running procedure, a collection held at the end date) reports the next day.
   - The oracle `tests/integration/simulator/test_next_change_oracle.py` (`tests/support/next_change_oracle.py`) resumes one run day by day, recomputes everything and fails when a patient's output changed with no new or modified record before its reported date.
3. the ledger holds no date for the patient (never skip a patient whose date is unknown).

No post-loop pass reads another patient's records (family history is copied into the baby's own record at birth), so there are no links to follow. A pass that starts to read another patient's records must add that link to the affected set.

**Units on demand** (settled in #5201). A default resume reads the core and the queue, and reads a patient's unit when an event of theirs is dispatched, when a pending follow-up in the queue refers to their record or profile, or when they are affected. An event works with its own person's data and with new patients only; `save` refuses entries added to a unit that was not read. Each entry keeps its stored position and the unit store holds the length of each list, so new entries are numbered without the other units. Each unit row also lists the other persons whose objects it refers to.
- Rule 1 compares a digest of every person, and of each read unit's content as it was read. A unit left in the store cannot have been changed; a changed person marks the patients whose unit refers to them. A full recompute reads every unit and refuses a change to a unit that the loop did not ask for, so the two modes cannot drift apart unnoticed.
- The state is saved with `save_state_partial` with the units the loop asked for and the new ones. The ledger is copied and only the rows of the recomputed patients are written, so two runs that end in the same rows need not end in the same bytes.
- What still grows with the history: the population (read, digested and written whole), the event queue and the units its pending follow-ups refer to, the unit index, the copies of the unit store and the ledger, and the hashes of the state files.

The equivalence test `tests/integration/simulator/test_affected_recompute.py` is the guard that the affected set is never too small.

**Full recompute.** `simulate --resume HOME --full-recompute` recomputes every patient. It writes the same delta and state, and it reports any patient whose output changed although that patient was not in the affected set. Such a patient is a bug in the next-change dates or the digests. The cron docs suggest running it periodically, for example weekly. The next change dates of patients outside the affected set are kept as they were stored, so both runs end in the same ledger.

**The first run** at large populations is limited by the existing engine, which holds all records in memory during a run. This design does not change that. PR 2 measures memory and time of the first run and of a daily run at p=100,000. A 1,000,000-person measurement needs a large machine; the maintainer decides when to run it.

## 6. CLI and docs surface

- `simulate`: add `--save-state` and `--resume DIR`. `--resume` conflicts with `--population`, `--seed`, `--country`, `--start` and `--hospital-config` unless they equal the saved values.
- `load`: add `--delete-after-load`, and handle `_deleted.ndjson`.
- Docs (en/ja):
  - a new "Incremental generation" page: the workflow, the same-version rule, the pickle trust rule, state size, and the delta files;
  - the CLI reference;
  - `docs/fhir-server-ingestion.md` (delete handling, `--delete-after-load`);
  - `docs/design-guides/determinism-and-rng-spec.md`: add the rule of 5.1 as a binding rule, "the end date stops the clock".

## 7. Risks

- R1. Section 5.1 touches the inpatient simulation, the dispatch, the aging pass and the forward loop. Hidden reads of the snapshot may remain. The guard test and the equivalence test catch them. The equivalence test must cover end dates that fall inside an open stay, inside a pregnancy, on a month end, mid-month, and on December 31.
- R2. Post-loop passes may not be idempotent on records they already rewrote. An example is `reconcile_chronic_onsets` moving onsets. Saving the state before the passes (5.2) avoids running them twice on the same objects.
- R3. Memory: a resume holds the whole history in memory, like the long run would. It is no worse than a long run, but a resume chain over many years at p=100000 may not fit.
- R4. The existing cross-cursor and memoize tests encode today's end-dependent behaviour. They will change in the 5.1 PR. Their exclusion lists should shrink, and any that remain become bugs.

## 8. Tests

- **Equivalence (the acceptance gate).** For US and JP, small p, seed 42, for each pair `(E1, E2)` in a list chosen to hit R1:
  1. run `[S, E2]`;
  2. run `[S, E1]` with `--save-state`, then `--resume` to `E2`;
  3. apply the delta to the first output (upsert by `(type, id)`, delete `_deleted`);
  4. compare with the long run, file by file and line by line after sorting by id.
  
  The list always includes the maintainer's reference case: `[2024-01-01, 2024-12-31]` resumed to `2025-12-31` must equal `[2024-01-01, 2025-12-31]`. Also a chain of three (`E1 < E2 < E3`).
- **End-date independence.** Runs to `E1` and `E2` give identical raw (pre-view) records for every event before `E1`. This is a stricter form of today's cross-cursor test with no exclusions.
- **Guard.** No simulation module reads `snapshot_date`, `snapshot_dt` or `ctx.cutoff` outside the loop stop condition and the output view.
- **State.** Round-trip of the saved state, identity sharing preserved. A refusal test for each conflicting option and for a version mismatch.
- **Loader.** `--delete-after-load` deletes only after full success and never touches `state/`. `_deleted.ndjson` becomes DELETE entries.
- Integration time: the equivalence test runs in the integration tier. Builder's call: the exact pairs, sized to keep the tier's run time reasonable.

## 9. Delivery (one PR each, in order)

1. **End date independence (5.1, 5.4).** Queue-don't-drop, whole stays with the view, whole-year deaths, the look-back rule, the guard test, and the end-date independence test. It measures and reports how many records change on US and JP p=1000. MINOR.
2. **State save and load (5.2, 5.10)**: the dataset home, the core and the patient store, `--save-state`, the round-trip test, and the size and memory measurement at p=100,000. No resume yet.
3. **Resume (5.3)**: the loop's resume entry, skipping start-only work, and the post-loop passes on all records. Output is full. Equivalence test on full outputs.
4. **Delta output (5.5, 5.6, 5.10)**: the ledgers, the next-change dates and links, recompute of affected patients only, the delta files for FHIR, CIF and CSV, `_deleted.ndjson`, the narratives of the delta, the catalog from the delta, and `--full-recompute`. Equivalence test as in section 8; daily run time measured at p=100,000.
5. **Loader and daily operation (5.7, 5.9)**: `--delete-after-load`, DELETE handling, the loaded ledger, the lock, the atomic state and the cron docs. Of these, the dataset home and the atomic state belong in PR 2 and PR 3.
6. **Docs (section 6)**, if not already in each PR.

Each PR is gated by the equivalence and guard tests from the point where they exist. Each PR also runs the usual byte-identical checks where the PR claims no output change (PRs 2, 5 and 6).

## 10. Left to the builder, and notes

- The exact placement of the output view (5.4), the copy strategy before the post-loop passes (5.2), the compressor, and the pairs of the equivalence test.
- The relation to `--cache-dir` (F4 memoize). After PR 3 a resume makes the daily-append use case of `--cache-dir` redundant. Whether to deprecate it is a later decision, not part of this design.
- Whether the health-checkup and immunization enrichers need changes beyond running over all records with the new as-of date is to be found by the equivalence test.

## Notes from step 1

The health_checkup enricher dated the checkup from the end date (snapshot minus 90 days). Since Issue #5171 a checkup date belongs to the person and the fiscal year (a clinic day of the season in `health_checkup/reference_data/checkup_schedule.yaml`, after the first visit, outside inpatient stays; a vaccination visit added by a post-record step does not count as a first visit), and a run writes it when it lies in the window up to the end date. A checkup therefore appears on its own date, like any other scheduled item: the next-change date of 5.10 includes it.

A CIF record holds `longitudinal_history` only up to the year of the discharge (else admission) of the visit it is about, its first encounter (`cif_record_dict`, Issue #5171), so the yearly snapshot of January no longer changes the records of earlier years. It can still change a record of the same year: a chronic code that joins the problem list later in that year writes its first stage into that year's snapshot. The patient has a new record then, so rule 1 of 5.10 covers it.

The memoize cache of the F4 stage reuses the viewed output of completed stays, so a result withheld at one end date may persist into the next cursor; the resume PRs must check this.

finish_run mutates the shared profiles in place (the view), so a resume must deep-copy the records before viewing them.
