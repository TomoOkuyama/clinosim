# Glossary of terms used in the YAML data files

[日本語](glossary.ja.md)

Plain-language meanings of the medical, coding and data-format terms and abbreviations that appear in clinosim's YAML data files and documentation. The YAML files point here from their `Terms:` header line and add the few terms specific to each file. Code lists are described in more detail in [Code systems](code-systems.md); the licences of bundled terminologies are in [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md). The meanings are general descriptions to help a non-specialist read the files, not clinical guidance.

## Care settings and hospital words

| Term | Meaning |
|---|---|
| Antibiogram | A table of how often each bacterium responds to each antibiotic in a hospital. |
| Code status / DNR / DNI | A patient's stated wish about resuscitation: full code (do everything), DNR (do not resuscitate: no chest compressions), DNI (do not intubate: no breathing tube), or comfort care only. |
| ED / ER | Emergency department / emergency room: where people arrive with urgent problems and are treated without an appointment. |
| LOC | Loss of consciousness: a person is briefly or longer not responsive (fainting, head injury). |
| MVC | Motor-vehicle collision (a road traffic accident). |
| MOUD | Medication for opioid use disorder: drugs such as buprenorphine that treat opioid dependence. |
| USPSTF | US Preventive Services Task Force: the body that issues US screening recommendations. |
| Kt/V | A dialysis dose: how much a dialysis session cleans the blood relative to the patient's body water; higher means more cleaning. |
| ICU | Intensive care unit: ward for the sickest patients, with constant monitoring. |
| Inpatient / outpatient | An inpatient is admitted and stays overnight or longer; an outpatient visits and goes home the same day. |
| Admission / discharge | Admission is the start of a hospital stay; discharge is the end, when the patient leaves. |
| LOS | Length of stay: number of days between admission and discharge. |
| Seed / preset | A seed is the number that starts the random generator, so the same seed gives the same data; a preset is a ready-made set of options. |
| Skilled nursing facility | A care home that gives nursing care after a hospital stay. |
| Step-down | Moving a patient from intensive care to a general ward, or switching a drug from a vein to the mouth. |
| Medicare / Medicaid / payer | Medicare is US public health insurance for people 65 and over; Medicaid is US public insurance for people with low income; a payer is the insurer that pays the bill. |
| Referral letter | The letter a doctor writes to send a patient to another facility or specialist (Japanese: 診療情報提供書). |
| Triage | Sorting arriving patients by urgency. ESI (Emergency Severity Index, 1 to 5) and JTAS (the Japanese equivalent) use 1 for most urgent. |
| Disposition | Where a patient goes after an emergency visit: home, admitted, transferred. |
| HAI | Healthcare-associated infection: an infection caught because of hospital care (for example a catheter infection). |
| Advance directive | A document in which a person states in advance the care they want or do not want, or names someone to decide for them when they cannot. A living will is about treatment; a health care power of attorney (HCPOA) names the person who decides. |
| POLST | Physician orders for life-sustaining treatment: a portable medical order, signed by a clinician, for a seriously ill or frail patient; it covers resuscitation and the level of treatment and follows the patient between care settings. |
| DNR / DNI / code status | Do not resuscitate (no cardiopulmonary resuscitation if the heart or breathing stops) / do not intubate (no breathing tube). Code status is the resuscitation status recorded for a hospital stay (for resuscitation, or not for resuscitation). |
| DPC | Diagnosis Procedure Combination: the Japanese per-diem payment system for acute hospitals, grouped by diagnosis. |
| PCP | Primary care physician: the family doctor. |
| Well-child visit | A routine check-up of a healthy infant or child (growth and vaccines). |
| Work-up | The tests ordered to find out what is wrong. |
| SOAP note | A doctor's note in four parts: Subjective (what the patient says), Objective (findings), Assessment, Plan. |
| HPI | History of present illness: the story of the current problem in a note. |
| MAR | Medication administration record: when each dose was actually given. |
| ADL | Activities of daily living: eating, bathing, walking and so on, used to describe how independent a patient is. |
| NPO | Nothing by mouth (no food or drink), for example before an operation. |

## Measurements, labs and vital signs

