# Save and Load the Engine State Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `clinosim simulate --save-state HOME` saves the engine state at the end date (core plus one unit per patient, with a checkpoint), and the state can be loaded back into a `ForwardResult` on which the finishing steps produce the same CIF. No resume yet (Issue #5145, step 2 of #5132).

**Architecture:** A new package `clinosim/simulator/state/` captures the forward loop's mutable world right after `simulate_forward` and before `finish_run` (which mutates records in place), pickles it to `HOME/state.new/` (a core pickle, a queue pickle, and an SQLite store with one compressed pickle per patient, joined by `pickle` persistent references), and writes `checkpoint.json`. After every output is written the CLI renames `state.new/` over `state/`. Loading verifies the checkpoint, unpickles, regenerates the configuration-derived objects (roster, protocols, YAML), and rebuilds the `ForwardContext`.

**Tech Stack:** Python 3.11 stdlib `pickle` (protocol 5), `gzip`, `sqlite3`, `hashlib`; pydantic and dataclasses already in use; pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-incremental-generation-design.md` (sections 5.2, 5.8, 5.9, 5.10, 6, 8, 9 item 2).

## Global Constraints

- The state is taken "at the end of the forward loop, before `sync_profile_death_dates`, `reconcile_chronic_onsets`, POST_RECORDS and any output" (5.2). We take the builder's alternative named in 5.2: pickle to disk first, then run the passes on the live objects (no deep copy).
- `--save-state` must not change the output: CIF and FHIR byte-identical with and without it (section 9: PR 2 claims no output change).
- Format: `pickle` with gzip; loading checks the content hash in `checkpoint.json` before unpickling (5.2). Docs state that a user should resume only from a state they produced themselves.
- `checkpoint.json` holds: clinosim version, commit (when known), seed, country, catchment population, first start date, end date, hospital configuration hash, format list, terminology identity, content hashes of the state files, the chain of previous end dates (5.2), and the class fingerprint: "the qualified name and the field names and types of every dataclass and pydantic model reachable from the state" (5.8). Loading refuses when "the version, the commit (when known) or the fingerprint differs" (5.8).
- Objects regenerated from configuration are not saved: the roster (from `PHASE_ROSTER`), `hospital_ops`, protocols and loaded YAML (5.2).
- Dataset home (5.9): `HOME/state/` holds the state; `HOME/deltas/<end date>/` holds the run's output; `-o` overrides the delta directory. A run writes `HOME/state.new/` and renames it over `HOME/state/` only after every output is written; the previous state is kept as `HOME/state.prev/`.
- Partitioned state (5.10): a core loaded in full (persons, households, `hospital_state`, `dispatch_state`, the event queue, the ED sampler state, the counters) and patient units (profiles, records, the patient's per-day visit spans and newborn screening tracker) in an on-disk key-value store; references from a unit to core objects use `persistent_id` / `persistent_load`. Event-queue payloads that reference records store the record key.
- `--save-state` is off by default (5.8). It cannot be combined with `--cache-dir` (ruling: the F4 memoize cache is not part of the state; combining them is refused rather than half-supported).
- Repo rules: `git commit --signoff` only, no attribution trailers; constants in YAML or module constants with a docstring; every new module/function has a docstring (`scripts/check_comments.py`); `ruff check`, `ruff format --check`, `mypy clinosim/`, `vulture clinosim/ .vulture-whitelist.py --min-confidence 60` clean; an English doc page changed means its `.ja.md` counterpart changes too.

## Review Focus

- A fresh `--save-state HOME` whose `HOME/state/` already exists: refused with a clear message, nothing overwritten (Task 6 test `test_fresh_save_refuses_existing_state`).
- A run that fails after `state.new/` was written: `state/` is neither created nor replaced, and the next run clears the leftover `state.new/` (Task 6 test `test_failed_run_keeps_previous_state`).
- An object of one patient reachable from another patient's unit, or a record reachable from the core: save fails loudly naming both owners, never silently copies (Task 4 test `test_cross_patient_reference_is_refused`).
- A truncated or edited state file: refused before any unpickling (Task 5 test `test_tampered_core_is_refused_before_unpickling`).
- A patient who has visit spans or a newborn tracker entry but no record: still gets a unit and round-trips (Task 4 test `test_unit_without_records_round_trips`).

---

### Task 1: Expose the forward loop's resumable state

**Files:**
- Modify: `clinosim/simulator/phases/_forward_loop.py` (`EventQueue`, `ForwardContext`, `run_forward_loop`)
- Modify: `clinosim/simulator/phases/_ed_slot.py` (`EDSlotSampler`)
- Modify: `clinosim/modules/newborn/engine.py` (tracker accessors)
- Test: `tests/unit/simulator/test_forward_loop_state.py`

**Interfaces:**
- Produces:
  - `EventQueue.snapshot(self) -> tuple[list[tuple[date, int, datetime, int, QueuedEvent]], int]` — a copy of the heap list and the next sequence number.
  - `EventQueue.restore(cls, heap: list[tuple[...]], next_seq: int) -> EventQueue` (classmethod).
  - `ForwardContext.known_persons: set[str]` (field, default empty set); `run_forward_loop` fills and reads `ctx.known_persons` instead of a loop-local set.
  - `EDSlotSampler.state(self) -> dict[str, Any]` with keys `carry`, `n_slots`, `prefix_share`; `EDSlotSampler.restore_state(self, state: dict[str, Any]) -> None`.
  - `clinosim.modules.newborn.engine.perinatal_baseline_snapshot() -> dict[str, set[str]]` (a deep copy) and `restore_perinatal_baseline(state: dict[str, set[str]]) -> None` (replaces the tracker contents). Re-export both from `clinosim.modules.newborn` next to `reset_perinatal_baseline_tracker`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/simulator/test_forward_loop_state.py`:
  - `test_event_queue_snapshot_restore_keeps_order`: push events of kinds `life`, `calendar`, `ed` on the same day and on two days into a queue; `heap, seq = q.snapshot()`; `r = EventQueue.restore(heap, seq)`; push one more event into both `q` and `r`; `[e.kind for e in q.pop_through(last)] == [e.kind for e in r.pop_through(last)]` and the sequence numbers in the popped tuples match.
  - `test_event_queue_snapshot_is_a_copy`: popping from the original after `snapshot()` does not change the snapshot list length.
  - `test_ed_sampler_state_round_trip`: set `carry=0.37`, `n_slots=12`, `prefix_share={"I10": 0.2}` on a sampler built from a minimal context (use the existing ED sampler test fixtures if present in `tests/unit/simulator/`), `restore_state(state())` on a second sampler, equal fields.
  - `test_perinatal_tracker_snapshot_restore`: mark two screenings for `P1` (via the module's existing mark function), snapshot, reset, restore, `is`-check-free equality and that mutating the snapshot does not change the tracker.
- [ ] **Step 2: Run** `PYTHONPATH=. python -m pytest -q tests/unit/simulator/test_forward_loop_state.py` — expect failures (missing attributes).
- [ ] **Step 3: Implement.** `EventQueue` keeps an `int` `_next_seq` instead of `itertools.count` (same numbering: 0, 1, 2, …). The rest as in Interfaces.
- [ ] **Step 4: Run** the new tests (pass), then `PYTHONPATH=. python -m pytest -q tests/unit/simulator -n auto` and `PYTHONPATH=. python -m pytest -q tests/integration/simulator/test_end_date_independence.py tests/unit/simulator/test_end_date_guard.py` (pass; JP needs `CLINOSIM_TERMINOLOGY_DIR` as given by the controller).
- [ ] **Step 5: Commit** `feat(simulator): expose the event queue, ED sampler and newborn tracker state for saving`.

### Task 2: Object-graph comparison helper for tests

**Files:**
- Create: `tests/support/__init__.py`, `tests/support/object_graph.py`
- Test: `tests/unit/support/test_object_graph.py` (create `tests/unit/support/__init__.py` if the unit tree uses packages)

**Interfaces:**
- Produces: `assert_same_graph(original: Mapping[str, Any], loaded: Mapping[str, Any]) -> None` in `tests/support/object_graph.py`. Walks both root mappings in parallel (same keys), and raises `AssertionError` with the path (e.g. `patient_records[3].patient.visit_ledger`) at the first difference. Rules:
  - Types must be equal at every node.
  - Leaves (`None`, `bool`, `int`, `str`, `bytes`, `date`, `datetime`, `time`, `timedelta`, `Enum`, `Decimal`) compare with `==`; `float` compares with `==` or both NaN.
  - `list`/`tuple`: same length, element-wise. `dict`: same keys in the same order, value-wise. `set`/`frozenset`: equal as sets (elements must be leaves or tuples of leaves).
  - `numpy.random.Generator`: equal `bit_generator.state`. numpy arrays: `array_equal`.
  - dataclasses, pydantic models and other objects: compare `__dict__` (and `__slots__` values) as dicts.
  - Identity: keeps `id(original_node) -> id(loaded_node)` and its inverse for every non-leaf node; reaching an original node already mapped to a different loaded node (or a loaded node already mapped from a different original node) fails with both paths. This is the "shared references stay shared" check.
  - Iterative (explicit stack), not recursive, so deep graphs do not hit the recursion limit.

- [ ] **Step 1: Write the failing tests:**
  - `test_equal_graphs_pass`: two separately built equal structures of nested dataclasses, dicts, lists.
  - `test_value_difference_names_path`: differing `int` deep inside fails and the message contains the path `root.items[1].value`.
  - `test_lost_sharing_fails`: original `a = [1]; {"x": a, "y": a}`, loaded `{"x": [1], "y": [1]}` fails with a message naming `x` and `y`.
  - `test_new_sharing_fails`: the converse (loaded shares, original does not).
  - `test_dict_order_matters`: `{"a":1,"b":2}` vs `{"b":2,"a":1}` fails.
  - `test_generator_state_compared`: two `numpy.random.default_rng(1)` pass; after drawing once from one, fail.
  - `test_deep_graph_no_recursion_error`: a 20,000-deep linked list of dataclasses passes.
- [ ] **Step 2: Run** `PYTHONPATH=. python -m pytest -q tests/unit/support/test_object_graph.py` — fail (module missing).
- [ ] **Step 3: Implement** `assert_same_graph`.
- [ ] **Step 4: Run** — pass.
- [ ] **Step 5: Commit** `test(support): add an object-graph comparison that checks values and shared references`.

### Task 3: Checkpoint

**Files:**
- Create: `clinosim/simulator/state/__init__.py` (package docstring; re-exports added by later tasks), `clinosim/simulator/state/checkpoint.py`
- Test: `tests/unit/simulator/state/test_checkpoint.py`

**Interfaces:**
- Produces (all in `clinosim/simulator/state/checkpoint.py`):
  - `class StateError(Exception)` — every refusal of this package raises it with a message naming the field, the saved value and the current value.
  - `CHECKPOINT_FILE = "checkpoint.json"`, `CHECKPOINT_SCHEMA = 1`.
  - `@dataclass Checkpoint` with fields: `schema: int`, `clinosim_version: str`, `commit: str | None`, `config: dict[str, Any]` (`SimulatorConfig.model_dump(mode="json")`), `catchment_population: int`, `first_start: str` (ISO date), `end: str` (ISO date), `end_chain: list[str]` (earlier end dates, oldest first; `[]` for a first run), `hospital_config_hash: str`, `formats: list[str]`, `terminology: dict[str, str]`, `files: dict[str, str]` (file name → SHA-256 hex), `classes: list[str]` (sorted qualified names), `class_fingerprint: str`.
  - `write_checkpoint(checkpoint: Checkpoint, directory: Path) -> None` (UTF-8, `sort_keys=True`, `indent=2`) and `read_checkpoint(directory: Path) -> Checkpoint` (raises `StateError` when missing, unparsable, or `schema` differs).
  - `class_fingerprint(qualnames: Iterable[str]) -> str`: imports each `module.QualName`; for a dataclass the field names and `str()` of their declared types (`dataclasses.fields`), for a pydantic model `model_fields` names and `str(annotation)`; any other class contributes its name only; SHA-256 hex of the canonical JSON of the sorted list. A name that no longer imports raises `StateError`.
  - `hospital_config_hash(hospital_ops: dict[str, Any]) -> str`: SHA-256 hex of `json.dumps(hospital_ops, sort_keys=True, ensure_ascii=False, default=str)`.
  - `terminology_identity(country: str) -> dict[str, str]`: for each source of `clinosim.codes.fetched.required_sources(country)`, the edition and SHA-256 of `rolling_record(source)` (`"<edition>:<sha256>"`) when it returns one, otherwise the name of the installed content directory (`content_dir(...)`), or `"missing"`. Read the two functions to pick the right call; no network access.
  - `source_commit() -> str | None`: `git rev-parse HEAD` run in the directory above the `clinosim` package when that directory holds `.git`; `None` on any failure or when not a checkout (no exception escapes).
  - `check_compatible(checkpoint: Checkpoint) -> None`: raises `StateError` when `clinosim_version` differs from `clinosim.__version__`, when both commits are known and differ, or when `class_fingerprint(checkpoint.classes)` differs from `checkpoint.class_fingerprint`.
  - `file_sha256(path: Path) -> str` (streamed in 1 MiB blocks) and `verify_files(checkpoint: Checkpoint, directory: Path) -> None` (raises `StateError` naming the file on a missing file or a hash mismatch).

- [ ] **Step 1: Write the failing tests:**
  - `test_round_trip_json`: a `Checkpoint` written and read back is equal.
  - `test_schema_mismatch_refused`: edit `schema` to 99 in the file → `StateError` mentioning `schema`.
  - `test_version_mismatch_refused`: `clinosim_version="0.0.0"` → `check_compatible` raises, message contains `0.0.0` and the current version.
  - `test_commit_mismatch_refused_only_when_both_known`: monkeypatch `source_commit` to return `"a"*40`; checkpoint commit `"b"*40` raises; checkpoint commit `None` passes.
  - `test_fingerprint_changes_with_fields`: `class_fingerprint` resolves names through a module-level `_resolve_class(qualname) -> type`; monkeypatch it to return a dataclass `A(x: int)`, then `A(x: int, y: str)` under the same name; the two fingerprints differ.
  - `test_unknown_class_refused`: `class_fingerprint(["clinosim.nope.Missing"])` raises `StateError`.
  - `test_verify_files_detects_change`: write a file, record its hash, change one byte → `verify_files` raises naming the file.
  - `test_hospital_config_hash_stable_under_key_order`: two dicts with the same content in different key order hash equal.
- [ ] **Step 2: Run** `PYTHONPATH=. python -m pytest -q tests/unit/simulator/state/test_checkpoint.py` — fail.
- [ ] **Step 3: Implement** `checkpoint.py`.
- [ ] **Step 4: Run** — pass.
- [ ] **Step 5: Commit** `feat(simulator): add the state checkpoint with version, commit and class-fingerprint checks`.

### Task 4: Partitioned state store

**Files:**
- Create: `clinosim/simulator/state/store.py`
- Test: `tests/unit/simulator/state/test_store.py`, `tests/integration/simulator/test_state_store_round_trip.py`

**Interfaces:**
- Consumes: Task 1 accessors; Task 2 `assert_same_graph` (tests only); Task 3 `StateError`, `file_sha256`.
- Produces (all in `clinosim/simulator/state/store.py`):
  - File names: `CORE_FILE = "core.pkl.gz"`, `QUEUE_FILE = "queue.pkl.gz"`, `PATIENT_STORE = "patients.sqlite"`.
  - `@dataclass EngineState` with fields: `population: Any`, `hospital_state: Any`, `dispatch_state: _DispatchState`, `queue_heap: list[tuple]`, `queue_next_seq: int`, `ed_sampler_state: dict[str, Any]`, `known_persons: set[str]`, `n_life_events: int`, `n_hospital_events: int`, `patient_records: list[CIFPatientRecord]`, `patient_cache: dict[tuple[str, int | None], PatientProfile]`, `visit_day_spans: dict[tuple[str, date], list]`, `perinatal_emitted: dict[str, set[str]]`.
  - `capture_state(ctx: ForwardContext) -> EngineState` — references (no copies) to the context's objects plus `ctx.queue.snapshot()`, `ctx.ed_sampler.state()`, `perinatal_baseline_snapshot()`.
  - `@dataclass SaveResult` with `files: dict[str, str]` (file name → SHA-256) and `classes: list[str]` (sorted qualified names of every dataclass or pydantic model instance pickled).
  - `save_state(state: EngineState, directory: Path) -> SaveResult` — `directory` must not exist or be empty; writes the three files.
  - `load_state(directory: Path) -> EngineState` — assumes the caller verified the checkpoint (Task 5); rebuilds every list and dict in its saved order.
- Layout (the decisions the implementer cannot make alone):
  - **Core pickle** (`core.pkl.gz`): `population`, `hospital_state`, `dispatch_state`, `ed_sampler_state`, `known_persons`, the two counters. Its pickler raises `StateError` if it reaches a `CIFPatientRecord` or `PatientProfile` (message: the object's type and patient id).
  - **Patient units** (`patients.sqlite`, table `units(patient_id TEXT PRIMARY KEY, data BLOB NOT NULL)`, `data` = gzip of a pickle): one unit per patient id that appears as `record.patient.patient_id`, as a `patient_cache` key's first element, as a `visit_day_spans` key's first element, or as a `perinatal_emitted` key. A unit holds `records: list[tuple[int, CIFPatientRecord]]` (global position in `patient_records`), `profiles: list[tuple[int, key, PatientProfile]]` (position in `patient_cache` insertion order), `day_spans: list[tuple[int, key, list]]` (position in `visit_day_spans` order), `perinatal: set[str] | None`.
  - **Persistent references.** A unit's pickler writes a `PersonRecord` of the population as `("person", person_id)` and an `OutpatientVisitLedger` owned by a population person as `("ledger", person_id)`; it raises `StateError` when it reaches a record or profile owned by another patient (message names both patient ids). The queue's pickler writes records as `("record", position)`, profiles as `("profile", position)`, persons and ledgers as above.
  - **Queue pickle** (`queue.pkl.gz`): `queue_heap`, `queue_next_seq`.
  - **Load order:** core, then every unit (persons and ledgers resolved from the loaded core), then assemble `patient_records`, `patient_cache`, `visit_day_spans` by position, then the queue (records and profiles resolved by position).
  - `classes` are collected in the picklers' `persistent_id` hook from `type(obj)` when it is a dataclass or a pydantic model.
  - Pickle protocol 5; gzip level 6 (builder may change the level after Task 7's measurement).

- [ ] **Step 1: Write the failing unit tests** (synthetic objects built with the repo's factories under `tests/factories/` where they fit, otherwise minimal dataclass instances of the real types):
  - `test_round_trip_preserves_graph`: two persons, three records (one patient with two), profiles whose `visit_ledger` is the person's ledger, a queue holding a `post_discharge` payload `(record, datetime)`, day spans, a tracker entry; `save_state` then `load_state`; `assert_same_graph(vars(original), vars(loaded))` (all fields of `EngineState`).
  - `test_queue_record_payload_is_the_loaded_record`: after load, the record inside the `post_discharge` payload `is` `loaded.patient_records[i]` for the right `i`.
  - `test_cross_patient_reference_is_refused`: make patient A's profile hold a reference to patient B's record → `save_state` raises `StateError` naming both ids.
  - `test_core_reaching_a_record_is_refused`: attach a record to a person attribute → `StateError`.
  - `test_unit_without_records_round_trips`: a patient with only `visit_day_spans` and a tracker entry.
  - `test_classes_collected`: `SaveResult.classes` contains `clinosim.types.output.CIFPatientRecord` and `clinosim.types.patient.PatientProfile` qualified names.
- [ ] **Step 2: Run** `PYTHONPATH=. python -m pytest -q tests/unit/simulator/state/test_store.py` — fail.
- [ ] **Step 3: Implement** `store.py`.
- [ ] **Step 4: Write the integration test** `tests/integration/simulator/test_state_store_round_trip.py`, parametrized US and JP, `catchment_population=200`, seed 42, `time_range=("2025-01-01","2025-12-31")`, `snapshot_date="2025-12-31"`: `forward = simulate_forward(config)`, `state = capture_state(forward.ctx)`, save to `tmp_path`, load, `assert_same_graph(vars(state), vars(loaded))`. Assert the JP or US run has at least one newborn tracker entry or a `post_discharge` queue entry (precondition with `pytest.fail` if neither country has one, so the identity paths are exercised). If the test finds a shared object outside the four reference kinds, add a reference kind for it (keyed by a stable id), and say so in the report.
- [ ] **Step 5: Run** both test files — pass. Commit `feat(simulator): save the engine state as a core and one unit per patient`.

### Task 5: Save hook, restore, and finishing from a loaded state

**Files:**
- Create: `clinosim/simulator/state/engine_state.py`
- Modify: `clinosim/simulator/engine.py` (extract the configuration-derived setup so both `simulate_forward` and restore use it; add the hook)
- Modify: `clinosim/simulator/state/__init__.py` (re-exports)
- Test: `tests/integration/simulator/test_state_restore.py`, `tests/unit/simulator/state/test_engine_state.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4.
- Produces:
  - In `engine.py`: `run_beta(config=None, hospital_config_path=None, cache_dir=None, *, on_forward_done: Callable[[ForwardResult], None] | None = None) -> CIFDataset` — calls `on_forward_done(forward)` after `simulate_forward` and before `finish_run`. A private helper builds the configuration-derived objects (healthcare, protocols, demographics, hospital_ops, roster from `PHASE_ROSTER`, hospital scale, inpatient departments, beds, follow-up data, country key, window and stop day) and is used by `simulate_forward` unchanged in behaviour.
  - In `engine_state.py`:
    - `save_engine_state(forward: ForwardResult, directory: Path, *, formats: Sequence[str], end_chain: Sequence[str] = ()) -> Checkpoint` — `capture_state` + `save_state` + `write_checkpoint` with every Checkpoint field filled (`catchment_population` is the resolved population, `first_start = forward.window[0]`, `end = forward.ctx.stop_day`, `hospital_config_hash(forward.hospital_ops)`, `terminology_identity(config.country)`, `source_commit()`, `class_fingerprint(result.classes)`).
    - `restore_forward_result(directory: Path, *, hospital_config_path: str | None = None) -> ForwardResult` — `read_checkpoint`, `check_compatible`, `verify_files` (before any unpickling), rebuild `SimulatorConfig.model_validate(checkpoint.config)`, rebuild the configuration-derived objects with the helper, refuse with `StateError` when `hospital_config_hash` differs, `load_state`, `restore_perinatal_baseline`, then a `ForwardContext` with the loaded objects, `prev_admission_cache={}`, a fresh `InpatientStayIndex`, `EventQueue.restore(...)`, an `EDSlotSampler(ctx)` with `restore_state(...)`, and `known_persons`; return a `ForwardResult` with the same `window`, `vital_as_of`, `hospital_scale`, `hospital_ops`, `roster` as the saving run.
  - `fired_counters` and log stage totals are not saved (ruling: they are diagnostics of one process; the finishing steps' counters start from the restored process's values).

- [ ] **Step 1: Write the failing integration test** `tests/integration/simulator/test_state_restore.py`, parametrized US and JP (p=200, seed 42, 2025-01-01 to 2025-12-31, snapshot 2025-12-31):
  - `test_finish_from_loaded_state_writes_same_cif`: `forward = simulate_forward(config)`; `save_engine_state(forward, tmp/"state", formats=["fhir-r4"])`; `write_cif(finish_run(forward), tmp/"a")`; `restored = restore_forward_result(tmp/"state")`; `write_cif(finish_run(restored), tmp/"b")`; every file under `a` and `b` is byte-identical (same file set). If `write_cif` writes a wall-clock value, compare that file with the field masked and name the field in a comment.
  - `test_restored_context_is_same_graph`: `simulate_forward`, `save_engine_state`, `restore_forward_result`, and compare the two contexts before any `finish_run` runs (it mutates in place): `assert_same_graph` over `population`, `patient_records`, `patient_cache`, `visit_day_spans`, `hospital_state`, `dispatch_state`, queue heap, `known_persons`, counters, and the regenerated `roster`, `protocols`, `demo`, `healthcare`, `hospital_ops`, `followup_data` (so a saved object that was shared with a regenerated one shows up as lost sharing).
- [ ] **Step 2: Write the failing unit tests** in `tests/unit/simulator/state/test_engine_state.py` (use a tiny saved state from a p=50, one-month run built once per module with a fixture):
  - `test_tampered_core_is_refused_before_unpickling`: flip one byte of `core.pkl.gz`; monkeypatch `pickle.Unpickler` (or the store's loader) to fail the test if called; `restore_forward_result` raises `StateError` naming `core.pkl.gz`.
  - `test_version_mismatch_refused`, `test_fingerprint_mismatch_refused`: edit `checkpoint.json` → `StateError`.
  - `test_hospital_config_mismatch_refused`: restore with a different hospital config file (use one from the repo's hospital config examples) → `StateError` naming `hospital_config_hash`.
  - `test_checkpoint_fields_filled`: `end == "<snapshot date>"`, `end_chain == []`, `formats == ["fhir-r4"]`, `files` has the three state file names, `classes` non-empty.
- [ ] **Step 3: Run** both — fail.
- [ ] **Step 4: Implement** the hook, the helper extraction and `engine_state.py`.
- [ ] **Step 5: Run** the new tests and `PYTHONPATH=. python -m pytest -q tests/regression -m regression` (unchanged goldens) and `tests/integration/simulator/test_end_date_independence.py` — pass. Commit `feat(simulator): save the state between the forward loop and the finishing steps, and restore it`.

### Task 6: CLI `--save-state HOME`, the dataset home, and docs

**Files:**
- Create: `clinosim/simulator/state/home.py`, `docs/reference/incremental-generation.md`, `docs/reference/incremental-generation.ja.md`
- Modify: `clinosim/simulator/cli_simulate.py`, `docs/reference/cli.md`, `docs/reference/cli.ja.md`, `mkdocs.yml` (nav next to the CLI reference), `clinosim/simulator/README.md`, `clinosim/simulator/README.ja.md`
- Test: `tests/unit/simulator/state/test_home.py`, `tests/integration/simulator/test_save_state_cli.py`

**Interfaces:**
- Consumes: Task 5 `run_beta(..., on_forward_done=...)`, `save_engine_state`.
- Produces in `home.py`:
  - `@dataclass(frozen=True) DatasetHome` with `root: Path` and properties `state_dir` (`root/"state"`), `new_state_dir` (`root/"state.new"`), `prev_state_dir` (`root/"state.prev"`), and `delta_dir(end: date) -> Path` (`root/"deltas"/end.isoformat()`).
  - `STATE_FILES = (CHECKPOINT_FILE, CORE_FILE, QUEUE_FILE, PATIENT_STORE)`.
  - `prepare_fresh(home: DatasetHome) -> None`: `StateError` if `state_dir` exists ("HOME already holds a saved state; choose another HOME"); a leftover `new_state_dir` is cleared by deleting each of `STATE_FILES` that exists and then `rmdir` (an unknown file inside it → `StateError` naming it, nothing deleted).
  - `commit_state(home: DatasetHome) -> None`: clear `prev_state_dir` the same way (known names only, then `rmdir`), rename `state_dir` to `prev_state_dir` if it exists, rename `new_state_dir` to `state_dir`.
- CLI (`cli_simulate.py`):
  - `--save-state HOME` (metavar `HOME`, help text names the layout). `-o/--output` default becomes `None`; resolved to `DatasetHome(HOME).delta_dir(end_date)` with `--save-state`, else `./output` (the old default).
  - `--save-state` with `--cache-dir` → `parser.error(...)`.
  - Order: `prepare_fresh` before the run; `run_beta(..., on_forward_done=lambda f: save_engine_state(f, home.new_state_dir, formats=args.format))`; after the narrative pass and every export finished, `commit_state(home)`; print one line naming `HOME/state`.

- [ ] **Step 1: Write the failing unit tests** (`test_home.py`): `test_fresh_save_refuses_existing_state`; `test_prepare_fresh_clears_leftover_new_state`; `test_prepare_fresh_refuses_unknown_file`; `test_commit_state_rotates_prev` (state → prev, new → state, old prev's known files deleted).
- [ ] **Step 2: Write the failing integration tests** (`test_save_state_cli.py`, US, p=100, seed 42, `--start 2025-01-01 --end 2025-03-31`, via the CLI entry point in-process as the repo's other CLI integration tests do):
  - `test_save_state_does_not_change_output`: run once with `-o A` and no flag, once with `--save-state H -o B`; every file under `A/cif` and `B/cif` and under `A/fhir_r4` and `B/fhir_r4` byte-identical, except files that carry the output path or a wall-clock time (name each such file and field in the test; mask only that field).
  - `test_save_state_home_layout`: with `--save-state H` and no `-o`: `H/deltas/2025-03-31/fhir_r4/` exists, `H/state/` holds the four `STATE_FILES`, `H/state.new/` does not exist.
  - `test_failed_run_keeps_previous_state`: run with `--save-state H` while an export step is monkeypatched to raise → the command fails, `H/state/` does not exist and `H/state.new/` holds the files; a second run into the same `H` without the monkeypatch succeeds, `H/state/` holds the four files and `H/state.new/` is gone.
  - `test_save_state_with_cache_dir_refused`: exit code 2 and the message names both options.
- [ ] **Step 3: Implement** `home.py` and the CLI changes.
- [ ] **Step 4: Docs.** `docs/reference/incremental-generation.md` (+ `.ja.md`): what `--save-state HOME` writes (the layout above), that the state is replaced only after every output is written and the previous one is kept, that the state is valid for this clinosim version and commit only, the trust rule (the state is a pickle; load only a state you produced yourself; the content hash is checked first), that `--save-state` cannot be combined with `--cache-dir`, that resuming arrives in a later step, and a "State size" section with a placeholder sentence that Task 7 replaces. `cli.md`/`cli.ja.md`: the option. Simulator README en/ja: one paragraph on `clinosim/simulator/state/`. `mkdocs build --strict -d <scratch dir>` passes.
- [ ] **Step 5: Run** all new tests, `PYTHONPATH=. python -m pytest -q tests/unit -n auto`, lint, format, mypy, vulture, `python scripts/check_comments.py` — pass. Commit `feat(cli): add simulate --save-state HOME with an atomically replaced state directory`.

### Task 7: Measure size, time and memory (controller)

**Files:**
- Modify: `docs/reference/incremental-generation.md`, `docs/reference/incremental-generation.ja.md` ("State size" section)

- [ ] **Step 1:** For US, seed 42, `--start 2025-01-01 --end 2025-12-31`, populations 1,000, 10,000 and 100,000, one at a time under the cohort lock: `/usr/bin/time -l clinosim simulate ... --save-state H` with and without `--save-state` (for the time and memory overhead). Record wall time, maximum resident set size, the size of each file in `H/state/`, and the time spent in `save_engine_state` (from the simulator log or a timing line the task adds to the log).
- [ ] **Step 2:** Write the numbers into the "State size" section (en and ja) with the machine (CPU count, memory) and the clinosim commit. If gzip dominates the save time, note it (5.2 allows a faster compressor later).
- [ ] **Step 3:** Delete each HOME and output by exact path after its numbers are recorded. Commit `docs(simulator): report state size, time and memory at 1,000 to 100,000 people`.
