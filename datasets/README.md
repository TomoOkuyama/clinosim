# clinosim datasets

Preset synthetic EHR datasets. Each subdirectory is one **named preset**
— a small YAML spec (`spec.yaml`) + a dataset card (`README.md`) that
uniquely determines the output at a fixed clinosim version.

Before you use a preset, read the shared [datasheet](../docs/reference/datasheet.md) (motivation, composition, intended and out-of-scope uses, known limitations, maintenance), [Using the data](../docs/reference/using-the-data.md) (ground truth versus observed fields, label leakage, splits, determinism, time, identifiers, a loading recipe) and [Validation and limitations](../docs/reference/validation-and-limitations.md).

## Available presets

| Preset | Country | Population | Period | Narrative | Release tarball (v0.7.5) | FHIR files unpacked (v0.7.5) |
|---|---|---:|---:|---|---:|---:|
| [`us-100`](us-100/)   | US | 100  | 3 months | template, English  | 1.3 MB  | 12.6 MB |
| [`us-1000`](us-1000/) | US | 1000 | 6 months | template, English  | 18.7 MB | 163 MB  |
| [`jp-100`](jp-100/)   | JP | 100  | 3 months | template, Japanese | 0.46 MB | 4.8 MB  |
| [`jp-1000`](jp-1000/) | JP | 1000 | 6 months | template, Japanese | 25.5 MB | 254 MB  |

