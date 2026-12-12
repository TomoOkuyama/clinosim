# scripts/

Maintainer utilities and CI helpers (Issue #568). This README explicitly
distinguishes "safe for anyone to run" from "assumes maintainer AWS /
EC2 / Bedrock access". If in doubt, treat a script as maintainer-only.

## CI-called

These are invoked by GitHub Actions workflows. Do not delete or rename
without also updating the workflow.

| Script | Called from | Purpose |
| --- | --- | --- |
| [`ci_split_by_file.py`](ci_split_by_file.py) | `.github/workflows/ci.yml`, `.github/workflows/nightly.yml` | Print the test files of one CI shard: test files bin-packed by whole file on the per-file sums of `.test_durations`, so a file's module-scoped fixtures are built in one shard only |
| [`reproduce.sh`](reproduce.sh) | `.github/workflows/nightly.yml` | Regenerate a canonical cohort and diff against the reference — determinism regression gate |
| [`validate_jp.sh`](validate_jp.sh) | `.github/workflows/jp-validate.yml` | Run the HL7 FHIR Validator on JP profile samples; the jar and the JP packages come from `clinosim terminology fetch --country jp --with-validation` and `clinosim terminology validator` (pins in `clinosim/codes/sources.yaml`) |
| [`validate_us.sh`](validate_us.sh) | `.github/workflows/us-validate.yml` | The same for US Core 9.0.0 samples (`--country us`) |

## User-facing

These are safe for a package user to run against a locally-generated
cohort. They require nothing beyond `pip install -e .[dev]`.

| Script | Purpose |
| --- | --- |
| [`full_run_us.sh`](full_run_us.sh) | End-to-end run generating a US cohort with default settings — the "does clinosim work on my box" smoke test |
| [`full_run_ja.sh`](full_run_ja.sh) | Same, JP locale. Needs the JP-CLINS packages: run `clinosim terminology fetch --country jp` once |
| [`verify_bundle.py`](verify_bundle.py) | Cohort-scale invariant verify (locale integrity / narrative language / temporal invariants / obstetric biology / referential integrity). 2026-09-03 formalization of the ad-hoc p=10000 verify. Usage: `python scripts/verify_bundle.py <out_dir> {US\|JP}` |
| [`verify_medical_stats.py`](verify_medical_stats.py) | Companion epidemiological verify — chronic prevalence, acute incidence, mortality, encounter mix vs. real-world benchmark bands. Usage: `python scripts/verify_medical_stats.py <out_dir> {US\|JP}` |

## Maintainer-only (require AWS / EC2 / Bedrock access)

These scripts assume a maintainer environment (AWS credentials, EC2
SSH access, provisioned Bedrock quota). They are checked in for
reproducibility of maintainer-side workflows; a user running them will
hit a permission error.

| Script | Purpose | Assumption |
| --- | --- | --- |
| [`full_run_bedrock.sh`](full_run_bedrock.sh) | Full cohort + Bedrock LLM narrative pass | AWS Bedrock quota + `AWS_PROFILE` set |
| [`generate_with_bedrock.sh`](generate_with_bedrock.sh) | Same as above, thin wrapper | Same |
| [`test_bedrock_connection.py`](test_bedrock_connection.py) | Bedrock connectivity smoke test | AWS Bedrock quota |
| [`validate_bedrock_single.sh`](validate_bedrock_single.sh) | Single-patient Bedrock-narrative validate | AWS Bedrock quota |
| [`validate_5types_bedrock.py`](validate_5types_bedrock.py) | 5-doc-type Bedrock validation matrix | AWS Bedrock quota |
| [`run_ab_test_narrative.py`](run_ab_test_narrative.py) / [`.sh`](run_ab_test_narrative.sh) | Template-vs-LLM A/B run + comparison | AWS Bedrock quota |
| [`prepare_ab_test_prompts.py`](prepare_ab_test_prompts.py) | Prompt-corpus generator for A/B test | Local only, but pairs with the above |
| [`validate_ja_narratives.sh`](validate_ja_narratives.sh) / [`validate_ja_compact.sh`](validate_ja_compact.sh) / [`validate_ja_compact2.sh`](validate_ja_compact2.sh) | JP narrative validators (compare vs golden output) | Local only, but reference paths bake in maintainer directory layout |

## Data-refresh helpers

Called manually when the upstream authoritative source changes. Not on
any regular schedule.

| Script | Purpose |
| --- | --- |
| [`refresh_authoritative_tx.py`](refresh_authoritative_tx.py) | Rebuild the SNOMED CT and LOINC display snapshots from tx.fhir.org at the edition the manifest names (`clinosim terminology refresh snomed-ct` / `loinc`; `--dry-run`, `--limit N`) |
| [`refresh_authoritative_yj.py`](refresh_authoritative_yj.py) | Refresh YJ-code (drug) canonical map |
| [`refresh_authoritative_yj_used.py`](refresh_authoritative_yj_used.py) | Check every `yj.yaml` code against a downloaded MEDIS 医薬品HOTコードマスター and write `clinosim/codes/authoritative/yj_medis_hot_used.json` (the codes clinosim uses, with the master edition and fetch date) for the YJ gate of Issue #1220. Only the codes are taken from the master; the complete code system is not shipped (Issue #4026). |
| [`convert_ja_narrative_style.py`](convert_ja_narrative_style.py) | One-off stylistic conversion pass (JP narrative corpus) |
| [`audit_disease_narrative_en.py`](audit_disease_narrative_en.py) | English narrative audit (per-disease coverage) |
| [`audit_realworld_stats_jp.py`](audit_realworld_stats_jp.py) | JP cohort vs real-world statistics (MHLW 患者調査 / 接種率 / 慢性疾患) audit. Compares per-season for immunization + MHLW 患者調査 for age distribution — NOT general Census. See `modules/immunization/README.md` + `modules/population/README.md` for benchmark rationale. |
| [`diagnose_triage_severity.py`](diagnose_triage_severity.py) | Triage-severity distribution diagnostic |
| [`extract_5type_samples.sh`](extract_5type_samples.sh) | Extract 5 document-type sample bundles from a cohort |

## Retired / one-shot migrations

The following scripts were one-shot data-migration tools for closed
issues. They will be moved to `docs/history/scripts-archive/` in a
follow-up PR.

- [`patch_cif_procedures.py`](patch_cif_procedures.py) — one-shot CIF
  patcher for a closed procedure-field migration.

## When adding a script

Place under the appropriate section by asking: "can a user without
AWS credentials run this end-to-end?" — if yes, user-facing; if no,
maintainer-only. Update this README in the same PR.

## Why not promote these to `clinosim.cli.<cmd>` subcommands?

The repo ships a user-facing `clinosim` CLI (`clinosim.simulator.
cli_*`) for the primary workflows: `clinosim generate`,
`clinosim narrate`, `clinosim regenerate-goldens`, etc. Scripts
under `scripts/` deliberately stay out of that namespace because:

- **Different audience.** The `clinosim` CLI is the user-facing
  package API. Scripts under this directory are mostly
  maintainer-side (AWS Bedrock access, authoritative-dump
  parsing, one-shot migrations) and should not clutter the
  user-facing help.
- **Different lifecycle.** CLI commands are a semver surface —
  removing or renaming one is a breaking change. Scripts here
  can be refactored, archived (see "Retired / one-shot
  migrations"), or renamed freely without a release note.
- **Different quality bar.** Scripts here may hard-code
  maintainer directory layouts, assume a specific AWS profile,
  or exit without proper argparse — all acceptable here, none
  acceptable in `clinosim.cli`.

If a developer utility stabilises and grows a legitimate user
audience (e.g. a cohort verifier a package user would run), it
can graduate into the CLI as a subcommand; `verify_bundle.py`
and `verify_medical_stats.py` are the current best candidates
and the shortest-path promotion. Any such promotion is a
deliberate maintainer judgement, not a batch sweep — see
META #1633 P8 for the deferred-batch-sweep rationale.
