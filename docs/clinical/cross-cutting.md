# Cross-cutting clinical content

Japanese: [`cross-cutting.ja.md`](cross-cutting.ja.md). Index: [`README.md`](README.md).

Content that every specialty shares: laboratory, medications, imaging and procedures, critical care, infection control, documents, diagnosis codes, and the Japan versus United States differences. Adding a new lab, drug or rule is covered by the recipes ([lab](../recipes/lab.md), [drug](../recipes/drug.md), [interaction rule](../recipes/interaction-rule.md), [document type](../recipes/document-type.md), [country](../recipes/country.md)); this page tells you where the existing content is.

## Laboratory

Lab values are not stored per patient in a file. Each patient has hidden physiological state variables (inflammation, volume, perfusion, renal, hepatic, coagulation, pH and others) and the lab values are derived from them by formulas in code. So to change how a lab behaves in a disease, change the disease's state course in its file (`initial_state_impact`, `course_archetypes`, `complications`); to change the lab's own properties, edit the files below.

| Clinical item | File | What it holds |
|---|---|---|
| Analyte catalogue | `clinosim/modules/observation/reference_data/lab_constants.yaml` | For each analyte: unit, biological and analytical variation, precision, baseline normal values, physiological limits, panic thresholds |
| Panels | `clinosim/modules/observation/reference_data/lab_panels.yaml` | Component analytes of each panel |
| Order-name aliases and routing | `clinosim/modules/observation/reference_data/lab_aliases.yaml`, `order_routing.yaml` | What an order name resolves to. A wrong entry here fails silently |
| Reference ranges, United States | `clinosim/locale/us/reference_range_lab.yaml` | Reference ranges |
| Reference ranges, Japan | `clinosim/locale/jp/reference_range_lab.yaml` | reference ranges (cited sources and labelled simulation settings), therapeutic ranges and health-checkup ranges |
| Reference ranges, children | `clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml` | Vital-sign and lab ranges by age |
| Microbiology | `clinosim/modules/observation/reference_data/microbiology.yaml` | Cultures, organisms, antibiotics tested for susceptibility |
| Hemolysis and redraw | `clinosim/modules/observation/reference_data/hemolysis_redraw.yaml` | Pre-analytical redraw behavior |
| Lab display names | `clinosim/locale/shared/lab_display.yaml` | English and Japanese names |
| Qualitative result wording, abnormal flags | `clinosim/locale/shared/lab_result_terms.yaml`, `narrative_lab_flags.yaml` | Positive/negative terms and H/L flags in notes |
| Codes | `clinosim/codes/data/loinc.yaml`, `loinc-maps.yaml`, `ucum-aliases.yaml` | LOINC (international), JLAC10 (Japan), units. Each is checked against its official source: the unmodified upstream files in `clinosim/codes/upstream/` (LOINC), the fetched JLAC10 package, or the snapshots in `clinosim/codes/authoritative/` |
| Name-to-code per country | `clinosim/locale/us/code_mapping_lab.yaml`, `clinosim/locale/jp/code_mapping_lab.yaml` | Internal lab name to national code |
| Monitoring labs for chronic drugs | `clinosim/modules/monitoring/reference_data/medication_monitoring.yaml` | Which labs are checked for which drug |
| Medication effect on labs | `clinosim/modules/observation/reference_data/medication_effect_onset.yaml`, `medication_effect_washout.yaml`, `medication_effect_reversal.yaml` | Days for a drug to act on a lab, wash-out and reversal |
| Infection effect on labs | `clinosim/modules/hai/reference_data/hai_lab_lift.yaml` | Lab change from a hospital-acquired infection |
| Plausibility gates used by `eval` | `clinosim/eval/reference_data/lab-plausibility-bounds.yaml`, `condition-lab-pairings.yaml` | Bounds and expected disease-lab pairings |

Derivation of lab values and vital signs from the patient state is in code (see [editing and checking](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change)). The specification is [`docs/design-guides/lab-orders-and-results-spec.md`](../design-guides/lab-orders-and-results-spec.md).

## Medications

