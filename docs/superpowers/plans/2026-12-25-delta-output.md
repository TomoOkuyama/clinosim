# Delta Output on Resume — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `clinosim simulate --resume HOME` writes only what changed since the previous segment (new and changed FHIR resources, CIF records and CSV rows, plus the ids and records that no longer exist), decided against a ledger kept in the state, so that applying the deltas in order to the first output gives exactly the output of one run over the whole period.

**Architecture:** The full pipeline still runs over every record (as in step 3) but writes into a working directory inside `HOME`. A delta writer compares that full output with the ledger saved in `HOME/state/` and writes the delta into the output directory; the new ledger joins the new state before the atomic replacement. The first `--save-state` run writes the full output as today and creates the ledger from it.

**Tech Stack:** Python 3.12, `sqlite3` (ledger), `hashlib`, `json`, `csv`; pytest unit and integration tiers.

**Spec:** `docs/superpowers/specs/2026-12-24-incremental-generation-design.md` — 5.5 (delta output), 5.8 ("What counts as changed", "Deletes", "Formats"), 5.9 (dataset home), 8 (equivalence with the delta applied), 9 item 4.

**Scope of this plan (step 4a).** Section 9 item 4 bundles two things: the delta files with their ledger, and the cost reduction of 5.10 (next-change dates, links, recomputing only affected patients, the narrative ledger, `--full-recompute`, the p=100,000 daily timing). This plan does the first; the second is step 4b, a separate plan and PR, because it changes how the run computes rather than what it writes, and the delta writer here is its acceptance oracle. Recorded as a ruling in the execution ledger.

## Global Constraints

- 5.5: "A ledger in the state maps each `(resourceType, id)` written so far to a hash of the canonical JSON of the resource, excluding `meta.lastUpdated` and any field the builder fills from the wall clock."
- 5.5: new or changed resources go to `fhir_r4/<Type>.ndjson`; ids in the ledger that the new export no longer contains go to `fhir_r4/_deleted.ndjson`, one `{"resourceType": ..., "id": ...}` per line; the ledger is then replaced.
- 5.5: "The first run (with `--save-state`) writes the full output and creates the ledger."
- 5.5: `manifest.json` gains `"incremental": {"base_end": ..., "end": ..., "new": n, "changed": n, "deleted": n}`.
- 5.5: "The used-codes catalog is computed from the delta resources."
- 5.5 CIF: the resume output holds the record files that are new or whose content changed, the narrative documents of those records, `metadata.json` and `hospital.json`, and `structural/_deleted_records.txt` listing record keys that no longer exist.
- 5.5 CSV: every CSV row gains a `record_id` column (the CIF record key). The resume output holds, per table, the rows of the new and changed records, plus `_replaced_records.csv` listing every record key whose earlier rows must be removed before the new rows are appended (changed and deleted records).
- 5.5: "The ledger also holds a hash per CIF record, so 'changed' is decided the same way for CIF, CSV and FHIR."
- 5.8: every resource whose content differs from the previous run is in the delta, including earlier resources whose status or text changes because time moved on.
- Runs without `--save-state` / `--resume` are unchanged except for the added CSV `record_id` column (a MINOR output change, said in the Changelog).
- The working directory is created inside `HOME` (same file system, so files move with `os.replace`) and removed by the code that created it, also when the run fails.
- Deletion only by exact path in shell commands; English docs with natural Japanese counterparts; commits `--signoff` only.
- Each new integration test function under 3 minutes locally.

## Review Focus

