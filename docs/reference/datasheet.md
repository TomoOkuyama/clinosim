# Datasheet for the clinosim dataset presets

This is the datasheet of the four named presets `us-100`, `us-1000`, `jp-100` and `jp-1000`. It is organised as a datasheet is: motivation, composition, collection process, preprocessing, uses, known limitations, distribution and maintenance. It is shared by the four [dataset cards](datasets.md); a card adds what is specific to its preset. For how to use the data safely, read [Using the data](using-the-data.md); for what it is checked against, read [Validation and limitations](validation-and-limitations.md).

Every figure below was counted on builds of the four presets made with `clinosim dataset build` at commit `a347a8fd4`, by `scripts/dataset_figures.py`, which builds each preset and prints every figure on this page. The figures are re-checked at the release commit before each release, so a figure here can differ from what you get on a later version: a preset fixes its options, not its content, and the content changes with the clinosim version. Re-count on the version you use; every build writes `summary/cohort-summary.json` for that purpose.

## Motivation

**Why was the dataset created?** To give software and models something realistic to run on without real patient data. clinosim generates synthetic hospital records by forward simulation of a virtual population: each patient carries a hidden physiological state, and labs, vitals, medications and diagnoses are derived from it. The primary uses named by the project are training and testing data for medical AI and ML, EHR system testing and QA, clinical-research method development and educational case data ([README](../../README.md)). The presets are the small, named, reproducible slices of the generator's output.

**Who created it?** clinosim is an independent personal project, released under the MIT License, and is not an official product of any company or organisation (see the disclaimer on the [home page](../index.md)). The maintainer and contributors are listed in the repository.

## Composition

**What are the instances?** One preset is a directory with the CIF (clinosim intermediate format, one JSON record per encounter episode), the FHIR R4 export (one NDJSON file per resource type), the template narrative documents, a cohort summary and a catalogue of the codes used. A build of `us-100` holds these directories and files:

```
us-100/
├── cif/                      hospital.json, metadata.json, structural/patients/*.json,
│                             narratives/{current_version.txt, template/}
├── fhir_r4/                  manifest.json, _generator_metadata.json and 30 NDJSON files:
│                             AllergyIntolerance, CarePlan, CareTeam, Composition,
│                             Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport,
│                             DocumentReference, Encounter, Endpoint, FamilyMemberHistory, Goal,
│                             ImagingStudy, Immunization, Location, MedicationAdministration,
│                             MedicationDispense, MedicationRequest, Observation, Organization,
│                             Patient, Practitioner, PractitionerRole, Procedure, Provenance,
│                             RelatedPerson, ServiceRequest, Specimen
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── THIRD_PARTY_NOTICES.txt   attributions for the terminologies the output uses
├── _cache_manifest.json
└── simulator.log
```

`jp-100`, `jp-1000` and `us-1000` have the same layout, except that the JP presets have no `CarePlan`, `Goal`, `MedicationDispense` or `Provenance` file (the US builds write them). `MedicationStatement.ndjson` appears when the cohort contains such a resource (the two 1000-patient builds do), and `QuestionnaireResponse.ndjson` appears in the `us-1000` build. The builds hold 30 (`us-100`), 33 (`us-1000`), 27 (`jp-100`) and 28 (`jp-1000`) NDJSON files; the set of NDJSON files is whatever the cohort produced, so list the directory rather than assume it.

**How many instances are there?** The preset names state the population (the size of the sampled catchment). The output holds the persons with at least one record in the window, so the patient counts are lower:

| | `us-100` | `jp-100` | `us-1000` | `jp-1000` |
|---|---:|---:|---:|---:|
| Window | 2026-01-01 to 2026-03-31 | 2026-01-01 to 2026-03-31 | 2026-01-01 to 2026-06-30 | 2026-01-01 to 2026-06-30 |
| Patients in the output | 50 (F 27, M 23) | 38 (F 21, M 17) | 670 (F 344, M 326) | 529 (F 283, M 246) |
| CIF records (encounter episodes) | 84 | 127 | 1,773 | 2,101 |
| Encounters: outpatient / emergency / inpatient | 76 / 8 / 0 | 122 / 3 / 2 | 1,559 / 188 / 26 | 2,000 / 74 / 27 |
| Finished inpatient stays; mean length of stay | none (no stay) | 2 of 2; 9.33 days | 26 of 26; 7.37 days | 24 of 27; 10.39 days |
| Deaths (all; in hospital) | 1; 0 | 0; 0 | 4; 1 | 5; 1 |
| FHIR `Patient` | 50 | 38 | 670 | 529 |
| FHIR `Encounter` | 84 | 129 | 1,797 | 2,128 |
| FHIR `Condition` | 138 | 131 | 1,889 | 1,589 |
| FHIR `Observation` | 1,056 | 1,890 | 40,251 | 36,497 |
| FHIR `MedicationRequest` | 162 | 271 | 3,486 | 4,465 |
| FHIR `DiagnosticReport` | 114 | 346 | 4,983 | 5,394 |
| Narrative documents (template) | 92 (en) | 212 (ja) | 2,806 (en) | 3,479 (ja) |
| Size of the FHIR files, unpacked | 7.9 MB | 9.3 MB | 218 MB | 156 MB |

The counts of one preset move between versions, because a fix or a new model can change which people and events the same seed produces. A 100-patient preset is a smoke-test fixture, not a sample from which to estimate a rate. The FHIR `Encounter` count can exceed the CIF record count (for example the emergency phase of an admission through the emergency department is an `Encounter` of its own: `jp-100` has 3 emergency CIF records and 5 `EMER` encounters).

**What do the instances contain?** Demographics, encounters (outpatient, emergency, inpatient), diagnoses, laboratory results and vital signs, medication orders and administrations, procedures, imaging studies, immunisations, allergies, family history, coverage, hospital staff and locations, and clinical documents (admission notes, progress notes, discharge summaries, outpatient notes, nursing notes). The generator defines 36 inpatient disease protocols and 48 emergency and outpatient conditions (`clinosim list-diseases`). Chronic diseases and cancers are modelled as patient state. The inpatient stays of the `us-1000` build (26) cover 9 of the 36 inpatient protocols, and those of the `jp-1000` build (27) cover 11 (the two 100-patient builds cover 0 and 3); the presets do not reach the rare end of the disease list.

**Is there a label or target?** No label is attached. The CIF holds the generator's hidden truth (`condition_event.ground_truth_diseases` and the physiological state), which can serve as a label; the FHIR export does not. See [Ground truth and observed data](using-the-data.md#ground-truth-and-observed-data).