| Term | Meaning |
|---|---|
| AHI / polysomnography | Apnoea-hypopnoea index: breathing pauses per hour of sleep; polysomnography is the overnight sleep test that measures it. |
| Anion gap | A calculated blood value that helps find the cause of acid in the blood. |
| Apgar score | A 0 to 10 score of a newborn's condition at 1 and 5 minutes after birth. |
| CrCl / Cockcroft-Gault | Creatinine clearance: how much blood the kidneys clear per minute, estimated by the Cockcroft-Gault formula from age, weight, sex and creatinine. |
| CV (coefficient of variation) | Spread of repeated measurements as a fraction of the mean; biological CV is the natural variation within a person, analytical CV the measuring error of the test. |
| Hemolysis | Burst red blood cells in a sample, which make potassium read falsely high. |
| Lochia / fundal height / LMP | After birth: the vaginal discharge (lochia). In pregnancy: the measured height of the top of the womb (fundal height) and the last menstrual period (LMP). |
| LVEF | Left ventricular ejection fraction: the share of blood the main heart chamber pumps out with each beat (normal about 55 percent or more). |
| NIHSS | National Institutes of Health Stroke Scale: a 0 to 42 score of stroke severity, higher is worse. |
| Panic / critical value | A lab result so abnormal that the laboratory phones the clinician at once. |
| TcB | Transcutaneous bilirubin: jaundice level in a newborn measured through the skin. |
| Analyte | The substance a lab test measures (for example glucose or sodium). |
| Dipstick | A urine test strip whose colour pads are read to grade protein, blood, white cells and so on (1+ to 4+). |
| Specimen | The sample a lab test is done on (blood, urine, sputum, a wound swab). |
| Vital signs | Basic body measurements: temperature, pulse, blood pressure, breathing rate, oxygen saturation. |
| BP / SBP | Blood pressure / systolic (upper) blood pressure, in mmHg. |
| HR | Heart rate, in beats per minute (bpm). |
| MAP | Mean arterial pressure: the average pressure in the arteries, in mmHg. |
| SpO2 | Blood oxygen saturation measured through the skin, in percent. |
| BMI | Body mass index: weight in kg divided by height in metres squared. |
| GCS / JCS / AVPU | Scales for how awake a patient is: Glasgow Coma Scale (3 to 15, higher is better), Japan Coma Scale (0 to 300, higher is worse), and AVPU (Alert, Voice, Pain, Unresponsive). |
| ECG | Electrocardiogram: recording of the heart's electrical activity. |
| ESR | Erythrocyte sedimentation rate: a blood test of general inflammation (how fast red cells settle in a tube). |
| BI-RADS | Breast Imaging Reporting and Data System: a 0-6 scale for reporting mammograms; 0 means a recall for more imaging. |
| Reference range | The range of a lab result found in healthy people; results outside it are flagged high or low. |
| CBC / WBC / Hb | Complete blood count; white blood cell count (infection and inflammation); haemoglobin (oxygen-carrying protein, low in anaemia). |
| CRP | C-reactive protein: a blood marker that rises with inflammation or infection. |
| AST / ALT / ALP / GGT | Liver enzymes in the blood. High values suggest liver or bile-duct injury. |
| LDH / CK / CK-MB | Enzymes released by damaged tissue: lactate dehydrogenase (general), creatine kinase (muscle), CK-MB (heart muscle). |
| BUN / creatinine | Waste products measured to judge kidney function. |
| eGFR | Estimated glomerular filtration rate: how well the kidneys filter blood, in mL/min per 1.73 m2. Low means poor kidney function. |
| Na / K | Sodium / potassium in the blood (mmol/L). |
| HbA1c | Glycated haemoglobin: average blood sugar over about 3 months, in percent (or mmol/mol). Used to diagnose and follow diabetes. |
| LDL / HDL / TG / TC | Blood fats: low-density ("bad") cholesterol, high-density ("good") cholesterol, triglycerides, total cholesterol. |
| INR / APTT | Blood clotting times used to monitor anticoagulant drugs. |
| BNP | B-type natriuretic peptide: a heart-strain marker that is high in heart failure. |
| TSH | Thyroid-stimulating hormone: the main screening test for thyroid disease. |
| ABG / HCO3 | Arterial blood gas: oxygen, carbon dioxide and acidity of arterial blood; bicarbonate is the buffer measured with it. |
| ANC | Absolute neutrophil count: the infection-fighting white cells; low during chemotherapy. |
| AFP / PSA | Tumour markers in the blood (liver cancer / prostate cancer). |
| Troponin | A protein released when heart muscle is damaged; the key heart-attack blood test. |
| Culture / S / I / R | A lab test that grows bacteria from a sample; the result for each antibiotic is S (susceptible, the drug works), I (intermediate) or R (resistant). |
| Imaging: X-ray / CT / MRI / CXR | Radiograph; computed tomography (cross-section scan); magnetic resonance imaging; chest X-ray. |
| ENT | Ear, nose and throat (specialty). |
| z-score / LMS | How far a child's measurement is from the average of children of the same age and sex, in standard deviations; LMS is the growth-chart method that computes it. |

