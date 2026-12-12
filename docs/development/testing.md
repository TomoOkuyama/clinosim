<!-- Extracted from `README.md` (Issue #568 PR A2). Update the pointer in README when this file's heading changes. -->

# Testing

```bash
source .venv/bin/activate

# Select by directory, not by marker: markers are incomplete
# (`-m unit` skips a fifth of tests/unit), the directories are what CI runs.
pytest tests/unit -n 4                      # about 17,000 tests; about 32 min summed serial, so use xdist
pytest tests/integration -n 4               # cross-module (includes the reproduce.sh gate); about 2.7 h summed serial
pytest tests/e2e                            # E2E + golden tests (CI runs test_alpha_golden.py and test_identity_jp.py)
pytest tests/regression -m regression       # narrative goldens (see below)
pytest tests/invariants                     # record invariants (see below)

# Coverage
pytest tests/unit -n 4 --cov=clinosim
```

The summed times come from `.test_durations`, which CI measures nightly on its runner; wall-clock time is that divided by the number of workers and shards.

### CI sharding

CI does not run `tests/unit` and `tests/integration` in one piece. `scripts/ci_split_by_file.py` cuts each directory into shards (2 for unit, 4 for integration) by whole test file: a file's weight is the sum of its tests in `.test_durations`, and files are packed longest first onto the least-loaded shard. A file's setup therefore runs in one shard only. Unit shards run with `-n 4 --dist=worksteal`, integration shards with `-n 4 --dist=loadfile`.

Reproduce one shard locally (here unit shard 1 of 2; use `--splits 4` and `tests/integration` for an integration shard):

```bash
pytest $(python scripts/ci_split_by_file.py --splits 2 --group 1 tests/unit) -n 4 --dist=worksteal
```

`--durations PATH` points at another durations file (the default is `.test_durations` in the repository root). A nightly job regenerates `.test_durations` from a CI run and opens a pull request when it changed; do not edit the file by hand. A new test file missing from it is still run; it weighs as the mean file.

### Reproducibility

clinosim guarantees **byte-identical output** for a given
`(seed, config, country, start, end, population)` tuple within a MINOR
release line — wall-clock / git-dependent metadata (`fhir_r4/manifest.json`,
`fhir_r4/_generator_metadata.json`, `cif/metadata.json`, narrative-pass
`manifest.json`) is expected to differ, everything else must match.

Verify at any time:

```bash
bash scripts/reproduce.sh
```

The script runs `clinosim simulate --format fhir` twice per locale
(US + JP by default; JP is passed `--allow-legacy`, which only matters when
no JP-CLINS package is found; the nightly workflow fetches the package
and sets `CLINOSIM_JP_CLINS_PKG_DIR`, so JP runs on the released code path) to two isolated temp directories, sha256s every
NDJSON + CIF JSON, and diffs the hash lists. Exit 0 = byte-identical,
exit 1 = determinism regression with the offending file(s) listed in
the diff. Environment variables `CLINOSIM_REPRO_COUNTRIES`,
`CLINOSIM_REPRO_POPULATION`, `CLINOSIM_REPRO_SEED`,
`CLINOSIM_REPRO_START`, `CLINOSIM_REPRO_END` override the defaults.

CI runs it on every push and PR through
`tests/integration/test_full_reproducibility.py` (integration job), and
the `reproducibility` job in `nightly.yml` runs it daily, so a
regression trips the merge gate before code lands.

### Narrative goldens (`tests/regression`)

The canonical patient profiles under `tests/fixtures/patient_profiles/` have
narrative goldens that CI compares on every pull request (AD-66, Issue #3982).
A golden is one file per document,
`<profile>/<variant>/<document_id>.json`, where `<variant>` is `template` or
`llm-<tag>` (today `llm-mock`).

```bash
export CLINOSIM_JP_CLINS_PKG_DIR=<package>            # needed by the JP profiles
pytest -m regression tests/regression -q              # compare
clinosim regenerate-goldens --all                     # rewrite the template goldens
clinosim regenerate-goldens --all --provider mock     # rewrite the llm-mock goldens
clinosim regenerate-goldens --profile <p> --provider mock   # one profile, one variant
```

A regeneration is deterministic (files named by document id, sorted keys, a
trailing newline), rewrites only the directory of the profile and variant it
runs for, deletes the files of documents it no longer produces, and is a
no-op (`git status` clean) when nothing changed. The comparison fails on a
missing, an extra or a changed document and names the file. A pull request
therefore changes only the files of the documents it moves; two pull requests
conflict only on the same document. Resolve such a conflict by taking the base
branch's files, rebasing, and regenerating that profile and variant; never merge
the JSON by hand.

### Record invariants (`tests/invariants`)

The record invariants (timed items against encounter windows, the snapshot and death; duplicate draws; duplicate running ingredients) run over the forced-scenario corpus and a US and a JP cohort (population 200, seed 42) against the shrink-only baseline `tests/invariants/baseline.json`. A total above the baseline fails; a fall passes. The baseline stores only non-zero totals; a rule it does not name reads as 0, and each rule is a module of `tests/invariants/rules/` found by the registry, so adding a rule edits no shared file (see `tests/README.md`).

```bash
pytest tests/invariants -q --tb=short       # about 3 minutes
python -m tests.invariants --examples 3     # counts with examples when a total rose
```

CI runs `pytest tests/invariants` on every pull request and push in the `invariants` job of `ci.yml`, in parallel with the unit and integration shards (about 3 minutes of one runner). The job is in the `needs` list of the `CI result` job, so a pull request that raises a total does not merge. The `invariants` job of `nightly.yml` runs the same command daily and is kept, so a run on the merged tree stays comparable.

### Why did my rule not fire? (`clinosim simulate --decision-log`)

The fired counters say how often a path ran in a whole run; the structured log says what the run is doing. Neither says why one rule did not act for one patient. The per-patient decision log does (Issue #4594): a rule that has reached its verdict records it, with the patient, the encounter, the hospital day, whether it fired and why. It is off by default and changes nothing that is generated: it draws no random number, no simulation code reads it, and the file is named `decisions.log` so that `run_corpus.py compare` and the hash of `scripts/reproduce.sh` (every `*.json` and `*.ndjson`) leave it out.

```bash
clinosim simulate -p 200 -s 42 --country US -o out --decision-log                       # every rule
clinosim simulate -p 200 -s 42 --country US -o out --decision-log discharge.criterion   # a targeted run
python -m tests.refactor_corpus.run_corpus corpus --country US --out out --counters c.json --decision-log  # one decisions.log per scenario
```

One JSON object per line: `rule`, `patient_id`, `encounter_id`, `day`, `fired`, `reason`, and the fields of the rule. A rule is named in the namespace of the fired counters (`complication.hold.hold_anticoagulation` pairs with the counter `complication.stop_markers.hold_anticoagulation`). The first set of rules: `drug_safety.gate` (the drug-safety verdict of an order), `complication.hold.<stop action>` (the stop markers of a complication), `discharge.criterion.<name>` (the first discharge criterion that blocks an early release or keeps the patient at the stay ceiling) and `discharge.hold.aki` / `discharge.hold.protocol` / `discharge.hold.renal` (discharge prescription holds). To add a rule, call `clinosim.decision_log.decision(...)` where the verdict is already computed, passing values already in hand.

Worked example, the scenario `bleed_stops_warfarin` (a GI bleed on day 3 holds the anticoagulants): did the bleed hold anything, and why did a heparin order pass the drug-safety gate?

```bash
jq -c 'select(.rule | startswith("complication.hold"))' out/bleed_stops_warfarin/decisions.log
jq -c 'select(.rule == "drug_safety.gate" and .fired == false) | {candidate, encounter_id}' out/bleed_stops_warfarin/decisions.log
```

A `fired: false` line with a `reason` is the answer to "why not": for `complication.hold.<action>` it is `no_running_order_of_the_action_classes`.

### Refactoring proof (`scripts/refactor-diff.sh`)

A refactoring must not change any output, and it is proven only on a run in
which the moved code executed: a cohort of a few hundred patients can be
byte-identical without ever reaching a path that fires once per thousand
stays. Three pieces work together (Issue #3976):

- **Forced-scenario corpus** — `tests/refactor_corpus/scenarios/`: one file per
  scenario (`<NNN>_<id>.yaml`; `NNN` orders the output, the keys every scenario
  shares are in `_defaults.yaml`), so a pull request that adds a scenario adds
  a file and edits nothing else; a duplicate id, a file name that does not end
  in its id, or an unknown key fails the loader, naming the file. One
  forced stay per path a refactoring may move (each complication action kind,
  the vasopressor start, the DKA transition, the hyperkalemia / AKI /
  renal-replacement / lactate responses, each discharge criterion, a
  hospital-acquired infection, the delivery modes, an ED admission), US and
  JP. It is built on `run_forced`; a complication is forced on a stated day
  with the test-only `ForcedScenario.force_complications`, which only
  `run_forced` reads. The test-only `force_death_day` ends the stay in death on a
  stated hospital day and `force_alive_through_day` keeps the stay in hospital and
  alive through one (Issue #4591); both are read by `run_forced` alone.
  `tests/refactor_corpus/run_corpus.py` generates it (CIF,
  template narratives, FHIR R4, one directory per scenario).
  A scenario of `kind: stay_followup` (Issue #4351) follows one forced stay past
  its discharge with the forward loop's own steps: the person's profile from the
  patient cache, the stay, the write-back to the person
  (`helpers._deactivate_to_layer1`), the post-discharge visit
  `post_discharge_days` later, then a chronic follow-up visit of
  `followup_condition` every `followup_every_days` days up to `until`, each visit
  taking its year's profile from the same cache. It reaches the paths of a held
  home medication (recorded, kept off the next year's profile, restarted at a
  visit) that a stay alone never runs. It adds about 20 seconds of corpus time
  per country.
- **Fired counters** — `clinosim/fired_counters.py`: one `count("<path>")`
  call where each such path acts. The counters draw no random number, are not
  written into CIF or FHIR, and are reset at the start of every run; the
  runner writes them to a JSON sidecar outside the output tree. Each scenario
  lists the paths it must fire (`expect`), and `run_corpus.py check` fails
  when one did not. A path silenced by an open bug is marked in the scenario,
  `expect: {xfail: {<path>: "#<issue>"}}` (the path stays in `all` or the
  country list): `check` prints it as `KNOWN DEFECT`, does not fail on it, and
  fails once it fires so the mark is removed with the fix. The check also runs
  on every pull request: `tests/invariants/test_cohort_invariants.py` checks the
  counters of the corpus the `invariants` job already generates (Issue #4588),
  so a behaviour change that silences an expected path fails there, not only on
  the `refactoring` label.
- **The comparison** — `scripts/refactor-diff.sh <base> <head>` checks out
  both commits in detached worktrees, generates the corpus and a US and a JP
  cohort (seed 42, population 200 by default and at most 300,
  2025-07-01..2026-06-30, CIF and FHIR) on each, compares every file (logs,
  `_generator_metadata.json` and the wall-clock keys of the metadata files
  excepted), prints the differences and the fired counters of both commits,
  and exits non-zero on any difference or on an expected path that did not
  fire on `<head>`.

```bash
scripts/refactor-diff.sh origin/master HEAD   # about 3 minutes on a laptop
```

The corpus definition and runner of `<head>` are run against both commits, so
both generate the same scenarios; `<base>` must contain the corpus (a base
without fired counters shows `-` in its counter columns). The CI workflow
`refactor-diff.yml` runs the script for every pull request labelled
`refactoring`, against the merge base. A refactoring PR names the paths it
moves and quotes their counts ("path X fired N times in the corpus, M in the
US cohort, K in the JP cohort, identical on both commits"); a path that fires
0 times is not proven, so add a scenario that fires it first.

---
