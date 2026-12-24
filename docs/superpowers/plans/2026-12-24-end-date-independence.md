# End-date independence (incremental generation, PR 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The simulation never reads the end date: the end date only stops the event loop and selects an output view, so a run to E1 is exactly the first part of a run to E2.

**Architecture:**
- `run_beta` is split into a forward part that returns the raw state, and a finishing part that applies a single output view at the end date and then runs the existing post-loop passes.
- Events after the end date stay in the queue.
- Stays are simulated whole; every cut at the end date moves into `clinosim/simulator/snapshot_view.py`.
- Deaths are drawn for whole calendar years.

Section 5.1 item 5 (the look-back rule after a resume) needs no code in this PR: `ctx.window[0]` is the run's own start, which is the first run's start until PR 3 adds resume.

**Tech Stack:** Python 3.11+, pytest (xdist), the clinosim simulator.

**Spec:** `docs/superpowers/specs/2026-12-24-incremental-generation-design.md`, sections 5.1, 5.4 and 8 (end-date independence and guard tests), delivery item 1. Issue: #5134 (part of #5132).

## Global Constraints

- PR body: first line `Addresses #5134`. It is in English, self-contained, and has a `## Changelog` section. Do not edit CHANGELOG.md.
- Commits use `git commit --signoff` only. Add no Co-Authored-By, Claude-Session or "Generated with" lines to commits, the PR or issues.
- Work in a separate git worktree, never in the primary checkout. Run every command with `cd <worktree> && PYTHONPATH=. ...`.
- Before push, all of these must pass:
  - `ruff check`
  - `ruff format --check`
  - `mypy clinosim/`
  - `vulture` at 60% with the repo whitelist
  - `PYTHONPATH=. python -m pytest tests/unit -n auto -q`
- Constants belong in YAML or config, not in code. Code keeps only a fallback default. A new tunable value goes in the YAML its module already reads, with a plain-language comment.
- Every docs change is made in both en and ja, and `mkdocs build --strict` must pass.
- Generated cohorts go in new timestamped directories outside the repository. They are deleted by exact name right after their numbers are recorded. Never use `rm -rf`.
- Output changes are approved (MINOR), but every changed record class must be explained in the PR with counts (Task 8).
- Determinism scope stays "same options give the same data". Do not add cross-patient byte gates.

## Review Focus

1. **The end date falls inside a delivery stay.** Expected: the mother's and the newborn's records are both shown in progress, with no discharge and nothing after the end day. The newborn shows no given name inside the naming window. Test: owned by Task 4.
2. **The end date is 31 December.** Expected: the next year's aging and calendar have not run in the E1 run, and the raw records up to E1 still equal the E2 run. Test: in the Task 2 case list.
3. **The person dies in hospital after the end date, during a stay open at it.** Expected: the output shows the person alive, the encounter in progress, and no death date. Test: owned by Task 4.
4. **The stay is discharged on the end day, but a lab result is reported the next morning.** Expected: the result is withheld (no value, order still open). Test: owned by Task 4.
5. **A config has no `snapshot_date`** (library callers, `run_forced`). Expected: the view is a no-op, stays are whole, and nothing crashes. Test: owned by Task 4.

---

### Task 1: Split `run_beta` into a forward part and a finishing part (no output change)

**Files:**
- Modify: `clinosim/simulator/engine.py:126-342`
- Modify: `clinosim/simulator/phases/_forward_loop.py:95-127` (ForwardContext fields), `:150-260` (run_forward_loop)
- Test: `tests/unit/simulator/test_engine_split.py`

