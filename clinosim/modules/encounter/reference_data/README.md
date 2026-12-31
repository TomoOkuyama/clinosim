# How to read the encounter condition files

Each `*.yaml` file here describes one kind of short visit: an emergency-department (ED) condition such as an ankle sprain, an outpatient condition, or a scheduled visit such as an annual health check. The simulator draws visits from these files, then fills in a diagnosis, tests, treatment and a note. The files share one structure, defined by `EncounterConditionProtocol` in [`../protocol.py`](../protocol.py); a key the model does not declare stops the file from loading. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). A file's own header (the seven `What it is` ... `Terms` lines) says what is specific to that file.

## Fields

| Key | Meaning | Unit / allowed values |
|---|---|---|
| `metadata` | File kind (`protocol`), name and source. | text |
| `condition_id` | Identifier of the condition; equals the file name. | text |
| `icd_code` or `diagnosis_variants` | The diagnosis code of the visit, or a weighted list of codes when the code varies per visit. Exactly one of the two. | ICD-10 code |
| `chief_complaint` | The patient's reason for coming, in `en` and `ja`. | text |
| `encounter_type` | Kind of visit (`emergency`, `outpatient`, ...). | text |
| `department` | Department that owns the visit. | text |
| `disposition`, `disposition_by_severity` | Where the patient goes afterwards (`discharge_home`, `transfer_psychiatric`, `transfer_pediatric`, ...). | text |
| `requires_chronic_prefix`, `by_chronic_prefix` | The visit is only drawn for people with a chronic disease whose ICD-10 code starts with one of these prefixes; the second key changes the diagnosis code by chronic disease. | ICD-10 prefix |
| `admitted_with_inpatient_unit` | Severities that a hospital with an inpatient unit of that department admits instead of treating in the ED. | `mild` / `moderate` / `severe` |
| `min_triage_level`, `max_triage_level` | Most / least urgent triage level the condition allows. | 1 (most urgent) to 5 |
| `probability` | Relative weight of this condition among visits (not a percentage). | number >= 0 |
| `min_age`, `max_age` | Age limits of who presents. | years |
| `min_age_days`, `max_age_days`, `incidence_per_1000_births`, `procedures_by_age_days` | Newborn conditions: drawn per birth, on a day of life in the range, at the stated rate. | days of life; cases per 1,000 births |
| `age_distribution` | Who presents (`all`, or an age-shaped distribution). | see `protocol.py` |
| `triage_temperature_c` | Body temperature drawn at triage for a fever presentation, per severity. | degrees Celsius, [low, high] |
| `seasonal` | Month number (1-12) to a multiplier of the draw weight. | multiplier, 1.0 = average month |
| `severity_distribution` | Share of visits per severity. | fractions summing to 1 |
| `ed_stay_hours` | Time in the ED per severity: `mean` and `sd` (standard deviation). | hours |
| `initial_state_impact` | Body-state changes at arrival per severity (for example `pain_level`, 0 to 1). | 0 to 1 |
| `acid_base_type` | Acid-base picture of the condition (affects blood gas values). | text |
| `workup` | Tests ordered: `labs` and `imaging`, each with a `probability` (0 to 1); labs may repeat (`serial`, `interval_hours`) or carry value by severity; imaging may list `required_if` red-flag rules and an `abnormal_rate_by_severity` (fraction of abnormal results). | per item |
| `treatment` | Treatments given in the ED: `name`, `probability`, `route`, `intent`, optional `drug_id`, `dose`. | `route`: PO by mouth, IV into a vein, IM into a muscle, topical on the skin |
| `discharge_prescriptions` | Medicines prescribed on discharge: `drug_name`, `route`, `frequency`, `duration_days`, `probability`. | days supplied |
| `discharge_instructions`, `follow_up` | Advice and follow-up given on discharge, in `en` and `ja`. | text |
| `prescriptions_renewed` | An outpatient renewal visit re-issues the current medicines. | true / false |
| `screening_schedule`, `screening_labs`, `procedures` | Screening visits: who is offered the screening (`eligible_age`, `sex`), how often (`interval_years`), uptake (`annual_uptake`, fraction), extra tests by age / sex / body-mass index, and procedures every visit performs. | years; fraction |
| `recurring_schedule`, `condition_schedule`, `preadmission_schedule`, `scheduled_after` | Visits that follow a calendar: a standing treatment's weekly visits, a yearly visit for a person with a fixed attribute, the visit before an elective admission, the planned return after an emergency visit. | see `protocol.py` |
| `narrative` | Wording of the generated note: `onset` (how long before the visit symptoms began: `unit` hours or days and a `range`), `ed_note_template` (chief complaint, history, physical examination, workup summary, disposition; `en` and `ja`; `{placeholder}` names are filled from `variants`), `outpatient_soap_template`, `ed_triage_template`. | text |
| `locale_name`, `locale_exclude` | On a treatment or prescription: `locale_name` gives another drug name or dose for a country (`us` / `jp`) where the usual drug is not used there; `locale_exclude` lists countries where the drug is not given at all. | country slot; text |
| `locale_unavailable` | On discharge prescriptions: per country slot, the dates the drug cannot be supplied there (`from`, and `until`, the first day it is available again, with `source`). A visit in that period does not write it; in a `choose_one` group another member is written. | country slot; dates |
| `choose_one` | On discharge prescriptions: entries sharing one group name are alternatives, and exactly one of them is written; `probability` is then a relative weight among the marketed alternatives. | group name |
| `at_least_one` | On treatment entries: entries sharing one group name (the analgesics of a painful visit) are still drawn one by one by `probability`; when none of them was ordered, one member is added, chosen by `probability` as a relative weight (a member a safety gate drops yields to the next). The choice uses its own random stream seeded by the encounter id, so other draws do not shift. | group name |
| `drug_id`, `locale_drug_id`, `given_as`, `given_when`, `purpose` | On a scheduled visit's drugs: `drug_id` makes the visit order and give the drug; `locale_drug_id` names, per country slot (`us` / `jp`), the drug a country gives instead; `given_as` is `sedation` or `treatment`; `purpose` states the reason in each language; `given_when` gives the drug only while a lab value (`lab`) is below a limit (`below`) instead of by a chance. | text |
| `diagnosis_variants` entries (`weight`, `codes`, `site`, `body_site_snomed`) | One possible diagnosis of the visit: its relative weight, its code in each country (`us`, `jp`), and for wounds the site group the work-up depends on and the SNOMED CT code of the body part. Lists named `group__name` in the note template (for example `wound__site`) are indexed in the same order as the variants. | weights; codes |
| `external_cause` | For an injury visit: per country (`us`, `jp`) the weighted external-cause codes (`code`, `weight`) recorded as a secondary diagnosis beside the injury code. An external-cause code (chapter XX: V, W, X, Y) is never the principal diagnosis, so it cannot be `icd_code` or in `diagnosis_variants`; the file fails to load if it is. | codes; weights |
| `follow_up_by_closure` | Discharge advice chosen by how a wound was closed (stitches, staples, glue); `return_days` is the advised return as `[first, last]` days. | days |
| `follow_up_return_days` | The advised return of `follow_up` as `[first, last]` days, for advice that does not depend on a closure (`minor_burn`: 2-3 days). | days |
| `condition_schedule`, `preadmission_schedule`, `scheduled_after` (fields) | `annual_probability`: chance per year that a person with the condition has the visit; `min_interval_days`: shortest gap between two visits; `attendance`: chance that the patient comes to the planned visit; `source`: where the numbers come from. `condition_schedule` may also give `locale_annual_probability` with `locale_source` (a country's own yearly chance and its source) and `locale_probability_min_age` (the age from which a country's own chance applies; below it `annual_probability` applies) and `follow_up` (`min_days`, `max_days`, `attendance`, `source`: one return visit after a held visit, which writes no new prescription). A visit of this kind writes the file's `discharge_prescriptions`. | fraction per year; days; fraction |
| `planned` | Ideas written down but not yet modelled. Nothing reads this block. | any |

Every list of weighted choices is read in order: the order of a list in `variants` matters because a patient's draw picks the same position in each list of one condition.

## Editing

Edit as text. Keep `en` and `ja` text in step. Probabilities of one block that are described as shares must sum to 1. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/encounter/`.
