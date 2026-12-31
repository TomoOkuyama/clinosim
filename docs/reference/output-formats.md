# Output Formats

### CIF (Clinosim Intermediate Format)

```
output/cif/
├── metadata.json                             # Generation info, snapshot_date, total_patients, total_records, pointers to summary/ and catalog/
├── hospital.json                             # Staff roster + hospital config
├── structural/                               # Stage 1 output (immutable)
│   └── patients/
│       └── ENC-POP-<person-6d>-<enc-12d>.json # One file per encounter (6-digit person + 12-digit encounter)
└── narratives/                               # Stage 2 output (re-runnable)
    ├── current_version.txt                   # Pointer to the latest version id
    ├── <version_id>/
    │   ├── manifest.json                     # LLM config, model, cost report, counts
    │   └── documents/
    │       └── ENC-POP-<person-6d>-<enc-12d>/
    │           ├── doc-<encounter_id>-01.json        # one file per document, numbered in order
    │           ├── doc-<encounter_id>-02-day.json    # nursing shift notes carry -day / -evening / -night
    │           └── doc-<encounter_id>-03-pn.json     # procedure notes carry -pn
    └── <another_version_id>/                 # multiple versions coexist
        └── ...
```

- `metadata.json` counts `total_patients` (distinct patients) and `total_records` (the files under `structural/patients/`; a patient has one file per encounter episode, so `total_patients <= total_records`). It also holds the pointers `cohort_summary` ([Cohort summary](#cohort-summary)) and, after an FHIR export, `used_codes_catalog`. The earlier `total_patients_generated` field, which counted records, is removed.
- `structural/` is the **immutable intermediate format** of the simulation. All structural FHIR/CSV resources derive from this.
- `narratives/<version>/documents/` is the **narrative layer** — one JSON per clinical document (its type is not in the file name or in the file: it is the `task_type` of the document stub with the same `document_id` in the structural record, `ClinicalDocument` in `clinosim/types/clinical.py`). Each file holds the `document_id`, the `encounter_id` and a `narrative` object: the section texts (`sections`) or the plain text (`text`), the `generator` that wrote them (`template`, `llm` or `template_fallback`), `generator_metadata`, `generated_at` and the `facts_used` (see [Clinical documents](../clinical_documents.md#provenance)). The LOINC code and the other FHIR fields are taken from that stub at export.
- Multiple narrative versions can coexist: e.g. `template_v1`, `ollama_en_v1`, `bedrock_sonnet_en_v1` — all generated from the same structural CIF.

#### CIF metadata

`cif/metadata.json` holds `clinosim_version`, `cif_schema_version`, `generation_datetime`, `random_seed`, `country`, `hospital_scale`, `simulation_period_start`, `simulation_period_end`, `snapshot_date`, `total_patients`, `total_records`, `llm_mode` and the pointers `cohort_summary` and `used_codes_catalog` (the dataclass is `CIFMetadata` in `clinosim/types/output.py`).

`cif_schema_version` is an integer (`4` in the current tree) that says which shape of record the CIF files hold. It is independent of `clinosim_version`, and it changes only when a reader written for the previous shape would misread a file (a field removed, renamed or changed in meaning); adding an optional field does not change it. A dataset written before the key existed has no `cif_schema_version`: read an absent key as unknown (the v0.7.5 dataset tarballs have none). The rule and the guard test are in `clinosim/modules/output/SPEC.md`, "CIF schema version".

#### CIF record fields

Each file under `structural/patients/` is one `CIFPatientRecord` (one encounter episode of one patient). Top-level fields, as written by the current tree:

| Field | Content | Layer |
|---|---|---|
| `patient` | demographics, address, contact, identity and insurance enrollments, chronic conditions, allergies, current and baseline medications, smoking and alcohol status, `household_id`, `longitudinal_history`; also `physiological_profile` and `baseline_vitals` | observed, except `physiological_profile` and the `severity_score` of each chronic condition (hidden) |
| `encounters` | encounter id, episode id, type (`outpatient`, `emergency`, `inpatient`), status, department, staff ids, admission and discharge times, ward and bed, triage data, disposition, severity, clinical-course archetype | observed |
| `orders`, `lab_results`, `vital_signs`, `microbiology` | orders and their results, vital-sign sets, culture results | observed |
| `medication_administrations`, `intake_output_records`, `adl_assessments`, `nursing_risk_assessments`, `procedures`, `rehab_sessions` | the inpatient care record | observed |
| `documents` | clinical document stubs; the text lives in `narratives/` | observed |
| `immunizations`, `family_history`, `home_medications_at_admission`, `discharge_prescription`, `code_status`, `care_level` | history and discharge data | observed |
| `clinical_diagnosis` | `admission_diagnosis_code`, `discharge_diagnosis_code`, `working_diagnoses`, secondary and external-cause codes | observed |
| `clinical_diagnosis.diagnosis_correct`, `missed_diagnoses`, `overcalled_diagnoses` | whether the recorded diagnosis matches the truth | hidden |
| `condition_event` | `condition_type`, `ground_truth_diseases`, `symptom_pattern`, `state_impacts`, `presenting_symptoms`, visit type | hidden truth |
| `physiological_states` | time series of the hidden physiological state (inpatient records) | hidden truth |
| `icu_transferred`, `icu_transferred_day`, `icu_discharge_day`, `airway_declined`, `deceased`, `death_day`, `is_readmission`, `prior_encounter_id`, `readmission_number` | stay course | observed |
| `complications_occurred`, `extensions` | complications of the stay; opt-in module data (`device`, `clinical_impressions`) | observed |

"Hidden" fields are for validation and debugging and are not exported to FHIR. How to use them, and the leakage risks, are in [Using the data](using-the-data.md#ground-truth-and-observed-data).

### FHIR R4 — Bulk Data Export NDJSON Format

Compliant with [HL7 FHIR Bulk Data Access](https://hl7.org/fhir/uv/bulkdata/):

```
output/fhir_r4/
├── manifest.json                    # Bulk Data manifest (transactionTime, output[])
├── Patient.ndjson                   # 1 patient per line
├── Encounter.ndjson                 # 1 encounter per line
├── Observation.ndjson               # labs + vitals + AVPU + O2 + microbiology + nursing scores
│                                    #   (NEWS2/GCS/Braden/Morse) + social history (occupation,
│                                    #   smoking, alcohol, JP 要介護度) + code status (LOINC/SNOMED)
├── ServiceRequest.ndjson            # Lab orders (panel-aware: 1 SR per CBC/BMP/LFT/etc; stand-alone orders 1 SR each)
│                                    # + Imaging orders (1 SR per imaging Order, SNOMED 363679005 + v2-0074 RAD)
├── ImagingStudy.ndjson              # Radiology studies (urn:dicom:uid, DCM modality, multi-series)
├── Endpoint.ndjson                  # WADO-RS URL placeholder per ImagingStudy (future PACS / image-gen AI integration)
├── DiagnosticReport.ndjson          # Lab panel reports (CBC/BMP/LFT/Lipid/Coag/UA/ABG, LOINC) + microbiology culture reports (+ Specimen)
│                                    # + Radiology reports (findings + impression in text.div + conclusion)
├── Specimen.ndjson                  # Culture specimens (blood/urine/sputum/wound)
├── Condition.ndjson                 # Encounter dx + chronic conditions + HAI (CLABSI/CAUTI/VAP) (ICD-10-CM / ICD-10 / SNOMED dual)
├── FamilyMemberHistory.ndjson       # First-degree-relative disease history (v3-RoleCode + ICD)
├── Immunization.ndjson              # Adult vaccine history (CVX; US/JP schedules)
├── Device.ndjson                    # ICU device records (CVC / indwelling catheter / ventilator; SNOMED CT)
├── DeviceUseStatement.ndjson        # Device usage periods (placement → removal; per ICU inpatient encounter)
├── MedicationRequest.ndjson         # Prescriptions (RxNorm / YJ)
├── MedicationAdministration.ndjson  # MAR records
├── Procedure.ndjson                 # Surgery + bedside procedures (CPT / K-code + SNOMED CT metadata)
├── DocumentReference.ndjson         # Clinical documents (only when a narrative version is provided)
├── Composition.ndjson               # Sectioned clinical documents (documents whose format is `composition`, e.g. H&P, discharge / nursing summaries, outpatient SOAP, ED note)
├── ClinicalImpression.ndjson        # Physician clinical impressions (one per CIF `clinical_impressions` record)
├── CareTeam.ndjson                  # 1 per encounter (attending physician + primary nurse)
├── Goal.ndjson                      # US only: treatment goals of chronic conditions (HbA1c, blood pressure, LDL; US Core Goal), one per patient and goal
├── CarePlan.ndjson                  # US only: assessment and plan of each chronic follow-up visit and discharge (US Core CarePlan)
├── QuestionnaireResponse.ndjson     # US only: the filled-in wellness-visit screening forms (social needs, PHQ-9, exercise; US Core QuestionnaireResponse); the Observations of the answers point back with `derivedFrom`
├── AllergyIntolerance.ndjson        # Patient-level (deduplicated)
├── Coverage.ndjson                  # Insurance enrollment (US payors; JP Core 被保険者番号/記号/番号/枝番 for JP)
├── MedicationDispense.ndjson        # US only (US Core 9.0.0 us-core-medicationdispense): the pharmacy fills of the take-home prescriptions (first fill and refills, or not picked up); a renewed MedicationRequest carries the patient-reported adherence extension
├── Provenance.ndjson                # US only (US Core 9.0.0 us-core-provenance): author, author role, author time and author organization of the clinical records; one per authoring act, targets by reference
├── Practitioner.ndjson              # Doctors, nurses, technicians
├── PractitionerRole.ndjson          # Specialty + organization + ward location
├── Organization.ndjson              # Hospital + departments + insurers (保険者, JP)
└── Location.ndjson                  # Wards + beds + operating rooms
```

Each line = 1 FHIR resource. `Resource.id` is unique across all resource types. Reference integrity is maintained.

Every export also writes `output/catalog/codes-used.ndjson` next to `fhir_r4/` (never inside it) — see [Used-codes catalog](#used-codes-catalog) — and every simulation writes `output/summary/cohort-summary.json` — see [Cohort summary](#cohort-summary).

`DocumentReference.ndjson` is emitted whenever `--narrative-version`
resolves to a version directory (default: `current`, backed by the
`current_version.txt` pointer that Stage 1's `TemplateNarrativePass`
maintains). Without any narrative version present the remaining
resource types are produced normally. `Coverage.ndjson` (+ insurer
`Organization`) is emitted for US always and for JP when insurance
is enabled (`--jp-insurance`, default on).

### Used-codes catalog

Every export also writes `catalog/codes-used.ndjson` next to `fhir_r4/` (never inside it) and records its path in `cif/metadata.json` as `used_codes_catalog`. It lists the codes the dataset's FHIR resources use, so a loader can check its master tables before reading the NDJSON. It is accumulated by the FHIR writer as each resource is emitted and written once at the end, so it always matches the data.

```
output/
├── cif/metadata.json     # "used_codes_catalog": "catalog/codes-used.ndjson"
├── fhir_r4/              # unchanged
└── catalog/
    └── codes-used.ndjson # one line per (kind, system, code[, route])
```

Each line has `kind`, `resource`, `element`, `system`, `code`, `display` (the emitted `coding.display`, `null` when absent), `text` (the concept text, when it differs), `count` (resources carrying the code at that element) and `patients` (distinct patients). Kinds and where they come from:

| kind | resource.element |
|---|---|
| `medication` | `MedicationRequest.medicationCodeableConcept`, `MedicationDispense.medicationCodeableConcept`, `MedicationAdministration.medicationCodeableConcept`; one line per route text (`dosageInstruction[0].route.text` of a request or dispense, `dosage.route.text` of an administration, `null` when absent) |
| `lab` / `vital-sign` / `nursing-score` / `observation` | `Observation.code` by category: laboratory / vital-signs / survey with an integer value / everything else (social history, blood type, ...) |
| `imaging` | `ImagingStudy.procedureCode` |
| `diagnosis` | `Condition.code`, and the diagnosis codes stated as a reason: `Encounter.reasonCode`, `Procedure.reasonCode`, `MedicationAdministration.reasonCode` (one line per code and element, as for every kind; the other `reasonCode` elements are `coded-element` lines) |
| `procedure` | `Procedure.code` |
| `document-type` | `DocumentReference.type` |
| `organism` | `valueCodeableConcept` of the culture-isolate `Observation` (a "no growth" result is not an organism) |
| `vaccine` | `Immunization.vaccineCode` |
| `allergen` | `AllergyIntolerance.code` |
| `order` | `ServiceRequest.code`; the request's `category` codes are the `categories` attribute, so lab, imaging and other orders can be told apart |
| `report` | `DiagnosticReport.code` |
| `encounter-class` / `encounter-type` / `admit-source` / `discharge-disposition` | `Encounter.class`, `Encounter.type`, `Encounter.hospitalization.admitSource`, `Encounter.hospitalization.dischargeDisposition` |
| `relationship` | `RelatedPerson.relationship` and `FamilyMemberHistory.relationship` (told apart by `resource`) |
| `family-history-condition` | `FamilyMemberHistory.condition.code` |
| `observation-value` | `Observation.valueCodeableConcept` of every Observation (blood group, social history, screening answers, susceptibility interpretation, isolates ...); the `answers` attribute lists the Observation codes the value answers |
| `flag` | `Flag.code` (the generator writes no Flag resource yet, so the kind is empty today) |
| `coverage-type` | `Coverage.type` (the generator writes the insurance category as text only, so the kind is empty today) |
| `composition-type` | `Composition.type` |
| `body-site` | `Procedure.bodySite`, `Immunization.site`, `MedicationAdministration.dosage.site` |
| `route` | `Immunization.route`, `MedicationAdministration.dosage.route` (the route of a `MedicationRequest` stays on the `medication` line) |
| `reaction` | `AllergyIntolerance.reaction.manifestation` |
| `unit` | every Quantity that carries a UCUM `code`, one line per element it appears at (`Observation.valueQuantity`, `Observation.referenceRange.low`, `MedicationRequest.dosageInstruction.doseAndRate.doseQuantity`, `MedicationDispense.daysSupply`, `Encounter.length`, ...); `display` is the emitted `unit` text |
| `coded-element` | the catch-all: every Coding the writer emits at an element no kind above covers, whatever the resource, including codings inside extensions. `element` is the FHIR path with list indexes dropped; an extension is written `extension[<last segment of its url>]`, e.g. `Condition.stage.summary`, `Observation.component.code`, `Patient.extension[us-core-race].extension[ombCategory].valueCoding` |

Every coding of a concept that carries a code gets its own line. Kind-specific attributes are present only when the emitted resource states them: medications carry `route_coding` (SNOMED route), `dose_units` (UCUM) and `co_coded` (the other codings of the same concept, e.g. the RxNorm product and its ingredient); observations carry `value_types`, `units` (UCUM), `reference_ranges`, `specimens` (type of the linked Specimen) and `components`; imaging carries `modalities` (DICOM) and `body_sites`; orders carry `categories` and observation values carry `answers` (each a list of `system`, `code`, `display`). Concepts with text only (no code) are not listed, so an element a country states as text only has no lines. Directory resources (`Organization`, `Practitioner`, `PractitionerRole`, `Location`) and `Specimen` have no specific kind; their codes are `coded-element` lines.

The catch-all makes a coded element that a release adds appear in the catalog without a change to it. It leaves out the status-like elements bound to a fixed FHIR value set, whose codes the FHIR specification defines and the data cannot vary: an element whose last path segment is `status`, `clinicalStatus`, `verificationStatus`, `intent`, `priority`, `use` or `gender` (the list is `FIXED_VALUE_SET_ELEMENTS` in `lib/used_codes.py`). A node that has a `code` but no code system (such as `DocumentReference.relatesTo.code`) is a plain code, not a Coding, and is not listed. `coded-element` lines have no kind-specific attributes.

The same format, without `count` and `patients`, is what [`clinosim catalog-codes`](cli.md#clinosim-catalog-codes--every-code-a-release-can-emit) writes for every code a release can emit; releases do not attach the files, so run the command yourself (after `clinosim terminology fetch`). A dataset's codes are a subset of it for every kind except `coded-element`: a release cannot enumerate every element a coding may appear at (extensions, free-standing codings), so it lists only the ones its resources carry for that kind, and a dataset may contain lines for it that it does not. The `unit` lines of a release come from the fixed reference data (analyte units, vital-sign definitions, dose texts, infusion rates, supply durations, care goals), so a loader can prepare its unit master from it.

### Cohort summary

Every simulation also writes `summary/cohort-summary.json` next to `cif/` (and `fhir_r4/`, `catalog/`), and records its path in `cif/metadata.json` as `cohort_summary`. It is computed from the CIF records only, so CIF-only and FHIR outputs both have it, and it is not part of CIF. It is deterministic: no timestamp, sorted keys, explicit list order, so two runs on the same CIF give identical bytes.

```
output/
├── cif/metadata.json     # "cohort_summary": "summary/cohort-summary.json"
└── summary/
    └── cohort-summary.json
```

| field | content |
|---|---|
| `schema_version` | `1` |
| `country`, `language`, `period` (`start`, `end`), `snapshot_date` | the inputs needed to read the file |
| `patients.total` | distinct patients (a patient counts once whatever the number of records) |
| `patients.by_sex` | patients per `sex` value |
| `patients.by_age_band` | `[{band, patients}]`, in age order, empty bands included. Bands are the `age_distribution` bands of the country's `locale/<country>/demographics.yaml`, applied to the age on the snapshot date (an age above the last band counts in the last band) |
| `patients.deaths` | `total` (patients whose date of death falls in the simulated period) and `in_hospital` (patients with a stay that ended in death) |
| `conditions.chronic` | chronic conditions of each patient's latest record, as `[{code, system, display, patients}]`, sorted by `patients` descending then `code` |
| `conditions.inpatient_principal_diagnosis` | the same shape for the principal diagnosis (discharge, else admission) of inpatient stays; a patient with several stays of one diagnosis counts once |
| `encounters.total`, `encounters.by_type` | encounters per `encounter_type` (`inpatient`, `emergency`, `outpatient`, ...) |
| `encounters.inpatient` | `stays`, `finished_stays` (with a discharge), `length_of_stay_days` (`mean`, `median`, 2 decimals, finished stays only, `null` with none) and `in_hospital_deaths` |

Codes are in the country's diagnosis system as the FHIR `Condition` export emits them (`icd-10-cm` for US, the MHLW ICD-10 for JP). `display` is the registry display in the cohort's language (Japanese for JP), then English, and `null` when the code has no registered display. The file does not count FHIR resources.

An excerpt (the file writes its keys in sorted order, and the lists in full):

```json
{
  "schema_version": 1,
  "country": "US",
  "language": "en",
  "period": {"start": "2026-01-01", "end": "2026-03-31"},
  "snapshot_date": "2026-03-31",
  "patients": {
    "total": 11,
    "by_sex": {"F": 6, "M": 5},
    "by_age_band": [{"band": "0-14", "patients": 1}, "..."],
    "deaths": {"total": 0, "in_hospital": 0}
  },
  "conditions": {
    "chronic": [{"code": "E66.9", "display": "Obesity, unspecified", "patients": 5, "system": "http://hl7.org/fhir/sid/icd-10-cm"}, "..."],
    "inpatient_principal_diagnosis": []
  },
  "encounters": {
    "total": 23,
    "by_type": {"emergency": 1, "outpatient": 22},
    "inpatient": {"stays": 0, "finished_stays": 0, "length_of_stay_days": {"mean": null, "median": null}, "in_hospital_deaths": 0}
  }
}
```

### Longitudinal service-line emit

Both service lines emit through the standard resource files above —
no new resource types were introduced; the service-line schema is
described in
[`oncology-obstetric-service-lines.md`](oncology-obstetric-service-lines.md).

- **Oncology** (10 sites: C15 / C16 / C18 / C22 / C25 / C34 / C50 /
  C61 / C67 / C71, including male breast at ~1 % of C50):
  - Cancer chronic marker → `Condition` (ICD-10).
  - `chemo_visit` LifeEvents (config: `locale/shared/chemo_regimens.yaml`
    — FOLFOX q14d, CarboPem q21d, Trastuzumab q3w, LHRH q28d, GemNabP q28d,
    BCG intravesical q7d, Temozolomide Stupp q28d) →
    outpatient `Encounter` + per-cycle `MedicationRequest` +
    `MedicationAdministration` per drug on the regimen.
  - Radiation therapy → `Procedure`.
  - Tumor-marker labs (CEA / CA19-9 / AFP / PIVKA-II / CA15-3 / PSA)
    → `Observation` (LOINC laboratory).
- **Obstetrics** (config: `locale/shared/perinatal.yaml`):
  - Pregnancy modelled as a time-boxed `TemporalStatePeriod`
    (`state_type="pregnancy"`) on `PersonRecord.state_periods` —
    opened by an age-banded annual conception Bernoulli against
    `perinatal.yaml::lifecycle.annual_conception_rate` (MHLW 2022 /
    CDC NVSR 2022), closed on the year containing the planned
    delivery date (EDD + 280 d from LMP ± 7 d jitter) with
    `outcome="delivered"`, or on the abortion date with
    `outcome="aborted"`. Cross-year pregnancies carry via
    `state_periods` — see [architecture-notes §9](../architecture/architecture-notes.md).
  - Prenatal visit `Encounter`s (AMB, obstetrics_gynecology) at gestational
    weeks 12 / 24 / 36 with encounter reason Z34. Z34 does NOT emit
    a problem-list-item Condition (pregnancy is a state, not a
    chronic condition).
  - Mother-side delivery `Encounter` (IMP admission, admit and discharge dx O80,
    secondary dx Z37.0, delivery `Procedure` — JP K894 / US CPT
    59400). Cesarean deliveries (US 32.1 % / JP 20.4 %,
    `perinatal.yaml::cesarean`) use admit dx O82 and JP K898 / US CPT
    59510 instead.
  - Postpartum `Encounter`s × 2 at 7 d and 28 d after delivery with
    encounter reason `Z39` (obstetrics_gynecology).
  - Abortion outcome (age-gated 15-19 → 35-44) — outpatient
    day-surgery `Encounter` with O03.9 (spontaneous) or O04.5
    (induced). If fired, delivery + newborn chain are skipped and
    the period closes with `outcome="aborted"`.
  - Newborn `Patient` generated per delivery, with a `POP-NNNNNN`
    patient id like every other patient (the mother's id is in
    `patient.mother_patient_id` in the CIF), household + birthDate
    inherited, sex sampled via per-mother sub-RNG. Newborn birth `Encounter` links back via
    `admit_source = born` (`AdmitSource.BORN`) and
    `Encounter.partOf → Encounter/<mother-delivery-encounter>`, with
    discharge dx `Z38.0` (US: `Z38.00` vaginal / `Z38.01` cesarean, by the mother's
    delivery mode; JP WHO ICD-10 has no split). The newborn joins the simulated population
    the day after the birth stay ends (`PersonRecord.enrollment_start`)
    and is simulated like every other person from then on.
  - Past-birth `Condition` — one Z37 `problem-list-item` per
    delivered pregnancy period, `onsetDateTime = delivery_date`
    (derived at emit time from `state_history("pregnancy")`;
    biology-consistent, multi-parity woman gets multi-Z37).
  - Newborn perinatal `Condition`s: P59.9 jaundice ~20 %,
    P07.3 preterm ~7 % (→ conditional P22.0 RDS at ~35 %), L22
    diaper dermatitis ~30 %, L20.9 atopic dermatitis ~15 %.

### Included FHIR R4 Fields (key resources)

| Resource | Fields |
|---|---|
| Patient | identifier (MRN, type=MR), name (with kanji+kana extension for JP), gender, birthDate, address, telecom, maritalStatus, communication (BCP-47), contact (emergency) |
| Encounter | class, type (SNOMED), serviceType, priority, period, length, participant (ATND/ADM/DIS), diagnosis ref, hospitalization (admitSource, dischargeDisposition), location (bed → ward via partOf), serviceProvider (department Org) |
| Observation | code (LOINC), valueQuantity (UCUM units + system + code), referenceRange (low/high/text/source extension for JP Core), interpretation (N/H/L/HH/LL), encounter, performer |
| Condition | code (ICD-10-CM with display), category (encounter-diagnosis / problem-list-item), severity (SNOMED), stage (NYHA, CKD G, GOLD, etc.), clinicalStatus (active/resolved), onsetDateTime, recordedDate, encounter |
| MedicationRequest | medicationCodeableConcept (RxNorm), dosageInstruction (text + doseAndRate + timing repeat + route SNOMED), encounter, requester, reasonReference |
| MedicationDispense (US only) | status (completed / cancelled when not picked up), medicationCodeableConcept, subject, context (first fill), performer (pharmacy Organization), authorizingPrescription, type (first fill / refill), quantity, daysSupply, whenPrepared, whenHandedOver, dosageInstruction |
| MedicationAdministration | dosage (dose SimpleQuantity + route + rateQuantity for continuous), context, performer, reasonReference |
| Procedure | code (CPT / K-code), category (SNOMED: surgical/diagnostic/therapeutic), encounter, performedPeriod, performer[] with function (surgeon/anaesthetist), recorder, reasonReference, bodySite (SNOMED), location (operating room), outcome (SNOMED), complication (SNOMED) |
| DocumentReference | type (LOINC; see [`../clinical_documents.md`](../clinical_documents.md#document-scope) for the per-document codes), category (clinical-note; US only), subject, date, author, content.attachment (base64 text/plain, size, sha1 hash), context (encounter period, related Procedure) |
| Practitioner | name (with prefix), gender, telecom, qualification |
| PractitionerRole | practitioner, organization (dept), location (ward), specialty (SNOMED) |
| Location | physicalType (wa=ward, bd=bed, area, ro=operating room), partOf (bed→ward), managingOrganization |
| Organization | hospital-main + dept-{specialty} (partOf hierarchy; a department carries the hospital's telecom and address), the community pharmacies of a US export (invented telecom and address), payers and the newborn-screening laboratory (name and identifier only: they stand for real bodies) |

### CSV

```
output/csv/
├── patients.csv
├── encounters.csv
├── diagnoses.csv
├── orders.csv
├── lab_results.csv
├── microbiology.csv
├── vital_signs.csv
├── medication_administrations.csv
├── prescriptions.csv
├── procedures.csv
├── intake_output.csv
├── adl_assessments.csv
├── nursing_risk.csv
├── code_status.csv
├── immunizations.csv
├── family_history.csv
├── rehab_sessions.csv
└── care_level.csv
```

Every table has a `record_id` column right after `patient_id` (the first column in a table without `patient_id`): the key of the CIF record the row comes from, which is the file name under `cif/structural/patients/`. The first line of each file names its columns, and the tables below describe them. A table with no rows in the cohort is not written (for example `rehab_sessions.csv` without a rehabilitation session, `care_level.csv` in a US cohort).

#### CSV columns

The columns of each table, in file order. `record_id` (see above) is in every table and is not repeated below. Dates and times are local time in ISO 8601; an empty cell means the value does not exist for that row. Columns named in the notes as hidden truth are the generator's own labels, which a hospital does not record ([using the data](using-the-data.md)).

**`patients.csv`** — One row per CIF record: the patient as of that visit.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier, the same in every table. |
| `family_name` | Family name. |
| `given_name` | Given name. |
| `display_name` | Full name as displayed in the country's order. |
| `age` | Age in years at the start of the record. |
| `sex` | `M` or `F`. |
| `blood_type` | ABO and Rh blood type. |
| `height_cm` | Height (cm). |
| `weight_kg` | Weight (kg). |
| `bmi` | Body mass index (kg/m²). |
| `insurance_type` | Insurance category of the country. |
| `smoking_status` | Smoking status. |
| `alcohol_use` | Alcohol use. |
| `chronic_conditions` | Codes of the chronic conditions known at the visit, joined with a vertical bar. |

**`encounters.csv`** — One row per encounter.

| Column | Meaning |
|---|---|
| `encounter_id` | Encounter identifier. |
| `patient_id` | Patient identifier. |
| `encounter_type` | Kind of encounter, for example `outpatient`, `emergency`, `inpatient`, `icu`, `delivery`. |
| `status` | `planned`, `in_progress`, `completed` or `cancelled`. A stay still open at the end of the period is `in_progress`. |
| `department_id` | Department of the encounter. |
| `admission_datetime` | Start of the encounter (local time, ISO 8601). |
| `discharge_datetime` | End of the encounter; empty while it is in progress. |
| `chief_complaint` | Chief complaint. |
| `ward_id` | Ward of an inpatient stay; empty otherwise. |
| `bed_number` | Bed of an inpatient stay; empty otherwise. |
| `is_readmission` | `True` when the record is a readmission. |
| `prior_encounter_id` | The encounter the readmission follows; empty otherwise. |
| `readmission_number` | Which readmission it is (0 for a first admission). |

**`diagnoses.csv`** — One row per CIF record: the diagnoses of the visit and the generator's hidden truth.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `encounter_id` | First encounter of the record. |
| `admission_diagnosis_code` | Diagnosis at admission, in the country's diagnosis code system. |
| `admission_diagnosis_system` | URI of that code system; empty without a code. |
| `admission_diagnosis_name` | Name of the code in the country's language. |
| `discharge_diagnosis_code` | Diagnosis at discharge. |
| `discharge_diagnosis_system` | URI of that code system; empty without a code. |
| `discharge_diagnosis_name` | Name of the code in the country's language. |
| `diagnosis_correct` | Hidden truth: whether the recorded diagnosis matches the true disease. |
| `ground_truth_diseases` | Hidden truth: the true disease ids, joined with a vertical bar. Not something a hospital records. |
| `condition_type` | Hidden truth: kind of the event that caused the visit, for example `known_disease`, `health_checkup`, `vaccination_visit`. |
| `complications` | Names of the complications that occurred, joined with a vertical bar. |
| `deceased` | `True` when the patient died in this record. |

**`orders.csv`** — One row per order.

| Column | Meaning |
|---|---|
| `order_id` | Order identifier. |
| `patient_id` | Patient identifier. |
| `encounter_id` | Encounter of the order. |
| `order_type` | `lab`, `imaging`, `medication`, `procedure`, `consultation`, `diet`, `therapy` or `infection_control`. |
| `display_name` | What was ordered, as written on the order. |
| `order_code` | Code of the ordered item: the drug code of a medication, the test code of a lab test, the order's own code otherwise. |
| `order_code_system` | URI of the code system of a medication or a lab test; empty for the other order types. |
| `urgency` | Urgency of the order. |
| `ordered_datetime` | When the order was placed. |
| `status` | `placed`, `accepted`, `in_progress`, `resulted`, `reviewed`, `cancelled` or `stopped`. |
| `clinical_intent` | Why the order was placed (the generator's label of its purpose). |

**`lab_results.csv`** — One row per laboratory result.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `lab_name` | Name of the test. |
| `lab_code` | Code of the test: the first coding of the FHIR Observation (LOINC in a US cohort, the Japanese laboratory code in a JP cohort). |
| `lab_code_system` | URI of that code system. |
| `result_datetime` | When the result was reported. |
| `value` | Result value. |
| `unit` | Unit of the value. |
| `flag` | `H` (high), `L` (low) or `critical`; empty when the value is in range. |

**`microbiology.csv`** — One row per culture and tested antibiotic; a culture without susceptibility results has one row.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `encounter_id` | Encounter of the culture. |
| `specimen` | Kind of specimen. |
| `specimen_snomed` | SNOMED CT code of the specimen. |
| `test_code` | Code of the culture test. |
| `test_code_system` | URI of that code system. |
| `collected_datetime` | When the specimen was collected. |
| `reported_datetime` | When the result was reported. |
| `growth` | `True` when an organism grew. |
| `organism_snomed` | SNOMED CT code of the organism; empty without growth. |
| `quantitation` | Amount of growth as reported. |
| `antibiotic_code` | Code of the tested antibiotic; empty in a row without a susceptibility result. |
| `antibiotic_code_system` | URI of that code system. |
| `interpretation` | `S` (susceptible), `I` (intermediate) or `R` (resistant). |

**`vital_signs.csv`** — One row per set of vital signs.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `recorded_datetime` | When the vital signs were taken. |
| `temperature` | Body temperature (°C). |
| `heart_rate` | Heart rate (beats per minute). |
| `systolic_bp` | Systolic blood pressure (mmHg). |
| `diastolic_bp` | Diastolic blood pressure (mmHg). |
| `respiratory_rate` | Respiratory rate (breaths per minute). |
| `spo2` | Oxygen saturation (%). |
| `pain_score` | Pain score (0 to 10). |
| `consciousness_level` | AVPU: `A` alert, `V` responds to voice, `P` responds to pain, `U` unresponsive. |
| `on_supplemental_oxygen` | `True` when the patient was on supplemental oxygen. |
| `oxygen_flow_rate_lpm` | Oxygen flow (L/min); empty on room air. |
| `nursing_note` | Short nursing note of the round; often empty. |
| `data_source` | How the values were captured, for example `manual`. |
| `news2_score` | NEWS2 score of the set; empty when it is not scored. |
| `gcs_score` | Glasgow Coma Scale total; empty when it is not assessed. |

**`medication_administrations.csv`** — One row per scheduled dose of an inpatient or emergency medication order.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `order_id` | The medication order (`orders.order_id`). |
| `drug_name` | Name of the drug. |
| `drug_code` | Drug code: the first coding of the FHIR medication (RxNorm in a US cohort, the Japanese drug code in a JP cohort). |
| `drug_code_system` | URI of that code system. |
| `scheduled_datetime` | When the dose was due. |
| `actual_datetime` | When the dose was given; empty when it was not given. |
| `status` | `given`, `held`, `refused` or `not_available`. |
| `dose` | Dose as text. |
| `route` | Route of administration. |
| `administered_by` | Identifier of the staff member who gave the dose. |
| `hold_reason` | Why the dose was held; empty otherwise. |

**`prescriptions.csv`** — One row per item of a take-home prescription.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `prescription_id` | Prescription identifier, shared by its items. |
| `prescriber_id` | Identifier of the prescriber. |
| `drug_name` | Name of the drug. |
| `drug_code` | Drug code, as in `medication_administrations`. |
| `drug_code_system` | URI of that code system. |
| `dose` | Dose and frequency as text. |
| `route` | Route of administration. |
| `duration_days` | Days of supply. |

**`procedures.csv`** — One row per procedure.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `procedure_id` | Procedure identifier. |
| `procedure_name` | Name of the procedure in the country's language. |
| `procedure_code` | Procedure code (CPT in a US cohort, the fee-schedule code in a JP cohort, SNOMED CT for some screenings). |
| `procedure_code_system` | URI of that code system; empty without a code. |
| `start_datetime` | Start of the procedure. |
| `end_datetime` | End of the procedure. |
| `duration_minutes` | Duration (minutes). |
| `anesthesia_type` | Kind of anesthesia; empty without one. |
| `asa_class` | ASA physical status class; empty when it is not assessed. |
| `estimated_blood_loss_ml` | Estimated blood loss (mL). |
| `primary_surgeon_id` | Identifier of the operator. |

**`rehab_sessions.csv`** — One row per rehabilitation session.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `session_id` | Session identifier. |
| `therapy_type` | `PT` (physical), `OT` (occupational) or `ST` (speech) therapy. |
| `therapist_id` | Identifier of the therapist. |
| `session_datetime` | Date of the session. |
| `duration_minutes` | Duration (minutes). |
| `day_post_op` | Days since the operation; empty without one. |
| `activities` | What was done, joined with a vertical bar. |
| `patient_participation` | How the patient took part, for example `good`. |
| `pain_score` | Pain score during the session (0 to 10). |
| `functional_progress` | Change in function, for example `stable`. |

**`intake_output.csv`** — One row per inpatient day.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `date` | The day. |
| `intake_iv_ml` | Intravenous intake (mL). |
| `intake_oral_ml` | Oral intake (mL). |
| `output_urine_ml` | Urine output (mL). |
| `output_drain_ml` | Drain output (mL). |
| `net_balance_ml` | Intake minus output (mL). |

**`adl_assessments.csv`** — One row per assessment of the activities of daily living.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `date` | Date of the assessment. |
| `barthel_score` | Barthel Index total (0 to 100). |
| `feeding` | Barthel item: feeding. |
| `bathing` | Barthel item: bathing. |
| `transfers` | Barthel item: transfers. |
| `mobility` | Barthel item: mobility. |
| `stairs` | Barthel item: stairs. |

**`nursing_risk.csv`** — One row per nursing risk assessment.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `date` | Date of the assessment. |
| `braden_total` | Braden Scale total (pressure injury risk; lower is higher risk). |
| `morse_total` | Morse Fall Scale total. |
| `fall_risk_level` | `low`, `moderate` or `high`. |

**`code_status.csv`** — One row per CIF record that states a code status.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `encounter_id` | First encounter of the record. |
| `code` | SNOMED CT code of the code status. |
| `display` | Text of the code in the country's language. |

**`immunizations.csv`** — One row per vaccination.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `vaccine_cvx` | CVX code of the vaccine. |
| `occurrence_date` | Date of the vaccination. |
| `status` | Status of the vaccination, for example `completed`. |
| `dose_number` | Which dose of the series. |

**`family_history.csv`** — One row per relative and condition, written once per patient.

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `relationship` | Relationship of the relative to the patient. |
| `sex` | Sex of the relative, `M` or `F`. |
| `deceased` | `True` when the relative has died. |
| `condition_code` | Code of the relative's condition. |

**`care_level.csv`** — One row per CIF record that states a long-term care level (JP cohorts).

| Column | Meaning |
|---|---|
| `patient_id` | Patient identifier. |
| `code` | Code of the certified care level. |
| `display` | Name of the level in the country's language. |

### Output of a resumed run

`clinosim simulate --resume HOME` does not write the whole period again: it writes the difference from the previous run into `HOME/deltas/<end date>/`, in the formats above, plus `fhir_r4/_deleted.ndjson`, `cif/structural/_deleted_records.txt` and `csv/_replaced_records.csv`. See [Incremental generation](incremental-generation.md#what-a-resume-writes).

---