**Interfaces:**
- Produces:
  - `ForwardResult` dataclass in `engine.py`. Fields:
    - `config: SimulatorConfig`
    - `ctx: ForwardContext`
    - `window: tuple[date, date]`
    - `vital_as_of: date`
    - `hospital_scale: str`
    - `hospital_ops: dict`
    - `roster: StaffRoster`
  - `simulate_forward(config: SimulatorConfig, hospital_config_path: str | None = None, cache_dir: Path | str | None = None) -> ForwardResult`. Everything in `run_beta` up to and including `run_forward_loop`.
  - `finish_run(forward: ForwardResult) -> CIFDataset`. Everything after the loop: `sync_profile_death_dates`, `reconcile_chronic_onsets`, POST_RECORDS, metadata.
  - `run_beta(...)` keeps its signature and becomes `finish_run(simulate_forward(...))`.
  - `ForwardContext` gains `queue: EventQueue | None = None` and `ed_sampler: EDSlotSampler | None = None`. `run_forward_loop` stores its queue and sampler there instead of in locals.

- [ ] **Step 1: Write the test**

```python
def test_run_beta_equals_finish_of_forward():
    cfg = small_config(country="US", population=60, seed=7, start="2025-01-01", end="2025-03-31")
    a = run_beta(cfg)
    b = finish_run(simulate_forward(cfg))
    assert [cif_record_dict(r) for r in a.patients] == [cif_record_dict(r) for r in b.patients]

def test_forward_keeps_queue_and_sampler_on_ctx():
    fwd = simulate_forward(small_config(country="US", population=60, seed=7, start="2025-01-01", end="2025-03-31"))
    assert fwd.ctx.queue is not None and fwd.ctx.ed_sampler is not None
```

`small_config` is a test helper built on `SimulatorConfig` the way existing engine tests build theirs. Reuse the fixture in `tests/unit/simulator/conftest.py` if one exists.

- [ ] **Step 2: Run it.** `PYTHONPATH=. python -m pytest tests/unit/simulator/test_engine_split.py -q`. Expected: FAIL (ImportError on `simulate_forward`).
- [ ] **Step 3: Implement** the split. This is a pure move of code; no behaviour changes.
- [ ] **Step 4: Run** the new test and `tests/unit/simulator -n auto -q`. Expected: PASS.
- [ ] **Step 5: Byte-identical check.**
  1. Generate US and JP at p=100, seed 42, `--end 2025-06-30`, with `--format cif fhir-r4`, on `origin/master` and on the branch.
  2. Compare: `diff -r` on `fhir_r4/` excluding `manifest.json` and `_generator_metadata.json`, and on `cif/structural`.
  
  Expected: no differences. Then delete the four cohorts by name.
- [ ] **Step 6: Commit** `refactor(simulator): split run_beta into simulate_forward and finish_run`.

### Task 2: The end-date independence test (expected to fail until Task 6)

**Files:**
- Create: `tests/integration/simulator/test_end_date_independence.py`

**Interfaces:**
- Consumes: `simulate_forward` (Task 1), `cif_record_dict` (`clinosim/modules/output/cif_writer.py:121`).

- [ ] **Step 1: Write the test**

```python
CASES = [("US", "2025-06-17"), ("US", "2025-06-30"), ("US", "2025-12-31"),
         ("JP", "2025-06-17"), ("JP", "2025-12-31")]
E2 = "2026-03-31"

def _raw(rec):
    d = cif_record_dict(rec)
    d.pop("patient")            # the shared profile holds end-of-run state by design
    return d

@pytest.mark.xfail(strict=True, reason="made to pass by Tasks 3-6 of the end-date independence plan")
@pytest.mark.parametrize("country,e1", CASES)
def test_records_up_to_e1_do_not_depend_on_the_end_date(country, e1):
    cfg1 = config(country=country, population=200, seed=42, start="2025-01-01", end=e1)
    cfg2 = config(country=country, population=200, seed=42, start="2025-01-01", end=E2)
    last = datetime.fromisoformat(e1).replace(hour=23, minute=59, second=59)
    r1 = {r.encounters[0].encounter_id: _raw(r) for r in simulate_forward(cfg1).ctx.patient_records}
    r2 = {k: v for k, v in ((r.encounters[0].encounter_id, _raw(r)) for r in simulate_forward(cfg2).ctx.patient_records)
          if r2_start(v) <= last}
    assert r1.keys() == r2.keys()
    for k in r1:
        assert r1[k] == r2[k], k
```