## Conditions

| Term | Meaning |
|---|---|
| ASCVD | Atherosclerotic cardiovascular disease: heart attack, stroke and artery disease caused by fatty build-up in arteries. |
| Bacteraemia | Bacteria in the blood. |
| DIC | Disseminated intravascular coagulation: widespread clotting and bleeding caused by a severe illness. |
| Febrile neutropenia | Fever while the neutrophil count is very low, usually after chemotherapy; an emergency. |
| G6PD deficiency | An inherited enzyme lack that makes red cells break down with some drugs. |
| Hyperkalaemia | Too much potassium in the blood, which can disturb the heart rhythm. |
| Carrier | A person with one copy of a recessive disease gene, who usually has no symptoms but can pass the gene on. |
| MI / ACS / PCI | Myocardial infarction (heart attack); acute coronary syndrome (heart-attack family); percutaneous coronary intervention (opening a blocked heart artery with a balloon or stent). |
| HF / CHF | Heart failure: the heart cannot pump enough blood. |
| AF / RVR | Atrial fibrillation (an irregular fast heart rhythm) / rapid ventricular response (the heartbeat is too fast). |
| COPD | Chronic obstructive pulmonary disease: long-term lung disease, often from smoking. |
| CKD / AKI | Chronic kidney disease (slow, lasting loss of kidney function) / acute kidney injury (sudden loss). |
| DM / DKA | Diabetes mellitus / diabetic ketoacidosis (a dangerous high-sugar, high-acid emergency). |
| MRSA / VRE / ESBL / CRE | Antibiotic-resistant bacteria: meticillin-resistant Staphylococcus aureus, vancomycin-resistant enterococci, extended-spectrum beta-lactamase producers, carbapenem-resistant Enterobacterales. |
| Myelosuppression / neutropenia | Reduced blood-cell production in the bone marrow (often from chemotherapy); neutropenia is the resulting low neutrophil count. |
| NSTEMI / ST elevation | Heart attack types seen on the ECG: ST elevation is a raised segment of the tracing; NSTEMI is a heart attack without it. |
| Oliguria | Very low urine output. |
| PE / DVT / VTE | Pulmonary embolism (a clot in the lung), deep vein thrombosis (a clot in a leg vein), venous thromboembolism (both together). |
| GI | Gastrointestinal: the stomach and bowels. |
| GERD | Gastro-oesophageal reflux disease: stomach acid rising into the gullet. |
| Septic shock | Sepsis with dangerously low blood pressure despite fluids. |
| Postpartum / puerperium | The weeks after childbirth. |
| Prevalence / incidence | Prevalence is the share of people who have a condition at a point in time; incidence is the number of new cases in a period (usually a year). |
| URI / UTI | Upper respiratory infection (a cold) / urinary tract infection. |
| ARDS | Acute respiratory distress syndrome: severe lung failure. |
| BPH | Benign prostatic hyperplasia: non-cancerous enlargement of the prostate. |
| OSA | Obstructive sleep apnoea: breathing stops repeatedly during sleep. |
| HTN | Hypertension: high blood pressure. |
| Sepsis | A life-threatening reaction to infection. |
| Comorbidity | Another long-term condition a patient has besides the main one. |
| SMR | Standardised mortality ratio: how many times more (or fewer) deaths than the general population of the same age and sex. |

