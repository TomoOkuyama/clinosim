# Configuration

Runtime configuration is loaded from `clinosim/config/*.yaml`. The tables below list the most-used CLI flags and environment variables. For the definitive machine-readable list, run `clinosim simulate --help`.

## Key CLI flags (`clinosim simulate`)

| Flag | Default | Meaning |
|---|---|---|
| `--country {US,JP}` | `US` | Locale — controls names / addresses / insurance / code systems |
| `--population N` | catchment default from hospital config | Population size (persons) |
| `--seed N` | `42` | Deterministic seed: the same seed and options give the same data |
| `--start YYYY-MM-DD` / `--end YYYY-MM-DD` | past 1 year ending yesterday | Simulation window |
| `--output PATH` | `./output` | Output directory |
| `--format {cif,fhir-r4,csv}` | `cif` | One or more output formats (`fhir` is an alias of `fhir-r4`); each lands in its own subdirectory (`cif/`, `fhir_r4/`, `csv/`) |
| `--hospital-config PATH` | `clinosim/config/hospital_operations.yaml` | Hospital-shape override YAML |
| `--jp-insurance` / `--no-jp-insurance` | on | (JP only) Emit insurance enrollment / 被保険者番号 as FHIR Coverage |
| `--allow-legacy` | off | (JP only, test-harness escape hatch, not for generating data) Continue without the JP-CLINS package, emitting legacy 5-digit JLAC10 codes that are not JP-CLINS compliant (otherwise a JP run without the package exits with an error) |
| `--save-state HOME` | unset | Save the engine state of the run in the dataset home `HOME` so that it can be continued ([Incremental generation](../reference/incremental-generation.md)) |
| `--resume HOME` | unset | Continue the run saved in `HOME` to `--end` and write only what changed |
| `--full-recompute` | off | With `--resume`: recompute every patient (a check; same result) |
| `--cache-dir PATH` | unset | Deprecated: use `--save-state` and `--resume` ([Incremental generation](../reference/incremental-generation.md)) |
| `--log-file PATH` | `<output>/simulator.log` | Structured JSONL simulator log |
| `--decision-log [RULE_PREFIXES]` | off | Write the per-patient decision log to `<output>/decisions.log` (large; changes no generated record). Optionally a comma-separated list of rule prefixes keeps a targeted run small |

## Key environment variables

| Variable | Default | Meaning |
|---|---|---|
| `CLINOSIM_TERMINOLOGY_DIR` | the platform user cache | Folder where `clinosim terminology fetch` stores packages and where runs look for them. See [Terminologies: obtaining and updating](terminologies.md) |
| `CLINOSIM_JP_CLINS_PKG_DIR` | unset | A folder holding the JP-CLINS and jpfhir-terminology package files, looked at before the cache. Only needed for an offline copy; normally `clinosim terminology fetch --country jp` is enough ([Terminologies](terminologies.md)) |
| `CLINOSIM_LOG_LEVEL` | `INFO` | Python logging level for the simulator (`DEBUG` / `INFO` / `WARNING` / `ERROR`) |
| `CLINOSIM_LANG` | the country's language | Language of the messages printed when a terminology package is missing (`en` or `ja`) |
| `CLINOSIM_ACCEPT_LICENSE` | unset | Comma-separated source ids whose owner's licence you hold (for scripts and CI); the non-interactive form of `clinosim terminology fetch --accept-license`. Only the optional SNOMED CT content needs it |
| `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG` | unset | Test-harness escape hatch, not for users: when set to `1`, equivalent to passing `--allow-legacy` (a JP run proceeds without the JP-CLINS package, emitting legacy 5-digit JLAC10 codes) |
| `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | AWS default chain | Only needed for AWS Bedrock narrative provider (`--provider bedrock`) |

## Named-preset datasets

Reproducible releases via preset config bundles:

```bash
clinosim dataset list                           # show available presets
clinosim dataset build jp-100 --output ./jp-100-out
```

## Hospital-config override

The default hospital shape (bed count, ward mix, staff roster) is loaded from `clinosim/config/hospital_operations.yaml`. `hospital_small.yaml` (10 beds) and `hospital_large.yaml` (200 beds) ship alongside it. To use a custom shape, pass `--hospital-config path/to/your.yaml`. See [`clinosim/config/README.md`](https://github.com/TomoOkuyama/clinosim/blob/master/clinosim/config/README.md) for the schema.
