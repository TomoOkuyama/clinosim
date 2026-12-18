# scripts/

Maintainer utilities and CI helpers. This README explicitly
distinguishes "safe for anyone to run" from "assumes maintainer AWS /
EC2 / Bedrock access". If in doubt, treat a script as maintainer-only.

## CI-called

These are invoked by GitHub Actions workflows (or by the docs build). Do not delete or rename without also updating the workflow.

| Script | Called from | Purpose |
| --- | --- | --- |
| [`ci_split_by_file.py`](ci_split_by_file.py) | `.github/workflows/ci.yml`, `.github/workflows/nightly.yml` | Print the test files of one CI shard: test files bin-packed by whole file on the per-file sums of `.test_durations`, so a file's module-scoped fixtures are built in one shard only |
| [`reproduce.sh`](reproduce.sh) | `.github/workflows/nightly.yml` | Run the same cohort twice per country (US and JP, population 50, seed 42 by default; `CLINOSIM_REPRO_*` variables override) and compare the sha256 of every NDJSON and CIF JSON file, `manifest.json` excepted: the determinism regression gate |
| [`refactor-diff.sh`](refactor-diff.sh) | `.github/workflows/refactor-diff.yml` | Prove that a refactoring changes no output: build the forced-scenario corpus (`tests/refactor_corpus/`) and a US and a JP cohort at two commits and compare every output file |
| [`validate_jp.sh`](validate_jp.sh) | `.github/workflows/jp-validate.yml` | Run the HL7 FHIR Validator on JP profile samples; the jar and the JP packages come from `clinosim terminology fetch --country jp --with-validation` and `clinosim terminology validator` (pins in `clinosim/codes/sources.yaml`) |
| [`validate_us.sh`](validate_us.sh) | `.github/workflows/us-validate.yml` | The same for US Core 9.0.0 samples (`--country us`) |
| [`fhir_document_bundle.py`](fhir_document_bundle.py) | `validate_jp.sh` | Wrap a sampled document Composition and the resources it references in a `type: document` Bundle, so the validator can resolve the profiles of its entry slices |
| [`terminology_update_watch.py`](terminology_update_watch.py) | `.github/workflows/terminology-update-watch.yml` | Open or update the issues of the scheduled terminology update watch from the result of `clinosim terminology update --check --json` (needs the `gh` CLI) |
| [`mkdocs_repo_links.py`](mkdocs_repo_links.py) | `mkdocs.yml` (a hook of the docs build) | Rewrite links from the docs site to repository files outside the site into GitHub URLs, so `mkdocs build --strict` accepts them |

## User-facing

These are safe for a package user to run against a locally-generated cohort. They require nothing beyond `pip install -e .[dev]`.

| Script | Purpose |
| --- | --- |
| [`verify_bundle.py`](verify_bundle.py) | Cohort-scale invariant check: file-tree completeness, locale and language consistency, machine-key leaks, temporal invariants, obstetric biology, referential integrity. Usage: `python scripts/verify_bundle.py <out_dir> {US\|JP}` (`<out_dir>` holds `cif/` and `fhir_r4/`) |
| [`verify_medical_stats.py`](verify_medical_stats.py) | Companion epidemiological check: chronic prevalence, acute incidence, mortality, encounter mix against real-world benchmark bands. Assumes a 2-year window (`SIM_YEARS` in the script). Usage: `python scripts/verify_medical_stats.py <out_dir> {US\|JP}` |
| [`engine-fingerprint.sh`](engine-fingerprint.sh) | Write a sha256 listing (with a `TOTAL` line) of a fixed US + JP population-500 cohort to `$OUT_ROOT/<label>/FINGERPRINT.txt`; run it on two commits and diff the listings to prove a change moved no output. See the byte-diff procedure in [`docs/CONTRIBUTING-modules.md`](../docs/CONTRIBUTING-modules.md) |

## Repository checks (contributors)

| Script | Purpose |
| --- | --- |
| [`check_comments.py`](check_comments.py) | The comment standard in one command: the YAML header check and the Python docstring check (`--ratchet` while the allow-lists still hold items, `--measure` for counts by package). The guard is `tests/unit/repo/test_comment_standard.py` |
| [`check_yaml_headers.py`](check_yaml_headers.py) | The YAML half of the above: the seven labelled header lines on every YAML data file |
| [`check_yaml_comment_only.py`](check_yaml_comment_only.py) | Prove that a YAML edit changed only comments: the parsed data equals the data at a git ref (default `origin/master`) |
| [`consolidate_spec_rows.py`](consolidate_spec_rows.py) | Merge the fragment files in `docs/design-guides/pending-rows/` into the specification tables they name (`--check` prints what it would do) |
| [`wait-pr-ci.sh`](wait-pr-ci.sh) | Wait until every required check of a pull request has finished and exit 0 only when none failed: `scripts/wait-pr-ci.sh <pr-number>` (see `AGENTS.md`) |

## Maintainer-only (require AWS / EC2 / Bedrock access)

These scripts assume a maintainer environment (AWS credentials, EC2 SSH access, provisioned Bedrock quota). They are checked in for reproducibility of maintainer-side workflows; a user running them will hit a permission error.

