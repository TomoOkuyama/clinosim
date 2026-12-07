# tests/ conventions

Anchor doc for `clinosim`'s test suite. Rules only — the rationale lives in
each linked follow-up. When a rule and this file disagree, this file wins.

## Directory layout — mirror `clinosim/`

The path under `tests/` mirrors the path under `clinosim/`.

| Test file                                | Covers                                |
| ---------------------------------------- | ------------------------------------- |
| `tests/unit/output/test_foo.py`          | `clinosim/modules/output/foo.py`      |
| `tests/unit/simulator/test_bar.py`       | `clinosim/simulator/bar.py`           |
| `tests/integration/test_baz_chain.py`    | multi-module chain in `clinosim/`     |

`tests/unit/` has no `test_*.py` at its top level (Issue #4593 moved the 583 that were there).
**Put a test under the directory that mirrors the code it exercises**:
`tests/unit/modules/<module>/` for `clinosim/modules/<module>/` (the output module keeps its older
`tests/unit/output/`), `tests/unit/<package>/` for `simulator`, `codes`, `locale`, `types`, `eval`,
`audit`, `countries`, `benchmarks`, `dataset`, `log`, `age_bands` and `api`, `tests/unit/core/` for the
top-level modules of `clinosim/` (`determinism`, `seeding`, `timeutil`, `datafiles`, `country_profile`,
`fired_counters`), `tests/unit/scripts/` for `scripts/`, `tests/unit/docs/` for the guards of a
specification or a document, `tests/unit/repo/` for a check of the repository as a whole (module
boundaries, code/data separation, loose fields, packaging, literal scans), and `tests/integration/`
for a multi-module chain. Do not add a file to `tests/unit/` directly.

The guard `tests/unit/docs/test_test_layout_guard.py` enforces this. It
freezes today's number of flat `tests/unit/test_*.py` files and of local
`_patient`, `_stay` and `_record` builders (the totals and their content keys
are in `tests/unit/layout_ratchet_baseline.json`, the shared ratchet format of
`tests/unit/ratchet_baseline.py`). A new flat file or a new local builder fails
the test with the directory or fixture to use; moving a file to its mirrored
directory is not a new file; deleting one needs no baseline edit. The totals are
lowered by `python -m tests.unit.layout_ratchet --write` (a nightly job or the
maintainer, never inside a feature change).

## Run the tests of one module

The unit tests of one module live in `tests/unit/modules/<m>/`; run them with
`python -m pytest tests/unit/modules/<m> -q -n 3`. Some modules also have tests in an older
directory (`tests/unit/<m>/` for `drug_safety`, `observation`, `order`, `document`, `longitudinal`
and `output`) and in `tests/integration/`. One command
covers all of them, so you do not need to know which exist:

```bash
python -m pytest tests/unit tests/integration -k <m> -q -n 3
```

`<m>` is the module directory name under `clinosim/modules/` (for example
`drug_safety`). `-k` matches a test's file, directory, class and function names
as a case-insensitive substring, so a short name also selects other tests that
contain it (`hai` matches more than the `hai` module) and a test of the module
whose name never mentions it is not selected; combine keywords with
`-k "<m> or <related>"` where needed. Collecting the whole tree costs about
16 s before the first test runs. To skip that, list only the directories that
exist for the module (`ls -d tests/unit/<m> tests/unit/modules/<m>`)
and pass them to `python -m pytest`.

Measured on a 14-core Mac with `-n 3` (the thread variables set to 1):

| Module | Command | Tests | Wall time |
| --- | --- | --- | --- |
| `immunization` | `python -m pytest tests/unit/modules/immunization -q -n 3` | 306 | 3.2 s |
| `drug_safety` | `python -m pytest tests/unit/modules/drug_safety tests/unit/drug_safety -q -n 3` | 549 | 3.9 s |

The directory-only forms are faster and skip the integration tests, so
run the full command before you open a pull request. CI is unchanged: it runs
every directory.

## Record invariants — `tests/invariants/`

The place for "my rule holds for every patient" (Issue #3983). Each family module (`temporal.py`, `medication.py`, `labs.py`) holds pure checks over one structural CIF record (`cif.py::RecordView`) and registers them by rule id in `registry.py`; `run.py` generates the forced-scenario corpus of `tests/refactor_corpus/` and a US and a JP cohort and compares the violation total of every `<source>/<rule>` with the shrink-only baseline `baseline.json` (a rise fails, a fall passes). Where each part runs:

| Part | Command | Tier |
| ---- | ------- | ---- |
| The checks on hand-built records, the baseline logic | `pytest tests/unit/invariants` | unit suite (every PR, about 2 s) |
| The allowance table model and loader | `pytest tests/unit/modules/encounter/test_temporal_allowances_3983.py` | unit suite |
| Every invariant over the corpus and the cohorts | `pytest tests/invariants` (or `python -m tests.invariants --examples 3`, which also prints examples) | nightly (`nightly.yml`, about 70 s) |
| The FHIR adapter and the report rules on hand-built FHIR resources | `pytest tests/unit/invariants/test_fhir_record_invariants_4043.py` | unit suite |

To add an invariant: write `check(view) -> Iterable[Violation]` in a new module `tests/invariants/rules/<rule>.py` and register it there with `register_invariant(Invariant(rule, description, check))`; the module is discovered when the package is imported, so no shared file (`__init__.py`, `baseline.json`) is edited and parallel pull requests that add rules do not conflict. Add a unit test with a record that breaks it. `baseline.json` stores only non-zero totals and a rule it does not name reads as 0, so a rule with no violations needs no baseline change; a rule that already has violations enters with `python -m tests.invariants --write --enter <rule>` (existing totals can only go down). An item class that may legitimately follow the end of its encounter goes in `clinosim/modules/encounter/reference_data/rules/temporal_allowances.yaml` with its reason. `pytest tests/invariants` reuses outputs already generated with `--out DIR` when `CLINOSIM_INVARIANTS_OUTPUT=DIR` is set.

Both layers (Issue #4043): the cohorts are generated with CIF and FHIR R4 (the corpus always writes both), and every rule runs once on the CIF records (source `<source>`) and once on the FHIR export (source `fhir_<source>`). `fhir.py` builds the record shape from the FHIR NDJSON, one record per Patient, from what FHIR states: each Encounter's own `period` (the ED bridge and the inpatient Encounter are two windows), each resource's own Encounter reference, the structural-key identifiers as ids. A rule is written once against `RecordView`; a section only FHIR states (`observations`, `reports`) is read when present, and `RecordView.reports` derives the reports of a CIF record (`reports.py`: request before report, results before report, specimen before result, one Encounter per report). A violation only in `fhir_<source>` is an export-layer defect. A unit test builds its FHIR resources from `fhir.py::sample_resources` (a clean stay admitted through the ED) and changes one field.

## CIF shape guard — `tests/unit/output/test_cif_schema_shape_4596.py`

A pull request that adds, removes or renames a top-level field of `CIFMetadata` or `CIFPatientRecord` (`clinosim/types/output.py`) fails this guard until it decides about `CIF_SCHEMA_VERSION`. The recorded field sets per version are data, in `tests/unit/output/cif_shape_table_4596.yaml`. An added field costs one table line and no version bump; a removal or rename needs the bump and a new table entry (a reader of the previous version would misread the file); say which in the `CHANGELOG.md`. The rule is in `clinosim/modules/output/SPEC.md`, "CIF schema version". Every reader of `cif/metadata.json` must keep working on a dataset without `cif_schema_version` and on one with a key it does not know (`tests/unit/output/test_cif_metadata_readers_tolerance_4596.py`).

## Marker policy — path is authoritative

Pytest markers today (~745× `unit`, ~221× `integration`) are decorative:
CI selects by directory (`tests/unit/**` → unit, etc.), not by marker.
Do not add per-module `pytestmark = pytest.mark.unit` boilerplate — the
directory encodes the same fact. Reserve markers for cross-cutting selectors
that a path cannot express.

## Marker vocabulary

Declared in `pyproject.toml [tool.pytest.ini_options] markers`:

| Marker        | Meaning                                                            |
| ------------- | ------------------------------------------------------------------ |
| `unit`        | fast, no filesystem beyond fixtures                                |
| `integration` | multi-module chain, may touch tmp filesystem                       |
| `e2e`         | full simulation run, slow                                          |
| `regression`  | AD-66 α-min narrative regression suite (opt-in)                    |
| `serial`      | mutates shared filesystem/global state — xdist runs it single-worker |

`slow` is NOT a marker. Sharding is duration-based via `.test_durations`, not
marker-based: PR CI splits the unit and integration suites into shards by whole
test file with `scripts/ci_split_by_file.py` (a file weighs the sum of its
tests' durations in `.test_durations`, and files are bin-packed longest first
onto the least-loaded shard). Do not add `pytest.mark.slow`.

Do not mix `unit` and `integration` markers in the same file — put integration
cases under `tests/integration/`.

## Fixture policy

- **Patient fixtures**: use the canonical `patient_factory` fixture
  (`tests/conftest.py`, added by Issue #567) for building `PatientProfile`
  instances in new tests. Use `load_patient_profile(profile_id)` for the six
  YAML profiles under `tests/fixtures/patient_profiles/` — loader still
  scoped to `tests/regression/` (unit-scope exposure pending Issue #567
  follow-up). Do NOT add a new local `_patient()`, `_stay()` or `_record()` helper (the
  layout guard above fails a new one); the existing duplicates will be migrated
  in follow-up PRs.
- **Stay and record fixtures** (Issue #4591): `stay_factory` (`tests/factories/stays.py`, `build_stay`) runs a
  forced stay (`run_forced`) and returns the `CIFPatientRecord` (a list when `count > 1`);
  `record_factory` (`tests/factories/records.py`, `build_record`) returns a minimal `CIFPatientRecord`. Name
  helpers `build_*`, not `_stay` / `_record` / `_patient` (the layout guard counts those names). **Reach a path
  by forcing it, not by choosing a seed**: a test that needs a bleed on day 3, a death or a deep vein
  thrombosis states it (`complications={"gi_bleeding": 3}`, `death_day=4`, `alive_through_day=3`, `hai={...}`)
  and the fired-counter path that proves it (`expect=["..."]`); the factory fails naming a path that did not
  fire and never scans seeds, so a later pull request that moves the random stream cannot silently take the
  path away. `death_day` and `alive_through_day` are test-only fields of `ForcedScenario` that a population run
  never sets. Keep the default seed unless the test asserts a distribution.
- **Bundle-context**: use the shared `BundleContext` builder from
  `tests/integration/_sr_helpers.py` for integration tests that need one.
- **Country/locale**: default is US (per `AGENTS.md § Country / locale
  convention`). JP-specific fixtures gate on `is_jp(country)` and require
  `CLINOSIM_JP_CLINS_PKG_DIR` env for cohort generation.
  A unit test that reads the package (skipped without the variable) is listed in the last step of
  `.github/workflows/jp-clins-lab-compliance-gate.yml`, which runs it against the pinned package; the unit job does
  not set the variable.

## Numeric tolerance

Prefer `pytest.approx(value, abs=…)` over `abs(x - y) < eps`. When multiple
tests enforce the same invariant (e.g. "distribution sums to 1"), use the
**same** tolerance across files. `1e-9` is the default absolute tolerance for
sum-to-one; do not relax without justification.

Follow-up (Issue #567 companion): `tests/_numerics.py` will expose
`assert_sums_to_one(seq, atol=1e-9)` and `assert_close(a, b, rel_tol=1e-9)` —
migrate to those once landed.

## Assertion messages

Add `assert x, "msg"` only when the failure line alone doesn't identify the
invariant. Obvious asserts (`assert result == expected`) stay bare — pytest
already prints a useful diff.

## `.test_durations` refresh

Duration file at repo root drives the shard split of PR CI
(`scripts/ci_split_by_file.py` sums it per test file). The nightly workflow
(`.github/workflows/nightly.yml`) measures it per shard in the `ci.yml` layout
and opens (or updates) a PR that refreshes it. That PR is opened with
`GITHUB_TOKEN`, so its `pull_request` runs (`ci.yml`, `dco.yml`) wait for
approval; the nightly job approves them (or, when the token may not approve,
dispatches both workflows on the branch after them) and sets auto-merge: the
refresh lands without a maintainer step when the checks pass.
A new test file without an entry weighs as the mean file until the next
nightly run, so a PR does not need to refresh the file itself.

## Related backlog

- **Layout sweep** (top-level → mirrored): Issue #567
- **`patient_factory` fixture**: added to `tests/conftest.py` (Issue #567)
- **`_patient()` helper migration** (existing 8 divergent copies → canonical fixture): Issue #567 follow-up
- **Unit-scope `load_patient_profile(profile_id)` exposure** (currently scoped to `tests/regression/`): Issue #567 follow-up
- **Numeric-tolerance helper module**: Issue #567 follow-up
- **Marker enforcement `conftest.py`** (auto-apply by path): Issue #567 follow-up

When any of the follow-ups lands, update the linked section above.
