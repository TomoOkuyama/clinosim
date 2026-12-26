# Nursing content

Japanese: [`nursing.ja.md`](nursing.ja.md). Index: [`README.md`](README.md).

This page is for nurses who want to update what clinosim records as nursing assessments, scores, care plans and nursing documents. The general method (find, understand, change, check, submit) is in [`README.md`](README.md); how to cite and check is in [editing and checking](editing-and-checking.md).

## Nursing assessments and scores

| Clinical item | File | What it holds |
|---|---|---|
| Admission assessment categories | `clinosim/modules/nursing/reference_data/nursing_assessment.yaml` | Activities of daily living (eating, bathing, dressing, toileting, mobility) with their levels of independence; risk assessments (fall, pressure ulcer, aspiration) with their levels |
| Disease-specific nursing focus | `clinosim/modules/nursing/reference_data/nursing_assessment.yaml` (`disease_specific_nursing_focus`) | For each disease, the nursing focus and the interventions (for example 30-degree head-up and oral care three times a day for aspiration pneumonia). A `baseline` entry is used when a disease has none |
| Who writes each shift note | `clinosim/modules/nursing/reference_data/nursing_shift_rotation.yaml` | Share of day shifts taken by the admission's primary nurse |
| Score cut-points | `clinosim/modules/observation/reference_data/nursing_scores.yaml` | NEWS2 (early warning score), GCS (consciousness), Braden (pressure ulcer), Morse (falls), Barthel (activities of daily living): the published point bands and score ranges, the NEWS2 age limit, and the cut-points of the Braden and Morse items; the header says which values have no published source |
| Code and display of the scores | `clinosim/codes/data/clinosim-nursing-scores.yaml` | Score identifiers and names used in the exported record |
| Cut-offs for "fever", "tachycardia", "low SpO2" | `clinosim/modules/observation/reference_data/clinical_findings.yaml` | One table of the readings at which a vital sign is called abnormal |

The five activity categories and the three risk assessments are a closed list: the keys must match the list in `clinosim/modules/nursing/engine.py`. Changing the levels of a category is data; adding a new category needs a developer.

## Nursing records and documents

Three nursing documents are produced in the United States and Japan: the admission nursing assessment, the nursing shift note (day, evening and night, so three per hospital day) and the nursing discharge summary. See [`docs/clinical_documents.md`](../clinical_documents.md) for the list and the codes.

| Clinical item | File | What it holds |
|---|---|---|
| Nursing diagnoses, care plan, patient education | `clinosim/modules/document/reference_data/clinosim-nursing-content.yaml` | For each disease (`acute_disease`), for each chronic condition and for newborns, the nursing diagnoses, plan and education. Acute items come first, then chronic ones; a chronic entry joins an acute disease only when marked as a comorbidity |
| Items in a shift note | `clinosim/modules/document/reference_data/nursing_shift_items.yaml` | Which observations a shift note adds (for example fever, low SpO2, pain) and when each is written. Each item is written only when the record of that shift shows it |
| Wording of shift-note items | `clinosim/locale/shared/narrative_phrases.yaml` (block `nursing_shift_items`) | English and Japanese phrases |
| Nutrition care plan | `clinosim/modules/document/reference_data/nutrition_care_plan.yaml` | Diet and nutrition care content |
| Diet names | `clinosim/locale/shared/diet_type_display.yaml` | Display names of diet types |
| Discharge education | `clinosim/modules/document/reference_data/clinosim-discharge-instruction.yaml` | What the patient is told at discharge (shared with the physician) |

## Care level (Japan)

Long-term care insurance levels (independent, support 1 and 2, care 1 to 5) are Japanese only.

| Clinical item | File | What it holds |
|---|---|---|
| Levels and eligibility | `clinosim/modules/care_level/reference_data/care_level.yaml` | The level list, age bands, and the rules for who is eligible (age 65 and over; ages 40 to 64 only with a designated disease) |
| Share of each level by age | `clinosim/locale/jp/care_level_rates.yaml` | Epidemiology |
| Code table | `clinosim/codes/data/jp-care-level.yaml` | Level codes and names |

## Monitoring, intake and output, vital-sign charting

| Clinical item | File | What it holds |
|---|---|---|
| Vital-sign schedule | `clinosim/simulator/reference_data/vitals_schedule.yaml` | The days of closer rounds, the clock hours of each charting routine, continuous-monitoring hours and two nursing-note triggers |
| Intake and output | `clinosim/modules/observation/reference_data/fluid_balance.yaml` | Daily fluid balance model |
| Oral intake | `clinosim/simulator/reference_data/oral_intake.yaml` | How much a patient eats and drinks |
| Reference ranges for children | `clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml` | Pediatric vital-sign and lab ranges by age |
| Oxygen weaning | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | |
| Catheters and lines | `clinosim/modules/device/reference_data/devices.yaml`, `device_removal.yaml` | Which devices a stay has and when they come out |
| Functional recovery | `clinosim/simulator/reference_data/adl_functional_ceilings.yaml`, `post_discharge_rehab.yaml` | |

Which patient counts as unstable or critical, and how the values are drawn, are coded in Python. The table below lists what lives in code and where.

## Nursing thresholds that live in code

To change one of these, open a [clinical-data correction issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) that names the rule, the value you propose and the source.

| Nursing rule | File | What it decides |
|---|---|---|
| Vital-sign acuity and pain | `clinosim/simulator/_vitals_schedule_thresholds.py` | The cut-points of the patient state (perfusion, inflammation, consciousness, oxygenation) at which a patient counts as unstable or critical, the time jitter and the pain score formula. The schedule itself is data in `vitals_schedule.yaml` |
| Score formulas | `clinosim/modules/observation/_nursing_score_thresholds.py` | The coefficients that derive GCS and Braden values from the patient state (perfusion, volume status), their random variation, and the Barthel default. Score cut-points and ranges are data in `nursing_scores.yaml` |
| Vital-sign limits | `clinosim/modules/observation/vitals_thresholds.py` | Limits of the generated vital signs |
| Level of consciousness | `clinosim/modules/observation/avpu.py`, `_loc_thresholds.py` | Conversion between the state and AVPU or GCS |
| Oxygenation | `clinosim/modules/observation/oxygenation.py` | SpO2 and oxygen requirement |
| Nursing record timing | `clinosim/modules/staff/_staff_thresholds.py` | Staffing and the time at which nursing documentation is written |
| Daily intake and output | `clinosim/simulator/_daily_io_thresholds.py` | |
| Activities of daily living | `clinosim/simulator/_adl_thresholds.py` | |

## Japan and the United States

- The nursing diagnoses, interventions and care-plan items are written mainly in Japanese (nursing terms in Japan; the focus lines in `nursing_assessment.yaml` are Japanese). Check that an English counterpart exists where a file has `en:` and `ja:` keys, and keep both in step.
- Long-term care insurance (care level) exists only in Japan.
- The nursing documents are produced for both countries. Japanese output uses the national document and section codes, listed in [`docs/jp-clins.md`](../jp-clins.md).
- Score instruments are international (NEWS2, GCS, Braden, Morse, Barthel) and are shared by both countries.
