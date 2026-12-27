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

Synthetic Japanese hospital EHR data: a catchment population of **1000** over **6 months** (2026-01-01 to 2026-06-30), generated with [clinosim](https://github.com/TomoOkuyama/clinosim) at seed 42. Sized for pipeline and model development: a few hundred to a thousand patients, built in about 2 to 3 minutes. It is not large enough for rare diseases or rare events.

Read first: the shared [datasheet](../../docs/reference/datasheet.md), [Using the data](../../docs/reference/using-the-data.md) (ground truth versus observed fields, label leakage, splits, time, identifiers, a loading recipe) and [Validation and limitations](../../docs/reference/validation-and-limitations.md).

Japan-specific features:

- **JP Core FHIR profiles** declared on the resource types that have a JP Core profile (Patient / Condition / Encounter / Observation / MedicationRequest / DiagnosticReport / Procedure / Practitioner / ...).
- **JLAC10** laboratory codes. The preset is built with the JP-CLINS packages: a laboratory Observation carries the 17-digit JLAC10 code of the JP-CLINS CoreLabo code system (or the JP-CLINS uncoded code where no JLAC10 code applies) and the JP-CLINS local code; it carries no LOINC code (blood groups are the exception). `clinosim eval -d` on a build with the packages passes the JP-CLINS laboratory axis for every laboratory Observation (6,926 of 6,926 in `jp-1000` at commit `43856c3c5`). See [Terminology editions in the datasheet](../../docs/reference/datasheet.md#terminology-editions).
- **YJ** drug codes with the product names of the MHLW drug price list (bundled unmodified). Most vaccines are not on the list and carry their name as text only.
- Japanese names and addresses, with kanji (IDE) and kana (SYL) name variants in `family + given` order.
- 保険者番号 / 被保険者番号 in FHIR `Coverage` (`--jp-insurance`, on by default for JP).

## Intended and out-of-scope uses

Intended: smoke tests, integration tests and demos of software that reads FHIR R4 or the CIF; developing pipelines and model code; teaching; prototyping methods (mind the circularity described in [Using the data](../../docs/reference/using-the-data.md#label-leakage-and-circularity)).

Out of scope: any clinical, diagnostic, therapeutic or care decision; estimating the frequency of a disease or outcome in a real population; reporting model performance as evidence of clinical value; auditing the fairness of a model or health system. The output is **not intended for clinical use**.

## Contents

The directory a build writes (the folder `jp-1000/`):

```
jp-1000/
├── cif/                       hospital.json, metadata.json, structural/patients/*.json,
│                              narratives/{current_version.txt, template/}
├── fhir_r4/                   manifest.json, _generator_metadata.json, 28 *.ndjson
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── THIRD_PARTY_NOTICES.txt    attributions for the terminologies the output uses
├── _cache_manifest.json
└── simulator.log
```

`fhir_r4/` follows FHIR R4 Bulk Data Access (one NDJSON file per resource type): AllergyIntolerance, CareTeam, ClinicalImpression, Composition, Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport, DocumentReference, Encounter, Endpoint, FamilyMemberHistory, ImagingStudy, Immunization, Location, MedicationAdministration, MedicationRequest, MedicationStatement, Observation, Organization, Patient, Practitioner, PractitionerRole, Procedure, RelatedPerson, ServiceRequest, Specimen. The set of files is whatever the cohort produced: list the directory rather than assume it. `summary/cohort-summary.json` holds the patient, condition and encounter counts of the build.

## Composition

As built by `clinosim dataset build jp-1000` at commit `43856c3c5`. The figures are re-checked at the release commit; the counts change with the version, so re-count on the version you use.

| | |
|---|---:|
| Patients in the output (catchment population 1000) | 529 (F 283, M 246) |
| CIF records (encounter episodes) | 2,101 |
| Encounters: outpatient / emergency / inpatient | 2,000 / 74 / 27 |
| Inpatient stays | 24 of 27 finished, mean 10.39 days |
| `clinosim eval -d` overall score | 100.0 (PASS) |
| Deaths (all / in hospital) | 5 / 1 |
| FHIR `Patient` / `Encounter` / `Condition` | 529 / 2,128 / 1,589 |
| FHIR `Observation` / `MedicationRequest` / `DiagnosticReport` | 36,497 / 4,466 / 5,394 |
| Narrative documents | 3,479 |
| Unpacked FHIR files | 156 MB |

**Narrative.** Template narratives only (Japanese); the preset contains no LLM-written text. `cif/narratives/current_version.txt` reads `template` and the narrative `manifest.json` has `"generator": "template"`.

## Known limitations

- Only persons with at least one record in the window are written, so there are fewer patients than the population, and the cohort skews towards people who seek care.
- The preset holds few inpatient stays and deaths (see the table), so rare outcomes cannot be studied.
- **Disease coverage.** The 27 inpatient stays of this build cover 11 of the 36 inpatient disease protocols; the preset does not reach the rare end of the disease list.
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
clinosim dataset build jp-1000 --output ./jp-1000      # about 2 to 3 min on the development machine; overwrites the directory if it exists
```

The same version and options give the same data, except the wall-clock metadata files (`fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`, `cif/metadata.json`, the narrative `manifest.json`). See [Reproducibility](../../docs/development/reproducibility.md). Releases do not attach dataset files: run `clinosim terminology fetch --country jp` and then `clinosim dataset build jp-1000`.

The JP presets need the Japanese terminologies (the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, the MHLW Japanese ICD-10 names and the medical procedure master), which are not bundled. Fetch them once ([Terminologies: obtaining and updating](../../docs/getting-started/terminologies.md)):

```bash
clinosim terminology fetch --country jp
```

Without them the build stops with an error that names this command.

## Terminology in the data

The output contains codes and display text from third-party terminologies: ICD-10 with the MHLW Japanese names, JLAC10 (日本臨床検査医学会), YJ drug codes and product names (厚生労働省 drug-price list), MEDIS-DC 標準病名マスター disease management numbers, 医科診療行為マスター procedure codes, the JP Core, JP-CLINS and jpfhir-terminology code systems, LOINC, SNOMED CT, CVX, HL7 terminology code systems, DICOM and JIS X 0401 prefecture codes. The MIT License covers clinosim's own code and data; the terminology content belongs to its owners. See [`NOTICE`](../../NOTICE) and [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md) for the owner, the edition and the page of each owner that states the terms of use. Anyone who uses, stores or redistributes this dataset is responsible for any licence they need for those codes and texts. This notice states facts about the data and is not legal advice.

## License

The MIT License covers clinosim's own code and data (see [Terminology in the data](#terminology-in-the-data) for the third-party terminology content). This dataset is fully **synthetic**: no real patient data, PHI or PII is involved. **Not intended for clinical use.**

## Citation

Cite the clinosim release you built, using [`CITATION.cff`](../../CITATION.cff) at the repository root, and state the preset name and the clinosim version.
