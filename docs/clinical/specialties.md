# Clinical content by specialty

Japanese: [`specialties.ja.md`](specialties.ja.md). Index: [`README.md`](README.md).

For each specialty: the inpatient diseases, the emergency (ED) and outpatient conditions, the chronic diseases and their long-term course, and the supporting tables a change to a disease may also need. A file stem is the disease identifier (`sepsis.yaml` is the disease `sepsis`). Laboratory, drug, imaging and document content shared by all specialties is on the [cross-cutting page](cross-cutting.md); nursing is on the [nursing page](nursing.md).

Where the files are:

- Inpatient diseases: `clinosim/modules/disease/reference_data/` (36 files, one complete protocol per file).
- ED and outpatient conditions: `clinosim/modules/encounter/reference_data/` (47 files, one condition per file).
- Chronic and long-term course: `clinosim/locale/shared/longitudinal/` (see [chronic diseases](#chronic-diseases-and-long-term-course)).

How a disease file is laid out is explained in [editing and checking](editing-and-checking.md#how-a-disease-file-is-organized). ICD-10 primary codes are in brackets.

## Supporting tables of a disease

A disease id also appears in the tables below. A change to a disease may need a matching change in some of them; the generator does not stop if one is missing, the output is just poorer (the completeness test of [adding a disease](../recipes/disease.md) is what catches a gap when you add a disease).

| Clinical item | File | What it holds |
|---|---|---|
| Incidence, season, risk factors, body-size distributions | `clinosim/locale/us/demographics.yaml`, `clinosim/locale/jp/demographics.yaml` | Annual incidence per country with its source, seasonal modifiers, multipliers for smoking, alcohol and age, prevalence of chronic diseases by age band |
| Disease and complication names in notes | `clinosim/locale/shared/narrative_complications.yaml` | English and Japanese display name |
| Chief-complaint wording (Japanese variants) | `clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml` | Alternative phrasings of the presenting complaint |
| Admission physical examination | `clinosim/modules/document/reference_data/disease_exam.yaml` | Examination findings per disease |
| Pertinent negatives in the history | `clinosim/modules/document/reference_data/hpi_pertinent_negatives.yaml` | Negatives recorded in the history of present illness |
| Nursing diagnoses, care plan, patient education | `clinosim/modules/document/reference_data/clinosim-nursing-content.yaml` | Per-disease nursing content (see [nursing](nursing.md)) |
| Discharge instructions | `clinosim/modules/document/reference_data/clinosim-discharge-instruction.yaml` | Baseline text plus disease-specific text |
| Time scale of the stay | `clinosim/modules/clinical_course/reference_data/course_time_scale.yaml` | Ratio of Japanese to US stay length per disease and severity |
| Radiology report text | `clinosim/modules/imaging/reference_data/impression_templates.yaml` | Report templates per disease and modality (a new disease also needs a list entry in code, see [editing and checking](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change)) |
| Expected prevalence of risk factors and modifiers | `clinosim/modules/clinical_course/reference_data/archetype_modifier_prevalence.yaml`, `risk_factor_expectation.yaml`, `severity_modifier_expectation.yaml`, `prior_history_prevalence.yaml` | Calibration targets for the risk factors a disease file names |
| Differential diagnosis | `clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml` | Prior probabilities of competing diagnoses |
| Organism-specific diagnosis codes | `clinosim/modules/diagnosis/reference_data/organism_pneumonia_codes.yaml`, `organism_sepsis_codes.yaml` | Discharge codes by causative organism |
| Bedside and interventional procedures | `clinosim/modules/procedure/reference_data/procedure_rules.yaml` | Which procedure a disease or ED condition triggers |
| Length-of-stay benchmark | `clinosim/modules/validator/reference_data/los_benchmarks.yaml` | Reference stay length per disease and country used in the validation report |
| Comorbidities a stay surfaces | `clinosim/simulator/reference_data/implied_chronic_prevalence.yaml`, `chronic_propagation.yaml` | Chronic diagnoses added to the problem list |
| Co-disease in a mixed admission | `clinosim/simulator/reference_data/mixed_condition.yaml` | How the second disease is managed |
| Admission work-up | `clinosim/modules/order/reference_data/admission_order_sets.yaml` | Order sets (labs, imaging, supportive care) |

## Cardiology

| Clinical item | File | What it holds |
|---|---|---|
| Acute myocardial infarction [I21.9] | `clinosim/modules/disease/reference_data/acute_mi.yaml` | Presentation, severity, orders, antithrombotic plan, stay length, course |
| Atrial fibrillation with rapid ventricular response [I48.91] | `clinosim/modules/disease/reference_data/atrial_fibrillation_rvr.yaml` | Includes `ventricular_rate` and `antithrombotic_plan` blocks |
| Heart failure exacerbation [I50.9] | `clinosim/modules/disease/reference_data/heart_failure_exacerbation.yaml` | Diuretic and vasodilator treatment, congestion course |
| Cardiac rehabilitation (outpatient) | `clinosim/modules/encounter/reference_data/cardiac_rehabilitation.yaml` | Outpatient rehabilitation visits |
| Chest pain without cardiac cause (ED) | `clinosim/modules/encounter/reference_data/chest_pain_noncardiac.yaml` | ED work-up and disposition |
| Syncope (ED) | `clinosim/modules/encounter/reference_data/syncope.yaml` | ED work-up and disposition |
| Chronic onset: hypertension, ischemic heart disease, atrial fibrillation, heart failure | `clinosim/locale/shared/longitudinal/event/i10_onset.yaml`, `i25_onset.yaml`, `i48_onset.yaml`, `i50_onset.yaml` | Incidence by age band and sex with its source |
| Stage ladders | `clinosim/locale/shared/longitudinal/stage/heart_failure_i50.yaml`, `atrial_fib_i48.yaml`, `ischemic_heart_i25.yaml` | Transition probabilities between stages |
| Blood-pressure drug escalation | `clinosim/locale/shared/longitudinal/med/htn_escalate_third_agent_i10.yaml`, `htn_escalate_fourth_agent_i10.yaml` | When a third and a fourth agent are added |
| Blood-pressure and lipid targets | `clinosim/modules/document/reference_data/chronic_control_targets.yaml` | Targets per country used in outpatient notes |

## Pulmonology and respiratory medicine

| Clinical item | File | What it holds |
|---|---|---|
| Bacterial pneumonia [J18.9] | `clinosim/modules/disease/reference_data/bacterial_pneumonia.yaml` | Antibiotics by country, oxygen and ventilation course |
| Aspiration pneumonia [J69.0] | `clinosim/modules/disease/reference_data/aspiration_pneumonia.yaml` | |
| COPD exacerbation [J44.1] | `clinosim/modules/disease/reference_data/copd_exacerbation.yaml` | |
| Asthma exacerbation [J45.21] | `clinosim/modules/disease/reference_data/asthma_exacerbation.yaml` | |
| Influenza [J10.1] | `clinosim/modules/disease/reference_data/influenza.yaml` | |
| Pulmonary embolism [I26.9] | `clinosim/modules/disease/reference_data/pulmonary_embolism.yaml` | Anticoagulation and thrombolysis |
| Mild asthma attack, COPD exacerbation (ED) | `clinosim/modules/encounter/reference_data/asthma_attack_mild.yaml`, `copd_exacerbation_ed.yaml` | ED versions treated and discharged |
| Chronic onset and stages | `clinosim/locale/shared/longitudinal/event/j44_onset.yaml`, `j45_onset.yaml`, `clinosim/locale/shared/longitudinal/stage/copd_j44.yaml` | Incidence and COPD stages |
| Asthma control instruments | `clinosim/modules/document/reference_data/asthma-control-instruments.yaml` | Control questionnaires used in outpatient notes |
| Sleep apnea study | `clinosim/simulator/reference_data/sleep_study.yaml` | |
| Oxygen weaning | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | How oxygen is reduced during recovery (see [cross-cutting](cross-cutting.md#critical-care-resuscitation-and-code-status)) |

## Nephrology

| Clinical item | File | What it holds |
|---|---|---|
| Acute kidney injury [N17.9] | `clinosim/modules/disease/reference_data/acute_kidney_injury.yaml` | Renal state course, nephrotoxin handling, stay length |
| Dialysis for AKI | `clinosim/modules/renal/reference_data/renal_replacement.yaml`, `aki_response.yaml` | When renal replacement starts and how the kidney responds |
| Renal dosing of antibiotics | `clinosim/modules/renal/reference_data/renal_antibiotic_dosing.yaml` | Dose by creatinine clearance |
| Renal colic, urinary retention (ED) | `clinosim/modules/encounter/reference_data/renal_colic.yaml`, `urinary_retention.yaml` | ED conditions |
| Outpatient dialysis session | `clinosim/modules/encounter/reference_data/dialysis_session.yaml` | Maintenance dialysis visits |
| Maintenance dialysis share | `clinosim/locale/us/maintenance_dialysis_share.yaml`, `clinosim/locale/jp/maintenance_dialysis_share.yaml` | Share of advanced CKD on dialysis per country |
| CKD anemia | `clinosim/modules/physiology/reference_data/ckd_anemia.yaml` | Hemoglobin course in CKD |
| CKD onset, stages | `clinosim/locale/shared/longitudinal/event/n18_onset.yaml`, `clinosim/locale/shared/longitudinal/stage/ckd_n18.yaml` | Incidence and stage transitions (its source list is a good model for citing) |
| Diabetic nephropathy | `clinosim/locale/shared/longitudinal/event/dm_nephropathy_e11_21.yaml` | |
| Renal drug rules | `clinosim/modules/drug_safety/reference_data/renal_medication_rules.yaml` | Drugs to avoid or reduce by renal function |
| Estimated GFR equation | `clinosim/locale/us/egfr_equation.yaml`, `clinosim/locale/jp/egfr_equation.yaml` | Equation used per country |

Electrolyte and acid-base derangements are lab values derived from the patient state; see [cross-cutting](cross-cutting.md#laboratory).

## Infectious disease and general internal medicine

| Clinical item | File | What it holds |
|---|---|---|
| Sepsis [A41.9] | `clinosim/modules/disease/reference_data/sepsis.yaml` | The file used as the worked example in [editing and checking](editing-and-checking.md#how-a-disease-file-is-organized) |
| Cellulitis [L03.90] | `clinosim/modules/disease/reference_data/cellulitis.yaml` | |
| Urinary tract infection [N10] | `clinosim/modules/disease/reference_data/urinary_tract_infection.yaml` | |
| Deep vein thrombosis [I80.20] | `clinosim/modules/disease/reference_data/deep_vein_thrombosis.yaml` | |
| Alcohol withdrawal [F10.239] | `clinosim/modules/disease/reference_data/alcohol_withdrawal.yaml` | |
| Viral upper respiratory infection, gastroenteritis, food poisoning (ED) | `clinosim/modules/encounter/reference_data/viral_uri.yaml`, `viral_gastroenteritis.yaml`, `food_poisoning.yaml` | |
| Uncomplicated UTI, vaccination, smoking cessation (outpatient) | `clinosim/modules/encounter/reference_data/uti_uncomplicated.yaml`, `flu_vaccination.yaml`, `smoking_cessation.yaml` | |
| Antibiotic choice | see [cross-cutting](cross-cutting.md#medications) | Empiric regimens, narrowing, step-down |
| Infection control | see [cross-cutting](cross-cutting.md#infection-control-and-hospital-acquired-infection) | Device-related infection rates and organisms |

## Gastroenterology and hepatology

| Clinical item | File | What it holds |
|---|---|---|
| Acute pancreatitis [K85.9] | `clinosim/modules/disease/reference_data/acute_pancreatitis.yaml` | |
| GI bleeding [K92.2] | `clinosim/modules/disease/reference_data/gi_bleeding.yaml` | |
| Ileus [K56.6] | `clinosim/modules/disease/reference_data/ileus.yaml` | |
| Decompensated liver cirrhosis [K74.60] | `clinosim/modules/disease/reference_data/liver_cirrhosis_decompensated.yaml` | |
| Abdominal pain, gastroenteritis, foreign-body ingestion (ED) | `clinosim/modules/encounter/reference_data/abdominal_pain_nonspecific.yaml`, `viral_gastroenteritis.yaml`, `foreign_body_ingestion.yaml` | |
| Colonoscopy screening (outpatient) | `clinosim/modules/encounter/reference_data/colonoscopy_screening.yaml` | |
| Chronic onset and stages | `clinosim/locale/shared/longitudinal/event/k21_onset.yaml`, `clinosim/locale/shared/longitudinal/stage/alcoholic_liver_k70.yaml`, `fibrosis_liver_k74.yaml` | GERD onset; alcoholic liver disease and fibrosis stages |
| GI and liver cancers | `clinosim/locale/shared/longitudinal/event/c15_onset.yaml`, `c16_onset.yaml`, `c18_onset.yaml`, `c22_onset.yaml`, `c25_onset.yaml` | See [oncology](#specialties-with-no-inpatient-disease-yet) |

## Endocrinology and diabetes

| Clinical item | File | What it holds |
|---|---|---|
| Diabetic ketoacidosis [E11.10] | `clinosim/modules/disease/reference_data/diabetic_ketoacidosis.yaml` | Includes `acid_base_type` |
| End of IV insulin in DKA | `clinosim/modules/metabolic/reference_data/ketoacidosis_resolution.yaml` | When the insulin infusion stops |
| Chronic onset | `clinosim/locale/shared/longitudinal/event/e11_9_onset.yaml`, `e03_onset.yaml`, `e78_onset.yaml` | Type 2 diabetes, hypothyroidism, dyslipidemia incidence |
| Diabetic complications | `clinosim/locale/shared/longitudinal/event/dm_nephropathy_e11_21.yaml`, `dm_neuropathy_e11_42.yaml`, `dm_retinopathy_e11_311.yaml` | |
| HbA1c and LDL trajectories | `clinosim/locale/shared/longitudinal/hba1c_trajectory.yaml`, `clinosim/locale/shared/longitudinal/labs/ldl_trajectory.yaml` | Year-by-year course |
| Escalation of diabetes and lipid therapy | `clinosim/locale/shared/longitudinal/med/dm_escalate_sglt2i_e11.yaml`, `dm_escalate_insulin_e11.yaml`, `lipid_escalate_ezetimibe_e78.yaml`, `lipid_escalate_high_intensity_e78.yaml` | Trigger thresholds and the drug added |
| Glycemic thresholds, insulin start | `clinosim/modules/physiology/reference_data/chronic_glycemic_thresholds.yaml`, `clinosim/modules/order/reference_data/insulin_initiation.yaml` | |
| Statins | `clinosim/modules/metabolic/reference_data/statin_monitoring.yaml`, `clinosim/modules/physiology/reference_data/statin_ldl_response.yaml` | Monitoring labs and LDL response |
| Retinopathy screening (outpatient) | `clinosim/modules/encounter/reference_data/diabetic_retinopathy_screening.yaml` | |

## Neurology and neurosurgery

| Clinical item | File | What it holds |
|---|---|---|
| Cerebral infarction [I63.9] | `clinosim/modules/disease/reference_data/cerebral_infarction.yaml` | |
| Hemorrhagic stroke [I61.9] | `clinosim/modules/disease/reference_data/hemorrhagic_stroke.yaml` | |
| Subdural hematoma [S06.5], surgical | `clinosim/modules/disease/reference_data/subdural_hematoma.yaml` | Has a `procedure` block |
| Onset-to-arrival time in stroke | `clinosim/simulator/reference_data/stroke_onset_to_arrival.yaml` | Delay between onset and arrival |
| Migraine, vertigo, concussion (ED) | `clinosim/modules/encounter/reference_data/migraine.yaml`, `vertigo.yaml`, `concussion.yaml` | |
| Chronic onset and stages | `clinosim/locale/shared/longitudinal/event/g20_onset.yaml`, `g35_onset.yaml`, `f00_onset.yaml`, `clinosim/locale/shared/longitudinal/stage/parkinson_g20.yaml`, `multiple_sclerosis_g35.yaml`, `dementia_f00.yaml`, `stroke_sequela_i69.yaml` | Parkinson disease, multiple sclerosis, dementia, stroke sequelae |
| Brain tumor | `clinosim/locale/shared/longitudinal/event/c71_onset.yaml` | |

## Surgery, orthopedics and trauma

| Clinical item | File | What it holds |
|---|---|---|
| Acute appendicitis [K35.80] | `clinosim/modules/disease/reference_data/acute_appendicitis.yaml` | Surgical; `procedure` block |
| Acute cholecystitis [K81.0] | `clinosim/modules/disease/reference_data/acute_cholecystitis.yaml` | Surgical |
| Severe industrial burn [T21.0] | `clinosim/modules/disease/reference_data/industrial_burn_severe.yaml` | |
| Hip fracture [S72.0] | `clinosim/modules/disease/reference_data/hip_fracture.yaml` | |
| Wrist fracture, surgical [S52.50] | `clinosim/modules/disease/reference_data/wrist_fracture_surgical.yaml` | |
| Crush injury of the hand [S67.2] | `clinosim/modules/disease/reference_data/crush_injury_hand.yaml` | |
| Elective knee arthroplasty [M17.9] | `clinosim/modules/disease/reference_data/elective_knee_arthroplasty.yaml` | |
| Vertebral compression fracture [M80.08], non-surgical | `clinosim/modules/disease/reference_data/vertebral_compression_fracture.yaml` | |
| Severe traffic accident [T07] | `clinosim/modules/disease/reference_data/traffic_accident_severe.yaml` | Has `external_cause` |
| Fall from height [T07] | `clinosim/modules/disease/reference_data/fall_from_height.yaml` | |
| Electrical injury [T75.4] | `clinosim/modules/disease/reference_data/electrical_injury.yaml` | |
| ED injuries | `clinosim/modules/encounter/reference_data/elderly_fall.yaml`, `traffic_accident_minor.yaml`, `minor_laceration.yaml`, `minor_burn.yaml`, `animal_bite.yaml`, `rib_fracture.yaml`, `eye_foreign_body.yaml`, `low_back_pain.yaml`, `chemical_exposure.yaml`, `epistaxis.yaml` | |
| ED orthopedics | `clinosim/modules/encounter/reference_data/ankle_sprain.yaml`, `shoulder_dislocation.yaml`, `wrist_fracture.yaml` | |
| Outpatient orthopedics and surgery | `clinosim/modules/encounter/reference_data/orthopedic_injection.yaml`, `preoperative_assessment.yaml`, `wound_care_followup.yaml`, `burn_dressing_followup.yaml`, `rehabilitation_outpatient.yaml` | |
| Surgical procedure wording | `clinosim/locale/shared/narrative_op_approach.yaml`, `narrative_op_implants.yaml` | Approach and implants in operative notes |
| Surgery wait, rehabilitation minutes | `clinosim/locale/us/care_practice.yaml`, `clinosim/locale/jp/care_practice.yaml` | `time_to_surgery_hours`, `rehab_session_minutes` per country |
| Osteoarthritis, osteoporosis onset | `clinosim/locale/shared/longitudinal/event/m17_onset.yaml`, `m81_onset.yaml` | |
| Post-discharge rehabilitation, functional ceilings | `clinosim/simulator/reference_data/post_discharge_rehab.yaml`, `adl_functional_ceilings.yaml` | |

## Psychiatry and toxicology

| Clinical item | File | What it holds |
|---|---|---|
| Depression, inpatient [F32.2] | `clinosim/modules/disease/reference_data/depression_inpatient.yaml` | |
| Psychosis, inpatient [F20.9] | `clinosim/modules/disease/reference_data/psychosis_inpatient.yaml` | |
| Anxiety and panic attack (ED) | `clinosim/modules/encounter/reference_data/anxiety_panic_attack.yaml` | |
| Suicidal ideation with depression (ED) | `clinosim/modules/encounter/reference_data/suicidal_ideation_depression.yaml` | |
| Psychotic or manic crisis (ED) | `clinosim/modules/encounter/reference_data/psychotic_manic_crisis.yaml` | |
| Opioid overdose and withdrawal (ED) | `clinosim/modules/encounter/reference_data/opioid_overdose.yaml`, `opioid_withdrawal.yaml` | |
| Chronic onset | `clinosim/locale/shared/longitudinal/event/f20_onset.yaml`, `f31_onset.yaml`, `f32_onset.yaml`, `f33_onset.yaml`, `f41_1_onset.yaml` | Schizophrenia, bipolar disorder, depression, generalized anxiety disorder |
| Delirium | `clinosim/modules/clinical_course/reference_data/delirium_derivation.yaml` | How delirium is derived during a stay |

## Primary care, screening and prevention (outpatient)

| Clinical item | File | What it holds |
|---|---|---|
| Annual health screening | `clinosim/modules/encounter/reference_data/annual_health_screening.yaml` | |
| Influenza vaccination | `clinosim/modules/encounter/reference_data/flu_vaccination.yaml` | |
| Mammography screening | `clinosim/modules/encounter/reference_data/mammography_screening.yaml` | |
| Vaccines and schedules | `clinosim/modules/immunization/reference_data/ed_vaccine_doses.yaml`, `vaccination_precautions.yaml`, `vaccination_visit.yaml`, `clinosim/locale/us/immunization_schedule.yaml`, `clinosim/locale/jp/immunization_schedule.yaml` | |
| Allergic reaction (ED) | `clinosim/modules/encounter/reference_data/allergic_reaction_mild.yaml` | |
| Outpatient visit content | `clinosim/modules/document/reference_data/visit_reason_soap.yaml`, `chronic_soap_templates.yaml` | SOAP-note wording by visit reason and by chronic disease |
| Follow-up at each clinic visit, specialty routing and visit cadence | `clinosim/locale/shared/chronic_followup.yaml`, `specialty_routing.yaml` | What happens at a chronic-care visit |
| Home medications for chronic disease | `clinosim/locale/shared/chronic_medications.yaml` | Home drugs by ICD code |
| Family and social history | `clinosim/modules/family_history/reference_data/family_history.yaml`, `clinosim/modules/sdoh/reference_data/social_history.yaml` | |

## Chronic diseases and long-term course

Chronic diseases are modelled year by year as patterns: an onset event (incidence by age band and sex), stage ladders (transition probabilities), drug-escalation rules and continuous trajectories. The engine is described in [`docs/reference/longitudinal.md`](../reference/longitudinal.md) and `clinosim/locale/shared/longitudinal/README.md`. Each pattern file cites its epidemiology in its header comment or a `source:` list at the end.

| Clinical item | Files | What it holds |
|---|---|---|
| Onset events (35) | `clinosim/locale/shared/longitudinal/event/` | Named by ICD-10 (for example `i50_onset.yaml`); cancers c15, c16, c18, c22, c25, c34, c50, c61, c67, c71; metabolic, mental, neurological, respiratory, digestive, musculoskeletal, renal and diabetic-complication onsets |
| Stage ladders (19) | `clinosim/locale/shared/longitudinal/stage/` | CKD, COPD, heart failure, atrial fibrillation, ischemic heart disease, liver disease, dementia, Parkinson disease, multiple sclerosis, stroke sequelae, and cancer stages |
| Drug escalation (6) | `clinosim/locale/shared/longitudinal/med/` | Hypertension, diabetes and lipid escalation |
| Continuous trajectories | `clinosim/locale/shared/longitudinal/hba1c_trajectory.yaml`, `labs/ldl_trajectory.yaml`, `vitals/sbp_trajectory.yaml`, `anthropometry/bmi_drift.yaml` | |
| Stage derived from labs | `clinosim/modules/longitudinal/reference_data/stage_from_labs.yaml` | Which lab values place a patient in a stage |
| Stage to severity score | `clinosim/modules/patient/reference_data/stage_severity.yaml` | |
| Stage wording | `clinosim/locale/shared/condition_stage_labels.yaml`, `narrative_stage_tokens.yaml` | |
| Earliest onset age, comorbidity progression, mortality | `clinosim/locale/shared/chronic_onset_min_age.yaml`, `comorbidity_progression_multipliers.yaml`, `condition_mortality_smr.yaml`, `actuarial_life_table.yaml` | |
| Single-gene diseases | `clinosim/locale/shared/single_gene_diseases.yaml` | |
| Mutually exclusive diagnoses | `clinosim/modules/population/reference_data/condition_mutex.yaml` | |

## Specialties with no inpatient disease yet

There is no inpatient disease file for the specialties below. Adding one is an addition, not an edit: follow [Add a disease](../recipes/disease.md). Some of their content already exists in other forms and is listed here so you can adjust it.

| Specialty | Status | Existing content |
|---|---|---|
| Obstetrics | No inpatient disease. Delivery is generated by dedicated logic | `clinosim/locale/shared/perinatal.yaml` (delivery encounter, procedures, scheduling, postpartum depression screening), `clinosim/locale/shared/pregnancy_substitutions.yaml`; overview in [`docs/reference/oncology-obstetric-service-lines.md`](../reference/oncology-obstetric-service-lines.md). The delivery logic is in Python: `clinosim/simulator/perinatal.py` |
| Neonatology | No inpatient disease | `clinosim/modules/newborn/reference_data/newborn_screening.yaml` (bilirubin, congenital heart screen, eye prophylaxis, metabolic screen, hearing, Apgar, vitamin K); ED `clinosim/modules/encounter/reference_data/neonatal_fever.yaml` |
| Pediatrics | No inpatient disease | `clinosim/modules/pediatric/reference_data/pediatric_schedule.yaml` (well-child visits), `clinosim/modules/order/reference_data/pediatric_dosing.yaml`, `clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml`, `clinosim/modules/population/reference_data/anthropometric_reference.yaml` (growth), `clinosim/config/pediatric_cutoff.yaml` (age below which a patient is a child) |
| Oncology | No inpatient disease; cancers exist as chronic onset and stage patterns with outpatient chemotherapy | Onset and stages in `clinosim/locale/shared/longitudinal/`; regimens `clinosim/locale/shared/chemo_regimens.yaml` (cycle schedule, drugs, premedication); carboplatin dosing `clinosim/modules/order/reference_data/calvert_dosing.yaml`; nadir of the blood counts `clinosim/modules/physiology/reference_data/chemo_myelosuppression.yaml`, `neutrophil_fraction.yaml` |
| Ophthalmology | Screening only | `clinosim/modules/encounter/reference_data/diabetic_retinopathy_screening.yaml`, `eye_foreign_body.yaml` |
| Rehabilitation | Outpatient only | `clinosim/modules/encounter/reference_data/rehabilitation_outpatient.yaml`, `cardiac_rehabilitation.yaml` |
| Radiology | Screening only | `clinosim/modules/encounter/reference_data/mammography_screening.yaml` |
| Dermatology, otolaryngology, urology, hematology, rheumatology, other specialties | No dedicated disease or condition file. Some appear only as a department label or as an ED condition (for example epistaxis, renal colic) | Nothing to edit; a new condition would be an addition (disease or ED/outpatient condition recipe) |

## Triage and the emergency department

| Clinical item | File | What it holds |
|---|---|---|
| Triage levels | `clinosim/modules/triage/reference_data/triage_protocols.yaml` | JTAS 1 to 5 for Japan, ESI for the United States, arrival modes, severity-to-triage distribution |
| Outpatient visit length | `clinosim/locale/us/ambulatory_visit_length.yaml`, `clinosim/locale/jp/ambulatory_visit_length.yaml` | |
| Outpatient order timing | `clinosim/simulator/reference_data/outpatient_order_timing.yaml` | |
| Default disposition | `clinosim/locale/shared/encounter_disposition_defaults.yaml` | |
| Treatment intent wording | `clinosim/locale/shared/treatment_intents.yaml` | |
| Timed items allowed after an encounter ends | `clinosim/modules/encounter/reference_data/rules/temporal_allowances.yaml` | Not a condition file |
| Triage pain model | in code, see [editing and checking](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change) | |
