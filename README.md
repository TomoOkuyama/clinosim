# clinosim

> **Clinically Realistic Hospital Data Simulator** — generate FHIR R4 EHR data from a virtual hospital.

[![CI](https://github.com/TomoOkuyama/clinosim/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/TomoOkuyama/clinosim/actions/workflows/ci.yml)
[![Docs](https://github.com/TomoOkuyama/clinosim/actions/workflows/docs.yml/badge.svg?branch=master)](https://tomookuyama.github.io/clinosim/)
[![PyPI](https://img.shields.io/pypi/v/clinosim.svg?label=PyPI&color=blue)](https://pypi.org/project/clinosim/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![FHIR](https://img.shields.io/badge/output-HL7%20FHIR%20R4%20Bulk-orange)](https://hl7.org/fhir/uv/bulkdata/)

**Developed by an [InterSystems](https://www.intersystems.com/) employee · Not an official InterSystems product ([details](#affiliation))**

🚀 **[Quick start: generate data in three commands](#quick-start)**  |  🩺 **[For clinicians: correct or add medical content (no programming needed)](docs/clinical/README.md)**  |  📚 **[Documentation site](https://tomookuyama.github.io/clinosim/)**  |  🇯🇵 **[README.ja.md](README.ja.md)**

> ⚠️ **Synthetic data only** — fully synthetic output. Not for clinical use. clinosim does not ingest, reference, or reproduce any real patient data / PHI / PII.

## What is clinosim?

clinosim generates synthetic EHR data through **forward simulation from a population**. Every patient carries a hidden multi-variable **physiological state** (`clinosim/types/clinical.py::PhysiologicalState`), and every observation (labs, vitals, medications, diagnoses) is derived from that state — so the data is **clinically coherent by construction**.

Primary use cases:

- Training data for medical AI / ML models
- EHR system testing and QA
- Clinical-research method development
- Educational case datasets

## Quick start

From a fresh install to FHIR files. **Requires Python 3.11 or newer.**

```bash
pip install clinosim

# United States: nothing else to install
clinosim simulate --country US --population 100 --seed 42 --output ./out-us --format fhir-r4

# Japan: fetch the Japanese terminologies once, then generate
clinosim terminology fetch --country jp
clinosim simulate --country JP --population 100 --seed 42 --output ./out-jp --format fhir-r4

ls ./out-jp/fhir_r4/     # Patient.ndjson, Encounter.ndjson, Observation.ndjson, ...
```

Each run of 100 patients takes well under a minute. The Japanese fetch downloads the ICD-10 names, the medical procedure master and the JP Core / JP-CLINS packages from their owners' sites into a cache folder on your machine ([Terminologies](docs/getting-started/terminologies.md)); it is needed once, not before every run. A Japanese run without it stops and prints the command. Every output folder has a `THIRD_PARTY_NOTICES.txt` listing the terminologies the data uses.

Next: ready-made presets (`clinosim dataset build us-100`), longer periods and other options in the **[Quick start guide](docs/getting-started/quick-start.md)**; the full option reference is in [Configuration](docs/getting-started/configuration.md).

> **Versions 0.6.4 to 0.7.5 are withdrawn.** They bundled text from third-party code lists whose owners do not allow redistribution without permission. 0.8.0 no longer ships it: Japanese names are installed with `clinosim terminology fetch --country jp`. Use 0.8.0 or later; the git tags of the earlier versions remain.

Development install from a clone:

```bash
git clone https://github.com/TomoOkuyama/clinosim.git
cd clinosim
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Add days to a dataset (incremental generation)

A run saved with `--save-state HOME` can be continued to a later date with `--resume HOME`. A resume writes only what changed since the previous run (new and changed resources, and the list of deleted ones), and `clinosim load` applies it to a FHIR server, so a daily job can keep a dataset and a server up to date. A saved state can be continued only by the clinosim version and commit that wrote it.

```bash
clinosim simulate --country US -p 100 --seed 42 --start 2025-01-01 --end 2025-06-30 --format fhir-r4 --save-state ./home
clinosim simulate --resume ./home --end 2025-07-31   # output: ./home/deltas/2025-07-31/
```

Guide: [Incremental generation](docs/reference/incremental-generation.md).

## See it in action

For a JP warfarin-anticoagulated patient, clinosim's physiology engine places the patient in the therapeutic PT-INR band and emits a lab value (e.g. `2.7`) inside that range — not by sampling a "PT-INR normal range", but because the hidden state chose it. Remove the warfarin and next run's INR drops back to ~1.0.

**[Full JSON walkthrough → docs/getting-started/first-cohort.md](docs/getting-started/first-cohort.md)**

## Why clinosim?

Most synthetic-EHR tools produce records by sampling from disease distributions. **clinosim runs the disease** — the CKD patient's ED creatinine is elevated even when presenting for something unrelated; the sepsis patient shows the WBC / CRP / lactate cascade.

- **Clinical coherence by construction** — physiology model makes incoherent labs impossible.
- **JP + US natively** — JP Core profiles on every FHIR resource type that has one in JP output, JLAC10 / MHLW YJ codes, JP names / addresses / insurance out of the box.
- **YAML-driven extension** — 36 inpatient diseases + 48 ED / outpatient conditions are all data files, not code.
- **Longitudinal service lines** — oncology (10 cancer sites incl. male breast, chemo regimen cycles, radiation therapy Procedure, tumor-marker labs) + obstetrics (pregnancy modelled as a time-boxed `TemporalStatePeriod` lifecycle — annual conception, prenatal visits at gestational weeks 12/24/36, mother-side delivery Encounter with Z37.0 discharge dx + delivery Procedure + newborn Patient chain, postpartum visits at 7 d / 28 d) emit at correct temporal cadence, not as flat annotations. See [`docs/reference/oncology-obstetric-service-lines.md`](docs/reference/oncology-obstetric-service-lines.md).

Prior-art comparison (Synthea): [docs/synthea-comparison.md](docs/synthea-comparison.md).

## Using the data

If you train, evaluate or test on clinosim output (the presets `us-100`, `us-1000`, `jp-100`, `jp-1000` or your own cohort), read [Using the data](docs/reference/using-the-data.md) first: which fields are the generator's hidden truth and which are observed, where labels leak, how to split by patient, what "the same data" means, and how time and identifiers work. The [datasheet](docs/reference/datasheet.md) describes the presets and [Validation and limitations](docs/reference/validation-and-limitations.md) says what the data is calibrated to and what is not validated. The output contains codes and text from third-party terminologies; see [`NOTICE`](NOTICE) and [`THIRD_PARTY_TERMINOLOGIES.md`](THIRD_PARTY_TERMINOLOGIES.md).

## Intended use and generated data

clinosim generates synthetic patient records for evaluating and testing health software, for education and for research. It is not designed to be built into products. clinosim is MIT licensed and puts no conditions of its own on the data it generates.

The generated data contains codes and names that belong to other organisations. Each output directory has a `THIRD_PARTY_NOTICES.txt` that lists them and the notices their owners ask for. Whoever uses or redistributes the data is responsible for those terms, and redistributing a generated dataset can carry more conditions than using it inside your own organisation.

Some names are not shipped with clinosim and are installed on your machine with `clinosim terminology fetch`. For Japan these are the ICD-10 names and the names of the 医科診療行為マスター (medical procedure master); run `clinosim terminology fetch --country jp` once. See [Terminologies: obtaining and updating](docs/getting-started/terminologies.md).

## Learn more

| Topic | Where |
| --- | --- |
| Full documentation site | <https://tomookuyama.github.io/clinosim/> |
| Architecture reference | [`docs/architecture/`](docs/architecture/README.md) |
| Module index (41 modules) | [`clinosim/modules/`](clinosim/modules/README.md) |
| Using the data (datasheet, ground truth vs observed, label leakage, splits, limitations) | [`docs/reference/using-the-data.md`](docs/reference/using-the-data.md), [`docs/reference/datasheet.md`](docs/reference/datasheet.md), [`docs/reference/validation-and-limitations.md`](docs/reference/validation-and-limitations.md) |
| Data quality & evaluation | [`docs/eval.md`](docs/eval.md) |
| JP-CLINS profile support | [`docs/jp-clins.md`](docs/jp-clins.md) |
| Contributing | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| For clinicians (update the clinical content of your area) | [`docs/clinical/README.md`](docs/clinical/README.md) |
| AI-agent conventions | [`AGENTS.md`](AGENTS.md) |
| Changelog | [`CHANGELOG.md`](CHANGELOG.md) |

## Community

- Code of Conduct — [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) (Contributor Covenant 2.1)
- Security policy — [`SECURITY.md`](SECURITY.md) (private disclosure via GitHub Security Advisories)
- Starter tasks — [`good first issue`](https://github.com/TomoOkuyama/clinosim/labels/good%20first%20issue) label
- Issue templates — [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) (structured bug / feature forms)
- Citation — GitHub "Cite this repository" button (backed by [`CITATION.cff`](CITATION.cff))

## Affiliation

clinosim is developed by an **InterSystems** employee and released
under the MIT License as an open-source contribution to the healthcare
AI developer community.

**It is not an official InterSystems product.** It is not part of
InterSystems IRIS for Health or any other commercial offering, and it
carries no InterSystems support, warranty, or roadmap commitment.
Issues and pull requests are handled here on GitHub, not through
InterSystems support channels.

## License

MIT — see [`LICENSE`](LICENSE). The repository also bundles codes and code-system text from third-party terminologies (ICD-10, LOINC, SNOMED CT, RxNorm, YJ / MEDIS, JLAC10 and others); [`THIRD_PARTY_TERMINOLOGIES.md`](THIRD_PARTY_TERMINOLOGIES.md) lists each one with its files, source and the license page its owner publishes, and [`NOTICE`](NOTICE) names the owners and the statements they publish.

---

*Note: the top-level `clinosim/` Python package has no dedicated README by design. Module-level documentation lives under [`clinosim/modules/`](clinosim/modules/README.md), and framework docs sit alongside each subsystem — [`audit/`](clinosim/audit/README.md), [`eval/`](clinosim/eval/README.md), [`codes/`](clinosim/codes/README.md), [`benchmarks/`](clinosim/benchmarks/README.md).*
