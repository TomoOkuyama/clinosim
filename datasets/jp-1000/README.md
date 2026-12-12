---
license: mit
task_categories:
  - other
tags:
  - synthetic-ehr
  - fhir-r4
  - jp-core
  - healthcare
  - clinical-data
  - medical-ai
pretty_name: clinosim JP-1000
size_categories:
  - 1K<n<10K
language:
  - ja
  - en
---

# clinosim JP-1000

Synthetic Japanese hospital EHR data: a catchment population of **1000** over **6 months** (2026-01-01 to 2026-06-30), generated with [clinosim](https://github.com/TomoOkuyama/clinosim) at seed 42. Sized for pipeline and model development: a few hundred to a thousand patients, built in about a minute. It is not large enough for rare diseases or rare events.

Read first: the shared [datasheet](../../docs/reference/datasheet.md), [Using the data](../../docs/reference/using-the-data.md) (ground truth versus observed fields, label leakage, splits, time, identifiers, a loading recipe) and [Validation and limitations](../../docs/reference/validation-and-limitations.md).

Japan-specific features:

- **JP Core FHIR profiles** declared on the resource types that have a JP Core profile (Patient / Condition / Encounter / Observation / MedicationRequest / DiagnosticReport / Procedure / Practitioner / ...).
- **JLAC10** laboratory codes with **LOINC** dual coding. This release preset is built without the JP-CLINS package, so the JLAC10 codings are the **legacy 5-digit OIDs**, not JP-CLINS eCS codings (see [Preprocessing in the datasheet](../../docs/reference/datasheet.md#preprocessing-cleaning-and-labelling)). For this reason `clinosim eval -d` on this build reports 0 of {d['labn']} laboratory Observations on the JP-CLINS laboratory axis, while the JP Core axis passes.
- **YJ** drug codes (MEDIS-DC 医薬品HOTコードマスター extract).
- Japanese names and addresses, with kanji (IDE) and kana (SYL) name variants in `family + given` order.
- 保険者番号 / 被保険者番号 in FHIR `Coverage` (`--jp-insurance`, on by default for JP).

## Intended and out-of-scope uses

Intended: smoke tests, integration tests and demos of software that reads FHIR R4 or the CIF; developing pipelines and model code; teaching; prototyping methods (mind the circularity described in [Using the data](../../docs/reference/using-the-data.md#label-leakage-and-circularity)).

Out of scope: any clinical, diagnostic, therapeutic or care decision; estimating the frequency of a disease or outcome in a real population; reporting model performance as evidence of clinical value; auditing the fairness of a model or health system. The output is **not intended for clinical use**.

## Contents

The directory a build writes (the release tarball holds it under the folder `jp-1000/`):

```
jp-1000/
├── cif/                       hospital.json, metadata.json, structural/patients/*.json,
│                              narratives/{current_version.txt, template/}
├── fhir_r4/                   manifest.json, _generator_metadata.json, 28 *.ndjson
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── _cache_manifest.json
└── simulator.log
```

`fhir_r4/` follows FHIR R4 Bulk Data Access (one NDJSON file per resource type): AllergyIntolerance, CareTeam, ClinicalImpression, Composition, Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport, DocumentReference, Encounter, Endpoint, FamilyMemberHistory, ImagingStudy, Immunization, Location, MedicationAdministration, MedicationRequest, Observation, Organization, Patient, Practitioner, PractitionerRole, Procedure, RelatedPerson, ServiceRequest, Specimen, MedicationStatement. The set of files is whatever the cohort produced: list the directory rather than assume it. `summary/cohort-summary.json` holds the patient, condition and encounter counts of the build.

## Composition

As built by `clinosim dataset build jp-1000` from the development tree after release v0.7.5 (commit `1f738008`); the counts change with the version, so re-count on the version you use.

| | |
|---|---:|
| Patients in the output (catchment population 1000) | 590 (F 331, M 259) |
| CIF records (encounter episodes) | 2,238 |
| Encounters: outpatient / emergency / inpatient | 2,144 / 74 / 36 |
| Inpatient stays | 35 of 36 finished, mean 15.88 days |
| `clinosim eval -d` overall score | 78.5 (FAIL) |
| Deaths (all / in hospital) | 7 / 2 |
| FHIR `Patient` / `Encounter` / `Condition` | 590 / 2,290 / 2,152 |
| FHIR `Observation` / `MedicationRequest` / `DiagnosticReport` | 62,963 / 5,776 / 8,408 |
| Narrative documents | 4,847 |
| Release tarball and unpacked FHIR files (v0.7.5) | 25.5 MB and 254 MB |

**Narrative.** Template narratives only (Japanese, `llm_mode` is `none`); the preset contains no LLM-written text. `cif/narratives/current_version.txt` reads `template`.

## Known limitations

- Only persons with at least one record in the window are written, so there are fewer patients than the population, and the cohort skews towards people who seek care.
- The preset holds few inpatient stays and deaths (see the table), so rare outcomes cannot be studied.
- **Disease coverage.** The 36 inpatient stays of this build cover 18 of the 36 inpatient disease protocols; the preset does not reach the rare end of the disease list.
- The recorded diagnosis equals the generator's truth in nearly every record, so the data does not model diagnostic error.
- A stay still open on 2026-06-30 has no discharge (`period.end` is absent in FHIR).
- The dataset is not an epidemiological dataset; see [Validation and limitations](../../docs/reference/validation-and-limitations.md).

## Build parameters

| Field | Value |
|---|---|
| Country | JP |
| Population | 1000 |
| Seed | 42 |
| Start date | 2026-01-01 |
| End date | 2026-06-30 |
| Format | FHIR R4 Bulk NDJSON (with JP Core profiles) |

## How to build

```bash
pip install clinosim
clinosim dataset build jp-1000 --output ./jp-1000      # about 1 min on the development machine; overwrites the directory if it exists
```

The same version and options give the same data, except the wall-clock metadata files (`fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`, `cif/metadata.json`, the narrative `manifest.json`). See [Reproducibility](../../docs/development/reproducibility.md). Each tagged release attaches `clinosim-dataset-jp-1000-v<VERSION>.tar.gz` to its [GitHub Release](https://github.com/TomoOkuyama/clinosim/releases).

The released JP presets are built without the JP-CLINS package and with `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1`. To rebuild one on a machine without the package, set the same variable:

```bash
CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1 clinosim dataset build jp-1000 --output ./jp-1000
```

Without the variable (and without the package) the build stops with an error; with the package installed the output differs from the release.

## Terminology in the data

The output contains codes and display text from third-party terminologies: ICD-10 with the MHLW Japanese names, JLAC10 (日本臨床検査医学会), YJ drug codes and product names (MEDIS-DC 医薬品HOTコードマスター, 厚生労働省 drug-price list), MEDIS-DC 標準病名マスター disease management numbers, 医科診療行為マスター procedure codes, the JP Core, JP-CLINS and jpfhir-terminology code systems, LOINC, SNOMED CT, CVX, HL7 terminology code systems, DICOM and JIS X 0401 prefecture codes. The MIT License covers clinosim's own code and data; the terminology content belongs to its owners. See [`NOTICE`](../../NOTICE) and [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md) for the owner, the edition and the page of each owner that states the terms of use. Anyone who uses, stores or redistributes this dataset is responsible for any licence they need for those codes and texts. This notice states facts about the data and is not legal advice.

## License

The MIT License covers clinosim's own code and data (see [Terminology in the data](#terminology-in-the-data) for the third-party terminology content). This dataset is fully **synthetic**: no real patient data, PHI or PII is involved. **Not intended for clinical use.**

## Citation

Cite the clinosim release you built or downloaded, using [`CITATION.cff`](../../CITATION.cff) at the repository root, and state the preset name and the clinosim version.
