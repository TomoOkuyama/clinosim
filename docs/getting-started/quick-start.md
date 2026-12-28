# Quick start

## First run: three commands

```bash
pip install clinosim                       # Python 3.11 or newer

# United States: nothing else to install
clinosim simulate --country US --population 100 --seed 42 --output ./out-us --format fhir-r4

# Japan: fetch the Japanese terminologies once, then generate
clinosim terminology fetch --country jp
clinosim simulate --country JP --population 100 --seed 42 --output ./out-jp --format fhir-r4
```

Each run of 100 patients takes well under a minute. The Japanese fetch downloads the ICD-10 names, the medical procedure master and the JP Core / JP-CLINS packages from their owners' sites into a cache folder on your machine, once ([Terminologies: obtaining and updating](terminologies.md)). A Japanese run without it stops and prints the command. The FHIR files are in `out-us/fhir_r4/` and `out-jp/fhir_r4/`; the layout is shown below.

## Build a shipped dataset preset

```bash
clinosim dataset list                                    # enumerate presets
# jp-100      JP cohort, 100 patients, 2026-01-01 to 2026-03-31 (3 months)
# jp-1000     JP cohort, 1000 patients, 2026-01-01 to 2026-06-30 (6 months)
# us-100      US cohort, 100 patients, 2026-01-01 to 2026-03-31 (3 months)
# us-1000     US cohort, 1000 patients, 2026-01-01 to 2026-06-30 (6 months)

clinosim dataset build jp-100 --output ./jp-100          # about a minute
```

JP presets need the Japanese terminologies, which are not bundled: run `clinosim terminology fetch --country jp` once first ([Terminologies: obtaining and updating](terminologies.md)).

Output layout:

```
jp-100/
├── simulator.log                # structured JSONL run log
├── _cache_manifest.json         # population size and settings of the run
├── THIRD_PARTY_NOTICES.txt      # attributions for the terminologies the data uses
├── cif/                         # canonical intermediate format
├── fhir_r4/
│   ├── Patient.ndjson
│   ├── Encounter.ndjson
│   ├── Condition.ndjson
│   ├── Observation.ndjson
│   ├── ...
│   ├── manifest.json            # FHIR Bulk manifest
│   └── _generator_metadata.json # version, seed and options of the run
├── summary/
│   └── cohort-summary.json      # patient, condition and encounter statistics
└── catalog/
    └── codes-used.ndjson        # every code the FHIR resources use
```

More detail: [Datasets](../reference/datasets.md).

## Roll your own cohort

```bash
# JP, 500 patients, 3 months
clinosim simulate \
    --country JP --population 500 --seed 42 \
    --start 2026-01-01 --end 2026-03-31 \
    --output ./my-cohort --format fhir

# US, 1000 patients, 12 months
clinosim simulate \
    --country US --population 1000 --seed 42 \
    --start 2025-07-01 --end 2026-06-30 \
    --output ./my-us-cohort --format fhir
```

Deterministic — same seed + same params = byte-identical output. Verify
at any time, from a clone of the repository, with:

```bash
bash scripts/reproduce.sh
```

See [Reproducibility](../development/reproducibility.md) for the
underlying guarantee.

## Score a cohort

```bash
clinosim eval -d ./jp-100                                # Markdown to stdout
clinosim eval -d ./jp-100 --json report.json --md report.md
```

Full reference: [Evaluation](../eval.md).

## Next steps

- **Read a physiology-driven lab value in the output** — [Your first cohort — reading the FHIR output](first-cohort.md)
- **Full CLI reference and env vars** — [Configuration](configuration.md)
- **Understand the model** — [Concepts / Data generation walkthrough](../design-guides/data-generation-walkthrough.md)
- **Extend a disease YAML** — [Adding a module](../CONTRIBUTING-modules.md)
- **Verify reproducibility on your machine** — [Reproducibility](../development/reproducibility.md)