| Clinical item | File | What it holds |
|---|---|---|
| Drug catalogue | `clinosim/codes/data/drugs.yaml` | The single source for drug identity: English and Japanese names, class, routes, pointers to codes |
| Doses and regimens of a disease | the `drugs:` block of the disease file ([specialties](specialties.md)) | First-line and alternatives per country (`japan`, `us`), dose, route, renal adjustment, pregnancy safety, oral step-down |
| Home medications for chronic disease | `clinosim/locale/shared/chronic_medications.yaml` | Home drugs by ICD code |
| Intravenous defaults, maintenance fluid | `clinosim/locale/shared/iv_infusion_defaults.yaml`, `clinosim/modules/order/reference_data/maintenance_iv_fluid.yaml` | |
| Label dose limits | `clinosim/modules/order/reference_data/label_dose_limits.yaml` | Maximum doses from the product label |
| Dose range choice, children | `clinosim/modules/order/reference_data/dose_range_resolution.yaml`, `pediatric_dosing.yaml` | How a dose is chosen within a range; weight-based dosing |
| Special dosing | `clinosim/modules/order/reference_data/insulin_initiation.yaml`, `calvert_dosing.yaml`, `prn_bronchodilator_trigger.yaml` | Insulin start, carboplatin by AUC, as-needed bronchodilator |
| Stopping, superseding, holding | `clinosim/modules/order/reference_data/stop_reasons.yaml`, `medication_supersede.yaml`, `permissive_hypertension_hold.yaml`, `anticoagulant_reversal.yaml`, `clinosim/locale/shared/medication_hold_reasons.yaml` | Reasons and rules |
| Interactions (class by class) | `clinosim/modules/drug_safety/reference_data/contraindications.yaml` | Each rule has a `source:` |
| Drug versus active disease | `clinosim/modules/drug_safety/reference_data/disease_contraindications.yaml` | Drug class by disease |
| Allergy | `clinosim/modules/drug_safety/reference_data/allergy_contraindications.yaml`, `clinosim/modules/allergy/reference_data/allergens.yaml` | Cross-reactivity; allergen list with prevalence by age |
| Age, sex and pregnancy gates | `clinosim/modules/drug_safety/reference_data/demographic_gates.yaml`, `clinosim/locale/shared/pregnancy_substitutions.yaml` | |
| Renal rules | `clinosim/modules/drug_safety/reference_data/renal_medication_rules.yaml`, `clinosim/modules/renal/reference_data/renal_antibiotic_dosing.yaml` | |
| Substitution, hyperkalemia, vasoactive hold | `clinosim/modules/drug_safety/reference_data/drug_substitution.yaml`, `hyperkalemia_response.yaml`, `vasoactive_hold.yaml` | |
| Antibiotics | `clinosim/modules/antibiotic/reference_data/hai_empirical.yaml`, `narrow_ladder.yaml`, `narrow_dose.yaml`, `clinosim/modules/order/reference_data/antibiotic_step_down.yaml` | Empiric regimens for hospital-acquired infection, narrowing by culture, default doses of the narrowed antibiotic (vancomycin, piperacillin-tazobactam, meropenem and others), intravenous-to-oral switch |
| Prophylaxis | `clinosim/modules/prophylaxis/reference_data/prophylaxis_rules.yaml` | Venous thromboembolism prophylaxis, creatinine clearance, skip conditions |
| Immunization | `clinosim/modules/immunization/reference_data/vaccination_precautions.yaml`, `clinosim/locale/us/immunization_schedule.yaml`, `clinosim/locale/jp/immunization_schedule.yaml` | |
| Drug codes | `clinosim/codes/data/rxnorm.yaml` (United States), `yj.yaml`, `hot7.yaml` (Japan) | Authoritative snapshots in `clinosim/codes/authoritative/` |
| Japanese instructions | `clinosim/locale/jp/patient_instructions_ja.yaml`, `clinosim/locale/shared/med_terms.yaml` | Patient-facing dose phrases |

Specification: [`docs/design-guides/medication-lifecycle-spec.md`](../design-guides/medication-lifecycle-spec.md).

## Imaging, procedures and devices

