# clinosim datasets

Preset synthetic EHR datasets. Each subdirectory is one **named preset**
— a small YAML spec (`spec.yaml`) + a dataset card (`README.md`) that
uniquely determines the output at a fixed clinosim version.

Before you use a preset, read the shared [datasheet](../docs/reference/datasheet.md) (motivation, composition, intended and out-of-scope uses, known limitations, maintenance), [Using the data](../docs/reference/using-the-data.md) (ground truth versus observed fields, label leakage, splits, determinism, time, identifiers, a loading recipe) and [Validation and limitations](../docs/reference/validation-and-limitations.md).

## Available presets

| Preset | Country | Population | Period | Narrative | FHIR files, unpacked (commit `8bd762ed9`) |
|---|---|---:|---:|---|---:|
| [`us-100`](us-100/)   | US | 100  | 3 months | template, English  | 7.7 MB |
| [`us-1000`](us-1000/) | US | 1000 | 6 months | template, English  | 201 MB  |
| [`jp-100`](jp-100/)   | JP | 100  | 3 months | template, Japanese | 9.1 MB |
| [`jp-1000`](jp-1000/) | JP | 1000 | 6 months | template, Japanese | 171 MB  |

All four are seeded at 42 and use `--format fhir` (HL7 FHIR R4 Bulk
Data Access NDJSON, one file per ResourceType). "Population" is the size
of the sampled catchment; the output holds only the persons with at least
one record in the window, so it has fewer patients (for example 50 of 100
for `us-100`). The sizes are
those of a build at commit `8bd762ed9` and change with the version; the patient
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

The output matches another build at the same clinosim version
and the same options, except the wall-clock metadata files
(`fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`,
`cif/metadata.json`, the narrative `manifest.json`). That is the
determinism contract, which the `reproducibility` CI job checks on every
push (see [Reproducibility](../docs/development/reproducibility.md)).

The JP presets are built with the Japanese terminologies that `clinosim terminology fetch --country jp` installs (the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, the MHLW Japanese ICD-10 names and the medical procedure master), so their laboratory Observations carry the 17-digit JLAC10 codes of the JP-CLINS CoreLabo code system. To rebuild a JP preset, fetch them once with `clinosim terminology fetch --country jp` ([Terminologies: obtaining and updating](../docs/getting-started/terminologies.md)); without them the build stops with an error that names this command. The same clinosim version with the same editions gives the same bytes.

## Pre-built datasets are not distributed

Releases do not attach dataset files. A preset carries codes and display texts that other organisations own, so you generate the data yourself, on your own licence where an owner requires one. A US preset needs nothing downloaded first. A JP preset needs the Japanese terminologies (the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, the MHLW Japanese ICD-10 names and the medical procedure master), which clinosim does not bundle; fetch them once, then build:

```bash
clinosim dataset build us-100 --output ./us-100-out

clinosim terminology fetch --country jp
clinosim dataset build jp-100 --output ./jp-100-out
```

The content of a preset changes with the clinosim version (see
[what a release means for your data](../docs/getting-started/versioning.md#what-a-release-means-for-your-data)), so state the version you built with.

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
