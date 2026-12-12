# `fhir_r4/assessments/` — US Core health status assessments

## Purpose

Adds the USCDI v6 *Health Status/Assessments* data class to a US export: the
screening questionnaires a clinic runs at a yearly wellness visit (social needs,
depression, exercise, disability) and the pregnancy status and pregnancy
intention it records. The resources follow US Core 9.0.0:
`us-core-questionnaireresponse` (the filled-in form, the one new resource type
`QuestionnaireResponse.ndjson`) and `us-core-observation-screening-assessment`,
`-pregnancystatus`, `-pregnancyintent` (the answers). The CIF is untouched and JP
output is unchanged.

## Scope

- **In scope**: `screening.py` (`_bb_screening_assessments`), `pregnancy.py`
  (`_bb_pregnancy_assessments`, `is_pregnant_on`), `common.py` (the visit and the
  Observation shell), `data.py` (typed loader) and the table
  `../reference_data/health-assessments.yaml` (rates, codes, sources).
- **Out of scope**: smoking and alcohol (`../demographics/smoking_alcohol.py`),
  the pregnancy periods and deliveries themselves (the population and perinatal
  modules), the JP health-checkup questionnaire (`../labs/checkup_questionnaire.py`).

## What is written

| Form (visit condition) | Resources | Codes |
|---|---|---|
| Social needs (AHC HRSN core: housing, food x2, transport, utilities), adults | 1 QuestionnaireResponse + 5 Observations (`sdoh`, `survey`) | LOINC 71802-3, 88122-7, 88123-5, 93030-5, 96779-4; LOINC answer codes |
| PHQ-9, age 12 and over | 1 QuestionnaireResponse (9 answers + total) + 1 total-score Observation | LOINC 44261-6 and the nine item codes |
| Exercise Vital Sign, adults | 1 QuestionnaireResponse + panel Observation 89574-8 with 2 member Observations (`survey`, `activity`) | LOINC 89555-7 (days a week), 68516-4 (minutes a day) |
| Disability (ACS six questions), adults | 6 Observations (`survey`, `disability-status`) | LOINC 69856-3, 69857-1, 69858-9, 69859-7, 69860-5, 69861-3 |
| Pregnancy status, women 15-49 | 1 Observation (`social-history`) | LOINC 82810-3; SNOMED CT 77386006 / 60001007 |
| Pregnancy intention, women 15-44, not pregnant, wellness visit | 1 Observation (`social-history`) | LOINC 86645-9; SNOMED CT 454411000124108 / 454401000124105 / 454381000124105 |

## Which visits, and how the answers agree with the record

- The forms are asked at a wellness visit: a CIF `condition_event.visit_condition_id`
  in `visits.wellness_visit_condition_ids` (the yearly checkup, a school-age
  well-child visit), when a hash of the encounter id falls below the form's `uptake`.
  Sick, chronic follow-up and emergency visits carry no form.
- **Pregnancy status is read, not drawn**: a woman is `pregnant` at an encounter when its
  date lies in a `state_periods` pregnancy period of the patient (conception to the delivery or
  abortion encounter, both inclusive; an open period is still going on), else `not pregnant`.
  It is recorded at every encounter of a pregnant woman, at wellness visits and at emergency
  and inpatient encounters of non-pregnant women.
- **Social needs** follow the payer group of the patient's `insurance_type`; **PHQ-9** follows
  the severity stage of depression (F32 / F33) on the problem list, else the published positive
  rate by sex and age; **exercise** follows the age band and a walking-limiting condition;
  **disability** follows the chronic conditions that carry each difficulty and, for dressing or
  bathing, the Barthel assessment of the record.
- Every choice is a SHA-256 hash of the patient or encounter id
  (`determinism.sha_*`): no random stream moves, a patient answers the same way at every visit,
  and the same options give the same data.

## Constants

[`../reference_data/health-assessments.yaml`](../reference_data/health-assessments.yaml). Each
number says `basis: <source id>` (CMS Accountable Health Communities fact sheet; NCHS Data
Brief 527 for PHQ-9; CDC Disability and Health Data System; NCHS Data Brief 443 for
physical activity) or `basis: modelling-choice` (uptake at the visit, payer split of social
needs, answer weights, the diagnosis-to-disability crosswalk of `valuesets.yaml`
`disability_*` groups, pregnancy-intent shares).

## Testing

`pytest tests/unit/output/test_health_assessments_4831.py`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