## Staging scores and clinical scales

| Term | Meaning |
|---|---|
| Barthel Index | A 0 to 100 score of independence in daily activities; higher is more independent. |
| Braden / Morse scales | Nursing risk scores: Braden for pressure ulcers (lower is riskier), Morse for falls (higher is riskier). |
| CDR | Clinical Dementia Rating: 0, 0.5, 1, 2, 3; higher is more severe. |
| GOLD | Global Initiative for Chronic Obstructive Lung Disease: grades COPD severity from 1 (mild) to 4 (very severe). |
| NEWS2 | National Early Warning Score 2: a bedside score of how likely a patient is to deteriorate. |
| AJCC stage | Cancer stage I to IV from the American Joint Committee on Cancer: how far a tumour has grown and spread. |
| BCLC | Barcelona Clinic Liver Cancer staging for liver cancer. |
| CCS class | Canadian Cardiovascular Society class I to IV: how much angina (heart pain) limits activity. |
| Child-Pugh | Grade A, B or C of liver failure in cirrhosis (A mild, C severe). |
| EDSS | Expanded Disability Status Scale: disability score for multiple sclerosis (0 to 10). |
| mRS | Modified Rankin Scale 0 to 6: disability after a stroke (0 none, 5 severe, 6 death). |
| NYHA | New York Heart Association class I to IV: how much heart failure limits daily activity. |
| KDIGO | Kidney Disease: Improving Global Outcomes: the guideline body whose stages define CKD and AKI. |
| PHQ-9 / GAD-7 | Short questionnaires scoring depression / anxiety. |
| Archetype | In this simulator, a typical shape of a patient's course in hospital (smooth recovery, slow recovery, deterioration). |
| State variable / trajectory | A body measure the simulator tracks day by day (for example `inflammation_level`, `volume_status`, `renal_function`), usually a number from 0 to 1 (`volume_status` runs from -1 to +1); a trajectory is its change by day over a course. |
| Delirium | An acute confused state, often with reduced alertness, common in older or very sick hospital patients. |
| Differential diagnosis / prior | The list of conditions that could explain the findings; the prior is the starting probability of each before test results are known. |
| Marginal-preserving | A way of applying patient-specific adjustments so that the average over all patients stays equal to the authored overall rate. |
| Sex-locked code | A diagnosis code that only applies to one sex (for example a prostate disease), so it is never given to the other sex. |
| SOFA / SIRS | SOFA scores organ failure; SIRS are criteria for whole-body inflammation. |

## Drugs and dosing

| Term | Meaning |
|---|---|
| Calvert formula / AUC | Formula that sets a carboplatin dose from the target drug exposure (AUC, area under the concentration curve) and kidney function. |
| Escalation | Adding or intensifying a drug when the condition stays poorly controlled. |
| PO / IV / IM / SC | Routes of giving a drug: by mouth / into a vein / into a muscle / under the skin. |
| PRN | Only when needed (as required). |
| QD / BID / TID / QID | Once / twice / three times / four times a day. |
| NSAID | Non-steroidal anti-inflammatory drug (ibuprofen and similar painkillers). |
| ACE inhibitor / ARB | Two drug classes that lower blood pressure and protect the heart and kidneys. |
| DOAC | Direct oral anticoagulant: a tablet that prevents blood clots. |
| Antiplatelet / anticoagulant | Drugs that stop clots forming (aspirin-like / blood-thinning). |
| Chemotherapy regimen | A named combination of cancer drugs, for example FOLFOX. |
| Prophylaxis | Treatment given to prevent a problem, for example clot prevention after surgery. |
| SGLT2 inhibitor | A diabetes tablet that makes the kidneys pass sugar in the urine (for example empagliflozin). |
| IU / mg / mL | International unit / milligram / millilitre. |
| Statin / ezetimibe | Cholesterol-lowering drugs. |
| Vasopressor / inotrope | Drugs that raise blood pressure / strengthen the heartbeat; weaning is stopping them gradually. |
| VKA / PCC | Vitamin K antagonist (warfarin-type blood thinner) and prothrombin complex concentrate (a reversal product). |
| Wean (oxygen) | Gradually reducing oxygen or support as the patient recovers. |

