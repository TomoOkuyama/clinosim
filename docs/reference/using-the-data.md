# Using the data: a guide for ML and data-science users

This page is for people who train, evaluate or test software on clinosim output. It says which fields are the generator's hidden truth and which are what a hospital would record, where labels leak, how to split, what "the same data" means, how time and identifiers work, and how to load the files. The dataset-level description is in the [Datasheet](datasheet.md); what the data is and is not calibrated to is in [Validation and limitations](validation-and-limitations.md).

Every number on this page was counted on builds of the `us-100`, `jp-100`, `us-1000` and `jp-1000` presets at commit `8d1595bef`, or comes from the code and docs it links to; a sentence that names another commit was counted or checked there. The figures are re-checked at the release commit before each release, and they can differ on another version. Small presets are noisy: re-run the commands on your own build before relying on a count.

## Ground truth and observed data

A clinosim record has two layers. The **hidden truth** is what the generator sampled and simulated. The **observed record** is what a hospital information system would hold after the simulated clinicians acted on that truth.

| Layer | Where | Fields |
|---|---|---|
| Hidden truth | CIF only | `condition_event` (`condition_type`, `ground_truth_diseases`, `symptom_pattern`, `state_impacts`, `presenting_symptoms`); `physiological_states` (a time series of the hidden physiological state of an inpatient stay); `clinical_diagnosis.diagnosis_correct`, `missed_diagnoses`, `overcalled_diagnoses`; the patient's `physiological_profile` and the `severity_score` of each chronic condition |
| Observed record | CIF and FHIR | `lab_results`, `vital_signs`, `orders`, `procedures`, `documents`, `medication_administrations`, the diagnosis codes in `clinical_diagnosis` (`admission_diagnosis_code`, `discharge_diagnosis_code`, `working_diagnoses`), and every FHIR resource |

The hidden fields are written to the CIF (`cif/structural/patients/*.json`) for validation and debugging. The FHIR export does not contain them: none of the field names `inflammation_level`, `ground_truth`, `diagnosis_correct`, `severity_score` or `immune_reactivity` occurs in any `fhir_r4/*.ndjson` file of the `us-1000` build. The types are defined in `clinosim/types/clinical.py` (`ConditionEvent`, `ClinicalDiagnosis`) and `clinosim/types/output.py` (`CIFPatientRecord`, whose comment marks `physiological_states` as hidden state "not exported to clinical formats").

Three things to know before you use the truth as a label:

- `ground_truth_diseases` is empty for a visit without an illness: 74 of the 1,772 records of the `us-1000` build, nearly all of them vaccination visits (`condition_type` is `vaccination_visit`), and one symptom without a cause (`unknown`). Otherwise what it holds depends on the encounter: the name of the disease protocol for inpatient and emergency encounters (`sepsis`, `urinary_tract_infection`, `viral_gastroenteritis`), and an ICD code for outpatient visits (the chronic condition followed up, for example `I10`, or `Z00.00` for a health screening). A stay can have more than one entry (`condition_type` is `mixed`). Map the entries to your own label set before you use them, and check `condition_type` (`known_disease`, `mixed`, `ed_visit`, `chronic_followup`, `post_discharge_followup`, `vaccination_visit`, `pregnancy_termination`, `unknown` in the `us-1000` build).
- The diagnosis the hospital records can differ from the truth, but rarely. `clinical_diagnosis.diagnosis_correct` is `true` in 1,771 of the 1,772 records of the `us-1000` build and in all 2,101 records of the `jp-1000` build. A model has almost no diagnostic error to learn from in these presets.
- `physiological_states` is written by the inpatient simulation only (the outpatient, emergency and perinatal record builders leave it empty): 26 of 26 inpatient records in `us-1000` carry it.

## Label leakage and circularity

The observed record states the diagnosis in several places, and the observed labs are produced from the same hidden state as the diagnosis. Both are properties of a simulator, and both inflate any score computed on the data.

