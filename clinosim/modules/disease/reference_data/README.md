# How to read the disease protocol files

Each `*.yaml` file here is the rulebook for one hospital admission type (for example heart failure, hip fracture or diabetic ketoacidosis): how severe it is, how the patient's condition changes day by day, which tests and drugs are ordered, how long the stay lasts and how the discharge advice reads. The structure is defined by `DiseaseProtocol` in [`../protocol.py`](../protocol.py) and the block models in [`../protocol_blocks.py`](../protocol_blocks.py); a key they do not declare stops the file from loading. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). A file's own header (the seven `What it is` ... `Terms` lines) says what is specific to that file.

## Top-level fields

| Key | Meaning | Unit / allowed values |
|---|---|---|
| `metadata` | File kind (`protocol`), name and source. | text |
| `disease_id` | Identifier; equals the file name. | text |
| `chief_complaint` | Reason for admission, `en` and `ja`. | text |
| `department`, `encounter_type` | Ward that admits; `medical`, `surgical` or `trauma`. | text |
| `requires_surgery`, `procedure` | Whether an operation is part of the stay and its details (`none` for no operation). | true / false |
| `minimum_severity` | The mildest severity that is ever drawn. | `mild` / `moderate` / `severe` |
| `state_based_discharge` | `false` keeps the patient for the sampled stay length instead of discharging when the body state is normal (for illnesses where recovery is not a body measurement). | true / false |
| `readmission_eligible` | `false` for conditions such as fractures that do not cause a return admission. | true / false |
| `admission_route` | `emergency` (through the ED) or `elective` (scheduled). | text |
| `triage_level_max` | Least urgent ED triage level of an admission through the ED with this disease (the two strokes: 2). | level 1 to 5 |
| `preoperative_result_reuse` | Admission tests an elective stay does not order again because the pre-operative visit resulted them: `valid_days` (how old a result may be on the admission day), `tests` (admission test name to visit test name), `source`. | mapping |
| `icd_codes` | Diagnosis codes: `primary`, `by_chronic_prefix` (other code for people with a chronic disease), `variants` (alternative codes with weights). | ICD-10 code |
| `implied_chronic_codes`, `sequela_code` | Chronic diseases the admission implies; the code of its lasting after-effect. | ICD-10 code |
| `severity` | `distribution` (share of mild / moderate / severe, sums to 1) and `modifiers` (patient factors that shift the shares). | fractions |
| `initial_state_impact` | Body-state change at arrival per severity (for example `sympathetic_activation`, `volume_status`). | about -1 to 1 |
| `course_archetypes` | Typical course shapes with a `probability` (sum to 1), a `description`, a `trajectory` (state variable to {day: change}) and optional order / treatment changes keyed `day_N`. | days; state change per day |
| `archetype_modifiers` | Patient factors that change the chance of each course (`condition`, `effect`). | multipliers |
| `complications` | Possible in-hospital complications: name, probability, the day range in which it starts, what it changes. | days; fractions |
| `order_protocols` | Orders: `admission_orders` (`labs`, `imaging`, `supportive`) and `daily_monitoring` (`labs`). | lab / imaging names |
| `drugs` | Medicines by country slot (`japan`, `us`): `first_line`, `discharge_oral` and so on, with `drug_id`, `dose` (free text), `route`, `duration_days`. | mg; days |
| `medication_holds` | Home medicines paused during the admission. | list |
| `target_los` | Length of stay per country and severity: `mean`, `sd`, `min`, `max`. The planned stay is drawn from Normal(`mean`, `sd`), held within `min` and `max` and rounded to the nearest day. | days |
| `outcome_benchmarks` | Per country `in_hospital_mortality` (of the whole stay: spread over the planned stay, days past it add none) and `thirty_day_readmission`. | fractions 0 to 1 |
| `diagnostic`, `likelihood_ratios` | How the diagnosis is reached: difficulty (0 to 1), candidate diagnoses with prior probability, a confirmation threshold, and positive / negative likelihood ratios per test result. | probabilities; ratios > 0 |
| `expected_lab_distributions` | `admission`: names of the key admission labs. | lab names |
| `external_cause`, `secondary_diagnosis` | Injury cause codes and secondary diagnosis codes drawn with weights. | ICD-10 code; weight |
| `ventricular_rate`, `antithrombotic_plan`, `acs_antithrombotic_plan`, `causes_myocardial_injury`, `causes_vte`, `acid_base_type`, `chronic_glycemic_control`, `imaging_orders` | Disease-specific settings read by one generator each (heart rate, anticoagulant plan, heart-attack and clot flags, blood acidity type, HbA1c, imaging orders). | see `protocol.py` |
| `narrative` | Wording for the generated notes: history of present illness, examination findings by course and day, discharge instructions (`en` and `ja`). | text |
| `planned` | Ideas written down but not yet modelled. Nothing reads this block. | any |

Order matters in `diagnosis_progression` lists and in the day keys of a course (`day_0`, `day_5`): they are read in sequence.

## Editing

Edit as text. Keep `en` and `ja` text in step; probabilities of one block that are described as shares sum to 1; register every new diagnosis code (see `AGENTS.md`, "Diagnosis code coverage"). After editing, run `python scripts/check_comments.py --ratchet` and the tests under `tests/unit/modules/disease/`.