1. A record whose structural JSON is unchanged but whose narrative changed (the "next visit" sentence of an earlier visit) is in the CIF and CSV delta and its DocumentReference in the FHIR delta — test in Task 3 (`test_narrative_only_change_marks_record_changed`).
2. A record's narrative documents can live under several encounter directories (companion vaccination and ED-bridge encounters): all of them travel with the record — test in Task 3 (`test_record_narratives_include_companion_encounters`).
3. A patient-level CSV row written once per patient (family history, on the patient's first record in file order) moves when a new record sorts before it: the CSV delta must still apply to the long run's rows — test in Task 3 (`test_family_history_rows_move_with_first_record`).
4. A `--resume` against a state that has no ledger (a state saved before this change) is refused before anything is written — test in Task 4 (`test_resume_without_ledger_is_refused`).
5. A failed resume (an exception during the delta write) leaves `HOME/state/` as it was, no `state.new` committed, and no working directory left in `HOME` — test in Task 4 (`test_failed_delta_leaves_home_clean`).

---

### Task 1: CSV rows carry their record key

**Files:**
- Modify: `clinosim/modules/output/cif_reader.py` (keyed iteration), `clinosim/modules/output/csv_adapter.py`
- Test: `tests/unit/output/test_csv_record_id.py` (or next to the existing CSV adapter tests)

**Interfaces:**
- Produces: `CIFReader.iter_records() -> Iterator[tuple[str, dict]]` yielding `(record key, record dict)` where the key is the structural file stem (`structural/patients/<key>.json`); `iter_patients()` keeps its behaviour. Every CSV table written by `convert_cif_to_csv` has a `record_id` column, first after the existing key columns, holding the key of the record the row was produced from.

- [ ] **Step 1: Write the failing tests:** `test_every_csv_row_has_record_id` (write a small CIF with two records of one patient via `write_cif`, convert, assert every row of every CSV file has a non-empty `record_id` that is the stem of an existing structural file, and that rows from each record carry that record's key); `test_family_history_row_carries_its_record` (the family-history rows carry the key of the record they were written from).
- [ ] **Step 2: Run** — fail.
- [ ] **Step 3: Implement.** CSV column order: append `record_id` to each row dict right after `patient_id` (or as the first column for tables without `patient_id`).
- [ ] **Step 4: Run** the CSV tests and the existing CSV/output unit tests (update any test that pins the exact CSV header); `tests/regression -m regression` passes. Commit `feat(output): add a record_id column to every CSV row`.

### Task 2: Ledger and the FHIR delta

**Files:**
- Create: `clinosim/simulator/state/ledger.py`, `clinosim/simulator/state/delta.py`
- Test: `tests/unit/simulator/state/test_ledger.py`, `tests/unit/simulator/state/test_fhir_delta.py`

**Interfaces:**
- Produces (`ledger.py`):
  - `LEDGER_FILE = "ledger.sqlite"`
  - `@dataclass class Ledger: fhir: dict[tuple[str, str], str]; records: dict[str, str]` (hex digests)
  - `resource_hash(resource: dict) -> str` — SHA-256 hex of `json.dumps(resource without meta.lastUpdated, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`; a `meta` left empty by the removal is dropped too.
  - `write_ledger(ledger: Ledger, directory: Path) -> None` (tables `fhir(type, id, hash)` and `records(key, hash)`, rows inserted in sorted order so the file is deterministic) and `read_ledger(directory: Path) -> Ledger` (`StateError` when the file is missing: "the saved state has no ledger; it was saved before delta output existed").
  - `fhir_ledger(fhir_dir: Path) -> dict[tuple[str, str], str]` — over every `<Type>.ndjson` listed in `manifest.json`.
- Produces (`delta.py`):
  - `@dataclass class DeltaCounts: new: int; changed: int; deleted: int`
  - `write_fhir_delta(full_fhir: Path, previous: dict[tuple[str, str], str], out_fhir: Path, *, base_end: str, end: str) -> tuple[dict[tuple[str, str], str], DeltaCounts]` — writes `out_fhir/<Type>.ndjson` (only types with at least one new or changed resource, lines in the full file's order), `_deleted.ndjson` (sorted by type then id; written only when non-empty), `manifest.json` (the full manifest with `output` limited to the written types, `_deleted.ndjson` not listed in `output`, plus the `incremental` block of the Global Constraints), `_generator_metadata.json` copied; returns the new FHIR ledger and the counts.
  - `write_catalog_from_delta(out_fhir: Path) -> None` — replays the delta NDJSON (types in sorted order, lines in file order) through `UsedCodesCatalog.observe`, one `end_bundle()` at the end, and writes it to `catalog_path_for(out_fhir)`.

- [ ] **Step 1: Write the failing tests:** `test_resource_hash_ignores_last_updated`; `test_ledger_round_trip` (write, read, equal; two writes of the same ledger give identical bytes); `test_read_ledger_missing_is_state_error`; `test_fhir_delta_new_changed_deleted` (a hand-made full dir with Patient/Encounter ndjson and a previous ledger: one unchanged, one changed, one new, one dropped → delta files hold exactly the new and changed lines, `_deleted.ndjson` holds the dropped id, manifest `incremental` counts `1/1/1` with `base_end` / `end`, unchanged type file absent); `test_catalog_from_delta_only_counts_delta_resources`.
- [ ] **Step 2: Run** — fail.
- [ ] **Step 3: Implement.** Stream the NDJSON line by line; do not hold a whole type in memory beyond the current line and the ledger dicts.
- [ ] **Step 4: Run** the new tests. Commit `feat(state): keep a ledger of written FHIR resources and write the FHIR delta`.

### Task 3: CIF and CSV delta by record

**Files:**
- Modify: `clinosim/simulator/state/delta.py`
- Test: `tests/unit/simulator/state/test_record_delta.py`

**Interfaces:**
- Consumes: Task 1 `record_id` column and `CIFReader.iter_records`; Task 2 `Ledger`.
- Produces:
  - `record_narrative_dirs(record: dict) -> list[str]` — the encounter directory names under `narratives/<version>/documents/` holding the record's documents: the encounter ids of its document stubs, sorted, unique (the same walk `CIFReader._merge_narrative_into` does).
  - `record_hashes(full_dir: Path, formats: Sequence[str]) -> dict[str, str]` — per record key, SHA-256 over: the structural file bytes; for each narrative directory (sorted) each file's relative path and bytes; and, when `csv` is in `formats`, the record's CSV rows of every table (table name, then rows as `json.dumps(row, sort_keys=True)` in file order).
  - `write_record_delta(full_dir: Path, previous: dict[str, str], out_dir: Path, *, formats: Sequence[str]) -> tuple[dict[str, str], DeltaCounts]` — writes into `out_dir/cif/`: the structural files of new and changed records, their narrative directories, `metadata.json`, `hospital.json` (when present), `summary/` (the full current cohort summary), `narratives/current_version.txt`, `narratives/<version>/manifest.json`, and `structural/_deleted_records.txt` (sorted keys, only when non-empty); into `out_dir/csv/` (when `csv` is in formats): each table with the header and the rows of new and changed records, and `_replaced_records.csv` (one column `record_id`: changed and deleted keys, sorted). Returns the new record ledger and counts.

- [ ] **Step 1: Write the failing tests** on hand-built full dirs (small structural JSONs, narrative files, CSVs): `test_record_delta_new_changed_deleted`; `test_narrative_only_change_marks_record_changed`; `test_record_narratives_include_companion_encounters` (a record with stubs under `ENC-A` and `ENC-VAX-B`: both directories copied); `test_family_history_rows_move_with_first_record` (patient P: record r2 holds the family-history rows in the previous output; in the new output r1 sorts first and holds them — r1 is new, r2 changed, so applying `_replaced_records.csv` then appending gives exactly the new rows); `test_csv_delta_skipped_without_csv_format`.
- [ ] **Step 2: Run** — fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests and Task 2's. Commit `feat(state): write the CIF and CSV delta by record`.

### Task 4: Ledger in the state, delta on resume

**Files:**
- Modify: `clinosim/simulator/cli_simulate.py`, `clinosim/simulator/state/home.py` (`STATE_FILES`), `clinosim/simulator/state/engine_state.py` (checkpoint update), `clinosim/simulator/state/checkpoint.py` if a helper is needed
- Test: `tests/integration/simulator/test_delta_cli.py`

**Interfaces:**
- Consumes: Tasks 2–3; step 3's `_write_outputs`, `run_resume`, `commit_state`, `check_restorable`.
- Produces:
  - `add_ledger_to_state(state_dir: Path, ledger: Ledger) -> None` in `engine_state.py` — writes `ledger.sqlite` into a state directory and rewrites its `checkpoint.json` so `files` includes the ledger's hash (so `verify_files` covers it). `STATE_FILES` includes `ledger.sqlite`.
  - `ledger_from_output(output: Path, formats: Sequence[str]) -> Ledger` in `delta.py` (FHIR part only when `fhir-r4` is in formats).
  - `check_restorable` also refuses a state without a ledger (via `read_ledger`), before anything is written.

Flow:
- Fresh `--save-state`: unchanged outputs; after `_write_outputs`, `add_ledger_to_state(home.new_state_dir, ledger_from_output(output, formats))`, then `commit_state`.
- `--resume`: `_write_outputs` writes into a working directory `tempfile.mkdtemp(prefix="work-", dir=HOME)`; then `previous = read_ledger(home.state_dir)`, `write_fhir_delta` (when `fhir-r4`), `write_catalog_from_delta`, `write_record_delta` into the output directory, the third-party notice copied from the working directory, `add_ledger_to_state(home.new_state_dir, new ledger)`, remove the working directory (`shutil.rmtree` on the path it created, in a `finally`), `commit_state`. The summary line prints the counts (`delta: N new, N changed, N deleted resources; N new, N changed, N deleted records`). `simulator.log` / `decisions.log` stay in the output directory (not the working one).

- [ ] **Step 1: Write the failing tests** (in-process CLI, US, `-p 100`, seed 42, `--format fhir-r4 csv`, first end `2025-02-28`, resume to `2025-03-31`): `test_first_run_creates_ledger` (`H/state/ledger.sqlite` exists and is in `checkpoint.json` `files`; the first output is unchanged apart from CSV `record_id`); `test_resume_writes_delta_files` (`fhir_r4/manifest.json` has `incremental` with `base_end` `2025-02-28`, `end` `2025-03-31` and counts > 0 for new; `cif/structural` holds fewer files than the long run's; `csv/_replaced_records.csv` exists; no `work-*` directory remains in `H`); `test_resume_without_ledger_is_refused` (delete the ledger and its entry from a copy of the state's checkpoint — rewrite the checkpoint without it — then `--resume` exits 2, message names the ledger, HOME unchanged); `test_failed_delta_leaves_home_clean` (monkeypatch `write_record_delta` to raise: the run fails, `H/state` checkpoint `end` is still the first end, no `work-*` directory in `H`).
- [ ] **Step 2: Run** — fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests, `test_resume_cli.py`, `test_save_state_cli.py`, `test_state_*`, `tests/unit/simulator`. `test_resume_equivalence.py` now fails (it compares full outputs) — expected until Task 5; note it in the report. Commit `feat(cli): write the delta and keep the ledger in the state on resume`.

### Task 5: Equivalence with the deltas applied, measurements, docs

**Files:**
- Modify: `tests/support/outputs.py` (new `apply_delta(base: Path, delta: Path) -> None` and `assert_same_dataset(a: Path, b: Path) -> None`), `tests/integration/simulator/test_resume_equivalence.py`, `tests/integration/simulator/test_resume_cli.py` where it relied on full output
- Modify: `docs/reference/incremental-generation.md`, `.ja.md`; `docs/reference/cli.md`, `cli.ja.md`
- Create: `scripts/measure_delta_size.py` (one-off measurement script, kept for reruns)

**Interfaces:**
- `apply_delta(base, delta)`: FHIR — upsert each delta line into `base/fhir_r4/<Type>.ndjson` by `(resourceType, id)`, then delete the ids of `_deleted.ndjson`, keep each file sorted by id (the builder's order); CIF — copy `structural/*.json` and narrative directories over, delete the files and narrative directories of keys in `_deleted_records.txt`, replace `metadata.json`, `hospital.json`, `summary/`, the narrative manifest and `current_version.txt`; CSV — per table drop the rows whose `record_id` is in `_replaced_records.csv`, append the delta rows.
- `assert_same_dataset(a, b)`: FHIR `<Type>.ndjson` sets equal and each file equal line by line after sorting by id; CIF files equal (the existing masked fields only); CSV tables equal after sorting rows by all columns. Names the first difference.

- [ ] **Step 1: Rewrite the equivalence tests** to: first run with `--save-state` into `HOME`, resumes, copy `HOME/deltas/<first end>` to a scratch dataset, `apply_delta` each later delta in order, `assert_same_dataset` against the long run (formats `fhir-r4 csv`). Keep the three cases of step 3 (US/JP reference case, US/JP open stay inside a pregnancy, US chain of three) and their populations. Add `test_apply_delta_round_trip` in `tests/unit/support/` for the helper on hand-made dirs.
- [ ] **Step 2: Run** them; any failure is a delta bug (or a changed-detection gap): fix at the source with a unit test and describe it. Never widen the masked fields.
- [ ] **Step 3: Measure** (spec 5.8) with `scripts/measure_delta_size.py`, US and JP, `-p 1000`, seed 42, first run `[2024-01-01, 2024-12-31]`, resume one month (`2025-01-31`) and one year (`2025-12-31`): for each resume, the delta's resource count by new/changed/deleted, record counts, bytes of `fhir_r4/`, `cif/`, `csv/` against the full output, and the deletions. Record the numbers in the report and in the docs (state size section style); delete the measurement output directories after recording.
- [ ] **Step 4: Docs.** Incremental-generation page (en/ja): replace "full output for now" with "What a resume writes" (the FHIR, CIF and CSV delta files and how a consumer applies them, `_deleted.ndjson`, `_replaced_records.csv`, `_deleted_records.txt`, the manifest `incremental` block, the catalog from the delta), the measured delta sizes, the disk note updated (deltas are small; the working directory needs room for one full output during the run), and the CSV `record_id` column. CLI reference: the output of `--resume`. `mkdocs build --strict` passes.
- [ ] **Step 5: Run** the full unit suite, lint, format, mypy, vulture, `scripts/check_comments.py`, all `tests/integration/simulator/test_resume_*`, `test_delta_cli.py`, `test_state_*`, `test_save_state_cli.py`. Commit `test(simulator): resumed deltas applied in order equal one run over the whole period` and `docs(simulator): document the delta output of a resume`.