- **Diagnosis codes are in the data.** `Condition.code` and `Encounter.reasonCode` carry the ICD code of the stay, and `Encounter.diagnosis` points to the `Condition`. The template narratives name the diagnosis too: an emergency-note assessment in the `us-100` build reads `ED diagnosis: Acute upper respiratory infection.`, and the assessments of the progress notes and the discharge diagnoses of the discharge summary of an inpatient stay carry the diagnosis name. If your label is a diagnosis, drop these fields (and the notes) from the features, or cut the features at a time before the diagnosis is recorded.
- **Labs follow the label by construction.** A lab value is derived from the hidden physiological state, and the disease sets that state. A classifier that predicts a disease from its labs recovers the generator's state-to-lab rules. A high score shows that the rules are learnable, not that the model would work on a real hospital's data.
- **The shipped benchmarks are circular.** [Prediction benchmarks](../benchmarks.md) define the `sepsis` and `aki` labels from the diagnosis (the rule is `"sepsis"` in `condition_event.ground_truth_diseases`, or an admission diagnosis code in the ICD list of the disease's protocol) and score a rule on the lactate or creatinine the same disease produced. On the `us-1000` build `clinosim benchmark sepsis` has `n=1772` and `prevalence=0.0034` (6 positive records); the AUROC of the `lactate > 2` rule is 0.9998. Read these as a check that the plumbing works, not as clinical evidence. The label is therefore the generator's own truth, and a feature set that holds the diagnosis codes or the notes sees the label source (the benchmark labels read `condition_event.ground_truth_diseases`, which the FHIR export does not carry).
- **Duplicated information across files.** `Composition`, `DocumentReference` and the CIF narratives carry the same facts as the structured resources. A multimodal model that sees the text and the codes sees the label twice.

## Splitting

Split by **patient**, never by row, resource or encounter. One patient has one CIF record per encounter episode: the `us-100` build holds 50 patients in 84 records. The chronic-condition list, the family history, the immunisations and the demographics repeat or carry over between a patient's records, so a row-level split leaks the patient.

- `Patient.id` (FHIR) and `patient.patient_id` (CIF) are the keys. Patients of one household share `patient.household_id` in the CIF (215 of 360 households in the `us-1000` build hold more than one patient); use it as the group when you want to keep relatives on one side of the split.
- For a temporal split, cut on an encounter's start time inside the generation window and keep every record of a patient on one side. Remember that the window is truncated at the snapshot (see [Time](#time)), so the most recent period holds fewer completed stays.
- A readmission record has `is_readmission: true` and the encounter key of the earlier stay in `prior_encounter_id`; keep both stays of such a pair together.

## Determinism: what "the same data" means

clinosim guarantees that the **same clinosim version with the same options gives the same data** (the same seed, population, country, start and end dates and knobs), on any machine. The contract and its checks are in [Reproducibility](../development/reproducibility.md) and the [determinism and RNG specification](../design-guides/determinism-and-rng-spec.md).

- A different version may give different data for the same options: a MINOR release can change the CIF, and a fix can move any patient's records. Pin the version in your experiment record. Every build carries it in `cif/metadata.json` (`clinosim_version`) and `fhir_r4/_generator_metadata.json` (`clinosim_version` and the git commit).
- Changing the population changes the patients: a patient of `--population 100` is not a patient of `--population 101`. Do not assume that a larger run contains a smaller one.
- Give the window explicitly. `clinosim simulate` defaults `--end` to **yesterday** and `--start` to one year before that, so a command without `--start` and `--end` gives different data tomorrow. The presets fix both dates in `datasets/<name>/spec.yaml`.
- Wall-clock metadata is expected to differ between runs: `fhir_r4/manifest.json`, `fhir_r4/_generator_metadata.json`, `cif/metadata.json` and the narrative `manifest.json`.
- Narratives written by an LLM provider are outside this contract: the contract covers the structural data and the template narratives. See [How to tell template text from LLM text](#narrative-provenance).
- The JP presets are built with the Japanese terminologies (the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, the MHLW Japanese ICD-10 names and the medical procedure master) and carry 17-digit JLAC10 laboratory codes. Fetch them once with `clinosim terminology fetch --country jp` ([Terminologies: obtaining and updating](../getting-started/terminologies.md)); the same clinosim version with the same editions gives the same bytes. Without them `clinosim dataset build jp-100` stops with an error that names this command.

## Time

- **The snapshot.** `--end` is the snapshot date, recorded as `snapshot_date` in `cif/metadata.json`. Nothing after it is generated. A result that would be reported after the snapshot is pending, not emitted (see the [encounter lifecycle specification](../design-guides/encounter-lifecycle-and-export-spec.md)).
- **Open stays.** An inpatient still in hospital on the snapshot date has no discharge: the FHIR `Encounter` has `status: in-progress` and no `period.end`. In the `jp-1000` build 3 of 27 inpatient stays are open (`cohort-summary.json`: `stays: 27`, `finished_stays: 24`); the `length_of_stay_days` summary counts finished stays only. Handle a missing `period.end` explicitly; do not drop it silently or fill it with the snapshot date without saying so.
- **History before the window.** Patients are simulated as people with a past. Chronic conditions carry onset dates before the window (the `us-100` `Condition` onsets run from 2012-01-08), and `Immunization` and `FamilyMemberHistory` reach back further (earliest immunisation in the `us-100` build: 1971-01-01). A feature that counts events "in the record" therefore mixes the window with the simulated past; compute features from dates.
- **Time zones.** JP FHIR timestamps carry `+09:00`. US FHIR timestamps end in `Z` and have the same clock digits as the CIF, which has no zone (`2026-03-04T10:12:00` in the CIF, `2026-03-04T10:12:00Z` in the FHIR for one `us-100` encounter). The US locale defines no time zone, so read US times as the simulated hospital's local clock, not as UTC instants.
- **Who is in the output.** `--population N` is the size of the sampled catchment population. Only persons with at least one record in the window are written, so the output has fewer patients than `N` (50 of 100 for `us-100`, 38 of 100 for `jp-100`) and skews towards people who seek care. Counts are in `summary/cohort-summary.json`.

## Identifiers

FHIR `Resource.id` values are opaque, deterministic and unique across the dataset (no duplicate id in any of the four builds). Most are `<prefix>-<12 hex digits>`, the first 12 hex digits of the SHA-256 of a structural key (`clinosim/modules/output/fhir_r4/lib/ids.py::derive_opaque_id`). The prefix names the resource kind, for example:

| Resource | `id` shape |
|---|---|
| Patient | `pt-<12hex>` |
| Encounter | `enc-<12hex>` |
| Condition | `cond-<12hex>` |
| Observation | `lab-<12hex>` (laboratory), `vs-<12hex>` (vital signs), `anthro-<12hex>` (height, weight, BMI), and a prefix per kind for the other observations, for example `sa-<12hex>`, `gcs-<12hex>`, `news2-<12hex>` and, in JP builds, `alcohol-<12hex>` |
| MedicationRequest | `mr-<12hex>`, `rxopd-<12hex>` (outpatient prescription), `rxdc-<12hex>` (discharge prescription) |
| Other resources | `dr-`, `imgrpt-`, `doc-`, `comp-`, `mar-`, `mdsp-`, `proc-`, `sr-`, `spec-`, `imm-`, `fmh-`, `cov-`, `rp-`, `careteam-`, `allergy-`, `ci-`, `goal-`, `imgst-`, `prov-` followed by 12 hex digits |
| Practitioner, PractitionerRole, Location, Organization | roster ids such as `DR-IM-001`, `role-NS-IM-001`, `loc-bed-...`, `dept-cardiology` (the same in every run of the same hospital configuration) |

The id says nothing you can parse. The readable key is kept on the resource as an `Identifier`, and it is the join key to the CIF:

| FHIR | `Identifier.system` | Value | CIF counterpart |
|---|---|---|---|
| Patient | `urn:clinosim:identifier:population-slug` | `POP-000013` | `patient.patient_id` |
| Encounter | `urn:clinosim:identifier:encounter-key` | `ENC-POP-000013-024018205846` | `encounters[0].encounter_id`, and the file name `cif/structural/patients/<key>.json` |

Other resources carry a `urn:clinosim:identifier:<kind>-key` identifier with their structural key. The identifier values (`POP-...`, `ENC-...`) restart from the same numbering in every run, so they are unique inside one dataset only: never use them as a key across datasets or seeds.

The Patient resource also carries identifiers that look like real ones: a medical record number and, for US, an SSN-shaped value generated from the patient key in the 900-999 area range, which `clinosim/modules/output/fhir_r4/demographics/patient.py` documents as an area that is never issued. Names, addresses and phone numbers are drawn from locale data files. Treat all of them as synthetic and do not use them as features.

## Load the data

The recipe below reads a built preset with pandas, joins `Observation` to `Encounter` and `Patient`, and keeps numeric LOINC-coded values. It was run on the `us-100` build (output: 50 patients, 84 encounters, 1,056 observations, 603 joined rows; no encounter without `period.end`).

```python
from pathlib import Path

import pandas as pd

root = Path("./us-100/fhir_r4")  # a directory built by `clinosim dataset build us-100 --output ./us-100`


def load(resource_type: str) -> pd.DataFrame:
    # One FHIR resource per line.
    return pd.read_json(root / f"{resource_type}.ndjson", lines=True, dtype=False)


def ref_id(series: pd.Series) -> pd.Series:
    # {"reference": "Patient/pt-0123456789ab"} -> "pt-0123456789ab"
    return series.map(lambda r: r["reference"].split("/", 1)[1] if isinstance(r, dict) else None)


patients = load("Patient").assign(patient_id=lambda d: d["id"])
encounters = load("Encounter")
encounters = encounters.assign(
    encounter_id=encounters["id"],
    patient_id=ref_id(encounters["subject"]),
    encounter_class=encounters["class"].map(lambda c: c["code"]),
    start=pd.to_datetime(encounters["period"].map(lambda p: p.get("start")), utc=True),
    end=pd.to_datetime(encounters["period"].map(lambda p: p.get("end")), utc=True),  # NaT for an open stay
)
observations = load("Observation")
observations = observations.assign(
    patient_id=ref_id(observations["subject"]),
    encounter_id=ref_id(observations["encounter"]),
    loinc=observations["code"].map(
        lambda c: next((x["code"] for x in c.get("coding", []) if x.get("system") == "http://loinc.org"), None)
    ),
    value=observations["valueQuantity"].map(lambda q: q.get("value") if isinstance(q, dict) else None),
    unit=observations["valueQuantity"].map(lambda q: q.get("unit") if isinstance(q, dict) else None),
)

table = (
    observations.dropna(subset=["loinc", "value", "encounter_id"])
    .merge(encounters[["encounter_id", "encounter_class", "start", "end"]], on="encounter_id")
    .merge(patients[["patient_id", "gender", "birthDate"]], on="patient_id")
)
print(table[["patient_id", "encounter_class", "loinc", "value", "unit", "gender"]].head())
print(encounters["end"].isna().sum(), "encounters without period.end")
```

To attach the hidden truth to FHIR rows, read the CIF record of the encounter (`cif/structural/patients/<encounter-key>.json`, where the key is the `encounter-key` identifier of the `Encounter`) and keep `condition_event.ground_truth_diseases`. JP laboratory results are coded with the JP-CLINS and JLAC10 code systems, so in a JP build the column `loinc` is filled only for the observations that keep a LOINC code (body measurements, scores, fluid balance, blood group); read the `system` and `code` of the laboratory codings instead.

## Narrative provenance

A dataset's narrative text is either template text or LLM text, and most FHIR resources do not say which. The release presets use template text only: `cif/narratives/current_version.txt` reads `template`, the narrative manifest `cif/narratives/template/manifest.json` has `"generator": "template"` and `languages_used` of `["en"]` (US) or `["ja"]` (JP). (The `llm_mode` key of `cif/metadata.json` is the mode of the LLM judgment feature and is `none` in the presets; it does not describe the narrative text, so read the narrative manifest.)

For a version written by an LLM provider, the full evidence is in the CIF:

- the narrative `manifest.json` of the version: `generator` (`template`, or `llm-<provider>`, for example `llm-mock`), `generator_config` (`provider`, `mode`), and in `llm_cost_report` the counts `generator_llm_docs` and `generator_fallback_docs` (documents that fell back to template text);
- each document file: `narrative.generator` and `narrative.generator_metadata`.

In the FHIR export, a `DocumentReference` whose text a language model wrote carries `meta.tag` with system `urn:clinosim:narrative-generator` and the code `llm-<provider>`; template documents (a fallback included) and `Composition` resources carry no tag. `_generator_metadata.json` names the exported narrative version in its `narrative` object (`version`, `generator`, `provider`, `mode`, `models`); its `cif_metadata.llm_mode` does not describe the narrative text (see [Clinical documents](../clinical_documents.md#provenance)). Keep the CIF `narratives/` directory with the FHIR files, and record the narrative version id in your experiment notes. See [LLM integration](llm-integration.md).

## CIF schema version and release compatibility

`cif/metadata.json` carries `cif_schema_version` (an integer, `1` in the current tree), which changes only when a reader written for the previous shape would misread a file. A dataset written before the key was introduced does not carry it; read an absent key as unknown. The record fields are listed in [Output formats](output-formats.md#cif-record-fields).

What a release number means for the data is set out in [Versioning and releases](../getting-started/versioning.md#what-a-release-means-for-your-data).

## Related pages

- [Datasheet](datasheet.md): motivation, composition, uses and maintenance of the presets
- [Validation and limitations](validation-and-limitations.md): what the data is checked against, and what it is not
- [Output formats](output-formats.md), [Datasets](datasets.md), [Evaluation](../eval.md)