`r2_start(v)` is the earliest `admission_datetime` of the record dict's encounters. `config()` sets `time_range=(start, end)` and `snapshot_date=end` the way `cli_simulate.py:210` does.

- [ ] **Step 2: Run it.** Expected: XFAIL for every case. If any case passes, the test is too weak: shrink nothing, and investigate before going on.
- [ ] **Step 3: Commit** `test(simulator): add the end-date independence test (xfail)`.

### Task 3: Keep events after the end date in the queue; stop at the end day

**Files:**
- Modify: `clinosim/simulator/phases/_forward_loop.py:155-241` (`in_window` and its callers), `:212` (`pop_through` bound)
- Modify: `clinosim/simulator/engine.py` (`ForwardContext(... stop_day=...)`)
- Test: `tests/unit/simulator/test_forward_queue_keeps_future.py`

**Interfaces:**
- Produces:
  - `ForwardContext.stop_day: date`, the end day. It replaces the role of `cutoff` in the loop. `cutoff` stays only until Task 5 removes its last reader.
  - After `run_forward_loop`, `ctx.queue` holds every event dated after `stop_day`, and none dated on or before it.

- [ ] **Step 1: Write the test**

```python
def test_events_after_the_end_day_stay_queued():
    fwd = simulate_forward(config(country="US", population=200, seed=42, start="2025-01-01", end="2025-06-17"))
    days = [entry[0] for entry in fwd.ctx.queue._heap]
    assert days and min(days) > date(2025, 6, 17)
    assert any(e[-1].kind == "calendar" for e in fwd.ctx.queue._heap)
```

- [ ] **Step 2: Run it.** Expected: FAIL (the queue is empty or holds only in-window events).
- [ ] **Step 3: Implement.**
  - `in_window(when)` becomes `after_start(when) -> bool`, which returns `ctx.window[0] <= when`. Every caller pushes whatever passes it.
  - The month loop pops through `min(_month_last_day(year, month), ctx.stop_day)`.
  - The month list still ends at the end month (`_derive_time_range_bounds`).
- [ ] **Step 4: Run** the new test and `tests/unit/simulator -n auto -q`. Expected: PASS, apart from tests that asserted the old dropping; update those to the new rule.
- [ ] **Step 5: Commit** `feat(simulator): keep events after the end date in the queue`.

### Task 4: Simulate stays whole; move every end-date cut into one output view

**Files:**
- Create: `clinosim/simulator/snapshot_view.py`
- Modify (remove the cut from the simulation, keep the helper bodies by moving them into the view):
  - `clinosim/simulator/inpatient.py:455-457, 701-707, 1486-1524, 1553-1554`
  - `clinosim/simulator/unknown_condition.py:423-431, 506-511`
  - `clinosim/simulator/perinatal.py:392, 669-720, 1226-1270`
  - `clinosim/simulator/encounter_setup.py:113-200` (the helpers move to the view; `snapshot_end_of_day` stays as a shared helper)
  - `clinosim/modules/hai/snapshot.py` (called only by the view)
  - `clinosim/modules/antibiotic/enricher.py:70-150, 430` (doses capped at the encounter end, not the snapshot; no onset-after-snapshot skip)
  - `clinosim/modules/document/engine.py:280-300` (planners cover the whole stay)
  - `clinosim/modules/newborn/enricher.py:93-141`, `clinosim/modules/newborn/engine.py:618-846` (the screening result is always produced)
  - `clinosim/simulator/engine.py` (`finish_run` calls the view first)
- Test: `tests/unit/simulator/test_snapshot_view.py`, `tests/integration/simulator/test_view_no_future_values.py`

**Interfaces:**
- Produces:
  - `view_records_at(records: list[CIFPatientRecord], cutoff: datetime) -> None`, applied in place. `cutoff` is the last second of the end day (`snapshot_end_of_day`).
  - `finish_run` calls `view_records_at(forward.ctx.patient_records, snapshot_end_of_day(config.snapshot_date))` before `sync_profile_death_dates`, and skips the call when `snapshot_date` is unset.