**Is any information missing?** Yes, by design: a stay still open on the end date has no discharge; results that would fall after the end date are not emitted; persons with no record in the window are absent. See [Time](using-the-data.md#time).

**Does the data contain real people?** No. Every record is generated. clinosim does not ingest, reference or reproduce any real patient data, PHI or PII. Identifier-shaped values (medical record numbers, SSN-shaped numbers in the 900-999 area range for US, names, addresses, phone numbers) are generated; see [Identifiers](using-the-data.md#identifiers).

**Narrative type and language.** All four presets carry **template** narratives (deterministic text produced by Python templates; the narrative `manifest.json` has `"generator": "template"`): English for `us-100` and `us-1000`, Japanese for `jp-100` and `jp-1000`. No preset contains LLM-written text. See [Narrative provenance](using-the-data.md#narrative-provenance).

## Collection process

**How was the data generated?** By `clinosim dataset build <name>`, a wrapper over `clinosim simulate --country <US|JP> --population <N> --seed 42 --start <date> --end <date> --format fhir` with the options in `datasets/<name>/spec.yaml`. The pipeline samples a population from the country's demographics file, simulates each person's years with chronic-disease and acute-event models, runs an encounter (ED, outpatient or inpatient with a daily loop) when a person seeks care, derives orders, results and documents from the hidden state, and exports the CIF to FHIR. The walk-through is in [Data generation walkthrough](../design-guides/data-generation-walkthrough.md). Parameters (prevalence, incidence, reference ranges, regimens, code tables) are YAML files with their sources; see [Validation and limitations](validation-and-limitations.md#what-the-parameters-come-from).

**Is the build deterministic?** The same version and options give the same data (seed 42 and the dates in the spec). See [Determinism](using-the-data.md#determinism-what-the-same-data-means).

**Over what time frame?** The simulated window is 3 months (`-100` presets) or 6 months (`-1000` presets) starting 2026-01-01. The dates are simulated dates, not collection dates; the generator has not observed any real period.

**Were there ethical reviews or consent processes?** Not applicable: no human subjects or real records are involved.

## Preprocessing, cleaning and labelling

No raw data is cleaned: there is none. The FHIR export is derived from the CIF by the output module, and JP output follows JP Core profiles. The JP presets are built **with the Japanese terminologies that `clinosim terminology fetch --country jp` installs** (the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, the MHLW Japanese ICD-10 names and the medical procedure master), so a JP laboratory Observation carries the 17-digit JLAC10 code of the JP-CLINS CoreLabo code system, or the JP-CLINS uncoded code where no JLAC10 code applies, together with the JP-CLINS local code; it carries no LOINC code (blood groups are the exception). `clinosim eval -d` on a `jp-100` build made with the packages passes the JP-CLINS laboratory axis for 366 of 366 laboratory Observations (and a `jp-1000` build for 6,926 of 6,926; counted at commit `a347a8fd4`). See [Evaluation](../eval.md) and [JP-CLINS](../jp-clins.md).

## Uses

**Intended uses.**

- Smoke tests, integration tests and demos of software that reads FHIR R4 or the CIF (loaders, FHIR servers, ETL, analytics pipelines).
- Developing and debugging data pipelines and model code before real data is available.
- Teaching and tutorials on EHR structure and FHIR.
- Prototyping research methods, with the circularity warnings in [Using the data](using-the-data.md#label-leakage-and-circularity).

**Uses out of scope.**

- Any clinical, diagnostic, therapeutic or care decision. The output is not intended for clinical use.
- Estimating the frequency of a disease, outcome or treatment in a real population. The presets are not an epidemiological dataset.
- Reporting model performance as evidence of clinical value. Labs are generated from the same state as the diagnoses, so performance measured on the data is performance on the generator's rules.
- Auditing the fairness of a model or a health system. Demographic attributes follow the locale tables; the data makes no claim about disparities in real care.
- Studying rare diseases or rare events with the presets. See the counts above.

## Known limitations and biases

The full list, with the sources of the calibration, is in [Validation and limitations](validation-and-limitations.md). In short:

- **Care-seeking skew.** The sampled population follows the national census; the emitted patients are those who seek care, so the cohort is older and sicker than the census by design (the locale files state the target as a hospital catchment).
- **One simulated hospital** per preset (hospital scale `medium`), with its own staff roster and locations.
- **Small numbers.** 26 to 27 inpatient stays and 4 to 5 deaths in the 1000-patient presets; no inpatient stay in `us-100` and 2 in `jp-100` (counts at commit `a347a8fd4`).
- **Diagnostic error is almost absent.** The recorded diagnosis equals the generator's truth in all but one of the 3,874 records of the two 1000-patient builds (the exception is in `us-1000`).
- **Template text.** Narratives are template-generated and consistent with the structured data by construction, so they are not a substitute for real clinical prose when training text models.
- **Open known issues.** Known data-quality gaps are tracked as GitHub issues; the links are in [Validation and limitations](validation-and-limitations.md#known-limitations).

## Distribution

**How is it distributed?** The data is not distributed as files. Releases attach only the Python package (sdist and wheel). The presets carry codes and display texts that other organisations own and that clinosim does not bundle, so each user generates the data after `clinosim terminology fetch --country us|jp`, with `clinosim dataset build <name> --output <dir>` (`--output` is overwritten if it exists), under any licence the content owner requires. A build writes one directory named after the preset.

**License.** The MIT License covers clinosim's own code and data (see `LICENSE`).

**Third-party terminologies.** The output contains codes and display text from third-party terminologies that belong to their owners; the MIT License does not extend to them. The terminologies that appear in the output are:

- US presets: ICD-10-CM (CDC / NCHS), LOINC (Regenstrief Institute), SNOMED CT (SNOMED International; the displays come from the Global Patient Set), RxNorm (US National Library of Medicine), CPT (American Medical Association), CVX (CDC), HL7 terminology code systems, DICOM (NEMA), CDC race and ethnicity codes (OMB categories).
- JP presets: ICD-10 with the MHLW Japanese names (WHO ICD-10, 厚生労働省), JLAC10 (日本臨床検査医学会), YJ drug codes and product names (厚生労働省 drug-price list; most vaccines carry their name as text only), MEDIS-DC 標準病名マスター disease management numbers, 医科診療行為マスター procedure codes (社会保険診療報酬支払基金), the JP Core, JP-CLINS and jpfhir-terminology code systems, LOINC, SNOMED CT, CVX, HL7 terminology code systems, DICOM, JIS X 0401 prefecture codes.

The owner, the edition and the files in which clinosim carries each terminology are listed in [`NOTICE`](../../NOTICE) and [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md); the page of each owner states the terms of its content. Anyone who uses, stores or redistributes a dataset is responsible for any licence they need for those codes and texts. This notice states facts about the data; it is not legal advice.

**Citation.** Cite the clinosim release you built; `CITATION.cff` at the repository root gives the reference text.

## Terminology editions

The presets are built with the editions that `clinosim/codes/sources.yaml` (the manifest) names; `clinosim terminology status` prints the same list for the version you installed, and it is the reference when this table and your installation differ. The table was read from the manifest at commit `88324541b`:

| Preset | Terminology | Edition |
|---|---|---|
| US | ICD-10-CM (CDC / NCHS) | FY2027 |
| US | RxNorm | 2026-12-07 |
| US | CPT | 2024 |
| US | CVX | 2026-09-10 |
| US | OMB race and ethnicity categories | 2024 |
| US | SNOMED CT Global Patient Set | 20260101 |
| JP | ICD-10 with the MHLW Japanese names (fetched) | 2013 |
| JP | YJ drug price list (MHLW; the owner's files, bundled unmodified) | 2026-12-15 |
| JP | MEDIS-DC 標準病名マスター | disease management numbers only (two codes, no names) |
| JP | 医科診療行為マスター (fetched; the latest file the owner publishes) | 20261201 at this release |
| JP | JP-CLINS (fetched) | 1.13.0 |
| JP | jpfhir-terminology (fetched; carries JLAC10, the 17-digit CodeSystems) | 2.2608.0 |
| JP | JP Core (fetched) | 1.2.0 |
| JP | JP-eCheckup (fetched) | 1.7.0 |
| JP | JIS X 0401 prefecture codes | 2010 |
| US and JP | LOINC | 2.83 |
| US and JP | HL7 Terminology (THO) | 7.5.0 |
| JP | WHO ICD-10 English titles (fetched) | 2019 |
| US and JP | UCUM | 2.1 |

The Global Patient Set is the source of the US SNOMED CT displays; a user who holds a SNOMED CT licence can install their own release, and the build records the edition it used in `THIRD_PARTY_NOTICES.txt`. How to obtain the fetched packages and how to move to a newer edition: [Terminologies: obtaining and updating](../getting-started/terminologies.md). The four JP packages (JP-CLINS, jpfhir-terminology, JP Core, JP-eCheckup), the Japanese ICD-10 names, the WHO ICD-10 titles and the medical procedure master are not redistributed with clinosim or with the datasets; the same fetch installs them.

## Maintenance

**Who maintains it?** The clinosim maintainers, through the GitHub repository. Report a problem as an issue; the severity scale is in [Issue severity](../development/issue-severity.md).

**Will it be updated?** The presets are not distributed as files; each release changes what the options above produce. A release's data can differ from the previous release's (see [what a release means for your data](../getting-started/versioning.md#what-a-release-means-for-your-data)), so pin the tag.

**How do I know which version I have?** `cif/metadata.json` (`clinosim_version`, `cif_schema_version` where present) and `fhir_r4/_generator_metadata.json` (version, git commit). `_generator_metadata.json` records the commit under `git.commit` and `git.dirty`; `"dirty": true` means the build tree had uncommitted changes when it ran, so the version alone does not identify the code.
