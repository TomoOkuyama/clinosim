---
license: mit
task_categories:
  - other
tags:
  - synthetic-ehr
  - fhir-r4
  - healthcare
  - clinical-data
  - medical-ai
pretty_name: clinosim US-1000
size_categories:
  - 1K<n<10K
language:
  - en
---

# clinosim US-1000

Synthetic US hospital EHR data: a catchment population of **1000** over **6 months** (2026-01-01 to 2026-06-30), generated with [clinosim](https://github.com/TomoOkuyama/clinosim) at seed 42. Sized for pipeline and model development: a few hundred to a thousand patients, built in about 3 minutes. It is not large enough for rare diseases or rare events.

Read first: the shared [datasheet](../../docs/reference/datasheet.md), [Using the data](../../docs/reference/using-the-data.md) (ground truth versus observed fields, label leakage, splits, time, identifiers, a loading recipe) and [Validation and limitations](../../docs/reference/validation-and-limitations.md).

## Intended and out-of-scope uses

Intended: smoke tests, integration tests and demos of software that reads FHIR R4 or the CIF; developing pipelines and model code; teaching; prototyping methods (mind the circularity described in [Using the data](../../docs/reference/using-the-data.md#label-leakage-and-circularity)).

Out of scope: any clinical, diagnostic, therapeutic or care decision; estimating the frequency of a disease or outcome in a real population; reporting model performance as evidence of clinical value; auditing the fairness of a model or health system. The output is **not intended for clinical use**.

## Contents

The directory a build writes (the folder `us-1000/`):

```
us-1000/
├── cif/                       hospital.json, metadata.json, structural/patients/*.json,
│                              narratives/{current_version.txt, template/}
├── fhir_r4/                   manifest.json, _generator_metadata.json, 33 *.ndjson
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── THIRD_PARTY_NOTICES.txt    attributions for the terminologies the output uses
├── _cache_manifest.json
└── simulator.log
```

`fhir_r4/` follows FHIR R4 Bulk Data Access (one NDJSON file per resource type): AllergyIntolerance, CarePlan, CareTeam, ClinicalImpression, Composition, Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport, DocumentReference, Encounter, Endpoint, FamilyMemberHistory, Goal, ImagingStudy, Immunization, Location, MedicationAdministration, MedicationDispense, MedicationRequest, Observation, Organization, Patient, Practitioner, PractitionerRole, Procedure, Provenance, QuestionnaireResponse, RelatedPerson, ServiceRequest, Specimen, MedicationStatement. The set of files is whatever the cohort produced: list the directory rather than assume it. `summary/cohort-summary.json` holds the patient, condition and encounter counts of the build.

## Composition

As built by `clinosim dataset build us-1000` at commit `e4815954c` (clinosim 0.7.5 in development). The figures are re-checked at the release commit; the counts change with the version, so re-count on the version you use.

| | |
|---|---:|
| Patients in the output (catchment population 1000) | 680 (F 351, M 329) |
| CIF records (encounter episodes) | 2,519 |
| Encounters: outpatient / emergency / inpatient | 2,336 / 189 / 28 |
| Inpatient stays | 28 of 28 finished, mean 5.66 days |
| `clinosim eval -d` overall score | 93.5 (WARN) |
| Deaths (all / in hospital) | 4 / 3 |
| FHIR `Patient` / `Encounter` / `Condition` | 680 / 2,580 / 2,085 |
| FHIR `Observation` / `MedicationRequest` / `DiagnosticReport` | 43,505 / 5,924 / 6,677 |
| Narrative documents | 3,473 |
| Unpacked FHIR files | 256 MB |

**Narrative.** Template narratives only (English); the preset contains no LLM-written text. `cif/narratives/current_version.txt` reads `template` and the narrative `manifest.json` has `"generator": "template"`.

## Known limitations

- Only persons with at least one record in the window are written, so there are fewer patients than the population, and the cohort skews towards people who seek care.
- The preset holds few inpatient stays and deaths (see the table), so rare outcomes cannot be studied.
- **Disease coverage.** The 28 inpatient stays of this build cover 16 of the 36 inpatient disease protocols; the preset does not reach the rare end of the disease list.
- The recorded diagnosis equals the generator's truth in nearly every record, so the data does not model diagnostic error.
- A stay still open on 2026-06-30 has no discharge (`period.end` is absent in FHIR).
- The dataset is not an epidemiological dataset; see [Validation and limitations](../../docs/reference/validation-and-limitations.md).

## Build parameters

| Field | Value |
|---|---|
| Country | US |
| Population | 1000 |
| Seed | 42 |
| Start date | 2026-01-01 |
| End date | 2026-06-30 |
| Format | FHIR R4 Bulk NDJSON |

## How to build

```bash
pip install clinosim
clinosim dataset build us-1000 --output ./us-1000      # about 3 min on the development machine; overwrites the directory if it exists
```

The same version and options give the same data, except the wall-clock metadata files (`fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`, `cif/metadata.json`, the narrative `manifest.json`). See [Reproducibility](../../docs/development/reproducibility.md). Releases do not attach dataset files: run `clinosim dataset build us-1000`; a US preset needs nothing downloaded first.

## Terminology in the data

The output contains codes and display text from third-party terminologies: ICD-10-CM (CMS / NCHS), LOINC (Regenstrief Institute), SNOMED CT (SNOMED International), RxNorm (US National Library of Medicine), CPT (American Medical Association), CVX (CDC), HL7 terminology code systems, DICOM (NEMA) and the CDC race and ethnicity codes. The MIT License covers clinosim's own code and data; the terminology content belongs to its owners. See [`NOTICE`](../../NOTICE) and [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md) for the owner, the edition and the page of each owner that states the terms of use. Anyone who uses, stores or redistributes this dataset is responsible for any licence they need for those codes and texts. This notice states facts about the data and is not legal advice.

## License

The MIT License covers clinosim's own code and data (see [Terminology in the data](#terminology-in-the-data) for the third-party terminology content). This dataset is fully **synthetic**: no real patient data, PHI or PII is involved. **Not intended for clinical use.**

## Citation

Cite the clinosim release you built, using [`CITATION.cff`](../../CITATION.cff) at the repository root, and state the preset name and the clinosim version.