The view rules:
1. **Every record:** drop each order, vital sign, lab result, administration, ADL assessment, intake-output record, procedure, rehabilitation session, microbiology result and document dated after `cutoff`.
2. **Every record:** withhold a result reported after `cutoff`. Use the logic of `withhold_results_after_snapshot`, applied to every record, not only open stays.
3. **An inpatient, unknown-condition or delivery stay whose discharge is after `cutoff`:**
   - status `IN_PROGRESS`;
   - `discharge_datetime=None`, `discharge_disposition=""`, `discharging_physician_id=""`;
   - `discharge_prescription=None`;
   - the death flag of the stay cleared;
   - the course cut (`cut_open_stay_course_at_snapshot`), and procedures, rehab sessions and intake-output cut (`cut_open_stay_at_snapshot`);
   - HAI cut (`hai.snapshot.cut_at_snapshot`).
4. **A newborn whose `date_of_birth` is within `_NEWBORN_NAMING_WINDOW_DAYS` of the end day:** the given name is shown empty, as today.

  The newborn name is now **always** sampled in `_build_newborn_patient`, so the stream no longer depends on the end date.

- [ ] **Step 1: Write the unit tests** in `test_snapshot_view.py`. Build records with `tests/factories`.

```python
def test_open_stay_is_shown_in_progress():           # discharge after cutoff
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-20T11:00", died=True)
    view_records_at([rec], datetime(2025, 6, 17, 23, 59, 59))
    enc = rec.encounters[0]
    assert enc.status == EncounterStatus.IN_PROGRESS and enc.discharge_datetime is None
    assert rec.discharge_prescription is None and not stay_death_flag(rec)
    assert all(v.timestamp <= datetime(2025, 6, 17, 23, 59, 59) for v in rec.vital_signs)

def test_result_after_cutoff_withheld_on_a_closed_stay():   # Review Focus 4
    rec = inpatient_record(admit="2025-06-15T09:00", discharge="2025-06-17T10:00",
                           lab_reported="2025-06-18T08:00")
    view_records_at([rec], datetime(2025, 6, 17, 23, 59, 59))
    assert all(o.result is None for o in rec.orders if o.order_id == "LAB-1")

def test_delivery_stay_open_at_cutoff():              # Review Focus 1
    mother, baby = delivery_records(delivered="2025-06-16T03:00", discharge="2025-06-20T10:00")
    view_records_at([mother, baby], datetime(2025, 6, 17, 23, 59, 59))
    assert {r.encounters[0].status for r in (mother, baby)} == {EncounterStatus.IN_PROGRESS}
    assert baby_given_name(baby) == ""

def test_view_is_a_noop_without_snapshot():           # Review Focus 5
    cfg = config(country="US", population=60, seed=7, start="2025-01-01", end="2025-03-31", snapshot=None)
    ds = finish_run(simulate_forward(cfg))
    assert all(r.encounters[0].status != EncounterStatus.IN_PROGRESS or r.encounters[0].discharge_datetime
               for r in ds.patients if r.encounters[0].encounter_type == EncounterType.INPATIENT)
```

- [ ] **Step 2: Write the integration test** `test_view_no_future_values.py`.
  - Generate US and JP at p=300, seed 42, `--end 2025-06-17`.
  - Walk every viewed CIF record dict and assert that no `date` or `datetime` value is after the end day.
  - The exceptions are keys that name a planned date, listed in a module-level `PLANNED_DATE_KEYS` with a one-line reason each (for example a medication `course_end`, or a Coverage period end).
  - Also assert that no person shown alive at the end day has a death in the output (Review Focus 3).
- [ ] **Step 3: Run both.** Expected: FAIL. The view does not exist, and today's cuts leave items such as a closed stay's next-morning result.
- [ ] **Step 4: Implement** the view and remove the cuts from the simulation code listed under Files.

  Builder's call: whether `PLANNED_DATE_KEYS` needs more entries. Each addition needs a reason that the value is a plan, not a fact dated after the end.