| Clinical item | File | What it holds |
|---|---|---|
| Which diseases have radiology reports | `clinosim/modules/imaging/reference_data/report_diseases.yaml` | A new disease needs its id here and in `impression_templates.yaml` |
| Modalities and body sites | `clinosim/modules/imaging/reference_data/modalities.yaml`, `body_sites.yaml` | Modality and site with their codes |
| Order name to study | `clinosim/modules/imaging/reference_data/exam_region_patterns.yaml`, `view_labels.yaml` | Order wording mapped to modality, site and views |
| Report text | `clinosim/modules/imaging/reference_data/impression_templates.yaml`, `cardiac_reports.yaml` | Normal and abnormal reports per disease; ECG and coronary angiography |
| Follow-up consistency, bedside examinations | `clinosim/modules/imaging/reference_data/follow_up_consistency.yaml`, `bedside_examinations.yaml` | |
| Procedures | `clinosim/modules/procedure/reference_data/procedure_rules.yaml`, `procedure_details.yaml` | Bedside and interventional dispatch; laterality and access site |
| Operations | the `procedure:` block of a surgical disease file | Operation, approach, implants, time to surgery |
| Procedure codes | `clinosim/codes/data/clinosim-procedure-catalog.yaml`, `cpt.yaml`, `k-codes.yaml`, `clinosim/locale/us/code_mapping_procedure.yaml`, `clinosim/locale/jp/code_mapping_procedure.yaml` | CPT (United States), K-codes (Japan) |
| Devices | `clinosim/modules/device/reference_data/devices.yaml`, `device_removal.yaml` | Catheters and lines, days in place |
| Dialysis for AKI | `clinosim/modules/renal/reference_data/renal_replacement.yaml` | |

## Admission, discharge, emergency and outpatient visits

| Clinical item | File | What it holds |
|---|---|---|
| Discharge, readmission, death in hospital | `clinosim/simulator/reference_data/discharge_gate.yaml` | Limits under which a patient may go home, the record signs of hypoperfusion, readmission and daily death rates, multipliers and age tiers. Country limits are in `care_practice.yaml`, disease rates in the disease file |
| Admission and discharge times | `clinosim/simulator/reference_data/stay.yaml` | Hours of elective, urgent and emergency admissions and of planned discharges |
| Routine of an inpatient day | `clinosim/simulator/reference_data/daily_loop.yaml` | Morning blood draw times, how often tests are ordered, diet advancement, airway escalation hour |
| Emergency-department visit | `clinosim/simulator/reference_data/ed_workflow.yaml` | Default tests, minutes to orders and results, procedure order, reassessment and release criteria |
| Outpatient visit | `clinosim/simulator/reference_data/outpatient_visit.yaml` | Times of vital signs, orders and results, length of a renewed prescription |

## Critical care, resuscitation and code status

| Clinical item | File | What it holds |
|---|---|---|
| ICU stay end | `clinosim/modules/critical_care/reference_data/icu_step_down.yaml` | When an ICU stay ends |
| Oxygen weaning | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | |
| Vasopressors | `clinosim/simulator/reference_data/vasopressor_initiation.yaml`, `vasoactive_weaning.yaml` | When they start and how they are weaned |
| Resuscitation | `clinosim/modules/resuscitation/reference_data/resuscitation_rules.yaml` | The attempt that ends an in-hospital death of a full-code patient: tier, procedure, duration, epinephrine |
| Code status | `clinosim/modules/code_status/reference_data/code_status.yaml`, `clinosim/locale/us/code_status_rates.yaml`, `clinosim/locale/jp/code_status_rates.yaml` | Full code, DNR, DNR and DNI, comfort care, by age and context, per country |
| Death certification | `clinosim/modules/document/reference_data/death_cause_chain.yaml`, `death_course.yaml`, `clinosim/locale/shared/discharge_outcomes.yaml` | Cause-of-death chain and course |

Airway, shock and ICU escalation thresholds are in code (see [editing and checking](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change)).

## Infection control and hospital-acquired infection

