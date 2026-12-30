# Release checklist

Every item below is required before a release tag (`vX.Y.Z`) is pushed. The tag push is irreversible: PyPI does not accept a re-upload of a version (see [Publishing to PyPI](publishing-to-pypi.md)), so a problem found after the tag costs a new patch release. Work through the sections in order on the commit that will be tagged, and record the results (numbers, run links) in the release PR or the release notes.

Bumping `__version__`, replacing the CHANGELOG heading and pushing the tag happen only after every section below is complete and the maintainer has approved the release.

## 1. Documentation matches the code

- [ ] Compile `CHANGELOG.md` `## [Unreleased]` from the `## Changelog` sections of the PRs merged since the previous tag (PRs do not edit `CHANGELOG.md`; list them with `gh pr list --state merged --search "merged:>=<previous tag date>" --limit 500 --json number,title,body`), in one PR.
- [ ] `CHANGELOG.md` `## [Unreleased]` lists every PR merged since the previous tag. Compare `git log vPREV..HEAD --oneline` with the entries; every change that alters CIF values is marked as such.
- [ ] The version class follows the versioning policy: a change that alters CIF (or CIF and its narrative) is MINOR; a FHIR-only change is PATCH.
- [ ] Module `README.md` / `SPEC.md` files of every module changed since the previous tag describe the current behavior: formulas, constants, defaults and file names quoted in them match the code.
- [ ] Every English page changed since the previous tag has its `.ja.md` counterpart updated, and the reverse (`git diff --stat vPREV..HEAD -- '*.md'`).
- [ ] Counts and defaults stated in `README.md` and `docs/` (diseases, resource types, CLI defaults) match the code.
- [ ] Every user-visible string added to a configuration file since the previous tag (for example a hold reason or a document label) has its Japanese and English text; nothing falls back to a key or to the other language.
- [ ] `python scripts/check_comments.py` passes: every YAML data file has the plain-language header and every Python module and public function a docstring, and both allow-lists (`tests/unit/repo/yaml_header_allowlist.txt`, `tests/unit/repo/python_docstring_allowlist.txt`) are empty. The command prints the conforming and non-conforming counts. A reviewer reads the headers and docstrings of the files changed since the previous tag (`git diff --name-only vPREV..HEAD -- '*.yaml' '*.py'`) for plain-language accuracy ([policy §4.1](../design-guides/documentation-and-code-quality-policy.md)).
- [ ] `mkdocs build --strict` passes locally (the `docs.yml` workflow runs the same command).

## 2. Generation speed has not regressed

- [ ] Generate the same cohort with the previous tag and with the release commit (same country, `--population`, `--seed`; one US and one JP run) and record wall-clock time and peak memory for CIF and FHIR generation.
- [ ] Record template narrative (`clinosim narrate`) throughput the same way.
- [ ] A slowdown above 20 % on either step is investigated before the release; it is either fixed or explained in the release notes.
- [ ] Resume cost: generate a three-year US cohort with `--save-state`, resume it by one month, and record both wall-clock times; the ratio is compared with the one in `docs/reference/incremental-generation.md` ("What a resume costs") and a ratio that has grown is investigated before the release.
- [ ] Add the measured numbers to the release PR so the next release has a baseline.

## 3. Quality gates are green on the release commit

- [ ] `Nightly` run manually (`workflow_dispatch`) on the release commit, all jobs green (reproducibility and the slow e2e tests).
- [ ] `US Core narrow compliance gate` and `JP compliance gate (JP-CLINS lab + JP Core)` green on the release commit.
- [ ] `US FHIR validate` and `JP FHIR validate` green (run manually if they did not run on the release commit).
- [ ] A fresh US and JP cohort from the release commit scored with `clinosim eval` ([eval](../eval.md)); no axis is lower than at the previous tag without an explanation.
- [ ] Whole-cohort data-quality review of the fresh cohorts (structural, temporal, causal, longitudinal, locale, terminology, narrative, document density) and a per-patient review of a stratified sample; every confirmed problem is filed as an issue and triaged as release blocker or not.
- [ ] Observation density of inpatient stays, by category (`Observation.category`), not as one total: the total grows with the length of stay and is mostly vital signs and nursing scores. For every `Encounter` of class `IMP`, count its Observations of each category and divide by the stay in days (at least 1); compare the median over the stays on each cohort: `vital-signs` 15 to 50, `survey` (nursing and clinical scores) 5 to 20, `laboratory` 1 to 8. Every inpatient stay has `vital-signs` and `survey` Observations. Reference counts (`-p 500 -s 42`, 2025-07-01 to 2026-06-30, 2026-12-26): US, 27 stays, medians per stay day 33.1 / 13.4 / 2.4 and per stay 94 / 45 / 9 (total 148); JP, 35 stays, medians per stay day 23.9 / 10.2 / 4.2 and per stay 269 / 90 / 47 (total 456).
- [ ] Determinism: generate the same cohort twice from the release commit with the same options; the outputs are byte-identical except the files that record the generation time (`cif/metadata.json`, the narrative manifest, `fhir_r4/_generator_metadata.json`, `fhir_r4/manifest.json`).
- [ ] Every issue fixed since the previous tag is re-checked on the fresh cohorts (the violation count it reported is now zero or explained).
- [ ] `python scripts/verify_medical_stats.py <cohort_dir> <US|JP>` on both cohorts; prevalence, LOS, mortality and event rates stay within their target bands, and every metric that moved is explained by a CHANGELOG entry. A band with few cases (sepsis, pneumonia) moves between seeds, so judge it over several seeds: `python scripts/verify_medical_stats.py --multi <US|JP> <dir_seed_42> <dir_seed_7> <dir_seed_123>` prints the minimum, median and maximum of every band and the OK / OK-HC / OUT verdict of the median.