## Codes, standards and data formats

| Term | Meaning |
|---|---|
| DICOM / modality | DICOM is the standard format of medical images; modality is the type of imaging machine (CR, CT, MR, US and so on). |
| AR(1) / Markov / lognormal / triangular | Statistical models used in the data files: AR(1) = next year's value depends on this year's; Markov = the next stage depends only on the current stage; lognormal = a distribution whose logarithm is normal; triangular = a value drawn between a minimum and a maximum, most often near a most-likely value. |
| Clamp | A hard lower and upper limit that a value may not leave. |
| CVX | The US vaccine code list of the CDC. |
| ICD-10 / ICD-10-CM | International Classification of Diseases, 10th revision (WHO), and its United States clinical modification: the diagnosis code lists. A code such as E11 means type 2 diabetes. |
| K-code | A surgery item of the Japanese medical fee schedule. |
| LOINC | A code list for lab tests and clinical observations (for example 4548-4 for HbA1c). |
| NANDA-I / NIC | Nursing diagnosis (NANDA-I) and nursing intervention (NIC) classifications; both are copyrighted. |
| qx | The probability that a person who has just reached age x dies before age x+1 (from a life table). |
| SNOMED CT | A very large clinical vocabulary of diseases, findings and procedures with numeric codes. |
| RxNorm | The US code list for medicines; each drug and strength has an RxCUI. |
| YJ / HOT | Japanese drug codes: YJ code from the MHLW price list; HOT code from the MEDIS drug master. |
| JLAC10 | Japan Laboratory Analyte Code 10: the 17-digit Japanese lab test code. |
| CPT / SSK | US procedure code list (CPT); Japanese procedure master of the Social Insurance Medical Fee Payment Fund (SSK). |
| UCUM | Unified Code for Units of Measure: standard spelling of units (mg/dL). |
| BCP 47 | Internet standard for language tags such as en-US or ja-JP. |
| HL7 / FHIR | Health Level Seven, the standards body; FHIR is its data-exchange format for health records, made of resources. |
| FHIR resource | One record type in FHIR: Patient, Encounter (a visit), Condition (a diagnosis), Observation (a lab or vital sign), MedicationRequest (a prescription), and so on. |
| Profile / JP Core / JP-CLINS | Extra rules on top of FHIR. JP Core is the Japanese national profile set; JP-CLINS is the Japanese clinical-information-sharing set. |
| US Core | The United States national FHIR profile set. |
| Validator | A program that checks FHIR files against a profile. |
| MHLW | Ministry of Health, Labour and Welfare (Japan). |
| CDC / CMS / FDA / NLM / AHA / ACC | United States bodies: Centers for Disease Control, Centers for Medicare and Medicaid Services, Food and Drug Administration, National Library of Medicine, American Heart Association, American College of Cardiology. |
| HCUP | Healthcare Cost and Utilization Project: US hospital statistics. |
| MEDIS / PMDA | Japanese organisations: Medical Information System Development Center (drug and code masters) and the Pharmaceuticals and Medical Devices Agency (drug labels). |
| Snapshot | A saved copy of an official code list (or the part of it clinosim uses) kept in the repository, so the tests can compare each display text with the owner's own text without internet access. |
| Display provenance | The record of where each display text of a code list comes from: a snapshot, a fetched package, a named authority, or clinosim's own wording (clinosim/codes/display_provenance.yaml). |
| Crosswalk | A table that maps the codes of one list to the codes of another (for example ICD-10 to a body-site code). |
| Manifest | The single list that describes every external terminology: its edition, where it is fetched, its checksum and its licence terms. |
| CIF | Clinical Intermediate Format: this simulator's own internal record of a patient's life, from which FHIR and notes are produced. |
| YAML | The plain-text file format of these data files: `key: value` lines; a line starting with # is a comment. |
| ZIP code | The US postal code (Japan: 郵便番号, written NNN-NNNN). |
| LLM | Large language model: the AI used to write narrative text when enabled. |