| Clinical item | File | What it holds |
|---|---|---|
| Rates | `clinosim/modules/hai/reference_data/hai_rates.yaml` | Device-associated infection per 1000 device-days (CDC NHSN) |
| Organisms and resistance | `clinosim/modules/hai/reference_data/hai_organisms.yaml`, `hai_antibiogram.yaml` | Causative organisms; antibiogram |
| Specimens, codes | `clinosim/modules/hai/reference_data/hai_specimens.yaml`, `hai_codes.yaml` | |
| Device days | `clinosim/modules/device/reference_data/devices.yaml` | Exposure that drives the rates |
| Treatment | see [medications](#medications) | Empiric antibiotics |

Overview: `clinosim/modules/hai/README.md`.

## Clinical documents and narrative

The list of document types (13 for the United States, 18 for Japan), their codes and how to edit the text prompts are in [`docs/clinical_documents.md`](../clinical_documents.md). The files that hold document content:

| Clinical item | File | What it holds |
|---|---|---|
| Document types and sections | `clinosim/modules/document/reference_data/document_type_specs.yaml`, `section_catalog.yaml` | Which sections a document has |
| History, examination | `clinosim/modules/document/reference_data/hpi_pertinent_negatives.yaml`, `physical_exam_findings.yaml`, `disease_exam.yaml`, `progress_exam.yaml` | |
| Progress notes | `clinosim/modules/document/reference_data/progress_course.yaml`, `progress_symptoms.yaml`, `progress_vitals.yaml`, `notable_labs.yaml`, `interval_events.yaml`, `drug_plan_priority.yaml` | |
| Discharge and transfer | `clinosim/modules/document/reference_data/hospital_course.yaml`, `clinosim-discharge-instruction.yaml`, `ed_note_admitted.yaml`, `referral_recipients.yaml` | |
| Outpatient notes | `clinosim/modules/document/reference_data/visit_reason_soap.yaml`, `chronic_soap_templates.yaml`, `outpatient_results.yaml` | |
| Hedging phrases | `clinosim/modules/document/reference_data/hedging_phrases.yaml` | |
| Wording tables (English and Japanese) | `clinosim/locale/shared/narrative_phrases.yaml`, `narrative_labels.yaml`, `narrative_archetypes.yaml`, `narrative_complications.yaml`, `narrative_imaging.yaml`, `narrative_lab_flags.yaml`, `inpatient_subjective_pool.yaml`, `vocabulary.yaml` | The main phrase tree and its labels |
| Language-model prompts | `clinosim/modules/llm_service/prompts/en/narrative_seed.yaml`, `clinosim/modules/llm_service/prompts/ja/narrative_seed.yaml` | Prompt text; write the Japanese prompt in Japanese, the English one in English |
| Japanese national profile | [`docs/jp-clins.md`](../jp-clins.md) | Coverage of JP-CLINS |

The BMI, HbA1c and nutrition numbers behind note wording are in `clinosim/modules/document/reference_data/narrative_interpretation.yaml`, and the blood-pressure and LDL bands in `chronic_control_targets.yaml`. The sentence skeletons of some sections are in code: `clinosim/modules/document/narrative/renderers/section_builders/`. Specification: [`docs/design-guides/narrative-and-document-generation-spec.md`](../design-guides/narrative-and-document-generation-spec.md).

## Diagnosis codes and display texts

| Clinical item | File | What it holds |
|---|---|---|
| ICD-10-CM (United States) | `clinosim/codes/data/icd-10-cm.yaml` | Billable codes |
| ICD-10 (Japan, MHLW 2013) | `clinosim/codes/data/icd-10.yaml`, `icd10-medis-disease-keyno.yaml` | Codes and the MEDIS standard disease key |
| SNOMED CT | `clinosim/codes/data/snomed-ct.yaml`, `snomed-maps.yaml` | |
| Short names, severity | `clinosim/codes/data/condition-short-name.yaml` | |
| Internal id to national code | `clinosim/locale/us/code_mapping_diagnosis.yaml`, `clinosim/locale/jp/code_mapping_diagnosis.yaml` | |
| Coding rules | `clinosim/simulator/reference_data/diagnosis_rules.yaml` | |
| Sex restrictions | `clinosim/modules/diagnosis/reference_data/icd10_sex_restrictions.yaml` | |
| Complication codes | `clinosim/modules/clinical_course/reference_data/complication_diagnosis_codes.yaml` | |
| Authoritative snapshots | `clinosim/codes/authoritative/README.md` | The official master each code is checked against |

Display rule: in an English code system the English display is kept; the localized text goes in the `text` field. See [`docs/design-guides/code-mapping-and-localization-spec.md`](../design-guides/code-mapping-and-localization-spec.md) and [`docs/reference/code-systems.md`](../reference/code-systems.md).

## Japan versus the United States

| Where | What differs |
|---|---|
| `clinosim/locale/us/` and `clinosim/locale/jp/` | Per-country epidemiology, reference ranges, code mappings, practice patterns (`care_practice.yaml`), code-status rates. Shared English and Japanese wording is in `clinosim/locale/shared/` |
| Inside a disease file | `drugs.first_line` under the `japan` and `us` slots, `target_los`, `outcome_benchmarks`; text fields with `en` and `ja` |
| Japan only | Care level, reference ranges, JLAC10, YJ and HOT drug codes, K-codes, health-checkup content, MEDIS disease key |
| United States only | ICD-10-CM, RxNorm, CPT, `clinosim/locale/us/ckd_under60_prevalence.yaml` |
| Hospital and staffing | `clinosim/config/hospital_small.yaml`, `hospital_operations.yaml`, `hospital_large.yaml`; per-country practice `clinosim/config/us.yaml`, `clinosim/config/japan.yaml` |
| Country logic in code | `clinosim/countries/jp/` (lab coding, drug order codes, triage) |