All four are seeded at 42 and use `--format fhir` (HL7 FHIR R4 Bulk
Data Access NDJSON, one file per ResourceType). "Population" is the size
of the sampled catchment; the output holds only the persons with at least
one record in the window, so it has fewer patients (for example 58 of 100
for `us-100` in a build of the development tree after v0.7.5). The sizes are
those of the v0.7.5 release assets and change with the version; the patient
and resource counts per preset are in the [datasheet](../docs/reference/datasheet.md#composition).
All four carry template narratives only (no LLM-written text).

## Building a dataset locally

Each preset builds with a single command:

```bash
clinosim dataset list                          # enumerate available presets
clinosim dataset build jp-100 --output ./jp-100-out
```

That's a thin wrapper over `clinosim simulate` — the equivalent long
form is:

```bash
clinosim simulate \
    --country JP --population 100 --seed 42 \
    --start 2026-01-01 --end 2026-03-31 \
    --output ./jp-100-out --format fhir
```

The output matches the released build at the same clinosim version
and the same options, except the wall-clock metadata files
(`fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`,
`cif/metadata.json`, the narrative `manifest.json`). That is the
determinism contract, which the `reproducibility` CI job checks on every
push (see [Reproducibility](../docs/development/reproducibility.md)).

The JP presets are built with the JP-CLINS packages (the release workflow runs `clinosim terminology fetch --country jp` first), so their laboratory Observations carry the 17-digit JLAC10 codes of the JP-CLINS CoreLabo code system. To rebuild a JP preset, fetch the packages once with `clinosim terminology fetch --country jp` ([Terminologies: obtaining and updating](../docs/getting-started/terminologies.md)); without them the build stops with an error that names this command. The same clinosim version with the same package editions gives the same bytes.

## Downloading pre-built datasets

Every tagged release attaches the four presets as
`clinosim-dataset-<name>-v<VERSION>.tar.gz` on its
[GitHub Release](https://github.com/TomoOkuyama/clinosim/releases) page:

```bash
# the latest release; add a tag (for example v0.7.5) to pin one
gh release download --repo TomoOkuyama/clinosim --pattern "clinosim-dataset-jp-100-*.tar.gz"
tar -xzf clinosim-dataset-jp-100-*.tar.gz            # unpacks to ./jp-100/
```

Pin the tag: the content of a preset changes with the clinosim version (see
[what a release means for your data](../docs/getting-started/versioning.md#what-a-release-means-for-your-data)).
Between releases, use `clinosim dataset build` locally.

## Larger H100-generated sample cohorts (LLM-polished)

Some releases (starting v0.6.1) also attach much larger, opportunistic
LLM-polished sample cohorts generated on Sakura H100 (Qwen3.8-27B-FP8
via vLLM). These are *not* CLI-buildable presets — they carry a
non-42 seed and the H100 vLLM tuning contract described in
[`verify/EMPIRICAL_RESULTS.md`](../verify/EMPIRICAL_RESULTS.md) —
but they follow a **stable naming convention** so downstream users
can script bulk-download and diff-across-releases:

```
clinosim-v<VERSION>-<locale>-p<POP>-s<SEED>-<narrative-generator>.tar.gz
```

Fields:

- `<VERSION>`: the release tag, e.g. `0.6.3`.
- `<locale>`: `jp` or `us` (lowercase).
- `<POP>`: catchment population size, e.g. `p10000`.
- `<SEED>`: the `--seed` value used at `clinosim simulate` time,
  e.g. `s3532`.
- `<narrative-generator>`: `template-narrative` (deterministic,
  no-LLM) or `llm-polished-narrative` (LLM-generated bundle
  narratives).

The internal layout is identical for both variants:

```
cif/
  hospital.json
  metadata.json            (clinosim_version pinned to the release tag)
  structural/
    patients/*.json
  narratives/
    current_version.txt    (points at "llm-polished" or "template")
    template/              (deterministic template narratives; always present)
    llm-polished/          (only in llm-polished-narrative archives)
fhir_r4/
  *.ndjson                 (all FHIR R4 resources)
  _generator_metadata.json (clinosim_version + nested cif_metadata mirror)
summary/
  cohort-summary.json      (patients, per-condition patient counts, age bands, encounters and length of stay)
catalog/
  codes-used.ndjson        (every code the dataset's FHIR resources use)
```

Both metadata files pin `clinosim_version` to the release tag; the
`_generator_metadata.json` also records the exact git commit + recent
PR history the cohort was generated against.

Recent examples: `clinosim-v0.6.3-jp-p10000-s3532-llm-polished-narrative.tar.gz`
and `clinosim-v0.6.3-us-p10000-s3532-llm-polished-narrative.tar.gz`
(see the `v0.6.3` release page).

## Ethics & disclaimers

Every dataset shipped here is **fully synthetic**. clinosim does not
ingest, reference, or reproduce any real patient data, PHI, or PII.
The output is **not intended for clinical use** and must not be relied
upon for any diagnostic, therapeutic, or care decision. See the
[project-level disclaimers](../README.md#clinosim) for details.

## Terminology in the data

The output contains codes and display text from third-party terminologies
(for example ICD-10-CM, LOINC, SNOMED CT, RxNorm and CPT for US; ICD-10 with
the MHLW Japanese names, JLAC10, YJ drug codes and MEDIS-DC masters for JP).
The MIT License covers clinosim's own code and data; the terminology content
belongs to its owners. See [`NOTICE`](../NOTICE) and
[`THIRD_PARTY_TERMINOLOGIES.md`](../THIRD_PARTY_TERMINOLOGIES.md) for the
owner and edition of each, and the [datasheet](../docs/reference/datasheet.md#distribution)
for the list per country. Anyone who uses or redistributes a dataset is
responsible for any licence they need for those codes and texts.

## Citation

If a dataset is used in research, cite the underlying clinosim release
via [`CITATION.cff`](../CITATION.cff) at the repository root, and state
the clinosim version and the preset name.

## Adding a new preset

1. Create `datasets/<name>/spec.yaml` with `name`, `country`,
   `population`, `seed`, `start`, `end`.
2. Add a `datasets/<name>/README.md` dataset card (HuggingFace
   frontmatter + body) and its `README.ja.md`, and add the preset to the
   [datasheet](../docs/reference/datasheet.md).
3. Run `clinosim dataset build <name>` — must succeed.
4. Run `bash scripts/reproduce.sh` — must stay green.

That's it. No code changes needed in the CLI — it reads the specs at
runtime.