| Script | Purpose | Assumption |
| --- | --- | --- |
| [`full_run_us.sh`](full_run_us.sh) | End-to-end US run: CIF, English narrative through Bedrock (resumable), FHIR, compress | AWS Bedrock quota, EC2 |
| [`full_run_ja.sh`](full_run_ja.sh) | The same for JP; also needs the JP-CLINS packages (`clinosim terminology fetch --country jp`) | AWS Bedrock quota, EC2 |
| [`full_run_bedrock.sh`](full_run_bedrock.sh) | Full cohort + Bedrock LLM narrative pass | AWS Bedrock quota + `AWS_PROFILE` set |
| [`generate_with_bedrock.sh`](generate_with_bedrock.sh) | Same as above, thin wrapper | Same |
| [`test_bedrock_connection.py`](test_bedrock_connection.py) | Bedrock connectivity smoke test | AWS Bedrock quota |
| [`validate_bedrock_single.sh`](validate_bedrock_single.sh) | Single-patient Bedrock-narrative validate | AWS Bedrock quota |
| [`validate_5types_bedrock.py`](validate_5types_bedrock.py) | 5-doc-type Bedrock validation matrix | AWS Bedrock quota |
| [`run_ab_test_narrative.py`](run_ab_test_narrative.py) / [`.sh`](run_ab_test_narrative.sh) | Template-vs-LLM A/B run + comparison | AWS Bedrock quota |
| [`prepare_ab_test_prompts.py`](prepare_ab_test_prompts.py) | Prompt-corpus generator for A/B test | Local only, but pairs with the above |
| [`validate_ja_narratives.sh`](validate_ja_narratives.sh) / [`validate_ja_compact.sh`](validate_ja_compact.sh) / [`validate_ja_compact2.sh`](validate_ja_compact2.sh) | JP narrative validators (compare vs golden output) | Local only, but reference paths bake in maintainer directory layout |

## Data builders and refresh helpers

Called manually when the upstream authoritative source changes, or when a table has to be measured again. Not on any regular schedule.

| Script | Purpose |
| --- | --- |
| [`build_jp_names_from_wikidata.py`](build_jp_names_from_wikidata.py) | Build `clinosim/locale/jp/names.yaml` (surnames, given names, readings, weights) from Wikidata (CC0 1.0) |
| [`refresh_rxnorm_scd.py`](refresh_rxnorm_scd.py) | Build the RxNorm SCD table (`clinosim/codes/data/rxnorm_scd.yaml`) from RxNav (`--dry-run` available) |
| [`refresh_yj_strengths.py`](refresh_yj_strengths.py) | Build the JP YJ strength table (`clinosim/codes/data/yj_strengths.yaml`) from the MEDIS HOT master |
| [`refresh_authoritative_yj_used.py`](refresh_authoritative_yj_used.py) | Check every `yj.yaml` code against a downloaded MEDIS 医薬品HOTコードマスター and write `clinosim/codes/authoritative/yj_medis_hot_used.json` (the codes clinosim uses, with the master edition and fetch date). Only the codes are taken from the master; the complete code system is not shipped |
| [`measure_risk_factor_expectation.py`](measure_risk_factor_expectation.py) | Measure the three stay-risk reference tables of `clinosim/modules/clinical_course/reference_data/` on a population run (`run`, then `merge ... --write`) |
| [`dataset_figures.py`](dataset_figures.py) | Build each dataset preset and print every figure quoted by the dataset cards and the datasheet, to be pasted at the release tag |
| [`convert_ja_narrative_style.py`](convert_ja_narrative_style.py) | One-off stylistic conversion pass (JP narrative corpus) |
| [`audit_disease_narrative_en.py`](audit_disease_narrative_en.py) | Check that every language-suffixed narrative field (`<key>_en` / `<key>_ja`) of the disease YAMLs has both variants |
| [`audit_realworld_stats_jp.py`](audit_realworld_stats_jp.py) | JP cohort vs real-world statistics (MHLW 患者調査 / 接種率 / 慢性疾患) audit. Compares per-season for immunization + MHLW 患者調査 for age distribution, not the general Census. See `clinosim/modules/immunization/README.md` and `clinosim/modules/population/README.md` for the benchmark rationale. |
| [`diagnose_triage_severity.py`](diagnose_triage_severity.py) | Triage-severity distribution diagnostic |
| [`extract_5type_samples.sh`](extract_5type_samples.sh) | Extract 5 document-type sample bundles from a cohort |

## Retired / one-shot migrations

[`patch_cif_procedures.py`](patch_cif_procedures.py) is a one-shot CIF patcher for a closed procedure-field migration. It is kept for reference and is not run.

## When adding a script

Place under the appropriate section by asking: "can a user without AWS credentials run this end-to-end?" If yes, user-facing; if no, maintainer-only. Update this README in the same PR.

## Why not promote these to `clinosim` subcommands?

The user-facing `clinosim` CLI (`clinosim/simulator/cli*.py`) carries the primary workflows: `clinosim simulate`, `clinosim narrate`, `clinosim regenerate-goldens` and the others in `clinosim --help`. Scripts under `scripts/` deliberately stay out of that namespace because:

- **Different audience.** The `clinosim` CLI is the user-facing package interface. Scripts under this directory are mostly maintainer-side (AWS Bedrock access, authoritative-dump parsing, one-shot migrations) and should not clutter the user-facing help.
- **Different lifecycle.** CLI commands are a semver surface: removing or renaming one is a breaking change. Scripts here can be refactored, archived or renamed freely without a release note.
- **Different quality bar.** Scripts here may hard-code maintainer directory layouts, assume a specific AWS profile, or exit without proper argparse; none of that is acceptable in the CLI.

If a developer utility stabilises and grows a legitimate user audience (for example a cohort verifier a package user would run), it can graduate into the CLI as a subcommand; `verify_bundle.py` and `verify_medical_stats.py` are the current best candidates. Any such promotion is a deliberate maintainer judgement, not a batch sweep.

Japanese: [`README.ja.md`](README.ja.md).