- [ ] **Step 5: Run** both tests and `tests/unit -n auto -q`. Expected: PASS. Tests that asserted the old in-simulation cut move to the view tests or are updated to assert whole raw stays.
- [ ] **Step 6: Commit** `feat(simulator): simulate stays whole and cut at the end date in one output view`.

### Task 5: Deaths drawn for whole years; stays see every drawn death

**Files:**
- Modify: `clinosim/modules/population/aging.py:418-499` (`advance_population`)
- Modify: `clinosim/modules/population/person_init.py:67-139` (`_draw_birth_year_death`)
- Modify: `clinosim/modules/population/vital_status.py:79-89` (`known_death_date`)
- Modify: `clinosim/simulator/_dispatch.py:541`, `clinosim/simulator/phases/_readmission.py:105`, `clinosim/simulator/phases/_forward_loop.py:187`
- Remove: the `cutoff` field of `ForwardContext` and the `cutoff=` parameter of `_dispatch_hospital_events`, once nothing reads them
- Test: `tests/unit/population/test_whole_year_death_exposure.py`

**Interfaces:**
- Produces:
  - `advance_population(population, year, country, *, window_start: date | None, rng) -> None`. The exposure is `(max(Jan 1, window_start, birth), Dec 31)`.
  - `_draw_birth_year_death(person, country, window_start: date | None, rng)`. Its exposure is `[birth, Dec 31 of the birth year]`. `person_init` passes `sim_window(config)[0]` or `None`.
  - `known_death_date(person: PersonRecord) -> date | None` returns `person.date_of_death`. Callers drop the cutoff argument.

- [ ] **Step 1: Write the tests**

```python
def test_last_year_exposure_runs_to_december_31(monkeypatch):
    seen = []
    monkeypatch.setattr(aging, "draw_community_death", lambda *a, exposure, **k: seen.append(exposure))
    advance_population(small_registry(), 2025, "US", window_start=date(2025, 1, 1), rng=default_rng(1))
    assert seen and all(hi == date(2025, 12, 31) for _, hi in seen)

def test_birth_year_death_exposure_runs_to_december_31(monkeypatch): ...   # same shape for _draw_birth_year_death

def test_known_death_date_has_no_cutoff():
    p = person(date_of_death=date(2025, 9, 1))
    assert known_death_date(p) == date(2025, 9, 1)
```

- [ ] **Step 2: Run them.** Expected: FAIL (the signatures differ).
- [ ] **Step 3: Implement.** No cutoff reaches the simulation after this task. The output view and `sync_profile_death_dates(as_of=...)` hide a death after the end day.
- [ ] **Step 4: Run** the tests and `tests/unit -n auto -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(population): draw deaths for whole years and let stays see them`.

### Task 6: Make the independence test pass, and add the guard test

**Files:**
- Modify: `tests/integration/simulator/test_end_date_independence.py` (remove the xfail)
- Create: `tests/unit/simulator/test_end_date_guard.py`
- Modify: `tests/unit/simulator/test_engine_cross_cursor.py` (drop exclusions that are no longer needed; any that remain get a reason)

- [ ] **Step 1: Remove the xfail and run** `PYTHONPATH=. python -m pytest tests/integration/simulator/test_end_date_independence.py -n auto -q`. Expected: PASS for all cases. Any failure is a remaining end-date read: find it and fix it at its source, and add it to the guard below. Never add an exclusion to the test.
- [ ] **Step 2: Write the guard test.**

```python
PATTERN = re.compile(r"snapshot_date|snapshot_dt|snapshot_end_of_day|time_range\[\s*-?1\s*\]|sim_window\(|\.cutoff\b")
ALLOWED = {  # path prefix -> why reading the end date there is output-side or setup
    "clinosim/modules/output/": "FHIR/CSV/CIF writers render the view",
    "clinosim/simulator/snapshot_view.py": "the output view",
    "clinosim/simulator/engine.py": "loop bounds and finish_run",
    "clinosim/simulator/_setup.py": "loop bounds",
    "clinosim/simulator/cli_": "command-line parsing",
    "clinosim/simulator/memoize.py": "previous-snapshot cache manifest",
    "clinosim/types/": "config and metadata fields",
    # POST_RECORDS enrichers run after the view, as of the end date:
    "clinosim/modules/immunization/enricher.py": "...",
    "clinosim/modules/health_checkup/engine.py": "...",
}

def test_no_simulation_module_reads_the_end_date():
    offenders = [f"{p}:{n}" for p, n, line in scan_python_files("clinosim")
                 if PATTERN.search(code_part(line)) and not any(p.startswith(a) for a in ALLOWED)]
    assert offenders == []
```