## 4. Changes against the previous release are explained

- [ ] Compare the aggregate figures (resource counts per type, LOS, mortality, document counts) of the cohorts generated in section 2 for the previous tag and the release commit; each notable difference maps to a CHANGELOG entry.
- [ ] Generated cohorts are deleted after the figures are recorded.

## 5. The package installs and runs

- [ ] Build the wheel (`python -m build`, `twine check dist/*`), install it in a clean virtual environment and run a small `clinosim simulate` for US and JP; no missing data file or import error. Check the wheel is well under the 100 MB file limit of PyPI (the bundled upstream files are most of its size; the LOINC release zip is deliberately not bundled, only its three files and the licence).
- [ ] The four dataset presets (us-100 / us-1000 / jp-100 / jp-1000) build locally after `clinosim terminology fetch` for the country (the JP presets with the JP-CLINS packages). Releases attach no dataset files or code catalogs: users generate their own, so `release.yml` must not build or attach them.

## 6. Issues and pull requests are settled

- [ ] No open pull request that is meant for this release.
- [ ] Open `bug` and `data-quality` issues triaged; none is a release blocker, or the blocker is fixed.
- [ ] Severity gate ([issue severity](issue-severity.md)): no open Critical or High issue; every Medium issue is fixed before the release; Low findings are recorded in their area's roll-up issue and listed as known issues in the release notes.
- [ ] Every issue fixed by a merged PR is closed (a PR body without `Addresses #N` does not close its issue).

## 7. The project is ready for outside users

The release is read by people who use the data to build AI systems and by clinical experts who correct it. Check what they see:

- [ ] `SECURITY.md` (en / ja) lists the release line as supported; the private vulnerability reporting it points to is enabled on the repository.
- [ ] `CITATION.cff` carries the new version and release date; the version placeholders of `.github/ISSUE_TEMPLATE/*.yml` show the new version; the description in `.zenodo.json` and the abstract in `CITATION.cff` state the current counts (diseases, conditions).
- [ ] The dataset cards (`datasets/*/README.md`) and the data-user pages match what `clinosim dataset build` produces: file list, composition figures, narrative type and language, the JLAC10 coding of the JP presets, the terminology notice. Run `python scripts/dataset_figures.py` at the release commit (terminologies fetched) and compare its output with the cards, the datasheet, Using the data and Validation and limitations; each figure there states the commit it was counted at.
- [ ] The validation and known-limitations text links the current known issues; a claim about calibration names its source and is still true for this release.
- [ ] The release notes summarise, for data users, what changed in the data (CIF drift) and whether data from the previous release remains comparable.
- [ ] `THIRD_PARTY_TERMINOLOGIES.md` and `NOTICE` list every terminology the release adds or updates (owner, edition, counts).
- [ ] Run `clinosim terminology update --check` (or read the open `terminology-update` issues the weekly watch workflow opened, including its check-by-hand reminders). For every source with a newer edition the maintainer decides to move or to stay. To move, follow the [upstream files specification](../design-guides/upstream-files-spec.md) section 5: replace the bundled file byte for byte, update `sha256`, `edition` and `retrieval_date` in the manifest, run the display comparison and the guard tests, update `NOTICE` and `THIRD_PARTY_TERMINOLOGIES.md`. Close each watch issue with the decision (move or stay).
- [ ] Every updated source is classed for the release: displays or notices only is a PATCH, a change of CIF values is a MINOR, and the release notes list the editions that changed (old and new). A source that is not a bundled unmodified file (for example a fetch-required one) is checked against its owner's page by hand, and the edition-consistency tests (`tests/unit/codes/test_terminology_refresh_4817.py`, `test_terminology_sources_4813.py`) pass.
- [ ] The commands documented for clinical contributors (`docs/clinical/`) still run as written: the fixed-seed before/after recipe and `clinosim regenerate-goldens`.
- [ ] No internal working material in the tree: the private-path and session-label guards under `tests/unit/docs/` pass, and no AI session notes or executed plans were added outside the archival folders.
- [ ] Links that outside users follow are alive: Discussions, the roadmap labels, the docs site and the repository homepage.

## 8. Cut the release

Only after the maintainer's approval, follow [Publishing to PyPI](publishing-to-pypi.md) "Cutting a release": bump `__version__`, move the `## [Unreleased]` content under the new version heading, commit, push the tag, and watch `release.yml` until the GitHub Release and the PyPI upload are complete.

The release notes list the known issues (the open Low issues and roll-ups) and anything the presets depend on, such as the terminology editions a user must fetch.
