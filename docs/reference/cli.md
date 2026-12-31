# CLI Reference

`clinosim` is organized as three independent stages plus a set of
debug / audit / dataset / eval / benchmark subcommands. Stage 1
(`simulate`) generates the structural CIF; Stages 2 (`narrate`) and
3 (`export-fhir`) run on the CIF and can be composed with Stage 1 or
run separately for reproducibility, remote LLM execution, or
iterative narrative experiments. `clinosim generate` remains as a
deprecated alias for `simulate`.

```
┌────────────────┐  ┌────────────────┐  ┌──────────────────┐
│ simulate       │→ │ narrate        │→ │ export-fhir      │
│ (Stage 1)      │  │ (Stage 2)      │  │ (Stage 3)        │
│ structured CIF │  │ narrative CIF  │  │ FHIR R4 NDJSON   │
└────────────────┘  └────────────────┘  └──────────────────┘
```

The full authoritative source is the per-subcommand
`clinosim/simulator/cli_<command>.py` modules
([`clinosim/simulator/`](https://github.com/TomoOkuyama/clinosim/tree/master/clinosim/simulator); `cli.py` only
registers and dispatches them) plus `clinosim/{audit,eval,benchmarks}/cli.py`
and `clinosim/dataset/__init__.py`; run `clinosim <subcommand> --help` for the up-to-date option list.

Every `--seed` option takes an integer in `[0, 4294967295]`; a value outside that range is a usage error.

## `clinosim simulate` — Stage 1 (structural simulation)

Population-driven simulation. Produces the structural CIF; the
template Stage 2 narrative pass runs automatically at the end so a
plain `clinosim simulate --format fhir-r4` produces an emit-ready
FHIR bundle. `clinosim generate` accepts the same options.

| Option | Default | Description |
|---|---|---|
| `-o, --output DIR` | `./output` (with `--save-state` or `--resume`: `HOME/deltas/<end date>`) | Output directory |
| `-p, --population N` | hospital config's `recommended_population` | Catchment population |
| `--country CODE` | `US` (with `--resume`: the saved one) | `US` or `JP` |
| `--start YYYY-MM-DD` | `--end` minus 1 year | Simulation start date |
| `--end YYYY-MM-DD` | yesterday | Simulation end date = snapshot date |
| `--hospital-config PATH` | `clinosim/config/hospital_operations.yaml` (50-bed) | Hospital config YAML |
| `--format ...` | `cif` (with `--resume`: the saved ones) | One or more of `cif`, `csv`, `fhir-r4` (alias: `fhir`). Add more by registering an `OutputAdapter` in the output adapter registry. |
| `-s, --seed N` | `42` (with `--resume`: the saved one) | Random seed |
| `--jp-insurance / --no-jp-insurance` | on (JP only) | Include Japanese insurance enrollment / 被保険者番号 (emitted as FHIR `Coverage`). Ignored for non-JP. |
| `--cache-dir DIR` | (unset) | **Deprecated**, will be removed in a future release: use `--save-state` and `--resume` ([Incremental generation](incremental-generation.md)). Reuses the finished stays of a previous output directory instead of simulating them again. The result can differ from one run over the whole period for a patient whose earlier stay is reused (conditions and medications that stay added are not carried forward). |
| `--save-state HOME` | (unset) | Save the engine state of the run into the dataset home `HOME` (`HOME/state/`, replaced only after every output is written; without `-o`, the outputs go to `HOME/deltas/<end date>/`). Cannot be combined with `--cache-dir` or `--resume`. See [Incremental generation](incremental-generation.md). |
| `--full-recompute` | off | With `--resume`: recompute every patient instead of only the affected ones; the delta and the state are the same, and patients the affected set missed are reported. See [Incremental generation](incremental-generation.md#which-patients-a-resume-recomputes). |
| `--resume HOME` | (unset) | Continue the run saved in the dataset home `HOME` from the day after its saved end to `--end` (default: yesterday). Options not given (`--seed`, `--country`, `-p`, `--format`, `--jp-insurance`) come from the saved state; a given one that differs is refused. An `--end` equal to the saved end has nothing to do and exits 0. The output is a delta (only what differs from the previous run: new and changed resources and records, `_deleted.ndjson`, `_deleted_records.txt`, `_replaced_records.csv`, a manifest `incremental` block) and goes to `HOME/deltas/<end date>/`, which must be empty or new; the state and its ledger are replaced after it is written. Cannot be combined with `--save-state` or `--cache-dir`. See [Incremental generation](incremental-generation.md). |
| `--log-file PATH` | `<output>/simulator.log` | Structured JSONL simulator log. Use `tail -f` to watch a run live. Level via `CLINOSIM_LOG_LEVEL` (default `INFO`). |
| `--allow-legacy` | off | (JP only) Permit legacy 5-digit JLAC10 OID output when the JP-CLINS package is not installed. Default is fail-loud — `--country JP` requires the JP-CLINS package to emit eCS-compliant output. |
| `--decision-log [RULE_PREFIXES]` | off | Write the per-patient decision log to `<output>/decisions.log`: one JSON object per rule decision with the patient, encounter, hospital day, whether the rule fired and why. Answers "why did my rule not fire?". Large (about 10^6 lines at p=10000) and changes no generated record. Optionally takes a comma-separated list of rule prefixes (for example `discharge.criterion,drug_safety.gate`) to keep a targeted run small. |

## `clinosim narrate` — Stage 2 (clinical documents)

> **Note**: template-mode DocumentReferences are already produced
> automatically during Stage 1 by `TemplateNarrativePass`, so
> `clinosim simulate --format fhir-r4` yields a valid FHIR bundle
> with `docStatus="final"` documents even without a separate
> `narrate` step. Running `narrate` afterwards writes a new
> narrative version and (by default for the template provider)
> updates `current_version.txt` to point at it.

Reads an existing CIF directory and generates clinical documents.
Writes a new narrative version to `<cif>/narratives/<version_id>/`.

| Option | Default | Description |
|---|---|---|
| `--cif-dir DIR` | **required** | Path to an existing CIF directory |
| `--provider NAME` | `template` | Narrative generator: `template` (deterministic), or an LLM provider: `bedrock`, `ollama`, `mock`, `vllm` (OpenAI-compatible `/v1/chat/completions`; also covers SGLang and any other OpenAI-compatible server), `openai_compatible` (alias for `vllm`). |
| `--llm-config PATH` | provider-specific default | LLM service YAML (`clinosim/config/llm_service*.yaml`). Default: `bedrock` → `llm_service.bedrock.yaml`, `ollama` → `llm_service.yaml`, `mock` → in-code `MockProvider`. |
| `--version-id ID` | provider name | Narrative version directory name |
| `--tasks LIST` | all registered types | Comma-separated document-type filter (registry `type_key` values, e.g. `admission_hp,discharge_summary,operative_note,procedure_note,death_certificate`) |
| `--country CODE` | auto-detected | Country code (display language). Read from `cif/metadata.json` when omitted; an explicit value that contradicts the CIF metadata fails loud. |
| `--set-current / --no-set-current` | provider-dependent | Update `current_version.txt`. Default: yes for `--provider template`, no for LLM providers (so a trial run cannot silently repoint production exports), and always no when `--patient-filter` is set (a partial run must not become the current version). Explicit `--set-current` / `--no-set-current` always wins. |
| `--seed N` | `42` | RNG seed for determinism |
| `--patient-filter REGEX` | (unset) | Regex over patient filename stem / `patient_id` — narrate only matching patients (for running patients one at a time on a remote machine). The version manifest records the filter. |
| `--merge-into-version` | off | With `--patient-filter`: allow writing into an existing version directory that already contains documents (iterate-one-patient loop). Without this, a filtered write into a non-empty version is refused. |
| `--concurrency N` | `1` | Number of narrate worker threads. Higher values let a batching LLM backend (vLLM continuous batching, etc.) absorb N in-flight `generate()` calls — set to match the server's `--max-num-seqs` or a fraction of it. Requires thread-safe provider (Ollama, vLLM, Mock are). |

**Document scope** (default): every document type registered for the
CIF's country in
`clinosim/modules/document/narrative/registry.py::specs_for_country()` —
13 types for US (admission H&P, progress note, discharge summary,
death discharge summary, death certificate, operative note, procedure
note, three nursing documents, outpatient SOAP, ED note, ED triage
note) and 18 for JP (the same 13 plus admission care plan, nutrition
care plan, rehabilitation plan, referral note and health-checkup
report).

See [../clinical_documents.md](../clinical_documents.md) for details.

## `clinosim export-fhir` — Stage 3 (FHIR R4 NDJSON)

Reads an existing CIF directory and writes FHIR R4 Bulk Data NDJSON
files. `DocumentReference` resources are emitted from
`record.documents` (populated by Stage 1's `document_enricher`; the
selected narrative version supplies the text).

| Option | Default | Description |
|---|---|---|
| `--cif-dir DIR` | **required** | Path to an existing CIF directory |
| `-o, --output DIR` | `<cif>/../fhir_r4` | Output directory |
| `--country CODE` | `US` | `US` or `JP`. **Not read from the CIF** (unlike `narrate`): pass `--country JP` for a JP CIF, otherwise the export uses the US locale |
| `--narrative-version ID` | `current` | Narrative version id (default reads the `current_version.txt` pointer) |

## `clinosim catalog-codes` — every code a release can emit

Writes the catalog of every code this version can emit for a country, in the format of a dataset's `catalog/codes-used.ndjson` ([Output formats](output-formats.md#used-codes-catalog)) without the `count` and `patients` fields. It resolves the reference data through the functions the simulator and the FHIR builders use (drug catalog and route classes, lab and microbiology code tables, code-system registries), so the list is an upper bound: what the reference data allows, not what one seed draws. A drug name is listed with every order route. The JP catalog follows the JP-CLINS package exactly as an export does (without the package, with `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1`, the legacy JLAC10 codes). Releases do not attach the files; run the command after `clinosim terminology fetch`.

| Option | Default | Description |
|---|---|---|
| `--country CODE` | **required** | `US` or `JP` |
| `-o, --output FILE` | **required** | Output NDJSON file |
| `--previous FILE` | none | The same country's catalog of an earlier release, to compare |
| `--diff-label TEXT` | `the previous release` | Name of the earlier release in the comparison |
| `--diff-output FILE` | stdout | Write the comparison (codes added, removed, display or unit changed) here as Markdown |

## `clinosim test-disease [DISEASE_ID]`

Generate a forced scenario for a specific inpatient disease (debug /
golden fixtures / starting from a patient profile). `DISEASE_ID` is
optional when `--patient-profile` is set.

| Option | Default | Description |
|---|---|---|
| `--patient-profile NAME` | (unset) | Patient profile fixture name or path; CLI args override profile fields with a stderr `WARN` |
| `-n, --count N` | 3 (or profile count) | Number of patients |
| `--severity LEVEL` | (from YAML) | Force severity: `mild` / `moderate` / `severe` |
| `--archetype NAME` | (from YAML) | Force archetype name |
| `-s, --seed N` | 42 (or profile `random_seed`) | Random seed |
| `--country CODE` | US (or profile country) | Country code |
| `--format ...` | (stdout debug) | One or more of `cif`, `fhir-r4`, `csv`, `all`. Requires `-o`. |
| `-o, --output DIR` | (unset) | Output directory (required when `--format` is set). When set, the full 3-stage pipeline (structural CIF + template narrative + FHIR / CSV) runs for the disease-specific mini-cohort. |

```bash
clinosim test-disease heart_failure_exacerbation \
  --severity severe --archetype treatment_resistant -n 3
```

## `clinosim test-encounter CONDITION_ID`

Simulate one (or more) patients through a single ED / outpatient
encounter YAML.

| Option | Default | Description |
|---|---|---|
| `-n, --count N` | 1 | Number of patients |
| `-s, --seed N` | 42 | Random seed |
| `--country CODE` | US | Country code |
| `--age N` | (sampled) | Force patient age |
| `--sex M/F` | (sampled) | Force patient sex |
| `--format ...` | (stdout debug) | Same as `test-disease` |
| `-o, --output DIR` | (unset) | Output directory (required when `--format` is set) |

```bash
clinosim test-encounter migraine --age 35 --sex F
```

## `clinosim validate`

Quality check generated data against published benchmarks.

| Option | Default | Description |
|---|---|---|
| `-p, --population N` | 5000 | Population size |
| `-s, --seed N` | 42 | Random seed |
| `--country CODE` | US | Country code |

## `clinosim list-diseases`

Show all 36 inpatient disease protocols
(`clinosim/modules/disease/reference_data/*.yaml`) + 48 ED /
outpatient encounter conditions
(`clinosim/modules/encounter/reference_data/*.yaml`).

## `clinosim check-attributes` — person attributes

Checks the declarations of the person attributes (`clinosim/modules/clinical_course/reference_data/person_attributes/*.yaml`: smoking status, alcohol use, body mass index, occupation, marital status): every decision point a declaration lists is backed by a line of YAML or by the code it names, every export file writes the field, and a country table draws only declared levels. Prints one line per attribute and `FAIL <file>: <key>: <what is wrong>` for each fault; exits 1 when there is one.

| Option | Default | Description |
| --- | --- | --- |
| `--cohort DIR` | — | Also print each attribute's declared indicators per level from a generated cohort (`--format cif`) |
| `--attribute ID` | all | Only this attribute |
| `--min-age N`, `--max-age N` | — | With `--cohort`: only patients in this age range |

A cohort holds the people who came to the hospital in the period, so a share is among patients. Guide: [person attributes](../clinical/person-attributes.md).

## `clinosim enumerate` — exhaustive debug

Generates exactly one patient per (disease × severity ×
course_archetype) plus per (encounter × severity). Population-driven
sampling can leave rare patterns unfired even at large `-p`;
`enumerate` deterministically covers every combination.

| Option | Default | Description |
|---|---|---|
| `-o, --output DIR` | **required** | Writes `cif/`, `cif/narratives/template/`, `fhir_r4/`, `enumeration_manifest.json` |
| `--level LEVEL` | `full` | `basic` (1 per scenario), `severity` (1 per scenario × severity), `full` (1 per disease × severity × course_archetype, plus 1 per encounter × severity) |
| `--country CODE` | `US` | `US` or `JP` |
| `--include-both-countries` | off | Emit both JP and US patients in one run (approximately doubles the case count) |
| `--seed N` | 42 | Base seed for sub-seed derivation |
| `--yes-large` | off | Bypass the coverage-explosion guard (threshold: 2000 patients) |
| `--format ...` | `cif fhir-r4` | `cif`, `fhir-r4`, `csv`, `all` |
| `--dry-run` | off | Plan only — print discovered scenarios and case count, do not simulate |

## `clinosim diff` — snapshot diff → Bundle transaction

Turn two successive snapshots into a FHIR Bundle transaction (F3;
day-N vs day-M append). Runs on already-exported FHIR directories.

| Option | Default | Description |
|---|---|---|
| `--old DIR` | **required** | Previous snapshot's FHIR output directory |
| `--new DIR` | **required** | Current snapshot's FHIR output directory |
| `--output-bundle PATH` | **required** | Output path for the Bundle transaction JSON |
| `--output-summary PATH` | stdout | Output path for the summary text |
| `--old-cursor DATE` | old dir name | Previous cursor date (for the summary) |
| `--new-cursor DATE` | new dir name | Current cursor date (for the summary) |

## `clinosim load` — send FHIR NDJSON to a FHIR server

Sends `<output dir>/fhir_r4/*.ndjson` to a FHIR R4 server as transaction Bundles of `PUT <type>/<id>` entries, in a load order where most references point at resources already loaded; the resources a resumed run lists in `_deleted.ndjson` are then deleted. Uses only the standard FHIR REST interface; see [Loading into a FHIR server](../fhir-server-ingestion.md). For an output of a dataset home (`--save-state` / `--resume`), the home records per server which delta is loaded: the command first loads the earlier deltas the server does not have, oldest first, and refuses a delta older than the loaded one ([details](incremental-generation.md#loading-the-deltas-into-a-fhir-server)).

| Option | Default | Description |
|---|---|---|
| `OUTPUT_DIR` | **required** | Output directory of a run |
| `--server URL` | required unless `--dry-run` | FHIR base URL |
| `--batch-size N` | 200 | Resources per Bundle |
| `--method transaction\|batch\|import` | `transaction` | Bundle type; `import` uses Bulk Data `$import` |
| `--source-base-url URL` | required with `import` | URL under which the server fetches `<type>.ndjson` |
| `--import-timeout SEC` | 3600 | Seconds to wait for the import job |
| `--header "Name: value"` | none | Extra HTTP header; repeatable; values are never printed |
| `--bearer-token-env VAR` | none | Environment variable that holds a bearer token |
| `--types A,B` | all present | Resource types to load |
| `--dry-run DIR` | off | Write the Bundles to `DIR` as numbered JSON files; send nothing |
| `--timeout SEC`, `--max-retries N` | 120, 5 | Request timeout; retries per Bundle on 429/502/503/504 or a dropped connection |
| `--continue-on-error` | off | Keep going after a failed Bundle |
| `--delete-after-load` | off | After everything loaded, delete the loaded `fhir_r4/` and the `cif/` and `csv/` next to it (never `state/`) |

Exit code 0 only when every entry was accepted. Defaults live in `clinosim/config/fhir_load.yaml`.

## `clinosim regenerate-goldens`

Regenerates the reference narrative documents (goldens) that the regression tests compare
against, for the canonical patient profiles under
`tests/fixtures/patient_profiles/`. One file per document:
`<profile>/<variant>/<document_id>.json`, where `<variant>` is `template` or
`llm-<tag>`. A run rewrites only the directory of the profile and variant it
regenerates, deletes the files of documents it no longer produces, and fails
(removing nothing) when it produces no document.

| Option | Default | Description |
|---|---|---|
| `--profile NAME` \| `--all` | (one required) | Single profile by name, or every profile |
| `--provider NAME` | `template` | `template` (writes `<name>/template/`), or `mock` / `bedrock` / `ollama` (writes `<name>/llm-<tag>/`) |
| `--llm-config PATH` | (default per provider) | LLM service YAML passed through to `narrate` |
| `--model-tag TAG` | provider name | Variant directory tag for LLM goldens (`llm-<tag>`) |

## `clinosim check-narratives` — semantic narrative-CIF gate

Checks the content of LLM-written narrative documents against the expectations of a
patient profile; byte comparison cannot be used there because LLM text varies. Exit 0 = pass, 1 = findings.

| Option | Default | Description |
|---|---|---|
| `--cif-dir DIR` | **required** | Path to a CIF directory |
| `--version ID` | **required** | Narrative version id to check (e.g. `llm-mock`, `ollama`) |
| `--profile NAME` | (unset) | Patient profile — resolves expectations to `tests/fixtures/patient_profiles/<name>.llm-expectations.yaml` |
| `--expectations PATH` | (unset) | Explicit expectations YAML path (overrides `--profile`) |
| `--report PATH` | (unset) | Write the full `SemanticCheckReport` as JSON |

## `clinosim audit` — per-Module PR gate

Three subcommands:

| Subcommand | Options | Description |
|---|---|---|
| `clinosim audit run` | `-d, --cohort-dir DIR` (**required**); `--module NAME` (repeatable, default: every registered module); `--axis NAME` (repeatable, default: every axis); `--report PATH` | Run the audit over a generated cohort and print a Markdown report; `--report` also writes it to `PATH`. Exit 1 when the overall status is FAIL, 2 on an invalid `--module` / `--axis`. |
| `clinosim audit smoke` | `-d, --cohort-dir DIR` (**required**) | Fast plumbing check: runs only the `silent_no_op` axis. Exit 1 on FAIL. |
| `clinosim audit list` | (none) | List the registered modules and the checks each one declares. |

The audit runs per-module plug-ins; six are registered today
(`antibiotic`, `document_chain`, `hai`, `imaging_chain`,
`order_service_request`, `triage_chain`; `clinosim audit list` prints
the live set). `drug_safety` is not an audit plug-in. See
`clinosim/audit/README.md` and [`../audit-cycles/`](../audit-cycles/README.md)
for the workflow.

## `clinosim terminology` — external terminologies and FHIR packages

Shows, downloads, imports and checks the external terminologies listed in `clinosim/codes/sources.yaml`. The packages that clinosim does not bundle (JP-CLINS, jpfhir-terminology, JP Core, JP-eCheckup) go to the cache directory (`$CLINOSIM_TERMINOLOGY_DIR`, else the platform user cache) after their SHA256 and version are verified. See [Terminologies: obtaining and updating](../getting-started/terminologies.md).

| Subcommand | Options | Description |
|---|---|---|
| `clinosim terminology status` | `--country CC`, `--dir DIR`, `--json` | Per source: how it is handled, the pinned edition, where it is installed and its license |
| `clinosim terminology fetch [SOURCE_ID ...]` | `--country CC`, `--with-validation`, `--dir DIR`, `--force`, `--accept-license SOURCE_ID`, `--snomed-rf2 PATH`, `--tx-server URL`, `--tx-delay SECONDS`, `--update` | Download the packages generation needs for a country (`--with-validation` adds the packages only validators use) or the named sources; installed and verified packages are skipped. `--update` is for a source whose owner replaces its file at every update (the procedure master): it reads the owner's page and downloads the edition offered there when the cache does not hold it. The last four options are for the optional, user-licensed SNOMED CT content (`fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct`, or `--tx-server URL` for a terminology server you are licensed to use); see [Terminologies](../getting-started/terminologies.md) |
| `clinosim terminology import SOURCE_ID PATH` | `--dir DIR` | Copy a file you obtained under your own license into the cache folder of a `user-imported` source |
| `clinosim terminology update --check` | `--country CC`, `--json`, `--fail-on-newer`, `--timeout S` (default 10) | Report, per source, whether the owner has published a newer edition than the manifest records; downloads and changes nothing, and a failure marks only that source unknown |
| `clinosim terminology validator --country CC` | one of `--jar`, `--args`, `--home HOME`; `--dir DIR` | Print the FHIR validator jar path, the extra validator flags of the country, or install the validation packages under `HOME/.fhir/packages` |
| `clinosim terminology refresh SOURCE_ID` | `--dry-run` | Maintainers: rebuild the bundled snapshots of one source with the script its manifest entry names (needs a checkout and network access) |
| `clinosim terminology provenance [FILE]` | `--code CODE` (with `FILE`: the code to explain), `--json` | Where the display texts of the bundled code registries come from; `FILE` is a registry file name such as `icd-10.yaml` |

## `clinosim dataset` — named-preset dataset builder

Build the four named presets (`us-100`, `us-1000`, `jp-100`,
`jp-1000`) or list available presets. See
[`datasets-full.md`](datasets-full.md).

```bash
clinosim dataset list
clinosim dataset build jp-100 --output ./jp-100
```

`-o, --output DIR` is required, and the directory is overwritten if it exists.

`--allow-legacy` (JP presets, test harnesses only) builds without the JP-CLINS package, with legacy 5-digit JLAC10 codes that are not JP-CLINS compliant; do not use it to make data.

## `clinosim eval` — public 3-axis evaluation

Score any generated cohort on structural / clinical / locale axes.
See [`../eval.md`](../eval.md) and [`../eval-rules.md`](../eval-rules.md).

| Option | Default | Description |
|---|---|---|
| `-d, --cohort-dir DIR` | **required** | Cohort root directory (contains `fhir_r4/` NDJSON), or a Synthea `fhir/` output directory (auto-detected and normalized under `<cohort-dir>/../synthea-normalized/`) |
| `--json PATH` | (unset) | Write the JSON report to `PATH` |
| `--md PATH` | (unset) | Write the Markdown report to `PATH` |
| `--country CODE` | all discovered | Limit to one country subdirectory (repeat the flag for several) |
| `--strict` | off | Exit 1 if any axis has a FAIL check (default: exit 0 regardless) |
| `--only-axes LIST` | all registered axes | Comma-separated axis ids (for example `clinical,locale`); an unknown id fails fast |
| `--synthea-normalize DIR` | `<cohort-dir>/../synthea-normalized/` | Where to write the normalized layout when `--cohort-dir` is Synthea output |

## `clinosim benchmark` — P2-15 prediction benchmark harness

Downstream ML prediction benchmarks (AKI, sepsis). See
[`../benchmarks.md`](../benchmarks.md) and
`clinosim/benchmarks/README.md`.

`clinosim benchmark {sepsis,aki} --cif-dir DIR [--json]`: the task is a
positional argument, `--cif-dir` (**required**) is the CIF root directory
(contains `structural/patients/`), and `--json` prints machine-readable
JSON instead of the human-readable summary.

## Typical workflows

**Local template-only run (no LLM, deterministic):**
```bash
clinosim simulate -o ./output -p 5000 --country US --format fhir-r4
# Stage 2 template narrative + Stage 3 FHIR NDJSON both land under ./output.
```

**Local LLM (Ollama):**
```bash
clinosim simulate -o ./output -p 5000 --country US --format cif
clinosim narrate --cif-dir ./output/cif \
    --provider ollama --version-id ollama_en_v1
clinosim export-fhir --cif-dir ./output/cif --narrative-version ollama_en_v1
```

**Split: local Stage 1, EC2 Stage 2 (Bedrock), back to local Stage 3:**
```bash
# On local machine
clinosim simulate -o ./output -p 5000 --country US --format cif
scp -r ./output/cif ec2-user@ec2-host:/home/ec2-user/

# On EC2 (IAM role with bedrock:Converse)
clinosim narrate --cif-dir /home/ec2-user/cif \
    --provider bedrock --version-id bedrock_sonnet_en_v1

# Pull the narrative back, then export FHIR locally
clinosim export-fhir --cif-dir ./output/cif \
    --narrative-version bedrock_sonnet_en_v1
```

See [../bedrock_setup.md](../bedrock_setup.md) for the EC2 + Bedrock
setup guide.

---