`code_part` strips comments and docstrings. Builder's call: complete `ALLOWED` from what the scan finds. Each entry must be output-side (POST_RECORDS, writers, CLI, setup), not simulation.
- [ ] **Step 3: Run it.** Expected: PASS. If not, fix the offender at its source.
- [ ] **Step 4: Run** `tests/unit -n auto -q` and `tests/integration -n auto -q` (the integration run can be long; run it in the background and keep working).
- [ ] **Step 5: Commit** `test(simulator): guard against end-date reads and require end-date independence`.

### Task 7: Goldens and existing byte tests

**Files:**
- Regenerate the golden or corpus files that the suites in `tests/regression` and `tests/refactor_corpus` compare against, with the documented command (`clinosim/simulator/cli_regenerate.py`, see `docs/CONTRIBUTING-modules.md`).

- [ ] **Step 1: Run** `tests/regression` and `tests/refactor_corpus`. Note every failing golden.
- [ ] **Step 2:** For each failing golden, confirm that the difference is one of the classes Task 8 reports. Then regenerate it with the documented command.
- [ ] **Step 3: Run** the suites again. Expected: PASS.
- [ ] **Step 4: Commit** `test: regenerate goldens for end-date independence`.

### Task 8: Measure the output change; docs; PR

**Files:**
- Create: `scripts/compare_end_date_independence.py` (a measurement script, kept in the repo for the next resume PRs)
- Modify: `docs/design-guides/determinism-and-rng-spec.md` and `.ja.md` (a binding rule: "the end date stops the clock")
- Modify: `docs/design-guides/encounter-lifecycle-and-export-spec.md` and `.ja.md` (where AD-32 cuts are described: they now live in the output view)

- [ ] **Step 1: Write the script.** `compare_end_date_independence.py OLD_COHORT NEW_COHORT` reads both `cif/structural/patients`, pairs records by file name, and prints counts by class:
  - open-at-end stay changed;
  - item after the end day removed;
  - result withheld;
  - death date changed;
  - newborn name;
  - record only in old;
  - record only in new;
  - other.
  
  An "other" count above 0 needs an explanation in the PR.
- [ ] **Step 2: Measure.**
  1. Generate US and JP at p=1000, seed 42, `--end 2025-12-31`, with `--format cif`, on `origin/master` and on the branch. Use timestamped directories, one cohort at a time.
  2. Run the script.
  3. Record the output in the PR body.
  4. Delete the four cohorts by name in the same command.
- [ ] **Step 3: Docs.**
  - Add the rule to both determinism spec files: nothing in the forward simulation reads the end date. The end date stops the loop and selects the output view (`clinosim/simulator/snapshot_view.py`). A guard test enforces this.
  - Point the AD-32 paragraphs to the view.
  - Run `mkdocs build --strict`.
- [ ] **Step 4: Full local gate.** Run every check in Global Constraints.
- [ ] **Step 5: Commit, push, PR.**
  - PR title: `feat(simulator): make the simulation independent of the end date`.
  - The body starts with `Addresses #5134`. It explains the rule, the view, the measured changes by class, and the tests.
  - `## Changelog` entry: "Changed: the simulation no longer depends on the end date. A stay open at the end date is simulated whole and shown as in progress; results reported after the end day are withheld for every stay; community deaths are drawn for whole calendar years. Output near the end date changes (MINOR)."
- [ ] **Step 6: Merge.** Run `gh pr merge --auto --rebase <PR>`, then `set -o pipefail; scripts/wait-pr-ci.sh <PR> --timeout-seconds 3600`. Close #5134 if it is still open.
