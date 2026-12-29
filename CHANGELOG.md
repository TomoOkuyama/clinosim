# Changelog

All notable changes to **clinosim** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Versioning policy (from v0.4.0 onward)

Version numbering is scoped to the **CIF ↔ narrative-CIF consistency
contract**, since narrative CIF is generated from structured CIF via the
`narrate` pipeline and downstream consumers key on both together.

- **MINOR bump (`0.n` → `0.(n+1)`)** — the change **breaks CIF ↔
  narrative-CIF consistency**. An existing narrative CIF is no longer
  valid against the new structured CIF (schema drift, field
  add/remove/rename, semantic value change, RNG cascade). A fresh
  `narrate` run is required to restore consistency.
- **PATCH bump (`0.n.x` → `0.n.(x+1)`)** — the change **preserves CIF ↔
  narrative-CIF consistency**. Structured CIF is byte-unchanged (or
  changes only in fields that the narrative CIF does not surface), so
  the existing narrative CIF still holds. FHIR-emit-only changes,
  opaque-id migrations, bug fixes that leave CIF intact, downstream
  format changes.
- **MAJOR bump** — reserved for incompatible API changes at the Python
  module boundary (import path removals, function signature breaks).
  CIF/FHIR schema changes without API breaks stay at MINOR.

Determinism guarantee: for a given `(seed, hospital_config, country,
start, end, population)` tuple, the structured CIF must be byte-identical
across PATCH-only releases within the same MINOR line. MINOR releases
may change structured CIF but must document the drift here.

Historical note: releases before v0.4.0 used a simpler "CIF or FHIR
byte-output change ⇒ MINOR" rule and are not retroactively renumbered.
The initial v0.5.0 tag (2026-08-27, Issue #854 Bucket A+B closeout) was
cut before this policy was formally documented and has been renumbered
to v0.4.1 to align with the new policy — the Bucket A+B changes are
FHIR-emit-only, so CIF↔narrative-CIF consistency is preserved.

## [Unreleased]

## [0.9.0] - 2026-12-30

### Highlights

- **Incremental generation (META #5132).** `clinosim simulate --save-state HOME` saves the engine state of a run, and `--resume HOME --end DATE` continues it and writes only what changed (new and changed resources, a list of deleted ones). The first output with its deltas applied equals one run over the whole period, only the patients the new days affect are recomputed, and only their records whose output can have changed are written (#5157, #5159, #5165, #5179, #5188, #5198, #5210, #5298, #5303, #5304, #5315). On a laptop, one more day takes 5 s after six years of 300 US patients, and one more year 40 s; that year takes about 23 s of one long run.
- **Loading into a FHIR server.** The new `clinosim load` sends a generated cohort to any FHIR R4 server, applies deltas and deletions, remembers per server what it has loaded, and can use the Bulk Data `$import` operation (#5125, #5176, #5200, #5208).
- **The simulation no longer depends on the end date.** A stay open at the end is simulated whole and shown as in progress, and vaccination, checkup and scheduled-visit dates are the same whatever the end date is (#5143, #5178, #5181, #5191, #5229).
- **Lower, better-founded inpatient mortality and stay lengths.** No death hazard is added after the planned stay, the drawn stay length is rounded instead of cut, and a compressed course covers all of its authored days (#5187, #5213, #5234, #5240).
- **New clinical content.** Acute myocardial infarction stays record their PCI, CABG or drug treatment; Japan has elective knee admissions; FOLFOX, CarboPem and temozolomide lower the blood counts; smoking-cessation visits prescribe (#5164, #5167, #5168, #5180).
- **Faster generation**, of large populations and long periods most of all, and commands start about a second faster (#5221, #5222, #5239, #5299, #5309, #5316).
- **More values in YAML.** The remaining tunable clinical values of the simulator and the modules moved from Python into validated YAML files (#5174, #5182, #5189, #5195, #5216, #5220).

### For data users

This section is written for people who use the generated data. The entries further down list every change by pull request.

#### What changed in the data (CIF drift)

- The end of the period. Results reported after the end day are withheld for every stay, community deaths are drawn for whole calendar years, and output near the end date differs from 0.8.0.
- Inpatient stays. Heart-failure patients are no longer diuresed past normal and discharged tachycardic, and their physiology at discharge is normal; mortality falls, mostly in the United States (for example acute MI from about 9 % to about 5 %, bypass stays from about 19 % to about 5 %); the drawn stay length is rounded to the nearest day instead of cut; compressed courses sum the days they cover.
- Medication. Archetype-started intravenous antibiotics end when the patient has improved, a COPD exacerbation steps down to an oral antibiotic in hospital, a discharge no longer restarts a held drug beside one it must not be combined with or before the kidneys have recovered, orders stay inside their stay, and Japanese warfarin patients have their INR around the middle of their own Japanese range.
- Vaccination. Dates, lots and the number of doses differ; the hidden label of a vaccination visit is `vaccination_visit` and of a health checkup `health_checkup`, not `known_disease`; a record lists only the doses known by its own date; a synthesised vaccination visit is its own record; empty vaccination visits are gone. US infant pneumococcal doses from 2023-06-27 are PCV20.
- The patient in a record. A record holds the patient as they were at its own visit: a condition, home medication or drug-safety entry that a later visit of the same year adds is no longer in the records before it, and the age, height, weight and BMI of a child born during the run are those of the visit.
- Children. Morphine, hydroxyzine, naproxen, nitrofurantoin and lorazepam are dosed by weight, and nine more drugs are not given below an age.
- Chronic kidney disease that begins during the run starts mild, so a patient with near-normal kidney function no longer reaches kidney failure within weeks. The number of Japanese dialysis patients no longer grows year by year in a long run.
- Newborns. A child born during the simulation has a `POP-NNNNNN` id and MRN like every other patient, with the mother in `mother_patient_id` (before: `<mother>-BABY`).
- Visits. New burn dressing checks and cessation follow-ups; the knee injection visit is coded M17, and in Japan is held at the Japanese rate and gives sodium hyaluronate; Japanese health checkups happen once per person and fiscal year on a clinic day between May and December; an elective admission no longer repeats the tests of its pre-operative visit.
- History. A stroke after a stroke is recorded as a recurrence; a record's longitudinal history ends at the year of its visit; a condition a stay adds is on later records of the same year; 15 % of US ketoacidosis admissions have three earlier ones.
- CSV. Every table has a new `record_id` column after `patient_id`. Readers that use column positions must be updated.

#### Is v0.8.0 data comparable?

- Not record by record: the same seed gives different patients and records, so a patient or encounter of a 0.8.0 build has no reliable counterpart.
- Not for in-hospital mortality, length of stay, vaccination counts or the number of CIF records: they moved on purpose.
- Narrative CIF generated with 0.8.0 must be regenerated with `clinosim narrate` against structured CIF from this release.
- A state saved with `--save-state` belongs to the version that wrote it. Start again with `--save-state` on a new HOME after an upgrade.
- The CIF schema version stays 1.

#### Terminology editions

- No bundled edition changed. LOINC 2.83 (published 2026-08-19) is still the newest LOINC release on 2026-12-27 (#5092).
- What the presets depend on is unchanged: US presets need nothing downloaded first; JP presets need `clinosim terminology fetch --country jp` once. Releases attach no dataset files or code catalogs: build your own with `clinosim dataset build <preset>`.
- Japanese data is now generated and validated with the JP-CLINS package `jp-eCSCLINS.r4` 1.13.0, the one the owner's validation guide names. Run `clinosim terminology fetch --country jp` once after upgrading. The generated data does not change (#5306).

### Preset figures (commit `a347a8fd4`)

Counted with `scripts/dataset_figures.py`; the presets are rebuilt and re-counted at the release commit. `us-100`: 50 patients, 84 records, no inpatient stay, eval 87.8 (PASS). `us-1000`: 670 patients, 1,773 records, 26 stays (mean 7.4 days), 4 deaths, eval 95.5 (PASS). `jp-100`: 38 patients, 127 records, 2 stays, eval 96.9 (PASS, was 93.8). `jp-1000`: 529 patients, 2,101 records, 27 stays (24 finished, mean 10.4 days), 5 deaths, eval 100.0 (PASS, was 93.8). The JP-CLINS laboratory axis passes for every laboratory Observation of both JP presets (366 of 366, 6,926 of 6,926) and the strict gate exits 0.

### Cohort checks

- Three seeds of 3,000 people over two years, both countries: `scripts/verify_medical_stats.py --multi` puts the median inside the band in 25 of 25 US rows and 24 of 24 JP rows, and no row is wider over the seeds than its band. In the same six cohorts no dose of an antihypertensive, beta blocker, diuretic or nitrate is given at a latest systolic pressure below 90 mmHg.
- A per-patient reading of stratified samples of both countries found the six clinical defects fixed above (#5325, #5326, #5330, #5331, #5335, #5338); the remaining low-severity points are collected in #5329.
- Nightly jobs, the US Core and JP compliance gates, the JP and US FHIR validations and the HAPI FHIR load all pass on the release commit.
- Two runs with the same options are byte-identical apart from the metadata files that carry the run time.

### Known issues

- In a Japanese run of many years the number of patients on maintenance dialysis may fall slowly: 5 to 5 and 6 to 4 over five years in two cohorts of 3,000 people, against about 8 in the registry figure (#5318).
- Open: #4936 (a terminology owner's permission) and #4924 (the same for another source).
- Low-severity points of the release review, each plausible in a single record (#5329): every admission starts nil by mouth whatever the diagnosis (#5345); a child's take-home antibiotic states the unrounded weight-based dose (#5344); the stated stage of chronic kidney disease can change inside a year when the eGFR disagrees with the yearly stage (#5347); a thiazide and an angiotensin receptor blocker continue at a low sodium and a high potassium (#5346); only the hospital among the organizations has an address and a telephone number (#5348).
- The CSV tables have no column reference yet; the first line of each file names its columns (#5343).
- Japanese cohorts have slightly more chronic kidney disease and slightly less anxiety than the published bands; US chronic obstructive pulmonary disease admissions have a higher share of an intensive-care stay in the previous year than the published 2.1 to 2.3 % (#4714 did not change it).

### CIF drift (why this release is numbered as a MINOR)

Entries marked "CIF drift" below change the structured CIF for the same `(seed, hospital_config, country, start, end, population)`. Under the versioning policy above that makes this a MINOR release, and narrative CIF generated with 0.8.0 must be regenerated.

### Added

- `clinosim simulate --save-state HOME` saves the engine state of a run next to its outputs, one row per person, record and day of queued events, replaced only after every output is written; output without the option is unchanged (#5157, #5179, #5315).
- `clinosim simulate --resume HOME [--end DATE]` continues a saved run and writes the delta since the previous run to `HOME/deltas/<end>/`: new and changed FHIR resources with `_deleted.ndjson` and an `incremental` manifest block, the CIF and CSV of changed records, a catalog and `summary/cohort-summary.json`. Options not given come from the saved state, conflicting ones are refused, `--end` defaults to yesterday (#5159, #5165, #5188).
- A resume recomputes only the affected patients, reads and saves only the rows it needs, writes only the records whose output can have changed and reports their number in `cif/recompute.json`; `--full-recompute` recomputes everybody, gives the same delta and reports any patient the rule missed (#5190, #5198, #5210, #5279, #5298, #5302, #5303, #5304).
- `clinosim load OUTPUT --server URL` sends the generated FHIR NDJSON to any FHIR R4 server as Bundles of `PUT <type>/<id>` entries, with a dry run, retries, header and bearer-token authentication and a per-type summary (#5125).
- `clinosim load` applies `fhir_r4/_deleted.ndjson` after all upserts succeeded, records per server which delta is loaded, loads the pending ones first and refuses an older one; `--delete-after-load` removes the loaded files; a dataset home is locked while a command works on it, `HOME/deltas/latest` points to the newest delta, and the guide has a cron script (#5200, #5208).
- `clinosim load --method import` loads a cohort with the FHIR Bulk Data `$import` operation (tested with HAPI FHIR), with `--source-base-url` and `--import-timeout` (#5176).
- Every CSV table has a `record_id` column after `patient_id` (a CSV schema change) (#5165).
- The used-codes catalog lists orders, reports, encounter attributes, relationships, coded observation values, body sites, routes, reactions, every other coded element and every unit, and `clinosim catalog-codes` lists them for a release (units included); `fhir_r4/` is unchanged (#5131, #5135, #5140).
- Acute myocardial infarction stays record PCI, CABG or drug treatment with country-specific shares; angiography, the discharge note and cardiac rehabilitation follow the treatment; CIF drift (#5167).
- Smoking-cessation visits prescribe a nicotine patch or varenicline and have a return visit 2 to 4 weeks later; Japan uses its own yearly chance (1 %) and no varenicline between June 2021 and 29 October 2025; the transdermal route is coded; CIF drift (#5168).
- FOLFOX, CarboPem and temozolomide visits lower the white-cell, neutrophil and platelet counts by cycle day, fitted to the label rates; CIF drift (#5164).
- A minor burn's advised dressing check is held for a stated share of patients (0.5, a modelling convention) 2 to 3 days later; CIF drift (#5162).
- Japanese cohorts contain elective knee arthroplasty admissions with their pre-operative visit, and an elective admission reuses that visit's results; CIF drift (#5180).
- US patients admitted for diabetic ketoacidosis have three earlier such stays in 15 % of cases (derived from a Chicago cohort), which makes a treatment-resistant course more likely for them; the average mix of courses and Japanese output are unchanged; CIF drift (#5248).
- LLM-written `DocumentReference` resources carry a provenance tag, the export metadata names the narrative provider, `dataset build` accepts `--allow-legacy`, a rejected disease file is named in the error, and the missing-terminology message lists the optional downloads (#5203).
- Data files can record a modelling choice as a `metadata.sources` entry of kind `modelling_choice`, listed by `scripts/check_yaml_headers.py --modelling-choices` (#5209, #5218, #5232).

### Fixed

Simulation (CIF drift unless stated):

- A child is no longer given the adult dose of an anti-infective. Every anti-infective a protocol can write now carries a weight-based dose, a neonatal dose or an age below which it is withheld; levofloxacin, moxifloxacin and rifaximin are withheld below 18 years and a withheld drug is replaced by one a child can take, so a six-year-old is no longer discharged on levofloxacin 750 mg (#5265).
- The discharge antibiotic follows the culture: when the susceptibilities reported during the stay do not support the protocol's oral drug, the prescription takes an oral drug they do support or stays intravenous, and a Staphylococcus aureus bacteraemia leaves on 14 days of intravenous therapy counted from the last positive blood culture. In a US cohort of 600 the stays with a positive blood culture that left on a supported antibiotic went from 1 of 6 to 6 of 6 (#5267).
- A stay no longer steps down to an oral antibiotic that its own culture reports as resistant; CIF drift (#5294).
- Every drug that reached a child at the adult dose has a rule from a source: five are dosed by weight, nine are not given below an age, and ipratropium keeps its nebuliser dose, which is also a child's dose; CIF drift (#5296, #5320).
- A chronic kidney disease that begins during the run starts at stage G1 to G3a. Its stage was drawn from the mix of long-standing patients, so 17 of 29 such Japanese patients started at G4 or G5; CIF drift (#5321).
- During a gastrointestinal bleed the patient's own anticoagulant and anti-inflammatory painkiller are held: apixaban, rivaroxaban, dabigatran, edoxaban and warfarin for the stay, and NSAIDs for the stay and on the discharge prescription. A Japanese patient was given celecoxib on 13 days of a bleed and discharged on it (#5325).
- A dose of a blood-pressure-lowering drug (antihypertensive, beta blocker, diuretic or nitrate) is held when the latest systolic pressure is below 90 mmHg, also on the day of arrival, after the midnight round, in the final hours before a death and in an emergency department visit. 12 US and 11 Japanese doses in cohorts of 1,000 were given at such a pressure; now none is, and 76 and 61 are charted as held (#5326, #5335).
- The BNP of a patient with chronic heart failure stays at the level of the NYHA class (median 83, 235, 459 and 1,119 pg/mL for classes I to IV) outside an exacerbation and returns to it afterwards; it was in the normal range at almost every measurement (#5330).
- A BNP result is no longer reported as 0.0 pg/mL: the within-person variation of BNP (about 40%) is drawn on the log scale, with the same average and spread. 2 of 394 US and 4 of 888 Japanese results in cohorts of 3,000 were 0.0; now none is (#5338). CIF drift: BNP results.
- A usual blood pressure is drawn within the normal range for a child's age (12 to 20 % of the children were above the upper limit, now about 5 %) and keeps a pulse pressure of at least a quarter of the systolic value (3.8 % of the adults had one below 25 mmHg, for example 105/94) (#5331).
- A record holds the patient as they were at its own visit; what a later visit of the same year adds no longer appears in it (#5285), and a child born during the run has the age, height, weight and BMI of the visit in the CIF and in `patients.csv` (#5302); CIF drift.
- Surgical prophylaxis is given once, timed on the incision, instead of being repeated every morning of the stay (#5268).
- Co-trimoxazole is left off the discharge prescription and the outpatient renewal while the last potassium of the stay is at or above 5.5 mmol/L, because trimethoprim raises potassium (#5266).
- Chronic aspirin carries the low-dose tablet of its country: 81 mg in the United States, 100 mg in Japan (#5264).
- A stay's authored course no longer resolves volume, acid-base or glucose past normal into the opposite disturbance, so heart-failure patients are no longer diuresed into hypovolemia and discharged tachycardic (median discharge heart rate 135 to 88 in a Japanese cohort of 3,000; present in 0.8.0 as well) (#5253).
- A vaccination visit record is labelled `vaccination_visit` in the hidden truth and a health checkup `health_checkup`, instead of `known_disease` with no disease; FHIR output is unchanged (#5251).
- In-hospital mortality no longer rises when a stay runs past its planned length (#5187).
- The planned stay length is rounded to the nearest day instead of cut (#5234).
- A compressed disease course sums the authored days it covers instead of sampling one of them (#5213), and does not turn before its treatment change is ordered (#5240).
- An antibiotic started by a course archetype ends when the patient has improved, and no oral step-down is decided on a day the course replaces the antibiotic (#5166); the intravenous ceftriaxone of a COPD exacerbation switches to oral amoxicillin-clavulanate once the patient is stable (#5226).
- A held home medication is not restarted at discharge beside a drug it must not be combined with, and the second drug of such a pair is not started before the kidneys have recovered (#5245). A discharge keeps the home drug of a class instead of adding a second one, and leaves prophylaxis or discontinued aspirin off beside a DOAC (#5236); the yearly home medications do not put aspirin back beside a DOAC (#5243).
- Medication orders of a finished stay no longer start after the discharge or state an end after their stop, and a pending second phase is on the discharge prescription; the sepsis protocol records no CLABSI without a central line, and the acute kidney injury protocol no dialysis without an end (#5236).
- Japanese patients aged 70 or over, or with venous thromboembolism, have their INR generated around the middle of their own Japanese range (#5142).
- A patient's vaccination history up to a day no longer changes when the run ends later, a dose is given at a visit on or before its date (#5178), and a later vaccination no longer changes earlier records; empty vaccination visits are no longer written (#5191).
- A Japanese health checkup is held once per person and fiscal year on a clinic day between May and December, its HbA1c and LDL follow the yearly values, and a record's longitudinal history ends at the year of its visit (#5181).
- A scheduled admission is booked ahead, so the visit before it is held on its own day whatever the end date is (#5229).
- A child born during the simulation has a `POP-NNNNNN` id and MRN; a stroke after a stroke is a recurrence; US infant pneumococcal doses from 2023-06-27 are PCV20 (#5238).
- A chronic condition a stay adds, such as a stroke sequela, is on the problem list of later records of the same year (#5243). A dose held for hyperkalemia states the potassium that started the hold, low-dose aspirin beside celecoxib is accepted, and the hypertension stage and a restated CKD stage agree across a patient's records (#5207).
- The knee injection visit is coded by the patient's knee osteoarthritis (M17) (#5146); in Japan it is held at the Japanese rate from age 50 and gives sodium hyaluronate (#5228).
- Wrist fracture surgery is done under regional or general anesthesia, as its disease file says (#5197). Acute stroke is triaged at level 2 or higher acuity, and COPD does not start before age 40 (#5233).
- A chemotherapy Day-15 visit whose Day 8 was not seen no longer reads the count band of a previous year's cycle (#5161).

FHIR output and documents:

- A fact that a patient has once, such as the blood type, an allergy or a problem-list entry, is recorded at the earliest visit that carries it (#5284, #5298), and the family history rows of the CSV export sit with the earliest visit (#5287).
- A chronic prescription stays valid for the refills it authorises, so the pharmacy refills appear when they are due and not only after the next visit (#5290).
- An outpatient note states the follow-up interval planned at the visit, not the number of days to the visit the patient turned out to keep (#5283).
- A phased discharge dose is one dosage instruction per phase, and US influenza vaccine orders are coded with CVX; the ED disposition of an admitted patient names the ED diagnosis (#5233).
- `MedicationRequest.dispenseRequest.quantity` is stated for a dose in tablets, vials or mL with an exact count, eye-drop and ointment sigs carry a coded dose, and a bare amount in a Japanese administration reads as one dose (#5219).
- Procedures carry a category and no placeholder body site; Japanese dosage text and held-dose reasons use chart notation and words; a superseded order phase ends when it was stopped; blood gas and metabolic panel reports list their own requests; the type-and-screen report has a conclusion (#5175). A basic metabolic panel request is referenced by one report only (#5243).
- US text fields use readable wording for four SNOMED CT concepts whose preferred term reads awkwardly; `coding.display` is unchanged (#5204).
- Japanese notes call a BMI of 25 or more obese (肥満), following the Japan Society for the Study of Obesity, and the HbA1c wording cut-off is per country (US 5.7, Japan 5.6) (#5227).

Tools:

- `--seed` accepts 0 to 4294967295 in every command and in dataset manifests; other values give a usage error (#5139).
- `simulate` refuses an output directory inside the state or work directories of a dataset home, and the guide says what to run for LLM narratives after a resume (#5215).
- `clinosim eval` finds the condition-lab and warfarin results of a Japanese cohort by their JLAC10 coding and judges the INR by the Japanese range, so the clinical axis of a Japanese cohort is scored again (#5137, #5142). It judges the CKD and creatinine pairing by the eGFR for the patient's age and sex (#5321).
- `clinosim audit run` judges the HAI and antibiotic gates by events and reports "not evaluated" below 5 events; accepted Japanese-record notation is no longer reported (#5212).
- `scripts/verify_medical_stats.py`: `--multi` judges every band over several seeds (#5151); population rates are per simulated resident (#5217); mortality is judged from the deaths of all residents against the life table at the cohort's ages (#5154, #5246); US trauma counts emergency-department stays (#5152); the Japanese median-age, CKD and myocardial infarction rows have derived or registry bands (#5153, #5155, #5225); contraindicated pairs count only overlapping requests of two different drugs (#5138, #5236).

### Changed

- The simulation is independent of the end date: a stay open at the end is simulated whole and shown as in progress, results reported after the end day are withheld, and community deaths are drawn for whole calendar years; CIF drift (#5143).
- Generation of large populations is faster: admission checks use an index, newborn enrollment no longer walks the population after every event, and the FHIR export does less repeated work; output is unchanged (#5221, #5222, #5239).
- `clinosim simulate --cache-dir` is deprecated: `--save-state` and `--resume` give the same data as one longer run. The option will be removed in a future release (#5310).
- Tunable values moved into validated YAML files, with generated data unchanged: nursing scores (`nursing_scores.yaml`, #5174), narrowed antibiotic doses (`narrow_dose.yaml`, #5182), surgery, bedside procedures and rehabilitation (`procedure_parameters.yaml`, #5189), the module values outside the simulator (#5195), and the inpatient, vital-sign, emergency, outpatient and imaging values of the simulator (#5216, #5220).
- The LOINC update reminder opens in February and August, the release months LOINC names (#5247).
- The user-facing documentation is brought up to this release: the module and user pages (#5249), the measured delta sizes, deletions and running times of incremental generation (#5254, #5293, #5297, #5301, #5317) and the preset figures of the dataset cards, datasheet and ML guide (#5255).

### Development and documentation

- The HAPI FHIR load runs on pull requests that change the loading code (#5206); the resume equivalence tests are split by topic and chain three resumes over a year for both countries (#5231, #5244); the unit tests of a master push have 45 minutes (#5224); `.test_durations` is refreshed (#5144, #5235) and ruff is 0.17.8 (#5241).
- The FHIR server loading guide says that resource ids are unique within one dataset only, so each dataset needs its own server, database or partition (#5130); the design of incremental generation is documented (#5133).
- A test keeps severity modifiers off the seeded histories (#5230). Home medications and life events are immutable values (#5314).

## [0.8.0] - 2026-12-24

### Highlights

- **Determinism means "same options, same data" (META #4724).** Per-feature RNG isolation is no longer a requirement and the per-feature seeds of the population, stay, perinatal and roster code are replaced by the cohort, stay and phase generators, so the structured CIF of every cohort differs from 0.7.x for the same seed; narrative CIF generated with 0.7.x must be regenerated with `narrate`.
- **A versioned CIF.** `cif/metadata.json` carries `cif_schema_version` (currently 1) beside `clinosim_version`, and `clinosim.api` exports the hook types a plug-in is written against (#4595, #4596, #4590).
- **Records cut and timed consistently.** An open stay is cut at the snapshot, no order is dated after death or before its encounter, an analyte is ordered once per draw, and a result reported after the snapshot is held back (#3957, #3958, #3959, #4038, #4039, #4040, #4724).
- **Renal and drug-safety rules for doses and holds.** Intravenous antibiotics, discharge edoxaban and acamprosate, and continued home drugs are dosed or held by the label's creatinine-clearance tables, with the hold logged and stated in the notes (#4176, #4266, #4319).
- **Maintenance dialysis and chemotherapy.** A sourced share of CKD stage G5 patients is on maintenance dialysis with outpatient and inpatient hemodialysis, a dialysis hemoglobin target and circuit heparin, and GemNabP cycles follow the blood count with dose levels and re-check visits (#4644, #4645, #4646, #4655, #4656, #4657, #4665, #4674).
- **History and visits from the record.** The archetype-modifier history names are evaluated from what the record holds, admitted patients carry the history that precedes the window, and new outpatient visits (smoking cessation, orthopedic injection) are added while five unreachable protocols are removed (#4641, #4654, #4679).
- **Bundled terminology and documentation.** The JP YJ gate reads the product names of the bundled MHLW drug price list (formerly a MEDIS HOT-derived subset), a `NOTICE` and `THIRD_PARTY_TERMINOLOGIES.md` name each bundled terminology, and a guide for clinicians and contributor recipes are added (#4026, #4027, #4740, #4597, #4598, #4599).
- **Release-review corrections.** The whole-cohort review of the release candidate fixed potassium handling (supplements held while the potassium is high and given once it falls in treated ketoacidosis, outpatient renewals rechecking it), medication courses and refills (bounded discharge courses, renewals only when the supply runs out, reasons on held doses), overlapping visits, and the US alcohol, obesity, tobacco and E66 shares (#4758, #4759, #4761, #4762, #4763, #4766, #4773, #4776, #4781, #4782, #4783, #4785).
- **New gates.** The record invariants run on every pull request (`invariants` job) and nightly, the nightly validation uses HL7 validator 7.0.9, and the load-time typed validation of the disease protocols rejects a misspelled key (#3983, #4304, #4735, #4491, #4492, #4493, #4494, #4495).
- **US Core 9.0.0 coverage for US output.** US cohorts gain Provenance, Goal, CarePlan, MedicationDispense, QuestionnaireResponse, advance-directive and USCDI v6 patient, health-status and device resources, every resource that meets a US Core 9.0.0 profile declares it, and the validated sample's terminology errors go from 6 to 0; the structured CIF is unchanged by all of these (#4827, #4828, #4829, #4830, #4831, #4832, #4833, #4834, #4835, #4836, #4825, #4826).
- **One manifest for external terminologies.** `clinosim/codes/sources.yaml` records every edition, package pin, license fact and attribution; `clinosim terminology status / fetch / import / update --check / refresh` obtain, check and refresh them, every code display has a recorded origin, and the JP presets are built with the JP-CLINS packages (#4813, #4814, #4815, #4817, #4818, #4819).
- **Plain-language comments everywhere.** Every YAML data file carries a seven-label plain-language header and every Python module and public function a docstring, checked by `scripts/check_comments.py` with empty allow-lists (#4838, #4844, #4845, #4846, #4847, #4850, #4852).
- **Third-party content, notices and Japanese code sets.** Upstream files (SNOMED CT Global Patient Set, CDC CVX and ICD-10-CM, HL7 Terminology, LOINC, the national-holiday file) are bundled unmodified and read from, content that cannot ship is fetched, every output carries `THIRD_PARTY_NOTICES.txt`, and Japanese FHIR output uses Japanese code sets only (#4938, #4949, #4953, #4989, #4993).
- **Calibration to diagnosed prevalence and visit rates.** US and Japanese chronic conditions follow diagnosed prevalence (NCHS Data Briefs, MHLW Patient Survey 2023), follow-up intervals follow the surveys, and the population is built for the simulation start date (#5045, #5054, #5063, #5066, #5068, #5070).

### For data users

This section is written for people who use the generated data. The entries further down list every change by pull request.

#### What changed in the data (CIF drift)

- Same options no longer give the v0.7.x data. The determinism rule is now "same options, same data": the per-feature random streams of the population, stay, perinatal and roster code are replaced by cohort, stay and phase generators. Every cohort's structured CIF differs from 0.7.x for the same seed, so a cohort is not reproducible across the two lines.
- Calibration to diagnosed prevalence. US and JP chronic conditions now follow the prevalence of diagnosed disease (a record only carries a diagnosis the patient was given). US: NCHS Data Briefs 511 (hypertension) and 516 (diabetes), the CDC and NCHS FastStats kidney disease pages (CKD), BRFSS (dyslipidaemia, COPD). JP: MHLW Patient Survey 2023, table 159 (hypertension, diabetes, dyslipidaemia, COPD, CKD, depression). Expect lower chronic-condition counts per patient than in 0.7.5, and a CKD starting stage mix specific to each country.
- Visit cadence. JP stable chronic patients are seen about monthly (up to 12 visits a year); US type 2 diabetes is followed every 6 months (ADA Standards of Care 2025). The number of outpatient encounters per patient changes accordingly.
- Population and cohort. The population is built for the simulation start date; the US alcohol use disorder, obesity and tobacco shares follow NSDUH 2024, NHANES 2021-2023 and NHIS 2022; the E66 Condition is recorded at a sourced coding rate; JP smoking and alcohol rates are the country's own.
- Records cut and timed consistently. An open stay is cut at the snapshot, no order is dated after death or before its encounter, an analyte is ordered once per draw, a result reported after the snapshot is held back, visits no longer overlap an ED visit.
- Clinical rules. Renal dosing and holds for intravenous antibiotics, edoxaban, acamprosate and continued home drugs; potassium handling in treated ketoacidosis and outpatient renewals; bounded discharge courses and refills with reasons on held doses; maintenance dialysis for a sourced share of CKD G5 patients; chemotherapy cycles that follow the blood count; archetype-modifier history read from the record.
- Fixes found by the release-candidate review (CIF drift unless stated): a red-cell transfusion follows a hemoglobin below 7 g/dL or, in gastrointestinal bleeding and severe trauma, a shock index of 1.0 or more, instead of a flat probability at admission; cardiogenic and hemorrhagic shock show sustained hypotension and cardiogenic shock is treated with norepinephrine; NSAIDs from 20 weeks of pregnancy and ACE inhibitors, ARBs and warfarin during pregnancy are no longer ordered; emergency visits for a minor traffic accident, a dog bite and a fall in an older adult carry the injury as the diagnosis and the external cause as a secondary diagnosis (US and JP). Narrative-only: the visit note shows a screening questionnaire score and the positive postpartum-depression follow-up line, and the US death certificate lists the stay's procedures. FHIR-only: the Goals and the home device use of a patient who has died end at the date of death; US output codes hypertension with chronic kidney disease as I12.- / I13.- and hypertension with heart failure as I11.0, in every coded list.
- FHIR-only additions (CIF unchanged): US Core 9.0.0 resources and profile declarations for US output (Provenance, Goal, CarePlan, MedicationDispense, QuestionnaireResponse, advance directives, USCDI v6 elements); Japanese FHIR output uses Japanese code sets only.
- Japanese drug codes (CIF drift): YJ names and strengths now come from the MHLW drug price list bundled unmodified. 60 YJ codes that the list does not hold were replaced by listed products of the same ingredient, dosage form and strength. Most vaccines are not on the price list, so most Japanese Immunization resources now carry the vaccine name as text without a YJ coding (JP Core binds this element with strength preferred). Vitamin K 10 mg lost its code for the same reason.
- The CSV output applies the country's diagnosis-code mapping (US: F00 is written F03.90).
- New files in every build: `THIRD_PARTY_NOTICES.txt`; `cif/metadata.json` carries `cif_schema_version` (1).

#### Is v0.7.5 data comparable?

- Not record by record. The same seed gives different patients, so a patient or encounter of a v0.7.5 build has no counterpart in a 0.8.0 build.
- Not for chronic-condition prevalence or outpatient visit counts: the calibration above moved them on purpose. Do not pool the two releases or compare rates across them without saying so.
- Narrative CIF generated with 0.7.x must be regenerated with `clinosim narrate` against 0.8.0 structured CIF; the narrative and structured CIF of different releases are not consistent.
- Within the 0.8 line the same options give the same data (byte-identical except the wall-clock metadata files).
- Re-count any figure you quote on the version you use; the dataset cards and the datasheet state the commit each figure was counted at.

#### Terminology editions (added or updated since v0.7.5)

Bundled unmodified from the owner (the file is read at run time):
- ICD-10-CM: FY2027 (CDC / NCHS code descriptions file)
- LOINC: 2.83 (was 2.76); the release files LoincTableCore.csv, Part.csv, AnswerList.csv and the licence text
- SNOMED CT Global Patient Set: release 20260101 (new; CC BY-ND 4.0; US SNOMED CT displays out of the box)
- CVX: file dated 2026-09-10 (was 2026-06)
- HL7 Terminology (THO): 7.5.0 (new bundled CodeSystem files)
- US Core Implementation Guide: 9.0.0
- Cabinet Office national holidays file: through 2027 (new)

- MHLW drug price list (薬価基準収載品目リスト): edition of 2026-12-15, four files, under the Public Data License 1.0 (new; replaces the MEDIS-DC HOT master, which is no longer used)

Bundled snapshots and registries:
- RxNorm via RxNav: data of 2026-12-07
- CPT: 2024 (clinosim's own plain-language labels; no AMA descriptors; license status not confirmed)

Fetched by the user (not shipped):
- MHLW ICD-10 basic classification table, 2013 edition (kihon2013.xlsx): the Japanese ICD-10 names
- Medical procedure master (医科診療行為マスター) of the Health Insurance Claims Review and Reimbursement Services: the latest file the owner publishes (20261201 at release); `clinosim terminology fetch --country jp --update` moves to a newer one
- WHO ICD-10 2019 English titles, from the FHIR package fhir.tx.support.r4 0.37.0 (fetched with the Japanese terminologies)
- JP-CLINS 1.13.0, jpfhir-terminology 2.2608.0, JP Core 1.2.0 (JP-CLINS build 1.1.2-clins of JP Core for the validator), JP-eCheckup 1.7.0 (JAMI), JLAC10 (JSLM) from the jpfhir-terminology package
- SNOMED CT full release: user-imported, optional (licence is the user's)

Watch result on 2026-12-21 (`clinosim terminology update --check`): ICD-10-CM, RxNorm, US Core and HL7 Terminology are up to date; the others have no machine-readable listing and are checked by hand. No `terminology-update` issue is open.

#### What the presets depend on

- US presets (`us-100`, `us-1000`) need nothing downloaded first.
- JP presets (`jp-100`, `jp-1000`) need `clinosim terminology fetch --country jp` first (the Japanese ICD-10 names, the medical procedure master and the JP-CLINS, JP Core, JP-eCheckup and jpfhir-terminology packages, editions above). It runs once and takes about 10 seconds. Without them generation stops with the source, the fetch command and the owner's licence page.
- Releases attach no dataset files or code catalogs: build your own with `clinosim dataset build <preset>`.
- The terminology content in the output belongs to its owners; see `NOTICE`, `THIRD_PARTY_TERMINOLOGIES.md` and the `THIRD_PARTY_NOTICES.txt` of each build.

#### Known issues (open, all severity Low; none open at Medium, High or Critical)

Calibration and tools
- #5076 calibration residuals after the diagnosed-prevalence pass (US outpatient visit rate above the NAMCS-based expectation; JP stroke incidence and all-cause mortality against their bands)
- #4767 verify_medical_stats assumes a two-year window
- #4710 judge the medical-statistics bands over several seeds
- #4709 the contraindicated-pair count of verify_medical_stats ignores time
- #4726 the `--seed` range is not validated

Output content
- #4764 US output completeness and presentation gaps (round-up)
- #4765 JP output completeness and presentation gaps (round-up)
- #4977 JP output carries code systems that Japanese EHRs do not record (META)
- #4954 readable clinosim wording where the SNOMED GPS term reads awkwardly
- #4693 knee injection visit coded Z51.89 instead of M17
- #4701 elective admission repeats the pre-operative visit's tests

Clinical content
- #4716, #4717, #4721 antibiotic step-down and escalation gaps
- #4704 chemotherapy cycle ledgers keyed by cycle only
- #4699 acute_mi stays record no PCI or CABG although 70-75 % are benchmarked as PCI
- #4697, #4698 a minor-burn return advice and wound-care treatment entries that no visit reads
- #4694, #4692, #4700, #4712, #4714, #4715 feature gaps (JP rates for two visits, nicotine replacement at cessation visits, JP elective admissions, myelosuppression profiles, published shares for history names, history before the window)

Maintenance
- #4753 tier-2 clinical values still in Python (META)
- #4807 tooling and documentation findings of the open-source readiness review
- Licensing: #4936 (sources whose terms are still being confirmed with their owners: Morse Fall Scale, Barthel Index, CPT labels, DICOM) under META #4924; every other licensing issue is closed

#### Preset figures at the second release-candidate code (commit 8bd762ed9, counted by `scripts/dataset_figures.py`; first candidate 0aa360e2e and 0.7.5 figures in brackets)

- us-100: 50 patients, 82 CIF records, no inpatient stay, eval 87.8 PASS [first candidate identical; 0.7.5: 58 patients, 119 records, 2 stays, 91.6]
- us-1000: 671 patients, 1,698 records, 23 inpatient stays (22 finished, mean 6.57 days), 5 deaths, eval 95.5 PASS [first candidate 1,697 records, mean 6.80 days, 93.5 WARN; 0.7.5: 680, 2,519, 28, 4, 93.5]
- jp-100: 38 patients, 124 records, 2 inpatient stays, eval 93.8 PASS [first candidate identical; 0.7.5: 47, 88, 2, 93.8]
- jp-1000: 521 patients, 2,050 records, 26 inpatient stays (24 finished, mean 14.89 days), 3 deaths, eval 93.8 PASS [first candidate mean 14.80 days; 0.7.5: 593, 2,268, 38, 5, 93.8]
- JP-CLINS laboratory axis: 356 of 356 (jp-100) and 6,999 of 6,999 (jp-1000) laboratory Observations compliant, strict gate exit 0
- Patient and record counts differ from 0.7.5 for the reasons in the CIF drift section (a new random-stream layout, diagnosed-prevalence calibration and new visit cadences); the JP presets hold more outpatient records per patient. The 1000-patient presets reach 12 of the 36 inpatient disease protocols each (16 in 0.7.5), so rare protocols are not exercised by the presets.
- A 100-patient preset is a smoke-test fixture; do not estimate a rate from it.

#### Cohort checks at the release candidate (US and JP, p=1000, seed 42; re-run on the third candidate 41e918cc7 after the licensing changes, with identical results except the JP vaccine codings)

- `clinosim eval`: US 95.5 and JP 93.8, no axis lower than at the first candidate; JP clinical axis 69.2 because the condition-lab and warfarin checks find no LOINC laboratory in a JP cohort (known issue #5080).
- Determinism: a second generation with the same options differs only in the five generation-time files (US and JP).
- Medical statistics, five-seed means outside their band: US depression 16.1 (band 10-15), mi 7.2 (2-5), pneumonia 11.5 (3-10), trauma 189 (5-120, sanity band), visits per adult-year 4.87 (3.0-4.5), median age 45.2 (35-45); JP stroke 7.0 (2-6) and mortality 14.8 (9-13). US all-cause mortality (10.7), chronic heart failure (2.5) and JP CKD (1.0), anxiety, mi and sepsis are inside their bands.
- Violation counts of the fixes above on the seed-42 cohorts: all 0.
- HL7 FHIR Validator 7.0.9: JP (JP Core, JP-CLINS, JP-eCheckup) 6 of 6 profile checks passed; US (US Core 9.0.0) 9 of 9 passed.
- Generation speed against the second candidate (p=1000, seed 42, one year, simulate with CIF and FHIR, two alternating runs each): US 84.8 s to 81.5 s, peak memory 575 MB to 595 MB; JP 104.2 s to 107.8 s, peak memory 1,035 MB to 1,021 MB. Both are within 4 %.
- Clean install: the wheel installed in a new environment with an empty terminology cache generates US data at once and Japanese data after the one fetch command.

#### Earlier versions withdrawn

Versions 0.6.4 to 0.7.5 bundled text from third-party code lists whose owners do not allow redistribution without permission (MEDIS drug product names, the 医科診療行為マスター names, WHO ICD-10 titles and the MHLW Japanese ICD-10 names). 0.8.0 no longer ships them: the user installs them with `clinosim terminology fetch --country jp`. After 0.8.0 is published, the earlier versions are removed from PyPI; their git tags stay. Upgrade to 0.8.0 and run the fetch command once before generating Japanese data.

### CIF drift (why this release is numbered as a MINOR)

Most entries below change structured CIF for the same `(seed, hospital_config, country, start, end, population)` and are marked "CIF drift, a MINOR-class change"; the determinism change (Highlights) alone changes the CIF of every cohort. Under the versioning policy above this is a MINOR release. CIF ↔ narrative-CIF consistency is broken: narrative CIF generated with 0.7.x must be regenerated (`narrate`) against structured CIF from this release.

### Added

- US output includes US Core 9.0.0 `Provenance`: each authoring act gets author, author role, author time and author organization, with the facility as transmitter; FHIR-only, CIF unchanged (#4828).
- US output includes US Core 9.0.0 `Goal` and `CarePlan`: Goals are guideline-based treatment targets for chronic conditions (HbA1c, blood pressure, LDL, tobacco, alcohol), CarePlans hold the assessment and plan of each chronic follow-up visit and each discharge alive, both derived from the CIF with no random draws; FHIR-only, CIF unchanged, JP unchanged (#4830).
- US Patients carry the USCDI v6 demographic elements (individual sex, gender identity, tribal affiliation, interpreter needed, a middle name, an email contact) and the US Core sexual-orientation Observation, with shares from Gallup, Census ACS and the 2020 Census; a patient who needs an interpreter has their home language as preferred language; FHIR-only, CIF and JP unchanged (#4829).
- US output includes US Core `MedicationDispense` for take-home prescriptions (first fills, refills and fills not picked up), and renewed MedicationRequests carry the US Core medication-adherence extension; FHIR-only, CIF and JP unchanged (#4833).
- US output includes the USCDI v6 health status assessments from CMS, NCHS and CDC rates (wellness-visit social needs, PHQ-9, Exercise Vital Sign and disability screening as `QuestionnaireResponse` plus US Core screening-assessment Observations, pregnancy status and pregnancy intention); FHIR-only, CIF and JP unchanged (#4831).
- US output carries advance directives and preferences that agree with the recorded code status (the ADI DocumentReference, the ADI documentation, treatment-intervention-preference and care-experience-preference Observations and the portable-medical-order ServiceRequest); FHIR-only, CIF and JP unchanged (#4834).
- US implanted devices are US Core Devices with a synthetic GS1 UDI, linked from `Procedure.focalDevice`, and the hospital Organization and all Locations carry an identifier, phone and address; FHIR-only, CIF and JP unchanged (#4832). US FHIR resources without a narrative carry a generated one-line `text`, which clears the dom-6 warning (#4836).
- Every US resource that meets a US Core 9.0.0 profile declares it in `meta.profile` (lab, smoking status, occupation, screening-assessment and simple Observations, lab and note DiagnosticReports, DocumentReference, CareTeam, FamilyMemberHistory, ServiceRequest, Specimen, PractitionerRole); every US Core type is declared or excluded with a recorded reason, and a US microbiology report states the `LAB` category; FHIR-only (#4827).
- `clinosim terminology status / fetch / import`: `clinosim terminology fetch --country jp` downloads and verifies the JP-CLINS and jpfhir-terminology packages into a user cache and JP generation finds them there with no further setup; package versions come from the manifest and the sibling `fhir-jp-validator` development fallback is removed (#4814).
- `clinosim terminology update --check` reports whether a newer edition of each terminology source is published (US Core through the FHIR package registry, RxNorm through RxNav, ICD-10-CM through the CMS page), per source and never stopping on one failure; `--json` and `--fail-on-newer` are available (#4819). `clinosim terminology refresh SOURCE_ID` runs the refresh the manifest declares for each bundled source, a script (SNOMED CT and LOINC from tx.fhir.org, RxNorm, MEDIS) or a written manual procedure (#4817). `clinosim terminology validator --country CC --args` prints the validator flags from the manifest (#4836).
- A terminology sources spec and one manifest (`clinosim/codes/sources.yaml`) record editions, package pins, license facts and attribution for every external terminology, checked against every registry file, snapshot, pin file and the JP-CLINS gate; the JAMI package license facts are recorded in `NOTICE` (#4813). Every code-registry display has a recorded origin (bundled snapshot, fetched package, named authority or clinosim's own wording), checked offline together with the attribution in `NOTICE` and the `THIRD_PARTY_TERMINOLOGIES.md` counts; the check corrected seven WHO ICD-10 and two ICD-10-CM English displays and completed the three ICD snapshots (#4818).
- FHIR profile families are declared as data and a country may use only a family published for it; 19 of the 23 hard-coded country checks now read the country profile, the 4 kept are listed with a reason and guarded, and output is byte-identical (#4820).
- Content that clinosim does not ship can be marked fetch-required in the terminology manifest: commands that write codes then stop with the source, the fetch command and the owner's licence page when it is missing, and `clinosim terminology fetch` records a licence acknowledgement where the owner requires one; the JAMI packages and JLAC10 are fetched content for Japan (`clinosim terminology fetch --country jp`), JLAC10 display names follow the JAMI table, and `narrate` stops with fetch instructions when the packages are missing; no generated data changes (#4939, #4944).
- Upstream files are bundled unmodified and read through one cached loader: the SNOMED CT Global Patient Set (release 20260101, CC BY-ND 4.0) gives US output its SNOMED CT displays out of the box (a concept it does not list is written with its code only, and a SNOMED CT release or terminology server the user installs with `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` or `--tx-server URL` takes precedence), the CDC CVX file gives the English vaccine names (correcting CVX 158, 141, 45 and 88), the US Core package gives profile addresses and category displays, HL7 Terminology 7.5.0 gives the displays of HL7 code systems (a few follow HL7's lower-case, for example "patient objection", "unmarried"), the CDC FY2027 ICD-10-CM release file gives the English diagnosis names, the LOINC 2.83 Table Core, Answer File, Part File and licence give every English LOINC name, and the Cabinet Office national-holiday file gives Japanese clinic closing days (identical for 2000 to 2027); FHIR-only for the display texts, and two newborn CIF display fields that held SNOMED text are no longer stored (CIF drift, a MINOR-class change) (#4949, #4953, #4955, #4956, #4958, #4960, #4964).
- A scheduled terminology update watch opens one issue per bundled source and newer upstream edition, with monthly reminders for sources that have no machine-readable listing; no data change (#4963).
- `NOTICE` and `THIRD_PARTY_TERMINOLOGIES` (en and ja) carry, for each bundled source, the owner's required notice, the edition, the page read and the date (including the CPT copyright line and 2027 edition check, the DICOM trademark line, the Barthel Index contact and the EPDS and Morse Fall Scale terms), and every generated output directory carries a `THIRD_PARTY_NOTICES.txt` that names each source in use (CPT, DICOM, ICD-10, MEDIS-DC and the 医科診療行為マスター among them); no generated patient data changes (#4938, #4968, #4971, #4972, #4976, #4984).

### Fixed

- A held (`on-hold`) or refused (`not-done`) MedicationAdministration now states why the dose was not given in `statusReason[0].text`, in the cohort language: the CIF `hold_reason` through the hold-reason table (any reason with a text, a measured value as stored), and for a refused dose its refusal reason or, with none modelled, that the patient refused; before, the reason was dropped on 189 of 189 held doses of a JP cohort, a FHIR-only change (#4761)
- A CareTeam `name` is the localized care team label with the encounter start date (`多職種ケアチーム (2025-07-03)` in a JP cohort, `Multidisciplinary care team (2025-07-03)` in a US cohort) and no longer the English `Care team for encounter <encounter key>` on every JP CareTeam, which also exposed the internal encounter key (kept in `identifier`), a FHIR-only change (#4760)
- A calendar, post-discharge or wound-care visit is no longer placed inside an ED visit of the same patient, and an ED visit that would contain a visit of its day is simulated again from the same random state starting after that visit (CIF drift, a MINOR-class change) (#4763)
- The US alcohol use disorder prevalence is the NSDUH 2024 rate (12.9 % of men, 8.0 % of women aged 18 and over, 10.3 % overall) instead of about 16 % of adults: the `heavy` drinker share, which carries the F10.20 Condition, is 0.129 / 0.08 in the US lifestyle distribution, and the alcohol withdrawal admission rates are scaled by 1.5 so admissions per 1,000 population stay as sourced; a 5-seed measurement showed the shift reported in #4766 was sampling (v0.7.5 mean 14.2 %, candidate 15.0 %), the excess over the 5-12 % band was always there; CIF drift, a MINOR-class change (#4766)
- An outpatient renewal no longer carries an ACE inhibitor, an ARB or a potassium-sparing diuretic (spironolactone) forward after the patient's own potassium of 6.0 mmol/L or more, the threshold and classes of the inpatient hyperkalemia response (the spironolactone and candesartan labels contraindicate or warn on hyperkalemia): the renewal leaves the drugs out, the visit rechecks the potassium, and the drugs are renewed again once a result falls below the threshold; CIF drift, a MINOR-class change (#4759)
- The potassium chloride infusion of the diabetic ketoacidosis protocol is no longer given while the stay's own potassium is high: a potassium supplement dose is now held while the latest potassium resulted before it is at or above 5.0 mmol/L (the level the ADA / EASD / JBDS / AACE / DTS 2024 consensus report gives for starting replacement; the old free-text "Hold if K > 5.3" note was never evaluated) and until a first potassium has resulted, charted as a held dose with the potassium as its reason and given again once the potassium falls below the level, in both the US and the JP protocol; CIF drift, a MINOR-class change (#4758)
- The US adult obesity and current tobacco use shares match their sources (obesity 76.9 % to 41.4 %, current tobacco use 19.3 % to 10.6 % of adults, five-seed means): the BMI mean is set to the NHANES 2021-2023 obesity prevalence, `current` smoking to the NHIS 2022 rate, the verify script's US obesity metric no longer counts E66.3 overweight, and the acute-event rates of pneumonia, COPD exacerbation, MI and stroke are rescaled to the new shares (CIF drift, a MINOR-class change) (#4773)
- A bounded discharge course (35-day post-arthroplasty aspirin, 56-day PPI, 90-day iron, 90-day anticoagulant after VTE, 28-day enoxaparin and post-operative acetaminophen, 12-month DAPT after MI) is a home medication from discharge until its stated end, is dispensed one 30-day supply at a time and renewed by visits only inside that window, never after it, and each prescription is closed as completed; the apixaban first-week text is the first prescription's instruction instead of being repeated on renewals (CIF drift, a MINOR-class change) (#4762)
- The E66 (overweight / obesity) Condition is no longer recorded for every overweight and obese adult (about 74 % of US adults): it is recorded at the sourced coding rate of the measured BMI (4 % overweight, 44-74 % by obesity class) by the metabolic enricher alone; BMI and every obesity-dependent prevalence are unchanged, the community-mortality obesity weight reads BMI, and the verify script measures obesity from BMI (CIF drift, a MINOR-class change) (#4776)
- The serum potassium falls with insulin, fluids and the correction of the acidosis in diabetic ketoacidosis, through a new `potassium_status` physiology state axis authored by the DKA protocol (the ADA / EASD 2024 consensus report: a 1-2 mmol/L fall within 48 h), so the protocol's potassium chloride is given once the potassium is below 5.0 mmol/L instead of always being held; a potassium drawn late in a day, resulted with the next day's results, now holds the supplement doses charted after it; other diseases' potassium is unchanged (CIF drift, a MINOR-class change) (#4783)
- A visit that renews prescriptions renews a home medication only when its supply runs out (within 7 days of the end, after it, or for a changed dose), so a discharge prescription is no longer duplicated by an early renewal: renewals that overlap a supply of the same drug fall from 433 to 8 (US) and from 351 to 0 (JP) at seed 42 (CIF drift, a MINOR-class change) (#4785)
- A synthesised vaccination visit no longer overlaps another encounter of the patient: it starts at 10:00 when free, otherwise when the clashing encounter ends, or at the first free slot from clinic opening if that would run past closing (CIF drift, a MINOR-class change) (#4781)
- The ED phase of an emergency admission counts as time in hospital for the patient's other visits, so a dialysis or rehabilitation session that reaches it is replaced by the stay and a clinic, post-discharge, wound-care or stand-alone ED visit planned in it moves past the stay or is not held; an ED arrival no longer falls inside a dialysis session (CIF drift, a MINOR-class change) (#4782)
- A potassium supplement dose held until the stay's first potassium has resulted states its reason in Japanese in a JP cohort instead of in English; a test checks that every hold reason a reference YAML writes into a MAR has an English and a Japanese display (#4793)
- `clinosim eval`'s `medication_lab_coherence_warfarin` check judges each INR against the range of the patient's warfarin indication and age (the generator's `therapeutic_ranges`), only while warfarin is running and past its onset ramp, and skips readings whose own reference range is non-warfarin; the false WARN / FAIL on JP VTE, onset-ramp and post-stop readings is gone (#4768)
- An ED lab, imaging or treatment order and a direct-admission work-up order are no longer dated before the start of their encounter when the drawn placement offset is negative (the time is held at the encounter start after the draw, so the random stream is unchanged), and the specimen, result and report that follow the order move with it; CIF drift, a MINOR-class change (#3957)
- A lab panel DiagnosticReport no longer combines results and orders of the emergency Encounter and the inpatient Encounter of a patient admitted from the emergency department (panel members are grouped by day and Encounter through the ED-window predicate that routes the resources), a FHIR-only change (#3958)
- A body temperature, respiratory rate or SpO2 Observation is no longer dated after the end of its Encounter when the vital-sign set was taken at the very end of a short visit (the per-field time offset is bounded by the Encounter end), a FHIR-only change (#3959)
- A daily progress note no longer lists a drug as continued in the note that stops it, and its "was discontinued on day N" line appears once, in the note whose period holds the stop order, instead of in every later note (#3963)
- A daily progress note no longer reports a heart rate, respiratory rate, temperature or SpO2 that stays near its limit as a new finding one day and a resolved one the next: a finding is left only once the value is an `exit_margin` inside the limit, and a value in between states no course (#3964)
- The remaining intravenous antibiotics the protocols order are dosed for the Cockcroft-Gault creatinine clearance from their label tables: US cefazolin, ampicillin/sulbactam, levofloxacin, ciprofloxacin, cefotaxime, aztreonam and imipenem/cilastatin (FDA labels) and JP levofloxacin and ciprofloxacin (PMDA package inserts), with a per-dose mg band and an every-48-hours interval added to the dosing schema; a label's initial dose is given as written with the band dose at the order day's later slots, a band never makes an order more frequent, a one-time dose is not adjusted, and the drugs whose labels give no clearance table stay unchanged; CIF drift, a MINOR-class change (#3971)
- A venous thromboembolism that is not anticoagulated because the stay's principal diagnosis is an intracranial hemorrhage is now stated in the notes: the withhold and its reason (the hemorrhage rules out anticoagulation) are recorded in the safety-skip log, shown in the progress notes from the onset day and in the discharge summary's hospital course, and the discharge summary now also states the anticoagulant withheld for a bleeding complication; CIF drift (a safety-skip entry), a MINOR-class change (#3972)
- A drug stopped by a disease-course plan change or by the stroke antithrombotic plan (aspirin once the anticoagulant starts) is no longer charted as given until discharge: every `DISCONTINUE:` stop marker now ends the orders of its drug placed before it and removes their doses from the stop on, as a complication hold already did (the daily administrations are cut after the stay, so the random stream is unchanged), CIF drift, a MINOR-class change (#4015)
- A stay still open at the snapshot no longer holds progress notes, nursing shift notes, clinical impressions, intake / output records, procedures (the acute dialysis runs) or rehabilitation entries dated after the snapshot day: the CIF is cut at the snapshot as the labs, vitals and orders already were (AD-32), CIF drift, a MINOR-class change (#4038)
- No order is dated after the time of death: the death day's treatment escalation, archetype work-up and medication-change orders that an evening admission placed after the death time are removed after the day's draws, CIF drift, a MINOR-class change (#4039)
- A draw no longer orders one analyte twice: a chronic-condition monitoring test that several conditions name (potassium, creatinine) is ordered once per time, and a four-times-daily or three-times-daily monitoring slot at the time of a draw that already holds the analyte (glucose beside the morning basic metabolic panel) is not ordered, CIF drift, a MINOR-class change (#4040)
- A continued home medication and an admission order of the same drug and route class no longer both run: a scheduled order outranks an as-needed one (scheduled home acetaminophen is continued and no separate as-needed antipyretic order is written), and otherwise the admission order runs (nebulized albuterol replaces the home inhaler); the order kept states the other in a note and the home medication stays on the discharge prescription; a repeated step-up order of a running drug names the order it replaces as its prior order, and the replaced order ends at the switch (no random draw added or moved), CIF drift, a MINOR-class change (#4041)
- A daily progress note's Subjective respiratory line now decides new and resolved by the same entry limit and exit margin as the Objective findings (a respiratory rate or SpO2 hovering at its limit is no longer new one day and resolved the next, and the line agrees with the Assessment's course line), and a systolic blood pressure near its limit of 90 mmHg is left only above 95 mmHg like the other vitals; the structured CIF is unchanged (#4016)
- The antibiotics a hospital-acquired infection starts (the empirical and culture-narrowed regimens) are now dosed for the Cockcroft-Gault creatinine clearance by the same renal rule as the protocol antibiotics, and their administrations follow the adjusted dose and interval; cefepime, ordered only there, gets its bands from the US label (Table 2) and the JP package insert (7.1); CIF drift, a MINOR-class change (#4019)
- The death discharge summary's treatment course now states a withheld therapeutic anticoagulant and its reason, with the same sentence as the discharge summary's hospital course (#4028)
- Fixed the Japanese newborn vitamin K order ending at its first dose while the day-7 dose was charted after it: an order with several doses now ends at its last dose in the stay (CIF drift, a MINOR-class change) (#4042)
- A US piperacillin/tazobactam order written 3.375 g every 6 hours (the hospital-acquired-infection regimen and the US protocol orders of acute cholecystitis, acute appendicitis and ileus) is now dosed for the Cockcroft-Gault creatinine clearance from the label's "All Indications (except nosocomial pneumonia)" column (20 to 40 mL/min 2.25 g every 6 hours, below 20 mL/min 2.25 g every 8 hours), while the 4.5 g order keeps the nosocomial pneumonia column; the dosing schema gains per-dose `columns` of a label table; CIF drift, a MINOR-class change (#4063)
- A medication order that was administered is no longer folded into the MedicationRequest of an earlier order of the same drug, dose and route authored the same day, so each MedicationAdministration references the request of its own order instead of one whose period had ended (an order with no administration that repeats an earlier request exactly is still folded), a FHIR-only change (#4070)
- A dose is no longer charted before the time an order says its administration starts: the oral anticoagulant that follows a heparin lead-in (and the oral step-down after an IV course) starts at the onset order time some days later, and the MAR now gives it from that timestamp instead of from its date, so the morning dose of that day is not charted and the first dose is the first scheduled slot at or after the start (the slots draw no random number, so no stream moves), CIF drift, a MINOR-class change (#4071)
- The switch from the heparin infusion lead-in to edoxaban (a deep vein thrombosis or pulmonary embolism complication in Japan) no longer leaves about a day and a half without anticoagulation: the infusion runs until its stated end (the order time plus the lead-in days) instead of stopping at the day boundary before it, and edoxaban is first given 4 hours after the infusion stops, as its label states (US Savaysa 2.4, Lixiana package insert 8.5.2), with its regular schedule from the next slot; orders carry the new `administer_until` and `first_dose_at_start` fields, and no random draw moves, CIF drift, a MINOR-class change (#4088)
- One rule now decides the time of a lab result, with or without a hospital state: the analytic turnaround is held at the configured cap `delay_limits.lab.max_delay_min` (also in forced scenarios and unknown-condition admissions, which had no cap and resulted routine labs up to 528 minutes after collection), the state model's jitter no longer carries a result past the cap, and a routine night specimen still waits for the morning run, capped from the run start; CIF drift, a MINOR-class change (#4082)
- A planned oral step-down written together with its IV course (the oral PPI after the 3-day IV PPI of a gastrointestinal bleed) is no longer cancelled as a same-drug duplicate: two orders of one drug written at the same time whose stated administration periods follow each other are a sequence, the oral order records the IV course as its prior order, and true duplicates are still cancelled; an order never given whose stated start is after the discharge is cancelled at discharge instead of being closed before its start; CIF drift, a MINOR-class change (#4095)
- Every CIF medication order now has its own MedicationRequest: the day-3 treatment escalation no longer writes an order that repeats the running order of its drug at the same dose, route and frequency (it was cancelled as a duplicate and its request folded into the running one), an order cancelled or stopped before a dose was given is exported with that status instead of being folded into an earlier request, and the export-time exact-duplicate and same-class guards of the MedicationRequest builder are removed, CIF drift, a MINOR-class change (#4083)
- A routine lab specimen collected at night in the emergency-department phase of a stay admitted through the ED is no longer held for the 06:30 morning run like a ward specimen: it is resulted with the configured turnaround cap from its collection (the stay's ED window reaches the lab result pipeline, and the result-time rule draws the same random numbers either way), so its result is no longer issued hours after the ED Encounter ends; CIF drift, a MINOR-class change (#4099)
- Every CIF medication administration now has its own MedicationAdministration: an order written late in the evening no longer gets the next day's 00:00 slot within 90 minutes of its first dose (the duplicate-avoidance window of the first dose now holds on the next day too), and the export-time de-duplication that dropped an administration sharing the drug and clock hour of another one (a heparin bolus and the start of its infusion) is removed, CIF drift, a MINOR-class change (#4106)
- The IV proton pump inhibitor course of a gastrointestinal bleed now runs until the stated end of its course and the oral step-down is first given when the infusion stops, so the patient is no longer without a PPI for about 36 hours at the switch; the anticoagulant lead-in and this step-down share one switch helper, CIF drift, a MINOR-class change (#4104)
- The next scheduled dose after a first dose given off the schedule (a STAT first dose, the first dose of an order placed after every slot of its day, the first dose at the start of an oral switch) is now spaced by the order's dosing interval: a slot within half the interval after the first dose is not given and the schedule resumes at the following slot (90 minutes stays the floor), so a once-daily antibiotic with a STAT first dose at 06:26 is no longer given again at 08:00, CIF drift, a MINOR-class change (#4109)
- A Japanese dose text localizes a duration written without a space (`x10 days`, `x1 day`) the same way as one with a space (`10日間`), so the C. difficile treatment doses no longer keep a leftover `x10`; the dose phrase guard now scans the simulator and every module reference-data tree (#4160).
- A disease protocol's discharge hold now also applies to the patient's home medications: after an intracerebral hemorrhage a home anticoagulant or antiplatelet is no longer continued on the discharge prescription (the 2022 AHA/ASA guideline places anticoagulation for atrial fibrillation about 7 to 8 weeks after the hemorrhage), and after an acute kidney injury the protocol's metformin, NSAID, ACE inhibitor and ARB holds apply also once the final creatinine no longer meets the AKI definition; each held drug is logged as a discharge hold with the protocol's reason, CIF drift, a MINOR-class change (#4221)
- A record cut at a snapshot date no longer keeps the culture order of a hospital-acquired infection that begins after it: `cut_at_snapshot` now drops the order together with the dropped infection event and counts it in `hai.snapshot.dropped`, so `window.after_snapshot` of the record invariants is 0 in every source (CIF drift for snapshot-cut stays with a later infection only, a MINOR-class change) (#4222).
- The requester of a MedicationRequest or ServiceRequest placed in the emergency-department phase of a stay admitted through the ED (the ED physician), and the recorder or performer that repeats it, now carry the Practitioner display like every other Practitioner reference (the order builders set the ED encounter and requester before the display fill; the post-build time re-attribution walker that renamed the requester without a display is removed), a FHIR-only change (#4234)

- A medication started during the inpatient day (a complication's antibiotic or treatment, the vasopressor for hypotension) is now charted for that day against the stay's hyperkalemia hold, acute kidney injury course and lactate course, as the daily administration record already was, so a scheduled dose is held by the patient's state at its time whichever step placed the order; none of the drugs these steps start is in a hold list today, so no output changes (#4174)

- A complication's monitoring labs (the DIC panel of disseminated intravascular coagulation) are ordered every morning from the day after its onset while the complication is active, read from the stay's complication record, instead of only while a sustained state effect is held: through the morning its resolution is recorded (the draw that shows the recovery, one more panel than before), or to discharge when no resolution is recorded, so a complication without a sustained effect is now monitored; a resolved DIC record gains `resolution_day` and `duration_days` — CIF drift, a MINOR-class change (#4175).

- A discharge prescription item of edoxaban (US and JP) or acamprosate (US) is now dosed for the Cockcroft-Gault creatinine clearance at discharge, computed from the stay's creatinine by the same function as the inpatient antibiotic dose: edoxaban 30 mg once daily for a clearance of 15 to 50 mL/min (60 mg before), acamprosate 333 mg three times daily for 31 to 50 mL/min, and a drug the label contraindicates or does not recommend at the clearance (edoxaban below 15, acamprosate at 30 or below) is left off and logged as a discharge hold; the clearance is recorded on the item, the lowest applicable dose wins over the edoxaban weight reduction, and the bands are the label tables quoted in `renal_antibiotic_dosing.yaml` (`discharge_oral`), CIF drift, a MINOR-class change (#4176)
- A planned discharge drug that the label rules out at the stay's creatinine clearance and that the patient never took in hospital (the planned edoxaban of a Japanese atrial fibrillation patient who had only heparin, clearance below 15 mL/min) is now logged as a discharge hold under its own rule (`DISCHARGE_RENAL_WITHHOLD_RULE`, counted as `renal.discharge_dose.withheld_not_taken`) instead of leaving without a word, and the discharge summary's hospital course states the withhold once per drug with the clearance, names the anticoagulant that continues on the prescription, and otherwise leaves to the follow-up whether to anticoagulate; CIF drift (a safety-skip entry), a MINOR-class change (#4266)

- A medication the inpatient daily loop starts (a disease-course archetype start, the day-3 escalation, the orders of a co-disease recognised during the stay, the hyperkalemia response, the vasopressor for hypotension, the subcutaneous insulin after ketoacidosis) is now checked by the drug-safety gate when it is placed, at its own order time and against the home medications and the drugs running then, instead of once after the last day against the admission orders: a rejected order is no longer charted as given and left with administrations that refer to an order the record does not have, its safety-skip entry carries the order time instead of the admission time, a substitute is charted like any order, and an as-needed order placed during the day is not given at an earlier vitals round; CIF drift, a MINOR-class change (#4177)

- A warfarin that a stop marker ended (for example a bleed that holds the anticoagulants) no longer keeps the INR therapeutic for the rest of the stay: it stays in effect for 5 days after the stop (the FDA label's "may persist for about 2 to 5 days") while its effect on the INR fades linearly toward the patient's baseline, and then leaves the in-effect medication list that drives the INR value, its flag and its FHIR therapeutic reference range; the washout lives in the observation module's reference data with its source, and a drug without one keeps its effect after a stop as before, CIF drift, a MINOR-class change (#4178)

- The renal dose of an intravenous antibiotic the daily loop starts (an archetype start, the day-3 escalation, a co-disease recognised during the stay) is decided when the order is placed instead of inside the MAR generator, so the order states the dose that is given from placement on, and the day-3 escalation is compared with the running order of its drug after both are dosed: an escalation that repeats the running regimen is no longer written, which removes a duplicate meropenem order and its extra dose 2.6 hours after a q12h dose in the forced JP hospital-acquired pneumonia stay (the US and JP cohorts are unchanged); an order whose first dose comes before any creatinine or whose label fixes the first dose (US vancomycin), the admission orders and the complication antibiotic are still decided at their first dose; CIF drift, a MINOR-class change (#4179)

- A stop marker now stops only the orders of its drug placed before it, read in time order rather than by list position: an order of the same drug started at the marker's time or later (oral vancomycin started for C. difficile colitis when the intravenous vancomycin is held) stays active as a new course, a prophylactic anticoagulant appended after a bleed hold but dated before it is still stopped, and two drugs sharing a first word (two insulins) are no longer stopped together; the rule is the one the dose cut after a stop already used, so an order's status and its administrations agree; CIF drift, a MINOR-class change (#4195)

- A home medication left off the discharge prescription because the stay's final renal function is below the drug's renal threshold (candesartan, metformin and the other renally held drugs) now has a logged hold with the reason "renal function impairment", as every other reason a discharge item is dropped already had; the prescription itself is unchanged, and the hold is counted as `discharge.hold.renal`; CIF drift (a safety-skip entry), a MINOR-class change (#4241)

- A subdural hematoma stay no longer continues the patient's home oral anticoagulant (warfarin, a DOAC) or antiplatelet: the protocol now holds both classes on admission and at discharge, as for an intracerebral hemorrhage, from an interdisciplinary consensus on traumatic brain injury under anticoagulation and two chronic subdural hematoma studies; the hold is logged on the safety-skip log and stated in the notes, and the protocol's post-operative prophylactic enoxaparin is not held; CIF drift, a MINOR-class change (#4242)

- Cite KDIGO 2012 Chapter 3.2, not the fenoldopam recommendation 3.5.2, in the reason text of the acute kidney injury ACE inhibitor and ARB holds (English and Japanese); the text appears in the hold log and the template narratives, no other value changes; CIF drift, a MINOR-class change (#4244)

- A Japanese edoxaban prescription from the cerebral infarction or atrial fibrillation protocol now states one dose: the protocols wrote the dose as a condition ("60mg PO daily (30mg if CrCl 15-50 or weight <= 60kg)"), which was prescribed as written whenever no reduction applied; the base dose is now 60 mg once daily and the 30 mg dose comes only from the package-insert reductions already in `dose_reductions` (body weight 60 kg or less, an interacting P-gp inhibitor), while the renal band is left to the discharge renal dosing of #4176; CIF drift, a MINOR-class change (#4247)

- A therapeutic anticoagulant the day loop starts while an NSAID runs (heparin for a pulmonary embolism in a patient on loxoprofen) is no longer rejected and replaced by acetaminophen: the anticoagulant-plus-NSAID rule now names the anticoagulant as the side every path keeps, so the heparin is given and the NSAID is stopped at its order time with a stop marker and its reason in the notes, as the complication treatment and the discharge prescription already did; a drug-safety alternative is never a drug that is already running (acetaminophen PRN is no longer ordered beside scheduled acetaminophen), and when none remains nothing is ordered; the vertebral compression fracture's heparin start names its intravenous route; CIF drift, a MINOR-class change (#4249)

- The in-stay anticoagulant order of a stroke's antithrombotic plan now gets the edoxaban weight and interaction dose of the package insert (30 mg once daily at 60 kg or less or with verapamil, erythromycin or ciclosporin), the rule the complication treatment and the discharge prescription already apply, and a reduced edoxaban dose is rendered from the structured dose like any other (the discharge `MedicationRequest` gets `doseAndRate`, and the Japanese text reads "30mg 経口 1日1回" instead of the hand-written "30mg 1日1回 経口"), CIF drift, a MINOR-class change (#4252)

- An anticoagulant ordered on admission for a patient taking an NSAID at home (heparin and warfarin for a pulmonary embolism, the enoxaparin prophylaxis of a hip fracture, both beside home celecoxib) is no longer rejected by the admission drug-safety gate: the anticoagulant is ordered and the home NSAID is held for the stay, its continuation order not placed and the hold logged with the reason in the notes, as the day loop, the complication treatment and the discharge prescription already resolve the pair; CIF drift, a MINOR-class change (#4258)

- The home-medication derivation keeps the anticoagulant of an anticoagulant + NSAID pair whichever of the two is derived first: an anticoagulant derived after a chronic NSAID now takes the NSAID off the home list (logged as a derivation skip) instead of being dropped itself, following the pair rule's `keeps: anticoagulant`; no random draw is added or removed, and in the seed-42 population-2000 cohorts only the derivation skip log of three JP patients changes (CIF drift, a MINOR-class change) (#4258)

- The oral anticoagulant of a cerebral infarction stay with atrial fibrillation now replaces the aspirin bridge on its start day instead of being rejected against the aspirin the same step stops (the plan's stop markers are placed before its starts are dosed and gated), so the in-stay edoxaban, apixaban or warfarin is ordered and charted until discharge and the progress notes no longer say it was not prescribed because of the aspirin; CIF drift, a MINOR-class change (#4265)

- The warfarin of a cerebral infarction stay's antithrombotic plan is now ordered at the label's starting dose once daily (US 2 mg, the lower end of "usually 2 to 5 mg once daily"; JP 1 mg, the lower end of the package insert's 「通常1～5mg1日1回」) with the INR target as the order's note, instead of an order without a dose or frequency charted three times a day with the drug name as its dose, and the discharge prescription states the same dose; the pulmonary embolism warfarin admission order and discharge item follow the same rule (JP 1 mg instead of an unsourced 3 mg, and a dose instead of a titration text); CIF drift, a MINOR-class change (#4269)

- A home medication that a disease protocol holds on admission (the anticoagulant of a subdural hematoma or an intracerebral hemorrhage, metformin in sepsis, an NSAID in acute kidney injury) is now a typed stop event: the admission writes its stop marker with the new reason `admission_hold`, and a held home warfarin no longer keeps the INR therapeutic for the whole stay but follows warfarin's 5-day washout from the admission day, so the INR value, its flag, its FHIR reference range and the notes that quote it return to the patient's baseline; a hold that is a route change (the oral diuretic of an acute heart-failure admission) writes no marker, CIF drift, a MINOR-class change (#4270)
- A PT-INR falling over the 5-day washout of a stopped or held warfarin is no longer judged against the warfarin therapeutic range (flagged L, and its intended fall called a worsening in the progress note); it is judged against the general range, so the `flag` of the washout-day results changes; CIF drift, a MINOR-class change (#4280)
- The US apixaban dose of the atrial fibrillation with rapid ventricular response and cerebral infarction protocols is decided by the label's counted criteria (2.5 mg twice daily when at least two of age 80 or more, weight 60 kg or less and serum creatinine 1.5 mg/dL or more are met) instead of the whole condition sentence being the prescribed dose of the discharge item; CIF drift, a MINOR-class change (#4251)
- A warfarin order placed in the stay now takes effect on the PT-INR over an onset ramp instead of a step from the third day, so the INR no longer jumps from the baseline (about 1.0) to the on-warfarin value (about 2.5) in one day; CIF drift, a MINOR-class change (#4274)
- The edoxaban dose reduction now lists quinidine among its P-glycoprotein inhibitors (30 mg once daily, section 7.2 of the Japanese package insert), quinidine being added to the drug catalog; no generated output changes (#4252)
- Japanese apixaban and warfarin are withheld from a discharge prescription below the package inserts' creatinine clearance limit, and the oral discharge renal rule reads the stricter limits that the labels set when apixaban or rivaroxaban treats venous thromboembolism; CIF drift, a MINOR-class change (#4285)
- The stop marker of a planned VTE prophylaxis that a bleed holds now names the prophylaxis order it stops (`Order.stops_order_id`, filled when the prophylaxis enricher places the order) instead of an empty id; CIF drift, a MINOR-class change (#4299)
- The renal dose of every antibiotic order is decided when the order is placed, from the latest creatinine resulted by its first dose or else the patient's home creatinine, instead of the MAR generator re-deciding it on the first day, and every CIF order gains the keys `renal_first_dose` and `renal_first_dose_name`; CIF drift, a MINOR-class change (#4179)
- An intracranial bleed (the hemorrhagic transformation of a cerebral infarction) now holds every running anticoagulant and antiplatelet at its onset with a `DISCONTINUE:` marker (reason `complication_hold`), so a heparin infusion started earlier in the stay no longer runs through the bleed; CIF drift, a MINOR-class change (#4295)
- The clinical course of a stay still open at the snapshot is cut at the snapshot, so its complications, working diagnoses and physiological states after the window are no longer kept in the record; CIF drift, a MINOR-class change (#4298)
- A lab Observation id is derived from the lab order's `order_id` instead of the result's position in the record's order list, so adding or removing another order no longer renames the lab Observations and the references to them, a FHIR-only change (#4301)
- The admission order of a home drug that the renal rules reduce (ACE inhibitors, ARBs, enoxaparin) no longer states "dose reduced for renal impairment" in its intent when it was ordered at the home dose; CIF drift, a MINOR-class change (#4307)
- The ketoacidosis potassium chloride order now carries a dose and rate (5 mEq/h US, 4 mEq/h JP, continuous), and no administration charts a drug name as its dose; CIF drift, a MINOR-class change (#4291)
- The heparin of the pulmonary embolism in a vertebral compression fracture's `sudden_deterioration` course is started like the complication's, instead of charting a dose instruction as the dose (Japan) or the 80 U/kg bolus as a repeated infusion dose with the 18 U/kg/h rate lost (US); CIF drift, a MINOR-class change (#4302)
- A home medication that a disease protocol holds at discharge stays on the patient's record as a held medication (a `held_medications` list in the CIF patient) and in the documents, instead of leaving no trace; CIF drift, a MINOR-class change (#4243)
- The warfarin discharge item states the INR target of its protocol entry (`instruction` and `instruction_ja`); CIF drift, a MINOR-class change (#4293)
- The planned bleed-hold VTE prophylaxis is decided by the prophylaxis module's own eligibility rule, so a stay that runs a therapeutic anticoagulation from admission no longer gets a hold marker for a prophylaxis that is never ordered; CIF drift, a MINOR-class change (#4318)
- A patient who takes one oral anticoagulant at home no longer leaves hospital with two: the discharge prescription keeps the home one and logs a `hold` entry for the left-off one; CIF drift, a MINOR-class change (#4284)
- The carboplatin of the CarboPem cycle is dosed in milligrams from its target AUC by the Calvert formula (with a creatinine lab order for the visit) instead of charting "AUC5" as the amount given; CIF drift, a MINOR-class change (#4292)
- A missed single dose no longer charts the drug name as its dose; it uses the order's dose instruction, else an empty dose, and no generated output changes (#4334)
- A home apixaban or edoxaban whose patient meets the label's dose-reduction rule is ordered in hospital at the reduced dose instead of the home dose; CIF drift, a MINOR-class change (#4303)
- A newborn metabolic screen result reported after the snapshot is left out of the record (the screen carries `result_pending: true`); CIF drift, a MINOR-class change (#4344)
- A vital-sign Observation id (and those of the NEWS2 and GCS scores) is derived from the time of its vital-sign set instead of its position in the list, a FHIR-only change (#4347)
- A cerebral infarction plan step of hospital day N is timed on the loop day of its date instead of the admission clock time plus N days and 10 hours, so it no longer precedes the same day's complication; CIF drift, a MINOR-class change (#4336)
- An antibiotic ordered on admission or for a complication is named with its regimen (`Meropenem 500mg IV q12h`) like the antibiotics the daily loop starts, through one naming function, `order.engine.regimen_order_name`; CIF drift, a MINOR-class change (#4341)
- The therapeutic range of a lab result in the FHIR export is judged by the medications of the record's own encounter instead of the patient's current medications, so a later stay no longer changes how earlier records are judged, a FHIR-only change (#4332)
- A stay still open at the snapshot states no ICU step-down day or planned length after the snapshot; CIF drift, a MINOR-class change (#4343)
- An order stopped without a stop marker records why in `Order.stop_reason`, so its MedicationRequest states a reason, and a one-time dose given before a stop marker keeps status `placed`; CIF drift, a MINOR-class change (#4353)
- A disease-course archetype start that repeats the order already running for its drug (same dose, dose unit, route and frequency) is no longer placed; CIF drift, a MINOR-class change (#4339)
- The FOLFOX fluorouracil is charted with its 46-hour infusion (2400 mg/m2) beside the bolus and BCG is dosed as one vial instead of the first number of its list of alternatives; CIF drift, a MINOR-class change (#4348)
- A home drug that the discharge prescription withheld for renal function is no longer renewed at the next outpatient visit (it is recorded as a held medication with reason `renal`); CIF drift, a MINOR-class change (#4331)
- Protocol drugs that stated neither a dose amount nor a dose instruction (silver sulfadiazine of the severe industrial burn, the supportive normal saline of fall from height, severe traffic accident and alcohol withdrawal, the sodium bicarbonate of electrical injury) now state a sourced instruction or are not ordered, and a guard test requires every protocol drug entry an order path reads to state a dose; CIF drift, a MINOR-class change (#4335)
- A stay of an unknown condition that is open at the snapshot is cut at the snapshot (in progress, no discharge, nothing after the snapshot day) instead of running its whole course; CIF drift, a MINOR-class change (#4345)
- No anticoagulant or antiplatelet is prescribed at discharge after a bleed held the stay's antithrombotics (neither the stroke plan's nor a complication's continued anticoagulant); CIF drift, a MINOR-class change (#4294)
- The Japanese pulmonary embolism protocol states the 2025 Japanese VTE guideline's warfarin and aPTT targets instead of the earlier INR and aPTT texts, in the warfarin order note and the discharge item's instruction; CIF drift, a MINOR-class change (#4346)
- A DOAC stop marker is no longer counted as a running anticoagulant by the VTE prophylaxis eligibility rule, so the prophylaxis before a thrombosis is kept when a later bleed stops the DOAC; CIF drift, a MINOR-class change (#4379)
- The therapeutic INR range is chosen by the indication of the warfarin (a Japanese venous thromboembolism patient is judged against 1.5 to 2.5 instead of the atrial fibrillation range), for the simulator's flag and the FHIR reference range; CIF drift, a MINOR-class change (#4372)
- A venous thromboembolism treated during a stay keeps the DOAC over a running aspirin on every path (the DOAC was refused while the discharge prescription kept it and dropped the aspirin); CIF drift, a MINOR-class change (#4296)
- The last ClinicalImpression of a stay open at the snapshot is flagged in-progress, matching the in-progress Encounter; CIF drift, a MINOR-class change (#4388)
- A supportive fluid order is the fluid its protocol line declares (normal saline, not the thiamine named in its text) in alcohol withdrawal; CIF drift, a MINOR-class change (#4398)
- The renal dose of a running antibiotic is reviewed when a creatinine result changes its band, with a stop marker (reason `renal_dose_change`) and a new order, and every CIF order gains the key `renal_written_regimen`; CIF drift, a MINOR-class change (#4316)
- The heel-stick Procedure of a newborn metabolic screen that is pending at the snapshot states no outcome (`outcome_pending: true`); CIF drift, a MINOR-class change (#4387)
- A MedicationAdministration id is derived from the order id and the scheduled time instead of its position in the record's administration list, a FHIR-only change (#4390)
- The basal insulin of a resolved diabetic ketoacidosis is first given at the start of the switch day, before the insulin infusion stops, instead of waiting for the 08:00 slot; CIF drift, a MINOR-class change (#4402)
- The renal hold of a home or protocol drug on the shared renal list is judged by the Cockcroft-Gault clearance of the charted creatinine at admission, discharge and the visit, instead of the 0-1 renal state; CIF drift, a MINOR-class change (#4394)
- The ids of the Braden, Morse, Barthel, fluid intake, urine output and fluid output Observations are keyed on the record date instead of the list position, a FHIR-only change (#4389)
- A home antithrombotic that an intracranial bleed held is kept off the discharge prescription instead of being resumed or continued; CIF drift, a MINOR-class change (#4337)
- `q24h` and `q48h` in a Japanese dose text are read as Japanese (`24時間毎`, `48時間毎`) through the `med_terms.yaml` table; no structured record changes (#4395)
- FOLFOX is given in the label's order and covered by the visit (the fluorouracil bolus no longer runs during the oxaliplatin infusion, and leucovorin and fluorouracil have their own infusion durations); chemotherapy visit times change; CIF drift, a MINOR-class change (#4397)
- The ids of Immunization and culture resources (and the culture's Specimen, organism, susceptibility and DiagnosticReport) are derived from stable facts instead of the list position, a FHIR-only change (#4391)
- A Japanese medication is coded as the YJ product its dose is given as (a new `yj_strengths.yaml` lists the strengths of 110 catalog drugs) instead of the catalog's one product per drug, so edoxaban 30 mg is no longer coded as the 60 mg tablet, a FHIR-only change (#4297)
- A culture of an inpatient stay is no longer reported after the patient died (the culture is dropped from the record and its order is cancelled); CIF drift, a MINOR-class change (#4420)
- A minor's unknown-condition stay doses its supportive orders by weight instead of the adult dose; CIF drift, a MINOR-class change (#4427)
- An order whose first dose is given at its start keeps the time of that dose, so the basal insulin of a resolved ketoacidosis no longer skips the switch day's 08:00 slot and waits 32 hours for its second dose; CIF drift, a MINOR-class change (#4440)
- The ids of the panel ServiceRequest, the Procedure and the problem-list entries are derived from stable facts instead of a position, a FHIR-only change (#4392)
- The supportive normal saline of the severe traffic accident and fall-from-height protocols targets permissive hypotension, as the European trauma bleeding guideline recommends, instead of "wide open, titrate to MAP > 65"; the order name and dose instruction change; CIF drift, a MINOR-class change (#4399)
- A home antithrombotic that the sudden decline of a cerebral infarction stopped is held on the discharge prescription (with a hold logged) instead of being continued as if nothing had happened; CIF drift, a MINOR-class change (#4429)
- Japanese patients with a chronic pulmonary embolism or venous thrombosis take rivaroxaban 15 mg (the Japanese package insert's dose) instead of the US 20 mg; CIF drift, a MINOR-class change (#4452)
- The planned VTE prophylaxis is held at an intracranial bleed, so its order stops at the onset and no prophylaxis dose follows; CIF drift, a MINOR-class change (#4384)
- A renal admission hold of a home drug ends the drug's effect (a `DISCONTINUE:` marker with reason `admission_hold`, so a held warfarin's INR fades); CIF drift, a MINOR-class change (#4270)
- The Japanese alcohol withdrawal protocol orders thiamine before the saline that is stated to follow it; the extra first-line placement moves the rest of the stay's random course; CIF drift, a MINOR-class change (#4426)
- An AKI hold is restarted against the patient's usual creatinine instead of the stay's lowest one (each held medication gains `baseline_creatinine_source`); CIF drift, a MINOR-class change (#4433)
- A hospital-acquired infection culture or an imaging report due after an in-hospital death is no longer in the record; CIF drift, a MINOR-class change (#4448)
- The asthma exacerbation steroid continues in hospital after the 3-day IV course as an oral order (prednisone in the US, prednisolone in Japan) instead of leaving no systemic corticosteroid until discharge; CIF drift, a MINOR-class change (#4113)
- The oral renal band of a running home drug is reviewed when a creatinine result rules it out, with a `renal_withhold` stop marker; CIF drift, a MINOR-class change (#4422)
- The pulmonary embolism that the vertebral compression fracture's `sudden_deterioration` day treats is recorded as a complication (`complications_occurred` and a clinical diagnosis); CIF drift, a MINOR-class change (#4400)
- The course change of a loop day (archetype work-up, stop, start and the day-3 escalation) is timed on the calendar date of the loop day, before that day's complication hold instead of after it; CIF drift, a MINOR-class change (#4385)
- The discharge day's scheduled doses up to the discharge are charted, instead of the patient's last morning doses being missing; CIF drift, a MINOR-class change (#4430)
- The IV methylprednisolone of a ventilated asthma exacerbation runs longer or is resumed while the oral step-down falls in a nil-by-mouth period, instead of leaving 60 to 108 hours without a systemic corticosteroid; CIF drift, a MINOR-class change (#4466)
- A stay still open at the snapshot (for example a delivery admitted in the last days of the window) keeps its diagnosis Conditions in the FHIR export, active and without the future discharge as `abatementDateTime`, so its ClinicalImpressions no longer reference Conditions the export does not contain; a FHIR-only change (#4477)
- A note's lab trend no longer calls a lab improving when a critical-low value falls further (two potassium results of 2.4 and 2.0 mmol/L, both critical, are "Key labs worsening"): the direction of a flagged lab follows the side of its abnormality, a panic flag takes its side from the value against the panic thresholds instead of counting as high, and the compare-within-today's-range rule of #4280 applies to the hemolysed-specimen flags H* / L* as to H / L; a narrative-only change (#4524)
- A progress note's plan and the LLM context of a dated note no longer state a drug-safety event logged after the note was written (an avoidance with no hospital-day number logged when a later order was written, a hold logged at discharge): the narrative context carries each event's logged time and every note reads the safety log through the as-of filter of its authored time; whole-stay documents keep every event; document text only (#4560)
- A lab result counts as changed by one rule in the progress note's key-lab course line and in the per-lab trend line of the LLM context: a flag change or a move beyond the stable band, and a clinically meaningful move by the analyte's absolute or relative threshold (`progress_course.yaml` `lab_course`, which now also holds the stable band); a small flag crossing such as glucose 106 → 114 mg/dL is no longer "worsening" in the LLM context; template text unchanged (#4558)
- A note judges a fever and a low SpO2 with one cut-off each: the progress note's Subjective, course item and ROS pertinent negative leave a fever below 37.5 °C, and the Subjective, exam, course item and outpatient Assessment ("hypoxemia") call an SpO2 low below 94 % (recovered above 95 %), so the Subjective no longer stays silent on, or calls transient, an SpO2 the course states as low, and an outpatient SpO2 of 94.x % is no longer "hypoxemia"; document text only (#4559)
- A patient with chronic heart failure, ischaemic heart disease or atrial fibrillation is no longer read as acutely hypoperfused at their stable chronic perfusion: the consciousness level, the vitals round tier, the discharge gates, the device "hypoxia" indication and the HR / SBP / DBP derivation read the perfusion plus the shortfall of the patient's chronic baseline below the healthy reference of their age (the mean cardiac reserve of that age), so the chronic shortfall is not counted twice, while a patient whose baseline is within the normal spread of reserve reads as before; the physiology SPEC lists every reader of `perfusion_status` with its class and a guard test keeps the list complete; CIF drift, a MINOR-class change (#4539)
- The lactic-acid term of the pH coupling follows the same perfusion deficit as the lactate (the drop below the patient's own baseline) and sets a floor on the pH instead of adding its load again at every daily update, so a constant perfusion deficit no longer keeps lowering the pH and a chronic patient with a normal lactate keeps a normal pH; renal acid retention still accumulates; CIF drift, a MINOR-class change (#4540)
- The inpatient Barthel score's acuity term, which decides how much of the admission-day ADL penalty still applies after day 0, reads the perfusion beyond the chronic shortfall and the oxygenation above the stay's chronic floor, so a stable patient with a chronic cardiac reduction no longer keeps an acute-illness ADL penalty for the whole stay; the chronic state penalties still read the level; CIF drift, a MINOR-class change (#4541)
- A continued home medication is no longer ordered beside an admission order of the same drug given by another route (the home acetaminophen 500 mg PO TID of a sepsis stay beside the protocol's acetaminophen 1000 mg IV q6h PRN): the home order is held on admission with the reason "therapeutic duplication (home drug replaced by the inpatient order of the same drug)" on the safety-skip log, the admission order runs unchanged and states the home medication it replaces, and the home medication stays on the home list and the discharge prescription; CIF drift, a MINOR-class change (#4567)
- One order per drug now runs throughout a stay, not only on the admission day: an as-needed order of a drug whose scheduled order runs (the acetaminophen PRN for fever of a co-disease recognised on hospital day 2, beside the home or admission scheduled acetaminophen) is not placed and the scheduled order states that it covers the as-needed use, an order replaced by a later order of its drug before its first dose (the oral pantoprazole beside the intravenous pantoprazole infusion of a gastrointestinal bleed) ends at the switch instead of at the discharge, and a dose an ED visit gives once is flagged as a single dose; CIF drift, a MINOR-class change (#4569)
- An emergency visit gives a drug once: a treatment item of a drug the visit has already ordered is not placed, so a JP low back pain visit no longer gives acetaminophen 1000 mg IV and acetaminophen 1000 mg by mouth minutes apart (2000 mg at once); the IV dose is given and its order states that no second order was written; CIF drift, a MINOR-class change (#4571)
- The toward-zero state axes recover toward zero: the daily natural volume recovery moves a dehydrated patient's volume up and an overloaded one's down and stops at 0 (it used to make every dehydrated patient drier each day), the dampening of recovery under an ineffective treatment judges glucose by the glucose (a glucose-lowering delta in DKA was classed by the pH), and the dehydration coupling holds sodium at a level that follows the current volume deficit instead of adding to it at every daily update (Japanese dehydration stays reached Na 151-157 mmol/L; inpatient Na above 145 fell from 137 to 5 of about 950 Japanese results); CIF drift, a MINOR-class change (#4545)
- Renal function is a chronic baseline plus an acute offset: `initialize_state` records the patient's chronic renal function and an in-stay recovery stops at it (less the pre-renal loss the perfusion coupling restores), so a recovering patient, CKD patients included, no longer ends the stay with a renal function above the chronic value (US 6 of 89, Japan 29 of 151 stays before); the physiology SPEC lists every reader of `renal_function` with its class under a guard test; CIF drift, a MINOR-class change (#4542)
- The chronic anemia of severe CKD and the chronic hyponatremia of heart failure and cirrhosis are kept through a stay: the natural and the coupling anemia recovery and any sodium recovery stop at the chronic value recorded by `initialize_state`, so Hb no longer ends about 1.4 g/dL above the chronic value; hepatic function (no measured crossing) and cardiac function (stopping it held Japanese heart-failure stays at the discharge perfusion criterion) keep no baseline yet; CIF drift, a MINOR-class change (#4543)
- A patient discharged with an unresolved acute kidney injury, anemia or dysnatremia no longer has the home value at the next encounter: the acute offsets at a live discharge are recorded and every later admission, ED visit, outpatient visit, monitoring lab and vaccination vital sign starts from the chronic baseline plus those offsets, decayed by the days since discharge and capped at the largest offset a single stay added, replacing the fixed readmission inflammation floor and renal ceiling; CIF drift, a MINOR-class change (#4544)
- An inpatient stay is kept past the length of stay it drew only for a reason the record shows: a low perfusion keeps the patient (or sends one to a skilled nursing facility) only while a systolic blood pressure below 90 mmHg or a lactate above 2 mmol/L was recorded in the last 24 hours, and acute kidney injury keeps the patient only while the creatinine is still rising to a new peak, so moderate, smoothly recovering US acute MI stays no longer end about half a day after their target; CIF drift, a MINOR-class change (#4574)
- Renal drug decisions read one renal value of the patient, not a CKD code or the unitless renal state: the renal holds of the renal drug list at admission, discharge and the outpatient visit read the eGFR (metformin, whose US and Japanese labels state eGFR below 30) or the Cockcroft-Gault clearance of the decision's creatinine from the renal module, as each label states it, so metformin is no longer held at admission for a CKD diagnosis alone; NSAIDs whose labels name no value are held below a clearance of 30 mL/min, and a decision without a creatinine holds nothing; CIF drift, a MINOR-class change (#4548)
- An earlier encounter's record no longer lists, as the patient's current medications, drugs first started later in the run: the CIF writes each record's `patient.current_medications` as the list its encounter began with (the record's `home_medications_at_admission`) instead of the shared list at the end of the run, and the chronic-medication monitoring labs are ordered only for drugs the patient takes at that encounter (no INR or DOAC monitoring months before the drug was started); CIF drift, a MINOR-class change (#4577)
- A CKD stage on the problem list is no longer rewritten by an acute kidney injury: the stage refresh restates an N18 stage only from eGFR results spanning more than 90 days (KDIGO 2024: an abnormality present for a minimum of 3 months), every result of the window in the new stage, and leaves out results drawn while the record's AKI course is active; CIF drift, a MINOR-class change (#4549)
- Encounters read the longitudinal latents of their year: an adult's BMI and weight follow the yearly BMI latent, a hypertensive adult's baseline SBP centres on the SBP latent the antihypertensive escalation reads (without the separate stage lift), and a dyslipidemia patient's untreated LDL is the LDL latent before the statin reduction; the HbA1c latent falls the year after an SGLT2 inhibitor (-0.6 %, JARDIANCE label) or basal insulin (-0.5 %, LANTUS label) is added; CIF drift, a MINOR-class change (#4550)
- Labs and vital signs of an inpatient day read the physiological state at their own time instead of the end-of-day state: the admission labs of every disease show the presenting state (the diabetic ketoacidosis-only trait that did this is removed), morning labs and each vital-sign reading follow the state through the day, and CRP keeps a one-day lag behind the inflammation; CIF drift, a MINOR-class change (#4546)
- A diabetic patient's baseline glucose follows the patient's own HbA1c latent instead of one fixed glycemic control, on a fasting-glucose line fitted to the ADAG study (122 mg/dL at HbA1c 6 %, 24.9 mg/dL per %), so glucose and HbA1c of one record agree (correlation about 0.9 instead of below 0.1); CIF drift, a MINOR-class change (#4547)
- A disease merged into an existing stay as an in-hospital diagnosis is no longer dated before that stay's admission: its onset is the later of the event time and the admission time, in the CIF complication and working diagnosis and in the FHIR secondary Condition (CIF drift, a MINOR-class change) (#4586)
- A bleed hold decided before the stroke plan's antithrombotic start of the same day (the `sudden_deterioration` decline of a cerebral infarction admitted after noon) now leaves a hold marker of the planned drug, so the record states that the antithrombotic was held; CIF drift, a MINOR-class change (#4566)
- A FOLFOX chemotherapy visit gives Day 1 of the US oxaliplatin label (oxaliplatin 85 mg/m2 and leucovorin 200 mg/m2 over 120 minutes together, fluorouracil 400 mg/m2 bolus, then 600 mg/m2 over 22 hours; the Japanese ELPLAT insert quotes the same schedule) instead of leucovorin 400 mg/m2 with a 46-hour fluorouracil infusion that no label read states; Day 2 of the label is not modelled (CIF drift, a MINOR-class change) (#4439)
- Trastuzumab, gemcitabine and nab-paclitaxel have their own label infusion time (30 minutes) instead of the generic default, CarboPem gives pemetrexed then carboplatin after it, GemNabP gives gemcitabine after nab-paclitaxel, and every entry after the first of an IV regimen must state `starts` (CIF drift, a MINOR-class change) (#4437)
- The chemotherapy and radiation-therapy Procedure of an outpatient visit state a `duration_minutes` equal to the length of their period instead of the 90-minute default (CIF drift, a MINOR-class change) (#4438)
- An order the daily loop builds (the archetype's start, device and procedure orders and work-up, a complication's monitoring order, the diet and non-invasive-ventilation orders) now carries the stay's encounter id from the moment it is built, so the renal dose of an archetype antibiotic is decided with the weight charted on the stay and not the weight of an empty encounter id: the stored creatinine clearance of such an order changes slightly and, where it crosses a band boundary, the dose does. CIF drift, a MINOR-class change (#4393)
- A supportive protocol line now names exactly one drug and the loader rejects a line naming two; acute_appendicitis orders acetaminophen q6h and fentanyl PRN as two orders instead of acetaminophen only, and the cholecystitis, electrical-injury and fracture lines drop unorderable class words. CIF drift, a MINOR-class change. (#4425)
- A home metformin held at discharge for a high lactate now leaves a held-medication record of reason `lactate` (`held_medication.recorded.lactate`), restarted by a later visit's creatinine like the acute kidney injury hold (`lactate_hold.resume_when` in `aki_response.yaml`); on seed 42, population 1000, 2023-01-01 to 2025-01-01 the Japanese cohort goes from 0 to 64 such records and the US cohort has none; CIF drift, a MINOR-class change (#4434)
- A follow-up visit's hold line states its reason as a sentence of its own ("Reason: ..."), so a reason that is itself a clause or carries brackets no longer breaks the sentence, in English and Japanese; narrative text only, no structured record changes (#4428)
- A visit that restarts a held home drug now decides it when its creatinine is reported (two hours after arrival) and reads only a creatinine resulted by then, and a renewal prescription that restarts a drug is issued at that time; 9 US and 14 Japanese follow-up prescriptions of the cohort move from the arrival time to the result time; CIF drift, a MINOR-class change (#4435)
- US enoxaparin at a creatinine clearance below 30 mL/min is dosed at the Lovenox label's 30 mg once daily instead of being held (admission order, discharge item and visit restart); Japan keeps the withhold of its package insert; the US cohort goes from 13 enoxaparin hold records to 0 and from 3 to 5 discharge items (2 at 30 mg), the Japanese cohort is unchanged; CIF drift, a MINOR-class change (#4432)
- Newborn metabolic screen: the heel-stick collection `Procedure.outcome` is now SNOMED 385669000 Successful for a refer as well as a pass (the specimen was obtained), and the verdict is stated on the result Observation value and the DiagnosticReport `conclusionCode` as the SNOMED result concepts 260385009 Negative (pass) / 10828004 Positive (refer) instead of the procedure-outcome codes Successful / Unsuccessful; a pending screen still states no outcome (#4387); the hearing (AABR) Procedure keeps carrying its verdict because no result resource exists for it. CIF drift, a MINOR-class change (the screen payload `outcome_code` in newborn records with a resulted screen) (#4424).
- Order a rescue opioid in hip fracture and wrist fracture surgical stays: a separate pain line with a named drug, dose and route from the label (US oxycodone 5 mg PO q6h PRN; JP morphine 5 mg SC as needed), where the stays ordered acetaminophen only; hip fracture stays of a 1000-person cohort go from 0 to every stay carrying one opioid order (CIF drift, a MINOR-class change) (#4621).
- A running antibiotic's renal dose no longer flips between bands on the day-to-day variation of the creatinine: an order that a renal review replaced is not replaced again within 3 days unless the clearance has moved at least 2 band edges from the one it was decided at, so a creatinine near a boundary gives one change instead of a back-and-forth (US cohort: 214 to 143 renal dose-change stop markers, reversals within 3 days 16 to 0; JP: 82 to 60, 21 to 7). The rule is a clinosim modelling choice, stated as such in `renal_antibiotic_dosing.yaml` and the specifications (no label or guideline gives it); the first review of an order and an oral withhold are not held back. CIF drift, a MINOR-class change. (#4421)
- The Cockcroft-Gault clearance of the renal doses and the age gate of the C. difficile recurrence risk read the age in completed years (`age_in_years`), the age the rest of the record states, instead of days divided by 365.25; the recorded clearance of an order differs by about 1 percent and a dose band changes only for a clearance within that of a band edge (10 of 755 US and 8 of 392 JP band decisions in the measured cohorts). CIF drift, a MINOR-class change. (#4557)
- The written first dose of a renally adjusted antibiotic whose label fixes the initial dose (US vancomycin, cefazolin, levofloxacin, aztreonam, cefepime and JP levofloxacin) is now followed by the first maintenance dose one band interval later, and every dose after it one interval apart at the first dose's clock time, as the labels state it (aztreonam "the usual fixed interval of 6, 8, or 12 hours", cefazolin "every 12 hours", levofloxacin "750 mg initial dose, then 500 mg every 48 hours"), instead of at the next slot of the day with only a 90-minute window (US aztreonam 2 g at 16:48 was followed by 1 g at 20:00, 3 hours 12 minutes later; a forced once-daily band came 15 hours after the first dose); on the seed-42 1000-patient US cohort 3 of 37 renal first-dose vancomycin orders move their administration times to the first dose's clock time and the JP cohort is unchanged; CIF drift, a MINOR-class change (#4115)
- Time each physiological state of an unknown-condition stay at its hospital day (the admission time plus one day per state) instead of at the admission time for every day, so the snapshot cut of the course drops the states after the snapshot day and an open stay's length proxy reads its real days; no draw is added (CIF drift, a MINOR-class change) (#4419).
- A delivery stay still open at the snapshot is now cut there as a known disease's and an unknown condition's stay are: the mother's and the newborn's encounters are in progress with no discharge, the mother's discharge prescription is not issued, and no order, vital sign, laboratory result, administration, assessment, procedure or enricher item after the snapshot day is kept, which clears `encounter.discharge_after_snapshot` for deliveries; CIF drift, a MINOR-class change (#4631)
- The outpatient screening and chronic-follow-up procedures (CPAP, polysomnography, colonoscopy, mammography, ultrasound, endoscopy, CT) and the delivery and abortion procedures now state a `duration_minutes` equal to the length of their period instead of the 90-minute default; CIF drift, a MINOR-class change (#4622)
- Thirteen complication risk-factor names a stay's own record decides (`BUN_above_80`, `BUN_above_100`, `INR_above_2`, `INR_above_2.5`, `K_below_3.0_or_above_6.0`, `hypercapnia`, `elevated_bilirubin`, `elevated_bilirubin_at_admission` from the laboratory results so far; `concurrent_antiplatelet`, `triple_therapy`, `no_ppi`, `thrombolysis_given`, `concurrent_beta_blocker_and_ccb` from the medications in effect and at home) are now evaluated instead of always False, and the draw probability is divided by the measured mean multiplier per disease and complication so the cohort rate of each complication stays the authored one; the nine other names a stay could decide held in no measured draw and stay `planned`. CIF drift, a MINOR-class change: in the seed-42 1000-person US and JP cohorts 1 and 4 persons' records differ (#4555)
- The renal-adjustment dose texts of the disease protocols are checked by the JP dose-phrase guard and read as Japanese ("single dose", "no adjustment needed", "dose by trough levels"), and gentamicin's `adjust_by_level` slug is a dose text (#4436)
- The alcohol-withdrawal saline order is named "NS" (still "Give after thiamine"), thiamine remains its own order and its US dose cites ASAM 2020; CIF drift, a MINOR-class change (#4624)
- A stay is long enough for any course archetype's authored step: the sampled length of stay is raised to two days past the latest `treatment_modifications` or `order_modifications` day of the selected archetype, where it was raised only for four archetypes named in code and only for treatment steps; 6 of 1000 US people have a stay 1-3 days longer, JP records are unchanged; CIF drift, a MINOR-class change (#4551)
- A person's baseline vital signs (temperature, heart rate, blood pressure, respiratory rate, SpO2) and the vital lifts of their chronic conditions are now drawn from a stream of their own (`seeding.baseline_vitals_seed(master_seed, person_id)`), not from the yearly activation stream, so a condition added between two yearly profiles no longer moves the person's resting heart rate, blood pressure or SpO2; `activate_patient` takes the run seed as `master_seed`; CIF drift, a MINOR-class change (#4561)
- `Order.prior_order_id` is now the one "this order replaces that order" link whatever the drug: every key of `STOP_REASONS` has a class in data (`replaced` or `ended`, `order/reference_data/stop_reasons.yaml`; an unclassified key fails at load), a class switch, the therapeutic anticoagulant after the VTE prophylaxis and the subcutaneous basal insulin after the ketoacidosis infusion name the order they replace (a same-drug prior wins), the infusions nothing replaces end as `ketoacidosis_resolved`, an order replaced together with another order as `superseded_with_another`, and the new record invariant `medication.replaced_stop_named_by_successor` holds each `replaced` stop to exactly one successor; CIF drift, a MINOR-class change (#4614)
- The daily renal dose review no longer writes a new order for an antibiotic a class switch had already replaced (piperacillin/tazobactam re-ordered beside the meropenem that replaced it), with a record invariant that a renal dose change never stops an order a switch ended; CIF drift, a MINOR-class change, 4 US stays (#4651)
- A CKD problem now states its stage in the records of the years before the first longitudinal snapshot (the snapshot is seeded at the population's base year, after the first simulated year) when the person already carries it, instead of an empty stage: US 737 of 2320 `N18` records and 318 of 1065 in JP had none, 35 and 11 remain (unstaged until the labs stage them); other staged codes are unchanged; CIF drift, a MINOR-class change (#4649)
- The end-stage renal disease diagnosis of a patient on maintenance dialysis is a Condition of its own (`N18.6`, JP `N18.5`) that begins with the dialysis dependence (`Z99.2` is dated from it, the year the CKD stage reached G5 when an earlier snapshot held a lower stage); records before it keep the staged `N18` Condition, which is inactive from the first record that carries the end-stage one, and encounter diagnosis references follow each record's own problem list, so no record states end stage disease before it began; CIF drift (the problem list changes), a MINOR-class change (#4648)
- A newborn whose delivery stay is still open at the snapshot no longer has a discharge dated past it in the population registry: no `last_discharge_date`, the summary carries the admission date where a discharge date would be, and `enrolled_from` is the day after the snapshot day, as for a known-disease stay open at the snapshot. The exported records are unchanged (#4636).
- The state-based early release no longer ends a stay before the last authored step day of the selected course archetype (`treatment_modifications` / `order_modifications`): the release gate now opens no earlier than the same two-days-past-the-last-step floor that the sampled length of stay already honours, so a patient who is ready sooner is still in hospital when the authored step fires. Death and transfer are untouched, and Japanese practice, which already holds a stable patient to the sampled length, is byte-identical. The floor helper moved to `clinosim/modules/disease/authored_steps.py` so the admission and the daily loop read one rule. CIF drift, a MINOR-class change (5 of the US stays of a 1000-person two-year cohort change, by one to four days). (#4633)
- The true hemoglobin of a person on maintenance dialysis now reflects the anemia of kidney disease as treated in dialysis registries (a lift of `anemia_level` read from `physiology/reference_data/ckd_anemia.yaml`, giving a sex-averaged 10.9 g/dL against the USRDS mean of 10.8 and the JSDT mean of 11.0 g/dL) instead of the near-normal 11.7 (US) and 13.5 (JP) g/dL of the only dialysis patient of each seed-42 cohort; the G4 and G5 stage lift moves to the same table unchanged, and persons without dialysis are identical; CIF drift, a MINOR-class change (#4670)
- A stay of a patient on maintenance dialysis now has exactly one hemodialysis session on every schedule day of its span: the discharge day gets an inpatient session ending before the discharge when the stay replaces the outpatient one, the admission day uses the outpatient visit's own start minute, and each maintenance session lowers the following days' potassium, creatinine and urea like an acute one; CIF drift, a MINOR-class change, limited to stays of patients on maintenance dialysis (#4662, #4663)
- A staged chronic problem states the stage the longitudinal state holds in every record: a person who carries any staged code (not only CKD) takes the first snapshot's stage in the years before it, the diabetes HbA1c stage included, and a chronic code added during the run starts its stage ladder in the year it joins the problem list from the code's own initial distribution with a person-scoped seed; seed 42, population 1000: records with an empty stage `J44` 579 to 0, `I48` 201 to 0, `F00` 179 to 0, `C34` 20 to 0, `N18` 35 to 0 (US), CIF drift, a MINOR-class change (#4668, #4669)
- The hemoglobin of a person on maintenance dialysis is now the same for both sexes, 10.9 g/dL (the midpoint of the USRDS 10.8 and JSDT 11.0 registry means, `maintenance_dialysis_hb_g_dl` in `physiology/reference_data/ckd_anemia.yaml`), where the single lift gave 11.6 g/dL for a man and 10.1 g/dL for a woman; acute anemia is still added and a person not on dialysis is unchanged. The state gains the flag `on_maintenance_dialysis`. Epoetin alfa at dialysis visits, given while the true hemoglobin is below the label limit, is now given at every visit of a man as of a woman (forced run: 2506 of 2820 visits before, 2820 of 2820 after). CIF drift, a MINOR-class change (#4674).
- JP intravenous heparin (acute coronary syndrome, pulmonary embolism, the dialysis circuit bolus) is coded with the heparin sodium injection (YJ 3334401A6140) instead of the subcutaneous heparin calcium product, which is kept for the subcutaneous route; `drugs.yaml` gains `refined_route_classes` so a drug can hold a `subcutaneous` YJ product beside its `injection` one; the YJ code is the `order_code` of the CIF order, so this is CIF drift, a MINOR-class change (#4671)
- An implied hypertension (`I10`) or diabetes (`E11` / `E10`) problem that an admission adds to the problem list now states its stage in every later record: the HbA1c latent of a diabetes problem added during the run is seeded in the snapshot of the year it joins the list, and an implied `I10` takes a stage from the distribution the activation draws from, both from the generator the stage seeding already makes for the person and the code, so no stream moves, and the HbA1c lab reads the latent of the first snapshot for a year before it so one series states every record of a person with diabetes; CIF drift, a MINOR-class change (#4686)
- The short-acting bronchodilator of a COPD exacerbation now steps down over the stay instead of running six times a day until discharge: nebulised albuterol every 4 hours, then every 6 hours, then as needed, with the steps on the course clock (ADR AD-73, a new `schedule` key of a `drugs.first_line` entry) so they follow the course of the stay; the ipratropium nebuliser stops after the acute phase, no scheduled nebuliser runs on the day of discharge, and an as-needed short-acting beta2-agonist (catalog class `bronchodilator.saba`) is charted at a vitals round that shows respiratory distress instead of on a fixed clock. Schedule from the GOLD 2024 report (every 2-4 hours by response; long-acting bronchodilators continued or started before discharge); the days of the steps are stated conventions. CIF drift, a MINOR-class change (#4048)
- The antibiotic course of an operated acute appendicitis or acute cholecystitis stay now follows the source control and the stay's severity instead of running to the discharge (#4718): the uncomplicated appendicitis and the Grade I-II cholecystitis (`moderate`) end the IV antibiotic when the operation ends (no step-down, no oral antibiotic on the discharge prescription), the complicated appendicitis and Grade III cholecystitis (`severe`) end it 4 days after the operation (a model convention inside the 3-5 days of WSES 2020 and the 4 to 7 days of Tokyo Guidelines 2018), keep the cholecystitis step-down for the days the course has left, and continue the oral drug at discharge only for the days left. The escalation antibiotic and the piperacillin-tazobactam of the treatment-resistant archetype end with the same course. CIF drift, a MINOR-class change (#4718)
- An operated stay (for example a hip fracture repair) is no longer discharged before its first post-operative rehabilitation session: the stay now ends after that session, the first session is never skipped, and a planned discharge is never earlier than admission plus the disease's `target_los` minimum, whatever discharge hour is drawn; CIF drift, a MINOR-class change (#4728).
- A vital-sign round is no longer timed before an admission that falls inside the round, and an order replaced during an ongoing stay now records its end (found while moving population draws to the cohort streams); CIF drift, a MINOR-class change (#4724).
- An order of a stay still open at the snapshot whose result is reported after the snapshot holds no result yet; CIF drift, a MINOR-class change (#4724).
- `clinosim list-diseases` no longer stops with `KeyError` on the first ED or outpatient condition: their chief complaints are `{en, ja}` maps, and the listing now shows the English text as it already did for inpatient protocols (Issue #4744).
- Flagged reference values and unverifiable sources are resolved: JP obesity-diagnosis rates come from a Japanese claims study instead of a copy of the US rates, My Number card and insurance-card registration rates follow the 2025 national statistics, the evaluation's pneumonia WBC and anaemia limits agree with their cited criteria, and unreadable citations are replaced or the value is labelled a modelling choice (CIF drift for JP, a MINOR-class change) (#4849).
- US vital-sign Observations conform to US Core 9.0.0: they declare their US Core profile, SpO2 carries LOINC 2708-6 and 59408-5 with the oxygen flow component, body measurements carry the performer, and for every country head circumference uses LOINC 9843-4 and the AVPU consciousness value uses the correct SNOMED CT concepts (the V and P concepts were wrong); FHIR-only (#4825).
- US PractitionerRole carries telecom (US Core pd-1), payer Organizations carry `active`, history ABO / Rh Observations keep the laboratory category, and the displays of SNOMED CT 363679005 and CVX 17 match their code systems; JP output gains the same telecom, `active` and category; FHIR-only (#4826).
- US code systems align with US Core 9.0.0: CPT codings carry no AMA display (clinosim's own procedure names appear in `text` and in narrative documents), the operating-room location type and practitioner role codes come from the US Core value sets, and the validated sample's terminology errors go from 6 to 0; for every country the document format uses the IHE format-code system and 24-hour intake / output volumes use `mL/(24.h)`; FHIR-only (#4835).
- The CR and MR modality displays are the DICOM texts ("Computed Radiography", "Magnetic Resonance"), which clears the validator's wrong-display error on US ImagingStudy; FHIR-only.
- The sepsis and AKI benchmark labels read `condition_event.ground_truth_diseases` (the field the CIF writes) instead of the never-written `disease_id`, keeping the admission-code fallback; the docs state the definition and that the label is the generator's own ground truth; no CIF change (#4806).
- A follow-up plan or discharge instruction in the template narrative names a drug class as continued only when the patient has an active prescription of that class, which removes the unsupported 「RAS 阻害薬継続」 from about 78% of JP CKD notes and the unbacked drug lines of the heart-failure and other chronic plans (#4883).
- The acute kidney injury crystalloid (US lactated Ringer's, JP normal saline) is a bounded fluid challenge of at most 6 hours that ends earlier on an anuric day, on a potassium of 6.0 mmol/L or more, or when dialysis starts, instead of running at 500 mL/h for the whole stay; CIF drift, a MINOR-class change (#4884).
- Outpatient renewals and discharge prescriptions read the latest resulted potassium (the visit's own result first, then the last inpatient result carried to the outpatient record), and ARB, ACE inhibitor, MRA and potassium-sparing diuretic prescriptions are held at a potassium of 6.0 mmol/L or more; renewals containing these drugs are issued at the potassium result time; CIF drift, a MINOR-class change (#4886).
- The Composition sections "Medications at home" and "Discharge medications" (US H&P and discharge summary, JP 服薬歴 and 退院時投薬指示) reference only the home-medication requests and the discharge prescriptions, no section references a resource written after the document, and each Observation section takes its own category; FHIR-only (#4890).
- The JP population has its own smoking and alcohol-dependence rates instead of the generic fallback (current smoking 24.5% of men and 6.5% of women from the 2024 National Health and Nutrition Survey, alcohol dependence F10.2 1.9% of men and 0.2% of women from Osaki et al. 2016); CIF drift (JP), a MINOR-class change (#4892).
- The newborn of a cesarean delivery is coded `Z38.01` in the US cohort (`Z38.00` for a vaginal birth, JP WHO ICD-10 stays `Z38.0` for both); CIF drift (US), a MINOR-class change (#4893). A visit whose diagnosis is the generic family code no longer repeats it next to the more specific problem-list code, so dialysis patients' visits keep `N18.6` (US) or `N18.5` (JP) instead of an extra `N18.9` (#4893).
- Chemotherapy visits order and give antiemetic premedication by each regimen's emetic risk (moderate risk a 5-HT3 antagonist plus dexamethasone, carboplatin regimens add an NK1 antagonist, low risk dexamethasone; US and JP drugs and doses differ and the JP products are YJ-coded); CIF drift, a MINOR-class change (#4894). ED encounter treatment entries accept an at-least-one group and every painful-injury ED visit gets at least one analgesic, chosen by weight without shifting other random draws; CIF drift, a MINOR-class change (#4894).
- Each visit's stage-scale Observation (CDR, EDSS, Hoehn and Yahr, mRS) has its own id and is dated at that visit, so no document section lists one dated after the document (US 72 and JP 319 late section entries, now 0); FHIR-only (#4897).
- Acute kidney injury furosemide ("if fluid overloaded") is no longer ordered at admission on every AKI stay: it is ordered on the first morning the patient's volume status shows overload and ends when the overload resolves (KDIGO 2012, 3.4.2); CIF drift, a MINOR-class change (#4898). The daily intake/output record's IV intake is the volume of the day's charted IV administrations (infusion rate times time run, stated volumes, per-drug bag volumes) and the net balance follows, instead of a draw from the patient state; CIF drift, a MINOR-class change (#4898).
- Every protocol crystalloid has an end: first-line fluid entries state their regimen, maintenance drips are capped at 100 mL/h and stop at oral intake, and bolus, titrated, resuscitation and perioperative orders end at their course end, so days with more than 3 L IV fell from 28 to 7 (US) and from 69 to 13 (JP); CIF drift, a MINOR-class change (#4899). The diabetic ketoacidosis saline is 500 mL/h for 4 hours, 250 mL/h for 16 hours, then runs until the ketoacidosis resolves (hour 48 at most) instead of one fixed rate until discharge (up to 85 L per stay), and it ends 2 hours after the first lab result that meets the resolution criteria, the same result that dates the switch to subcutaneous insulin and the end of the insulin and potassium infusions (up to a day earlier than before); DKA stays receive about 3 L less fluid and no day exceeds 5.8 L; CIF drift, a MINOR-class change (#4899, #4914, #4917).
- A visit diagnosed with a code more specific than its family's general problem-list entry (J44.1 beside J44, F32.2 beside F32, E11.10 beside E11) keeps its own Condition and the stay's references point at it; a per-family YAML says whether the code is an episode resolved at discharge or a refinement of the ongoing disease, which stays active; FHIR-only (#4903).
- A phased dose text is one order and one prescription per phase: rivaroxaban "15 mg BID for 21 days, then 20 mg daily" is two orders, discharge prescriptions state what is left of the 15 mg phase and outpatient renewals state the phase in force that day; CIF drift, a MINOR-class change (#4904). Treatment-resistant AF amiodarone is charted as a 150 mg single dose, then 1 mg/min for 6 hours, then 0.5 mg/min instead of 150 mg every four hours; CIF drift, a MINOR-class change (#4904).
- `Encounter.diagnosis` lists one entry per code and role (a generic comorbidity such as F32.9, J44.9, E11.9 or J45.909 is not listed beside the specific diagnosis of its family, a code that two JP source codes fold into is listed once, and a generic admitting diagnosis beside a specific discharge diagnosis stays); FHIR-only (#4915). Composition sections list what their text describes (discharge-summary Follow-up lists no laboratory requests, Hospital course lists the key procedures and panic results, the discharge and admitting diagnoses follow the `Encounter.diagnosis` role, Past medical history lists the problem-list entries, and triage, physical examination, nursing admission status and discharge readiness each list one set of vital signs or scale scores while the ED workup lists none); FHIR-only (#4915).
- No rolling 24 hours of a stay holds more acetaminophen than the label maximum of 4,000 mg counting all orders, routes and products (including the codeine and oxycodone combinations): a dose over it is delayed by at most an hour, or held; CIF drift, a MINOR-class change (#4916). An order written as a count of tablets or capsules ("1 tablet PO daily") states that count as its dose in the order, the request and the administrations; CIF drift, a MINOR-class change (#4916). The encounter diagnosis of a stay admitted through the ED begins at the ED arrival, so ED orders are never dated before the Condition they name as their reason; FHIR-only (#4916).
- `JP FHIR validate` loads the JP implementation guides from `.tgz` paths again, prints the first lines of a validator crash, and samples a lab Observation that declares the eCS profile (#4921).
- Japanese FHIR output is coded with Japanese code sets: no SNOMED CT or LOINC codings remain (laboratory results keep JLAC10, laboratory reports use the JP Core report code 検体検査報告書, documents use the JP Core document codes, vital signs and social history use the MEDIS nursing observation and JP social-history codes where they contain the item), `MedicationRequest.category` is the JP Core prescription category (入院処方 / 外来処方 / 退院処方), `DocumentReference` no longer carries the US Core `clinical-note` category, procedures carry the 9-digit receipt code of the 医科診療行為マスター with the master's name (ECG, echocardiography, ultrasound, endoscopy, bronchoscopy, lumbar puncture, angioplasty, pacemaker implantation, transfusion, oxygen, wound care, suture, catheter, splint and several fracture and joint operations; the rest are listed with the reason they keep a section number or text), every vaccine with a product in Japan is coded with its YJ code and product name from the MEDIS HOT master instead of CVX, and ICD-10 codes are written as the MHLW code system lists them (no decimal point, the dagger or asterisk mark, the closed fifth character for injuries); FHIR-only, US output unchanged (#4947, #4985, #4986, #4987, #4988, #4989, #4991, #4993, #4995).
- The pinned `jpfhir-terminology` package is 2.2608.0 (the release carrying the CoreLabo 2026.08 CodeSystem the JP-CLINS 1.13.0 value sets select), so the laboratory Observation validates again and the JP profile check passes 8 of 8; the validator-side copy of the LOINC CodeSystem is dropped; no CIF or FHIR output change (#4992, #4996).
- US codes: a rehabilitation ward Location is typed `RHU` instead of `HUACC` and `LPN` is no longer a qualification coding (HL7 does not define them); Conditions that carried J46, K35.9, S06.50, S06.51, S06.52 or S67.8 carry J45.902, K35.80, S06.5X0A, S06.5X1A, S06.5X2A or S67.40XA from the FY2027 code set; the US private payer display name is "Private health plan (individual market)" instead of a Blue Cross Blue Shield name; FHIR-only, the CIF keeps its internal values (#4965, #4966, #4968).
- Japanese text next to LOINC codes is clinosim's own wording and no Japanese is stored in the LOINC registry, which meets the LOINC licence; the ClinicalImpression LOINC display in the CIF is now English; CIF drift, a MINOR-class change (#4941).
- Laboratory reference ranges no longer reproduce the JCCLS common reference ranges or Tietz values: each range cites an openly licensed or government source or is labelled a simulation setting, so interpretation flags and `referenceRange` change for many analytes in JP and US output; CIF drift, a MINOR-class change (#4940).
- The Japanese name table is built from Wikidata (CC0): about 980 surnames and about 3,500 male and 1,450 female given names with katakana readings, weighted by the number of people bearing each name (regenerate with `scripts/build_jp_names_from_wikidata.py`); generated Japanese person names change; CIF drift (JP), a MINOR-class change (#4948).
- US addresses no longer use seven Massachusetts ZIP codes where nobody lives (02101, 01601, 01101, 01853, 02303, 01903, 02447); the ZIP lists are checked against the Census Bureau 2020 ZCTA relationship file, the Japanese prefecture codes against the MIC local government code list and the Japanese postal codes against Japan Post KEN_ALL, with no change to Japanese output; CIF drift (US), a MINOR-class change (#4970).
- The population is built for the first day of the simulation window instead of a fixed 2024: dates of birth move about one to two years earlier for a default window, and age-dependent care (screening, vaccination, Medicare eligibility, pediatric and age-band rules) matches the age the patient has on the event date; every cohort differs from the previous release; CIF drift, a MINOR-class change (#5045). The `age` column of `patients.csv` and the narrative fact tags hold the age on the date of the record's first encounter instead of the age fixed when the population was built (#5043).
- The unused `time_resolution` key is removed from each encounter in the CIF patient files; FHIR output is unchanged; CIF drift, a MINOR-class change (#5042).
- US chronic conditions follow diagnosed prevalence: hypertension and diabetes use the aware prevalence of NCHS Data Briefs 511 and 516 (hypertension 47.5 to 33.0 % of adult patients, diabetes moving toward older ages at 20.5 % at 60+) and chronic kidney disease about 2.4 % of adults (1.0 / 2.0 / 5.0 % at ages 18-39 / 40-59 / 60+) with a US starting stage mix that keeps the maintenance-dialysis population at the national count; stable chronic patients have 4 follow-up visits a year instead of 6 (dyslipidemia and hypothyroidism 2), and patients whose most frequently followed condition is stable type 2 diabetes are seen every 6 months (ADA Standards of Care 2025) and their "next visit" line says 6 months, so US ambulatory visits per adult-year fall from 5.6 to 5.0; CIF drift (US), a MINOR-class change (#5054, #5068, #5070, #5075).
- Japanese chronic conditions follow the diagnosed prevalence of the MHLW Patient Survey 2023 (table 159) instead of screening or lifetime-survey prevalence: hypertension, diabetes, dyslipidemia, COPD and depression are carried at diagnosed levels (COPD exacerbation admissions fall), chronic kidney disease is 0.34 / 0.97 / 1.35 % at ages 40-59 / 60-69 / 70 and over with a Japanese starting stage mix (about 60 % at stage G5) and a yearly onset rate of 0.015 %, so a Japanese cohort has about a tenth of the CKD diagnoses while maintenance dialysis follows the JSDT count (2.8 per 1000 residents against 5.0 before), and Japan has its own follow-up intervals fitted to the Patient Survey one-day outpatient rates (every 2 months for hypertension, type 2 diabetes, heart failure, atrial fibrillation and ischemic heart disease, every 3 months for dyslipidemia, COPD and CKD, a yearly cap of 12 against 6 elsewhere), which raises ambulatory visits per adult from 5.4 to 6.5 a year; US output is unchanged; CIF drift (JP), a MINOR-class change (#5054, #5058, #5063, #5066).
- A home order that stays beside an admission order of the same route class (the home acetaminophen PO that covers the protocol's as-needed PO order) is held when an admission order of the same drug in another route class (the protocol's IV order) also exists, so the two do not run side by side; CIF drift, a MINOR-class change (#5063).
- The per-country CKD onset-rate and stage-mix loaders cached only eight entries and re-read their YAML on every call, which made cohort generation and the unit tests markedly slower; every country entry is cached now; no change to generated data (#5072).
- Outpatient notes now show the score of a screening questionnaire taken at the visit, and a positive postpartum depression (EPDS) screen shows its follow-up line instead of "results pending"; the US death certificate lists the stay's interventional and surgical procedures (for example PCI) with their dates instead of "Surgery: none". Narrative-only, no change to structured CIF (#5094).
- The Goals of a patient who has died are `cancelled` with `statusDate` at the date of death and a `statusReason`, instead of staying `active`; FHIR-only (#5095).
- Cardiogenic and hemorrhagic shock complications show sustained hypotension, tachycardia and lactate, and cardiogenic shock is treated with a norepinephrine infusion; CIF drift, a MINOR-class change (#5096).
- A home device still in use when the patient dies ends at the date of death (DeviceUseStatement `completed` with an end date, Device `inactive`) instead of staying `active`, and implants stay `active`; FHIR-only (#5097).
- Drug safety: NSAIDs are no longer ordered or prescribed from 20 weeks of pregnancy, and ACE inhibitors, ARBs and warfarin are no longer ordered or prescribed during pregnancy, on any emergency, outpatient, inpatient or discharge path, and an NSAID is replaced by acetaminophen; CIF drift for pregnant patients, a MINOR-class change (#5098).
- Red-cell transfusion no longer happens by a flat probability at admission: it follows a hemoglobin below 7 g/dL, or, in gastrointestinal bleeding and severe trauma, a shock index of 1.0 or more in the first 24 hours; CIF drift, a MINOR-class change (#5099).
- Emergency visits for a minor traffic accident, a dog bite and a fall in an older adult are coded with the injury (a neck sprain, lower-back strain, open bite or bruise) as the diagnosis and the external cause as a secondary diagnosis, in both the US and Japanese output; CIF drift, a MINOR-class change (#5100).
- US output: a patient with hypertension and chronic kidney disease carries I12.9 or I12.0 (I13.0 or I13.2 with heart failure) beside the N18.x code instead of I10, following the ICD-10-CM presumption of hypertensive kidney disease, and hypertension with heart failure and no kidney disease is coded I11.0 beside the I50.- code, with every coded list (discharge summary, progress, operative, care plan and death summary notes, Procedure and Encounter reasons) using the same combined code as the problem list; FHIR output and the coded lists of the template narratives change (CIF narrative drift in a small number of documents, a MINOR-class change); Japanese output is unchanged (#5101, #5106).
- `clinosim terminology fetch` works again for JP Core 1.1.2-clins after jpfhir.jp republished it (rebuild of 2026-12-20), and caches fetched earlier stay valid; FHIR-only, no change to generated data (#5105).
- The MEDIS-DC HOT code master names and extracts are no longer bundled; YJ product names and strengths are read from the bundled, unmodified MHLW drug price list. This is CIF drift, a MINOR-class change: 60 YJ codes of the catalog were replaced by listed products of the same ingredient, dosage form and strength, and most JP vaccine Immunization resources now carry text only because the price list does not hold them (#5112).

### Changed

- The template narrative pass reads a note's earlier lab results once per note instead of once per lab group and section, and the shared dict-or-attribute reader checks for a plain dict first: `narrate` on a 500-person cohort is about 30 % faster (JP 21.9 s to 14.5 s, US 13.5 s to 10.2 s) with byte-identical documents (#4780)
- The package no longer bundles the complete YJ medication code system built from the MEDIS 医薬品HOTコードマスター (`JP_MedicationCodeYJ_CS_full.json`, 23,923 concepts, about 2.6 MB); the JP YJ gate reads `clinosim/codes/authoritative/yj_medis_hot_used.json`, the 272 codes of `yj.yaml` that the master lists with the names `yj.yaml` already holds, a guard test fails when a catalog code is missing from it, and `clinosim/codes/authoritative/README.md` documents how to verify a new code against the master; generated output is unchanged (#4026)
- A `NOTICE` file names, for each bundled terminology, the owner, the edition bundled and the owner's page, quoting the statements read there (unreadable pages are marked not confirmed), with a statement of use of the MEDIS-DC standard masters and the statement the RxNorm Terms of Service requests; the sdist now includes `NOTICE` and `THIRD_PARTY_TERMINOLOGIES.md` (en / ja), and the `metadata.version` of `loinc.yaml`, `snomed-ct.yaml`, `icd-10-cm.yaml`, `rxnorm.yaml`, `yj.yaml` and `k-codes.yaml` now names the edition of the snapshot each is verified against, checked by a test; generated output is unchanged (#4027)
- A reference-YAML validation error raised through `load_validated_yaml` now carries the note `in <path>`, so the traceback names the file; the exception type, message and `errors()` are unchanged (#3987)

- A medication stop marker (`DISCONTINUE: <drug>`) now names the order it stops and why in two CIF fields, `Order.stops_order_id` (the running order of the drug when the marker is written) and `Order.stop_reason` (`archetype_switch`, `antithrombotic_plan`, `complication_hold` or `complication_stop`); every marker is built by one function that requires both, the marker's text, id and time are unchanged, and FHIR and the narratives do not change; CIF drift, a MINOR-class change (#4180)
- The MedicationRequest of a stopped medication order states why it was stopped (the stop marker's reason, in the output language, English where a language has no phrase), through `fhir_emit_text.medication_stop_reason_<key>` phrases, a FHIR-only change (#4300)
- A home oral anticoagulant held at discharge after an intracerebral hemorrhage is restarted by a rule (each held entry gains `admitted_on` and `outcome`) instead of reappearing as a side effect of the next year's profile; CIF drift, a MINOR-class change (#4288)
- A continued home drug with an oral renal band is dosed by the band at admission, or not ordered with a hold entry on the safety-skip log, as its discharge item is; CIF drift, a MINOR-class change (#4319)
- Metformin, ACE inhibitors and ARBs held at discharge for acute kidney injury are recorded as held medications and restarted once the recheck recovers (`HeldMedication` gains `baseline_creatinine` and `resumed_creatinine`); CIF drift, a MINOR-class change (#4350)
- A home anticoagulant that a hemorrhagic stroke protocol holds is reversed with the protocol's `anticoagulant_reversal` orders (vitamin K, prothrombin complex concentrate, idarucizumab, andexanet alfa) through `order/anticoagulant_reversal.py`; CIF drift, a MINOR-class change (#4306)
- A cerebral infarction stay with an intracranial bleed (the hemorrhagic transformation, as a complication or as the sudden-decline course's day-2 stop) no longer starts an anticoagulant later in the stay or prescribes an antithrombotic at discharge: the stay records its bleed hold once, also when no running order was there to hold, a later deep vein thrombosis or pulmonary embolism treatment is recorded as withheld for the intracranial hemorrhage instead of being ordered, the stroke plan and the day loop start nothing after it, and the discharge gives no aspirin and leaves a home antithrombotic off with the intracranial reason (no anticoagulant, filter or mechanical prophylaxis is modelled; the decision is left to the follow-up); CIF drift, a MINOR-class change (#4457)
- A live discharge the state allows home can now go on to a nursing facility, decided from the record (age, discharge Barthel index, marital status) at a share calibrated per age band to the national reference (US 9.0 % of all discharges, JP 4.9 % to a facility), with a new `discharge_facility_by_record` encounter field and an "improved" discharge outcome instead of "not yet safe for home"; CIF drift, a MINOR-class change (#4585)
- `cif/metadata.json` now carries `cif_schema_version` (an integer, currently 1, the value of `CIF_SCHEMA_VERSION` in `clinosim/types/output.py`): the version of the shape of the CIF files, independent of `clinosim_version`, bumped when a reader of the previous version would misread a file (a field removed, renamed or changed in meaning). CIF drift (a metadata key), a MINOR-class change; no clinical record changes. A guard test pins the top-level fields of `CIFMetadata` and `CIFPatientRecord` per version, and the readers of `metadata.json` are tested on a dataset without the key and with an unknown key (#4595, #4596).
- `clinosim.api` now exports the hook types a plug-in is written against: `Enricher`, `register_enricher`, `POST_POPULATION`, `POST_ENCOUNTER`, `POST_RECORDS`, `EnricherContext` (its fields are now typed), `derive_sub_seed`, `OutputContext`, `OutputAdapter` and `BundleContext`, with the promised fields and the enricher RNG rule documented and the contributor recipes importing from `clinosim.api` (additive API, a MINOR-class change; no generated record changes) (#4590)
- IV-fluid supportive lines now declare a typed `regimen` (maintenance, bolus, titrated, resuscitation, other) that the order carries, instead of the maintenance-fluid stop rule parsing the display name; a fluid medication is named by its detail alone (no "IV_fluid: " / "輸液: " prefix) and the two trauma titrated infusions get a CONTINUOUS frequency (administrations per stay roughly double). CIF drift, a MINOR-class change. (#4398, #4335)
- The oral renal band key of `renal_antibiotic_dosing.yaml`, which the admission order of a continued home drug also reads, is renamed from `discharge_oral` to `oral_bands`, with its schema field, accessors and docs; no record changes (#4423)
- The ACE inhibitors and ARBs (13 entries; perindopril stays for its US limit) leave the renal drug list, which could not change any decision for them; every record is identical, only the counters `drug_safety.admission_renal.reduce_home_dose` and `drug_safety.renal_hold.no_label_rule` fall (#4431)
- The renal drug list (`renal_medication_rules.yaml`) no longer gives each drug a `hold` / `reduce` category: `renal_drugs` is a list of drugs that each have a label rule, `renal_medication_rules()` returns their keys, and the counter `drug_safety.admission_renal.reduce_home_dose`, which only counted a category that decided nothing, is removed; every CIF, narrative and FHIR file is identical (#4623).
- The archetype-modifier condition `anticoagulant_use` (a home direct oral anticoagulant or vitamin K antagonist) is now evaluated for gastrointestinal bleeding and hemorrhagic stroke, centred on its measured share among the disease's admitted patients so the archetype mix of the disease is kept; the other 27 archetype-modifier names need a history, sub-type or order the patient record does not hold at admission and stay `planned`. CIF drift, a MINOR-class change (#4554)
- A FOLFOX cycle now has its second day: a chemotherapy visit the day after Day 1 gives leucovorin 200 mg/m2, the fluorouracil 400 mg/m2 bolus and the 22-hour fluorouracil 600 mg/m2 infusion as the oxaliplatin labels state (a `cycle_orders` entry carries `day`; the pre-treatment blood count stays on Day 1), CIF drift, a MINOR-class change (#4620)
- A home medication held at discharge is now exported as a FHIR `MedicationStatement`: `on-hold` from the hold date with the reason in the output language, `active` again from the day a restart or a later discharge prescription makes it a current medication; US is base R4, JP claims `JP_MedicationStatement` and is not referenced from the eCS discharge summary (FHIR-only, CIF unchanged) (#4352)
- A sourced share of CKD stage G5 patients is now on maintenance dialysis: a per-person marker (`PersonRecord` / `PatientProfile.maintenance_dialysis`, written to the CIF only when set) derived from the person id and a named salt without moving any random draw, at 0.62 in the US (USRDS 2018 Annual Data Report dialysis prevalence over dialysis plus NHANES stage G5) and 0.81 in Japan (JSDT working-group estimate of dialysis and non-dialysis G5 patients in 2009); such a patient lists Z99.2 and the CKD problem is emitted as N18.6 (JP: N18.5, the WHO / MHLW 2013 stage 5 code). CIF drift limited to the marked patients, a MINOR-class change (#4644)
- Patients on maintenance dialysis now have outpatient hemodialysis visits from the `dialysis_session` protocol, three a week (KDOQI 2015 Guideline 3.1, JSDT 2013 hemodialysis prescription) on one of two weekday patterns, inside the simulation window and up to the snapshot, with no visit during an inpatient stay (the stay replaces the sessions it covers), and a guard that every encounter protocol is reached by a scheduler or listed as unreachable with its reason; CIF drift, a MINOR-class change, limited to dialysis patients (#4645)
- A patient on maintenance dialysis takes the label's hemodialysis row of a renally dosed antibiotic (dose, interval, the supplemental dose after each session where the label states one) instead of a clearance band at placement, at the daily review and for infection antibiotics, quoted per drug from the US and Japanese labels; a drug whose label states no hemodialysis dose keeps its lowest band, and oral band drugs are decided at the lowest band; CIF drift, a MINOR-class change, limited to dialysis patients (#4646)
- An inpatient stay of a patient on maintenance dialysis now records a hemodialysis Procedure (the catalogue's `dialysis_acute`, performed by the stay's attending) on each full day of the stay that is a session day of the patient's weekly schedule, with no second session on a day the stay already places an acute one, and the supplemental dose that the US piperacillin/tazobactam and aztreonam labels state after each hemodialysis session is charted as an administration at the end of each session; CIF drift, a MINOR-class change, limited to stays of dialysis patients (none in the seed-42 population-1000 cohorts, which are unchanged) (#4656, #4657)
- A hemodialysis visit of a patient on maintenance dialysis records the circuit heparin bolus (US 25 units/kg from the Heparin Sodium Injection label, JP 1,000 units from the package insert) as an order and a MedicationAdministration, and gives epoetin alfa (new drug entry, RxNorm 105694, YJ 3999412A7028) while the visit's true hemoglobin is below the label's limit (US 11 g/dL, JP 12 g/dL); a scheduled visit's `treatment` entries can now carry a country-specific `locale_dose` and a `given_when` lab condition; CIF drift, a MINOR-class change, limited to the dialysis patients' visits (#4655)
- A GemNabP (nab-paclitaxel with gemcitabine) cycle now has chemotherapy visits on Days 1, 8 and 15 of its 28 days, each giving nab-paclitaxel 125 mg/m2 then gemcitabine 1000 mg/m2 as the ABRAXANE and gemcitabine labels state, and each starting with the blood count the labels ask for before every dose (a new `pretreatment_labs_days` key of a regimen; FOLFOX keeps Day 1 only); before, a cycle recorded a third of the label dose. CIF drift, a MINOR-class change: a GemNabP cycle goes from 1 encounter and 2 administrations to 3 and 6; no patient of the seed-42 US or JP cohort is on GemNabP, so those cohorts are unchanged (Issue #4640)
- Every `archetype_modifiers` condition name of the disease YAMLs now ends in one of two states (#4641): evaluated from what the record holds at admission, or removed. Seven names are evaluated: `prior_stroke` (a stroke or stroke-sequela code on the problem list), `FEV1_below_30` (a COPD problem at stage GOLD 4), `prior_vte`, `peptic_ulcer_history`, `prior_icu_admission` and `prior_icu_for_asthma` (earlier stays of the person, discharged on or before the admission, read from `visit_ledger.hospitalizations`; `HospitalizationSummary` records whether the stay included an ICU transfer) and the count `prior_dka_episodes >= 3`. Twenty names that the record cannot hold at admission (a decision made after the archetype is chosen such as `tpa_received`, a sub-type or finding such as `anterior_wall_MI`, a past condition the population model has no prevalence for such as `home_oxygen_use`) are removed from the disease data and are rejected at load; the archetype vocabulary has no `planned` name. Each evaluated modifier is centred on its measured share (`archetype_modifier_prevalence.yaml`, sample stated), so the archetype mix of a disease is the authored one; the shares of `anticoagulant_use` are re-measured on a larger sample. CIF drift, a MINOR-class change (US seed 42: one stay's archetype changed; JP: the shift reaches later records through the shared random stream).
- Removed five outpatient encounter protocols that no scheduler reached and that duplicate or lack a modelled trigger: `mental_health_followup` and `prescription_renewal` (the chronic follow-up visits already carry the psychiatric follow-up and the prescription renewal), `upper_endoscopy_diagnostic` (outpatient EGD is the annual procedure of the gastric cancer follow-up), `new_patient_referral` and `lab_result_consultation` (no referral or result-review model); no generated record changes (Part of #4654).
- **encounter**: a current smoker aged 18 or more now attends an occasional `smoking_cessation` visit and a person with knee osteoarthritis (M17) an occasional `orthopedic_injection` visit (Issue #4679). Both are drawn once a year by the person's own hash (no random stream moves) at the rates and the 90-day minimum injection interval of each protocol's `condition_schedule`, with the source quoted in the protocol YAML; the injection visit orders and gives lidocaine and triamcinolone (new catalog drug). CIF drift, a MINOR-class change: seed 42, population 1000, 2023-01-01 to 2025-01-01, US 0 to 25 cessation and 0 to 15 injection visits, JP 0 to 12 and 0 to 29.
- The Day 1, 8 and 15 doses of a GemNabP cycle now follow the blood count of the visit: the dose is the full dose, one or two label dose levels lower (nab-paclitaxel 100 or 75 mg/m2, gemcitabine 800 or 600 mg/m2), or the administration is charted as held with its reason (a Day-1 delay or a Day-8/15 withhold) and the visit has no administration procedure. The rules are data in `chemo_regimens.yaml` (`count_dose_rule`): the ABRAXANE label's Tables 3 and 4 for the US, the アブラキサン insert's C法 table for the JP nab-paclitaxel and the gemcitabine insert's white-cell and platelet rule for the JP gemcitabine. The simulated blood count of a GemNabP patient never reaches these bands (0 of 2400 forced visits), so no existing record changes (#4665).
- A patient discharged home alive from an index stay of `acute_mi`, `hip_fracture`, `vertebral_compression_fracture`, `wrist_fracture_surgical`, `elective_knee_arthroplasty`, `cerebral_infarction` or `hemorrhagic_stroke` now attends, at a sourced participation share (cardiac rehabilitation 16.5% of acute myocardial infarction stays, Ritchey et al. 2020; outpatient physical therapy 31% after a hip fracture, Film et al. 2024, and 11% after a stroke, Freburger et al.), a course of `cardiac_rehabilitation` (three sessions a week, 1 to 36 sessions by the source's session bands, starting 15 to 180 days after discharge, at most 150 days from the first session in JP) or `rehabilitation_outpatient` (two sessions a week, 16 sessions, a modelling convention) on the protocols' `recurring_schedule`; no session is held inside a later stay, after death or after the snapshot, and every draw is keyed by the stay so no other record moves. CIF drift, a MINOR-class change (#4680).
- Every elective admission (US knee arthroplasty) is now preceded by one outpatient pre-operative assessment visit 14 to 30 days earlier, on a clinic day, with the protocol's labs, chest X-ray and ECG; none before the window start, inside a stay or after the admission (Issue #4681). CIF drift, a MINOR-class change.
- A patient discharged from a `minor_laceration` ED visit that ordered sutures or skin staples now attends, with a stated share (0.7, a documented modelling convention), one `wound_care_followup` outpatient visit on the day the visit's own discharge advice names (5 days for a facial wound, otherwise a day drawn from 7-10, held on the next clinic day), coded Z48.02 (JP Z48.0) with a reason naming the suture or staple removal; tissue adhesive schedules none, and the visit is not held after death, during a stay or after the snapshot. CIF drift, a MINOR-class change (#4682)
- A GemNabP Day-1 dose delayed for a low blood count is now followed by a re-check visit of the same cycle day one week later (repeated until the count recovers or the year ends), and the cycle moves: Day 8, Day 15 and the next cycles follow the moved Day 1; a dose level reduced for a low count on Day 8 or 15 now carries to the next cycle of the course (one level further down when the counts reduce it again, to the label's second reduction), and a delay of one drug of the combination delays all of them (Issue #4689). CIF drift, a MINOR-class change, for a person on GemNabP.
- Step down the admission IV antibiotic of a pneumonia or urinary tract infection stay to its oral drug in hospital when the patient meets the guideline criteria (IDSA/ATS 2007 clinical stability for pneumonia, IDSA 2025 clinical improvement for complicated urinary tract infection; criteria and conventions in `antibiotic_step_down.yaml`): the IV course ends, the oral drug is ordered and given from its first dose slot, and the discharge prescription continues the days left; CIF drift, a MINOR-class change (#4112).
- A GemNabP visit's blood count now carries the marrow suppression of its cycle day, with a per-course patient sensitivity fitted to the ABRAXANE label's neutropenia and thrombocytopenia rates, so the Day 8 and Day 15 counts reach the dose-modification bands; a new absolute neutrophil count (LOINC 751-8, JLAC10 differential 2A160, emitted Uncoded in Japan) is resulted with the pre-treatment CBC and judged by the count dose rule; CIF drift, a MINOR-class change (#4687, #4688)
- The history names that the archetype modifiers read (`prior_stroke`, `FEV1_below_30`, `prior_vte`, `peptic_ulcer_history`, `prior_icu_admission`, `prior_icu_for_asthma` and the `prior_dka_episodes` count) are now evaluated from the patient record in the severity-modifier and complication risk-factor vocabularies too, instead of staying `planned` (always False), so a name means one thing in all three; the draws they change are centred on the measured share (`severity_modifier_expectation.yaml`, the history kinds in `risk_factor_expectation.yaml`), so the severity mix and the complication rate of a disease do not move. CIF drift, a MINOR-class change (#4676)
- A patient admitted early in the window now carries the history that precedes it, in the share published epidemiology gives for the admitted patients of the disease (`prior_history_prevalence.yaml`): a previous stroke for cerebral infarction (23.0 %, Riksstroke), a previous venous thromboembolism for deep vein thrombosis (16.1 %, RIETE) and a history of peptic ulcer for gi bleeding (12.6 %, one Saudi tertiary hospital); the share of the other history names has no published figure for admitted patients and stays a lower bound. The archetype shares are re-measured. CIF drift, a MINOR-class change (#4677)
- The admission IV antibiotic of sepsis, cellulitis and acute cholecystitis is now stepped down to its oral drug in hospital by criteria, like pneumonia and urinary tract infection (#4112): sepsis to levofloxacin on the clinical-stability values of the CAP guideline (a labelled convention, the Surviving Sepsis Campaign 2021 states no oral-switch criterion), cellulitis to cephalexin when there are no systemic signs of infection (IDSA 2014, figure 1 and recommendation 18), acute cholecystitis to cefditoren (JP) or amoxicillin-clavulanate (US, the IV metronidazole ends with the ceftriaxone) when the patient tolerates oral feeding and is afebrile and stable (Tokyo Guidelines 2018). Acute appendicitis has no step-down: the WSES 2020 text states no adult in-hospital criterion. The criteria, quotes and conventions are in `antibiotic_step_down.yaml`. CIF drift, a MINOR-class change (#4112)
- Determinism now means only that the same options give byte-identical output on any machine (META #4724). Per-feature RNG isolation (one seed per feature so that a change never moves other patients, stays or orders) is no longer a requirement: a change may move other data if its pull request says which outputs moved and why. The structured CIF of every cohort therefore differs from 0.7.x for the same seed; the same options still reproduce the same data.
- Chronic-condition incidence, pregnancy outcome, aging and longitudinal onset draws come from the cohort and per-person streams instead of per-feature seeds: the 13 `rng_isolated` YAML flags and the code reading them, five seed helpers and the population draw-and-discard burns are removed, and `generate_monthly_events` no longer takes `master_seed`. `generate_population` now opens households until the requested size is reached, so the head count no longer falls short of `--population`.
- The yearly patient activation reads the values a person already holds (disease stage, race, ethnicity, emergency-contact relationship, marital status, baseline vital signs, staged-condition severity) instead of drawing and discarding them again.
- Lab specimens and results, MAR times, daily output, AVPU, ADL and facility discharge, the discharge prescription, the vasopressor start, radiation therapy and the ambulatory visit length are drawn from the stay or visit generator; thirteen per-feature seeds and the stay-side discarded draws are removed.
- Procedure, complication, terminal-course, resuscitation, code-status, co-disease and sleep-study randomness now comes from the stay (or visit) generator instead of ten isolation-only per-feature seeds (`issue939_procedure_seed`, `procedure_detail_seed`, `complication_antibiotic_seed`, `complication_treatment_seed`, `complication_action_seed`, `terminal_course_seed`, `resuscitation_seed`, `airway_declined_seed`, `co_disease_orders_seed`, `sleep_study_seed`), which are removed (META #4724). The same options still give the same data; the values of the affected draws differ from earlier releases: bedside and intervention procedure draws and site details, the staff draw of a complication's charted doses, the final-hours vital noise before an in-hospital death, the co-disease's admission order times, the apnea-hypopnea index of a baseline sleep study, and the decision to decline intubation. Later draws of the same stay move with them.
- The resuscitation attempt of a full-code in-hospital death takes its duration from an enricher generator (`ENRICHER_SEED_OFFSETS["resuscitation"]`), the same pattern as `code_status`, because the enricher runs after the stay.
- The decision to decline intubation is drawn once per stay, at the first airway escalation, and kept on the run, so every later question about the airway gets the same answer.
- `ComplicationActionContext.chart(orders)` no longer takes a seed; `apply_terminal_course`, `procedure_details`, `age_gated_procedures`, `co_disease_orders`, `sleep_study_ahi`, `sleep_study_result_order`, `airway_declined` and `attempt_minutes` take the generator they draw from.
- Perinatal, newborn, health-checkup, imaging and metabolic randomness now comes from the generator already in scope (the delivery generator, the cohort generator, or an enricher sub-seed) instead of per-feature seeds, which are removed (META #4724): `epds_screening_seed`, `newborn_seed`, `newborn_conditions_seed` and `aging_sub_seed`, plus the per-person hash draws of the newborn, health-checkup, imaging-report and metabolic enrichers. The same options still give the same data; the values of the affected draws differ from earlier releases: the cesarean decision, the newborn's sex, name, conditions, Apgar scores, shift vitals, hearing, metabolic and bilirubin screens, the newborn's blood group and inherited single-gene status, the postpartum depression screen score, the health-checkup subset and checkup physician, imaging report times, and the E66, NAFLD and OSA assignments. Later draws of the same delivery move with them.
- The newborn enricher and the metabolic enricher use new enricher sub-seed offsets (`ENRICHER_SEED_OFFSETS["newborn"]`, `["metabolic"]`). The metabolic-screen verdict and result time are drawn once and shared by the heel-stick procedure and the workflow data; the newborn's ABO/Rh is derived once, from the mother and the household father.
- Delivery complications (`bp_override`, `lab_orders`) draw from the delivery generator, so a delivery with a kept complication no longer keeps later vitals identical to one without; a delivery with no kept complication draws nothing for them.
- `register_newborn`, `initialize_newborn_biology`, `derive_newborn_blood_type`, `derive_newborn_rh_factor`, the single-gene inheritance functions, the newborn builders, `sample_epds_score`, `checkup_attending` and `report_issued_datetime` now take the generator they draw from.
- The staff roster is now generated from its own phase stream (`derive_phase_rng(master_seed, PHASE_ROSTER, "roster")`) instead of a seed XOR-ed with a magic constant (META #4724). The same options still give the same data; the generated staff (names, ids, assignment of staff to records) differ from earlier releases, and the documents and FHIR resources that name staff move with them. Patients, encounters and clinical values are unchanged.
- `text_seed` is removed (it had no production caller left). The module docstring of `clinosim/seeding.py`, the determinism spec (section 3, English and Japanese), the shared-helpers catalog and the comments and READMEs that still described per-feature RNG isolation as a requirement now describe what remains: stream derivation, phase and enricher streams, and the person- and stay-coherence seeds.
- The released JP dataset presets and code catalogs are built with the JP-CLINS packages obtained through `clinosim terminology fetch` (pins only in `clinosim/codes/sources.yaml`), and the release fails when a JP preset fails the JP-CLINS lab axis, so the lab codes of the released JP presets change from legacy 5-digit JLAC10 OIDs to JP-CLINS JLAC10 coding; CI, release, nightly and validation workflows fetch packages the same way and US validation targets US Core 9.0.0 (#4815).
- The bundled RxNorm data is updated to RxNav 07-Dec-2026: all 1,454 bundled RxCUIs were re-checked and none was remapped, the SCD table gains current strengths and nine more catalog drugs, and the refresh script prunes unused SCDs and re-verifies every concept (#4856).
- The template narrative pass reads a patient's structural record files once per pass instead of once per document context (a dialysis patient has 150 to 170 records a year, so the old pass cost about N squared reads), which removes the +324 % narrative slowdown seen against v0.7.5; narratives are byte-identical (#4755).
- Release assets are only the sdist and the wheel: dataset presets and `clinosim-codes-*.ndjson` catalogs are no longer attached; run `clinosim terminology fetch` for your country and then `clinosim dataset build` or `clinosim catalog-codes` to generate them yourself (#4937).

### Development and documentation

- The WHO ICD-10 English titles and the MHLW Japanese ICD-10 names are no longer bundled; they are fetched with `clinosim terminology fetch --country jp` (the Japanese names are required for Japan, the English titles are optional); FHIR-only, generated output is unchanged when the files are fetched (#5110).
- Japanese procedure names are no longer bundled; they are read from the owner's procedure master, which `clinosim terminology fetch --country jp` now downloads; Japanese generation requires the file; FHIR-only, output is unchanged when the file is installed (#5111).
- Tests, reference narratives and documentation no longer contain names owned by the terminology owners (Japanese ICD-10 names, procedure master names, ICD-10 titles, product names); narrative reference files store `{system:code}` instead, and a guard test checks the tree, the wheel and the source archive; a new "Intended use and generated data" section is added to the README and the Terminologies page; no change to generated data (#5113).
- Documentation: the README, the documentation home page and the Quick start page open with the same first-run commands for the US and Japan, including the one-time `clinosim terminology fetch --country jp`; the home page's Japanese example no longer fails on a fresh install (#5119).
- Documentation: the datasheet, the JP dataset cards and Using the data describe the current Japanese terminology sources and editions, and list everything `clinosim terminology fetch --country jp` installs (#5121).
- Package files no longer carry names that belong to the terminology owners (comments next to receipt codes and ICD-10 titles); generated output is unchanged; the guard allows no owner name anywhere except an explicit, reasoned list of coincidences with clinosim's own wording (#5115).
- The approved design for the modular structure, in-stay extension points and shared structures is added as `docs/superpowers/specs/2026-11-28-modular-hooks-design.md`, with ADRs AD-72 (stay extension points) and AD-73 (course clock declared per item) (#3975)
- Refactoring pull requests can now be proven on the code they move: `scripts/refactor-diff.sh <base> <head>` generates a forced-scenario corpus (`tests/refactor_corpus/`, one forced stay per complication action, response, discharge criterion, hospital-acquired infection, delivery mode and ED admission, US and JP) and US and JP cohorts on both commits, compares every CIF, narrative and FHIR file, and prints RNG-neutral fired counters (`clinosim/fired_counters.py`) for each path; a CI job runs it for pull requests labelled `refactoring` (#3976)
- The code/data separation ratchet is now rename-aware and conflict-free: the baseline stores the total per rule plus content-keyed entries, the test fails only when a rule's total rises (a move or a decrease passes), new content keys are reported, and `--write` lowers the totals without ever raising one (#3977)
- A module-boundary ratchet test (`tests/unit/test_module_boundaries.py`) counts, with the AST over every import in `clinosim/`, foundation packages importing modules, domain modules and output and QA packages importing the simulator, private names imported across packages, and paths into another module's `reference_data`, and holds each total at its recorded baseline (rules in `docs/design-guides/implementation-rules.md` §2.1) (#3978)
- Add a per-module test-layout guard (a new flat `tests/unit/test_*.py` file or a new local `_patient` / `_stay` / `_record` builder fails, moves and removals pass, on the shared shrink-only ratchet baseline) and a one-command recipe in `tests/README.md` and `tests/README.ja.md` to run all tests of one module (#3990)
- The pull request template now follows the `Addresses #N` / `Part of #N` convention and asks for refactoring evidence, a `CIF changes:` paragraph, before and after numbers and sources; new clinical-data correction and refactoring issue forms and a `.github/CODEOWNERS` path-to-domain map were added (#3984)
- Corrected the country, document-type and disease recipes and the test commands in the contributor documentation (the country guide is rewritten from the country profile spec, `make test-unit` runs the directories CI runs, measured test durations replace the estimates), with the Japanese counterparts (#3985)
- `THIRD_PARTY_TERMINOLOGIES.md` (en / ja) lists every bundled terminology snapshot and code file that copies source text, with its edition, origin, what is copied, counts and the license page its owner publishes (unconfirmed licenses are marked as such), and the code-mapping spec asks a pull request that adds codes to name the source and its license; the ADR history now states when a decision record is needed, that the maintainer approves it and where it goes, and the ADR table of the architecture notes lists AD-61 and AD-64 to AD-73 (#3986)
- Split the narrative regression goldens into one file per document (`tests/fixtures/patient_profiles/<profile>/<variant>/<document_id>.json`) so pull requests that move different notes no longer conflict; `regenerate-goldens` removes the files of documents it no longer produces, and no golden content changed (#3982)
- A nightly suite of record invariants (`tests/invariants/`, `python -m tests.invariants`) checks over CIF that every timed item lies inside its encounter (the ED phase of a stay admitted through the ED included), that results follow their orders, that nothing follows a death, that no dose follows its order's stop and that no drug or lab analyte is ordered twice, on the forced-scenario corpus and a US and a JP cohort, against a shrink-only baseline; the item classes that may follow the end of an encounter are listed with their reason in `clinosim/modules/encounter/reference_data/rules/temporal_allowances.yaml` (#3983)
- The ICD-10 sex gating (`is_sex_locked_for`, `pick_sex_compatible_dx_code` and `icd10_sex_restrictions.yaml`) moves from the simulator into the diagnosis module, so the diagnosis engine no longer imports the simulator; no output changes (#3996)
- The complication vocabulary (the event schema, the coded diagnosis of a complication and the derived delirium, with their two reference YAMLs) now lives in `clinosim/modules/clinical_course/` instead of `clinosim/simulator/`, so the validator, output, document and observation modules no longer import the simulator for it; `_normalize_complication` is public as `normalize_complication`; no output changes (#3991)
- The display label of a complication token is now the public `complication_label(name, lang)` of `clinical_course` (requested language, then English, then the humanised token) instead of the narrative package's private `_localize_complication`, so the simulator no longer imports a private name of the document module for its order text; labels and output are unchanged (#3992)
- Created the `renal` module: the antibiotic renal dose bands, the AKI response and renal replacement, with their reference data, moved out of `clinosim/simulator/`, so the document narrative no longer imports the simulator for the AKI course; no behavior change (#3994)
- Created the `critical_care` module: the oxygen course, the ICU step-down and the airway, shock and ICU escalation predicates, with their reference data and constants, moved out of `clinosim/simulator/`; no behavior change (#3995)
- The device module now owns the catheter and ventilator placement and removal rule (`device_removal`) with its reference data, moved out of `clinosim/simulator/`, so the device engine no longer imports the simulator; no behavior change (#4000)
- The structured simulation log moved from `clinosim/simulator/log.py` to the foundation module `clinosim/log.py`, so the output adapters, the narrative passes and the population module no longer import the simulator to write a log line; the logger name, the event schema and `simulator.log` are unchanged (#3993)
- The enricher context dataclass `EnricherContext` moved from `clinosim/simulator/enrichers.py` to `clinosim/types/enricher.py`, so the `diagnosis` and `order` modules no longer import the simulator for a type; fields, defaults and every output are unchanged (#3997)
- The population module now owns the pregnancy outcome (delivery or abortion) of a conception instead of importing the simulator, and publishes the name sampling, phone generation, developmental-stage and pediatric anthropometry names that other packages import under public module names (`person_identity`, `pediatric_anthropometry`, `parse_encounter_datetime`); no behavior change, output and random draws are byte-identical (#4005)
- Own the triple antithrombotic limit in `drug_safety`: `limit_triple_antithrombotic` moves from the simulator's discharge-prescription file to `clinosim/modules/drug_safety/engine.py`, so the patient module no longer imports the simulator for it; a behavior-preserving move (#4004)
- Disease YAML validation now goes through public `validate_*` functions of `clinical_course` and `physiology` instead of their private names; no output change (#4007)
- The medication-route vocabulary and the validator of YAML route values moved from the FHIR builder's reference-data file to `clinosim/codes/route.py`, so `locale`, `disease` and `encounter` no longer import an output module to check their YAML; no output change (#4008)
- The record invariants of `tests/invariants/` now also run on the FHIR export of the corpus and the US and JP cohorts through a FHIR adapter that builds the same record shape, so each rule is written once; they add report rules (request before report, results before report, specimen before result, one Encounter per report) and a dose-before-period-start rule, with the FHIR totals recorded in the shrink-only baseline (#4043)
- The department and ward ids of an ED encounter (`ED_DEPARTMENT_ID`, `ED_WARD_ID`) and the longest finite discharge-prescription course (`ACUTE_COURSE_MAX_DAYS`) moved from the simulator threshold files to `clinosim/types/encounter.py`, and the event reference vocabulary (`EVENT_LABELS`, `event_ref_kind`) moved from `clinosim/simulator/event_refs.py` to `clinosim/modules/validator/event_refs.py`, so the FHIR output and the validator no longer import the simulator; values and every output are unchanged (#3998)
- Importing a submodule of `clinosim.simulator` no longer loads the whole simulator: the package entry points (`main`, `run_alpha`, `run_beta`, `run_forced`, `load_all_disease_protocols`) are resolved on first access and stay importable from `clinosim.simulator`; no output changes (#3988)
- The statin monitoring and ketoacidosis resolution rules (with their reference YAML) now live in the `metabolic` module instead of the simulator, so the outpatient note no longer imports the simulator; no output changes (#4001)
- The medication stop marker (the `DISCONTINUE:` order text and the stop and hold order-id markers) is written and read by one helper, `clinosim/modules/order/stop_marker.py`, in place of the hand-written forms at 12 files, with no change to any output (#3989)
- Make the JP copay rule and the JP-CLINS lab coding import public names only: the copay helpers move to `clinosim/modules/identity/copay.py` and `ANALYTE_TO_SLICE_NAME` is public, with no output change (#4009)
- Record invariants: a newborn metabolic screening result issued after the birth stay is admitted by a stated modelling allowance (the longest modelled turnaround, 353 hours after the end of the stay) instead of counting as a `window.after_end` violation; no simulator output changes (#4069)
- The record invariants now check the imaging report time on the CIF layer (`extensions.imaging[].report.issued_datetime`, the value the radiology DiagnosticReport `issued` and the imaging report Composition date already carry), and the temporal allowance table admits an imaging report, and its Composition, of an outpatient or emergency visit up to 48 hours after the visit ended, the longest read time of the imaging read-time model (#4068)
- A lab result of a specimen collected in the emergency department stays on the ED Encounter where it was collected, and the record invariants allow it to be issued up to 2 hours (the routine lab turnaround cap of the hospital configuration) after that Encounter ended; one item class of the temporal allowance table may now have entries for disjoint encounter types (#4067)
- The order module now owns the medication route heuristic (`determine_route`), the child dosing helpers (`child_dosing`, `dose_orders_for_child`), the maintenance IV-fluid stop and the permissive-hypertension window with their reference data, moved out of `clinosim/simulator/`, so the order engine, the antibiotic enricher and the JP drug-order-code plug-in no longer import the simulator or one of its private names; no behavior change (#3999)
- Modules read another module's reference data through owner accessors instead of building paths into its `reference_data` directory: disease and encounter id listings, the imaging impression keywords, the pediatric schedule labels and the lab-panel definition; the boundary ratchet's foreign-reference-data count falls from 12 to 2, no output changes (#4006)
- The observation module now owns the ventricular rate course of an arrhythmia stay (`ventricular_rate`), moved out of `clinosim/simulator/`, so the triage engine no longer imports the simulator; no behavior change (#4002)
- The triage module now owns the ED arrival vital signs (`ed_arrival_vitals` and the ED pain and capture-offset constants) and the observation module owns the AVPU inference (`avpu_from_state`), moved out of `clinosim/simulator/`, so the triage engine no longer imports the simulator; no behavior change (#4003)
- The `## Dependencies` section of every module README (English and Japanese) now names every other module that the module imports, at module level or inside a function (69 imports in 22 modules were missing, `newborn` had no section, and the `allergy`, `drug_safety` and `metabolic` sections said they imported no other module), the dependency tree of `MODULES.md` and a new import-graph table of the module dependency graph page are regenerated from the import graph with `python -m tests.unit.module_edges`, the package counts, the foundation label and the `clinosim.countries` docstring are corrected, and a new documentation test fails when a module imports a module that its README does not name, a documentation and test change with no behavior change (#4010)
- The refactoring proof corpus (`tests/refactor_corpus/`) is one file per scenario (`scenarios/<NNN>_<id>.yaml`, shared keys in `_defaults.yaml`) instead of one 499-line `scenarios.yaml`, so pull requests that add scenarios no longer conflict; the loader fails on a duplicate scenario id or an unknown key, naming the file, and the corpus output is unchanged (#4120)
- Document the public API rule the boundary ratchet enforces: a module's public API is the non-underscore names of its non-underscore submodules, listed under `## Public API`, `__init__.py` re-exports are optional, and external code uses `clinosim.api` (#4121)
- Renamed the HAI culture writer to `append_hai_culture` and the triage severity proof builder to `build_triage_severity_proof`, so the antibiotic and document audits no longer import private names of another module; output is unchanged (#4124)
- The condition evaluator of `disease.severity` is now the public `evaluate_condition`, which `clinical_course` imports instead of a private name; no behavior change (#4125)
- Renamed the imaging resolvers `_resolve_imaging_procedure_code_key` and `_body_site_key_from_snomed` to public names used by the order module and the FHIR adapter, dropping five private cross-package imports; output is unchanged (#4126)
- `llm_service` reads document codes through the `document` module's validated loader (`document_loinc_table()`, cached, evaluated on first use) instead of reading `document_type_specs.yaml` by path; `DOCUMENT_LOINC` stays importable. An inconsistent code table now fails at first use rather than at import (#4127).
- The free-text localizers of `clinosim/locale` that the FHIR adapter and the order module import now have public names (`localize_drug_name_for_country`, `localize_dosage_terms`, `localize_rate_adjustment`, `split_rate_adjustment_suffix`, `drug_name_patterns`, `DRUG_PATTERNS_CACHE`, `DOSAGE_PATTERNS_CACHE`, `section_table`), taking the private cross-package import count from 35 to 25; output is unchanged (#4128)
- The home-medication sampler `derive_home_medications` and the stroke-sequela stage tables (`patient.stroke_sequela_stages`) are public names of the `patient` module, so the longitudinal engine and the simulator no longer import private names (no output change) (#4129)
- Replace five single private cross-package imports (`_raw_catalog`, `_parse`, `_make_nka`, `_PATIENT_PROFILE_DIR`) with public names `raw_drug_catalog`, `parse_schedule_date`, `make_no_known_allergy` and `PATIENT_PROFILE_DIR`, with no change to output (#4130)
- A drift report test lists, per complication name and field, where the protocols that share a complication name differ (28 shared names, 133 differing fields), pinned to a committed snapshot so a new divergence fails the test with the complication, field and protocols and is accepted by regenerating the snapshot with one command (#4131).
- A characterization table test pins the inpatient discharge decision (early release, stay-ceiling extension, stop at the ceiling) over every combination of ventilation or NIV, vasoactive support, uncontrolled ventricular rate and unresolved findings (fever, AKI, potassium, dialysis), the physiological state class, `max_los` against the ceiling, the protocol's state-based discharge and the US and Japanese first release day, so the planned move of the discharge reasons into named criteria can be proven against all of them; tests only, no behavior change (#4132).
- The daily loop holds the list of running medication names that the drug-safety gate of a start during a hospital day checks against (antithrombotic plan, complication antibiotic, complication treatment) and the charting of the doses of orders started on a response or complication day (vasopressor start, complication antibiotic, complication treatment) once, as `running_medication_names` and `chart_new_orders`, instead of three copies each; no output change (#4133)
- The simulator no longer imports private helpers of the disease localization module: `disease_chief_complaint`, `disease_chief_complaint_ja` and `disease_department` are public and the country key comes from `country_slot(country, scheme="legacy_japan")`, with no change to any output (#4134).
- The four checks that decide whether a scheduled inpatient dose is held (vasopressor or inotrope infusion, hyperkalemia, acute kidney injury, lactate) now run in one `drug_safety` function, `mar_hold_reason` in `clinosim/modules/drug_safety/mar_holds.py`, which the MAR calls instead of repeating the chain inline; the same doses are held with the same reasons, and a guard test checks that both inpatient loops chart through it; no output change (#4135)
- One Cockcroft-Gault formula (`renal.clearance.cockcroft_gault`) now computes the creatinine clearance of both the antibiotic and anticoagulant renal dose and the VTE prophylaxis dose, each caller passing its own coefficients and edge policy (`guard`); the two separate formulas are removed; no behavior change (#4136)
- The ED phase of a via-ED admission is derived by one helper, `ed_phase_window` in the triage engine, at the triage, FHIR bridge, reattribution, first-encounter-start and ED document sites, with no change to any output (#4137).
- The complication blocks of the disease protocols are validated at load by a model that rejects an unknown key or a wrong type at any depth (detection, risk factors and sustained effects included) and a block key written as `null`, naming the file and the key path; the protocol keeps the blocks exactly as written, so no output changes (#4138)
- The imaging-exam display that maps an English LOINC long name or imaging LOINC code of `body_sites.yaml` to the registry display now lives in the imaging module (`clinosim.modules.imaging.display.imaging_exam_display`, index built from `load_body_sites`), so `locale` no longer reads the imaging module's reference data; `locale` keeps the imaging-exam table lookup as `imaging_exam_table_display`, which `order_test_display` reads; no output change (#4139)
- The hyperkalemia response and the hemodialysis response of the inpatient day move from the daily loop into their owner modules as `drug_safety.hyperkalemia.respond_to_hyperkalemia` and `renal.renal_replacement.renal_replacement_step`, which take the stay's values before the day and return what changed; the loop applies the results and calls the four after-results responses (hyperkalemia, AKI course, renal replacement, lactate course) in the same fixed order; no output change (#4140)
- The complication risk-factor vocabulary of clinical_course is now the public module `complication_risk_conditions` (it was a private `_`-prefixed module imported by the daily loop); output is unchanged (#4141).
- The reasons that hold an inpatient in hospital (ventilation or NIV, vasoactive support, an uncontrolled ventricular rate, unresolved AKI, fever, metabolic findings or recent dialysis) are now a list of named discharge criteria, `clinical_course.discharge_criteria.DISCHARGE_CRITERIA`, whose functions live in the critical_care, observation and renal modules; the daily loop evaluates the list instead of a branch per reason, so a new reason is a new entry; output is unchanged (#4142).
- The true-lab derivation (`patient_true_labs`) and the eGFR reported on the creatinine measured with it (`relate_egfr_to_creatinine`) moved from `clinosim/simulator/lab_pipeline.py` to `clinosim/modules/observation/true_labs.py`, so the monitoring enricher no longer imports the simulator and no domain module imports it; no behavior change (#4143)
- Moved the remaining hand-written ED-phase computations (the stroke last-known-well anchor and the ED work-up order period in the inpatient simulator, and the start of the ED note period) onto the ED-phase window helper, and restricted the guard test to the triage engine; output is unchanged (#4144)
- The decisions of the actions a complication declares (canonical action spelling, antibiotic, airway, treatment and stop regimens, renal and label dose rules, discharge continuation) and their reference YAML `complication_actions.yaml` moved from `clinosim/simulator/` to `clinosim/modules/clinical_course/`, the owner of complications, ahead of the action handlers; no behavior change (#4145)
- The empirical antibiotic of an infectious complication is now handler 10 of the complication action registry, `clinical_course.complication_handlers` (`antibiotic.py`), ordered and charted through the context Protocol the simulator implements instead of inline in the daily loop; the treatment or stop step is still called directly between the handlers before and after it, and output is unchanged (#4182).
- The complication actions that run after the antibiotic and treatment steps (non-invasive ventilation, airway, ICU transfer, AKI drug cancellation) are now a registry of handlers, `clinical_course.complication_handlers.COMPLICATION_ACTION_HANDLERS`, run in order over a small context Protocol the simulator implements, so a new action kind is one handler file and one entry in `clinical_course` without an edit of the daily loop; output is unchanged (#4183).
- The stop markers and the anticoagulation withhold of a complication's treatment or stop step now live in `clinical_course.complication_handlers.stop_orders` (`complication_stop_orders`, `log_anticoagulation_withhold`) and act on the stay through the complication action context instead of inline in the daily loop; the treatment orders are still in the daily loop, and output is unchanged (#4184).
- The treatment orders of a complication (therapeutic anticoagulation with its heparin lead-in and oral agent, the IV PPI with its oral step-down, the oral C. difficile regimen) are now placed by the treatment handler of the complication action registry (`clinical_course.complication_handlers.treatment`) through the complication action context instead of inline in the daily loop, so every complication action kind is a registry entry and the daily loop only runs the registry; output is unchanged (#4185).
- Which order still gives a drug during a stay is now answered by one read view in the order module, `clinosim.modules.order.medication_course` (`medication_courses`, `running_order`, `has_placed_order`), which replaces the day loop's two private scans at every call site; no behavior change (#4187).
- The sustained complication effects and the terminal course before an in-hospital death now live in `clinosim.modules.clinical_course` (`sustained_complication`, `terminal_course`), and the per-reading oxygen helpers they read in `clinosim.modules.critical_care.oxygen_therapy` (`o2_target`, `o2_for`, `spo2_on_oxygen`), with fired counters on the sustained holds; no behavior change (#4188).
- The per-item checks of the discharge prescription (allergy, renal, AKI and protocol holds, class reconciliation, dedup and dose) are module-level functions of `clinosim/simulator/discharge_rx.py` over one draft state (`_DischargeDraft`) instead of closures inside `build_discharge_rx`, and each check that removes or substitutes an item names itself with a fired counter (`discharge.hold.renal`, `discharge.hold.protocol`, `discharge.hold.aki`, `discharge.hold.allergy`, `discharge.reconcile.dropped`, `discharge.reconcile.evicted`); no output change (#4189)
- The item sources of the discharge prescription are named module-level steps of `clinosim/simulator/discharge_rx.py` over the draft state, called by `build_discharge_rx` in a fixed order (`_add_protocol_discharge_oral`, `_add_chronic_continuation`, `_add_continue_at_discharge`, `_add_complication_continuation`, `_dose_for_child`, `_log_pending_holds`), and only the two steps that sample the protocol receive the per-encounter generator; no output change (#4190)
- The drug-safety gate's list of active medications (home medications with an empty name dropped, then the running orders) is built by one function, `drug_safety.active_medications`, which the emergency discharge prescription, the emergency treatment orders and the complication recurrence-risk check now call; the output is unchanged (#4191)
- The FHIR export decides the encounter facts of a via-ED admission (inpatient encounter, ED bridge encounter, ED window) once per record in an `EncounterAttribution` on the bundle context, whose `encounter_for` gives the encounter the ED re-attribution walker leaves on a resource; the walker reads it instead of two undeclared cache attributes and counts each rewrite (`fhir.ed_reattribution.by_doc_type`, `fhir.ed_reattribution.by_time`), with no change to any output (#4192).
- The FHIR builders of lab and culture results, lab, radiology and blood-type reports, imaging studies and imaging-report Compositions, medication administrations, procedures and the ED note / ED triage note documents set the ED bridge encounter of a via-ED admission themselves through `attributed_encounter_id`, so the ED re-attribution walker now moves only MedicationRequest and ServiceRequest (whose requester it renames to the ED physician) and the never-firing document walker is removed, with no change to any output (#4193).
- The condition mutex rules (F31 drops F32 / F33, F33 drops F32, and the E11.9 emit rule beside a complication code) are a validated reference-data table, `condition_mutex.yaml`, instead of code constants and branches; no output changes (#4194)
- The id of the synthesized ED encounter of a via-ED admission (`{inpatient id}-ED`) is built by one helper, `triage.ed_bridge_encounter_id`, in the FHIR ED re-attribution and the document engine instead of being spelled at each site; the string is unchanged (#4196)
- The ED visit simulator builds its lab work-up, imaging orders and treatment orders in three named steps (`_ed_lab_orders`, `_ed_imaging_orders`, `_ed_treatment_orders`, with the presenting physiological state in `_ed_presenting_state`) instead of inline in the 600-line `_simulate_ed_visit`, each counted by a fired counter (`ed.workup.labs`, `ed.workup.imaging`, `ed.workup.treatment`); no output change (#4197)
- Moved the chemotherapy-cycle and radiation-therapy steps of the outpatient visit from `simulator/outpatient.py` to `simulator/outpatient_oncology.py`, with two fired counters; no behavior change (#4198)
- The cesarean intraoperative and vaginal intrapartum medication bundles of a delivery encounter are now reference data in `perinatal.yaml` (`cesarean.intraoperative_orders`, `vaginal.intrapartum_orders`, validated at load) instead of Python tuples in `simulate_delivery_encounter`, with identical output (#4199).
- Moved the clearance-based dose tiers of the VTE prophylaxis (`creatinine_series`, `dose_periods`) from `prophylaxis` into the `renal` module, which owns renal dose decisions, with no change in output (#4200)
- The snapshot cut of a hospital-acquired infection's events and cultures moved from the inpatient simulator into the hai module (`cut_at_snapshot`), a behavior-preserving refactoring that adds a forced-corpus `snapshot_date` key and a scenario proving the path (#4203)
- The admission phase of an inpatient stay (severity and archetype, physiological state, encounter, department, staff, ward and bed, LOS, admission orders and imaging, co-disease orders, home medications with the admission drug-safety gate, surgery, bedside procedures, differential) runs in `_admit` in `clinosim/simulator/inpatient.py` as five steps that return a frozen `_Admission`, instead of inline in the 648-line `_simulate_patient` (now 354 lines); every draw keeps its order and no output changes (#4204)
- The record assembly of an inpatient stay after the daily loop (delirium and the escalation procedures, the final diagnosis and the coded complications, ground truth, the discharge hour, the discharge prescription, the snapshot cut, the procedure and rehabilitation fits, microbiology, the in-hospital death, the record and the post-encounter stage) runs in `_assemble_record` in `clinosim/simulator/inpatient.py` as four steps that receive the `_Admission` and the daily loop's result, instead of inline in `_simulate_patient` (now 96 lines, and no function of the file is over 150 lines); every draw keeps its order and no output changes (#4205)
- The daily MAR generator moves verbatim from the simulator's medication pipeline to `clinosim.modules.order.mar.generate_mar`, with the same signature and draws; both inpatient loops and the orders started during a day chart through it; no behavior change (#4206).
- The MAR schedule and first-dose helpers (administration-hour slots, first dose off the schedule and its spacing, the recorded dose text, the first day of a scheduled order, the PRN trigger class) and their thresholds module move from the simulator's medication pipeline to `clinosim.modules.order.mar_schedule`; no behavior change (#4208).
- The vasopressor / inotrope dose-hold rule (its model, loader, infusion helpers and `vasoactive_hold.yaml`) moved from `simulator/medication_pipeline.py` into the `drug_safety` module, next to the other MAR hold checks, with no change to any output (#4209).
- The time of an ED order, an admission work-up order and a co-disease order is placed in its encounter window by one helper, `encounter.timing.place_in_window` with `EncounterWindow`, in place of `clamp_to_window` of the simulator, and the admission writes the ED bridge encounter id through `triage.engine.ed_bridge_encounter_id`, with no change to any output (#4202)

- The metabolic module now owns the subcutaneous basal-insulin order of a resolved diabetic ketoacidosis (`ketoacidosis_subcutaneous_orders`), and the dose resolver of a protocol drug entry (home regimen resumed, else start dose) is the public `resolve_entry_dose` of the order module, shared by the discharge prescription and the transition instead of a private discharge-prescription function; no behavior change (#4186)

- What a stay's complications decide for the discharge prescription (the drugs a complication started that continue, the antibiotic classes a C. difficile stop rules out, the home anticoagulants a bleed held) reaches `build_discharge_rx` as one `ComplicationDischargeEffects` value computed in `clinical_course`, to which each complication action handler may contribute in registry order, instead of four keywords wired by hand in the inpatient simulator; a forced-corpus scenario now proves the held-home-anticoagulant path, and no output changes (#4201)

- Moved the admission renal holds (with their drug list `renal_medication_rules.yaml`, unchanged) and the vital-sign dose holds from the simulator's medication pipeline into the `drug_safety` module, which owns every hold, with no change in output (#4207)
- The record invariants run on pull requests as an `invariants` job of `ci.yml`, not only in the nightly run (#4304)
- The remaining gate-input sites of the serial core files and the complication treatment handler, and the gate of the orders placed during the day (`_place_medication_orders`, with the private `_home_medication_names` deleted), build the active-medication list through `drug_safety.active_medications`, with no behavior change (#4181, #4333)
- Three code comments that described the removed three-day warfarin loading rule now name `observation.engine.medications_in_effect` as the owner of the in-effect rule; comments and one docstring only (#4305)
- Integration tests generate every cohort with an explicit window end (`DEFAULT_END`), so a test that generates a cohort twice no longer fails when its runs fall on either side of 00:00 UTC (#4327)
- Source comments and a section of the disease module README (English and Japanese) cite the source of the weight-based heparin regimen; no value changes (#4349)
- Specification rows can be added as one fragment file per row, with a consolidation script, so that pull requests that add rules no longer conflict on the same table lines (#4357)
- The forced-scenario corpus can follow a held home medication past the discharge (a new scenario kind runs the write-back, the post-discharge visit and the chronic follow-up visits); test tooling only (#4351)
- `_protocol_discharge_holds` reads the protocol's discharge holds from `discharge_hold_drug_keys` instead of computing them with its own loop, with no behavior change (#4287)
- The unreachable bleed stop branch of `antithrombotic_plan.steps_for_day` is replaced by an early return for a hemorrhage, with no behavior change (#4338)
- The weight-based dose of a minor's order is decided when the order is placed (`order.dose_placement.decide_dose_at_placement`) instead of the MAR generator and the day loop re-dosing every order, with no change in output (#4340)
- The simulator README's renal dependency line names the renal imports of `clinosim/simulator/` as they are now (#4342)
- `docs/development/issue-severity.md` (English and Japanese) defines four issue severity levels judged on the generated record and how they order the work (#4443)
- Record invariants are registered by module and `tests/invariants/baseline.json` stores only non-zero totals, so two pull requests that add rules no longer conflict on the shared rule module and baseline (#4401)
- The day loop names its archetype start, vasopressor start and escalation orders through `order.engine.regimen_order_name` and decides a repeat through `_repeats_running_order`, with no behavior change (#4386)
- The pending specification rows (102 fragments) are consolidated into their English and Japanese tables and sections, a split table row in the medication lifecycle spec is joined, the order spec's duplicated typed stop-event paragraph is removed, and the statement about readers of the stop fields names the MedicationRequest stop reason and the record invariant; documentation only (#4357)
- The configuration specification states the three-tier placement rule for constants (Python for formula coefficients, latent-state cut-points and RNG salts; YAML with a source for guideline and label values; one home for fallback defaults), the `planned:` convention for intended-but-unmodelled keys and the decision for inert keys, in English and Japanese; documentation only (#4480)
- A loose-field ratchet test counts Pydantic model fields typed with `Any`, `object` or a bare `dict` / `list` (baseline 91, rename-aware, fails only on increase, lowered by `python -m tests.unit.loose_fields --write`) (#4481)
- Disease and encounter protocols accept a top-level `planned:` block for authored data whose behavior is intended but not yet modelled, written at the path it will have once modelled: the typed models accept any content there while an unknown key elsewhere still fails the load, no generator reads it (the encounter loaders return the protocol without it, the disease dump leaves it out, and an AST guard keeps every read in `clinosim/datafiles.py`), and `planned_keys` / `planned_keys_report` list its dotted paths per file; no protocol carries the block yet, and the output is unchanged (#4482)
- The complication risk-factor names of the disease protocols are entries of a named-predicate registry (`clinical_course/predicates.py`) resolved in the order of the former condition chain; an unknown name now fails at load naming the file and `complications[i].risk_factors[j].condition`, and the always-False names are `planned` entries counted by `planned_risk_factor_report` (126 names, 160 entries); no output change (#4488)
- A hospital configuration (`config/hospital_*.yaml`, including a file given with `--hospital-config`) is now validated at load by a typed model that rejects an unknown or misspelled key at any level and names the file in the error; the shipped files and the generated output are unchanged (#4496)
- The vital-sign finding cut-offs (fever, unresolved fever, hypothermia, tachycardia, bradycardia, tachypnea, bradypnea, hypotension, low SpO2, SpO2 desaturation, hypoxemia, severe hypoxemia, notable pain) are defined once in `observation/reference_data/clinical_findings.yaml` and read by name through `observation.findings` by the progress note, the nursing shift note, the ROS, the outpatient SOAP and the vitals generator, a behavior-preserving refactoring that keeps each reader's value and convention (#4502)
- Added `age_bands.age_in_years(dob, at)` as the one entry point for completed years of age on a date, and switched the modules that wrote the birthday-adjusted subtraction out by hand to it, each keeping its own fallback; no output change (#4504)
- The strength of a dose text ("600mg", "4.5g", "875/125mg", "80-125 mL/h") is parsed in one place, `order/dose_text.py`, with each former caller's pattern kept unchanged as a named variant (`MG_ONLY`, `MG_ONLY_ANCHORED`, `MG_OR_G`, `COMBINATION`, `VOLUME`, `RATE_ML_H`, `MG_PER_KG`, `NARRATIVE_UNITS`); a refactoring with no output change (#4507)
- The frequency predicates (`is_as_needed_frequency`, `frequency_in_text`, `resolve_timing_repeat`) move from the FHIR adapter's `dosage.py` to `order/frequency.py`, so the simulator and the narrative no longer import the output layer to decide whether a drug is as-needed; no behavior change (#4508)
- The optional file-level `metadata.sources` list (id, kind, title, version, read_on, url) in data YAML is validated at load with the file named on error, and `anthropometric_reference.yaml` uses it; output unchanged (#4498)
- A configuration guard keeps a shrink-only list of the 159 locale YAML files that no model validates yet (`tests/unit/unvalidated_locale_yamls.txt`), so a new unvalidated locale file fails the guard (#4497)
- The disease protocols carry no unread top-level block: the `incidence` block, whose rates, seasonal curves and risk multipliers had drifted from the locale demographics that the population module actually reads, is deleted (its vaccine protection, arrival time-of-day patterns and the probabilistic cirrhosis prerequisite move to `planned:`), `presenting_symptoms`, `drug_interactions`, `expected_vital_distributions`, the expected lab distributions and the benchmark targets no code compares move under `planned:`, `expected_lab_distributions.admission` becomes the list of the lab names that are read, and `outcome_benchmarks` keeps only in-hospital mortality and 30-day readmission; the output is unchanged (#4483)
- The encounter condition protocols no longer carry unread fields: `incidence_modifier` is deleted, `sex_ratio_female`, `scenarios`, `followup_instructions`, `prescriptions` and `visit_duration_minutes` moved under `planned:`, and `admitted_with_inpatient_unit` is a typed block, so a misspelled key inside it fails at load; no generated output changes (#4487)
- The course words the notes use for how a finding, a lab or the breathing moved between two times (new, persisting, improving, worsening, resolved, stable, ...) are one vocabulary, `Transition` in `document/narrative/_state_change.py`, chosen by four named rules through `classify_transition` (the progress-note finding course, the lab flag trend, the key-lab meaningful change and the respiratory direction), each keeping its current thresholds; no output changes (#4503)
- Eleven inline `"jp" if is_jp(country) else "us"` slot choices (code status, eGFR, newborn, narrative pass, pregnancy, immunization, family history) call `country_slot`, and the health-checkup language choice calls `lang_for`; output is unchanged, and a country without a profile now raises instead of reading the US tables (#4506).
- The pediatric age cut-off (a child is below 18 years) is one value in `clinosim/config/pediatric_cutoff.yaml`, read through `age_bands.pediatric_upper_age_years()` / `pediatric_upper_age_months()` by the pediatric reference ranges, weight-based dosing, growth-chart sampling and emit, the VTE-prophylaxis gate, the baseline SpO2 draw, child visit reasons, childhood immunization and the adult-only OSA enricher, replacing the copies in three YAML tables and several Python constants and literals; the value and every output are unchanged (#4505)
- The order engine's dose-string parser (`parse_dose_string`) and the FHIR administration's MAR dose parser read the strength, route, loading and phased parts and course length of a dose text through `order/dose_text.py`, each with its former patterns kept as named variants (`ORDER_*`, `MAR_AMOUNT`, `ML_PER_KG_BOLUS`, `RouteVariant`), so the MAR parser is no longer a second copy; a behavior-preserving refactoring (#4509)
- The severity-modifier and archetype-modifier condition names of the disease protocols are entries of two named-predicate registries (`clinical_course/modifier_conditions.py`) resolved in the order of the former evaluators, with the always-False names as `planned` entries (severity 32 names / 37 entries, archetype 28 names / 29 entries in the shipped YAMLs); an unknown name now fails at load naming the file and `severity.modifiers[i].condition` or `archetype_modifiers[i].condition`, a comparison on a variable no archetype step knows is rejected at load (no shipped YAML has one), and `disease.severity` now imports the vocabulary instead of `clinical_course` importing `disease.severity`; no output change (#4489)
- The disease protocols carry no unread order-protocol rule: the trigger orders, the free-text discharge criteria, the daily-monitoring items other than labs (vitals frequency, daily imaging, assessments, fluid balance and others), the admission procedures, consults and pulmonary function tests, and the `triggers` of the course archetypes, none of which any code evaluated, move under `planned:` at their original paths, and the six empty daily-imaging lists are deleted; the output is unchanged (#4484)
- The course-archetype day-step keys that no code reads (consults, procedures, actions, notes, fluids, transfusions, adjustments and evaluations; 160 entries in 32 disease protocols) are moved under `planned.course_archetypes.<name>.<section>.day_N`; a day left with no read key stays as `day_N: {}`, so the length-of-stay floor, the treatment-response start and the day jitter are unchanged and the output is identical (#4485)
- The condition vocabularies have a normative specification, `docs/design-guides/condition-vocabulary-spec.md` (English and Japanese): one named-predicate registry, names rather than a mini-language, the comparison form and which vocabularies accept it, `planned` names, unknown names failing at load, and how to add a predicate; the device placement tokens and the review-of-systems `contradicted_by` rule names are now registry entries (`clinical_course/predicates.py::NAMED_CONDITIONS`) read by the two load checks, `high_respiratory_demand` may be named in `devices.yaml`, and a risk-factor name that only starts like `age_over_<N>`, `age_under_<N>` or `immobility_days > <n>` (always False before) is rejected at load (no shipped YAML has one); no output change (#4490)
- The `detection` of the disease complications (the test that reveals a complication; no code reads it) is moved under `planned.complications.<name>.detection` (194 entries in 34 disease protocols) and the one that repeats the block's `monitoring_labs` (sepsis DIC panel) is deleted; `ComplicationEntry` no longer accepts `detection`, so a re-added one fails at load naming the file. Output is identical (#4486)
- The `cascade`, `onset_days_after_parent` and `note` keys of the disease complications (no code reads them: a child complication follows its own `parent_complication` and `onset_day_range`) are moved under `planned.complications.<name>` (39 entries in 16 disease protocols, the seven cascade names with no block in their protocol kept as written); `ComplicationEntry` no longer accepts them, so a re-added one fails at load naming the file. Output is identical (#4155)
- The coding, length-of-stay, outcome-benchmark, procedure, external-cause, secondary-diagnosis and medication-hold blocks of a disease protocol are checked at load by typed models with `extra="forbid"` at every depth, so a misspelled key fails naming the file and the key path instead of being dropped; the protocol keeps the blocks as written, and the output is unchanged (#4491)
- The severity block of a disease protocol is checked at load by a typed model, so a misspelled modifier key such as `severe_multipler`, which was accepted and ignored, fails naming the file and the key path; the output is unchanged (#4492)
- The course archetypes and archetype modifiers of a disease protocol are checked by typed models at every level (archetype, order and treatment day steps, start entries, modifiers), which also take over the start-key, complication-treatment and stop-action checks, so an unknown key or a malformed day key fails naming the file and the key path; the output is unchanged (#4493)
- The order-protocol, diagnostic, likelihood-ratio and expected-lab blocks of a disease protocol are checked at load by typed models, replacing their key allowlists in the test suite, so a misspelled key fails at load naming the file and the key path; the output is unchanged (#4494)
- The drugs block of a disease protocol is checked at load by typed models of a drug block and a drug entry, so an unknown key in a block or an entry fails naming the file and the key path, and the alternative-drug lookup reads the country's block through the shared country-slot helper; the output is unchanged (#4495)
- The encounter priority, the critical vital-sign frequency of the first days, continuous SpO2 monitoring and the perfusion-based consciousness rule of a disease are traits in its protocol YAML (`traits:`, checked at load so an unknown trait fails naming the file and the key) instead of disease-id sets in Python, so a new disease that should be monitored like sepsis or pneumonia needs no core code edit; the output is unchanged (#4499)
- The COPD oxygen target (88 % trigger, no high-flow mask, 94 % cap) and the diabetic ketoacidosis day-0 labs are the disease traits `oxygen_target: hypercapnic_risk` and `admission_labs_from_pre_update_state` instead of branches on the disease id; the output is unchanged (#4500)
- The hip-fracture operation and implant choice (`procedure.alternatives` of `hip_fracture.yaml`, same draws in the same order), the stroke sequela codes (the protocols' `sequela_code`), the withdrawal line of the progress note (`progress_symptoms.yaml`) and the acute-MI reading of cardiac reports (`cardiac_reports.yaml`) are data instead of disease-id branches, and a guard test keeps core code free of comparisons of a disease id with a string; the output is unchanged (#4501)
- The forced-scenario corpus fires every path it expects again (nine scenarios re-targeted after the physiology changes shortened stays and recoveries), the expectation check now also runs in the `invariants` job of every pull request, and a scenario can mark a path silenced by an open bug with `expect.xfail` (#4588)
- Contributor recipes for a drug, a lab, an interaction rule, a complication, a document type, a country and a disease under `docs/recipes/` (English and Japanese), and a completeness gate that fails when a required per-disease or per-complication table has no entry for a disease or complication; the tables, their exemptions and the first failing test per skipped file are derived from real examples (documentation and tests only; no generated record changes) (#4597, #4598, #4599)
- Test infrastructure and an opt-in per-patient decision log, with no CIF or FHIR change: `stay_factory` and `record_factory` build a forced stay or a minimal record and fail naming the fired-counter path that did not fire, the test-only `ForcedScenario.force_death_day` and `force_alive_through_day` force a death on a hospital day or keep a stay in hospital through one, ten seed-pinned tests reach their path by construction instead of by seed, and `clinosim simulate --decision-log` writes `decisions.log` (why a drug-safety, complication-hold, discharge-criterion or discharge-hold rule fired or not, per patient and encounter), which is read by no simulation code and excluded from every hashed output (#4591, #4592, #4594)
- Move the 583 flat `tests/unit/test_*.py` files into the per-module directories that mirror `clinosim/` (one commit per directory, no test body changed; `.test_durations` keys, ruff ignores, comments and docs follow the new paths); `tests/unit/` now has no flat test file (#4593).
- The JP-CLINS gate workflow now also runs the unit tests that read the JP-CLINS package against the pinned package (they were skipped in the unit job), the five that had drifted are updated to the pinned build (195 eCS slices, ValueSet `|1.1.1`, the LocalCode co-slice on a checkup lab Observation), and a JP lab Observation's `code.text` keeps the whitespace of a Japanese name instead of taking the whitespace-stripped LocalCode display (no record changes on the default JP cohort) (#4617)
- Add the record invariant `encounter.discharge_after_snapshot`, which flags an encounter discharged (CIF `discharge_datetime`, FHIR `Encounter.period.end`) after the end of the snapshot day, with the end-of-day bound shared with `result.after_snapshot`; it is 0 on the CI inputs (#4418).
- The determinism spec (`docs/design-guides/determinism-and-rng-spec.md`, English and Japanese), AGENTS.md, the reproducibility guide and the architecture notes define determinism as "same options, same data"; AD-74 supersedes the per-order isolation of AD-59 (#4724).
- Tests that depended on what one seed happened to draw now reach their path by construction (forced scenarios, a forced delivery mode, forced rates or verdicts); the prevalence integration test measures a 4,000-person cohort (#4724).
- The nightly JP and US FHIR validation runs use HL7 validator 7.0.9, and the JP run drops the LOINC fragment of the cached JP terminology package so tx.fhir.org checks LOINC codes against its full LOINC; both had failed since tx.fhir.org began refusing LOINC sent as a tx-resource (#4735).
- A guide for clinicians, `docs/clinical/` (en / ja), shows physicians and nurses where the clinical content of their area lives and how to change it: an overview with the three ways to contribute, a per-specialty map of the disease, condition and longitudinal files and their satellite tables (and the specialties with no inpatient disease yet), a nursing page, a cross-cutting page (labs, medications, imaging, critical care, infection control, documents, codes, country differences), and a page on editing, citing sources, checking a change without code and requesting changes to rules held in code. A guard test keeps every path valid and every disease and condition placed in the map (Issues #4740, #4744).
- The contributor rules and workflow docs match CI and the code: the master ruleset (no direct push, no hotfix exception), the `Record invariants` gate and vulture in the local checks, test selection by path, a ratchets-and-gates table, the `CIF_SCHEMA_VERSION` rule, CI sharding by file and the AD-74 determinism wording (Issue #4741).
- The binding area specs name canonical code that exists (medication, encounter lifecycle, configuration, country profile, code-display sync, narrative, scenario flags), the early-release rule defines its first release day, and a guard test checks with the AST that every `path.py::Symbol` reference in the specs resolves (Issue #4745).
- The module import table and the `MODULES.md` dependency tree are regenerated between generated-block markers and guarded against the import graph; the CLI reference documents `simulate --decision-log`, the `audit` subcommands and the `eval` and `benchmark` options; stale counts and descriptions in the architecture and module docs are corrected (Issue #4743).
- Dict-or-attribute field reads and ISO timestamp parsing go through `get_attr_or_key` (now any `Mapping`) and `parse_iso_datetime` / the new `parse_iso_date`, replacing about 55 local copies and 14 local parsers, with a ratchet test against new copies; the shared-helper catalog lists the widely used helpers it was missing and the determinism spec is corrected. Output is byte-identical (Issue #4742).
- A governance policy (`GOVERNANCE.md`: decision making, clinical review with cited sources, clinical reviewers wanted, maintainer unavailability), updated supported versions and an email fallback in `SECURITY.md`, and a notice to data users of which third-party terminologies the data contains and that their licenses are the user's responsibility (#4798).
- A contribution path for clinical experts who do not use Git (issue form or web editor with DCO sign-off), a "when your change fails a check" page, rules for per-country sources, modelling choices and Japanese wording, and known caveats; the roadmap links only existing labels, and the contributor guides say GitHub adds the sign-off line to web-editor commits (#4799, #4821).
- The release checklist includes the checks run for v0.8.0 (translated configuration strings, determinism, re-checking fixed issues, the severity gate) and a section on readiness for outside users (#4803).
- Internal working artifacts (AI session prompts, executed agent plans, local paths) are removed from the tracked tree, archival maintainer notes are marked as such, and a guard rejects private paths (#4800).
- A dataset datasheet, a guide for data users (ground truth vs observed fields, label leakage, splits, determinism, time, ids, a loading recipe, narrative provenance) and a validation-and-limitations page, in English and Japanese; the four dataset cards are corrected (file lists, narrative type, the JP legacy-JLAC10 note, a neutral terminology notice) and the CIF schema version and record fields are documented (#4805).
- A "Terminologies: obtaining and updating" page (en / ja) gives one fetch command per country; the JP dataset cards, datasheet and data-use guide no longer describe the JP presets as legacy 5-digit JLAC10, and the datasheet lists the terminology editions used (#4816). The JP Core coverage is stated without a count that goes stale (#4754).
- One comment policy for YAML data files and Python code: a seven-label plain-language YAML header, docstring rules, a shared glossary, reference-data READMEs, `scripts/check_comments.py` with shrink-only guards and a release-checklist item (#4838). Every YAML data file (disease, clinical-course, diagnosis, encounter, module, simulator, config, eval, dataset, locale and Provenance files) now explains itself in plain language with per-directory READMEs (en / ja) and 77 new glossary terms, every remaining module and 32 test modules have plain-language docstrings with decision ids and session labels explained or removed, CLI help text and the CLI reference describe commands in plain words, and both allow-lists are empty; no data change (#4844, #4845, #4846, #4847, #4850, #4852).
- The dataset cards and the datasheet are updated to the release-candidate figures and re-stamped at the v0.8.0 release-check commit (#4910, #4918).
- Documentation review for the first public release: internal archival material and GPU benchmark outputs are removed from the tree, and the root documents, dataset cards, GitHub templates, module READMEs and SPECs, design guides, specifications, reference pages, user-facing pages and navigation are checked against the code, with several SPECs rewritten to what the code implements and missing Japanese pages added; the README says that clinosim is developed by an InterSystems employee; the dataset figures are re-counted at the current commit; documentation only, no change to generated data (#5005, #5006, #5007, #5008, #5009, #5010, #5011, #5012, #5013, #5022, #5023, #5024, #5025, #5026, #5027, #5028, #5029, #5033, #5034, #5036, #5037, #4974).
- CI restores the previous terminology cache when the manifest changes and copies packages from a private CI mirror when the cache misses, so a changed pin or an upstream outage no longer fails every JP job (#4943, #4945). The `scripts/` directory is linted in CI and dropped one-off experiment scripts are removed (#5041). The calibration script `scripts/verify_medical_stats.py` takes its window from the cohort, normalizes by person-years, counts JP dotless codes, prints life-table, NAMCS, pneumonia, trauma and Patient Survey expectations at the cohort's own ages and judges JP ambulatory visits against the one-day rate (#5047, #5052, #5053, #5056, #5060). Encounter code the simulator never calls is removed (#5042).
- Dev tools updated to ruff 0.17.7 and mypy 2.5.0 (the CI ruff pin follows), with three loop variables in the FHIR builder renamed so they no longer shadow the imported `entry()` helper; no change to the package behavior or to generated data (#5077).

## [0.7.5] - 2026-11-28

### Highlights

About 70 commits since v0.7.4, from a per-patient review of the v0.7.4 sample cohorts (5 patients per country, stratified), a whole-cohort and per-patient review of the release candidate, and their follow-ups.

- **In-hospital complications are treated and coded.** A complication now gets the treatment it declares (therapeutic anticoagulation for venous thromboembolism, an anticoagulant hold and a proton pump inhibitor for a gastrointestinal bleed, a C. difficile regimen chosen by country, severity and recurrence risk), and every disease-like complication becomes a dated Condition with the code of the disease its protocol describes; a complication whose diagnosis the stay already carries is named with that code.
- **Orders, labs and doses.** Weight-based heparin boluses and infusions, labs drawn once per analyte and inside the visit, steadier serial CRP, renally adjusted first-day doses, edoxaban dosed by the Japanese package insert, and cancer surveillance procedures done for their cancer.
- **ED phase and outpatient notes.** The ED phase of a via-ED stay is attended and ordered by an ED physician; outpatient notes state what each problem is treated with, the warfarin INR, and no longer list rescue inhalers as dropped.

- **Length of stay.** The disease course is calibrated once per disease to the time to clinical stability, the same in both countries, so US stays follow their target length of stay; a stable Japanese patient stays until the sampled Japanese target, as Japanese practice does.
- **Release-candidate review.** Long-interval home medications (denosumab every 6 months) are no longer given daily in hospital, no NSAID is prescribed beside an anticoagulant at discharge, heart-failure maintenance drugs are supplied for 28 days, the sepsis stress-ulcer prophylaxis is ordered, a delivery stay is discharged with its obstetric code, orders, results and rehabilitation stay inside their encounter, a venous thromboembolism is anticoagulated with the NSAID stopped, US intravenous vancomycin follows the label's creatinine-clearance table, and lactate returns to normal once the acute perfusion deficit resolves.

### CIF drift (why this release is numbered as a PATCH)

Most of the fixes below change structured CIF for the same `(seed, hospital_config, country, start, end, population)` and are marked "CIF drift, a MINOR-class change". Under the versioning policy above this release would be a MINOR bump; it is numbered 0.7.5 by maintainer decision, as a corrective release of the v0.7.4 cohort review. CIF ↔ narrative-CIF consistency is broken all the same: narrative CIF generated with v0.7.4 must be regenerated (`narrate`) against structured CIF from v0.7.5.

### Fixed

- A deep vein thrombosis or pulmonary embolism complication now gets therapeutic anticoagulation from its onset (the first agent of the DVT protocol the creatinine clearance and the drug-safety gate allow, heparin for five days then edoxaban in Japan; the planned VTE prophylaxis ends at that order and the discharge prescription continues the anticoagulant), a gastrointestinal bleed stops the running anticoagulant and orders the IV proton pump inhibitor, and a "15mg PO BID x21 days, then 20mg PO daily" regimen is given at its first-phase frequency; CIF drift, a MINOR-class change (#3864)
- Clostridioides difficile colitis acquired in hospital now gets its own treatment: oral vancomycin 125 mg four times daily for 10 days (authored in the complication reference data from the IDSA/SHEA and Japanese guidelines) is ordered at onset, the inciting antibiotics are stopped (nitroimidazoles spared), the discharge prescription carries no other systemic antibiotic and continues the rest of the course, and the stop and hold actions now share one validated `stop_actions` schema; CIF drift, a MINOR-class change (#3864)
- Complication regimens follow their sources: Clostridioides difficile colitis gets metronidazole 500 mg three times daily for 10 days in Japan for a non-severe episode (WBC under 15,000/uL and creatinine at most 1.5 mg/dL) and oral vancomycin 125 mg four times daily when severe (US unchanged), the IV proton pump inhibitor of a gastrointestinal bleed steps down to the protocol's oral PPI until 2 weeks after the onset and continues at discharge, a home anticoagulant a bleed held gets an explicit discharge decision (resumed, stated in the prescription item and the discharge summary, or stopped and logged), and the Japanese edoxaban dose follows the PMDA insert (30 mg at 60 kg or less or with verapamil, erythromycin or ciclosporin; the discharge entry gains the renal limits, and the discharge entries of the pulmonary embolism, atrial fibrillation and stroke protocols follow the same dose); CIF drift, a MINOR-class change (#3896)
- A Japanese first Clostridioides difficile episode with recurrence risk (age 65 or more at admission, or an immunosuppressed chronic condition) gets fidaxomicin 200 mg twice daily for 10 days whatever its severity, and fidaxomicin joins the drug catalog (RxNorm 1111103, YJ 6119001F1025); the US keeps oral vancomycin; CIF drift, a MINOR-class change (#3896)
- A Japanese first Clostridioides difficile episode counts a systemic immunosuppressive drug (a corticosteroid, azathioprine, a calcineurin inhibitor or cytotoxic chemotherapy among the home medications at admission or the orders running at the onset) as immunocompromise, so the patient under 65 gets fidaxomicin instead of metronidazole or vancomycin; the US regimen is unchanged (CIF drift, a MINOR-class change) (#3908)
- A weight-based "bolus, then infusion" heparin regimen (acute myocardial infarction: "60U/kg bolus (max 4000U), then 12U/kg/h IV (max 1000U/h)") is now ordered as a one-time per-kg bolus plus a continuous infusion at the stated rate, with the written maximums capping the dose and rate given, instead of one fixed "60U IV DAILY" order carrying the 18 U/kg/h default rate; the dose parser keeps U/kg, IU/kg and units/kg, and an infusion rate stated by the order wins over the infusion default; CIF drift, a MINOR-class change (#3865)
- Chronic-medication monitoring labs of an outpatient or ED visit are now ordered and resulted inside the visit (the single scoped draw is mapped onto a fraction of the visit, the result falls between the order and the visit end, constants in `medication_monitoring.yaml`) instead of 10-30 minutes after the start and 2 hours later, which put 322 of 669 outpatient orders after the Encounter end; admissions keep the 10-30 minute offset; CIF drift, a MINOR-class change (#3867)
- An inpatient morning draw no longer carries two independent results of one analyte: a once-daily chronic monitoring or complication monitoring lab is not placed when the draw already holds the analyte (a panel counts as its components), and a stand-alone protocol or admission lab already inside a panel of the same placement is dropped without changing any random draw, CIF drift, a MINOR-class change (#3869)
- Serial inpatient CRP no longer swings several-fold between consecutive draws of a constant inflammation state: inpatient draws take the biological CV from the new `serial_biological_cv` table of `lab_constants.yaml` (CRP 0.11 instead of the 0.423 within-subject CV of unselected subjects), with the same random stream and no change to other analytes, CIF drift, a MINOR-class change (#3870)
- The administrations of the day a meropenem or piperacillin/tazobactam order is renally adjusted now carry the adjusted regimen in their name, so the first progress and nursing notes and the MedicationAdministration text state "1g 静注 12時間毎" like the order and the later days instead of the catalog "8時間毎"; CIF drift, a MINOR-class change (#3871)
- A cancer's surveillance procedure (colonoscopy, mammography, upper endoscopy, liver ultrasound, chest CT) is now done for that cancer: `ProcedureRecord.indication_code` carries the condition, the Procedure's `reasonCode` / `reasonReference` are the cancer instead of the unrelated visit's diagnosis, it is done on the oncology follow-up visit the calendar adds after a chronic visit (an unrelated chronic visit leaves it to that visit while it is still to come in the period), and a screening visit's note no longer lists it as a screening test; CIF drift, a MINOR-class change (#3868)
- A patient with a diabetic complication code (E11.2, E11.3, E11.4, ...) is no longer listed with E11.9 ("without complications") as well: the Condition list, `Encounter.diagnosis`, the principal diagnosis of the follow-up visits and the narrative problem lists drop it through one resolver in `condition_mutex`, while the CIF keeps E11.9 as the driver of the diabetes follow-up and base regimen; an E11.9 entry of a record written before the complication was first recorded is emitted inactive; CIF drift, a MINOR-class change (#3873)
- Fifteen more in-hospital complications that name a disease (hypoglycemia, C. difficile colitis, hypo- and hyperkalemia, steroid hyperglycemia, atrial fibrillation with rapid ventricular response, renal abscess, seizure, bacteremia, cardiac arrhythmia, pressure ulcer, atelectasis, venous thromboembolism, constipation and recurrent aspiration) now become dated Conditions of the stay with their ICD-10-CM and WHO ICD-10 codes (new codes registered with the CMS description and the MHLW Japanese name), the discharge diagnoses name them with their code, and every complication a disease protocol can fire is now classified as coded, a non-diagnosis event or a named pending token by a guard test; CIF drift, a MINOR-class change (#3872)
- The remaining 69 disease-like in-hospital complications (hemorrhagic transformation, hepatic encephalopathy, post-stroke depression, metabolic acidosis, central-line bloodstream infection, surgical site infection and the rest) now become dated Conditions of the stay with an ICD-10-CM code (JP: the WHO ICD-10 code of the MHLW table), the discharge diagnoses name them with the code, and no complication token is left pending; CIF drift, a MINOR-class change (#3872)
- A coded in-hospital complication whose diagnosis category the stay already carries (a chronic condition or an earlier complication) is named in the discharge summary's secondary diagnoses with the carrying code, for example "constipation ileus (K59.0)" beside a chronic constipation, and the carrying diagnosis is recorded on the new `clinical_diagnosis.carried_complications` (additive CIF drift, a MINOR-class change); `Encounter.diagnosis` lists the carrying Condition, and no second Condition is created (#3905)
- Four complications are now coded by the disease their protocol describes: a diabetic ketoacidosis stay's hypoglycemia is the diabetes-with-hypoglycemia combination code of its diabetes type (E10.649 or E11.649, JP E10.6 or E11.6) added beside the principal diagnosis instead of unspecified hypoglycemia, a septic cardiomyopathy is I42.89 instead of Takotsubo syndrome, an electrical injury's burn wound infection is L08.9 instead of a surgical-site infection and its traumatic rhabdomyolysis is T79.6XXA instead of non-traumatic rhabdomyolysis, and the septic cardiomyopathy label no longer reads Takotsubo; the complication code table gains a validated per-protocol override; CIF drift, a MINOR-class change (#3907)
- The ED phase of a stay admitted through the ED is now attended by an emergency physician: the bridge ED Encounter and the Emergency Medicine Note name a stable pick of the ED pool for the stay (a new `Encounter.ed_physician_id`) instead of the admitting internist or cardiologist, who keeps the inpatient Encounter; CIF drift, a MINOR-class change (#3874)
- Orders re-routed to the ED bridge Encounter of a stay admitted through the ED (MedicationRequest, ServiceRequest) are now requested by the stay's ED physician instead of the inpatient attending, with the MedicationRequest recorder and the ServiceRequest performer that repeated the requester following it; orders after the admission keep the admitting physician (#3888)
- ED-window medication administrations, imaging studies and imaging-report Compositions of a stay admitted through the ED are now attached to the ED Encounter: the MedicationAdministration Encounter link is read from `context`, ImagingStudy is routed by `started`, and the imaging report by the start of the study it describes (#3866)
- Outpatient Encounters typed as a check-up are now named by the visit in `type.text` (慢性疾患フォローアップ外来, 化学療法外来, 退院後外来, and the English equivalents) instead of every follow-up taking the SNOMED check-up display 定期健診外来受診; the coding and its display are unchanged and 定期健診 stays the text of a well-child visit (#3875)
- An outpatient assessment item no longer says "問題リスト登録済み" / "on the problem list": a chronic problem the visit does not address has no item (the problem-list section lists it), and one that a visit medication of its `chronic_medications.yaml` entry treats states the drug ("骨粗鬆症: アルファカルシドールを継続。" / "<problem>: <drug> continued."), as-needed drugs excluded (#3876)
- The atrial-fibrillation assessment of an outpatient note for a patient on warfarin now states the latest INR known at the note with its measurement date, the 2.0-3.0 target and the control status (the INR of earlier visits is carried forward like HbA1c, LDL, eGFR and Hb, since the visit's own INR is resulted after the note) instead of only "Warfarin continue" (#3877)
- The Plan of an outpatient note no longer lists an as-needed home medication (a rescue inhaler such as albuterol) as "not on today's prescription": the outpatient prescription and the note share one as-needed predicate (`is_as_needed_frequency`), and a scheduled drug missing from the prescription keeps the line (#3878)
- An ED discharge instruction that states a treatment (epistaxis packing or cauterization, and the same statements in eight other protocols) is printed only when the visit ordered that treatment, through an optional `when_ordered` list validated against the protocol's treatments (#3879)
- The disease course is calibrated once per disease and severity to the time to clinical stability (the US target length of stay), the same in every country, so US inpatient stays follow `target_los.us` instead of running past it (pneumonia median 11 days against a target of 5, acute MI 10 against 4, heart failure 7 against 5, held by the fever, perfusion and vasoactive-wean gates); Japanese stays stay on `target_los.japan` because a clinically stable Japanese patient is kept until the sampled target length (`hold_stable_patient_to_sampled_target`), CIF drift in both countries, a MINOR-class change (#3931)
- A home medication given at a long interval (denosumab every 6 months) is no longer ordered daily in a stay: the frequency tokens gain the 3-month, 6-month and yearly cadences, an hour-range cadence (`q8-12h`) is given at its longer interval, a stated cadence the order engine cannot resolve raises instead of becoming DAILY, and a home medication due less often than 30 days stays on the home-medication list and the discharge prescription instead of being ordered in the stay; CIF drift, a MINOR-class change (#3912)
- Heart-failure maintenance drugs (enalapril, lisinopril, carvedilol) and the JP alfacalcidol of the vertebral compression fracture protocol are written at discharge with the 28-day chronic supply instead of the 7-day default, so they are carried into the medication list of later visits and the home ARB that the ACE inhibitor replaced is no longer derived again, CIF drift, a MINOR-class change (#3924)
- The discharge prescription reconciles the contraindicated anticoagulant-plus-NSAID pair (the anticoagulant is kept whichever came first, the NSAID is dropped and logged as held), and the JP hip fracture protocol no longer declares celecoxib beside enoxaparin, CIF drift, a MINOR-class change (#3923)
- The sepsis stress-ulcer prophylaxis is now a medication order and is given: famotidine injection 20 mg IV every 12 hours for 7 days (the label dose; the 7-day course is the Japanese label's period for non-surgical invasive stress), reduced from the label creatinine-clearance bands; before this it was only a therapy order named in the admission note, so no sepsis stay received it; the Japanese appendicitis preoperative prophylaxis line now names the cefmetazole its first-line block orders, a guard test checks every protocol's supportive lines that name a drug, and a once-daily renal regimen no longer keeps a written "q12h" in the order name; CIF drift, a MINOR-class change (#3917)
- A COPD exacerbation stay now carries one systemic corticosteroid order (the first-line drug of the country, prednisone in the US and prednisolone in Japan) instead of two of different dose, and the supportive-order path no longer orders a medication whose ingredient is already ordered, which also removes the same duplicate acetaminophen, fentanyl, hydromorphone, insulin, potassium chloride, intravenous fluid and omeprazole orders from other protocols (#3915)
- An emergency visit's take-home prescription is now drug-safety gated against the drugs given in the department as well as the home medicines, so a second NSAID is not sent home after ED ketorolac or diclofenac, while ibuprofen after ED ibuprofen is still one course (#3925)
- Every drug-naming treatment entry of the encounter protocols now carries a label-stated dose (tetanus toxoid and influenza vaccine 0.5 mL, topical, nasal and eye products, dialysis heparin and epoetin, an intra-articular triamcinolone dose; saline 500 mL as in the sibling protocols; JP diclofenac gel as the insert states, JP burn analgesia acetaminophen alone), so no ED or clinic order reads only a route and a frequency, guarded by a test over every protocol; the upper endoscopy sedation entries are wired like the colonoscopy ones, CIF drift, a MINOR-class change (#3928)
- The syncope ED protocol now orders its ECG (it was filed under labs, where the lab loop silently skipped it, so no syncope visit had one), and a test fails when any protocol lists a non-lab entry under `workup.labs` (#3916)
- Rehabilitation visits are now fitted into the inpatient stay: a visit that would fall after discharge (a stay that ended before its planned length, or a surgery after the admission day) is dropped instead of being dated after the Encounter ended (CIF drift, a MINOR-class change) (#3921)
- Outpatient routine lab orders and the imaging order of a screening visit are now placed at the smaller of the 10-minute offset and a fraction of the visit length (`outpatient_order_timing.yaml`), so a short visit no longer ends before its own order (CIF drift, a MINOR-class change) (#3918)
- A progress note now states a drug switch only on and after the hospital day it happens, and the switch of a drug stopped by a class switch is dated by the day the drug last ran (piperacillin/tazobactam replaced by meropenem on day 4 is no longer reported as stopped on day 9 in the notes of days 1 to 8); CIF drift, a MINOR-class change (#3914)
- The LLM prompt of every document type now carries only the drug-switch events dated at or before the document's own hospital day (an admission or ED document sees none of a later day), and the discharge and death summaries keep the whole stay (#3943)
- The discharge diagnosis of a delivery stay is now the principal obstetric code (O80 / O82, or the delivery's first complication) with Z37.0 as a secondary diagnosis, so the Encounter marks the obstetric code as the discharge diagnosis, Z37.0 as a comorbidity-role entry, and the discharge summary lists the obstetric code first; CIF drift, a MINOR-class change (#3913)
- A culture result after an ED culture of the same stay stays on the inpatient Encounter: the microbiology and nursing observation builders shared one Encounter reference dict that the ED routing rewrote in place, so every culture after the first ED culture followed it to the ED Encounter (#3919)
- The allergy-interaction caution note on a medication order and its author are written in Japanese in a JP cohort; the drug-safety gate received the disease-YAML slot `japan` as a language key and fell back to English (#3929)
- A MedicationAdministration dosage text states the dose once: the dose backfilled from the order is compared with the existing text by number and unit, so `2.0ug/kg/min` and `2ug/kg/min` are no longer both printed (#3927)
- A leading UCUM annotation in prose is printed as its word (`{events}/h` becomes `events/h`), so polysomnography report conclusions and narrative no longer show braces (#3926)
- An unnamed newborn (inside the naming window) no longer emits an empty `given` in Patient.name, and a staff name with no given part no longer emits an empty `given` array in Practitioner.name; an unnamed US newborn's name text is "Baby <family>" (#3920)
- `clinosim eval` checks a Patient name by the profile rules: US Core us-core-6 (family and/or given, or the Data Absent Reason extension) and JP Core (family and/or given), so an unnamed newborn with the family name only passes; the checks are renamed `us_core_patient_name_present` and `jp_core_patient_name_present` (#3954)
- A deep vein thrombosis or pulmonary embolism now gets its therapeutic anticoagulant when the patient is on an NSAID: the NSAID is stopped (a stop marker with the reason, its later doses cut, a plan line saying it was stopped because the anticoagulation started, off the discharge prescription) instead of the anticoagulant being skipped with acetaminophen recorded as its replacement; a stop marker no longer counts as an active drug in the drug-safety pair rules; an active hemorrhagic transformation withholds the anticoagulant and the note says so; the prophylactic dose keeps its skip; CIF drift, a MINOR-class change (#3960)
- US intravenous vancomycin is now dosed for the Cockcroft-Gault creatinine clearance from the FDA label's dosage table (a daily dose in mg for 100 to 10 mL/min, given once every 24 hours) instead of keeping 15 mg/kg every 8 to 12 hours at any clearance; the first administration stays 15 mg/kg and the table dose follows from the next day, oral vancomycin and JP are unchanged; CIF drift, a MINOR-class change (#3961)
- Lactate now follows the acute perfusion deficit instead of the chronic one: it is derived from the drop of `perfusion_status` below the patient's chronic baseline (the new `PhysiologicalState.perfusion_baseline`), the `perfusion_status` deltas authored by disease onsets, course trajectories and complications are kept as an acute deficit (`perfusion_acute_offset`) that the coupling rule adds instead of overwriting and that resolves with the recovery deltas and the fall of the inflammation, and the daily loop's shock check compares the drop below the baseline, so a stable patient with a reduced cardiac function has a normal lactate, a septic admission has a high one and a recovered patient returns to the baseline; CIF drift, a MINOR-class change (#3962)
- A WBC or CRP result lifted after a hospital-acquired infection onset is now clamped to the generator's physiologic limits like every other derived lab value, so a CRP that was already high is no longer emitted above 500 mg/L (one CRP of 547.9 mg/L after a CLABSI in a US population-1000 cohort, which the clinical eval axis counted as implausible); CIF drift, a MINOR-class change (#3969)

## [0.7.4] - 2026-11-26

### Highlights

About 130 commits since v0.7.3, from a review of the v0.7.3 sample cohorts (a whole-cohort aggregate review and a per-patient review per country) and the slow end-to-end tests. The entries below were written as the changes landed; this summary lists the main areas.

- **Clinical course.** Treated infections now settle: a finding's likelihood ratio counts once per stay, so a treated bacterial pneumonia keeps its diagnosis, and a recovering patient's temperature settles before CRP; a still-febrile patient is not sent home at the extension cap. Oxygen is titrated in steps both ways, complications that require intubation or non-invasive ventilation act on the stay, acute kidney injury is dated at the first diagnostic creatinine, renally cleared antibiotics and home NSAIDs follow the kidneys, and drug courses stop at their stated length.
- **Delivery, newborn and immunization records.** Delivery stays carry obstetric content, complication data and blood loss; postpartum visits record an EPDS screen; newborns carry their sampled anthropometrics, bilirubin trajectory and P-chapter conditions; vaccines are kept off febrile visits, flu doses follow the two-dose rule for young children, and ED tetanus doses are Immunizations.
- **FHIR output.** Questionnaire scores are not laboratory results, HAI Conditions are encounter diagnoses, in-progress encounters carry no discharge disposition, timestamps are whole seconds, and ED-phase resources belong to the ED encounter.
- **Code catalogs.** Every export writes the catalog of the codes it uses, and `clinosim catalog-codes` lists every code a release can emit; the release attaches both country catalogs.
- **Pre-release review.** A review of 1-year cohorts of 1000 per country before the release led to: DIC showing in the coagulation labs, intermittent hemodialysis for acute kidney injury whose hyperkalemia or acidosis persists and no discharge home with it unresolved, fever settling in long deteriorating courses, the allergy gate and weight-based doses for children's prescriptions, sepsis coded by the isolated organism, a CPAP device and a sleep-study result for sleep apnea, and problem-list Conditions recorded no earlier than their onset.

### CIF drift (why this release is numbered as a PATCH)

Many of the fixes below change structured CIF for the same `(seed, hospital_config, country, start, end, population)` and are marked "CIF drift, a MINOR-class change". Under the versioning policy above this release would be a MINOR bump; it is numbered 0.7.4 by maintainer decision, as a corrective release of the v0.7.3 cohort review. CIF ↔ narrative-CIF consistency is broken all the same: narrative CIF generated with v0.7.3 must be regenerated (`narrate`) against structured CIF from v0.7.4.

### Added

- `cif/metadata.json` field `total_patients_generated`, which counted CIF record files and not patients, is removed and replaced by `total_patients` (distinct patients) and `total_records` (record files); the same applies to the `cif_metadata` copy in `fhir_r4/_generator_metadata.json`. Every simulation also writes `summary/cohort-summary.json` next to `cif/`, computed from the CIF records (so CIF-only outputs have it too): patient counts by sex and age band, deaths, chronic-condition and inpatient principal-diagnosis patient counts with display names in the cohort's language, encounter counts by type and inpatient length of stay; `cif/metadata.json` points at it as `cohort_summary`. A breaking change to the metadata field, not a CIF record change.
- Every postpartum (Z39) visit records one Edinburgh Postnatal Depression Scale total score as a survey Observation (LOINC 99046-5), drawn from a dedicated sub-seed of the encounter id so no other RNG stream moves; the positive rate and cut-off are per country in `perinatal.yaml` (US 14.0% at 10 or more, JP 13.9% at 9 or more), the postpartum SOAP states the score, and a positive screen adds a referral and follow-up plan line. CIF drift (a new screening Observation per postpartum visit), a MINOR-class change (#3751).
- `clinosim simulate` and the FHIR export write `catalog/codes-used.ndjson` next to `fhir_r4/`, a catalog of every code the dataset uses (kinds: medication per route, lab, vital sign, nursing score, observation, imaging, diagnosis, procedure, document type, organism, vaccine, allergen) with counts and patient numbers, and `cif/metadata.json` points at it as `used_codes_catalog` (#3762).
- New command `clinosim catalog-codes --country US|JP -o FILE` lists every code the installed version can emit in the format of the used-codes catalog (without count and patients), and the release workflow attaches both country files to the GitHub Release and appends the codes added, removed and changed since the previous release to the release notes (#3763).

### Fixed

- A disseminated intravascular coagulation complication now holds its coagulation effect while the septic inflammation lasts, so platelets, PT-INR, fibrinogen and D-dimer show the consumption and the DIC panel is drawn each morning; CIF drift, a MINOR-class change (#3827)
- A deteriorating or treatment-resistant course now resolves its inflammation, and so its fever, once the escalated treatment has had 3 days to act, and the inflammation a complication adds ends with its treatment, so weeks-long 39-41 C stays no longer occur; CIF drift, a MINOR-class change (#3838)
- A stay that reaches the discharge deferral cap with unrecovered kidney injury, a potassium of 6.0 mmol/L or more or a total CO2 of 10 mmol/L or less is now discharged to a facility (outcome unchanged or worsened) instead of home as improved, and these findings extend the stay like a persisting creatinine; CIF drift, a MINOR-class change (#3830)
- Acute kidney injury whose potassium (at or above the hyperkalemia treatment threshold) or total CO2 (10 mmol/L or less) persists after the medical response is now treated with intermittent hemodialysis: each session is a Procedure that clears part of the kidney failure from the physiological state, so the derived potassium, bicarbonate, creatinine and urea improve and then rebound as the effect wears off, sessions recur while the indication returns and stop when it does not or the kidney function has recovered, and a patient dialysed in the last two days is not discharged (a stay that reaches the extension cap goes to a facility); CIF drift, a MINOR-class change (#3830).
- Acute pediatric take-home prescriptions now pass the shared drug-allergy gate: a penicillin-allergic child with otitis media gets cefdinir (7 mg/kg BID) instead of amoxicillin, and an item with no allergy-safe alternative is not prescribed (#3828)
- Children are dosed by weight for methylprednisolone, azithromycin, amoxicillin/clavulanate and loperamide, and cyclobenzaprine and butylscopolamine are withheld below an age, instead of keeping the written adult dose; combination strengths keep their ratio when re-dosed (CIF drift, a MINOR-class change) (#3829)
- A vaccine order given during an inpatient stay is completed, dated on the dose day and coded: the stay-dose order (hepatitis B birth dose, zoster dose) now ends with the dose, so its MedicationRequest is `completed` with a validity end like the vitamin K order of the same stay instead of `active` in a finished Encounter; a dose given after the admission day is ordered on its day; the zoster vaccine gets its RxNorm code (RxCUI 1986820). CIF drift, a MINOR-class change (#3831)
- A minor's parent contact now has a mobile number of its own, drawn from the country's mobile pattern with a dedicated person-scoped seed (`guardian_contact_phone_seed`), instead of copying the child's own home or mobile number that most children lack; the parent RelatedPerson of a minor no longer comes out without a telecom (CIF drift, a MINOR-class change: the contact phone value only, no other stream moves) (#3832)
- A sepsis stay's discharge diagnosis is now coded to the organism isolated from its blood culture (A40.3 pneumococcus, A41.3 Haemophilus influenzae, A41.51 Escherichia coli, A41.52 Pseudomonas, A41.59 other Gram-negative including Klebsiella, A41.81 Enterococcus, A41.01 / A41.02 Staphylococcus aureus by its cefazolin result), keeping A41.9 when no organism is isolated, with the same rule for JP through the WHO ICD-10 mapping and the missing leaf codes registered from their sources (CIF drift, a MINOR-class change) (#3833)
- The chronic-condition onset floor is now the birthday at the condition's minimum onset age in calendar years (it was `years * 365` days, which put the onset of a 12-year floor up to three days before the 12th birthday), the CKD (N18) floor is 12 years like the other adult-only conditions of the age/condition evaluation check (it was 5), BPH (N40) gets a 40-year floor, a guard test ties every adult-only code to a floor at least the evaluation's pediatric ceiling, and a person still below a condition's floor at the anchor does not carry it (CIF drift, a MINOR-class change: onset dates of conditions whose floor applied) (#3834)
- JP ED notes state CRP in mg/dL: the ED workup line printed the CIF order result (`CRP 19.0 mg/L`) while the abnormal-value segment, the H&P and the FHIR Observation used mg/dL, so a JP ED note stated the same result twice in two units; the order result now goes through `reported_lab_value`, the one conversion path the other narrative sections and the FHIR export use, and is listed once. Narrative-only, no CIF change (#3835)
- JP Specimen declares JP_Specimen_Common: every JP Specimen (laboratory companion, microbiology, newborn screen, surgical pathology) now declares the JP Core 1.2.0 profile `JP_Specimen_Common` and carries its Must Support `meta.lastUpdated` (from the collection time); the `jp_core_profile_declared` eval check leaves out CareTeam, ClinicalImpression, Endpoint and Composition, for which JP Core publishes no profile, so it reaches PASS. FHIR-only, US output unchanged (#3836)
- A patient with OSA on CPAP therapy has a CPAP Device and DeviceUseStatement: patients with a G47.3x condition, whose follow-up lists CPAP therapy as the ongoing treatment, now carry a home CPAP unit (`DeviceRecord` with `origin="home"`, SNOMED 702172008 "Home CPAP unit") emitted as a Device and an active DeviceUseStatement, placed at the first recorded CPAP therapy else the condition onset, with no infection sampling; the follow-up Assessment states the CPAP therapy instead of only the problem-list entry. CIF drift, a MINOR-class change (#3837)
- Polysomnography result for OSA patients: the baseline polysomnography of a patient with obstructive sleep apnea (G47.3x) now has its result: an apnea-hypopnea index Observation (LOINC 69990-0, category `procedure`, events per hour, flagged H when 5 or more) in the severity band of the patient's condition (mild 5 to under 15, moderate 15 to under 30, severe 30 and over), and a polysomnography DiagnosticReport (LOINC 28633-6) with its evaluation-procedure ServiceRequest; the AHI is drawn from a patient-id sub-seed, and the study keeps its date at the patient's first visit in the window. CIF drift, a MINOR-class change (#3837)
- `scripts/verify_medical_stats.py` counts tobacco and alcohol disorders and the sepsis severity codes by the cohort country's code system (JP: WHO ICD-10 F17.2, F10.2, R65.1, R57.2), so a JP cohort no longer reports 0% for tobacco use and alcohol use disorder, and the JP benchmark comments cite their sources (FHIR-only, a script fix with no CIF change) (#3839)
- A problem-list Condition is recorded no earlier than its onset: its `recordedDate` is the first visit of the records that carry the condition (for a past birth, the first visit on or after the delivery) instead of the patient's first visit, which dated a chronic disease diagnosed later in the window before its onset (US 30, JP 41 Conditions in a 1-year cohort of 1000). A birth no visit of the window follows is not listed as history. FHIR-only (#3826).
- A recovering patient's temperature now settles with the inflammation: below inflammation 0.5 the fever lift grows with its square instead of linearly (3 C per unit inflammation all the way down), so a treated pneumonia whose CRP is near normal no longer keeps charting 38 C and is no longer held for a week by the febrile discharge gate; at or above 0.5 the lift is unchanged, so presenting fevers stay as before. CIF drift (vital-sign temperature and every value that follows it), a MINOR-class change (#3818).
- A finding's likelihood ratio is counted once per differential, at its first result (`DifferentialDiagnosis.applied_findings` records the names), instead of being re-applied each day a test repeats, so falling CRP and WBC under antibiotics no longer turn a treated bacterial pneumonia into a viral pneumonia by day 4 with a treatment effectiveness of 0.17 and two febrile weeks. CIF drift (working diagnosis, treatment course and length of stay), a MINOR-class change (#3820).
- A death after the snapshot date is not known to the record wherever it happens: the vital-status cutoff now applies to every death place, so an in-hospital death after the snapshot leaves the stay in progress and the patient without a death flag, date or datetime; a death inside the window is unchanged. CIF drift, a MINOR-class change (#3759).
- An Encounter that has not ended no longer carries `hospitalization.dischargeDisposition`, so a current inpatient no longer reads as discharged or dead (#3760).
- The hospital-acquired infection Condition is now listed in `Encounter.diagnosis` as a complication (`CM`) entry ranked after the other diagnoses; it was the one encounter-diagnosis Condition no Encounter referenced (#3761).
- PHQ-9, GAD-7, C-SSRS and EPDS total scores are no longer built as laboratory results: the Observation has no analyzer method and no companion blood Specimen, its ServiceRequest and DiagnosticReport are evaluation procedures (SNOMED 386053000) without a laboratory profile (#3802).
- A questionnaire-score Observation carries its LOINC instrument code only, with no JP-CLINS uncoded or local-code coding and no laboratory profile, and is performed by the orderer, else the attending of the Encounter (no performer when neither exists), instead of the laboratory technician; laboratory results and `jp_clins_lab_compliance` are unchanged (#3807).

- A child's per-kg prescription is dosed from the weight charted at the prescribing visit (the weight Observation of the same encounter) instead of the profile weight, so "432mg (45mg/kg)" no longer overdoses a young infant (#3636).
- A patient who is still febrile is no longer discharged home at the extension cap: a fever has its own, longer cap (`fever_max_extension_days`), a patient still febrile at that cap is discharged to a skilled nursing facility, and the discharge instructions name the unresolved fever (#3637).
- Protocol antibiotic orders for meropenem (US and JP) and US piperacillin/tazobactam are now renally adjusted: once per order on the day it starts, the dose, frequency and intent note are rewritten from the Cockcroft-Gault clearance (latest creatinine resulted by the order time, else the stay's first) and the MAR keeps the adjusted interval, instead of every order getting the full standard dose whatever the clearance; JP piperacillin/tazobactam and other antibiotics are not adjusted (#3638).
- A complication that requires intubation or mechanical ventilation (COPD `intubation_required`, asthma and influenza respiratory failure / ARDS, sepsis and pancreatitis ARDS) now secures the airway at its onset through the state-driven path: intubation procedure, ventilator readings, ICU and NPO diet, unless the patient declined intubation or is already intubated; the respiratory failure / ARDS diagnosis comes from the in-hospital complication table, which now also maps `acute_respiratory_distress` to J80 (#3639).
- Inpatient drug administrations now stop at the course length stated in the order ("x5 days", the upper bound of "x N-M days", or a numeric duration_days) instead of being given every day until discharge; orders without a stated duration still run to discharge (#3640).
- Home NSAIDs (and alendronate) are now held at admission whenever the kidneys are already impaired, instead of only when a static renal reserve was also below 0.5, so a CKD patient with a reserve of 0.5 or more no longer keeps the NSAID; the hold is logged in the medication reconciliation with a renal reason (#3641).
- An acute kidney injury complication is dated at the first creatinine result that meets the KDIGO definition (never earlier than the day it fired), so no note announces it before the lab shows it; an AKI that no creatinine of the stay meets is not recorded (#3642).
- Supplemental oxygen is titrated in steps in both directions: while on oxygen, a reading below the target raises the flow by one step towards the drawn flow instead of jumping to it, and the downward step starts after 2 hours above the target plus 2 points, so patients no longer sit at SpO2 97-98% on 8-10 L/min for days (readings on 6 L/min or more at target + 6 points fall from about 4% to about 0.6% of on-oxygen readings). CIF drift (vital-sign flow, device and SpO2), a MINOR-class change (#3643).
- NEWS2 is scored only on complete vital-sign sets, so temperature-only febrile recheck rows and HR/SpO2 monitor rows no longer get a NEWS2 score and Observation built from one or two of the seven parameters; a row that did not measure SpO2 records the oxygen flag as not measured instead of false, and the progress-note oxygen state reads the latest row that measured it (#3644).
- A bacterial pneumonia stay is coded to its organism only when the organism was isolated: J13 (pneumococcus), J14 (Haemophilus influenzae), J15.0 (Klebsiella), J15.1 (Pseudomonas) and J15.5 (Escherichia coli) follow a positive sputum or blood culture, and a stay with no isolate stays J18.x instead of getting J13 from the diagnostic confidence alone (#3645).
- A repeat imaging study of a body site agrees with an earlier abnormal read of that site within 7 days (`follow_up_consistency.yaml`), so a chest CT no longer reads "No acute pulmonary process" a day after a chest X-ray showed pneumonia; the per-study draw is unchanged and a finding can normalise after the window (#3646).
- Barthel assessments are tied to the clinical state: every assessment uses the same renal and acute-illness penalties (scaled with acuity) instead of dropping them and adding time-based recovery, a gain over the previous assessment is capped at 20 points, and an alive discharge has an assessment on the discharge date instead of up to a week earlier (#3647).
- JP COPD (J44) is coupled to smoking status: the Japanese locale now carries smoking multipliers for J44 (current 2.6, former 1.6, the male incidence ratios of a Japanese health-check cohort), so the never-smoker share among JP COPD patients falls clearly below the adult share while the J44 prevalence target is unchanged; the other smoking-related keys of the US block are left for a follow-up because acute-event multipliers are not rescaled (#3648).
- Blood-gas pO2 is derived from the saturation on oxygen, so a patient on oxygen no longer shows a pO2 below 55 mmHg next to a charted SpO2 of 90-98%; off oxygen the room-air result is unchanged (#3649).
- The outpatient SOAP note is authored at the end of the visit instead of at arrival, so it now states the visit's own vitals, vaccine and results that came back during the visit (97% of notes with visit vitals previously hid them and the plan quoted a vaccine given after the note); a result that comes back after the visit stays pending (#3650).
- Paediatric acute-visit notes (upper respiratory infection, otitis media, bronchiolitis, injury) now state presenting symptoms and examination findings instead of falling back to "No special findings", and the plan no longer names an antipyretic without a drug, dose or order (#3651).
- The chronic SOAP assessment no longer claims a "CAT / mMRC symptom review" or "ACT control review" when no score is recorded, stating a clinician review of symptoms and control instead, and the post-pneumonia follow-up reason names the CRP check only instead of a chest X-ray review the visit does not order (#3652).
- The annual well-child visit from age 3 now also measures blood pressure and respiratory rate (drawn from the paediatric range of the child's age) and the note states an age-banded examination and a vision, hearing and dental screening line, instead of temperature, heart rate and a growth line only (#3653).
- Paediatric visits use the visit reason of the schedule entry that generated them, so school-age and adolescent upper respiratory visits no longer carry the under-6 label, and the three upper respiratory reasons no longer assert a fever since about 30% of these visits are afebrile (#3654).
- A routine vaccine dose is no longer given at a febrile or acute-illness visit: the immunization enricher leaves pediatric acute-illness visits and visits with a temperature of 38.0 C or more out of the visits a dose is moved onto, so the dose takes a well or vaccination visit instead (CIF drift, a MINOR-class change) (#3655).
- A companion vaccination visit now lasts 15 minutes instead of zero, and its pre-vaccination vital signs reference that visit instead of the record's primary encounter months away: a vital-sign set taken outside the primary encounter's period goes to the record's other outpatient encounter whose period holds its time (CIF drift, a MINOR-class change) (#3656).
- Outpatient `Encounter.type` follows the visit reason: a vaccination visit (chief complaint in either language, case-insensitive, or a Z23-Z27 reason) is the patient-initiated encounter (270427003) and a pediatric acute-illness visit is a consultation (11429006) instead of "check up"; follow-up and well visits keep "check up". The table is `encounter_visit_type.yaml` (FHIR output only, a PATCH-class change) (#3657).
- Minors now name a parent as emergency contact (a child born in the simulation keeps its mother), and their employment status is empty below 6 years and student from 6 to 17 instead of every person under 65 being employed; the newborn profile no longer says unemployed (#3658).
- Specialty follow-ups (cardiology, oncology, psychiatry, pulmonology) are now simulated for the patient's condition that matched the route instead of the chronic code of the visit that triggered them, so the diagnosis, labs, vitals, prescription and note no longer belong to an unrelated condition (#3659).
- JP Immunizations now state 予防接種（任意接種） or 予防接種（定期接種） according to each vaccine's program (voluntary for mumps and for influenza and COVID-19 below 65) instead of every vaccine carrying 予防接種（定期接種）; the US text is unchanged (#3660).
- Delivery complication codes now agree with the birth: O60.1 (preterm delivery) only below 37 weeks and O64.9 only for a cesarean, and a complicated delivery is admitted under its first complication with the rest as working diagnoses, so a delivery is no longer admitted as O80 while carrying O14.9 or coded preterm at term; the mother's record gains a delivery extension (mode, gestational age, complication codes) (#3661).
- Delivery complications (pre-eclampsia, diabetes in pregnancy, premature rupture of membranes) now come with supporting clinical data, namely blood pressure for O14.9, laboratory results and drug orders (magnesium sulfate and labetalol, doses from the US labels), instead of being bare diagnosis codes (#3662).
- The delivery admission H&P and discharge summary now carry obstetric content: how she was admitted at the gestational age with the pregnancy complications, a delivery sentence with mode, gestational age and estimated blood loss, and obstetric discharge instructions (perineal or incision care, the CDC urgent maternal warning signs, the first postpartum visit) instead of generic inpatient text; the admission H&P now always gives the antepartum exam (#3663).
- Maternity nursing shift notes after the delivery now state the postpartum day, the obstetric finding of the delivery exam and that breastfeeding and voiding are not recorded, instead of only vital signs and the stock "Observation and care ongoing, no significant findings" sentence (#3664).
- Delivery admissions now get a Barthel assessment per hospital day (a cesarean starts lower), so the nursing enricher derives Braden / Morse scores and admission nursing assessments no longer read "assessment pending" (#3665).
- Prenatal (Z34) and postpartum (Z39) outpatient SOAP notes now state pregnancy findings (gestational age at the visit, next prenatal visit, days since delivery, next postpartum visit, generic normal-course objective lines) instead of only the visit reason and chronic problems; no depression-screening result is written since none is recorded (#3666).
- The newborn profile weight, height and BMI now come from the birth encounter's sampled anthropometrics instead of a constant 3.2 kg / 50 cm, so the newborn notes agree with the birth-day Observation (#3667).
- A baby's daily transcutaneous bilirubin readings are now one trajectory per baby (a shared level plus per-day variation) instead of independent draws that fell and rose at random; each day's marginal distribution is unchanged (#3668).
- Sampled newborn P-chapter conditions (P59.9, P07.3, P22.0) are now emitted as working diagnoses of the birth encounter instead of being read by nothing: P07.3 (with P22.0) applies only below 37 weeks, and P59.9 is derived from the measured peak bilirubin (#3669).
- The newborn progress-note subjective no longer asserts "Feeding well; voiding and stooling" every day, since the record holds no feeding or elimination data; it keeps the day of life and the bilirubin review (#3670).
- Delivery H&P assessments now show diagnosis names in the note language instead of raw lower-case codes such as "z37.0 (severity: )", the birth-outcome code is no longer listed as a working diagnosis, and no empty severity is printed (#3671).
- Orders, results, administrations and procedures dated in the emergency phase of an admission through the ED are attached to the ED Encounter instead of the inpatient Encounter, so nothing references an Encounter that starts after it (#3672).
- In-hospital complications (acute kidney injury, deep vein thrombosis, pulmonary embolism and so on) are now emitted as dated Conditions with the complication's own onset, instead of having no Condition unless a lab rule or disease created one; the delirium Condition no longer carries the admission time as onset, and complications whose code is not yet registered (C. difficile, A04.7) stay uncoded (#3673).
- An ED take-home prescription with a supply of 14 days or less is an acute course (`courseOfTherapyType` acute) like a short inpatient-discharge script, instead of always continuous; its category stays outpatient (#3674).
- The JP MHLW usage code follows the dosage's as-needed state: an as-needed dose takes the drug's as-needed usage code or, without one, the uncoded usage with 必要時 in `timing.code.text`; a scheduled dose never takes an as-needed code (e.g. scheduled acetaminophen no longer reads 発熱時 服用) (#3675).
- A radiology DiagnosticReport's `conclusionCode` follows the read the imaging engine drew instead of a keyword list: a pneumonia, embolism, infarct or fracture read is Abnormal and a normal read Normal, and only reports no template wrote (generic, cardiac) fall back to the keywords (#3676).
- A daily progress note's "previous period" is now the period the previous note covered (it ends at that note's authored time, and the current period reaches back at least to it), so a patient already on oxygen in the previous note is no longer "new oxygen therapy" and the previous values quoted in the course and breathing sentences are the ones the previous note printed (#3677).
- While a delirium is active, the JP progress-note exam states the delirium instead of 意識清明, which was written whenever every recorded AVPU was Alert even though the Assessment named a delirium; a reduced AVPU keeps its own phrase (#3678).
- The discharge summary hospital course now states positive cultures (specimen, organism, collection date) and the last vital signs with the oxygen device, each only when the record has the facts, instead of never mentioning them (#3679).
- Minor-laceration ED visits now record a wound site (eight weighted variants) with its own US ICD-10-CM and JP ICD-10 open-wound code, a SNOMED CT body structure as the wound-care Procedure bodySite and a site in the ED note, instead of T14.9 / T14.90XA (injury, unspecified) with a placeholder body site; the hand image is ordered only for a hand or finger wound (#3680).
- The ED laceration note's follow-up now depends on the closure placed: suture removal in 7-10 days after sutures or staples (5 days for the face), none for tissue adhesive, and wound-check advice when there is no closure, instead of the fixed "suture removal in 7-10 days (face 5 days)" text; the chief complaint is plain "Laceration" / 裂傷 rather than "requiring sutures" (#3681).
- The H&P physical-exam vitals line now quotes the latest value of each vital taken by the authored time with the oxygen device and flow, instead of a single reading that showed an SpO2 on oxygen as room air and left out BP, temperature and RR for monitor-only records (#3682).
- Historical influenza doses are spread over the clinic days of their month instead of all falling on the 1st (85% of US and 83% of JP doses, 1 January included): the day is picked by a sha256 of patient, vaccine and season, so the month draw and every other draw are unchanged (CIF drift, a MINOR-class change) (#3683).
- US children whose first completed flu dose is given under 9 years now get a second dose at least 28 days later on a clinic day of the same season (dose numbers 1 and 2), instead of a single dose in the first season (#3684).
- A tetanus toxoid dose given in the emergency department is now an Immunization (CVX 35, same date and encounter, lot, administering nurse) as well as an administration record, and a scheduled tetanus-containing dose within five years after it is not given (CIF drift, a MINOR-class change) (#3685).
- The intrapartum IV fluid and pre-incision antibiotic are now ordered inside the admission period, because the mother is admitted in labor before the delivery (2 h for vaginal, 1 h for cesarean), instead of being ordered before her encounter began (#3686).
- Delivery-stay daily progress notes now state the postpartum day ("In labor." before the birth) and end the objective with the obstetric postpartum finding, in English and Japanese, and the last days' plan adds postpartum warning-sign teaching and the postpartum visit, instead of the adult stable-day subjective pool with nothing on the uterus or bleeding (#3687).
- The US hepatitis B birth dose now has a medication order at admission (RxNorm 797752) and is listed in the newborn H&P plan and the discharge summary's "given to the newborn" line, instead of existing only as an Immunization on the day of birth; no duplicate medication administration is added (#3688).
- A newborn's family history now adds the mother's chronic condition codes at delivery to the mother relative, so it matches the maternal history listed in the H&P instead of only conditions sampled from prevalence (#3689).
- `MedicationAdministration.category` follows the class of the Encounter the dose is given in (inpatient stay: inpatient; emergency and ambulatory encounters: outpatient) instead of always inpatient, in line with the MedicationRequest category (#3690).
- Ambulatory encounters (clinic visits, check-ups, vaccinations, prenatal visits) no longer carry an admitting or discharging physician: the simulator leaves both empty and the Encounter lists only the attending (`ATND`); inpatient stays and ED visits keep `ATND`, `ADM` and `DIS` (#3691).
- `JP_eCS_Department` on a MedicationRequest or Condition names the department of the referenced Encounter instead of the placeholder 総合診療科 (#3692).
- `Condition.evidence` of a principal diagnosis cites laboratory results only when the record has a resulted laboratory order; otherwise it states the clinical presentation (#3693).
- A problem-list Condition is dated at the patient's first recording (the earliest Encounter start of the patient) instead of the start of whichever record was emitted, so no Encounter that lists it predates its `recordedDate` (#3694).
- An adult's emergency contact now has its own mobile number from the country's mobile pattern instead of the patient's own home or mobile number (114 of 115 JP and 130 of 133 US contacts in a small cohort shared it); a minor keeps the guardian's number (#3695).
- JP addresses in the designated cities 横浜市, 川崎市 and さいたま市 now state the ward with a postal code listed under that ward in the Japan Post ken_all data, instead of 23% of addresses having no 区 and a postal code matching no stated ward (#3696).
- Emitted FHIR dateTime and instant values carry whole seconds: fractional seconds are truncated in the time helpers and in the final normalizer (#3698).
- The outpatient plan line of a drug held during an earlier admission cites that admission's span ("held during the admission X to Y") instead of the discharge date alone, and the Japanese hold reasons no longer end in 保留, so the line no longer says 保留 twice in one clause (#3699).
- The H&P and ED HPI no longer end with the boilerplate "Oral therapy continued by the primary care physician" / かかりつけ医で内服治療継続中: neither the route nor who continues the therapy is in the record, and the home-medication sentence already states the therapy (#3700).
- Growth percentiles in English notes now use the correct ordinal suffix (71st, 22nd, 93rd) instead of "71th"; the Japanese phrase is unchanged (#3701).
- A baby's outpatient Subjective now includes the age phrase (age in months, or newborn under one month) and starts with a capital letter, instead of skipping the age at 0 years and opening with the lower-case fragment "presenting for" (#3702).
- ED triage notes (LOINC 54094-8) are now authored by the ED triage nurse who charted the triage vitals, with the attending as fallback, instead of the ED physician; the nurse is also emitted as a Practitioner (#3703).
- The JP progress-note course sentence for an improving but not yet stable finding reads as Japanese clinical writing (改善しつつあるが、安定化は未確認) instead of a literal rendering of the English wording (#3704).
- A `respiratory_failure_requiring_niv` complication now puts the stay on non-invasive ventilation: readings carry the BiPAP device from the onset, an NIV order (with its FHIR Procedure, SNOMED 428311008) and a BiPAP device record are created, the diet is NPO and oral doses are held while on NIV, NIV is weaned by a rule in `oxygen_course.yaml`, and the complication name reads as a diagnosis (「非侵襲的陽圧換気を要する呼吸不全」). CIF drift (vital-sign device, orders, device records, diet and held doses of NIV stays), a MINOR-class change (#3705).
- A Composition section's `code.text` is the section's own localized title (計画 for the SOAP plan, Plan in English) instead of the LOINC display of its code, so outpatient, episode and procedure-note plan sections no longer read 入院診療計画書; the document-level type text keeps the LOINC display (#3697).
- A population death date no longer falls inside a survivor inpatient stay: a stay that runs up to the death date ends as an in-hospital death on that date, a stay without a death course moves the death to after the discharge, and the FHIR post-mortem clip keeps `Encounter.period.end` a full dateTime and clips `classHistory` and `location` too (#3633).
- Supplemental oxygen is titrated down as well as up: once the SpO2 on oxygen stays above the target band the flow is lowered one flowmeter step at a time and the device follows (mask to nasal cannula), so a stepped-down ICU patient no longer stays on 8-10 L/min on the ward and the step-down follows the criteria more often (#3632).

## [0.7.3] - 2026-11-24

### Highlights

About 55 commits since v0.7.2, from a review of the template narratives of the v0.7.2 sample cohorts (five patients per country, document by document) and two external fix requests. The entries below were written as the changes landed; this summary lists the main areas.

- **Clinical course.** An intubated stay is ventilated until extubation; emergency intubation follows the code status (a patient who declined intubation is not intubated); an ICU stay records its step-down to the ward; consciousness falls from the onset of a consciousness-lowering complication; a patient at AVPU P / U is nil by mouth and oral doses are held; an infectious complication starts an antibiotic; AKI-held drugs stay held while the AKI lasts; oxygen flows are recorded in flowmeter steps.
- **Records.** Acute stroke admissions record when the patient was last known well; chemotherapy visits follow the regimen route (oral, subcutaneous, intravesical, IV) with a pre-treatment blood count and the cycle number; procedures record side, PCI vessel and access site; the emergency contact carries sex, relationship and name parts; severity scales are valid R4 Observations.
- **Narrative documents.** Progress notes, nursing shift notes, discharge summaries, ED notes, H&Ps, outpatient SOAPs and newborn documents follow the record more closely (ICU transfer and dates, HPI negatives and onset, imaging reads and vitals by authored time, drug names of supportive orders, catheter aftercare instead of surgical-wound lines).
- **CLI.** Without `--end`, the simulation window now ends yesterday, so no record is dated in the future.
- **Documentation.** CHANGELOG, module READMEs and design guides were brought back in line with the code.

### CIF drift (why this release is numbered as a PATCH)

Many of the fixes below change structured CIF for the same `(seed, hospital_config, country, start, end, population)` and are marked "CIF drift, a MINOR-class change". Under the versioning policy above this release would be a MINOR bump; it is numbered 0.7.3 by maintainer decision, as a corrective release of the v0.7.2 narrative review. CIF ↔ narrative-CIF consistency is broken all the same: narrative CIF generated with v0.7.2 must be regenerated (`narrate`) against structured CIF from v0.7.3.

### Fixed

- A patient whose latest consciousness reading is "responds to pain" or "unresponsive" (AVPU P / U) is now nil by mouth: an NPO diet order is placed at the first such reading (and the next day's diet order re-advances it once the level recovers), and every oral (PO) dose scheduled while the patient is in that state or on the ventilator is held with a reason, instead of an oral diet and oral doses continuing (`reference_data/oral_intake.yaml`). The nursing shift note says "Oral medications given with sips of water" when oral doses are given under the nil-by-mouth order of the first hospital day. CIF drift (diet orders, MAR statuses), a MINOR-class change (#3552).
- `clinosim simulate` without `--end` ends the simulation window on the previous day instead of today, so the snapshot day is complete and no generated record (a result, dose, note or discharge scheduled later that day) is dated after the moment the cohort is generated; `--start` still defaults to one year before the end (#3618).
- JP output: the antibody-screen Observation of a type-and-screen order no longer declares the JP-CLINS eCS lab-result profile, which it cannot satisfy (it carries LOINC and SNOMED CT codings only, like the ABO and RhD Observations already excluded); a cohort that resulted an antibody screen failed the JP-CLINS lab compliance gate. FHIR-output only.
- After an intubation the stay is now ventilated until an extubation rule is met (`reference_data/oxygen_course.yaml`, `ventilation`) or until death: the vital signs carry the ventilator device, the diet is NPO, no discharge happens on a ventilated day, the ventilator device record ends at the extubation, and the progress and nursing shift notes state the mechanical ventilation instead of room air or no oxygen. The final vital signs before a death keep the oxygen device in force. CIF drift, a MINOR-class change. (#3535)
- An inpatient stay transferred to the ICU now records the step-down: the inpatient record gains `icu_discharge_day`, derived after the daily loop from the recorded days of ICU-level support (`reference_data/icu_step_down.yaml`, no new draw); the Encounter `classHistory` ends the ICU segment at the step-down and adds a ward segment, the progress and nursing shift notes say the patient returned to the ward, and the discharge summary gives the ICU dates; notes and summaries also state the ICU transfer itself. CIF drift (new field), a MINOR-class change (#3555).
- Emergency intubation is reconciled with the code status: the daily loop first decides, from a sub-RNG seeded by the encounter id, whether the patient declined intubation (a patient who declined is not intubated and the record carries `airway_declined`), the code-status enricher keeps that decision, and the intubation note and the first progress note after it state the not-for-resuscitation status and the time-limited trial for a plain DNR patient (#3551).
- Chemotherapy visits follow the regimen route: `chemo_regimens.yaml` gives each regimen an administration route (iv / oral / subcutaneous / intravesical) with its own visit reason and administration procedure (K/G codes and CPT 96402 / 51720 / 96413), an oral regimen has no administration procedure, cytotoxic regimens order a pre-treatment CBC resulted before dosing, and the oncology note states the cycle number (`ConditionEvent.chemo_cycle`) (#3568).
- The admission H&P and ED note of an acute stroke patient state when the patient was last known well (`Encounter.last_known_well`, arrival minus a log-normal onset-to-arrival interval hashed from the encounter id), and it is used as the onset of the stroke encounter-diagnosis Condition. CIF drift (new field), a MINOR-class change (#3558).
- Recorded supplemental-oxygen flows are rounded to the flowmeter step (`flow_step_lpm` 0.5 in `oxygen_course.yaml`) after SpO2 is computed from the unrounded flow, so SpO2 and the RNG stream are unchanged (#3556).
- Antibiotic actions declared on a complication in a disease YAML are now executed: on onset the first-line antibiotic of the protocol that `complication_actions.yaml` names for the complication is ordered through the drug-safety gate (with the penicillin-allergy alternative when the whole first line is ruled out), using a dedicated sub-RNG; the actions have one canonical spelling (`start_antibiotic`, `start_broad_spectrum_antibiotic`) guarded by a test (#3543).
- Outpatient SOAP notes are authored at the start of the visit and no longer quote what is recorded later: an imaging impression is quoted only when the report was issued by the authored time (otherwise the study is worded as ordered, read pending), the latest vital set measured at or before the authored time is quoted, and the observation after a vaccine dose is written only when the dose is timed at or before the note (#3548).
- The procedure record gains `laterality`, `access_site` and `target_vessel` (a central line's vein is its `body_site_code`) so operative and procedure notes state the side, PCI vessel and access site, and central-line vein from the record; each bedside procedure type has its own duration distribution in the procedure catalog (intubation is no longer fixed at 30 minutes); FHIR `bodySite` carries the vessel and the laterality qualifier. CIF drift, a MINOR-class change (#3549, #3550).
- Bedside procedure notes word consent, completion and site from the record: emergency or implied consent for an emergency encounter or an emergent procedure type, unable-to-consent when the last charted AVPU before the procedure was V, P or U, no claimed outcome when none is recorded, and the site only when the record holds one; operative notes state urgency from `Encounter.priority`, omit an unrecorded assistant, do not deny a transfusion when blood loss is not recorded, and name the earlier stent of a repeat PCI; the nursing surgical-site item reads a puncture-site observation for vascular access and a pocket observation for device implants instead of a 14-day wound line (#3549, #3550, #3556).
- Consciousness is lowered from the onset of a consciousness-lowering complication: the AVPU of the readings at or after the onset is re-derived as one day-stable level on a dedicated sub-RNG (a reading is only made more impaired, earlier readings are unchanged) (#3540).
- JP progress notes write "unchanged from the previous day" only when the exam text is the previous day's and no complication is new, always state the neurological exam and the level response when the worst AVPU of the period is P or U, and work up a coma for its neurological and structural causes without the delirium lead (#3544).
- A supportive order line that only points to the drugs section (for example the acute cholecystitis antibiotic line) no longer orders a drug by mouth with no dose, and a stop marker is written only for a drug the stay has running (#3596).
- The emergency contact keeps its sex, a specific v3-RoleCode (FTH/MTH, BRO/SIS, SON/DAU, HUSB/WIFE) and the family/given name parts in the CIF, and the RelatedPerson emits `gender`, `relationship` and `name.family/given`; the newborn's guardian carries the mother's sex, role and name parts. CIF drift, a MINOR-class change (#3599).
- `Encounter.diagnosis` references every encounter-diagnosis Condition the Condition builder emitted (secondary, in-stay complication and obstetric ones, role CM ranked after the principal), and MedicationRequest and MedicationAdministration omit `reasonReference` when the principal is a visit-reason Z-code with no Condition, which removes dangling references (#3597).
- Chronic-visit plan lines follow the medication list: the AF rate-control step-up depends on a rate-control drug being on the list and on whether the prescription changed, and the US dyslipidemia statin wording follows the statin intensity (#3546).
- Every ED take-home prescription carries a dose or sig (Dextromethorphan/Guaifenesin, Albuterol MDI, Epinephrine auto-injector, Ofloxacin drops, Silver sulfadiazine cream) with `locale_dose` and `min_age_years`, the FHIR dose parse understands a count of puffs (UCUM `{puff}`), and a patient under 12 is no longer prescribed the cough syrup. CIF drift, a MINOR-class change (#3594).
- Newborn prophylaxis orders carry the protocol dose (`doseQuantity` or a dose instruction), and the US vitamin K is coded as the RxNorm ingredient 8308 with the SCD 312424 (#3595).
- Severity-scale Observations are valid R4: the Clinical Dementia Rating and Hoehn and Yahr stage are `valueQuantity` in UCUM `{score}`, the EDSS band is a `valueRange`, and Hoehn and Yahr and EDSS carry SNOMED CT codes (716138005, 273554001) (#3598).
- Progress-note content follows the record: the Assessment leads with the admission and working diagnoses with the hospital day and ranks notable labs by clinical class (cap raised from 4 to 6, `notable_labs.yaml`) (#3545); "management started" is written only when a management-type order exists in the window after onset (#3542); the fever, consciousness and course sentences read one per-finding state computed once per note (#3541); a newborn's low blood pressure counts only when sustained (#3563); tachycardia in the SOAP uses a strict 100 /min cut-off (#3570).
- HPI wording is aligned with the record: a "no fever" negative is dropped when the first recorded temperature is 37.5 C or above, fixed fever, chest-pain and weight-bearing statements are removed from ED complaint texts, and the principal disease's onset is used for multi-disease admissions (#3558).
- Narratives name the drug of supportive orders (a new `_drug_names` helper replaces the protocol-prefix stripping), dedupe drugs and mark unresulted tests as pending in the ED note, localize qualitative lab results through `lab_value_text`, and stop asserting unrecorded home logs and symptom denials in outpatient notes (#3560, #3559, #3561, #3547).
- Newborn documents say transcutaneous bilirubin, state the last measurement with its day of life, and the newborn H&P gives an impression and plan from the recorded birth data; infant well-child and vaccination visit notes gain age-banded feeding, development and examination wording and no longer print the growth line twice (#3564, #3565, #3566).
- JP prescription sig terms are matched case-insensitively (all-upper-case terms of at most 3 letters excepted), whole-phrase entries cover as-needed conditions, TID PRN, the BCG dose and the central-line infusion step, and the hypertonic saline protocol dose no longer repeats the strength already in the drug name. CIF drift, a MINOR-class change (#3562).
- JP ED exam wording follows the record: the heart-rate clause is resolved from the arrival heart rate against the age-banded range, unlabeled abdominal findings are labelled, and the shift-note oxygen flow unit is L/分 (#3569).
- AKI-held drugs stay held while the AKI course is active (from the first creatinine result meeting the definition until a 10% fall from the peak) on the MAR and the discharge prescription, and metformin is held from the first lactate at or above 4 mmol/L until a later lactate is below it (#3538, #3539).
- Co-due infant vaccine doses that share an engine date move together to one outpatient visit, and a series dose is never snapped outside its age window (#3567).
- The stroke MRI is read as an infarct at the rate of the protocol's imaging order with the same modality and body site, and the lesion side used by head imaging templates is the canonical per-stay stroke side, opposite to the weakness side of the admission exam; antihypertensives are held on the MAR while the latest systolic pressure is below the permissive-hypertension limit in acute stroke (#3557).
- The JP admission and nutrition care plans derive special nutrition management, dietitian, goal, dysphagia diet and final evaluation from one shared nutrition state of the record (#3553); discharge instructions fit the drugs and disposition with one emergency and one diet sentence, facility-addressed entries and a fixed-days gate (#3554); the death certificate and death summary include secondary diagnoses, hour-timed short stays and a surgery section (#3537).
- Nursing shift notes gate self-reported pain, independent feeding and mobility, and refused doses on consciousness: for a patient charted at AVPU P or U they state observed pain assessment, full assistance and doses not given because the patient could not take them (#3536).

### Added

- A once-only `well_child_one_month` infant visit (fixed age 21-45 days, day and attendance from a hash sub-seed) so the one-month check named in newborn discharge instructions exists in the schedule (#3566).

## [0.7.2] - 2026-11-22

### Highlights

Performance release. The template narrative pass had become quadratic in the cohort size after v0.7.0 (about 20 times slower for a p=10000 cohort); it is linear again. CIF, narratives and FHIR are byte-identical to v0.7.1 for the same parameters (only `clinosim_version` and the wall-clock timestamps in the metadata differ), so this is a PATCH release and narrative CIF generated with v0.7.1 stays valid.

### Fixed

- The template narrative pass is linear in the cohort size again: the lookup of a patient's other structural records lists the structural directory once per directory state instead of once per document, and the condition stage label table is parsed once instead of on every stage a note prints. A US p=1000 pass takes 22 s instead of 83 s with byte-identical narratives; the p=10000 release cohort pass had grown to about 20 times the v0.7.0 time.

## [0.7.1] - 2026-11-22

### Highlights

About 160 commits since v0.7.0 (about 150 fixes), almost all from two rounds of reviewing the template narratives of the v0.7.0 sample cohorts patient by patient. The entries below this summary were written as the changes landed; this summary lists the main areas.

- **Narrative documents.** Every note states only what was known at its authored time (results, procedures, complications, home medications), and documents are stamped with the encounter's time. Progress notes follow the period's vitals, labs, exam and medication plan; nursing shift notes carry data-driven items (pain, fever, oxygen, consciousness, held and refused doses, intake / output, devices, meals, skin, mobility, fall risk, newborn care); ED notes, the admission H&P, outpatient SOAP, discharge and death summaries, the death certificate, the referral letter and newborn documents were completed and made consistent with the record.
- **Clinical course.** Vasopressors start from hypotension and are weaned by MAP, antihypertensives are held while they run, AKI defers discharge and holds renal-risk drugs, DKA insulin stops when ketoacidosis resolves, AF with RVR is rate-controlled, supplemental oxygen is a state of the stay, persistent reduced consciousness has a recorded cause (delirium), and a full-code in-hospital death records its resuscitation attempt (new `resuscitation` module).
- **Orders, labs and coding.** Protocol dose ranges resolve to one dose, VTE prophylaxis is dosed by renal function and country, a hemolysed potassium is redrawn instead of treated, lab turnaround follows laboratory benchmarks, catheters carry a removal date, and the discharge diagnosis, sepsis severity, injuries and burns are coded from the record.
- **Japanese output.** Order, dose and supportive-care text, diagnosis names, complication names and imaging exam names read as Japanese phrases instead of word-by-word substitution or English slugs.
- **Documentation.** CHANGELOG, module READMEs and the design guides were brought back in line with the code.

### CIF drift (why this release is numbered as a PATCH)

Many of the fixes below change structured CIF for the same `(seed, hospital_config, country, start, end, population)` and are marked "CIF drift, a MINOR-class change". Under the versioning policy above this release would be a MINOR bump; it is numbered 0.7.1 by maintainer decision, as a corrective release of the v0.7.0 narrative review. CIF ↔ narrative-CIF consistency is broken all the same: narrative CIF generated with v0.7.0 must be regenerated with `clinosim narrate`, and v0.7.0 and v0.7.1 cohorts with the same parameters are not byte-identical.

### Fixed

- The death summary describes one terminal course: the terminal-course mechanism and the causes it names come from the certificate's cause chain instead of the last vitals, a full-code death without a CPR record no longer reads "cardiopulmonary arrest", the family-communication section no longer states who was at the bedside, the ICU place needs an ICU record, and an AKI's time to death runs from the first creatinine that meets the KDIGO criterion (#3470).
- Urinary and central venous catheters now carry a removal: a catheter placed by an insertion procedure or order (ICU or ward) gets a device record whose removal date is the day its indication ended (the day after the last operation, or after a two-day minimum dwell for strict intake/output or haemodynamic monitoring, once the patient needs no ICU-level care), else the discharge date, and ICU device placement dates follow the placing event or the ICU transfer day (#3516).
- The progress-note Subjective of a respiratory admission (asthma, COPD, pneumonia, influenza, pulmonary embolism, heart failure) states how breathing is going (dyspnea new, worsening, persisting or improving, or respiratory status stable) from the latest respiratory rate, SpO2 and oxygen therapy against the previous period, and a pain score is stated only for a pain with a source instead of a bare "pain" line (#3454).
- A full-code in-hospital death records the resuscitation attempt that ends it: a CPR procedure (CPT 92950 / K-code J046) ending at the death time and the epinephrine doses given during it (1 mg IV every 4 minutes, AHA 2020 Adult Cardiac Arrest Algorithm), written by the new `resuscitation` enricher after the code status is assigned; a not-for-resuscitation death records none, and an IV epinephrine order placed once is a push, not a timed bolus (#3483). CIF drift, a MINOR-class change.
- Nursing shift notes record the pain score and site, a fever with the antipyretic given and the temperature after it, a desaturation with the oxygen response, a decreased consciousness level and an urgent NEWS2 when the shift's vital signs show them, from a data-driven item registry (`nursing_shift_items.yaml`); they also state the doses held, refused or not available in the shift, once per drug, with the recorded reason.
- Nursing shift notes state the previous completed day's intake / output balance (never a shift-level figure) and the urinary catheter, central venous catheter and oxygen device in place during the shift with their routine care; catheters are derived from the ICU device records, the insertion procedures and the catheter orders, since removal is recorded only on the device record.
- Nursing shift notes state the meal according to the diet order (nil by mouth, or the diet with the feeding help level and the previous day's oral intake), the pressure-injury risk with repositioning and pressure relief by Braden band, mobility and toileting help from the ADL assessment, the surgical-site observation by post-operative day, and the fall risk with its Morse total as the last item; a newborn note states the day of life, routine feeding / voiding / stooling / umbilical-cord observation, the birth weight and the latest transcutaneous bilirubin instead of the adult items.
- Progress-note drug-safety lines state a drug avoidance once even when its two raw names are one drug (the dedup keys on the drug identity), and word a major/moderate drug interaction as an interaction risk instead of a contraindication; only a contraindicated rule keeps the contraindication wording (#3458).
- A progress note's Assessment names a level of consciousness that stays below Alert for 2 or more consecutive hospital days as a problem with its cause work-up (medication, infection, electrolytes, hypoxia) and delirium as a differential, and names delirium itself only when the stay records a delirium complication (`progress_exam.yaml` `consciousness_course`); AVPU alone never asserts a delirium diagnosis (Issue #3471).
- Progress notes state hypothermia only for a latest temperature below 35.0 °C (time-qualified earlier minimum), state consciousness on the latest AVPU with the worse earlier level time-qualified, and word a persisting abnormal vital as improving or worsening only past a per-vital meaningful change (#3453, #3455).
- ED note physical exam no longer doubles the sentence terminator between body systems ("。。" in Japanese, ".." in English); the exam is joined with the shared terminator-safe helper (#3474).
- An operative note states its indication: a procedure recorded without a pre-operative diagnosis (an isolated-rule or bedside procedure) falls back to the encounter admission and discharge diagnosis, and reads "Indication: not documented" when the stay records none, instead of leaving the diagnosis out.
- The delivery discharge prescription continues the mother's maintenance home medications (28 days, dose/route/frequency kept; allergy-blocked drugs left out) alongside the two analgesics, so the discharge summary no longer reports them stopped while the postpartum visits keep listing them (#3463). CIF drift, a MINOR-class change.
- Progress-note Objective writes the "no special findings" filler only when the section has no other content, and a Japanese exam sentence that loses its trailing clause to the vital-sign agreement ends in the sentence-final verb (`脱水を認める`, not `脱水を認め。`) (#3456).
- Persistent reduced consciousness has a recorded cause: a perfusion band alone reduces AVPU only on the admission day (a compensated low-output plateau no longer reads as drowsy for days), and a patient with high `delirium_susceptibility` whose AVPU stays below Alert for two or more days gets a `delirium` complication (onset, duration, resolution) with ICD-10-CM / ICD-10 F05 as a coded secondary diagnosis; an ICU or postoperative delirium complication is coded the same way (#3519). CIF drift, a MINOR-class change.
- A vasopressor or inotrope now starts when at least two recorded mean arterial pressures of the day fall below 65 mmHg after the fluid-resuscitation window, instead of on a fixed hospital day, and a second agent starts only while one runs and the pressure stays low (#3332). CIF drift, a MINOR-class change.
- Vasopressor support is weaned once every pressure of the preceding 24 hours has a MAP of at least 65 mmHg (SSC 2021): the infusion orders stop with an end time, no dose follows, and a patient on support or within the observation day after it is not discharged (the stay extends up to a configured maximum); the nursing discharge summary states "discharge criteria met" only for a discharge home (#3270). CIF drift, a MINOR-class change.
- While a vasopressor or inotrope infusion runs, scheduled antihypertensive, beta-blocker, diuretic and nitrate doses are recorded as held with the reason "on vasopressor or inotrope infusion", and the vital-sign hold rules read the latest in-stay vital signs before each dose instead of the pre-admission baseline (#3233). CIF drift, a MINOR-class change.
- A stay whose creatinine meets the KDIGO AKI definition, or that is still febrile, is no longer discharged at the sampled length: NSAIDs, ACE inhibitors / ARBs, thiazide and potassium-sparing diuretics and metformin are held (and left off the discharge prescription, with a logged hold) while AKI persists, and discharge is deferred up to 5 days. A stay that reaches the deferral cap keeps its normal disposition, and the discharge instructions add an outpatient creatinine recheck (#3281). CIF drift, a MINOR-class change.
- Pre-renal AKI now recovers when perfusion is restored: the pre-renal share of renal function loss is tracked separately and resolves over days once perfusion recovers, instead of creatinine staying high or climbing after the insult resolved (#3355). CIF drift, a MINOR-class change.
- A DKA admission's insulin infusion, titrated saline and potassium orders stop when ketoacidosis resolves (latest pH at least 7.3 or bicarbonate at least 18 mmol/L, ketone below 0.6, with a day cap), and basal subcutaneous insulin (home dose, else a weight-based start dose) is placed with a 2-hour overlap (#3450). CIF drift, a MINOR-class change.
- The admission maintenance IV-fluid order now ends one day after the diet first reaches an oral diet (hospital day 7 at the latest), and the daily intake / output record carries no maintenance IV volume afterwards (#3409). CIF drift, a MINOR-class change.
- The daily intake / output record is coupled to the patient's physiology: intake is disease- and state-aware (fluid restriction for heart failure or organ failure, resuscitation volumes for sepsis), urine follows intake, renal function, volume status, perfusion and loop diuretics (oliguria below 0.5 mL/kg/h in a failing kidney), insensible loss is charted, and the net balance feeds back into volume status instead of cumulative balances drifting to tens of litres (#3271). CIF drift, a MINOR-class change.
- Atrial fibrillation with rapid ventricular response now has a presenting rate above 110/min that falls to a controlled rate below 100/min after the first rate-control dose, and the stay is not discharged while the rate is 100/min or higher (up to the maximum LOS) (#3274). CIF drift, a MINOR-class change.
- Supplemental oxygen is a state of the stay: it starts at the first room-air SpO2 below target, flow rises only while the on-oxygen SpO2 is below target, and it stops after a sustained satisfactory period, instead of flipping on and off between noisy readings (#3469). CIF drift, a MINOR-class change.
- Ischemic stroke admissions receive antithrombotic therapy driven by a protocol plan (aspirin 24-48 hours after admission, short-term DAPT for a minor stroke, aspirin as a bridge to a delayed anticoagulant start when there is an anticoagulant indication) and leave with one regimen instead of stacked antiplatelets and an anticoagulant; atrial fibrillation is sampled from the patient's own chronic list (22% of stroke patients) instead of being implied for every stroke, and a death no longer charts doses after the death time (#3277). CIF drift, a MINOR-class change.
- The co-disease of a mixed admission is now coded as a secondary diagnosis, worked up and treated (its protocol's admission orders merge into the stay on a separate seeded stream), resolves with treatment, and the missed-diagnosis case becomes a late recognition with treatment from hospital day 1-3 (#3392). CIF drift, a MINOR-class change.
- Discharge holds are logged only for a drug that is left off the discharge prescription, stamped with the discharge time; acute heart failure furosemide is no longer logged as held while prescribed, and its discharge entry carries a 28-day duration (#3441). CIF drift, a MINOR-class change.
- ED visit slots that fall inside an inpatient stay are dropped, so an ED encounter can no longer start while the person is admitted (#3393). CIF drift, a MINOR-class change.
- Lab orders placed after the time of death and results timed after it are removed (with their orders cancelled), so a death no longer has labs reported after it (#3280). CIF drift, a MINOR-class change.
- Rehabilitation sessions are assigned a therapist from the roster (deterministic per encounter and discipline), the rehabilitation plan names the therapist, and each session is emitted as a FHIR Procedure with the therapist as performer and the therapist's SNOMED occupation as function (#3319). CIF drift, a MINOR-class change.
- The febrile re-check note reports the elapsed minutes between the two readings instead of a negative interval when the re-check falls in the next hour (#3482). CIF drift, a MINOR-class change.
- The ED migraine pathway works up headache red flags: head CT is ordered for onset after 50 without a known primary headache disorder, immunocompromise or cancer (ACR Appropriateness Criteria), and concussion and older-adult falls order it for a patient on an anticoagulant (NICE NG232), even when the probability draw would skip it (#3238). CIF drift, a MINOR-class change.
- ED imaging now honours the study's country restriction and abnormal-rate fields, and reads with the condition's report templates, using published yields (migraine head CT 3.7% intracranial pathology, older-adult fall head CT 4.4%, ankle film 10.9% fracture, renal-colic CT 64% stone); wrist fracture and shoulder dislocation films show the visit diagnosis (#3294). CIF drift, a MINOR-class change.
- A heart-failure admission's echocardiogram reads as abnormal with an LVEF and HFrEF, HFmrEF or HFpEF findings (GWTG-HF weights, 2022 AHA/ACC/HFSA classes) instead of the generic normal report, and the echo procedure takes the start time of its imaging study (#3451). CIF drift, a MINOR-class change.
- Duplicate admission imaging orders and contradictory reads of the same study are reconciled (a legacy normal-read order is dropped when a structured day-0 order of the same body part exists), and abnormal reads follow the stay's diagnosis, laterality and region, including hip and spine levels (#3394). CIF drift, a MINOR-class change.
- The normal chest X-ray impression and the venous ultrasound template read as natural Japanese (両肺野に異常陰影なし、心陰影正常。) instead of a word-by-word translation (#3477). CIF drift, a MINOR-class change.
- The mother's age in a newborn's birth data is computed at the delivery date instead of the profile age fixed at profile creation (#3447). CIF drift, a MINOR-class change.
- ADL scores stay consistent with dementia severity: a staged chronic functional condition sets a premorbid Barthel ceiling per item, so a patient with severe dementia no longer recovers to 100/100, and the Morse Fall Scale mental-status item scores alert patients with dementia (CDR 1-3) and in-hospital delirium (#3237, #3307). CIF drift, a MINOR-class change.
- No medication administration is scheduled or given before its order time, and a STAT order, or one placed after every slot that day, gets its first dose 30-60 minutes after the order (#3311, #3331). CIF drift, a MINOR-class change.
- A via-ED admission's work-up (labs, imaging, first-line drugs and initial treatment) is placed inside the ED period at the ED arrival plus the placement offset, with result and study times following the order time and the first MAR dose floored at the ED arrival; ward care and maintenance fluid stay at the admission time (#3434). CIF drift, a MINOR-class change.
- Patients admitted through the ED are now triaged and carry one ED arrival vital-sign set (with NEWS2 / GCS, placed on the ED bridge Encounter in FHIR), derived by the same function as a standalone ED visit's triage vitals (#3243). CIF drift, a MINOR-class change.
- ED and outpatient records carry the home-medication snapshot taken at the start of the visit, so the HPI regular-medication sentence no longer names drugs first prescribed at or after the encounter (#3262). CIF drift, a MINOR-class change.
- Admission orders record the order set they were written in (initial work-up, ward care or neither), so the ED note of a via-ED admission lists only the initial work-up as ED treatment (#3242). CIF drift, a MINOR-class change.
- A heparin rate increase from the DVT/PE course is treated as an adjustment of the running order instead of a new heparin order blocked by heparin-plus-heparin, and drug-condition rules name their condition as the skip reason (#3283). CIF drift, a MINOR-class change.
- AF admissions receive one rate-control agent: the first-line list is treated as alternatives in order of preference (diltiazem is not given in heart failure, IV metoprolol is not added to a home beta-blocker, JP prefers landiolol first), with new rules for non-dihydropyridine CCBs in heart failure and double beta-blockade (#3274). CIF drift, a MINOR-class change.
- The hyperkalemia order set records the glucose given with IV insulin as its own one-time dextrose dose and holds digoxin while the latest potassium is at or above 6.0 mmol/L, with the held dose's reason naming the latest potassium resulted before it (#3232). CIF drift, a MINOR-class change.
- A hemolyzed potassium no longer triggers the hyperkalemia hold and order set: hemolyzed results are ignored by the hold and the potassium history, and a stat repeat draw is ordered and resulted from the true value, with treatment following the repeat (#3452). CIF drift, a MINOR-class change.
- Potassium is flagged by its critical limits (a result exactly at a critical cut-off is no longer also flagged H), and notes name hyperkalemia (K above 5.5), hypokalemia (K below 3.5) and hypernatremia (Na above 145) from cited thresholds (#3334). CIF drift, a MINOR-class change.
- Inpatient lab turnaround is calibrated to laboratory benchmarks: per-resource delay limits in the hospital YAML cap the congestion and staffing multipliers so routine results no longer hit the 12-hour ceiling, using CAP Q-Probes benchmarks (#3287). CIF drift, a MINOR-class change.
- VTE prophylaxis is dosed by renal function and country: US enoxaparin 40 mg daily drops to 30 mg daily when the Cockcroft-Gault CrCl is below 30 mL/min (a later creatinine stops the order and places a reduced-dose one), and JP medical inpatients receive low-dose unfractionated heparin 5,000 IU SC every 12 hours (#3449). CIF drift, a MINOR-class change.
- Protocol dose ranges ("25-100mg PO daily", "NS 80-125 mL/h") are resolved once at load to the starting dose (the upper rate for a maintenance-fluid rate), with the written range kept as `titration_range`, so prescriptions, order names and notes no longer carry unresolved ranges (#3265). CIF drift, a MINOR-class change.
- Discharge items with an empty or placeholder dose ("Resume or initiate controller therapy") resolve to the home regimen when the patient has it, else a start dose (weight-based basal insulin for DKA), instead of overriding a real home dose or leaving the item without one (#3461, #3462). CIF drift, a MINOR-class change.
- The "X or Y" reduction no longer mangles supportive orders ("NS 65", "Nasal cannula 2", "Enoxaparin SC 1"): the eight affected disease supportive details are rewritten as one concrete instruction each (#3427). CIF drift, a MINOR-class change.
- The drug-safety gate never substitutes an analgesic for an antiplatelet: anticoagulant-plus-antiplatelet rules carry no substitute (DOAC plus aspirin is its own rule), and the heart-failure and CKD stage 4-5 NSAID rules exclude antiplatelet aspirin (#3234). CIF drift, a MINOR-class change.
- A patient on daily aspirin now receives the 325 mg ED aspirin load for suspected ACS, treated as a re-dose of the same drug instead of being held by the NSAID-stacking rule; different NSAIDs are still held back (#3310). CIF drift, a MINOR-class change.
- Procedure records no longer default to 300 mL blood loss, ASA class 2 and general anesthesia: the defaults are empty (not recorded), only the surgical path sets blood loss and ASA class, anesthesia comes from the procedure catalog or generator YAML, bedside records name the attending as performer, and notes print "not recorded" or omit the item (#3257). CIF drift, a MINOR-class change.
- Resected tissue is recorded as specimens sent to histopathology (appendix, gallbladder, resected colon) from the procedure catalog, listed in the operative and procedure notes, and emitted as one FHIR Specimen per entry collected by the Procedure (#3284). CIF drift, a MINOR-class change.
- Implant-placing procedures record the devices they leave (PCI stent, pacemaker, spinal fixation, knee prosthesis, plate) from a procedure-implants catalog, so the operative note no longer says "none" (#3406). CIF drift, a MINOR-class change.
- A sepsis-family discharge code is set from the stay's vitals, MAR and labs (Sepsis-3 / SSC 2021): septic shock needs a vasopressor given, MAP below 65 and lactate above 2, severe sepsis needs a 2-point SOFA organ dysfunction, otherwise A41.9; JP maps R65.21 to MHLW R57.2 (#3269, #3325). CIF drift, a MINOR-class change.
- The inpatient discharge diagnosis matches the disease: the walk is restricted to the ground-truth disease's candidate, and 15 disease codes that are not billable in ICD-10-CM FY2027 map to a billable leaf in the US mapping (#3258). CIF drift, a MINOR-class change.
- The admitted condition is kept as the discharge diagnosis (DKA stays no longer become E11.65, pyelonephritis N39.0 or asthma exacerbation J45.9) unless a declared refinement applies, and sepsis severity (R65.20 / R65.21) is a secondary diagnosis after the infection code (#3448). CIF drift, a MINOR-class change.
- Injury admissions are coded by diagnosis, operation and external cause: a fall from height draws one diagnosis variant per stay and the operation follows it (ORIF for S72.0, craniotomy or none for S06.9), and US injury admissions record a secondary external-cause code emitted as an encounter-diagnosis Condition (#3258). CIF drift, a MINOR-class change.
- Severe burns are coded by principal site (weighted by ABA 2023 body-area shares; US T20-T25 7th character A, JP T20.0-T25.0) with the T31.x extent as a secondary diagnosis, and minor-burn ED visits are coded as a second-degree burn of the hand or forearm by site instead of T30.0 (#3258, #3279). CIF drift, a MINOR-class change.
- Every ICD-10 code the simulator emits is registered: the coverage guard now covers onset-event, sequela, implied chronic, unknown-condition, HAI and US perinatal channels, and G35, I69.1, I69.3, E11.21, E11.311, E11.42 and Z37.0 are registered with names and authoritative snapshots (#3327).
- Child vaccination series completion is calibrated to national coverage: per-dose coverage is the marginal coverage of that dose (a child receives dose k with coverage_k / coverage_{k-1}), so US DTaP completion is about 85% instead of 59%, with values citing NIS-Child, kindergarten coverage and NIS-Teen (US) and MHLW implementation rates (JP) (#3288). CIF drift, a MINOR-class change.
- A child behind on a vaccine series gets the next dose at the kindergarten and adolescent catch-up visits within the series' catch-up age limit and minimum interval (never a restart, not after a charted refusal), and the two visit labels no longer list vaccines (#3282). CIF drift, a MINOR-class change.
- JP children born from 2024-02-01 follow the 5-valent DPT-IPV-Hib series (CVX 120) instead of 4-valent DPT-IPV plus Hib, and a child who missed the first MR dose is still offered the second-period dose (#3301). CIF drift, a MINOR-class change.
- A vaccine lot number is regenerated whenever a dose is re-dated, so a dose no longer carries a lot of a later month than the day it was given (#3282). CIF drift, a MINOR-class change.
- A newborn metabolic screen is reported days after collection from a per-country turnaround distribution (ACHDNC time-frame goals for the US, a Sapporo City figure for JP) instead of one hour after the heel-stick, and newborn narratives written before the result say it is pending (#3358). CIF drift, a MINOR-class change.
- Treated depression gets an antidepressant: PHQ-9 moderate-or-worse F32/F33 patients whose SSRI draw missed receive a first-line SSRI (APA 2010, JSMD 2016), and the longitudinal engine samples new-onset medications with the person's country and age (no fluoxetine for JP) (#3253). CIF drift, a MINOR-class change.
- Pediatric asthma uses age-banded controller doses (budesonide nebulized at 2-5 years, fluticasone pMDI at 6-11 years, the fluticasone/salmeterol combination from 12 years; GINA 2024) instead of the adult combination at every age, and the outpatient asthma note uses the ACT from 12, the Childhood ACT for 4-11 and a caregiver review below that (#3264). CIF drift, a MINOR-class change.
- Prenatal supplements (folic acid, ferrous fumarate) stop after the pregnancy ends: they are derived only while a pregnancy is open or within a postpartum window (#3503). CIF drift, a MINOR-class change.
- Conditions a stay adds to the encounter's problem list (known AF before an ischemic stroke, heart failure among AF patients) now persist on the person record for later encounters, taken by a per-patient share from `implied_chronic_prevalence.yaml` instead of by every patient of the disease (#3263). CIF drift, a MINOR-class change.
- A chronic condition is never dated before an encounter that lacked it: the onset moves to the day after the last such encounter, capped at the first encounter that lists it (#3263). CIF drift, a MINOR-class change.
- Chronic stages are restated from the record's own labs by a new `stage_refresh` enricher (CKD G category from eGFR, derived from the creatinine result with the country equation when no eGFR is resulted; HbA1c stage), instead of a stored stage that disagreed with the record's labs (#3273, #3466). CIF drift, a MINOR-class change.
- A drug held for a safety reason during an admission is stated in the plan of the following visit (resumed with the reason, or still on hold) within 90 days, and a diabetic-retinopathy screening visit is treated as a screening visit (#3249, #3250, #3273).
- The outpatient SOAP is organised around the reason for the visit: the simulator records the visit type and condition (`condition_event.visit_type` / `visit_condition_id`), and the note leads each section with lines for chemotherapy, post-discharge, post-operative, acute illness, screening, vaccination and well-child visits, including vaccine dose / lot / route / site, growth with percentiles and the next visit (#3249, #3251, #3252). CIF drift, a MINOR-class change.
- Outpatient notes report the visit's flagged lab results and screening scores (PHQ-9, GAD-7, C-SSRS), keep one reconciled medication list, name every antihypertensive, judge a US LDL against the patient's risk-based threshold, and print stages restated from the labs (#3231, #3250, #3272, #3273).
- Outpatient notes quote only lab results reported by the note's authored time (same-day draws are worded as pending), state admissions and ED visits since the previous visit instead of a fixed "no exacerbation" sentence, state the patient's real next visit, list every prescription and procedure item of the visit, and find a mother's records without matching the newborn's (#3396, #3407, #3465, #3475, #3446).
- The outpatient plan's next-visit line reads the next visit of the same series, then the protocol interval, then the chronic follow-up interval, and states none otherwise, instead of rotating 28/60/90 days (#3465).
- Documents are stamped with the encounter's time: each narrative's `generated_at` is the stub's authored time, else its period end, else the encounter's discharge time, with the country profile's timezone, instead of 2020-01-01 plus the seed (#3276).
- Notes state what was known at their authored time: nursing assessments print the ADL / Braden / Morse in force when written, each nursing shift note is authored at its shift end and reports the vital signs of its own shift window, and the shift header no longer states the realized length of stay (#3236, #3239, #3240, #3395).
- Nursing shift notes are authored by a rotating nurse (the primary nurse takes the day shift on a configured share of days, other shifts go to another ward nurse not already working that day), the note prints the author as "Recorded by" / 記録者, lists every drug given in the shift (deduplicated on the bare drug), and uses the neutral "与薬" head in Japanese (#3408, #3445, #3459).
- Procedures are named in the hospital course, plans and death summary through the shared resolver (procedure catalog name, else K-code / CPT display), and notes list only procedures started by the note's authored time, wording later same-day ones as planned (#3246, #3468).
- The discharge-summary hospital course states the treatments by drug tier, procedures with dates, complications with the hospital day of onset, panic and abnormal results with the drugs given, medication changes from admission and the condition at discharge; in-stay diagnoses are listed as secondary diagnoses and a readmission is stated in the H&P and summary (#3246).
- Progress notes judge complications and labs by the note's time: a complication is listed only once its onset has passed, and the Assessment cites abnormal results from the 24 hours up to the authored time, one entry per analyte (worst draw, previous value), panic and interpreted results first (#3229, #3230, #3241).
- Progress-note vitals summarise the note's period (latest value of each vital, SpO2 with oxygen device and flow, the period's abnormal extremes) instead of the first reading of the calendar day, a self-reported NRS is quoted only at AVPU A/V, and fever and SpO2 claims are grounded on the latest reading with the peak time-qualified; a COPD patient's SpO2 floor is 88% (#3235, #3247, #3401).
- Progress-note exam and general state follow the day's vitals (a clause stating a vital or "全身状態良好" is dropped when a reading of the period contradicts it, and an abnormal reading is added), the Assessment states the post-operative or post-procedure day, the Plan names the diet, rehabilitation and discharge arrangement, and an unchanged body system is written once; generic `daily_trajectory` text no longer overrides the composed Japanese Subjective / Assessment / Plan for 23 diseases (#3235, #3247, #3400).
- Progress notes show one value per lab draw (rows of the same draw within a window are grouped) and claim a key-lab course change only past a per-analyte meaningful change, so glucose 106 to 114 is no longer "worsening" (#3457).
- A progress-note medication plan covers the doses of the note's period and classifies each drug as started, continued, given once, held or stopped, ranked by a drug-priority table with a count of drugs beyond the cap, and a held drug is stated once per drug with its resumption (#3247, #3260, #3411).
- A newborn's systolic pressure is judged against the age band's hypotension threshold in progress notes instead of the lower edge of the normal range (#3402).
- ED notes record the arrival vitals with the pain score (in both locales and in the triage note), a problem-focused exam for every ED condition, lab values, imaging impressions, each study once, the allergies and the take-home prescription with frequency and days; a non-numeric supply such as "ongoing" is no longer written as a duration (#3244, #3251).
- ED notes are authored at the end of the visit (at the admission for a via-ED admission) and quote only results, reports, orders and procedures dated by then (#3397).
- The ED note of an admitted patient is built from ED-time data: its HPI and exam come from the admitting disease (onset sentence, day-0 exam, arrival AVPU; clauses the arrival vitals contradict are left out), it lists only the initial work-up plus drugs given in the ED window, and its arrival vitals use readings taken by the admission time (#3242, #3243, #3235, #3467).
- ED HPI templates state one value drawn per encounter instead of option lists ("fall or blunt trauma"), and a minor-burn note describes the site of the variant the visit was coded with (#3244).
- Notes keep the chief complaint, HPI onset and review of systems on the encounter's own complaint: one resolver supplies the complaint to every section, the Japanese HPI follows one order (demographics, complaint, one onset sentence, history, medications, negatives), pertinent negatives are skipped when the complaint or onset presents the symptom, and trauma negatives are dropped when a head CT or the arrival consciousness contradicts them (#3228, #3390, #3391).
- Notes render complete, correctly numbered problem lists: every chronic condition is listed with the encounter's own problem first, and the outpatient Assessment numbers its items once at the end without gaps (#3248).
- The admission H&P reads as one document: the exam covers the systems the admitting disease affects (36 diseases, English and Japanese), an admission-results section cites abnormal labs and imaging / ECG impressions available at the note time, a stroke exam states the focal deficit (side and NIHSS band), the plan adds the planned operation and code status, delivery admissions have the obstetric exam of their delivery mode, and the day-0 progress note is authored after the H&P (#3227, #3241, #3245).
- Delivery-admission notes written after the birth state the postpartum exam (general and obstetric, per delivery mode) instead of the antepartum text (#3403).
- Newborn stays are documented as newborn: the H&P carries birth history and the mother's delivery data (gestational age, mode, maternal age and conditions), the newborn exam set and newborn ADL / risk lines, progress notes give day of life, feeding, elimination and the bilirubin-based jaundice review, discharge instructions are a newborn set for the parents, the nursing plan is a neonatal entry, and screening results are cited once resulted (the hearing-screen pass/refer outcome only after the test has finished) (#3260, #3267, #3268, #3241, #3245, #3404). CIF drift, a MINOR-class change.
- The nursing discharge summary states the discharge-at-cap findings (unresolved fever and the arranged creatinine recheck) instead of "Discharge criteria met" for every home discharge, and its interventions come from the medication record, monitoring, oxygen, procedures, rehabilitation, precautions, intake / output and education; every disease has an acute nursing entry (diagnoses, goal, interventions), and cessation teaching goes to smokers only (#3260, #3267, #3268).
- The nutrition care plan is authored 8 hours after admission and takes its diet and supply route from the diet order in force (and says the diet is to be determined when none is known) instead of a fixed regular diet (#3412).
- The rehabilitation plan is written only from what is known at its authored time (baseline evaluation, planned frequency, disciplines), not from every session of the stay (#3261).
- The death summary describes the setting and course from the record (code status, ICU or ward, CPR when recorded, CPR withheld for a not-for-resuscitation patient, otherwise an arrest during treatment), names drugs, procedures, the ICU transfer day and new diagnoses instead of counts, and no longer says treatment continued for a palliative death (#3256).
- The death certificate states distinct causes: the immediate cause is the latest in-hospital complication that can cause death, the underlying cause is the final diagnosis with its full code (never R65.x), contributing conditions are filtered by category, a single-condition death names the disease on line (a) only, a time-of-death section is added, and the autopsy is stated as planned at death (#3255, #3405).
- Discharge instructions are tailored: entries can be gated by sex, smoking and alcohol status, condition groups, discharge drugs and age, heart-failure patients get weight and fluid-limit self-care instead of "drink plenty of fluids", asthma instructions are age-appropriate (peak flow and ACT from 12, symptom-based signs below), and maintenance drugs state a 28-day renewal supply (#3254, #3264, #3265).
- Discharge-summary and outpatient prescription lines state frequency and days through one shared accessor (the simulator writes `duration_days`, which the lines previously did not read), skipping a route or frequency the dose text already states (#3389).
- The referral letter is addressed to a named recipient shared with the FHIR output and is planned only for a living discharge that transfers care (instead of 20% of all discharges), and adds clinical course, test results and medication orders (#3460, #3260, #3267, #3268).
- The post-procedure plan is written per procedure (puncture-site and follow-up imaging only where they apply) and the operative note's destination follows the patient's location when the procedure ended (#3257, #3284).
- Notes name complications in the note language: every complication token the disease YAMLs emit has an English and Japanese name, with a declared humanised fallback and a coverage test, instead of English slugs in Japanese notes (#3300, #3260).
- Japanese chief-complaint variants are filtered by age, onset type and encounter type before the deterministic pick, so a 34-year-old no longer gets an "for the elderly" phrasing or a hip fracture an examination finding (#3275).
- Japanese order, supportive-care and dose text is written as Japanese phrases instead of word-by-word substitution: protocol order annotations, supportive "type: detail" orders and dose strings with annotations or conditions have whole-phrase entries, an ED patient sent home reads 帰宅, and orders without a phrase render as their category name only (#3266, #3398, #3428).
- Japanese days-supply and duration doses no longer carry a multiplier ("x30日分", "x 1h"); they read "{days}日分" with whole phrases for the 14 multiplier doses (#3473).
- Japanese narratives use the intentionally empty Japanese list separators instead of falling back to the English text, which left stray ASCII spaces (#3339).
- Imaging exam names from structured LOINC orders print in the note language (for example "US Abdomen" no longer appears in Japanese notes) (#3399).
- Japanese diagnosis names no longer carry raw MHLW notation (＜＞ synonyms, （症）, †, 「，詳細不明」) or internal ICD-10-CM codes; the JP FHIR output folds E11.21 / E11.311 / E11.42 to MHLW E11.2 / E11.3 / E11.4, and coded lists give the emitted code with its clinical name (#3259).
- FHIR Condition resources are de-duplicated by the full emitted (country-mapped) code, so E11.311 / E11.21 / E11.42 on a patient who also carries E11.9, or a specific acute primary such as E11.65, are no longer dropped, and Encounter.diagnosis comorbidity references follow the same rule (#3333).
- A FamilyMemberHistory for a relative with no sampled condition now carries one condition coded SNOMED CT 160266009 ("No significant family history", Japanese label in `text` on JP), distinguishing "history taken, nothing notable" from "not obtained" (#3356).
- The newborn metabolic-screen and type-and-screen DiagnosticReports name a performer: the hospital Organization for type-and-screen, and a per-country screening-laboratory Organization (US state public health laboratory, JP prefecture-commissioned laboratory) for the newborn report, emitted once per export (#3357).
- The type-and-screen report is issued after a blood-bank turnaround: effective is the order (collection) time and issued the result time, instead of both being the result time (#3359).
- A discharge supply longer than the acute course ceiling is emitted as a continuous course of therapy in FHIR (#3264, #3265).

## [0.7.0] - 2026-11-11

### Highlights

About 1,090 commits since v0.6.5 (about 430 fixes, 300 refactors and 175 features). The entries below this summary were written as the changes landed; this summary lists the main areas.

- **Country profile.** Country differences are expressed through a validated country profile (`clinosim/locale/_root/country.yaml` deep-merged with `locale/<cc>/country.yaml`, `clinosim/country_profile.py`): values live in locale YAML, country algorithms are registered implementations under `clinosim/countries/`, and FHIR structure is gated by `profile.uses(...)`. `country` is a required parameter throughout; an unknown country raises instead of borrowing US values. Design: `docs/design-guides/country-profile-spec.md`. A code/data-separation ratchet test (`tests/unit/test_code_data_separation_3137.py`) keeps country branches and numeric literals from growing.
- **Longitudinal engine.** Adult chronic-disease onset (30 ICDs), stage ladders (CKD, NYHA, cancer AJCC / BCLC), BMI drift, HbA1c and medication escalation (statin intensity, ezetimibe, spironolactone) run through the longitudinal event engine instead of the aging pass.
- **New clinical scope.** Psychiatric conditions (schizophrenia, bipolar disorder, opioid use disorder with MOUD) with ED crisis and admission pathways; alcohol-withdrawal and elective knee-arthroplasty admissions; weight-based pediatric dosing; pediatric acute and vaccination visits.
- **JP-CLINS / JP-eCheckup conformance.** JP inpatient encounters carry the DPC discharge outcome and declare `JP_Encounter_eCS`; the health-checkup report conforms to JP-eCheckup 1.7.0 (Composition frame, eCheckup Observations for results and the questionnaire, conformant Patient / Encounter / author / custodian). The emergency contact is emitted as a `RelatedPerson`. The one remaining validator error per checkup report comes from the JP-CLINS and JP-eCheckup packages shipping the `doc-typecodes` CodeSystem under one URL with different versions.
- **Codes and display text.** US medications coded at RxNorm SCD level; code displays corrected to the code systems' published names; wrong or non-existent SNOMED CT / LOINC codes replaced; JP output never carries US CPT codes; hard-coded display languages in FHIR output and narrative renderers removed (English-only code systems keep English `coding.display` with the localized text in `.text`).
- **Data coherence.** A person's marital status (US Census ACS 2023 B12002, 令和2年国勢調査) and emergency contact stay the same across records; health-checkup answers and LDL read the medications active on the checkup date; checkup BMI is computed from the same visit's height and weight.
- **Tooling.** HL7 FHIR Validator pinned (6.10.4) with a nightly run and document-Bundle validation; CI quality job (ruff + format + mypy) is required; master is protected by a ruleset with 19 required checks.

### CIF drift (why this is a MINOR release)

Under the versioning policy above, this release breaks CIF ↔ narrative-CIF consistency: structured CIF for the same `(seed, hospital_config, country, start, end, population)` differs from v0.6.5 (new conditions and pathways, longitudinal-engine draws, marital status, emergency contact, checkup BMI and medications, among others). Narrative CIF generated with v0.6.x must be regenerated with `clinosim narrate`.


### Removed

- **`LLMService.generate`, `PatientSummary` and `ClinicalEventData`** (Issue #2556; deprecated in #2541, removed before any release shipped the deprecation). Documents come only from the narrative pipeline (`clinosim narrate`, through `LLMService.complete_prompt`). The legacy template builders, their `llm_template` phrase keys and the 15 per-document prompts (EN + JA) of that path are removed; `prompts/` keeps `narrative_seed.yaml` and `narrative_seed_bundle.yaml`. No CIF or FHIR output change.

### Changed

- **30 adult-chronic ICDs migrated from `_annual_chronic_onset` aging pass to the longitudinal event pattern** (Issue #1697 — Phase 4b.2.β, migration pass; builds on the Phase 4b.2.α schema extensions landed in PR #1727). `clinosim/modules/population/aging.py::_annual_chronic_onset` + `_mental_health_onset_multiplier` + `_derive_annual_incidence_from_prevalence` + `_load_annual_incidence_for_locale` + `_ChronicIncidenceSpec` + `_STATE_PERIOD_ONSET_SKIP_CODES` + `_MIN_INCIDENCE_AGE` + `load_mental_health_onset_multipliers` are retired. Each of the 30 ICDs (I10, E11.9, E78, J44, N18, I50, I48, I25, M81, F00, G20, E03, K21, J45, N40, M17, G35, F32, F33, F41.1, C15, C16, C25, C67, C71, C18, C22, C34, C50, C61) gains a `clinosim/locale/shared/longitudinal/event/<code>_onset.yaml` carrying age-band base rates (derived from `demographics.yaml::chronic_prevalence` via the retained band-diff formula at yaml-authoring time) + sex gating (`clinical_scope.requires_sex` on N40 and C61) + comorbidity-conditional rate modifiers migrated verbatim from the retired `mental_health_onset_multipliers.yaml` (which is also deleted). The Phase 4b.2.α schema's `has_chronic_prefix` trigger lands here with 3-way mutual exclusivity on `RateModifierWhen` (exact / prefix / attribute-threshold); `ClinicalScope.requires_sex` lands too. `advance_population` iterates 3 aging passes (`_stroke_sequela_promotion`, `_allergy_drift`, `_condition_reactive_mortality`) instead of 4; the longitudinal engine's event dispatch handles chronic onset after those passes finalise `chronic_conditions` for the year. Byte-identity for every adult patient breaks per spec §2.3 (acceptable, documented); the reproducibility contract (same seed → same bytes) holds. Cohort epi preserved — the 9 ICDs with non-zero per-year onset land within their target bands at p=500 US seed=42 5y, verified by `test_adult_cohort_prevalence_in_target_bands_post_migration`. **Ruling (Task 2)**: F32/F33/F41.1 `requires_any_chronic: ["E10", "E11"]` rules migrate as `has_chronic` (EXACT match) preserving the current dormant semantics for the real "E11.9" cohort — the Python helper's `exact & chronic_set` check never fired for E11.9. Fixing the dormant bug (promote to `has_chronic_prefix`) is out of scope. MINOR-track CIF change: every adult patient's `chronic_conditions` list may differ (same cohort distribution, different individual trajectories); non-adult cohorts byte-identical.
- **Longitudinal event pattern — `EventSpec` gains age-band base rates + `has_chronic` rate-modifier triggers** (Issue #1697 — Phase 4b.2.α, prep for the `_annual_chronic_onset` migration). Two schema extensions on `clinosim/modules/longitudinal/patterns/event.py` prepare the migration of the aging-pass `_annual_chronic_onset` function (35 adult-chronic ICDs) into the longitudinal engine's event pattern: (1) `AgeBandRate` + `EventSpec.base_rate_by_age_band: list[AgeBandRate]` lets an event's base annual rate vary by the person's age band (replacing today's `_derive_annual_incidence_from_prevalence` output table); (2) `RateModifierWhen` grows a mutually-exclusive `has_chronic: list[str]` trigger alongside the existing `attribute + operator + value` trigger, so a yaml can express "F32 depression onset ×3 when the person carries E11.9 or I50" (replacing today's Python helper `_mental_health_onset_multiplier`). The engine (`advance_one_year` event dispatch) now populates `context["age"]` + `context["chronic_conditions"]` alongside `continuous` latents; keys unused by a yaml are inert, so Phase 3 / 4a / 4b.1 cohorts stay byte-identical. No ICD migration lands in this PR — Phase 4b.2.β will migrate the 35 ICDs as yaml authoring + aging-pass retirement. See the design discussion in #1697.
- **AR(1) longitudinal attribute yamls — `initial.clamp` defaults to the top-level `clamp`** (deferred minor polish). Step clamp + initial-draw clamp typically carry identical physiologic bounds, so making `initial.clamp` optional (loader falls through to top-level `clamp` when omitted) removes DRY redundancy and divergence risk in yaml authoring. `bmi_drift.yaml` drops its redundant `initial.clamp: [13.0, 70.0]`. `hba1c_trajectory.yaml` keeps its explicit `initial.clamp: [4.5, 14.0]` because the entry-cohort distribution is intentionally narrower than the step clamp `[4.0, 15.0]` (clinically plausible first-diagnosis DM only). Also docs the engine's accepted year-gap behavior in `advance_one_year` — `advance_population` legitimately jumps from `initial_snapshot(base_year)` to the sim-window start year. No byte change.

### Fixed

- **Multi-chronic adults now carry their full base home medication regimen even when a longitudinal escalation drug landed first** (Cycle 3 C3-NEW-1 — Issue #1745). `activator.py::activate_patient` previously gated `_derive_home_medications` behind `if not current_meds:` — but the longitudinal engine's Phase 4a / 4b.1 escalation events (`htn_escalate_third_agent_i10`, `dm_escalate_insulin_e11`, `lipid_escalate_high_intensity_e78`, …) can fire during `advance_population` BEFORE the first `activate_patient` call for a patient, pre-populating `person.current_medications` with just the escalation drug (e.g. HCTZ for an uncontrolled-SBP I10 carrier). The gate then skipped the base-regimen derivation and the implicit-prob-1.0 chronic drugs (Amlodipine for I10, Metformin for E11.9, Atorvastatin for E78, Levothyroxine for E03, …) were never sampled. The p=2000 US seed=42 5y audit found 436 of 913 multi-chronic adults (48 %) carried ≤1 chronic home medication. The fix removes the `if not current_meds:` gate so the activator unconditionally derives the base regimen and unions it with any Layer-1 / escalation-populated meds (dedup by `drug_name`). `_derive_home_medications` runs on the per-patient `chronic_medication_seed` sub-RNG, so this is RNG-shape neutral w.r.t. `year_rng` and unrelated patients stay byte-identical. Post-fix p=200 US seed=42 5y: 4-chronic adults avg 5.0 meds (was ~1.7), 7-chronic avg 6.5 (was ~3.1), 11-chronic avg 12.0 (was ~3.6). MINOR-track CIF change for every multi-chronic patient (new / previously-missing drugs appear on their `current_medications`, `baseline_chronic_medications`, discharge Rx, and per-encounter `MedicationRequest` emit); patients with 0 chronic conditions and `-BABY` cohorts stay byte-identical.
- **Base chronic medications now activate on mid-sim chronic acquisition** (cycle-2 audit finding #1737 — Phase 4b.2.δ, follow-on to Phase 4b.2.γ). The Phase 4b.2.β longitudinal onset events (e.g. `i10_onset`, `e11_9_onset`, `e03_onset`) append their `emits_icd` to `person.chronic_conditions` mid-sim, but nothing invoked the chronic-medication activation sampler for that single newly-acquired code — so the base home regimen (Amlodipine for I10, Metformin for E11.9, Levothyroxine for E03, …) never populated. Then Phase 4a / 4b.1 escalation events — which gate on vitals / labs, not drug prerequisites — fired on top of nothing, producing implausible histories like HCTZ-only monotherapy for a new-onset HTN acquirer (observed on POP-001334 in the p=2000 US seed=42 5y cohort). The longitudinal engine's `_apply_pattern` event branch (`clinosim/modules/longitudinal/engine.py`) now invokes a new `_add_base_chronic_meds_for_new_icd` helper right after the `person.chronic_conditions.append(result.emits_icd)` + depression-mutex block, which calls `clinosim/modules/patient/activator.py::_derive_home_medications` with a single-element condition list for the new ICD, dedups against existing `current_medications[].drug_name`, and merges the sampled `HomeMedication` entries in. The activation sampler uses the per-patient `chronic_medication_seed` sub-RNG (same seed the base-year activator already consumes), so the call is RNG-shape neutral w.r.t. the engine's `year_rng`: cohorts without any mid-sim chronic acquisition stay byte-identical, and unrelated patients / unrelated attribute paths see no cursor shift. Mirror of the Phase 4b.2.γ scope re-evaluation pattern (which fixed the same mid-sim-acquisition gap on the Markov side). MINOR-track CIF change for cohorts with mid-sim chronic acquisition (new `MedicationRequest` / `HomeMedication` entries appear once the new chronic lands); every other cohort stays byte-identical.
- **Once-per-newborn hearing (SNOMED 232717001) and metabolic (SNOMED 405058008) screens no longer re-emit for sibling deliveries that share a `-BABY` `patient_id`** (Issue #1736 — cycle-2 cross-encounter dedup; mirror of the Phase 4d `baseline_only` pattern in `simulator/outpatient.py`). Pre-fix, a mother with ≥ 2 deliveries produced two newborn-side CIF records that both carried `patient_id = f"{mother_id}-BABY"` and `condition_event.condition_type = "newborn_birth"`, so the newborn enricher fired the AABR hearing screen and the tandem-MS metabolic screen on EACH record — producing a duplicate once-per-newborn Procedure under the shared `-BABY` subject reference, visible to any FHIR consumer as "this baby was screened twice". Surfaced by the p=2000 US seed=42 5y audit: 13 of 91 `-BABY` subjects (14 %) emitted the hearing screen twice; 13 of 91 emitted the metabolic screen twice. The sibling `PatientProfile` instances share a `patient_id` but are distinct objects, so the Phase 4d attribute-on-patient tracker is unsuitable here. A module-level `_PERINATAL_BASELINE_EMITTED: dict[patient_id, set[snomed]]` tracker in `clinosim/modules/newborn/engine.py` records every once-per-newborn screen that fires in the current `simulate()` cycle; `clinosim/modules/newborn/enricher.py` consults the tracker before appending the Procedure to `record.procedures` and before stashing the sibling `ServiceRequest` / `Specimen` / `DiagnosticReport` workflow payload under `extensions.newborn.metabolic_screen` (the two emit paths stay in lock-step so the FHIR bundle never ships SR / Specimen / DR without an accompanying Procedure). `clinosim.simulator.engine.run_beta` resets the tracker at the top of every call so a second `simulate()` within the same Python process starts from a clean slate; an autouse pytest fixture in `tests/conftest.py` resets it before every test so sibling tests that share a `POP-xxx-BABY` id do not leak state. The `build_hearing_screen_procedure` / `build_metabolic_screen_procedure` helpers stay pure (they still compute the Procedure every time), so the determinism / shape unit tests for those builders are unaffected. Downstream Procedure emit, FHIR shape, Vitamin K / Apgar / bilirubin / CCHD / ophthalmic paths are untouched. MINOR-track CIF change for `-BABY` patients whose shared id previously carried a duplicate screen Procedure (one of the two Procedure entries is now removed); every other cohort member stays byte-identical.
- **Inpatient encounter CIFs no longer truncate `patient.longitudinal_history` at the admit-year snapshot** (Cycle 2 H1 — Issue #1735). `activator.py::activate_patient` built `PatientProfile(longitudinal_history=list(person.longitudinal_history or []))` — the `list(...)` wrapper shallow-copied, so the cached profile for a mid-sim admit froze with whatever years had been advanced by admit time. The `_activate_cached_person` cache keyed on `(person_id, as_of_year)` then re-served that frozen profile for every subsequent same-year outpatient event, and `write_cif` dumped it via `asdict(patient_record)`. For POP-001873 (admit 2025-10-28) 12 of 44 encounter CIFs emitted `longitudinal_history=[2024, 2025]` instead of the full `[2024..2028]`; POP-001119 had 1 of 29 affected after a 2027 inpatient admit. The fix removes the `list(...)` wrapper so `PatientProfile.longitudinal_history` aliases `PersonRecord.longitudinal_history` — subsequent `advance_one_year` appends propagate to every cached profile instance. Zero RNG impact; MINOR-track CIF change limited to encounters whose embedded history was previously truncated. The POP-000460-BABY case (all encounter CIFs `longitudinal_history=[]`) is a SEPARATE bug — the reviewer-deferred I5 (`register_newborn` never calls `initial_snapshot`) — and is tracked for a follow-up fix.
- **Sliding scale insulin removed from the chronic home-medication sampler** (Cycle 2 M3 — Issue #1739). Sliding scale is an INPATIENT-ONLY PRN protocol for DKA / HHS / peri-op hyperglycemia; ADA Standards of Care in Diabetes 2024 §9 explicitly rejects sliding-scale for ambulatory chronic T2DM care. `chronic_medications.yaml::E11.9` carried `{drug: "Sliding scale insulin", probability: 0.4}`, so `_derive_home_medications` sampled it independently per activation; the p=2000 US seed=42 5y audit found 29 of 160 T2DM patients across 1254 encounter CIFs carrying it on their outpatient `current_medications`. The yaml entry is deleted. The inpatient DKA protocol (`diabetic_ketoacidosis.yaml`) legitimately uses sliding scale during admission and is unchanged; chronic home insulin is driven by Phase 4a's `dm_escalate_insulin_e11` event (basal, Insulin glargine) at HbA1c > 10. Per-patient sub-RNG in `_derive_home_medications` means the removal does not cascade across patients: only the 29 affected T2DM patients lose Sliding scale from their med list; every other patient's medication draws stay byte-identical (subsequent E11.9 entries are all `probability: 0.0`, so their outcome is unaffected by the RNG cursor shift). MINOR-track CIF change for those 29 T2DM carriers only; adult non-T2DM cohorts and pediatric cohorts byte-identical.
- **`scripts/wait-pr-ci.sh` no longer declares SUCCESS when the heavy `CI` workflow's child jobs have not yet been populated into `statusCheckRollup`** (tooling self-fix — PR #1734 shipped with Unit + Integration shards still queued because the compliance + DCO + mkdocs jobs completed in ~40 s and the script's "0 pending" exit path then fired before the shards registered). The script gains a `--require-pattern` arg (default `'(?i)Unit tests|Integration tests'`) — SUCCESS is accepted only when at least one rollup check whose name matches the pattern is present AND no non-informational check is pending/non-success. A `headRefOid` guard is also added: if a mid-wait push shifts the PR HEAD, the wait rebases against the new SHA instead of silently resolving against the obsolete rollup. Zero production code / FHIR output change.
- **Newborn hearing + metabolic screen Procedures emit the primary coding under the SNOMED CT system URI, not CPT** (cycle-2 M2 audit finding, mirror of Issue #1701 Phase 4d.2). `build_hearing_screen_procedure` + `build_metabolic_screen_procedure` in `clinosim/modules/newborn/engine.py` persist the SNOMED concept ids `232717001` (AABR newborn hearing screening) and `405058008` (newborn blood spot screening) on `ProcedureRecord.procedure_code` with no CPT or K-code populated. Prior to the fix the FHIR emit path (`clinosim/modules/output/fhir_r4/procedures/procedures.py::_build_procedure`) stamped them under `http://www.ama-assn.org/go/cpt` purely because CPT is the country default for US output (and the K-codes URI on JP output) — a strict US-Core / JP-Core consumer rejects because neither 232717001 nor 405058008 is a CPT 5-digit code. The authoritative fix lives in the CIF layer: `ProcedureRecord` grows a `procedure_system_key: str = ""` field; when a record pins it (e.g. `"snomed-ct"` for the two newborn screens), `_build_procedure` honours it as the primary `coding[0].system` URI, overriding the country default and the Phase 4d.2 CPT-swap inference. The pinned-key path is strictly additive — a record that leaves `procedure_system_key=""` preserves the pre-fix country-default + Phase 4d.2 behaviour byte-for-byte. SNOMED code values themselves are unchanged. Follow-up may attach a CPT secondary coding (e.g. HCPCS V5008 for the hearing screen, LOINC 57700-7 for the metabolic panel) but is out of scope. MINOR-track CIF change for `-BABY` patients only (the two Procedure resources' `coding[0].system` URI differs); adult cohorts byte-identical.
- **C34 lung-cancer CT chest (and sibling cancer surveillance procedures) now fire during a chronic_visit even when the visit's primary disease_id is a non-cancer comorbidity** (Issue #1701 — Phase 4e cycle-2, follow-on to Phase 4e horizontal). `generate_healthcare_calendar` picks a single `primary_code = conditions_with_spec[0][0]` for each chronic_visit event (yaml iteration order of `demographics.yaml::chronic_prevalence`), so a C34 patient who also carries I10 / E78 / M81 lands with primary=I10 (or earlier comorbidity) and the engine passes only I10's chronic_followup spec to the dispatcher — the I10 block has no `procedures:`, so CT 71250 never emits. Surfaced by the p=2000 US seed=42 5y audit: C34 CT fired 0× across 10 patient-years while sibling cancer families (C50 breast → mammography 15/14, C18 colon → colonoscopy 12/17, C16 gastric → EGD 5/7, C22 liver → abd US 10/8) fired at ~70-100 %. `clinosim/simulator/outpatient.py` now unions `procedures:` from EVERY chronic_followup block the patient's `chronic_conditions` qualify for, not just the primary visit's spec; the union is scoped to `visit_type == "chronic_followup"` so screening / pediatric / post-discharge visits that share this dispatcher cannot accidentally fire a survivorship Procedure under a screening-event banner. Dedup remains per-patient per-year via the existing `_phase4d_baseline_procedures_emitted` / `_phase4e_annual_procedures_emitted` / `_phase4f_semi_annual_procedures_emitted` maps keyed by SNOMED, so the C34 CT (and C50 mammography, C18 colonoscopy, C16 EGD, C22 semi-annual abd US) still fire at most once per annual / semi-annual window regardless of how many comorbidity-primary visits the patient has that year. ProcedureRecord construction consumes no draws from the per-encounter `rng`, so cohorts without an unemitted surveillance procedure stay byte-identical; MINOR-track CIF change for cancer-cohort patients whose primary chronic_visits were previously driven by a non-cancer comorbidity (new ProcedureRecord entries appear on their non-cancer-primary chronic visits).
- **Nightly `test-durations-regen` auto-PR now signs its commit** so the DCO / Signed-off-by check passes on arrival without a maintainer rebase + force-push. `.github/workflows/nightly.yml` passes `signoff: true` to `peter-evans/create-pull-request@v8`. PR #1720 was the first nightly to hit the gap — merged manually after rebase; subsequent nightlies are now green without manual intervention. No CIF or FHIR output change.
- **F32 (single-episode depression) and F33 (recurrent depression) are now mutually exclusive on `chronic_conditions`** (Cycle 2 H3 — clinical coherence). Per ICD-10-CM §F30-F39, F33 (recurrent depressive disorder) subsumes F32 (depressive episode, single) by definition: a patient with recurrent episodes is no longer coded as single-episode. The initial-cohort sampler in `clinosim/modules/population/engine.py` draws every entry in `demographics.yaml::chronic_prevalence` under an independent per-code Bernoulli, so adults could land with both F32 (~10-13 % US / ~5 % JP) and F33 (~3-4 % US / ~1-2 % JP) at the same time — a p=2000 US seed=42 5y cohort audit found 2 such patients, both emitted as separate problem-list `Condition` resources. The mid-sim longitudinal `f33_onset` event (`clinosim/locale/shared/longitudinal/event/f33_onset.yaml`, dispatched from `clinosim/modules/longitudinal/engine.py::_apply_pattern`) had the same gap: when it fires on a person already carrying F32 from initial sampling, the pre-existing F32 was retained. A new `clinosim/modules/population/condition_mutex.py::apply_depression_mutex` helper drops F32 in-place whenever F33 is present and is called at both sites — after the chronic-prevalence + augment_sex_bands loops in the sampler, and after the event-dispatch `person.chronic_conditions.append(result.emits_icd)`. The fix is RNG-shape neutral: both Bernoulli draws (sampler path) and the event roll (longitudinal path) still execute; only the resulting condition list is filtered. MINOR-track CIF change for the small subset of adults who previously carried both codes (~2 / 2000 at p=2000 US seed=42); every other cohort member stays byte-identical.
- **Mid-sim-acquired chronic conditions now populate their Markov stage on the same-year snapshot, not one year late** (Issue #1697 — Phase 4b.2.γ, follow-on to Phase 4b.2.β). The longitudinal engine's `_attribute_in_scope` was computed once at the top of each year, so when a Phase 4b.2.β onset event (e.g. c22_onset / c50_onset) fired mid-year and appended a C-code to `person.chronic_conditions`, the matching Markov stage attribute (`liver_cancer_stage_c22` / `breast_cancer_stage_c50`) did not join the dispatch set until the following year — the onset-year `YearSnapshot.chronic_stages` lacked the icd_base key, leaving the Phase 4c cancer-stage integration test with an initial-cohort-only carve-out. `advance_one_year` and `initial_snapshot` now re-evaluate `_attribute_in_scope` + `_select_markov_winners` after the main attribute pass and dispatch any newly in-scope Markov attribute via its initial draw against the same `YearSnapshot`. RNG consumption is strictly additive — attributes already dispatched above don't re-draw and the new initial draws only consume RNG for the icd_base values that were previously missing — so cohorts with zero mid-sim event→Markov acquisitions stay byte-identical. The Phase 4b.2.β carve-out in `tests/integration/test_cancer_stage_in_cif.py::test_cancer_patients_gain_stage_history_across_5y` is reverted (final-snapshot stage assertion now covers all C-code carriers, initial-cohort and mid-sim-acquired alike). MINOR-track CIF change for cohorts with mid-sim onset of any C-code (p=200 seed=42: 3/3 cases); non-affected cohorts byte-identical.
- **JP output of a CPT-only Procedure emits the primary coding under the CPT system URI, not the K-codes URI** (Issue #1701 — Phase 4d.2, follow-on to Phase 4d / 4d.1). `_build_procedure` previously stamped every JP-locale Procedure's primary ``coding[]`` entry under the K-codes system key regardless of the actual code value. When the CIF ``ProcedureRecord`` carried only ``procedure_code_us`` (CPT) with no ``procedure_code_jp`` (K-code) — the Phase 4d emit shape for OSA follow-up (CPAP 99503, polysomnography 95810), and the Phase 4e shape for cancer surveillance (mammography 77067) — a strict JP-Core consumer would see ``{system: ...JP_MedicalProcedure_CS, code: "99503"}`` and reject it because 99503 is not a K-code. The fix: when ``is_jp(country) and not proc_code_jp and proc_code_us and primary_code == proc_code_us``, swap the primary system URI to CPT and suppress the redundant secondary CPT entry. Non-affected cohorts: procedures carrying a real K-code keep their K-codes primary + CPT secondary interop entry byte-identical; US output of CPT-only procedures already used the CPT URI as primary and is unchanged. Phase 4d / 4e CPAP + polysomnography + mammography JP output now coded correctly.
- **Same-day vaccinations merge into one `ENC-VAX-*` encounter instead of one per CVX** (Issue #1700). `clinosim/modules/immunization/enricher.py::_synthesize_vaccination_encounter` previously built the encounter id as `sha256(patient | date | cvx | synth-vax)`, so multi-vaccine well-child visits (ACIP 2mo / 4mo / 6mo / 12-15mo schedules routinely give 3-5 vaccines simultaneously) emitted one `ENC-VAX-*` encounter per CVX — not clinically or administratively plausible. The id is now keyed on `(patient_id, occurrence_date)` only, so all CVX administered on the same calendar day collapse to the single synthesized encounter via the enricher's existing `hosted` dedup set. Each Immunization still gets its own resource with its own `vaccineCode`; only the encounter wrapper merges. (Surfaced by the p=2000 5y audit on POP-000054-BABY carrying two same-day `ENC-VAX-*` encounters at the 2mo well-child visit.) MINOR-track change per the CIF ↔ narrative-CIF consistency contract: `-BABY` + pediatric patients with multi-vaccine same-day visits see their encounter count drop; adult cohorts byte-identical when they never had multi-same-day vaccinations.
- **F10 (alcohol use disorder) + C16 (gastric cancer) chronic patients now receive MAT / adjuvant chemotherapy medications** (partial #1701 — chronic → medication linking). Pre-fix, patients carrying `F10.2x` (alcohol UD) or `C16.x` (gastric cancer) in `chronic_conditions` emitted zero home medications over a 5y sim window because `clinosim/locale/shared/chronic_medications.yaml` had no entries for these ICD families. New F10 block: Naltrexone / Acamprosate / Disulfiram (SAMHSA TIP 49 2020 + 日本アルコール関連障害医学会 2018; MAT penetration ~26 % matching US SAMHSA N-SSATS band). New C16 block: Capecitabine (US first-line) + Tegafur-Gimeracil-Oteracil [S-1] (JP first-line via PMDA) tagged as `drug_class: fluoropyrimidine` so the active-regimen mutex (same guard C18 uses) prevents double 5-FU exposure when the patient is on a FOLFOX-type IV regimen. Chronic → surveillance / encounter-routing gaps (G47.30 sleep apnea CPAP + oncology surveillance paths) remain OUT of scope — tracked under #1701 remainder + #1698 specialty routing. MINOR-track CIF change for F10 / C16 chronic carriers only (new MedicationRequest resources appear in their history); other cohorts byte-identical.
- **Newborn Z38 / P-chapter codes no longer stored as chronic conditions** (Issue #1699). `clinosim/simulator/perinatal.py::_build_newborn_patient` previously appended `Z38.0` (single-liveborn admission dx) + all sampled perinatal yaml entries (P07.x preterm, P22.x RDS, P59.x neonatal jaundice) to the newborn's `PatientProfile.chronic_conditions`, where downstream FHIR Condition emit stamped them as active indefinite problem-list items — clinically wrong (these are one-time episode codes, not persistent chronics). Phase 3.5 adds a new `PatientProfile.perinatal_history: list[ChronicCondition]` field that holds these perinatal-episode codes separately from `chronic_conditions`, and `_sample_newborn_conditions` returns a `(persistent, perinatal)` tuple classified by code prefix (P-chapter + Z38 → perinatal; everything else → chronic). L22 (diaper dermatitis) + L20.9 (atopic dermatitis) remain in `chronic_conditions` since they legitimately persist into infancy. Z38 remains on the delivery `Encounter.diagnosis` via the existing `ClinicalDiagnosis.admission_diagnosis_code` path, so FHIR output preserves the birth lineage without stamping Z38 as a chronic. The newborn's downstream `PersonRecord.chronic_conditions` (derived from `newborn.chronic_conditions` by `register_newborn`) is also cleaned up transitively. (Surfaced by the p=2000 5y audit on POP-000054-BABY carrying `chronic_conditions=[Z38.0, P07.3]` with `onset_date=2023-08-05`.) MINOR-track change per the CIF ↔ narrative-CIF consistency contract: `-BABY` CIF chronic_conditions value changes; adult cohorts stay byte-identical.

### Added

- **Multi-chronic patients now see additional specialty encounters on top of their primary care / internal medicine chronic_followup stream** (Issue #1698 — Phase 1 specialty routing fan-out). A new `clinosim/locale/shared/specialty_routing.yaml` declares (chronic → specialty + cadence) rows: C-codes → `oncology` annual (NCCN survivorship), `I48`/`I50`/`I25` → `cardiology` semi_annual (ACC/AHA stable follow-up), `F32`/`F33`/`F41.1` → `psychiatry` quarterly (APA 2010 / VA-DoD 2022 treatment-phase cadence), `J44` → `pulmonology` annual (GOLD 2024 stable COPD). A new `_specialty_fanout_tick` helper in `clinosim/simulator/outpatient.py` returns one `(specialty, cadence, period_key)` tuple per matching route whose cadence period hasn't been emitted yet for the patient (dedup via `patient._phase1_specialty_visits_emitted: set[(specialty, year, period_slot)]`); the engine's `_run_healthcare_calendar_phase` chronic_followup branch calls the helper after `patient_records.append(opd_record)` and synthesises each tuple as an additional `_simulate_outpatient_visit` routed to the specialty department via `resolve_department`. Multi-cancer-family patients (e.g. C50 + C18 both route to oncology) see ONE oncology visit per year — specialty-level dedup prevents multiplication. Non-affected cohorts (patients with zero routing-table chronics) consume zero additional RNG and stay byte-identical. The 50-bed community-hospital `hospital_operations.yaml` currently staffs `cardiology` + `oncology` as available departments but rolls `psychiatry` + `pulmonology` into `internal_medicine` per the existing design (see rollup block comment at lines 83-90) — Phase 1 preserves this: F32/F33/F41.1 + J44 patients get the additional encounters, just landing on `internal_medicine` dept via the rollup; Phase 2 will revisit with per-hospital staffing variation. Phase 2 also adds stage-gate (CCS I → PCP only vs CCS III → cardio every 6 mo), per-specialty chief-complaint catalog, JP locale split, and `ServiceRequest` / `Encounter.referralRequest` referral emits — all tracked under META #1694. MINOR-track CIF change for every patient carrying any Phase 1 routing-table chronic (new specialty-dept encounters appear on their outpatient stream); every other cohort member stays byte-identical.
- **C22 liver (HCC) abdominal ultrasound now fires per NCCN semi-annual cadence, not annual** (Issue #1701 partial — Phase 4f, follow-on to Phase 4e horizontal). The chronic_followup `procedures:` schema gains a fourth `frequency` value `semi_annual` alongside `every_visit`, `baseline_only`, and `annual`. Dedup is tracked per-patient via a new attribute `_phase4f_semi_annual_procedures_emitted: dict[snomed, set[(year, half)]]` where `half` is 1 for Jan-Jun and 2 for Jul-Dec. `chronic_followup.yaml::C22.procedures` is upgraded from `annual` to `semi_annual` to match NCCN v2.2024 HCC §HCC-G (hepatocellular carcinoma post-dx surveillance imaging). C50/C34/C18/C16 annual surveillance (shipped in Phase 4e / horizontal) is unaffected — the `annual` branch keeps its calendar-year dedup unchanged. MINOR-track CIF change for C22 HCC patients only — follow-up visits in H2 of the same calendar year now carry a second abdominal US ProcedureRecord.
- **Four more cancer families gain NCCN annual surveillance procedures: C34 lung → CT chest (CPT 71250 / SNOMED 169069000), C18 colon → colonoscopy (CPT 45378 / SNOMED 73761001), C16 gastric → EGD (CPT 43235 / SNOMED 76009000), C22 liver (HCC) → abdominal US (CPT 76700 / SNOMED 45036003)** (Issue #1701 partial — Phase 4e horizontal extension; builds on the `annual` frequency landed in the C50 mammography pilot). Pure-yaml additions on `clinosim/locale/shared/chronic_followup.yaml` with no Python changes — the Phase 4e simulator extension (per-patient per-calendar-year `_phase4e_annual_procedures_emitted` tracking) already covers all `annual`-frequency entries. Each procedure fires at most once per patient per calendar year regardless of visit cadence. Clinical basis per family: NCCN v3.2024 NSCLC §FOLL-A (C34), NCCN v3.2024 Colon §COL-E (C18), NCCN v2.2024 Gastric §GAST-D (C16), NCCN v2.2024 HCC §HCC-G (C22). C22 ships as annual; semi-annual cadence per NCCN HCC-G is tracked under #1701 残 as a future `semi_annual` frequency. All four SNOMED codes verified 2026-10-21 via tx.fhir.org $lookup against SCT 20250201 Intl Edition and registered on `procedure_name_snomed.yaml` + the `test_only_verified_snomed_codes` gate (note: SNOMED 1919006 initially suggested for EGD by a shorthand reference actually resolves to "Egyptians" — the correct code is 76009000, caught by the verify-before-adding policy). MINOR-track CIF change for C34/C18/C16/C22 patients only; non-affected cohorts byte-identical.
- **C50 breast cancer follow-up visits now emit an annual mammography Procedure (CPT 77067 / SNOMED 71651007), instead of no imaging surveillance** (Issue #1701 partial — Phase 4e of the chronic → encounter routing retrofit; horizontal extension of the Phase 4d `procedures:` schema). The chronic_followup.yaml `procedures:` schema (added by Phase 4d) gains a third `frequency` value `annual` alongside `every_visit` and `baseline_only`; `clinosim/simulator/outpatient.py` tracks per-patient per-calendar-year emission via `_phase4e_annual_procedures_emitted: dict[snomed, set[year]]` so mammography fires at most once per patient per calendar year regardless of how many follow-up visits a C50 patient has in that year (NCCN v4.2024 Breast Cancer survivorship surveillance). Follow-on cancer families (C34 chest CT, C18 colonoscopy, C16 EGD, C22 abdominal US) are tracked under #1701 残 as pure-yaml horizontal extensions reusing the `annual` frequency. SNOMED 71651007 verified 2026-10-21 via tx.fhir.org $lookup against SCT 20250201 Intl Edition and registered on `procedure_name_snomed.yaml` + the `test_only_verified_snomed_codes` gate. MINOR-track CIF change for C50 patients only; non-C50 cohorts byte-identical.
- **CIF `ProcedureRecord` FHIR emit now attaches a SNOMED CT secondary coding when `procedure_type` matches the verified crosswalk, and translates `CPAP therapy` / `Polysomnography` display text to Japanese on JP output** (Issue #1701 — Phase 4d.1, follow-on to Phase 4d). `clinosim/modules/output/fhir_r4/procedures/procedures.py::_build_procedure` now consults `clinosim/modules/output/fhir_r4/procedures/procedure_name_snomed.yaml` (via `resolve_procedure_snomed`) and appends a `coding` entry under `http://snomed.info/sct` when a match hits — the same crosswalk the inline Order-derived Procedure path has used since PR #1282. For JP output the SNOMED `display` and the primary coding's `display` both route through `_localize_drug_name`, so CPAP (SNOMED 47545007) and Polysomnography (SNOMED 60554003) now show as `CPAP 療法` / `ポリソムノグラフィー` instead of English. Two entries added to `clinosim/locale/shared/drug_names_ja.yaml` (`CPAP therapy` → `CPAP 療法`, `Polysomnography` → `ポリソムノグラフィー`). The JP primary coding system mismatch — Phase 4d emits only CPT codes under the K-codes system key for JP output on OSA follow-up — is NOT addressed here, since the current simulator produces zero G47.30 patients (OSA activation keys on BMI-tier assignment at encounter time, not Layer-1); this is tracked under the Phase 4d.2 heading on META #1694. Non-OSA cohorts are byte-identical because `_build_procedure`'s SNOMED attach is additive on `code.coding[]` and `procedure_type` strings from pre-Phase-4d callers either match the existing crosswalk (same codes PR #1282 pinned) or do not match (no new coding attached). (Issue #1701 Phase 4d.1 — unblocks the deferred Phase 4d FHIR gap.)
- **Patients carrying G47.30 (obstructive sleep apnea) now emit a chronic CPAP therapy Procedure (CPT 99503) at every follow-up visit and a one-time baseline polysomnography Procedure (CPT 95810), instead of nothing** (Issue #1701 partial — Phase 4d of the chronic → encounter routing retrofit). `clinosim/locale/shared/chronic_followup.yaml` gains a new optional `procedures: list[dict]` field per chronic block, with entries carrying `{code, snomed, name_en, name_ja, frequency}` where `frequency` is `every_visit` (chronic ongoing therapy like CPAP) or `baseline_only` (one-time per patient like a baseline sleep study). A new G47.30 block declares CPAP + polysomnography; the outpatient simulator reads the new field at each chronic follow-up visit, appends `ProcedureRecord` instances to the encounter, and tracks per-patient baseline-only emissions so polysomnography fires exactly once across the sim window. The FHIR emit path today codes these Procedures with CPT only, in English display — `_build_procedure` does not yet consult `procedure_name_snomed.yaml` on the CIF `ProcedureRecord` path, so the yaml's `snomed:` (47545007 for CPAP, 60554003 for polysomnography — the latter newly registered) and `name_ja:` fields are plumbed through but dormant in the FHIR output. Wiring SNOMED coding + JP display onto the CIF Procedure emit path is explicitly deferred to Phase 4d.1. No `DeviceRequest` resource is introduced — CPAP as a Procedure uses the existing Procedure emit path. Clinical basis: AASM 2024 Clinical Practice Guidelines on OSA management (Patil SP et al, J Clin Sleep Med). MINOR-track CIF change for G47.30 patients only; non-OSA cohorts byte-identical (chronic blocks without the new `procedures:` field preserve existing behavior).
- **Six cancer families (C16 gastric, C18 colon, C22 liver, C34 lung, C50 breast, C61 prostate) now carry AJCC 8 / BCLC Markov stage ladders instead of a frozen Layer-1 stage** (Issue #1701 partial — oncology stage ladder sub-item; Phase 4c of the longitudinal state-evolution subsystem; horizontal extension of Phase 2 Markov to the six C-code families already carrying regimen entries in `chronic_medications.yaml`). Six new yamls under `clinosim/locale/shared/longitudinal/stage/` (`gastric_cancer_stage_c16.yaml`, `colon_cancer_stage_c18.yaml`, `liver_cancer_stage_c22.yaml`, `lung_cancer_stage_c34.yaml`, `breast_cancer_stage_c50.yaml`, `prostate_cancer_stage_c61.yaml`) register one `AttributeSpec` each with cancer-type-appropriate per-year progression rates — C34 lung fastest (18/12/10 %/yr I→II→III→IV), C61 prostate slowest (5/4/3), C22 liver on BCLC not AJCC (20/18/15/20 across BCLC 0 → A → B → C → D). Terminal stage (AJCC IV / BCLC D) is absorbing; further mortality driven by existing `_condition_reactive_mortality` qx. Clinical basis: AJCC Cancer Staging Manual 8e (Amin et al 2017); NCCN 2024 Guidelines for each site; BCLC 2022 update (Reig et al, J Hepatol 2022); SEER 2024 adjusted survival. MINOR-track CIF change for C16/C18/C22/C34/C50/C61 patients only; non-cancer cohorts byte-identical.
- **HTN patients with SBP > 140 escalate to a third antihypertensive (Hydrochlorothiazide), and dyslipidemia patients with LDL > 160 escalate to high-intensity Rosuvastatin (plus Ezetimibe at LDL > 190), instead of staying on frozen single/dual therapy for 5y** (Issue #1697 — Phase 4b.1 of the longitudinal state-evolution subsystem; follow-on to Phase 4a DM escalation). Two new AR(1) latents land: `clinosim/locale/shared/longitudinal/vitals/sbp_trajectory.yaml` (SBP, I1x adults, phi=0.80 σ=8 target=145 clamp=[90,220]) and `clinosim/locale/shared/longitudinal/labs/ldl_trajectory.yaml` (LDL, E78 adults, phi=0.80 σ=12 target=165 clamp=[60,300]). Three new event yamls under `clinosim/locale/shared/longitudinal/med/`: `htn_escalate_third_agent_i10.yaml` (SBP > 140 → Hydrochlorothiazide, base 0.55/yr), `lipid_escalate_high_intensity_e78.yaml` (LDL > 160 → Rosuvastatin, base 0.40/yr), `lipid_escalate_ezetimibe_e78.yaml` (LDL > 190 → Ezetimibe, base 0.30/yr, independent of the high-intensity switch). Three new entries in `clinosim/locale/shared/chronic_medications.yaml` (Hydrochlorothiazide under I10, Rosuvastatin + Ezetimibe under E78) with `probability: 0.0` so activation sampling never picks them — only the longitudinal escalation path adds them. Clinical basis: ACC-AHA 2017 Hypertension Guideline + JNC 8; ACC-AHA 2018 Cholesterol Guideline + IMPROVE-IT. MINOR-track CIF change for HTN/lipid patients only; non-affected cohorts byte-identical.
- **DM patients with HbA1c > 9.0 escalate to SGLT2i, and > 10.0 to basal insulin, instead of staying on single-agent metformin for 5y** (Issue #1697 — Phase 4a of the longitudinal state-evolution subsystem). The event pattern (Phase 3) is extended with `emits_meds: list[str]` + `fire_marker: str` fields on `EventSpec`, and `clinosim/modules/longitudinal/engine.py` now mutates `PersonRecord.current_medications` directly on fire via a new `clinosim/modules/longitudinal/med_lookup.py` resolver that maps drug names to full `HomeMedication` metadata from `chronic_medications.yaml`. Two new yamls `clinosim/locale/shared/longitudinal/med/dm_escalate_sglt2i_e11.yaml` + `dm_escalate_insulin_e11.yaml` fire at HbA1c thresholds 9.0 % and 10.0 % respectively (gated via `operator: "<="` + `factor: 0.0` modifiers so controlled patients never escalate). Three new entries (Empagliflozin / Dapagliflozin / Insulin glargine) under `E11.9` in `clinosim/locale/shared/chronic_medications.yaml` carry `probability: 0.0` so activation sampling never picks them — only the longitudinal escalation path adds them. Clinical basis: ADA Standards of Care in Diabetes 2024, §9 Figure 9.3 pharmacologic intensification pathway. MINOR-track CIF change for DM patients only; non-DM cohorts byte-identical.
- **Longitudinal state-evolution subsystem (Phase 3 — event pattern + DM complication onset + BMI drift).** Closes the three-pattern architecture introduced by the longitudinal subsystem. New `clinosim.modules.longitudinal.patterns.event` ships the one-shot ICD-onset pattern (`EventSpec` pydantic model + `step` + `EventResult`) with rate modifiers that read same-year AR(1) latents from the just-filled snapshot; the engine's `_apply_pattern` grows an `event` branch that writes `emits_icd` into both `YearSnapshot.new_complications` and `person.chronic_conditions` (idempotent via `one_shot`). Three DM complication yamls live under `clinosim/locale/shared/longitudinal/event/`: `dm_nephropathy_e11_21.yaml` (E11.21, 1.5 %/yr base × 3 at HbA1c > 9.0), `dm_retinopathy_e11_311.yaml` (E11.311, 2.0 %/yr × 4), `dm_neuropathy_e11_42.yaml` (E11.42, 2.0 %/yr × 2.5). Rate parameters calibrated against DCCT/EDIC, UKPDS, Klein Wisconsin Epidemiologic Study, Dyck Rochester Diabetic Neuropathy Study, Pop-Busui ADA 2017. Adult BMI gains per-year AR(1) drift (`clinosim/locale/shared/longitudinal/anthropometry/bmi_drift.yaml`, phi=0.95 σ=0.6 target=26.0 clamp=[13, 70]) seeded from each person's Layer-1 `PatientProfile.bmi` so sim-start continuity is byte-exact; drift calibrated against Rissanen 1991 Int J Obes + Framingham longitudinal tracking. Treatment escalation + `_annual_chronic_onset` adult-chronic migration remain OUT of scope (deferred to Phase 4). See `docs/superpowers/plans/2026-10-20-longitudinal-phase-3-event-bmi.md`. (Closes #1705; partially addresses #1697.)
- **Longitudinal state-evolution subsystem (Phase 2 — Markov stage absorption).** The retired `_disease_progression` aging pass + monolithic `stage_transition.yaml` are replaced by the longitudinal engine's `markov` pattern driving 13 per-family yamls under `clinosim/locale/shared/longitudinal/stage/` (CKD / COPD / heart failure / ischemic heart / dementia / alcoholic liver / fibrotic liver / Parkinson's / atrial fibrillation / multiple sclerosis + three stroke-sequela sub-codes I69.3 / I69.1 / I69 base-fallback). The engine's `advance_one_year` grows a `multiplier_fn` kwarg that threads `_comorbidity_multiplier` as a pre-step scalar on Markov transition probabilities, so comorbidity-interaction rules in `comorbidity_progression_multipliers.yaml` continue to compose. A new longest-prefix selection step in the engine (`_select_markov_winners`) ensures a person carrying `"I69.3"` engages the sub-code attribute rather than the base I69 fallback. The activator's chronic-condition stage-string generation now reads the engine's year-matched snapshot via `_stage_at_year`; `helpers._promote_stroke_sequela_at_discharge` writes the initial mRS stage into the discharge-year `YearSnapshot.chronic_stages`. See the design document at `docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md` §4.2.2 and the Phase 2 plan at `docs/superpowers/plans/2026-10-20-longitudinal-phase-2-markov-stage.md`. (Closes #1696.)
- **Longitudinal state-evolution subsystem (Phase 1 — HbA1c AR(1)).** New `clinosim.modules.longitudinal` package introduces a year-indexed trajectory engine that composes a small set of math patterns (AR(1) continuous, Markov transition, event firing) against per-attribute yaml declarations under `clinosim/locale/shared/longitudinal/`. One `YearSnapshot` is written to `PersonRecord.longitudinal_history` per sim year per alive person; per-encounter emit reads the year-matched snapshot via `state_at(person, when)` so lab / stage / medication values evolve across sim time instead of being frozen at the Layer-1 generation point. Phase 1 ships the engine (`YearSnapshot`, AR(1) pattern, loader + DAG topological sort, `advance_one_year` / `state_at` / `initial_snapshot`) plus the first attribute (HbA1c, AR(1), E11 / E10 adults). Phase 2 and 3 (Markov stage progression; event-firing complication onset + treatment escalation + BMI drift) are scheduled under META #1694 as separate follow-up releases. See the design document at `docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md`. (Closes #1695.)

### Changed

- **Adult BMI now drifts year-over-year through the longitudinal engine.** Previously `PatientProfile.bmi` was a single scalar set at Layer-1 generation and frozen for the whole sim window — a 32 BMI person at sim-start would be 32 at year 5 even with weight-change epidemiology-worthy drift. Phase 3 adds year-indexed `YearSnapshot.continuous["bmi"]` entries driven by the new `bmi_drift.yaml`. The CIF-emit `patient.bmi` field stays at the Layer-1 anchor in Phase 3 for schema stability; downstream readers that want time-varying BMI (metabolic complications, OSA risk, NAFLD progression) read from the engine via `state_at(person, when).continuous["bmi"]`. Phase 4 may migrate `clinosim/modules/metabolic/engine.py` per-encounter readers to pick up the drift. MINOR-track change per the CIF ↔ narrative-CIF consistency contract: adult cohort CIF ↔ narrative-CIF consistency NOT broken (patient.bmi is unchanged). Deviations surface only when a Phase 4 reader migrates. (Part of #1705.)
- **Chronic disease stage advancement now lives in the longitudinal engine, not the aging pass.** `_comorbidity_multiplier` is wired as the engine's `multiplier_fn` so comorbidity rules continue to scale per-year transition probabilities. `PersonRecord.disease_stages: dict[str, str]` and `PersonRecord.disease_stage_history: dict[str, dict[int, str]]` fields are retired — the Markov engine is now the single source of truth; readers (activator stage-string generation, `helpers.py` stroke-sequela setter, `_comorbidity_multiplier` prior-year lookup) all read via `state_at(person, when).chronic_stages[icd_base]`. `clinosim/locale/shared/stage_transition.yaml` + `clinosim/locale/loader.py::load_stage_transition` are deleted. MINOR-track change per the CIF ↔ narrative-CIF consistency contract: every patient carrying any of {N18, J44, I50, I25, F00, K70, K74, G20, I48, G35, I69.x} chronic conditions sees stage trajectory changes; non-stage-tracked patients see cursor-shift-only byte changes. **F32 / F33 / F41.1 psychiatric severity bands are deferred to Phase 3 AR(1)** (per spec §12) and so are NOT engine-owned in Phase 2. The activator now samples their stage via `_generate_stage` using the same `F32_STAGE_WEIGHTS` / `F41_1_STAGE_WEIGHTS` as the retired `_INITIAL_STAGE_SAMPLERS` entries, so the cohort-level stage distribution is unchanged; individual F32 / F33 / F41.1 patients may land on different specific stage strings because the RNG stream shifted from the aging-pass seed to the activator seed. Downstream readers should regenerate narrative CIF for F32 / F33 / F41.1 patients to re-pair with the new structured values. (Part of #1696.)
- **HbA1c is now a first-class clinical primitive, replacing the `glycemic_control` proxy.** The retired `PersonRecord.glycemic_trajectory: dict[int, float]`, `_advance_glycemic_trajectory` aging pass, `_glycemic_control_at_year` activator helper, and `load_glycemic_trajectory` locale loader have all been removed; `clinosim/locale/shared/glycemic_trajectory.yaml` is deleted. The physiology engine's HbA1c emit (`derive_lab_values`) now reads the AR(1) latent from the longitudinal subsystem and applies a per-encounter measurement-noise overlay (σ 0.20 % per the yaml); the activator's E11 / E10 stage-string generation reads the same latent at the encounter year. AR(1) parameters are literature-calibrated against DCCT/EDIC, ADVANCE, Wu 2023 meta-analysis (full citations in `hba1c_trajectory.yaml::source`). The `hba1c_from_glycemic_control` helper + `state.glycemic_control` field are retained as the transient protocol-override hook for disease protocols that force a specific metabolic context (e.g. DKA at `simulator/inpatient.py:627`). `ChronicCondition.glycemic_control` is retained as a dead field for pickled-fixture backward compatibility; the activator no longer populates it. MINOR-track change per the CIF ↔ narrative-CIF consistency contract: every patient's bytes shift (DM patients see substantive HbA1c trajectory value changes; non-DM patients see cursor-shift-only byte changes with no semantic content change). (Part of #1695.)

### Fixed

- **ED chief_complaint "Chemical exposure at workplace" no longer fires on office / student / retired patients.** Workplace-specific ED CCs (`chemical_exposure`, `crush_injury_hand`, `industrial_burn_severe`, `fall_from_height`, `electrical_injury`, `eye_foreign_body`) in `clinosim/modules/encounter/reference_data/` carry "at workplace" / "work-related" text and are only coherent on occupations whose workplace exposes the person to the hazard. The ED dispatcher multiplied each candidate's base probability by an `occupation_risk_multipliers` entry from `demographics.yaml`, falling back to `ED_OCCUPATION_MISMATCH_FALLBACK = 0.05` for occupations not listed — so office / student / retired / unemployed / homemaker patients still picked a workplace-exposure CC at 5 % of the base rate, which is semantically wrong (an office worker's ED visit for "chemical exposure at workplace" is not plausible). Fallback is now `0.0` — the occupation whitelist in `demographics.yaml::occupation_risk_multipliers` becomes authoritative. When a slot picks a non-whitelist occupation, the workplace CC's weight drops to zero and the slot re-selects a non-work-related CC instead. (Surfaced by the p=2000 5y audit's LOW finding on POP-000246, 42M, `occupation=office`, carrying a `chief_complaint="Chemical exposure at workplace"` ED visit.) MINOR-track change per the CIF ↔ narrative-CIF consistency contract: some patients' ED-visit CC / associated orders / documents change value for cohorts containing office-like-occupation patients with ED visits.
- **SSRI + SNRI concurrent prescription — serotonin-syndrome CPOE gate.** The chronic-medication sampler for depression (F32), bipolar depression (F31) and generalized anxiety (F41.1) draws SSRI and SNRI candidates with independent probabilities, so a GAD-7-severe or PHQ-9-severe patient could end up with Sertraline + Duloxetine (or any SSRI × SNRI pair) in `current_medications` at the same time. Chronic SSRI + SNRI co-prescription is not standard of care — both mechanisms raise 5-HT availability, so the pair compounds serotonin-syndrome risk without evidence of additive efficacy. APA 2010 / VA-DoD 2022 depression guidelines recommend switching (with washout) rather than combining; augmentation uses an atypical (Mirtazapine, Bupropion) or a non-serotonergic adjunct. New `ssri-plus-snri` rule in `drug_safety/reference_data/contraindications.yaml` (severity=major) now fires at the activator CPOE-gate so the second serotonergic candidate is dropped (SSRI stays as first-line; SNRI is skipped). `drug_classes.yaml` gains the `snri`, `benzodiazepine`, `anxiolytic` and `atypical_antidepressant` classes along with mappings for Escitalopram, Fluoxetine, Paroxetine (SSRI); Duloxetine, Venlafaxine (SNRI); Mirtazapine (atypical); Lorazepam, Alprazolam, Diazepam, Clonazepam (BZD) — the BZD mappings are future-rule scaffolding and no BZD-related rule fires in this PR, so SSRI/SNRI + BZD short-term augmentation stays allowed per APA 2010 / NICE CG113 guidance. (Surfaced by the p=2000 5y audit's 🔴 HIGH finding on POP-000601, 21M, GAD-7 severe, carrying Sertraline + Duloxetine + Alprazolam.) MINOR-track change per the CIF ↔ narrative-CIF consistency contract: `current_medications` and `baseline_chronic_medications` for F32 / F31 / F41.1 patients that previously carried both an SSRI and an SNRI now drop the SNRI, so the narrative CIF for these patients must be regenerated.
- **Mid-sim-born `-BABY` CIF profile — 2-year-olds no longer carry newborn body dimensions.** `perinatal._build_newborn_patient` initialises every `-BABY` `PatientProfile` with the delivery-day scalars `age=0 / height_cm=50 / weight_kg=3.2 / bmi=12.8`, and nothing advances those stored values as sim time moves forward. A baby born in sim year 1 and audited at sim year 5 was still carrying the newborn snapshot in CIF even though the per-encounter FHIR anthropometric emit already walks the growth chart by age-at-encounter — direct consumers of the CIF JSON therefore saw `age=0 h=50 w=3.2 bmi=12.8` for a 2-year-old. CIF-write-time now patches `-BABY` profiles with the growth-chart p50 at `metadata.snapshot_date`, keyed by locale (CDC for US, MHLW / MEXT for JP). Scope is `patient_id` ending in `-BABY` only: non-BABY patients (adults, pre-sim pediatric sampled at generation time with per-patient variability) stay byte-identical. Verified on a p=500 US seed=42 5y cohort — 27 / 27 `-BABY` records now carry age-matched medians, 421 adults verified byte-identical against pre-fix. (Surfaced by the p=2000 5y audit's CRITICAL finding on POP-000054-BABY carrying `age=0 h=50 w=3.2` 2 years after delivery.) MINOR-track change per the CIF ↔ narrative-CIF consistency contract: `-BABY` CIF values change, adult cohorts stay fingerprint-stable.
- **Pediatric Layer-1 / Layer-2 anthropometry — 4-year-olds no longer land on adult-sized bodies.** The population generator sampled BMI from the adult-only `physiology.bmi` distribution (US male ≈ 26, female ≈ 25.5) and the patient activator sampled height from the adult-only `physiology.height_cm` distribution (170 / 157.5 cm) for every age, including pediatric persons. A 4-year-old would therefore end up with a stored profile of ~170 cm / ~98 kg / BMI 34 — physically impossible. Pediatric persons (`age < adult_path_min_age_years`, 18) now sample BMI and height from the per-age growth-chart medians already in `locale/shared/anthropometric_reference.yaml` (CDC for US, MHLW / MEXT for JP). RNG shape is preserved (one `rng.normal` draw per quantity, same as the adult branch), so adult cohorts are byte-identical; pediatric cohorts regenerate with realistic body dimensions. (Surfaced by the p=10k 5y audit on POP-000453, a 4-year-old carrying `height_cm=169.2 / weight_kg=98.0 / bmi=34.2`.) MINOR-track change: pediatric CIF ↔ narrative-CIF consistency is intentionally broken, so a fresh `narrate` run is required for cohorts containing pediatric persons.

## [0.6.5] - 2026-09-28

### Fixed

- **Windows JP (`cp932`) portability — `pip install clinosim` now works on Japanese-locale Windows** (Issue #1556, PR #1557). Every text-mode `open(...)`, `Path.open(...)`, `Path.read_text(...)`, and `Path.write_text(...)` in `clinosim/` now specifies `encoding="utf-8"` explicitly. Previously, Windows-JP users hit `UnicodeDecodeError: 'cp932' codec can't decode byte 0x88...` at import time (`clinosim.determinism` loading `determinism.yaml`) because Python's `locale.getpreferredencoding()` returns `cp932` on Windows JP but every YAML / JSON / prompt / markdown file in this repo is UTF-8 with non-ASCII Japanese content. 67 + 6 = 73 callsites patched across 50 files. A follow-up non-encoding Windows portability sweep (`os.fork`, `SIGKILL`, `fcntl`, `multiprocessing.set_start_method("fork")`, `shell=True`, `os.symlink`, hardcoded `/tmp/`, `os.environ["HOME"]`, colon-in-filename traps, non-safe atomic writes) turned up zero remaining POSIX-only or locale-dependent idioms in the shipped package. macOS / Linux behaviour unchanged (encoding was already implicitly UTF-8 there).

### Changed

- **`pyproject.toml`: dropped the `"License :: OSI Approved :: MIT License"` classifier** (PR #1554). PEP 639 / PyPI's newer SPDX-aware metadata pipeline rejects a wheel that carries both a SPDX `license = "MIT"` field and the equivalent classifier. Authoritative license source stays `license = "MIT"` + the top-level `LICENSE` file.
- **`.github/workflows/release.yml`: PyPI publish now uses Trusted Publishing / OIDC** (PR #1555). Replaced the commented-out placeholder with a live `pypa/gh-action-pypi-publish@release/v1` step. The `release:` job now runs in the `release` environment and holds `id-token: write` so the OIDC token audience matches the publisher registered at <https://pypi.org/manage/project/clinosim/settings/publishing/>. No long-lived PyPI token in this repo; the OIDC token is exchanged for a short-lived upload credential at publish time. Starting with this release, `git push origin vX.Y.Z` publishes both the GitHub Release *and* the PyPI upload with no manual `twine upload`.

### Docs

- **Post-v0.6.4 doc/code drift fix** (PR #1552). `AGENTS.md` no longer claims "v0.6.0 scope complete, awaiting user Go for tag" — v0.6.4 has shipped since 2026-09-26, and the CHANGELOG range is updated to `v0.3 → v0.6.4`. `docs/clinical_documents.{md,ja.md}` document-scope section rewritten to reflect the actual per-country registry (`specs_for_country()`): **US emits 13 doc types**, **JP emits 18** (the previous claim of "eight document types" only covered the physician-inpatient tier and omitted every nursing / outpatient / ED / JP-CLINS-workflow doc type wired end-to-end since v0.5.x). Progress Note is no longer reserved for "Tier C opt-in" — it is emitted end-to-end via the `narrative_seed_bundle` strategy. `docs/clinical_documents.{md,ja.md}` also gain a release-asset version-id convention note (`template/` vs `template + llm-polished/`).
- **InterSystems affiliation added** (PR #1553). `README.md` / `README.ja.md` gain a one-line attribution+disclaimer banner under the badge row ("Developed at InterSystems · Not an official InterSystems product") and a new `## Affiliation` / `## 所属について` section right before `## License`. `CITATION.cff` gains `Okuyama, Tomo` as a named author with `affiliation: InterSystems` alongside the existing "clinosim contributors" collective entry, and its `version` + `date-released` fields catch up from `0.5.0` (2026-08-28) to `0.6.4` (2026-09-26). Repo description on GitHub gains `"Built at InterSystems."` suffix and topics list adds `intersystems`.

### Verified

- **PyPI publish smoke test on fresh Ubuntu 24.04 (t4g.small ARM64 EC2)** — `pip install clinosim` + `clinosim simulate --country US --population 10 --seed 42 --output ./out --format fhir-r4` produced the expected 27-file FHIR R4 Bulk export. Sanity check on the wheel: `unzip -l dist/clinosim-*.whl | grep -c yaml` returned `271` YAML data files bundled — no `hatchling`/`hatch_build` misconfiguration.

## [0.6.4] - 2026-09-26

### Changed

- **Phase 1d unified-i18n migration continued (2026-09-26, Phases 1d-64 through 1d-81)** — 18 further PRs (#1528–#1547) closing the "add a new locale = zero code change" contract on the last emit sites + resolving the JA LLM narrative EN-leak class surfaced by the H100 p=300 vLLM audit.
- **Phase 1d-67 → 1d-73 (2026-09-26 late)** — 8 template-side i18n fixes surfaced by the p=10000 manual narrative review across all 29 doc types (16 JP + 12 US):
  - **operative_note approach dedup** (Phase 1d-67, 1d-78) — the composer appended `" approach"` / `"アプローチにて"` even when the localized approach text already contained that word. Detection widened from `endswith` to substring so `laparoscopic approach with 4-port technique` no longer collapses into `…technique approach approach` / `…techniqueアプローチにて`.
  - **US `ed_note` disposition triage scale** (Phase 1d-68) — the fallback template hard-coded `JTAS level {level}` for both locales. EN now emits `ESI level {level}` to match the standard US ED triage scale.
  - **UCUM special-unit brackets in prose** (Phase 1d-69) — `_format_lab_unit_for_prose` now strips `[Hg]` / `[H2O]` / `[in_i]` alongside `{annotation}` so blood-gas labs read `PaCO2 46.4 mmHg` rather than `PaCO2 46.4 mm[Hg]`.
  - **`risk_assessments` sentence separator** (Phase 1d-70) — EN output was `low.Fall (…): moderate.` with no space between sentences. Now joins with `list_sep.period_space` (`. ` in EN / `。` in JA).
  - **Staff-name role suffix drop** (Phase 1d-71) — `_resolve_staff_name` no longer appends a role suffix ("看護師" / "(physician)"); every outer template already declares the role indicator so the composed line read the role twice ("担当看護師: 田川 智美 看護師").
  - **Complication localize in death_cert / dds** (Phase 1d-72) — `_build_dc_contributing_conditions` and `_build_dds_complications_and_comorbidities` now route complication tokens through `_localize_complication` so JA emits 「水頭症」/「尿路性敗血症」etc. and EN keeps canonical yaml casing (`requiring NIV`) instead of the lowercase slug fallback.
  - **Discharge-hold reason as noun phrase** (Phase 1d-73) — `_discharge_protocol_hold_reason_{en,ja}` no longer emit a verb prefix so the composed line reads `- Furosemide was held during this admission because of heart failure exacerbation discharge protocol.` instead of the double-verb `…because of held per…` (EN) / `…保留のため…保留` (JA).
- **Phase 1d-74 icd-10 ↔ icd-10-cm sibling display fallback** — reciprocal `_SYSTEM_LOOKUP_SIBLINGS` entries between `icd-10` / `icd-10-mhlw` / `icd-10-cm` in `clinosim/codes/loader.py`. Lookup misses in one system fall through to the sibling, so SDOH-derived chronic Conditions authored in ICD-10-CM (F17.210 nicotine dependence, E66.3 overweight, F10.20 alcohol dependence) resolve to their JA displays under JP's `icd-10-mhlw` context, and JP-only chronic roots (E79, H26, K59) resolve under US's `icd-10-cm` context. Display-only fallback — each system keeps its own canonical URI.
- **Phase 1d-75 → 1d-77 (LLM prompt + context review)** —
  - **`narrative_seed_bundle.yaml` v22 → v25 across both locales.** v23 (Phase 1d-75) closed two P1 defects: EN bundle system-prompt frame `"in a Japanese hospital"` → `"in a US hospital"` (the JP-only-era leftover was silently biasing US narratives), and both files now carve out an explicit Markdown-restriction exception for section headings prescribed under "Per document_type" (admission_hp A&P). v24 (Phase 1d-76) grounded the outpatient_soap subjective (removed the "prior visit" comparison instruction — no `prior_visit_summary` context key exists) and the ed_note assessment (differential considerations must be grounded in chief_complaint + PMH + labs, not invented). v25 (Phase 1d-79) localized the JA-only neonatal admission_hp block (`pass` → 「合格」 for CCHD screen result; `pathway` → 「クリニカルパス」 for newborn nursery LOS).
  - **`_build_extra_context` pre-localization** (Phase 1d-77) — `complications_during_stay` now routes English slugs through `_localize_complication` (JA gets 「気胸」etc.) and ICD codes through `codes.lookup` on the target-locale diagnosis system (JP → `icd-10-mhlw` → 「急性腎不全、詳細不明」). Matches the template-path fix in Phase 1d-72.
- **Phase 1d-79 → 1d-81 (LLM output EN-leak fixes)** — closes 7 EN-leak patterns surfaced by the H100 p=300 vLLM manual review (1662 JP + 1677 US docs, 0 fallback):
  - **UCUM `mm[Hg]` / `{INR}` / `[pH]` in labs context** — `_render_abnormal_labs` and `_render_lab_carry_forward` now apply `_format_lab_unit_for_prose` before injection.
  - **`in_hospital_new_diagnoses` locale-aware format** — `f"入院{N}日目に{disease}"` for JA, EN preserved.
  - **`stay_progress` phase names localized** — `_stay_phase` accepts `lang` and returns 「急性期」/「安定期」/「退院準備期」/「退院日」/「単日受診」 for JA; outer format also localized.
  - **`hospital-day N onset` phrase** — JA emits 「入院N日目発症」in `complications_during_stay`.
  - **Bundle prompt neonatal `pass` / `pathway`** — Japanese equivalents `合格` / `クリニカルパス`.
  - **Template `1 shift 毎に` / `毎 shift`** — respiratory-care and NIHSS-stroke care_plan JA strings now use「勤務帯ごとに」(Phases 1d-79 and 1d-81).
  - **pH-pH lab dedupe** (Phase 1d-80, 1d-81) — when the stripped unit collapses to the same string as the lab_name (real case: pH lab with UCUM `[pH]` → strips to `pH` → visible `pH 7.11 pH [L]` dup), the unit is dropped. Applied at three lab-render callsites (progress_note notable_labs, outpatient-fallback observations, ed_workup abnormal-labs).
- **Nightly `test-durations-regen` graceful fallback** (Issue #1500) — `.github/workflows/nightly.yml`: `continue-on-error: true` on the create-PR step + WARN notice + `.test_durations` artifact upload. Nightly job stops going red on the expected permission gap; once the repo setting `Settings → Actions → General → Workflow permissions → Allow GitHub Actions to create and approve pull requests` is toggled ON (owner action), the fallback steps auto-skip.
- **Phase 1d unified-i18n migration (from 2026-09-25, Phases 1d-40 through 1d-63)** — 24 PRs (#1505-#1527) advancing the "add a new locale = zero code change" contract across the narrative pipeline + FHIR emit modules. All phases verified byte-identical to pre-refactor output; CIF ↔ narrative-CIF consistency preserved.
- **`if is_ja:` bindings eliminated** — `template_generator.py`: **37 → 0** runtime bindings (100% removed). `replacement_strategy.py`: **6 → 0** runtime bindings. Remaining `is_ja` mentions are docstring/comment references to the historical pattern.
- **Phrase catalog expanded** — added `safety_skips`, `safety_skips_prompt`, `chronic_assessment`, `checkup_lab_results`, `immunization_fhir`, `microbiology_fhir`, `diagnostic_report_fhir`, `imaging_report_fhir`, `care_team_fhir`, `allergy_intolerance_fhir`, `family_history_fhir`, `referral_fhir` sections in `narrative_phrases.yaml` (~130 keys total).
- **Label catalog expanded** — added `soap_label`, `mb_container_text`, `care_team_role_display`, `allergy_jfagy_display`, `lab_trend_direction` sections in `narrative_labels.yaml` (24 keys); newborn / op_note / procedure-note label sections consolidated.
- **Data-side helper `pick_localized_field(source, base, lang, fallback)`** added to `clinosim.modules._shared` (Phase 1d-53). Encodes the CIF field-slot convention `<base>_<lang>` + bare-slot fallback so callers stop hand-rolling `_o(rec, "X_ja") if lang == "ja" else _o(rec, "X")` branches. Applied at 5 sites (diagnostic_report, encounter, service_request, imaging_report, clinical_impression).
- **Structural-dispatch predicate `uses_jp_clins_profile(lang)`** promoted to `clinosim.modules._shared` (Phase 1d-60). Semantic separator between "display language" and "regulatory profile family" — today equivalent to `lang == "ja"` but future locales that need a non-JP-CLINS profile can flip the predicate in one place instead of surgically at each JP-CLINS builder-dispatch / identifier-URI-pin site.
- **Lang-aware localizer wrappers** — `localize_drug_name(name, lang)` (`output/fhir_r4/lib/localization.py`), `localize_lab_name(name, lang)` / `localize_oxygen_device(device, lang)` (`document/narrative/replacement_strategy.py`). Each is a no-op when the target locale has no lookup table (today: any `lang != "ja"`), so ~15 callsites across `template_generator.py` / `replacement_strategy.py` / FHIR emitters drop the outer `if lang == "ja":` guard.
- **Module-level JA/EN constants deleted** — `_SOAP_JA/EN`, `_CARE_TEAM_CATEGORY_JA/EN`, `_IMAGING_REPORT_TITLE_JA/EN`, `_LP29684_5_DISPLAY_JA/EN`, `_JP_DR_RADIOLOGY_{CATEGORY,REPORT}_DISPLAY_{JA,EN}`, `_RP_GOALS_FALLBACK_JA/EN`, `_RP_POLICY_FALLBACK_JA/EN`, `_TREND_LABEL_JA/EN`, `_JFAGY_GENERIC_BY_CATEGORY` display slots — all lifted into YAML.
- **Vulture whitelist** — added `assessment_ja` to `.vulture-whitelist.py` for the `OutpatientSoapTemplate` Pydantic field (Phase 1d-40 co-fix, unblocked master CI).
- **Nightly cohort byte-diff canary** — downgraded from `::error` + `exit 1` to `::warning` + `exit 0` in `.github/workflows/nightly.yml` (2026-09-25). Per-file diff visibility retained; upstream Issue #1499 tracks a governance follow-up.
- **Audit `basedOn` coverage check** — excluded non-order-driven LAB Observations (`mb-org-*`, `mb-sus-*`, `blood-abo-*`, `blood-rh-*`) via canonical registry `NON_ORDER_DRIVEN_LAB_OBS_ID_PREFIXES` in `output/fhir_r4/labs/service_request.py`. Replaces hard-coded audit-side exclusion with a single-source-of-truth registry.

### Docs

- **`AGENTS.md` JP-localization guidance** updated to point at `localize_drug_name(name, lang)` / `localize_lab_name(name, lang)` / `localize_oxygen_device(device, lang)` as the unified lang-aware entry points (Phase 1d-63).
- **`clinosim/modules/document/narrative/README(.ja).md`** — `_resolve_staff_name` signature corrected (`is_ja` → `lang`), removed stale `_fall_ja` reference, added the lang-aware localizer wrapper block (Phase 1d-63).
- **`docs/design-guides/fhir-data-generation-logic(.ja).md`** — drug/procedure name guidance updated with the `localize_drug_name(name, lang)` wrapper (Phase 1d-63).
- **`docs/design-notes/2026-07-06-fix-point-registry.md`** — FP-UNIFY-3 "residual `lang=="ja"`" note extended with a Phase 1d follow-up pointer showing that the two deferred sites (`_CARE_TEAM_CATEGORY_JA/EN` dispatch and `findings_text_ja` selector) were subsequently migrated (Phase 1d-53 / 1d-57).
- **`clinosim/modules/output/fhir_r4/encounters/README(.ja).md`** — CareTeam scope contract line updated (`_CARE_TEAM_CATEGORY_EN` / `_JA` → `care_team_fhir.category_display` YAML key).

### Verified

- **Post-Phase-1d-81 full-corpus sweep** of the p=10000 s=500 JP template narrative (80,248 docs) confirms 0 hits for every previously-detected EN leak: `mm[Hg]`, `{INR}`, `hospital day N`, `stabilisation phase`, `acute phase`, `pathway`, `1 shift`, `毎 shift`, `pH pH`, F17.210/E66.3/H26/K59/E79 raw code.

## [0.6.3] - 2026-09-21

### Added

- **Length-truncation retry for bundle-strategy narrate** in `clinosim/modules/document/narrative/replacement_strategy.py`. When a `template_seed_bundle` LLM response comes back with `finish_reason="length"` (max_tokens ceiling hit → JSON truncated mid-string), the strategy now re-issues the same prompt once with an expanded `max_tokens` derived from the remaining `_BUNDLE_RETRY_MAX_MODEL_LEN` budget (default 32768, matching the recommended vLLM `--max-model-len`). If the retry parses cleanly the bundle path continues without per-section fallback; the safety-net per-section retry remains for genuine parse errors or the degenerate "prompt fills context" case. `LLMResponse.finish_reason` is now forwarded end-to-end from `ProviderResponse.metadata` (previously dropped during the `_complete_with_retry` conversion). Two new unit tests cover the retry-success path and the double-truncation degenerate case.

### Changed

- **Bundle-strategy `max_tokens` raised 3500 → 8000** in both `clinosim/modules/llm_service/prompts/ja/narrative_seed_bundle.yaml` and `clinosim/modules/llm_service/prompts/en/narrative_seed_bundle.yaml`. The old 3500 ceiling truncated a small number of `discharge_summary` edge-case patients whose LLM bundle output naturally ran longer, forcing a per-section fallback (or, at the earlier 300s HTTP timeout, a template fallback). The new 8000 ceiling is calibrated against a paired vLLM `--max-model-len 32768` and `timeout_seconds: 1200` so the entire bundle can complete in one call even for the most verbose patient. Empirically verified: US p=10000 s=3532 produced 59,004 documents with zero length truncations, zero JSON parse fallbacks, and zero HTTP timeouts (see `verify/EMPIRICAL_RESULTS.md`, "Boot 11-13" section).
- **`clinosim/config/llm_service.sakura.yaml` inline comment updated** to reference the new `max_tokens=8000` bundle default (was documenting a stale 2000 value from a pre-bundle prototype).
- **`verify/OPTIMIZATION_STRATEGY.md` prefaced with an "Outcome" section** documenting how the Boot 11-13 empirical work reversed several Phase 2 pre-boot recommendations (max_tokens and max-model-len were *increased*, not decreased, and combining the bumps with `guided_json` + client-side length-retry achieved structural fallback = 0 without requiring the Phase 3 selective per-doc-type block).

## [0.6.2] - 2026-09-15

### Fixed

- **LLM chronic-condition ICD label hallucination fixed by resolving display at context-build time** (#1446, closes #1445). The LLM narrative pipeline (vLLM + Qwen3.8-27B-FP8) had received `chronic_conditions` payload as bare codes with no paired display, and the model resolved the label from parametric memory — sometimes wrong. On the H100 p=100 verify 3 US narrative docs rendered `G20` (Parkinson's disease) as "glaucoma" (correctly H40), which silently disconnected the patient's antiparkinson medication (Levodopa/Carbidopa) from its indication. Fix: `_render_chronic_list` in `narrative/replacement_strategy.py` now resolves the display via `clinosim.codes.lookup(system, code, lang)` when the entry carries a `system` field, rendering as `"<display> (<code>) (<stage>, <severity>)"`; entries without `system` (legacy CIFs) pass through unchanged, and unresolved codes fall back to code-echo without emitting a redundant `"CODE (CODE)"` string. `narrative_seed_bundle.yaml` (both EN + JA) bumped to v22 with a new Rule 3 VERBATIM COPY sub-clause on ICD-coded conditions: the paired display is authoritative; the LLM MUST NOT resolve labels from parametric memory. Verified on a fresh H100 narrate: G20 → "Parkinson disease" (0 "glaucoma" hits across p=100 seed=400 + seed=401 US cohorts); E11 / M17 / F32 / J44 / N18 / I10 now emit their full ICD-10-CM labels ("Osteoarthritis of knee", "Depressive episode", "Chronic obstructive pulmonary disease", etc.) instead of the pre-fix generic simplifications. Narrative-CIF drift; would qualify as MINOR under the strict policy but bundled into this release per maintainer sign-off.
- **`Encounter.period.end` clamp + `dischargeDisposition` flip when past `Patient.deceasedDateTime`** (#1443, closes #1442). `_drop_entries_after_death` (`clinosim/modules/output/fhir_r4/__init__.py`) gated Encounter on `period.start` only per the pre-existing #1219 reasoning (in-hospital deaths legitimately overshoot dod for `disp=exp`), which fails for `disp=home` inpatient stays whose LOS-driven discharge date happens to land after the actuarial `natural_death` date — the sim then emitted a live "home" discharge on a day the patient was already dead. Observed on p=10000 s=362: US 1 / JP 2 cases with `period.end` 6-18 days past dod. Fix mirrors the sibling Coverage branch (#1278): clamp `period.end` down to dod, flip a non-exp `dischargeDisposition` to `exp`. Encounters already at `disp=exp` keep their code untouched but still get the clamp so strict datetime consumers see a consistent timeline. FHIR emit-only, CIF unchanged (PATCH).
- **`Patient.deceasedDateTime` expands to end-of-day for date-only inputs** (#1441, closes #1440). `clinosim/modules/output/fhir_r4/demographics/patient.py` previously forwarded `date_of_death` via `str(_dod)`, so a `date`-only value emitted as bare `YYYY-MM-DD`. Strict-mode FHIR consumers expand the missing time to `T00:00:00`, and every same-day intra-day event after 00:00 (encounter discharge, post-mortem Condition record) then looks post-mortem under a strict datetime compare. Observed on p=10000 s=361: 1 JP case (`Condition.recordedDate 2026-09-01T00:42+09` vs `deceasedDateTime 2026-09-01`). New helper `to_fhir_deceased_datetime(value, country)` in `fhir_r4/lib/common.py` expands date-only values to `T23:59:59{TZ}` (JP → `+09:00`, other → `Z`) and passes full datetime inputs through unchanged. Internal after-death entry gate is unaffected (already compares by calendar-date prefix). FHIR emit-only, CIF unchanged (PATCH).
- **Nursing / ADL / intake-output Observations emit with encounter-anchored time** (#1439, closes #1437). Barthel / Braden / Morse / intake-total / urine-output / output-total Observation records in `clinosim/modules/output/fhir_r4/procedures/nursing.py` forwarded the CIF `date`-only field through `to_fhir_datetime`, which returned the plain `YYYY-MM-DD` string. FHIR-consuming exporters expand this to `T00:00:00`, so every day-0 assessment landed at midnight of the admission date — before the encounter's actual `period.start` for any admission dispatched later in the day. Observed on p=10000 s=360: US 3,288 / JP 3,894 Observations across the six categories, all violating `Observation.effectiveDateTime >= Encounter.period.start`. New emit-time helper `_resolve_assessment_effective(assessment_date, encounters)` combines the assessment date with the encounter's admission time on day 0 (nurse assessment on arrival) and with a nurse-shift-plausible hour (09:00) on later days, preserving the encounter's timezone. CIF schema unchanged (`ADLAssessment.date`, `NursingRiskAssessment.date`, `IntakeOutputRecord.date` remain `date`). FHIR emit-only (PATCH).
- **Post-hoc overlap verifier wired into perinatal / abortion / unknown_condition dispatchers** (#1438, closes #1436). The verifier landed in #1434 was wired at 2 of 5 `patient_records` append/extend sites in `simulator/engine.py`; three sibling dispatchers (delivery, abortion, unknown_condition) bypassed it. Observed on p=10000 s=360: 1 JP case where a mother hospitalized 08-23 for asthma (J45.9) had her delivery (O80) fire 08-26 and open a physically-impossible concurrent inpatient encounter. New `_handle_overlap_via_merge(patient_records, new_record, disease_id, companions=None)` helper consolidates the verifier + merge pattern and adds a companion-record `admit_source_encounter_id` (FHIR `Encounter.partOf`) rewrite — when a mother's delivery encounter is merged into an ongoing stay, the newborn record's partOf reference is repointed to the surviving encounter so the linkage does not dangle. Wired into all three previously-bypassed sites; the existing #1434 sites are unchanged (mid-loop pattern already handles their bed-occupancy undo). CIF drift (RNG cascade risk on the merge path; MINOR).
- **Newborn workup one-liner rendered in HPI section** (#1435, closes #1432). `template_generator._build_hpi` did not consume `ctx.newborn_workup` — the context wiring reached the LLM prompt grounding via `replacement_strategy._build_extra_context`, but the deterministic template body never emitted Apgar / bilirubin / CCHD / screen-flag content. On p=10000 s=359 the 851 US / 852 JP admission_hp Compositions for Z38.0 encounters carried zero `Apgar` references in FHIR-emitted `section.text.div`. Fix wraps `_build_hpi` so every return path picks up a newborn workup append; the append reuses `replacement_strategy._render_newborn_workup_summary` (the same helper the LLM prompt uses) so template body and LLM narrative anchor on identical CIF-derived facts. Non-neonate records pass through unchanged. Narrative-CIF drift (MINOR).
- **`safety_skips` + `newborn_workup` wired into production `NarrativeContext` factory** (#1433, closes #1431, refs #1432). Two divergent `NarrativeContext` factories had drifted: the unit-test factory (`context.build_narrative_context`) was fully wired, but the production factory (`passes.NarrativePass._build_context`) silently omitted `safety_skips=` and `newborn_workup=` — every entry / projection fell to the dataclass default and dropped between CIF and rendered narrative. Observed on p=10000 s=359: US 4,927 / JP 4,653 `patient.safety_skip_log` entries surfaced zero addendum lines in 16,865 US / 44,271 JP DocumentReference documents; neonatal Apgar/CCHD/screen projection had zero hits on all 851 US / 852 JP admission_hp Compositions. `passes.py:_build_context` now delegates to `context.py:_build_safety_skips` + `context.py:_build_newborn_workup`; `_build_safety_skips` was refactored from `getattr`/attribute access to the shared `_o` (`get_attr_or_key`) helper so the same builder accepts both attribute-shaped inputs (in-process `SafetySkipEntry` dataclass + `Encounter`) and dict-shaped inputs (JSON-hydrated CIF read from disk by `passes.NarrativePass`). Narrative-CIF drift (MINOR).
- **Post-hoc actual-period overlap verifier for inpatient dispatch** (#1434, closes #1430). `simulator/engine.py` pre-dispatch gates (`_find_active_inpatient_record` in the main loop, `_find_overlapping_inpatient_record` in the readmission loop) key off `event_time = datetime(year, month, day, 12, 0)` because the life-event stream carries date-precision timestamps; the actual admit hour (decided inside `_simulate_patient`) is not visible to those gates, so hour-level overlaps escape. Observed on p=10000 s=359: 1 US case (two same-day life events both landing after noon → 18:03 + 19:46 concurrent admits) and 1 JP case (readmission at 06:12 landed before prior stay's 10:37 discharge). New `_verify_no_actual_overlap(patient_records, new_record)` helper runs after `_simulate_patient` returns and before the record is appended, using the actual admission_datetime / discharge_datetime; overlap detected → merge as in-hospital complication via `_merge_disease_into_active_encounter` (existing #848 pattern), reverse the bed-occupancy / concurrent-patients increments, skip append. Wired into both the main dispatch loop and the readmission loop. CIF drift (RNG cascade risk on the merge path; MINOR).

### Changed

- **CI: nightly `.test_durations` regeneration from ubuntu runner** (2026-09-14, follow-up to #1428). New `test-durations-regen` job in `nightly.yml` runs `pytest --store-durations` for unit + integration on ubuntu-latest and opens a routine "chore(ci): refresh .test_durations" PR when the file drifts. Motivation: post-#1428 install variance was solved by uv but the residual integration-shard imbalance (max 6m29s vs min 2m22s, gap ~4 min) was 100 % test-time distribution because `.test_durations` had been recorded on a maintainer M-series Mac where sim-heavy tests run ~2-3× faster than on ubuntu-latest — so `pytest-split`'s bin-pack looked perfect on paper (1.01× at N=10) but leaned heavy on the shards that landed the sim-bound tests. Regenerating from the same runner infra as PR CI aligns bin-pack with reality; expected max shard drop from ~6.5 min toward the theoretical floor once the first nightly refresh lands.
- **CI: introduce `uv` for dependency installation across all workflows** (2026-09-14, follow-up to Issue #1420). Replace `pip install` with `uv pip install --system` in all 9 workflows (ci / nightly / release / docs / jp-clins-lab-compliance-gate / jp-core-compliance-gate / us-core-compliance-gate / jp-validate / us-validate). Each workflow now inserts an `astral-sh/setup-uv@v6` step immediately after `actions/setup-python`, with `enable-cache: true` and `cache-dependency-glob: pyproject.toml` so the wheel cache keys off the dependency spec. The unit-test shard imbalance observed post-#1426 (max 4m5s vs min 1m36s, gap ~2m30s) is dominated by pip-install runner-cache variance (~3m cold vs ~30s warm); `uv` installs the same wheels ~10× faster, so the install phase converges to ~30s regardless of cache state. Expected gap collapse: shard variance drops from 2-3 min to ~20-30s, so the max-shard wall matches the min-shard wall much more tightly. `cache: pip` on `setup-python` and any `python -m pip install --upgrade pip` steps are removed (uv owns its own cache and does not need a bootstrapped pip).

### Added

- **US Core narrow-gate compliance axis + CI gate**
  (2026-09-14, Issue #1418 Phase 1). New `clinosim.eval.axes.us_core_compliance`
  registers a 7-check axis that runs strictly (`threshold=1.0`) on US
  cohorts and returns `[]` on non-US locales. The checks cover the
  narrow subset of US Core AllPatients / Encounter / Condition
  must-support elements that are already at 100 % on master (verified
  against a p=100 s=300 US cohort at implementation time):
  1. `us_core_patient_identifier_present` — every US Patient carries
     an identifier.
  2. `us_core_patient_name_family_given` — every US Patient has both
     `name.family` and `name.given`.
  3. `us_core_patient_birthsex_extension_valid` — every US Patient
     carries `us-core-birthsex` with a valid HL7 v3 AdministrativeGender
     valueCode (M / F / UNK / OTH / ASKU).
  4. `us_core_patient_race_extension_shape` — every US Patient that
     emits `us-core-race` has the correct nested-extension shape
     (`ombCategory.valueCoding.system = urn:oid:2.16.840.1.113883.6.238`
     + `text.valueString` present). Denominator = "has ext", so
     partial-coverage upstream (unknown race slug per
     `feedback_empty_vs_wrong_assertion`) does not false-fail this
     gate.
  5. `us_core_patient_ethnicity_extension_shape` — same as race.
  6. `us_core_encounter_class_v3_actcode` — every US Encounter carries
     `class.system = http://terminology.hl7.org/CodeSystem/v3-ActCode`
     with a code.
  7. `us_core_condition_category_system` — every US Condition category
     coding uses the FHIR `condition-category` CodeSystem.
  Wired into CI via a new `us-core-compliance-gate.yml` workflow
  (US p=300 seed=300 → `clinosim eval --strict --only-axes
  us_core_compliance`, ~1 min per PR). Full HL7 FHIR Validator
  coverage for US Core stays on the roadmap as Phase 3 (Issue #1418).
- **JP Core narrow-gate compliance axis + CI gate**
  (2026-09-14, Issue #1418 Phase 1). New
  `clinosim.eval.axes.jp_core_compliance` registers a 7-check axis
  that runs strictly (`threshold=1.0`) on JP cohorts and returns
  `[]` on non-JP locales. Runs alongside (not overlapping) the
  existing JP-CLINS lab compliance gate — both must pass for a JP
  PR to merge, per Issue #1418: JP output → JP Core + JP-CLINS
  準拠必須. The checks cover the narrow subset of JP Core
  Patient / Encounter / MedicationRequest must-support elements
  that are already at 100 % on master (verified against a p=100
  s=300 JP cohort at implementation time):
  1. `jp_core_patient_profile_declared` — every JP Patient carries
     a `meta.profile` starting with the JP Core Patient URL prefix.
  2. `jp_core_patient_identifier_present`
  3. `jp_core_patient_name_family_given`
  4. `jp_core_patient_kanji_representation` — every JP Patient has
     at least one name with `iso21090-EN-representation = IDE`
     (kanji). Kana (SYL) coverage stays as a WARN in the `locale`
     axis, not gated here.
  5. `jp_core_encounter_class_present`
  6. `jp_core_encounter_period_present`
  7. `jp_core_medicationrequest_medication_coding_present`
  Wired into CI via a new `jp-core-compliance-gate.yml` workflow
  (JP p=300 s=300 `--allow-legacy` → `clinosim eval --strict
  --only-axes jp_core_compliance`, ~1 min per PR). YJ/HOT drug code
  membership already covered in the `locale` axis so this new axis
  does not duplicate it.
- **US FHIR profile validator on-demand workflow**
  (2026-09-14, Issue #1418 Phase 3). New `.github/workflows/us-validate.yml`
  mirrors `jp-validate.yml`: runs the HL7 official FHIR Validator
  against US Core 8.0 profiles on an on-demand trigger
  (`workflow_dispatch` or PR label `us-validate`). Complements the
  narrow gate (`us-core-compliance-gate.yml`, per-PR) with
  spec-driven full validation for pre-release / label-triggered
  runs. Files added:
  - `.github/us-validator-pins.env` — validator_cli.jar and US Core
    IG package version + SHA256 pins (STRICT mode default; jar
    version 6.4.3, US Core 8.0.0).
  - `.github/workflows/us-validate.yml` — CI wiring, timeout 30 min.
  - `scripts/validate_us.sh` — end-to-end bridge (US cohort generate
    → sample extraction for 9 US Core profiles → java validator
    dispatch). Local dry-run without VALIDATOR_JAR extracts samples
    only.
  - `scripts/pin_us_validator.sh` — bootstrap helper that fetches
    the pinned versions and writes SHA256 back into the pin file.
  VALIDATOR_SHA256 remains empty in the initial commit; run
  `bash scripts/pin_us_validator.sh` locally to populate it before
  enabling STRICT gating on production.

### Changed

- **CI integration tests: 5 → 10 shards** (2026-09-14, Issue #1420 Phase 2).
  Bin-packing simulation on the current `.test_durations` (370
  integration tests, 2035 s single-thread total) gives 10 shards of
  ~204 s each at 1.01 × imbalance under `least_duration` — essentially
  perfect balance. Under xdist -n 2, expected per-shard wall drops
  from ~5-6 min to ~3-4 min; the shard containing the slowest
  single test (~86 s, `test_all_resource_ids_are_spec_valid_jp`) is
  bounded below by that test's own wall time. Combined parallelism
  = 10 shards × xdist -n 2 = 20 concurrent workers. Runner cost
  stays net roughly flat (10 × ~4 min ≈ 5 × ~8 min). Beyond N=10,
  per-shard overhead (~90 s CI setup) begins to dominate — the next
  wall-time reduction requires attacking the slow tests themselves
  via session-scoped fixture consolidation.


### Changed

- **Integration slow-test fixture consolidation** (2026-09-14, Issue #1420
  follow-up). Five integration test files were each spinning up an
  independent `run_beta` / `clinosim generate` per test case — the
  same config, seed, cohort every time — because there was no
  shared fixture across the module. Consolidating to a single
  module-scoped fixture per file removes ~355 s of duplicated
  simulation work from the integration suite, attacking the 86 s
  slowest-test floor that bounds any pytest-split N-shard config.
  Files touched:
  - `test_discharge_rx_issue_date.py`: 2 tests, 156 s → 78 s
    (single JP p=200 s=42 sim shared).
  - `test_document_jp_localization.py`: 5 tests, 101 s → 20 s
    (single JP p=200 s=42 sim shared).
  - `test_imaging_jp_localization.py`: 5 tests, 80 s → 20 s
    (single JP p=200 s=42 sim shared).
  - `test_document_alpha2_jp_localization.py`: 5 tests, 101 s → 20 s
    (single JP p=200 s=42 sim shared).
  - `test_escalation_procedure_emission.py`: 2 tests, 76 s → 37 s
    (single JP p=500 s=42 CLI invocation shared).
  Behavior is unchanged; assertions are byte-identical, only the
  fixture layer is shared. Expected impact on the integration
  matrix wall time is a further ~1-1.5 min drop on top of the N=10
  promotion (#1424) because the balanced-shard wall drops below the
  old 86 s slowest-test floor once the consolidated files' totals
  are counted individually.


### Changed

- **CI unit tests: N=3 shards + xdist -n 2 + coverage combine**
  (2026-09-14, Issue #1420 Phase 1). Local bin-packing simulation on the
  regenerated `.test_durations` (6086 unit entries, 119.2s
  single-thread total) shows 3-way split at 39.7s per shard (0 %
  imbalance). With xdist -n 2 inside each shard the per-shard wall
  drops to ~20-25s + CI overhead (setup + install + artifact
  upload) ≈ ~3 min per shard. Combined parallelism = 3 shards ×
  xdist -n 2 = 6 concurrent workers on the unit stage (up from 2).
  Coverage is preserved through a new `unit-coverage-combine` job
  that downloads per-shard `.coverage.shard-N` data files (isolated
  via `COVERAGE_FILE` env), runs `coverage combine`, and produces
  the same combined `coverage.xml` artifact + 80 % soft floor as
  the pre-#1420 single-run job. Critical path expected 18 min →
  ~13 min (unit 3 min + integration 10 min, coverage combine
  parallel to integration).
- **CI integration tests: 3 → 5 shards** (2026-09-14 CI-throughput
  optimization). Bin-packing simulation on the current
  `.test_durations` (315 integration tests, 1465s single-worker
  total) shows ideal max-bin drops from 488s (~8 min) to 293s
  (~5 min) per shard with 0 % imbalance under greedy longest-first
  redistribution. Existing durations file re-balances cleanly at
  N=5 — no `--store-durations` regeneration required.
  Combined parallelism = 5 shards × xdist -n 2 = 10 concurrent
  workers (up from 6). Expected wall time: 8-15 min → 5-6 min per
  shard, cutting the CI critical path by ~40 %. GitHub Actions
  runner cost stays the same net (5 × ~5m ≈ 3 × ~8m).

### Fixed

- **`switch` event `substituted_with` now cites the correct antibiotic
  (not IV fluid)** (Issue #1416 / PR #1415 follow-up). 2026-09-14
  re-verification (post-#1415) found 100 % of JP + 9 % of US switch
  events picked `IV_fluid: NS 80-125 mL/h` as `substituted_with`
  because the pre-#1416 `_find_replacement_agent` returned the first
  non-DISCONTINUE MED order in the encounter — IV fluids emit before
  the replacement antibiotic in `daily_loop`. Two related root causes:
  1. `enrich_discontinue_flip` read `record.encounter` (singular);
     production CIFPatientRecord uses `record.encounters` (list).
     `encounter=None` in prod → `encounter_id=""` on skip_log entries
     (broke the `_build_safety_skips` filter that keys entries to the
     current encounter) AND `stop_day=None` (broke the START-D<day>-
     match introduced below). Now reads `encounters[0]` as fallback.
  2. `_find_replacement_agent` had no way to scope to the same
     `treatment_modifications.day_N` block as the STOP marker. Now
     matches by the `daily_loop`-authored order-id convention
     (`-START-D<day>-`), returning `None` when the disease YAML has
     no `start:` block (e.g. cerebral_infarction antithrombotic hold
     for hemorrhagic transformation).
  Verified against a JP p=2000 s=358 smoke: pre-fix 81 / 81 (100 %)
  wrong replacement; post-fix 80 / 81 correct (Meropenem 1g IV q8h),
  1 / 81 stop-only correctly returns None. 0 wrong IV_fluid
  replacements.
- **Template narrative `_render_safety_skips_line` event_type-aware
  cadence** (Issue #1416 sibling — 2026-09-14 code-audit finding). The
  template renderer for the progress_note / outpatient_soap plan
  addendum rendered EVERY skip_log entry with pair-avoid phrasing
  ("~ was avoided due to concurrent ~; ~ prescribed instead")
  regardless of `event_type`. Post-#1403 skip_log entries carry five
  event_type values (avoid / hold / substitute / switch / deescalate),
  each with distinct clinical semantics. The template renderer now
  dispatches per event_type — mirroring the LLM Rule 2 cadence in
  `replacement_strategy._build_extra_context` — so hold / substitute
  / switch / deescalate events narrate correctly in the deterministic
  template output too, not only in LLM-driven narratives.

- **`_build_newborn_workup` field-name mismatch on production CIF
  shape** (Issue #1412 / PR #1409 follow-up). 2026-09-14 verification of a
  US p=10000 s=357 cohort exposed that 6 of 8 neonatal signals
  (`bilirubin_peak`, `cchd_ru_spo2`, `cchd_le_spo2`, `has_aabr`,
  `has_metabolic`, `has_vitamin_k`, `has_ophthalmic`) were silently
  `None` / `False` on every real birth-admission record because the
  projection read the wrong field names:
  - bilirubin: read `value_mg_dl` first (real shape from
    `newborn.engine.build_bilirubin_observations`), then fall through
    to legacy `total_bilirubin_mg_dl` / `value`.
  - CCHD site: recognize production `right_hand` in addition to the
    legacy fixture aliases (`ru` / `right_upper` / `pre_ductal`).
  - CCHD spo2: read `value_pct` first (real shape from
    `newborn.engine.build_cchd_pulse_ox`), then legacy `spo2_percent`
    / `value`.
  - Procedures: read `procedure_type` first (canonical enum
    `hearing_screen_aabr` / `metabolic_screen_tandem_ms`), with
    `procedure_id` substring fallback (`HEARING-SCREEN` /
    `METABOLIC-SCREEN`) and legacy `display_name` / `name`.
  - MedicationAdministrations: read `drug_name` first (real shape from
    `MedicationAdministrationRecord`), then legacy
    `medication_display_name` / `display_name`.
  - Ophthalmic: also flags when the MAR display contains `ophthalmic`
    (previously only `eye` in display or route match).
  New golden test
  `test_build_newborn_workup_real_shape_all_signals_present` uses the
  actual field shape from the p=10000 US cohort to prevent regression;
  legacy fixture tests remain green (backward-compat via fallback
  reads).
- **`treatment_modifications` stop events default to `event_type="switch"`,
  not `"deescalate"`** (Issue #1413 / PR #1408 follow-up). 2026-09-14
  verification of a US p=10000 s=357 cohort found 165 (US) + 277 (JP)
  `deescalate` skip_log entries — **100 % were actually escalations**
  driven by disease-YAML `treatment_modifications.day_N.stop` blocks
  that all encode clinical-worsening escalations (Cefazolin →
  Meropenem+Vancomycin for cellulitis worsening, Ampicillin/Sulbactam
  → Meropenem for aspiration pneumonia deterioration, Pip/Tazo →
  Meropenem+Vancomycin for sepsis rescue, Ceftriaxone → Meropenem for
  UTI worsening, etc.).
  - `SafetySkipEntry.EventType` gained a fifth value `"switch"`
    (neutral, spectrum-agnostic).
  - `discontinue_flip.enrich_discontinue_flip` (renamed helper
    `_log_deescalation` → `_log_treatment_change`, `_find_narrower_
    replacement` → `_find_replacement_agent`) now emits
    `event_type="switch"` by default with `active_conflict` derived
    from the DISCONTINUE marker's `clinical_intent` archetype token
    ("treatment plan change (archetype: treatment_resistant)"), NOT
    the pre-#1413 hardcoded "antibiotic stewardship" phrasing.
  - `SafetyVerdict.rule_id` renamed from
    `"antibiotic-de-escalation"` to `"treatment-modification-switch"`.
  - Rule 2 cadence in `narrative_seed_bundle` v19 → v21 (en + ja):
    added `switch` cadence (neutral "X discontinued on day N; Y
    started"), downgraded `deescalate` cadence to explicit opt-in
    only, forbids upgrading a `switch:` bullet to `deescalate:` prose
    (LLM must not assert spectrum direction from a `switch:` marker).
  - `deescalate` remains available for future opt-in when a
    disease-YAML `stewardship_action: "de_escalate"` flag or a
    spectrum-comparison verdict is added — pre-#1413 legacy skip_log
    entries carrying `event_type="deescalate"` still render with the
    de-escalation cadence.
  - New tests: `test_switch_with_day_and_replacement_en`,
    `test_switch_ja_neutral_phrasing`, `test_switch_without_
    replacement`, `test_discontinue_flip_emits_skip_log_with_switch_
    event_type`, `test_extract_archetype_parses_daily_loop_clinical_
    intent`.

### Changed

- **JA prompt system: block prose translated to Japanese** (Issue
  #1406, `prompts/ja/narrative_seed_bundle.yaml` v19 → v20). Rewrote
  Rule 1〜6 explanations, intro paragraph, trajectory / phase-of-stay
  / localization / per-doc-type header prose from English to Japanese
  to honor the user rule "JP 出力生成時は LLM prompt も日本語で" (that
  overrides the 2026-08-10 design "instruction-following is more
  reliable in English"). All code identifiers, template variables
  (`${target_language}`, `${document_type}`), backtick-quoted context
  keys, canonical drug katakana, and Rule 5 translation tables are
  preserved verbatim. Not touched in this PR (deferred): the Context
  contract's individual key descriptions (already mixed EN/JA) and
  the five Rule 5 translation tables (their content IS the
  localization mapping — translating them would defeat their purpose).

### Added

- **Drug-safety silent-events wire to `safety_skip_log`** (Issue #1403,
  narrative Rule 2 backend leg). Four previously-silent drug-modification
  paths now write a `SafetySkipEntry` with an explicit `event_type` so
  the narrative `considered_but_not_prescribed` surface can render
  clinically-appropriate cadences (Rule 2 prompt v17):

  * `outpatient._apply_pregnancy_substitution` (#1321) — Amlodipine →
    Methyldopa etc. per `pregnancy_substitutions.yaml`. Event type
    `substitute`, active_conflict="active pregnancy", verdict rule_id
    `pregnancy-teratogen`.
  * `medication_pipeline._generate_home_medication_orders` yaml_held
    silent-skip (#1335) — Enalapril in AKI, Alendronate in stroke, etc.
    per disease-protocol `medication_holds`. Event type `hold`, verdict
    rule_id `medication-hold:<disease>`. Reason strings routed through
    `_hold_reason_english` / `_hold_reason_japanese` for locale-appropriate
    conflict phrasing (KDIGO 2012 § 3.5.2 for AKI, etc.).
  * `discharge_rx._append_item` renal-hold + protocol-held returns
    (#1335 discharge leg) — same holds re-applied at discharge Rx build.
    Event type `hold`, verdict rule_id `discharge-medication-hold`.
    Shared logging helper `_log_discharge_hold`.
  * `discontinue_flip.enrich_discontinue_flip` (#1346) — antibiotic
    de-escalation POST_ENCOUNTER enricher now emits a `deescalate`
    entry per stopped drug (once, even when multiple parallel orders
    of the same drug are flipped), with `stopped_on_day` computed
    from the marker order's `ordered_datetime` minus admission, and
    `substituted_with` populated by a simple "narrower replacement"
    heuristic (first non-DISCONTINUE / non-stopped MED order on-or-after
    the stop day). Verdict rule_id `antibiotic-de-escalation`.

  Prompt-side (v17) is already prepared to dispatch on these
  `event_type` values — the four Rule 2 cadences (avoid / hold /
  substitute / deescalate) render distinctly per locale. Rendering path
  covered by 10 new unit tests in
  `tests/unit/modules/document/narrative/test_safety_skip_event_types.py`.

  `SafetySkipEntry` gained two new optional fields
  (`event_type: EventType = "avoid"` and `stopped_on_day: int | None = None`);
  legacy pair-conflict constructor sites (`activator._derive_home_medications`,
  `medication_pipeline._apply_gate_and_append`, `emergency._apply_ed_gate`,
  etc.) require no callsite edits and keep their `avoid` semantics.
- **Neonatal admission_hp narrative wiring** (Issue #1404). Pre-fix the
  177 v0.6.1→HEAD commits added a full newborn-workup pipeline
  (Apgar / AABR / tandem-MS / bilirubin / CCHD / Vitamin K / ophthalmic
  prophylaxis under `clinosim.modules.newborn` — Issues #1252 N1-N7)
  but the narrative bundle prompt had zero per-doc-type guidance for
  neonatal admission_hp: Apgar / AABR / tandem-MS fell through generic
  `key_procedures_performed` and adult A&P headings ("Planned Length
  of Stay") were emitted verbatim for newborns.
  - New `NarrativeContext.newborn_workup: dict[str, Any]` field
    populated by `context._build_newborn_workup` (reads
    `record.extensions["newborn"]` + top-level Procedures / MARs).
    Gated on `patient.occupation == "infant"` or `age == 0` — empty
    dict for adult records.
  - New context key `newborn_workup_summary` rendered by
    `replacement_strategy._render_newborn_workup_summary` for
    admission_hp when the workup projection is present. JA and EN
    cadences: Apgar 1/5 min, AABR / tandem-MS submission flags,
    bilirubin peak, CCHD SpO2 pre/post-ductal, Vitamin K + ophthalmic
    prophylaxis flags. Missing elements drop silently (never
    fabricated).
  - Narrative bundle prompts v17 → v18 (JA/EN parallel): new
    "NEONATAL VARIANT" per-doc-type block under `admission_hp` that
    tells the LLM to shape HPI around delivery mode + GA + birth
    biometrics + Apgar and A&P around every workup element in
    `newborn_workup_summary`, and to skip adult PMH / home-medications
    sections that don't apply to newborns.
  - 11 new unit tests in
    `tests/unit/modules/document/narrative/test_newborn_workup_context.py`
    (context projection + JA/EN render + doc-type gate).
- **Narrative P1 refinement backlog — 5 Rule 2 sub-rules + US Core
  race / ethnicity in `_render_patient_demographics`** (Issue #1405).
  Each item covers a case where context already reached the LLM but no
  citation rule told the model what to do with it.
  - Rule 2 REQUIRED INCLUSION (both `prompts/{en,ja}/narrative_seed_bundle.yaml`
    v17 → v18) extended with:
    * `active_medications_today` frequency cite rule (BID / QID / QD /
      TID / q4h): when the drug entry carries a frequency token, the
      narrative MUST cite it inline ("Metformin 500mg BID" / 「メト
      ホルミン 500mg 1日2回」). #1348 landed the frequency-carrying
      MR builder side.
    * Mental-health SSRI / SNRI / atypical antidepressant weave: when
      `home_medications` contains one AND `chronic_conditions` has
      F32/F33/F41.1, narrate "depression / anxiety on <drug>". Never
      invent an F-code from the SSRI alone (some SSRIs are off-label
      for pain / appetite). #1281 backend already wired the SSRI to
      home_medications.
    * Chemotherapy cycle framing: FOLFOX / GEM-Cis / TMZ / BCG etc.
      → cite cycle number and cycle day when present; pre-medications
      narrate under the chemo cycle, not as unrelated PRN. #1280
      backend added the regimens.
    * AKI ↔ Creatinine trend tie: N17.x in `complications_during_stay`
      / `in_hospital_new_diagnoses` AND elevated Creatinine → assessment
      MUST cite Cr peak as KDIGO diagnostic anchor. #1326 backend
      landed the lab-derived N17.9 emit.
    * PRN medication non-renewal: Salbutamol etc. in `home_medications`
      but NOT in `discharge_medications_list` — do not fabricate a
      refill line; use "PRN continued as needed" or omit. #1318
      backend added the PRN renewal skip.
  - `_render_patient_demographics` extended with US Core race +
    ethnicity fields (from `PatientProfile.race` / `.ethnicity`, US
    OMB categories). Locale-appropriate labels (JA: 白人 / 黒人 /
    アジア系 / ネイティブアメリカン / 太平洋諸島系 / その他人種 /
    ヒスパニック / 非ヒスパニック; EN: matching US Core canonical
    strings). JP records leave both fields empty and the line drops
    them silently — no dangling separators. Related to US Core Patient
    extensions wired in #1344; the narrative side now surfaces them.
  - Follow-up remaining in #1405: blood-culture DR conclusion citation
    (needs a new `blood_culture_result` context key + walk
    `record.diagnostic_reports` — deferred; larger scope than the
    prompt-only refinements landed here).

### Changed

- **Narrative bundle prompts v16 → v17** (2026-09-14 narrative review;
  covers stale docstring, name-resolution drift, and forward-declared
  event_type cadence). Locale-authored `prompts/{en,ja}/narrative_seed_bundle.yaml`
  updated in parallel:
  - Stale pre-v17 docstring "Single English prompt with output language
    controlled by `${target_language}`" — accurate only through
    2026-08-10 v9 — replaced with the two-file locale-authored shape.
  - **Context contract expanded** with 7 (EN) / 6 (JA) keys the code
    emits but the prompt never mentioned: `admission_datetime`,
    `length_of_stay_days`, `in_hospital_new_diagnoses`,
    `chief_complaint_verbatim`, `arrival_mode`, `initial_vitals`
    (+ `patient_bucket` intentionally omitted — cache-key use only,
    not narrative-load-bearing). Pre-v17 the absence let ed_note
    narratives fabricate arrival-mode defaults ("walked in" when
    actually 救急車搬送) and let `in_hospital_new_diagnoses` (Issue
    #848 new-onset intra-admission diseases) be silently re-narrated
    as if PMH.
  - **`today_vitals_summary` → `todays_vitals_summary` (outpatient_soap
    key rename)**. Pre-fix the singular form was emitted only for
    outpatient_soap while progress_note used the plural; the bundle
    prompt Context contract only listed the plural form so the Rule 2
    REQUIRED INCLUSION on vitals never fired for outpatient encounters
    (silent hallucination-of-inverse risk). Rename in
    `replacement_strategy._build_extra_context::outpatient_soap` +
    Context contract updated.
  - **Rule 2 `considered_but_not_prescribed` cadence forward-declared**
    to cover four `event_type` values (avoid / hold / substitute /
    deescalate). Payload currently carries only the legacy `avoid`
    cadence until Issue #1403 wires the backend; the extended cadence
    guidance is a no-op on today's payload shape but readies the
    prompt for silent drug-safety events surfaced later (pregnancy
    substitution #1321, disease-protocol medication_holds #1335,
    antibiotic de-escalation #1346, JP C-section postop analgesic
    substitution #1315).
  - **Rule 3 VERBATIM COPY: universal person-name preservation
    clause** (2026-09-14 name-resolution audit). Pre-v17 only 4 doc
    types (operative_note / procedure_note / death_certificate /
    death_discharge_summary) had person-name verbatim contract in
    per-doc-type blocks; admission_hp / discharge_summary / ed_note /
    referral_note / progress_note / outpatient_soap could silently
    re-invent, drop, or Romanize a resolved staff / physician / nurse
    / surgeon / anesthesiologist name (via `_resolve_staff_name`
    against hospital.json roster) on rewrite. Universal clause also
    covers the raw staff-id fallback (STAFF-… / DR-… / NS-… / PHY-…
    when roster is missing at pass time — do NOT hallucinate a
    plausible name). Patient names deliberately remain absent from
    every context key (privacy).
  - Follow-up issues filed: #1403 (backend wire drug-safety silent
    events to `safety_skip_log`), #1404 (neonatal admission_hp
    per-doc-type block), #1405 (P1 refinement backlog: F32/F33 SSRI
    narrative rule, oncology chemo-cycle framing, N17.9↔Cr trend tie,
    MedicationRequest frequency cite, blood-culture DR conclusion,
    US Core race/ethnicity/birthsex).
- **`_render_patient_biometrics` neonatal / infant framing**
  (`replacement_strategy.py`). When patient is `age == 0` or
  `occupation == "infant"`, prefix Ht/Wt line with 「出生時 / birth」
  and suppress BMI (adult BMI cutoffs are not applicable < 2 y/o;
  pediatric growth uses weight-for-length percentiles). Pre-fix a
  newborn `patient_biometrics` line emitted「身長 50 cm / 体重
  3.2 kg / BMI 12.5」which reads as adult malnutrition to a
  downstream LLM. Related follow-up in Issue #1404 (neonatal
  admission_hp per-doc-type block).

### Fixed

- **PRN rescue inhaler (Salbutamol) modelled as chronic monthly
  scheduled prescription** (Issue #1318). ``simulator/outpatient``
  prescription-renewal loop was walking every entry in
  ``patient.current_medications`` and emitting a fresh community-
  category ``MedicationRequest`` per visit — 14 Salbutamol MRs/year
  for top-user COPD patients on JP p=500 s=356. Clinically a
  Salbutamol pMDI canister lasts 200 puffs (~2-3 months of PRN
  wheeze use); real refill cadence is 1-4/year via a standalone
  refill request, not per-follow-up-visit renewal. Filter now drops
  any entry with ``frequency == "prn"`` from the outpatient renewal
  loop. PRN meds remain on ``patient.current_medications`` and
  continue to surface via inpatient admission home-med orders +
  discharge Rx (both intentional — a hospital's PRN standing order
  and a discharge refill are clinically correct). Verified on JP
  p=500 s=356: 253 Salbutamol MRs → 39 (-84 %); community-category
  MRs 227 → 13 (-94 %); top-user 14 → 8 MRs/year; avg 5.6 → 2.4 /
  patient / year. Same filter transparently catches any other
  ``frequency: prn`` chronic med (Nitroglycerin SL, Loperamide,
  etc.) if declared.

### Added

- **Acute-illness medication holds for AKI and acute ischemic stroke**
  (Issue #1335, META #1392 Cluster A part 3). Extended
  ``acute_kidney_injury.yaml::medication_holds`` with ACE-I families
  (Enalapril / Lisinopril / Captopril / Ramipril / Perindopril /
  Benazepril) and ARB families (Losartan / Valsartan / Candesartan /
  Olmesartan / Telmisartan / Irbesartan / Azilsartan) — random-sample
  review flagged Enalapril 5 mg started in an N17.9 admission
  (KDIGO 2012 § 3.5.2 recommends holding RAAS blockade in AKI).
  Extended the NSAID hold to also cover Diclofenac / Loxoprofen /
  Meloxicam / Ketorolac / Indomethacin so JP-specific NSAIDs and IV
  Ketorolac are also held. Added ``cerebral_infarction.yaml::
  medication_holds`` (previously absent) covering PO bisphosphonates
  (Alendronate / Risedronate / Ibandronate / Minodronate) — dysphagia /
  NG-tube aspiration risk contraindicates PO bisphosphonates in acute
  stroke (finding on pt-8ad04d397d65). ``simulator/discharge_rx``
  now (a) consumes ``protocol.medication_holds`` at discharge time
  (previously only ``medication_pipeline`` read it, so held drugs
  re-emerged on the discharge Rx via chronic-med transcription), and
  (b) extends the fixed ``_RENAL_HOLD_DRUGS`` set to include ACE-I /
  ARB families and additional NSAIDs so the KDIGO-threshold gate
  catches them regardless of which disease protocol drove the
  admission (protects the lab-derived AKI Condition path added in
  #1326 too). Verified on JP p=500 s=356: 3 AKI encounters, 1 stroke
  encounter, 0 inpatient / discharge ACE-I / ARB / PO-bisphosphonate
  MRs on the affected encounters (was 2 discharge Candesartan + 0
  bisphosphonate pre-fix). The residual ``community``-category MR is
  the home-med status marker, not a fresh order — clinically correct.
- **ED order drug-safety gate + NSAID same-class stacking mutex**
  (Issue #1347, META #1392 Cluster A part 4). New pair rule
  ``nsaid-stacking`` (any ``nsaid`` × ``nsaid`` → contraindicated)
  covers 2+ NSAIDs concurrent (Celecoxib + Ibuprofen, Ketorolac IV +
  Ibuprofen PO, Loxoprofen + Diclofenac, etc.). ``simulator/emergency``
  ED order dispatcher now calls
  ``drug_safety.check_candidate_against_active`` on every candidate
  MEDICATION order, checking against the patient's
  ``current_medications`` + already-appended ED orders (both chronic-
  vs-new and new-vs-new pairs caught). Drops on contraindicated /
  major severity with a ``SafetySkipEntry`` audit record. Random-
  sample review flagged 3-NSAID stacking on an ED low-back-pain visit
  (pt-be5046f05c2f) plus chronic NSAID + anticoagulant pairs — both
  paths now suppressed. Verified on US p=500 s=356: 0 encounters with
  3+ concurrent NSAIDs (was ≥1 pre-fix), 0 patients with chronic
  NSAID + anticoagulant.
- **Pregnancy-safe antihypertensive substitution at outpatient
  prescription renewal** (Issue #1321, META #1392 Cluster A part 5).
  New YAML ``clinosim/locale/shared/pregnancy_substitutions.yaml``
  maps FDA-Cat-C/D chronic HTN drugs (Amlodipine, ACE-I family:
  Enalapril / Lisinopril / Captopril, ARB family: Losartan / Valsartan
  / Candesartan) to ACOG-2019-recommended Methyldopa 250 mg PO tid.
  ``simulator/outpatient`` prescription-renewal loop now consults the
  substitution table when the patient's ``state_periods`` contain an
  active pregnancy ``TemporalStatePeriod`` at the visit date, and
  emits the substitute in place of the original in the outpatient
  ``PrescriptionRecord.items``. Post-Z39 postpartum reverts
  automatically — the check is per-visit and never mutates
  ``patient.current_medications``. Random-sample review flagged
  Amlodipine 5 mg on every prenatal visit for pt-192d90bc7df0.
  Verified: 1 Methyldopa MR emitted for the pregnancy-carrier subset
  on p=2000 US s=356 (pregnant + HTN overlap is statistically rare at
  this cohort scale; the substitution mechanism fires for eligible
  patients).
- **De-escalation status-flip enricher: original antibiotic MR now
  emits ``status=stopped`` when a matching ``DISCONTINUE: X`` marker
  fires** (Issue #1346). ``simulator/daily_loop`` has long emitted a
  stand-alone ``Order(display_name="DISCONTINUE: DrugName")`` when a
  disease-YAML archetype's ``treatment_modifications.day_N.stop: [X]``
  block fires (cellulitis treatment_resistant / gradual_deterioration
  / sudden_deterioration archetypes; AKI Metformin hold; etc.). Prior
  to this pass, the ORIGINAL X medication order stayed at ``PLACED``
  through discharge, so FHIR ``MedicationRequest`` rendered the
  original antibiotic as still-active — the reviewer of a cellulitis
  IMP admission (#1346) flagged Cefazolin + Meropenem + Vancomycin +
  Pip/Tazo 4-antibiotic stacking with no visible stewardship. New
  ``clinosim.modules.order.discontinue_flip.enrich_discontinue_flip``
  POST_ENCOUNTER enricher (order 91, RNG-free) walks
  ``record.orders`` for ``DISCONTINUE: X`` markers (identified by the
  existing ``MED_STOP_ORDER_ID_MARKER`` in ``order_id``) and flips
  every matching X medication order's ``status`` to ``STOPPED``.
  Byte-preserving to per-day MAR generation because the enricher
  fires POST_ENCOUNTER — the flipped status only propagates to the
  encounter-final ``MedicationRequest`` emit. Match is
  case-insensitive first-token substring (``"Cefazolin 2g"`` matches
  ``"DISCONTINUE: Cefazolin"``). Verified on US p=2000 s=356: 6 MRs
  correctly flipped to stopped (Ceftriaxone 3, Piperacillin/Tazobactam
  2, Cefazolin 1) — was 0 pre-fix.

- **Lab-derived AKI Condition emit — Creatinine peak ≥ 4.0 mg/dL now
  produces a paired ``N17.9`` (`Acute kidney failure, unspecified`)
  Condition on the inpatient encounter** (Issue #1326). New POST_ENCOUNTER
  enricher ``clinosim.modules.diagnosis.lab_derived_dx.enrich_lab_derived_dx``
  (order 94, RNG-free) walks each inpatient encounter's ``lab_results``
  for a Creatinine peak crossing the KDIGO 2012 Stage-3 absolute
  threshold. When crossed AND no N17.x code is already on the encounter
  (admission / discharge / working_diagnoses) AND the patient does not
  carry CKD stage 4-5 or ESRD baseline (``N18.4/5/6``, ``N19``), the
  enricher appends an ``{disease_id: "N17.9", source:
  "lab_derived_aki_kdigo_stage3", …}`` entry to
  ``clinical_diagnosis.working_diagnoses``. The existing FHIR ``Condition``
  emit walker (Issue #1307) renders the paired secondary Condition —
  no new emit code path required. Fills the pre-existing gap where the
  daily-loop complication engine tagged ``complications_occurred``
  with ``"acute_kidney_injury"`` but never populated a paired ICD
  entry, so FHIR emit rendered no Condition. Verified on p=500 US
  s=356: 4/4 severe-Cr inpatient encounters now carry an N17.x
  Condition (was 3/4 pre-fix). Under-fires on smaller AKI events
  (Cr rise ≥ 1.5x baseline) by design — per-patient baseline Cr is
  not surfaced to POST_ENCOUNTER context in a stable form, and
  under-firing beats false-positive N17 on stable-CKD carriers.
- **Triple-antithrombotic (DOAC + Aspirin + P2Y12) gate at discharge Rx**
  (Issue #1334 part 2, META #1392 Cluster A). New drug-safety pair rule
  ``doac-plus-p2y12`` (``anticoagulant.doac`` × ``antiplatelet.p2y12`` →
  contraindicated) covers the DOAC + P2Y12 combination that
  ``vka-plus-antiplatelet`` did not (VKA-only lhs). Wired into
  ``simulator/discharge_rx._append_item`` as a narrow, direction-aware
  gate: when the CANDIDATE being added is a P2Y12 and an active
  anticoagulant.doac is already emitted on the discharge Rx, the P2Y12
  is dropped. Direction matters — a DOAC candidate is never dropped by
  a prior-emitted P2Y12 (DOAC has higher clinical priority for
  cardioembolic-stroke secondary prevention). The gate deliberately
  does NOT fire on the older ``anticoagulant-plus-nsaid`` rule (which
  catches DOAC + Aspirin); dropping Aspirin from disease-YAML
  ``continue_at_discharge`` blocks would invalidate legitimate
  post-CVA / post-MI mixed-cardioembolic-plus-atherothrombotic
  regimens still emitted intentionally by
  ``cerebral_infarction.yaml``. A follow-up PR under META #1392 may
  widen the gate once a cardioembolic-vs-atherothrombotic stroke
  discriminator is surfaced on the encounter.
- **Drug-vs-disease-state contraindication gate** (Issue #1350, Cluster A
  of META #1392). New engine function
  ``clinosim.modules.drug_safety.check_candidate_against_disease_state
  (candidate, active_condition_codes)`` reads a new YAML
  ``drug_safety/reference_data/disease_contraindications.yaml`` and
  returns ``SafetyVerdict`` entries when the candidate's ``drug_class``
  matches a rule AND the patient's active chronic-condition codes match
  the rule's ``disease_predicate`` (prefix match on ICD-10). First three
  rules land the NSAID vs (a) heart failure (I50, major), (b) cirrhosis
  (K74 / K70.3, contraindicated), and (c) CKD stage 4-5 (N18.4/5/6,
  contraindicated) gates identified in Issue #1350 by random-sample
  review. Wired into ``patient/activator._derive_home_medications`` as
  a peer of the existing ``check_candidate_against_active`` drug-vs-drug
  gate — the two verdict lists are combined, worst severity wins, and
  the candidate is dropped when the winning verdict maps to "skip"
  (major / contraindicated). Verified on JP p=500 s=356: 21 NSAID
  chronic-MR patients with 0 overlap onto HF / cirrhosis / CKD 4-5
  chronic carriers (per-issue reproduction script). Acute-illness
  gates (ACE-I in AKI, Alendronate PO in dysphagic stroke — Issue
  #1335) and drug-class stacking limits (Issue #1334 part 2, #1347)
  are deferred to follow-up PRs in the same Cluster A family under
  META #1392.

### Fixed

- **Capecitabine (oral 5-FU pro-drug) prescribed concurrently with IV
  FOLFOX in C18 colon-cancer chronic carriers — double 5-FU exposure**
  (Issue #1329). ``chronic_medications.yaml::C18`` sampled Capecitabine
  independently of ``chemo_regimens.yaml::by_cancer::C18`` FOLFOX
  Bernoulli, so ~12 % of C18 carriers received both. The two paths now
  share the same ``chemotherapy_regimen_seed(patient_id, cancer_code)``
  sub-RNG via a new pure-function helper
  ``pick_active_chemo_regimen`` in ``population/engine.py``. When
  ``_derive_home_medications`` (activator) sees an active regimen with
  ``contains_drug_classes`` overlapping a candidate med's
  ``drug_class``, the candidate's ``probability`` is zeroed in a
  shallow spec copy — RNG-preserving inside
  ``select_with_exclusive_classes`` (Bernoulli draw still fires, class
  mass collapses into residual). ``chemo_regimens.yaml`` regimens now
  declare ``contains_drug_classes`` (FOLFOX: fluoropyrimidine+platinum;
  CarboPem: platinum+antifolate; …); ``chronic_medications.yaml::C18``
  Capecitabine now carries ``drug_class: fluoropyrimidine``. Verified
  on p=2000 US s=356: 0 patients with both Capecitabine + FOLFOX-drug
  MR (was ~2). Structured CIF byte-diff on Capecitabine-carrier subset
  only.
- **N10 disease-code semantic disambiguation between pyelonephritis and
  drug-induced AIN** (Issue #1353). The
  ``acute_kidney_injury.yaml::diagnostic.differential`` row for
  ``interstitial_nephritis`` was emitting ``N10`` — the same ICD-10 code
  ``urinary_tract_infection.yaml`` uses for its bacterial-pyelonephritis
  primary path (antibiotic-treated). WHO ICD-10 ``N10`` = "Acute tubulo-
  interstitial nephritis" spans both etiologies (bacterial + drug/immune),
  and the sim's UTI branch is the antibiotic-treated form by design.
  Random-sample review of an antibiotic-escalated ``N10`` case therefore
  read as "AIN mistreated" (steroid + offending-drug d/c would be
  clinically right for AIN). Renamed the AKI differential row's ``icd``
  to ``N14.1`` (ICD-10-CM "Nephropathy induced by other drugs, medicaments
  and biological substances") so the two Condition-emit paths never share
  a code. Added clarifying comment blocks in both disease YAMLs, and
  registered ``s112-n10-pyelonephritis-vs-ain-single-code`` in the
  by-design registry pointing at the semantic. Distinct AIN modeling as
  its own disease branch (steroid + drug-d/c treatment path) is deferred;
  the escalation-without-de-escalation antibiotic concern that motivated
  the review is tracked separately in Issue #1346.
- **Clopidogrel 300 mg loading dose emitted as chronic maintenance
  MR after cerebral infarction** (Issue #1334 part 1). ``cerebral_
  infarction.yaml`` discharge / DAPT block wrote the dose string as
  ``"300mg loading, then 75mg PO daily"``. The dose parser extracted
  the first quantity (300 mg) and emitted it as the chronic-Rx
  ``doseQuantity.value`` — a downstream reader saw the loading dose
  taken daily by every stroke patient. Loading is a ONE-TIME acute
  admission dose per POINT / CHANCE protocol, not maintenance.

  Fix: changed the dose to just ``"75mg PO daily"`` (the maintenance
  dose) in both JP and US cerebral_infarction blocks. The 300 mg
  loading annotation is preserved in the ``note`` field for clinical
  context but no longer confuses the parser. ``acute_mi.yaml``
  ``discharge_oral`` already used ``"75mg PO daily"`` correctly
  (unchanged); its ``first_line`` (admission single-dose) block keeps
  the 300 mg load — semantically correct there since it IS a
  one-time admission Order.

  Verification (p=500 s356 US): Clopidogrel MR ``doseQuantity.value``
  distribution → 0 × 300 mg, 6 × 75 mg (was multiple 300 mg emits per
  cerebral-infarction discharge).

  Non-scope: the triple-antithrombotic mutex bug (DOAC + Aspirin +
  P2Y12 concurrent on the same encounter — Issue #1334 part 2) needs
  a drug_safety pair-check gate at emit time. Deferred as a separate
  follow-up.

- **Enoxaparin emitted twice on the same admission with mismatched
  units (2000 IU + 40 mg)** (Issue #1342). Two paths were both emitting
  DVT chemoprophylaxis for adult inpatients — disease-YAML
  ``supportive: DVT_prophylaxis`` (via
  ``order.engine.place_admission_orders``) and
  ``prophylaxis.enricher.enrich_prophylaxis``. Every non-pediatric
  inpatient carried two Enoxaparin MedicationRequests with mismatched
  units (2000 IU ≈ 20 mg vs the correct 40 mg prophylactic dose) —
  cumulative-dose analytics read supratherapeutic.

  Fix: in ``modules/order/engine.place_admission_orders``, skip the
  Order APPEND for any ``DVT_prophylaxis`` supportive entry while
  preserving the loop's per-entry ``rng.normal`` call. The prophylaxis
  enricher owns the emit universally — it already carries the
  LOS ≥ 48 h / therapeutic-AC / bleeding-contraindication /
  pediatric-age-ceiling gates from PRs #1071 / #1276 / #1306.

  Module boundary: no new module. Simplifies
  ``place_admission_orders`` to "non-DVT supportive only"; the
  ``prophylaxis`` module becomes the canonical DVT_prophylaxis SoT —
  one gate, one emit, one dose contract.

  Determinism: RNG-cursor stable. The supportive-orders loop still
  iterates every yaml/fallback entry and still calls
  ``rng.normal(ordered_datetime, …)`` per iteration; only
  ``orders.append`` is skipped for DVT_prophylaxis. Downstream RNG
  (imaging orders, daily loop) sees the same cursor position.

  Verification (p=500 s356 JP): mixed-unit Enoxaparin encounters
  31 → 1. The residual 1 encounter is a locale-specific dose gap
  (JP disease-YAML ``discharge_oral`` blocks emit 2000 IU while the
  enricher hardcodes 40 mg) — separate follow-up on
  ``prophylaxis_rules.yaml`` locale-aware dose.

  Subsumes the Issue #1306 pediatric gate — since DVT_prophylaxis is
  now always stripped from ``place_admission_orders``, no pediatric
  Enoxaparin can leak through this path, and the enricher's pediatric
  gate (Issue #1276) covers the enricher side.
- **JP HOT7 / YJ codes missing for Duloxetine / Venlafaxine /
  Mirtazapine; Fluoxetine sampled on JP despite no PMDA approval**
  (Issue #1314). ``locale/jp/code_mapping_drug.yaml`` did not register
  7-digit class-representative YJ codes for the SNRI + atypical-AD
  subset (previously deferred pending cross-verification per the pre-
  #1314 comment). FHIR emit fell through to the eCS ``nocoded`` slice
  with a ``標準コードなし`` placeholder. Fluoxetine is NOT PMDA-
  approved for Japan and should not sample there at all.

  Fix, two parts:

  - Registered ``1179052`` (Duloxetine), ``1179051`` (Mirtazapine),
    ``1179055`` (Venlafaxine, brand イフェクサーSR) as JP YJ class-
    representative codes. Each was cross-verified against the bundled
    ``JP_MedicationCodeYJ_CS_full.json`` product master (≥ 1 product-
    level entry per class-rep — a wet audit gate against fabricated
    coding).
  - Added ``locale_exclude: ["JP"]`` on the Fluoxetine entries in
    ``chronic_medications.yaml`` F32 / F33 blocks. New filter in
    ``_derive_home_medications`` strips locale-excluded drugs before
    the sampler runs; residual probability grows the "no ssri" branch
    (Sertraline / Escitalopram remain the JP first-line).

  Non-scope: SNRI + atypical AD entries in the JP prescribing pathway
  now emit real YJ coding, but the RxNorm mapping already existed on
  the US side (unchanged). A follow-up could layer a
  ``locale_exclude`` sweep across other US-only drugs if any surface.

- **Pregnancy complications O14 / O24 / O42 / O60 / O64 never emitted
  as FHIR Conditions (post-#1293 regression)** (Issue #1307). PR #1293
  populated ``ClinicalDiagnosis.working_diagnoses`` from the pregnancy
  ``TemporalStatePeriod.metadata.complications`` at delivery encounter
  time, but NO FHIR builder read that field back — 0 O-code Conditions
  on p=10k builds despite the sampler correctly generating ~30 %
  complications per pregnancy.

  Fix: added a secondary-Condition emit loop in
  ``modules/output/fhir_r4/conditions/conditions.py::_build_conditions``
  that iterates ``clinical_diagnosis.working_diagnoses`` and emits one
  ``encounter-diagnosis`` Condition per entry, onset from the entry's
  ``onset_datetime``. New ``encounter_secondary_condition_id`` /
  ``encounter_secondary_condition_key`` helpers in ``primary_ref.py``
  give each secondary a stable, patient-scoped opaque id so the row is
  referenceable and per-encounter dedup collapses re-emits.

  Same emit path also handles the other ``working_diagnoses`` writer —
  ``simulator/engine.py::_record_complication_on_active_encounter``
  (in-hospital complications during an active admission: DKA-in-DM,
  sepsis-in-CAP, etc.). Distinguishing ``evidence[].code.text`` label
  ("In-hospital complication observed during admission" vs "Secondary
  diagnosis carried onto the encounter") tells downstream readers apart
  without parsing ICD chapters.

  Verification (p=500 s356 US): 2 O-code Conditions emitted (O24.9,
  O42.9) matching the 2 pregnancy periods whose complications reached
  the delivery-encounter working_diagnoses (was 0). Per-Bernoulli-sample
  rate matches expectations; the underlying planned_delivery_date
  matching in ``simulator/perinatal.py`` for other pregnancies with
  complications is a separate defer (this PR closes the FHIR-emit gap
  identified in #1307).
- **Vaginal delivery (O80) encounters emitted ZERO intrapartum meds
  — asymmetric with C-section's 6-drug bundle** (Issue #1336).
  ``simulator/perinatal.py`` had no order emit on the else-branch of
  ``is_cesarean``, so every O80 delivery in p=10k builds landed as an
  IMP encounter with 0 MedicationRequests / MedicationAdministrations.
  Clinically wrong — real vaginal deliveries universally receive
  Oxytocin for 3rd-stage active management (AWHONN / WHO / ACOG
  Class IA evidence for PPH prevention) and running IV crystalloid
  during labor.

  Fix: added a vaginal-delivery intrapartum bundle in
  ``simulator/perinatal.py`` (parallel to the existing
  ``_cs_ord_specs`` list) with two universal Orders:

  - Lactated Ringer 125 mL/h IV continuous — labor hydration.
  - Oxytocin 10 U IM ×1 at delivery — active 3rd-stage management,
    IM route (IV bolus is the C-section variant; ACOG considers both
    routes equivalent for 3rd-stage but IM is the community-hospital
    default for vaginal delivery).

  Order-id suffix scheme parallels the C-section family: ``VD*``
  (VDIV, VDOX), encounter-scoped, byte-stable across re-runs.

  Non-scope for this PR (each requires probability sampling / risk-
  factor flags): epidural analgesia (needs pain-severity roll), GBS
  antibiotic prophylaxis (needs GBS+ carrier flag on the patient),
  RhoGAM (needs Rh- flag). These stay as separate follow-ups.
- **C-section (and vaginal) delivery narrative said "No discharge
  medications"** (Issue #1313). ``simulator/perinatal.py``'s delivery
  encounter builder set ``discharge_prescription=None``. Every
  delivery narrative CIF (720 US S355 + 918 US S356 + 399+434 JP)
  rendered "No discharge medications" because the narrative writer
  reads ``discharge_prescription.items`` alone (the intraop bundle
  lives on ``medication_administrations`` and does not belong on
  discharge — the patient does not take Bupivacaine home).

  Fix: added a standard postpartum ``PrescriptionRecord`` with the
  ACOG / ASA multimodal-analgesia bundle:

  - Acetaminophen 500 mg PO q6h PRN × 7 days (both delivery modes)
  - Ibuprofen 400 mg PO — C-section: tid × 5 days (scheduled);
    vaginal: q6h PRN × 3 days (as-needed only)

  Emitted for both O80 and O82 deliveries so downstream narrative
  writers, FHIR MedicationRequest emit, and pharmacy consumers see
  the real take-home bundle. Drug names in English on the CIF; JP
  displays localize via ``drug_ja`` at FHIR / narrative emit time
  (Acetaminophen → アセトアミノフェン; Ibuprofen → イブプロフェン).

  Module boundary: kept in ``simulator/perinatal.py`` next to the
  existing ``_cs_ord_specs`` intraop bundle. A follow-up refactor
  could move the postpartum-Rx spec to ``perinatal.yaml`` alongside
  ``cesarean.visit_reason`` / procedure codes — deferred so this PR
  stays scoped to the reported gap.

  Non-scope: opioid step-up (Oxycodone PRN for breakthrough pain in
  the ~5-10 % of C-sections with NRS ≥ 6), Docusate stool-softener,
  iron sulfate for postpartum anemia — all real but not routine at the
  discharge level; separate follow-ups.

- **IV cycle-based chemotherapy agents (Oxaliplatin / Pemetrexed /
  Carboplatin / Trastuzumab) emitted as monthly chronic
  MedicationRequests without regimen partners** (Issue #1319).
  ``chronic_medications.yaml`` C18 / C34 / C50 blocks listed IV chemo
  drugs as chronic monthly meds with independent-Bernoulli sampling —
  a colon-cancer patient could sample Oxaliplatin 130 mg as a
  standalone chronic MR every ~34 days without its FOLFOX partners
  (5-FU / Leucovorin), producing clinically-nonsensical monotherapy
  emit. At p=10k s356 US, Oxaliplatin fired 652 times on
  non-chemo-visit encounters vs 456 5-FU / 456 Leucovorin — the
  surplus 196 standalone MRs matched the buggy chronic-med path.

  Fix: scoped the oncology block in ``chronic_medications.yaml`` to
  ORAL / SUBCUTANEOUS daily home chemo only (Capecitabine, Osimertinib,
  Sorafenib, Lenvatinib, Tamoxifen, Anastrozole, Bicalutamide,
  Leuprorelin depot). IV cycle drugs (Oxaliplatin, Pemetrexed,
  Carboplatin, Trastuzumab) emit exclusively via ``chemo_regimens.yaml``
  cycle scheduling (FOLFOX q14d, CarboPem q21d). Also partially
  addresses Issue #1329 (Capecitabine + IV 5-FU concurrent) by removing
  the second IV 5-FU path from the chronic-med emit.

  Verification (p=500 s356 US): all 12 Oxaliplatin MRs now sit on
  encounters with reasonCode "Malignant neoplasm of colon, unspecified"
  (FOLFOX regimen path). Pemetrexed / Carboplatin / Trastuzumab MRs on
  the chronic-med path: 0 (was 0.3 × colon-cancer, 0.3 + 0.2 ×
  lung-cancer, 0.15 × breast-cancer distributions).

  Non-scope: Trastuzumab as a full regimen entry in
  ``chemo_regimens.yaml`` (HER2-directed weekly / q3wk cycle) is a
  follow-up — this PR closes the "IV chemo as chronic monthly" leak;
  the follow-up would restore HER2 breast-cancer coverage at the
  correct cycle cadence.
- **Chemo cycle MedicationRequests (Oxaliplatin / Leucovorin / 5-FU /
  etc.) emitted with empty ``doseAndRate.doseQuantity``** (Issue #1331).
  ``modules/order/engine.parse_dose_string`` matched only bare units
  (``mg``, ``g``, ``mcg``, ``IU``, …), so the BSA / weight-based dose
  strings in ``chemo_regimens.yaml`` (``85mg/m2`` for Oxaliplatin,
  ``400mg/m2`` for Leucovorin, ``6mg/kg`` for Trastuzumab, etc.) fell
  through with no structured dose extracted. FHIR emit then populated
  only ``dosageInstruction.text`` = "85mg/m2" while
  ``doseAndRate.doseQuantity`` stayed absent — downstream pharmaco-
  kinetic consumers reading structured Quantity fields saw nothing.

  Fix, two parts:

  - ``parse_dose_string`` gains a BSA / weight-based dose regex tier
    (matched before the bare-unit tier so ``mg/m2`` is not truncated
    to ``mg``). Handles ``mg/m2`` / ``mg/kg`` / ``mcg/kg`` /
    ``mcg/m2`` / ``ug/kg``. UCUM accepts these compound units so
    ``build_ucum_quantity`` emits them unchanged.
  - The outpatient chemo emit path (``simulator/outpatient.py`` cycle-
    orders loop) now calls ``enrich_medication_order(order,
    dose_str=_dose)`` right after constructing each cycle Order, so
    the parsed ``dose_quantity`` / ``dose_unit`` land on the Order
    fields the FHIR builder reads.

  Verification (p=500 s356 US): 46/46 chemo MRs now carry structured
  ``doseQuantity`` (was 0/46). Sample: Oxaliplatin ``{value: 85,
  unit: "mg/m2", code: "mg/m2"}``, Leucovorin ``{value: 400,
  unit: "mg/m2"}``, 5-FU ``{value: 400, unit: "mg/m2"}`` (bolus dose;
  the 46-h infusion component remains in ``.text`` alongside).
  Un-parseable doses (``AUC5`` for Carboplatin, BCG ``1 vial (…)``)
  gracefully fall through to text-only, no regression.
- **Paroxetine prescribed to elderly (age ≥ 65) despite AGS Beers 2023
  "avoid" listing** (Issue #1325). ``chronic_medications.yaml`` F41.1
  block listed Paroxetine at 0.10 probability regardless of patient
  age. Real geriatric prescribing avoids Paroxetine for age ≥ 65
  (high anticholinergic burden → cognitive impairment; orthostatic
  hypotension → fall risk); first-line SSRIs in the elderly are
  Sertraline and Escitalopram.

  Fix, two parts:

  - Added ``age_max: 64`` to the Paroxetine entry in
    ``chronic_medications.yaml``.
  - Extended ``modules/_shared.select_with_exclusive_classes`` with an
    optional ``patient_age`` parameter. Drug specs may declare
    ``age_max`` (inclusive upper bound) and/or ``age_min`` (inclusive
    lower bound); patients outside the accepted band drop the entry
    silently before the categorical / Bernoulli split. RNG-neutral —
    the exclusive-class draw still consumes one ``rng.choice`` per
    class regardless of member count, and the filter's residual
    probability mass grows the "no drug from this class" branch.
  - Threaded ``patient_age`` through ``_derive_home_medications`` in
    ``modules/patient/activator.py``.

  Verification (p=500 s356 JP): Paroxetine MRs for age < 65 → 0 (was
  ~50 expected). Elderly patients (5 remaining Paroxetine MRs) are all
  patients who started Paroxetine before age 65 and aged into 65+
  during the sim window — a real-world continuation scenario.

  Non-scope: deprescribing on age transition (Issue #1325 direction #2
  — swap to Sertraline when patient crosses 65) requires per-encounter
  substitution logic and is deferred as a separate follow-up. The
  reusable ``age_min`` / ``age_max`` sampler plumbing added here
  enables the sibling Beers-avoid drugs (Diphenhydramine chronic,
  Diazepam chronic) with a single YAML field.

- **Microbiology DiagnosticReport.conclusion emitted blank** (Issue
  #1343). Every blood-culture / urine-culture / sputum-culture DR
  populated ``conclusionCode`` (SNOMED Normal/Abnormal) and
  ``presentedForm`` (multi-line attachment), but the canonical
  ``conclusion`` single-line summary field was empty — a downstream
  reader scanning ``DiagnosticReport.conclusion`` on the MB DR saw
  nothing. Exemplar pt-2d4b7329af88 (US, 71yo F, CAP admission): 600-7
  Bacteria identified in Blood by Culture DR with conclusionCode Normal
  but conclusion "".

  Fix: added ``_mb_conclusion_text`` in
  ``clinosim/modules/output/fhir_r4/labs/microbiology.py`` which
  produces a one-line human-readable summary from the same MB payload
  that drives ``presentedForm``. Four canonical branches:

  - Negative culture — "No growth after 5-day incubation" /
    "5 日間培養で発育なし。"
  - Positive with sensitivities — "\<Organism\> isolated. Susceptibility:
    \<DrugA\>=S, \<DrugB\>=I, \<DrugC\>=R" (up to 4 drugs; "…" tail when
    more panelled). Drug label resolved via ``code_lookup("loinc", …)``
    with the ``[Susceptibility]`` / ``感受性`` suffix trimmed so the
    reader sees "Ceftriaxone=S" rather than "18895-3=S".
  - Positive without sensitivities — organism-only line noting the
    panel is pending.
  - Growth flag off but organism recorded — labelled as likely
    contaminant so the reader isn't misled.

  Verification (p=200 s356 US): MB DR ``conclusion`` populated on 100 %
  of cultures (was 0 %). Sample: "Escherichia coli isolated.
  Susceptibility: Amoxicillin+Clavulanate=S, Ceftriaxone=S,
  Ciprofloxacin=S, Clindamycin=S …."

  Non-scope: the organism-linked follow-up (organism Observation
  emitted from primary Dx pattern J13 → S. pneumoniae etc.) is a larger
  scope; the pre-existing `mb-org` / `mb-sus` Observation emit is
  already present in the same builder and this fix targets the missing
  summary text alone.
- **Pediatric Enoxaparin still emitted on the inpatient
  DVT-prophylaxis fallback path (post-#1276 regression)** (Issue
  #1306). PR #1276 gated the enricher-side
  ``build_dvt_prophylaxis_orders`` on age < 15, but the
  disease-YAML supportive-orders fallback in
  ``modules/order/engine.place_admission_orders`` still emitted
  ``DVT_prophylaxis: Enoxaparin`` unconditionally. At p=10k s355 US 4
  patients aged 3 / 6 / 8 / 14 (all J13 / J12.9 pneumonia inpatient)
  received Enoxaparin.

  Fix: threaded ``patient_age`` through ``place_admission_orders``.
  When the caller passes a pediatric age (< the ceiling declared in
  ``prophylaxis_rules.yaml``), any ``DVT_prophylaxis`` entry is dropped
  from the supportive-orders list — covering both the yaml-declared
  path and the hard-coded fallback. Non-DVT supportive orders
  (IV_fluid, Positioning, oxygen) are untouched. The ceiling now lives
  in a shared ``pediatric_anticoag_ceiling()`` helper in
  ``modules/prophylaxis/engine.py`` so both the enricher-side gate and
  the disease-YAML gate read from the same yaml source of truth.

  Backwards compat: callers that don't pass ``patient_age`` (legacy
  tests, older adapter code) see the pre-#1306 behavior.
- **Newborn / infant anthropometrics implausible — 74 cm height and 9 kg
  weight at day 0, BMI Observations emitted for babies** (Issue #1322).
  ``clinosim/modules/output/fhir_r4/labs/anthropometrics.py`` looked up
  height / weight in the ``pediatric_growth`` yearly table where the
  ``age=0`` row is the 12-month median (74 cm / 9.6 kg), so every
  newborn admitted at day 0 through 11 months emitted 1-year-old
  anthropometrics. Exemplar pt-d2105a0c23f2 (US, dob 2026-05-09): day-8
  weight 9.0 kg, 4-month weight 9.9 kg, height 74 cm across every
  encounter. BMI 19.0 kg/m² was also emitted at 2.5 months — invalid
  under WHO / AAP guidance (BMI is not a valid pediatric metric under
  age 2; weight-for-length percentile is used instead).

  Fix, three parts:

  - Added a new WHO ``pediatric_growth_infant`` table in
    ``anthropometric_reference.yaml`` with month-of-age medians for 0-18
    months (birth 50 cm / 3.3 kg → 12 months 75 cm / 9.6 kg for males;
    equivalent WHO series for females).
  - ``_derive_anthropometrics`` now computes ``age_months`` from the
    encounter datetime relative to dob and, for ``age_months < 24``,
    routes the lookup through the new ``_infant_medians`` helper. The
    yearly ``pediatric_growth`` table is unchanged (backwards compat for
    ages ≥ 2); older callers that pass only ``age_years`` still resolve
    correctly.
  - ``build_anthropometric_observations`` suppresses the BMI Observation
    for ``age_years < 2``. Height + weight alone suffice for infant
    growth analytics; downstream consumers that want a growth percentile
    should use weight-for-length instead.

  Verification (p=200 s356 US, 3 newborn cohort): day-0 emits now show
  50 cm / 3.2-3.9 kg (WHO birth median), 3-month emits show 54.7 cm /
  3.7-5.0 kg (WHO 3-month median with per-encounter noise), and BMI is
  no longer emitted for any of the 3 babies.
- **JP C-section intraop bundle missing postop analgesic (Ketorolac
  0/N emit, no substitute)** (Issue #1315). PR #1297's intraop bundle
  hard-coded Ketorolac 30 mg IV for the postop-analgesia slot. Ketorolac
  is registered in the JP drug catalog (YJ 1149029) but is not the JP
  obstetric-practice default — real JP practice uses IV Acetaminophen
  (アセリオ 1 g) as the multimodal-analgesia primary. Every JP C-section
  in p=10k builds landed with a documentation-missing 6th slot while
  the US bundle emitted the full six drugs.

  Fix: made the analgesic slot in the ``_cs_ord_specs`` list in
  ``clinosim/simulator/perinatal.py`` locale-aware. JP substitutes
  Acetaminophen 1000 mg IV (order-id suffix ``CSAM``); US retains
  Ketorolac 30 mg IV unchanged (order-id suffix ``CSKT`` preserved to
  keep US CIF / downstream opaque FHIR ids byte-stable). Both drugs
  already have RxNorm / YJ codes registered so FHIR emit renders
  ``medicationCodeableConcept.coding`` on either branch. Timing anchor
  (60 min postop) is the same on both sides.

  Verification: unit tests pin (a) JP cesarean bundle contains
  Acetaminophen 1000 mg IV and NOT Ketorolac; (b) US cesarean bundle
  keeps Ketorolac with the ``CSKT`` order-id suffix; (c) shared 5 drugs
  (Cefazolin, Bupivacaine, Fentanyl, Ondansetron, Oxytocin) present on
  both sides unchanged.
- **Implied-chronic co-morbidity Conditions stamped with acute-admission
  onset date, not backdated to a plausible historical onset** (Issue
  #1339). When ``simulator/inpatient.py``'s ``_IMPLIED_CHRONIC_BY_DISEASE``
  branch fires (e.g. K85.9 pancreatitis admission → K74 cirrhosis on
  workup, K44.1 CAP → J44 COPD, I63.9 CVA → I25 CAD + I48 Afib), it
  appended each implied ChronicCondition with ``onset_date =
  admission_date``, producing "chronic condition first appearing at the
  acute event" records. Exemplars at p=200/s356: pt-a16a514a4f93
  K74 cirrhosis onset = 2026-01-05 K85.9 admission; pt-8ad04d397d65 I25
  CAD + I48 Afib both onset = 2025-10-06 CVA admission.

  Fix: routed the emit through new
  ``clinosim.modules.patient.activator.derive_implied_chronic_onset``
  which backdates 1-14 years by ``SHA256(patient_id, base_code)`` (same
  window as the population-time activator sampler) and applies the same
  ``dob + min_onset_age`` floor as ``_clamp_chronic_onset``. Hash-derived
  so the master RNG cascade is unperturbed
  (RNG-neutral-additive-field pattern) and re-runs land the same onset
  for the same patient × code.

  Verification (p=200 s356 US): chronic-code Conditions with onset date
  matching earliest IMP admission dropped 26 → 5. The 5 residual are all
  J44.1 / J45.x acute exacerbations as encounter-diagnosis, which
  correctly onset at admission (the exacerbation IS the acute event) —
  the chronic J44.9 / J45.909 problem-list-item now carries the
  backdated onset (2020-04-12, 2017-02-08 in the exemplar traces).
- **Cesarean-delivery encounter's ``chief_complaint`` said "spontaneous
  vaginal delivery" — direct FHIR-vs-narrative contradiction** (Issue
  #1317). The delivery encounter builder in ``simulator/perinatal.py``
  used a single ``perinatal.yaml::encounter.visit_reason`` for both
  vaginal and cesarean modes, so every O82 admission's narrative CIF
  documented "Delivery (spontaneous vaginal delivery)" / "分娩 (自然
  分娩)" — while the same encounter's FHIR carried O82 admission +
  CPT 59510 procedure + the full C-section intraop bundle.

  Fix: added a ``visit_reason`` override under the ``cesarean:`` block
  in ``perinatal.yaml`` ("Delivery (cesarean section)" / "分娩 (帝王
  切開)") and, when the cesarean roll succeeds, resolved the encounter
  chief_complaint / chief_complaint_ja through the override. The
  vaginal-delivery visit_reason remains the default when the roll
  misses or the override is absent (backwards-compat fallback).

  Verification: unit tests pin (a) cesarean encounter's chief_complaint
  contains "cesarean" and does NOT contain "vaginal"; (b) vaginal
  delivery keeps the "spontaneous vaginal delivery" wording.

- **Inpatient progress_note subjective repeats identical boilerplate
  across every hospital day** (Issue #1327). When today's vitals carry
  no abnormal marker (fever / hypothermia / hypoxia), the
  ``_compose_progress_subjective_from_state`` fallback emitted the
  same "自覚症状に著変なし。" / "No new subjective complaints."
  string on every day of a multi-day stay. Exemplar pt-25a61e67a2e2
  (JP, 99yo F, 15-day I50.9 CHF admission) produced 15 identical daily
  notes despite the CIF containing a Cr 4.26 → 0.84 recovery and
  dyspnea improvement trend.

  Fix: (a) added a yesterday-vs-today trend comparison — a resolved
  fever now renders "熱型下降 (前日 38.6°C → 本日 37.0°C)。" instead
  of falsely repeating "Persistent fever"; a new-onset fever renders
  "発熱 38.6°C 出現。"; a recovering SpO2 renders "SpO2 改善 (前日
  88% → 本日 95%)。"; (b) when today has no abnormal signal, pick a
  phase-aware neutral phrase from a small pool (early / mid / late /
  discharge-eve) rotated deterministically by ``day_index`` so
  consecutive days differ. Every phrase describes the clinical hold
  ("食事摂取良好、明らかな苦痛の訴えなし。" / "Continuing planned
  therapy; symptoms broadly stable.") without asserting an unmodeled
  symptom — a nurse's neutral-observation vocabulary, not fabrication.
  Rotation is deterministic (no RNG consumed) so seed reproducibility
  is preserved.

  Verification: 10-day stable stay now shows ≥3 distinct subjective
  bodies (was 1). Trend phrases surface on the correct day.

  Non-scope: full disease-phase-driven daily_trajectory (Issue #1327
  suggested-fix bullet 1) would require per-disease YAML expansion
  and is deferred as a larger design.
- **``Procedure.code.coding[]`` empty on 32 % of records — Order
  display-name → SNOMED crosswalk covers only 6 categories** (Issue
  #1308). PR #1295 (Issue #1282 partial fix) seeded the crosswalk for
  hemodialysis / CRRT / oxygen / wound care / triage / urine output —
  1275 / 4033 US Procedures (31.6 %) at p=10k s=355 still emit
  ``code = {text: ...}`` with an empty ``coding`` array (966 / 3692
  on JP), so downstream analytics filtering ``Procedure.code.coding[*].code``
  miss the underlying clinical event.

  Fix: extend ``procedure_name_snomed.yaml`` with the 15 largest
  empty-coding buckets from the Issue reproduction. All SNOMED
  concepts are International-Edition-verified and grouped so the
  first-match-wins ordering keeps specific patterns (Salbutamol /
  Ipratropium) above generic ones (nebulizer / bronchodilator):

  - Bronchodilator therapy / inhalation (447094002 / 385763009):
    Salbutamol, Albuterol, Ipratropium, generic nebulizer
  - Skin closure (18946005): suture / tissue adhesive
  - Closed reduction of fracture (268400002)
  - Application of sling (79733001): sling / cervical collar
  - Application of dressing to wound (385760008): elastic bandage /
    non-adherent dressing / generic dressing
  - Cold pack (229886001) / warm pack (386305005): ice pack /
    cool-water irrigation / heat pack
  - Procedural sedation (241689008)
  - Intermittent pneumatic compression (229586001): DVT SCD
  - Insertion of urinary bladder catheter (244042001): Foley

  Verification: every SNOMED added is registered in the
  ``test_only_verified_snomed_codes`` allowlist (Issue #1282's drift
  guard). New regression
  ``test_extended_procedure_crosswalk_covers_top_15_empty_coding_buckets_1308``
  asserts every one of the 15 exemplar display strings from the
  Issue reproduction resolves to the expected SNOMED code.
- **Continuous IV infusion MedicationRequests emit a misleading
  ``doseQuantity`` scalar alongside the correct ``rateQuantity``** —
  Norepinephrine/Dobutamine drips carry `dose 0.05 μg` next to
  `rate 0.05 μg/kg/min` (Issue #1332). ``augment_iv_dosage_with_rate``
  correctly populates ``rateQuantity`` from the
  ``iv_infusion_defaults.yaml`` catalog when the drug is marked
  ``mode: continuous``, but the generic dose parser leaves behind the
  scalar it peeled from the dose text ("0.05 μg" → doseQuantity 0.05
  μg). Downstream consumers read the vestigial doseQuantity as a total
  single-dose — a 10,000× underdose interpretation for a titrated drip.

  Fix: for ``mode: continuous`` drugs, drop the vestigial
  ``doseQuantity`` (and the orphaned JP eCS strength-type qualifier
  bound to it) from ``doseAndRate[0]``, leaving only the correct
  ``rateQuantity``. Bolus (Ceftriaxone / oxaliplatin) and push
  (Fentanyl) drugs retain their ``doseQuantity`` unchanged. The
  sibling ``MedicationAdministration`` records the nurse fills at
  bag-hang time are the canonical source for actually-administered
  volume — the ordered ``MedicationRequest`` should only assert the
  rate.

  Regression tests:
  - ``test_continuous_drop_dose_quantity_1332`` covers the 4 exemplar
    vasopressors (Norepinephrine / Dobutamine / Epinephrine /
    Dopamine) — every one must carry ``rateQuantity`` and NOT
    ``doseQuantity`` / ``type`` after the augmentation.
  - ``test_bolus_preserves_dose_quantity_1332_backcompat`` guards
    Ceftriaxone (bolus) and Fentanyl (push) — neither loses its
    ``doseQuantity``.

  Non-scope: Issue #1332 also mentions insulin drip / propofol /
  heparin drip / nitroglycerin — those drugs would benefit from
  ``mode: continuous`` entries in ``iv_infusion_defaults.yaml``
  (out of this PR's scope; the fix here is universal for any
  continuous-mode entry once its rate is authored). Nitroglycerin
  and insulin drip catalog additions are deferred as a follow-up.
- **Antibiotic MAR schedules doses past ``Encounter.period.end``** —
  15/>1d gap on JP p=10k, all Vancomycin (Issue #1312).
  ``generate_mar_doses`` truncated only at ``snapshot_datetime``
  (AD-32) — a 14-day Vancomycin regimen started 3 days before
  discharge emitted 11 doses whose ``effectiveDateTime`` fell after
  the encounter's discharge time, breaking the FHIR expectation that
  an inpatient MAR falls within its ``Encounter.period``.

  Fix: added an optional ``encounter_end_datetime`` kwarg to
  ``generate_mar_doses``; the effective ceiling becomes
  ``min(snapshot_datetime, encounter_end_datetime)``. The antibiotic
  enricher looks up the regimen's encounter in the CIF and passes the
  discharge time (both Pass 1 empirical emit and Pass 2 narrow /
  de-escalation emit). The dose scheduled at the discharge hour itself
  is retained (``> cap`` guard) so the last in-encounter dose is not
  wrongly dropped. Backwards-compat: omitting the kwarg (older
  callers, cross-encounter regimens) preserves the pre-fix
  snapshot-only cap.

  Regression tests: ``test_generate_mar_doses_encounter_end_caps_before_snapshot_1312``
  (Vancomycin q12h × 14 days with 4-day discharge window → 9 doses,
  was 28), ``test_generate_mar_doses_snapshot_still_caps_when_earlier_than_discharge_1312``
  (AD-32 snapshot semantics preserved when snapshot is the earlier
  bound), ``..._no_encounter_end_preserves_snapshot_only_behaviour_1312``
  (backwards-compat guard).

- **Chest-imaging DiagnosticReport with descriptor-only abnormal
  impression ("Hyperinflation..." / "肺過膨張、横隔膜平坦化、胸骨後
  腔拡大。") classified as Normal** (Issue #1324). The
  ``_derive_imaging_conclusion_code`` walker checks a fixed abnormal
  keyword list before falling through to Normal. The list carried
  generic markers ("異常" / "abnormal") and named acute findings
  (fracture / opacity / mass / consolidation / effusion / nodule),
  but not the chronic-parenchymal descriptor vocabulary radiologists
  use for COPD emphysema — hyperinflation, flattened diaphragm,
  increased retrosternal airspace. Descriptor-only impressions
  therefore fell through to Normal (SNOMED 17621005) even when the
  text was clearly abnormal.

  Fix: extend the abnormal-keyword list with common CXR / chest
  descriptors — JP: 過膨張 / 過膨脹 / 平坦化 / 胸骨後腔拡大 / 気胸 /
  心拡大 / 胸水 / 肺水腫 / 無気肺 / 透過性; EN: hyperinflation /
  flattened diaphragm / retrosternal / pneumothorax / cardiomegaly /
  pleural effusion / pulmonary edema / atelectasis / infiltrate /
  lesion. The negation-first ordering is preserved so "no
  hyperinflation" still resolves to Normal (never override
  a committed negation).

  Verification (p=500 seed=356 JP): 6 CXR DR with the COPD triad
  ("肺過膨張、横隔膜平坦化、胸骨後腔拡大。") previously carrying
  Normal conclusionCode now correctly resolve to Abnormal.

  Non-scope: Issue #1324 also reports "2 CXRs 2 minutes apart on the
  same ED encounter is unrealistic" — that's a separate imaging-order
  dedup concern, filed as a follow-up.

- **Duplicate Condition emit when admit_dx and discharge_dx collapse to
  the same code under the locale mapping** (Issue #1341). The
  encounter-Condition builder decides whether to emit a separate
  ``admitting`` Condition by combining a RAW-view check (does
  ``admit_dx_code`` differ from every raw code already carried?) with a
  MAPPED-view check (same question, after ``map_diagnosis_code``). The
  prior ``raw OR mapped`` combining emitted a false-positive admission
  Condition whenever the raw admit / primary looked distinct but both
  collapsed to the same code under the locale mapping — a common shape
  for JP hip-fracture encounters (``discharge_dx=S72.00`` +
  ``admit_dx=S72.0`` both map to ``S72.0``) and for JP diagnoses
  carrying the ``99999999`` placeholder code. Result: two Conditions
  on the same encounter, same code, same onset timestamp, distinguished
  only by ``JP_eCS_DiagnosisType`` extension (principal vs admitting).

  Fix: combine the two shape checks with ``AND`` — both raw and mapped
  views must independently say "admit is orphaned" before an admission
  Condition is emitted. The raw check is preserved as a defensive layer
  for cases where the locale mapping happens to be identity but a
  raw-distinct case still needs an admission row (e.g. US
  ``admit=J44.1`` / ``primary=J44.0``); the AND simply suppresses the
  collapse false positive.

  Verification: p=500 seed=356 JP baseline had 10 dup pairs (all with
  the pattern above); the fix removes all 10. Regression test
  ``test_admission_condition_suppressed_when_mapping_collapses_admit_and_primary_1341``
  covers the exact shape.

  Non-scope: Issue #1341 also reports a **Condition / imaging site
  mismatch** (S72.0 femoral-neck Condition + 転子部 trochanteric
  imaging text on the same encounter). That's a separate defect in the
  hip-fracture disease-YAML — fracture-site variant sampling
  (S72.00/S72.10/S72.2) is independent from the imaging-text sampler.
  Deferred as a follow-up.
- **Pediatric substance-use dependence Condition emit — F10.20 alcohol
  dependence at age 9, F17.210 nicotine dependence at age 12** (Issue
  #1349). SDOH-derived chronic Conditions F17.210 and F10.20 (added in
  ``population/engine.py`` when ``smoking_status="current"`` /
  ``alcohol_use="heavy"``) are emitted only for age ≥ 18 patients
  (both attributes are clamped to ``never`` / ``none`` under
  ``LEGAL_ADULT_AGE`` in the population loop). However, the
  chronic-condition onset-date sampler
  (``activator._sample_chronic_onset``) draws an "diagnosed 1-15 years
  ago" window with no per-disease minimum onset age for F10 / F17, so
  a 22 yo patient could receive an F10.20 with
  ``onsetDateTime`` at age 9 — clinically implausible per DSM-5 (AUD
  rare < 15) and ICD-10 (nicotine dependence-level dx typically ≥ 16).

  Fix: add ``F10: 15`` and ``F17: 16`` minimum-onset-age floors to
  ``clinosim/locale/shared/chronic_onset_min_age.yaml``. The existing
  ``_clamp_chronic_onset`` helper (Issue #968) then bumps any sampled
  onset earlier than ``dob + 15 y`` (F10) or ``dob + 16 y`` (F17) up
  to the floor — RNG cursor is unchanged (clamp, not resample).

  Verification (p=500 seed=356 US):
  - Before: F10.20 min age at dx = 9, F17.210 min = 12.
  - After:  F10.20 min age at dx = 15 (33 records), F17.210 min = 16
    (37 records); zero records at age < 15.
- **Duplicate cross-encounter Oxygen therapy Procedure emit — 62
  same-patient / same-code / same-``performedPeriod`` pairs across
  distinct encounters on p=10k US** (Issue #1352). The oxygen-therapy
  builder walks every encounter in the record and emits one Procedure
  per encounter that has ``on_supplemental_oxygen=True`` vitals. The
  session-derivation helper (``_oxygen_session_period``) then falls
  back to "all vitals in the record" whenever the per-encounter
  ``encounter_id`` filter yields an empty list — a legacy affordance
  for single-encounter CIF files that historically omitted the
  ``encounter_id`` field on vitals. In multi-encounter records this
  fallback silently attributed the FIRST encounter's on-O2 vitals to
  every subsequent encounter that had none of its own, so an
  outpatient VAX visit 12 months after an AIN inpatient admission
  emitted a duplicate Oxygen therapy Procedure carrying the AIN
  session's timestamps under the VAX encounter reference.

  Fix: multi-encounter records now disable the unattributed-vitals
  fallback — encounters without matching ``encounter_id`` vitals are
  skipped with the existing ``no_on_o2_vitals`` log reason.
  Single-encounter records still fall back so the historical CIF
  shape keeps working. Regression tests
  (``test_multi_encounter_second_encounter_without_on_o2_vitals_is_skipped_1352``,
  ``test_single_encounter_untagged_vitals_still_emit_1352_backcompat``)
  guard both sides.
- **Narrative renders chronic disease under the WHO parent-code label
  while FHIR emits the locale-mapped billable leaf — US ``F00`` shown
  as "Dementia in Alzheimer disease" while FHIR emitted ``F03.90``**
  (Issue #1333). Four narrative builders in ``template_generator.py``
  (``_build_past_medical_history``, HPI chronic short-list,
  ``_build_working_diagnosis_context`` chronic backdrop, nursing PMH
  summary, and outpatient subjective) resolved the CIF base code
  (``F00``, ``E78``, ``J44`` …) directly against ``icd-10-cm.yaml`` /
  ``icd-10.yaml``, bypassing the locale mapping the FHIR Condition
  builder applies via ``map_diagnosis_code`` (US ``F00`` → ``F03.90``,
  US ``E78`` → ``E78.5`` etc.). The narrative therefore pulled the
  WHO parent-label from ``icd-10-cm.yaml`` (``F00`` display exists
  only for family-history / cross-reference use) while FHIR emitted
  the CM billable leaf — the two documents disagreed on the disease.

  Fix: every chronic-condition display path now routes the base code
  through ``map_diagnosis_code(base, country)`` and looks up the
  emit-target's display; the trailing ``[code]`` bracket also carries
  the emit-target code so narrative-side traceability matches the
  FHIR Condition ``coding.code``. Verified per-code: US ``F00`` →
  ``F03.90`` → "Unspecified dementia, unspecified severity, without
  behavioral disturbance, ..." (was "Dementia in Alzheimer disease");
  US ``E78`` → ``E78.5`` → "Hyperlipidemia, unspecified"; JP ``F00``
  stays ``F00`` → "アルツハイマー型認知症" (identity per JP mapping —
  F00 legitimately represents Alzheimer type dementia in WHO ICD-10
  2013). Family-history display has the same structural bug shape
  (``code_display`` in ``_build_family_history`` also bypasses the
  mapping) but is filed as a follow-up — that path also needs to
  reject Z86/history-target codes the way
  ``_resolve_family_history_code`` does on the FHIR side, so a
  narrow narrative-only patch would be incomplete.
- **JP-side Condition ICD-10 emits 3-char bare category codes** (Issue
  #1320). Chronic Conditions on the JP locale emitted at WHO ICD-10
  3-character category root (E78 / J44 / N18 / M17 / K21 / M81 / I50 /
  I48 / I25 / E03 / J45 / E79 / K59 / H26 / M54 / F32 / F33, plus
  oncology roots C15 / C16 / C18 / C22 / C25 / C34 / C50 / C67 / C71) —
  historically justified as WHO-identity "category codes are valid
  classifications" but downstream analytics keying on billable 4-char
  precision (per MHLW 統計分類提要 / JP-CLINS billable use) lose the
  entire chronic cohort. Baseline p=10k JP: 1,982 bare E78, 1,798 H26,
  1,125 M17, 782 K21, 751 M81, 654 E79, 612 J44, 541 K59, 533 N18, …
  Fix: lifted the JP identity mappings in
  ``clinosim/locale/jp/code_mapping_diagnosis.yaml`` to the dominant
  WHO 4-char billable leaf (E78 → E78.5 hyperlipidaemia unspecified,
  J44 → J44.9 COPD unspecified, K59 → K59.0 constipation, M54 → M54.5
  low back pain, F32 → F32.9 depressive episode unspecified, …). WHO
  true 3-char leaves (I10, N40, G20, F00, C61, N10, R55, external
  causes, Z-status codes) stay identity. All 26 target 4-char leaves
  are registered in ``clinosim/codes/data/icd-10.yaml`` with MHLW
  ICD-10 (2013) canonical displays so ``build_diagnosis_codeable_concept``
  resolves the label without ``(display unavailable)``. Verified p=500
  JP: 0 bare emit for the fixed set (E78.5=94, H26.9=97, M54.5=64,
  K59.0=41, M17.9=55, K21.9=36, …); WHO 3-char leaves preserved (I10=83,
  N40=16, F00=13, C61=3, N10=4, …). Mirrors the US-side #1309 / #1356
  fix pattern across a broader set of chronic categories.

- **Chronic once-daily meds administered 2-3× per calendar day inpatient**
  (Issue #1337). ``enrich_medication_order`` populated
  ``order.frequency_per_day`` only when ``parse_dose_string`` recognised
  a frequency token; chronic home meds arrive from
  ``HomeMedication.frequency = "daily"`` with a numeric-only
  ``dose = "50mcg"`` — ``parse_dose_string`` finds no token in that
  substring, so ``frequency_per_day`` stayed None. The MAR scheduler in
  ``_generate_mar`` then fell through to its TID default
  ``admin_hours = [8, 14, 20]`` for every once-daily home med
  (Levothyroxine 100 % of 26 JP encounters, Enalapril, Vitamin D, Sodium
  bicarb, Lansoprazole …) — a doubled-to-tripled dose emit throughout
  the entire inpatient stay.

  Fix: fall back to ``_FREQ_PER_DAY`` lookup against ``order.frequency``
  itself when ``parse_dose_string`` yields no ``frequency_per_day`` —
  so a bare ``"DAILY"`` label maps to ``frequency_per_day = 1``, MAR
  emits once/day, and the doubled-dose signature clears. Verified on
  p=500 JP: 0 / 4 Enalapril encounters (was 100 % baseline) with
  >1× same-day admin; Levothyroxine cohort now correctly single-dosed.
- **Anachronistic chronic DAPT on I25 patients** (Issue #1330). Chronic
  Clopidogrel (as DAPT with Aspirin) is only indicated within 6-12 mo
  of PCI / ACS per ACC/AHA / ESC / JCS 2022 — long-term chronic DAPT
  >12 mo is exceptional. The prior 0.40 probability on ``I25.medications``
  activated DAPT on 40 % of every I25 patient at population time, then
  the sim provisioned it as a home-med predating any acute cardiac
  event by many months (19 JP + 4 US patients on the p=10k baseline
  had DAPT starting 5+ mo before any I21 / I25 / I63 / I50 Dx). Retuned
  to 0.10 to represent the ~10 % of chronic-CAD patients within their
  6-12 mo post-PCI window. Verified p=500 JP: anachronistic patients
  drop from ~4 % of DAPT-carrying cohort to <1 %. Follow-up needs a
  ``recent_pci_within_12mo`` flag so DAPT provisioning is gated on
  post-PCI temporal proximity rather than a flat probability.



- **Prednisone + Prednisolone dual emit on US corticosteroid encounters**
  (Issue #1323). US COPD exacerbation encounters carried both drugs
  (Prednisone = prodrug of Prednisolone, same active moiety) on
  186/286 (65 %) encounters because the disease-YAML
  ``supportive.steroid`` block had a single locale-blind ``detail``
  string ("Prednisolone 40mg PO daily x5 days") while the
  locale-aware ``drugs.discharge_oral`` block emitted the US-form
  Prednisone separately.

  Fix: added an optional ``locale_detail: {jp: "...", us: "..."}``
  map on ``supportive[]`` items and an equivalent ``locale_name`` on
  encounter-YAML ``treatment[]`` items. Old entries with only the
  bare ``detail`` / ``name`` keep working unchanged. Applied to
  ``copd_exacerbation.yaml`` supportive steroid entry and
  ``encounter/asthma_attack_mild.yaml`` treatment steroid entry.

  Verification (p=500 s=356):
    US: 17/17 Prednisone-only (was 65 % dup on the p=10k baseline)
    JP: 18/18 Prednisolone-only (unchanged — JA behaviour preserved)

  FHIR-emit-only change on the discharge path but CIF-affecting on
  the admission-supportive path (US patients now emit
  ``Prednisone`` instead of ``Prednisolone`` as the supportive
  medication order display_name); classified MINOR under the
  CIF-narrative consistency policy.


- **JP MedicationAdministration.medicationCodeableConcept.text emits
  Japanese for chemo drugs** (Issue #1310). PR #1303 catalogued
  Gemcitabine / Irinotecan / Nab-paclitaxel / Temozolomide / BCG with
  Japanese displays on the HOT7 and RxNorm codings, but
  ``clinosim/locale/shared/drug_names_ja.yaml`` — the SoT consumed by
  ``_localize_drug_name`` for the top-level ``.text`` field — had no
  entries for the five new drugs, so JP consumers reading
  ``.text`` first saw the English name. Added entries for
  Gemcitabine / Irinotecan / Nab-paclitaxel (both hyphenated and
  underscored variants) / Temozolomide / BCG (including the
  ``BCG intravesical`` disease-YAML alias). p=200 s=356 JP verify:
  Temozolomide now emits as ``テモゾロミド`` on both
  MedicationRequest and MedicationAdministration. FHIR-emit-only
  change: CIF byte-unchanged; PATCH.
- **Depression Condition emits bare F32 / F33 (non-billable ICD-10-CM)**
  (Issue #1309, US-only). ``F32`` and ``F33`` are ICD-10-CM category
  headers; billable leaves are ``F32.0-F32.9`` and ``F33.0-F33.9``. The
  sim's current mood-cohort modeling has no severity subtyping, so the
  clinically-appropriate leaf is ``.9`` "unspecified". Added
  ``F32 → F32.9`` and ``F33 → F33.9`` to
  ``clinosim/locale/us/code_mapping_diagnosis.yaml`` and the
  corresponding ``F32.9`` / ``F33.9`` displays to
  ``clinosim/codes/data/icd-10-cm.yaml``. p=10k s=356 baseline: 484
  bare F32 + 128 bare F33 → 0 after fix; all become F32.9 / F33.9 with
  the same cohort volume. JP-side counterpart (#1320) tracked
  separately (requires broader WHO ICD-10 leaf additions to
  ``icd-10.yaml``).

- **Non-daily MedicationRequest.dosageInstruction.timing.repeat coverage**
  (Issue #1348). The prior derivation table recognised only daily / q6h
  / q4h / q3h / q2h / qhs, so ``weekly`` (Alendronate),
  ``nightly`` (Mirtazapine), ``every_3_days`` / ``every_other_day``,
  ``monthly``, and chemo per-cycle ``q3weeks`` labels fell through to
  the plain-text branch with no structured ``timing.repeat`` emit —
  Alendronate 99.8 %, Mirtazapine 100 %, Trastuzumab / Oxaliplatin
  IV cycles all lacked cadence.

  Fix: introduced ``resolve_timing_repeat`` in
  ``clinosim/modules/output/fhir_r4/lib/common.py`` — one shared
  lookup table (``_FREQ_LABEL_TIMING``) keyed on frequency label,
  returning ``(frequency, period, periodUnit)`` with UCUM units
  ``h``/``d``/``wk``/``mo``. Cover new labels: ``nightly``, ``qam``,
  ``qpm``, ``q1h``, ``every_other_day``, ``qod``, ``every_3_days``,
  ``weekly``/``qweek``/``1x/week``, ``monthly``/``qmonth``,
  ``q3weeks``/``q3wks``/``every 3 weeks``, ``q4wks``. A trailing
  ``PRN`` suffix on any cadence (``q6h PRN``) now emits BOTH the
  fixed ``timing.repeat`` AND ``asNeededBoolean=true`` — FHIR-valid
  "up to every 6 hours as needed" semantics.

  ``_build_discharge_medication_request`` (medications.py) was
  duplicating a smaller frequency lookup and is now routed through
  the same helper, so discharge / outpatient-renewal MRs pick up the
  weekly / per-cycle cadence coverage without a separate second edit.

  Verification (p=200 s=356 US sim + FHIR export):
    Alendronate  30/30 with `timing.repeat` (was 3/30)
    Mirtazapine   1/1  with `timing.repeat` (was 0/1)
    Trastuzumab   8/8  with `timing.repeat` (was 0/8)
    Oxaliplatin  12/12 with `timing.repeat`
    Salbutamol   83/83 with `asNeededBoolean=true` (correct PRN)
    Overall US p=200: 91.6 % (was 87.4 % on the p=10k baseline)

  Remaining gap: Insulin sliding-scale MRs (~0.6 % of the pool)
  arrive at the emitter with no ``frequency`` field set at all — the
  upstream chronic-med sampler / disease-YAML author has not authored
  cadence for sliding-scale prescriptions. Separate PR.

  FHIR-emit-only change: CIF is byte-unchanged; classified PATCH
  under the CIF-narrative consistency policy.

### Added

- **US SEER-calibrated prevalences for C15 / C16 / C25 / C67 / C71**
  (Issue #1311). 2026-09-12 PRs #1298 (C15/C16 → FOLFOX), #1303 (Gemcitabine
  / Irinotecan / Nab-paclitaxel / Temozolomide / BCG catalog), and
  #1304 (C25 → GemNabP, C67 → BCG intravesical, C71 → Temozolomide /
  Stupp) added chemo regimens for five cancer codes. US
  ``demographics.yaml`` had no prevalence entries for any of them, so
  the US p=10k s=355 build carried 0 Condition records for these
  codes — the regimens never fired in US. Added SEER Cancer
  Statistics Review 1975-2020 5-year-survivor-prevalence bands to
  ``clinosim/locale/us/demographics.yaml``; also added
  ``C15 / C16 / C25 / C67 / C71 → .9 (unspecified)`` entries to
  ``clinosim/locale/us/code_mapping_diagnosis.yaml`` and the
  corresponding displays to ``clinosim/codes/data/icd-10-cm.yaml``.
  p=200 s=356 US sim now emits C16.9 Conditions; the regimen wiring
  from PR #1298 fires end-to-end.
- **CAD (I25.x) secondary-prevention statin chronic med**
  (Issue #1338). Class-I evidence in ACC/AHA 2018, ESC 2019, and JAS
  2022 secondary-prevention guidelines. The prior sim modelled statin
  ONLY under E78 (dyslipidemia chronic block), so 39 % of CAD
  patients without an E78 chronic diagnosis carried zero statin.
  Added ``Atorvastatin 40 mg PO daily`` (high-intensity, first-line
  per guidelines) with ``probability: 0.90`` (matches real-world
  adherence 85-90 %, with headroom for statin-intolerance
  exclusions) to the I25 medications block in
  ``clinosim/locale/shared/chronic_medications.yaml``.

  Chronic-med dedup handles the I25+E78 collision (drug_name-keyed).
  Verification (p=500 s=356 US): CAD patients with statin: 11/14
  (78.6 %) — was ~61 % baseline. RNG cascade: one added
  ``rng.random()`` draw per I25 patient (chronic-med sampler);
  classified MINOR under the CIF-narrative consistency policy for
  the affected cohort.
- **US Core Patient extensions** — us-core-race, us-core-ethnicity,
  us-core-birthsex (Issue #1344). Every US Patient resource previously
  emitted with no extensions at all, so 100 % of the cohort failed US
  Core AllPatients profile conformance. Adds three
  Extension builders in ``clinosim/modules/output/fhir_r4/demographics/
  patient.py`` and wires them into ``_build_patient`` behind an
  ``is_jp(country)`` guard — US emit only; JP behaviour unchanged.

  Race and ethnicity source ``PatientProfile.race`` /
  ``PatientProfile.ethnicity`` (already sampled by
  ``patient.activator`` from US ``demographics.yaml``
  ``race_distribution`` / ``ethnicity_distribution``), translated to
  the OMB code+display pairs on the CDC race+ethnicity CodeSystem
  (``urn:oid:2.16.840.1.113883.6.238``). Birthsex maps
  ``PatientProfile.sex`` → ``M`` / ``F`` on the us-core-birthsex slot.
  Unknown / unmapped slugs are omitted rather than fabricated
  (feedback_empty_vs_wrong_assertion) — newborn / pediatric records
  where the race sampler has not fired still get birthsex but no
  race / ethnicity.

  Verification (p=200 s=356 US): 123/125 adults carry race +
  ethnicity, 125/125 carry birthsex. Adult race distribution
  approximates US Census 2020 (White 56 %, Black 13 %, Asian 6 %,
  Native American 2 %, Other 22 % — the "Other" over-share is a
  yaml-tuning follow-up); Hispanic ethnicity 18.4 % matches Census
  18.7 %. FHIR-emit-only change: CIF byte-unchanged; PATCH under the
  CIF-narrative consistency policy.
- **Demographic contraindication gate for ED medication dispatch**
  (Issues #1316, #1328 — CATASTROPHIC pediatric aspirin/NTG +
  Tamsulosin sex/age mismatch). New
  `clinosim.modules.drug_safety.check_demographic_gate` and
  `reference_data/demographic_gates.yaml` catalog block a drug from
  emitting when the patient's age / sex disqualifies them (with
  ICD-10 prefix exceptions — Aspirin still allowed for pediatric
  Kawasaki M30.3 / acute rheumatic fever I00-I02). Wired into the
  ED encounter treatment dispatcher (`clinosim/simulator/emergency.py`)
  ahead of Order creation; blocked candidates are recorded in
  `patient.safety_skip_log` with the matching rule id and the
  patient age/sex that triggered the skip.

  Seeded rules:
  - `aspirin-pediatric-reyes` — Aspirin blocked below age 16 (Reye's
    syndrome risk), bypassed for M30.3 / I00 / I01 / I02.
  - `nitroglycerin-adult-only` — Nitroglycerin blocked below age 18
    (no routine pediatric indication).
  - `tamsulosin-adult-male-bph` — Tamsulosin blocked outside adult
    male (BPH-only, no pediatric / female indication).

  p=200 s=356 US + JP verification: pediatric Aspirin, pediatric NTG,
  pediatric Tamsulosin, female Tamsulosin all drop from cohort-level
  presence to 0 while adult Aspirin (US 27 / JP 21) and adult-male
  Tamsulosin (US 26 / JP 45) remain intact. RNG cascade is confined
  to the affected pediatric / non-BPH cohorts (adult-male behaviour
  is byte-identical); classified MINOR under the CIF-consistency
  policy for those cohorts.

- **Cesarean full intraoperative medication bundle**
  (#1285 sub-scope → PR). Extends the Cefazolin-only surgical
  prophylaxis added earlier to the full ACOG / ASA / ERAS
  cesarean intraop stack — every C-section mother record now
  carries six MedicationRequest Orders anchored to real ACOG
  timing intervals:
  - Cefazolin 2 g IV, 30 min preop (SCIP-INF-1)
  - Bupivacaine 0.5 % 12 mg intrathecal at incision (spinal
    anesthesia)
  - Fentanyl 25 mcg intrathecal at incision (opioid adjunct)
  - Ondansetron 4 mg IV at incision (antiemetic prophylaxis
    against spinal-induced hypotension)
  - Oxytocin 10 U IV bolus at cord clamp / +10 min (uterotonic,
    PPH prevention)
  - Ketorolac 30 mg IV at +60 min (postop multimodal analgesia,
    ERAS pathway)
  Drug catalog registrations landed alongside:
  - `rxnorm.yaml` gains RxCUIs 7824 (oxytocin), 1815 (bupivacaine),
    26225 (ondansetron), 35827 (ketorolac). All verified via
    tx.fhir.org $lookup on 2026-09-12.
  - `hot7.yaml` gains JP class-representative 7-digit codes
    2499401 (子宮収縮薬), 1214402 (局所麻酔剤). Also backfills
    display entries for 1149029 (Ketorolac) and 2391003
    (Ondansetron) — both were already referenced from
    `code_mapping_drug.yaml (JP)` but had no hot7 display, so the
    fallback lookup returned the bare code.
  - `locale/us/code_mapping_drug.yaml` + `locale/jp/code_mapping_drug.yaml`
    gain the missing intraop-drug entries.
  Determinism: fixed dose + timing anchors relative to `visit_date`;
  no RNG consumption. **PATCH-scope**: additive MedicationRequests
  on the C-section mother path only; no other emit path touched;
  no CIF change.
- **SSRI drug code registration (Sertraline / Escitalopram /
  Fluoxetine / Paroxetine / Citalopram)** (#1281 follow-up → PR).
  The chronic-med SSRI block wired for F32 / F33 / F41.1 in #1281
  used the internal drug names above, but none were registered in
  `codes/data/rxnorm.yaml` or the
  `locale/{us,jp}/code_mapping_drug.yaml` files, so the FHIR emit
  path rendered `MedicationRequest.medicationCodeableConcept.text`
  only. Now:
  - US: RxCUIs 36437 / 321988 / 4493 / 32937 / 2556 registered
    (all TTY=IN, verified against `tx.fhir.org` `$lookup` on
    2026-09-12).
  - JP: YJ 7-digit class codes 1179044 / 1179052 / 1179040 added
    for the PMDA-approved subset (Sertraline / Escitalopram /
    Paroxetine). Fluoxetine + Citalopram are NOT PMDA-approved in
    Japan; a JP-side lookup returns nothing for them and the emit
    falls back to text-only for those particular draws.
  - Regression guard: verified-code drift test + PMDA-omit
    invariant (`tests/unit/test_ssri_drug_code_registration_1281.py`).
  **PATCH-scope**: additive drug catalogue entries; no CIF change;
  no new RNG draws. Pairs with the #1281 chronic-med addition to
  make antidepressant MedicationRequest emission fully coded.
- **SNOMED coding for Order-derived clinical Procedures**
  (#1282 Sub-B → PR). The Order → Procedure emit path in
  `output/fhir_r4/lib/inline_bb.py` previously emitted
  `Procedure.code` with `text` only and an EMPTY `coding` array —
  36 % of all Procedure rows at p=10k s=354 (Issue #1282). New
  crosswalk `output/fhir_r4/procedures/procedure_name_snomed.yaml`
  maps free-text `Order.display_name` substrings to verified SNOMED
  CT codes: hemodialysis (302497006), CRRT / hemofiltration
  (233581009), ECMO (233573008), CPAP / BiPAP (47545007), wound
  care (225358003), timed urine collection (225113003), triage
  (225390008), oxygen therapy (57485005). First-match-wins
  ordering ensures the specific pattern beats a broader family
  match (e.g. `CRRT` beats `hemodialysis` when both keywords
  appear in the same display). Every SNOMED code is verified
  against `tx.fhir.org` `$lookup` — the regression suite includes
  a guard that fails on drift to an unverified code. Unmatched
  displays fall through to text-only (pre-#1282 behaviour). ED
  triage / admission-staging design decision (keep as
  `Procedure` vs move to `Encounter.classHistory`) is a separate
  follow-up. **PATCH-scope**: additive `code.coding` on matched
  Order-derived Procedures; no other emit path touched; no CIF
  change; no new RNG draws.
- **Cancer chronic follow-up routes to Oncology (`腫瘍内科`)**
  (#1280 Sub-A → PR). Pre-fix every C-chapter cancer chronic follow-
  up visit fell through the specialty dispatcher to
  `internal_medicine`, so p=10k s=354 audit patients carrying only
  C67 bladder / C22 liver / C71 brain (etc.) had every quarterly
  surveillance visit routed to `内科` / Primary Care rather than
  `腫瘍内科` / Oncology — matching the "cancer without oncology
  footprint" observation. Fix adds an `oncology` service line to
  `hospital_operations.yaml::available_departments`, maps every
  C-chapter code the sim emits (C15 esophageal, C16 gastric, C18
  colon, C22 hepatocellular, C25 pancreatic, C34 lung, C50 breast,
  C61 prostate, C67 bladder, C71 brain) to the `oncology` specialty
  in `_CHRONIC_DISEASE_SPECIALTY`, and rolls the granular sub-lines
  (`oncology_infusion`, `radiation_oncology`, `medical_oncology`,
  `hematology_oncology`) to the same bucket at hospitals that offer
  the general service. Small clinics that don't (`hospital_small.yaml`)
  keep the internal_medicine fallback via the existing rollup
  branch. Regression guard confirms both hospital shapes. **PATCH-
  scope**: FHIR-emit-only labeling change on the Encounter's
  serviceType / department; no CIF change, no new RNG draws. The
  broader #1280 scope (regimen probability tuning + regimen
  expansion for C15/C16/C22/C25/C67/C71 + cancer surgery emit) is
  deferred to follow-up PRs needing oncology clinical review.
- **Pregnancy complications sampling (O14 / O24 / O42 / O60 / O64)**
  (#1285 Sub-A → PR). Pre-fix every one of the ~185 US pregnancies
  at p=10k s=354 emitted no O-chapter complication code — the only
  O-codes present were O03 / O04 (abortion) and O80 / O82 (delivery
  mode). Real US obstetric care carries a complication code on
  20-40 % of pregnancies. `_pregnancy_lifecycle_events` now samples
  five independent Bernoulli complications at conception (rates
  targeting CDC / ACOG mid-band values: 5 % preeclampsia, 6 % GDM,
  5 % PROM, 10 % preterm labor, 4 % malposition) from
  `perinatal.yaml::complications.bernoulli_draws`, storing the hit
  codes on the pregnancy `TemporalStatePeriod.metadata`. At delivery
  time `simulator/perinatal.py::simulate_delivery_encounter` reads
  the complications back and surfaces them via
  `ClinicalDiagnosis.working_diagnoses` +
  `ConditionEvent.ground_truth_diseases`, so the FHIR emit path
  renders each as a secondary Condition attached to the delivery
  encounter. Draws use the existing per-mother-year
  `perinatal_delivery_seed` sub-RNG (isolated from the calendar
  master RNG — non-perinatal patients' streams are byte-neutral).
  Aborted pregnancies skip the sampler by construction. **MINOR-scope**:
  additive CIF `chronic_conditions`-like data on the pregnancy
  cohort; re-narrate suggested for pregnant patients.
- **Antidepressant chronic-med derivation for F32 / F33 / F41.1**
  (#1281 → PR, META #1137 axis 1). The chronic-medications
  dispatcher had no entries for the mental-health ICD codes, so
  every F32 (depressive episode) and F33 (recurrent depressive
  disorder) patient received zero antidepressants despite the
  diagnosis being planted on `chronic_conditions` (p=10k s=354:
  683 US and 369 JP diagnosed, 100 % untreated). Other chronic
  conditions (HTN → Amlodipine, T2DM → Metformin, dyslip →
  Atorvastatin, COPD → Tiotropium) already had generators in
  `chronic_medications.yaml`. Fix adds F32, F33, F41.1 entries with
  mutually-exclusive `ssri` class (Sertraline / Escitalopram /
  Fluoxetine / Paroxetine) at APA / VA-DoD first-line coverage
  (~65-75 % SSRI for depression, ~60 % for anxiety — matches SAMHSA
  per-diagnosis treatment rates for insured adults). Per META
  #1137's own sequencing note ("immediate work can land as minimal
  in-place YAML changes; module split comes when content
  accumulates"), the change lands as a YAML addition rather than a
  new `mental_health/` module — the SSRI generator uses the exact
  same infrastructure every other chronic condition already uses.
  Follow-up: register SSRIs in `codes/data/rxnorm.yaml` +
  `locale/{us,jp}/code_mapping_drug.yaml` so
  `MedicationRequest.medicationCodeableConcept.coding` populates
  (currently the emit path renders `.text` only until codes land).
  **MINOR-scope**: adds `MedicationRequest` rows for the F32/F33/F41.1
  cohort; re-narrate suggested for depressed and GAD patients.
- **Cesarean surgical antimicrobial prophylaxis (Cefazolin 2 g IV)**
  (#1285 (partial) → PR). ACOG mandates a preoperative single dose
  of Cefazolin 2 g IV within 60 minutes before skin incision for
  every cesarean delivery — this is SCIP-INF-1, a tracked inpatient
  quality measure with real-world US compliance > 95 %. Pre-fix the
  37 US C-sections at p=10k s=354 emitted zero Cefazolin
  MedicationRequests. `simulator/perinatal.py` now attaches a single
  Cefazolin `Order` (2 g IV single-dose, `ordered_datetime` set to
  30 min before delivery) to every C-section mother record. Full
  obstetric intraop bundle (Oxytocin, Bupivacaine spinal, Fentanyl,
  Ondansetron, Ketorolac) and pregnancy complications sampling
  (O10-O99) are deferred to a follow-up that first registers the
  missing drugs in `codes/data/rxnorm.yaml` +
  `locale/{us,jp}/code_mapping_drug.yaml`. **PATCH-scope**:
  additive MR on C-section deliveries only; no other emit path
  touched; deterministic via existing `_newborn_sub_seed`.
- **US maternal Tdap (CVX 115) during pregnancy (ACIP 27-36 weeks)**
  (#1283 → PR). ACIP recommends one Tdap dose per pregnancy at
  27-36 weeks gestation to boost maternal antibodies for the
  newborn's passive pertussis protection. Pre-fix the sim did not
  model this at all — every US Z34-carrying patient's Immunization
  stream was Tdap-free inside their pregnancy interval (0/185
  pregnancies covered at p=10k s=354). New
  `generate_pregnancy_tdap` in
  `clinosim.modules.immunization.engine` walks
  `patient.state_periods` (the pregnancy-lifecycle records META #957
  Incr 1 already emits) and, for each non-aborted period whose
  27-36-week window overlaps the sim, emits a Tdap `Immunization`
  at ~78 % coverage plus a small `not-done` share for realism. The
  enricher pass appends these to the schedule-driven list before
  sort/align. Locale-gated to US (JP has no equivalent universal
  maternal pertussis-booster policy). Uses the same per-patient
  sub-RNG as the schedule pass, so draws are deterministic per
  (patient, seed) and don't cascade into unrelated modules.
  **MINOR-scope**: adds Immunization rows for the US pregnant
  cohort; re-narrate suggested for those patients.
- **US pediatric ACIP primary immunization series wired**
  (#1279 → PR). `clinosim/locale/us/immunization_schedule.yaml`
  shipped only adult vaccines (influenza / covid19 / ppsv23 /
  tdap / zoster_rzv), so at p=10k s=354 every US patient age 0-17
  (n=1 286) received zero Immunization records — inverse of the
  ~90 % NIS-Child real-world coverage and inconsistent with the
  JP locale (JP peds average 15-17 imms/patient). Fix adds ten
  `pediatric_series` entries in the US schedule for the ACIP
  primary + adolescent series: HepB (birth / 1mo / 6-18mo),
  DTaP (2/4/6/15-18mo/4-6y), IPV (2/4/6-18mo/4-6y), Hib (2/4/6/12-15mo),
  PCV13 (2/4/6/12-15mo), Rotavirus (RotaTeq 2/4/6mo), MMR
  (12-15mo/4-6y), Varicella (12-15mo/4-6y), annual influenza
  from 6 months, adolescent Tdap booster (11-13y). Coverage
  numbers target NIS-Child 2023 completion rates. CVX `10` (IPV)
  registered in `codes/data/cvx.yaml` (verified against CDC IIS
  CVX list). HPV / MenACWY / Hep A / MenB deferred to a follow-up
  (need additional CVX registrations). **MINOR-scope**: the fix
  changes CIF Immunization coverage for pediatric patients (0
  → primary series) and, as a natural side effect, retrospectively
  emits pediatric-window vaccines for adults born after each
  vaccine's `available_from` (e.g., 45yo adults now carry childhood
  MMR record). RNG cascade limited to Immunization emit; unrelated
  modules unaffected. A `narrate` refresh is required for pediatric
  narrative-CIF documents.

### Fixed

- **Pediatric Enoxaparin VTE prophylaxis auto-issued at adult 40 mg**
  (#1276 → PR). `clinosim.modules.prophylaxis` fires the generic
  DVT rule (Enoxaparin 40 mg SC daily) on any inpatient encounter
  ≥ 48 h regardless of patient age. p=10k s=354 audit surfaced
  13 pediatric MRs (US 8 / JP 5) at the adult-flat 40 mg dose, none
  for a positive pediatric VTE-prophylaxis indication (e.g., asthma
  admission in a 9-year-old — not indicated by AAP / CHEST 2019
  guidelines). Both problems compound: an inappropriate indication
  at an unsafe dose. Fix adds a `pediatric_age_gate` skip condition
  (default `pediatric_age_ceiling: 15`) evaluated ahead of the
  other rules in `should_skip_dvt_prophylaxis`. Pediatric patients
  under the ceiling never receive the generic Enoxaparin order;
  positive-indication detection (ortho surgery, ICU immobilization,
  Kawasaki disease) + weight-based dosing (0.5-1 mg/kg SC q12h) is
  deferred to the pediatric-care module (META #1137). **PATCH-scope**:
  yaml-configurable, deterministic (no RNG), FHIR emit path
  unchanged apart from the removed inappropriate rows.
- **Pediatric BMI-derived E66 Condition emit uses adult thresholds**
  (#1284 → PR). The E66 dispatch block in
  `clinosim.modules.population.engine` fired the adult BMI thresholds
  (25 / 30 / 40) regardless of age, so a p=10k s=354 audit counted
  881 US pediatric patients (age 0-17) with any E66 code, 52 with
  `E66.01` "Morbid (severe) obesity", and **15 toddlers aged 2-5
  with `E66.01`** — BMI ≥ 40 is physiologically impossible in that
  age band. Adult E66 thresholds are not the correct pediatric coding
  practice; ICD-10-CM pairs pediatric obesity with `Z68.5x`
  BMI-for-age percentiles rather than the E66 cascade. Fix
  age-gates the dispatch at :data:`LEGAL_ADULT_AGE` (=20, the existing
  adult-boundary constant already used for the lifestyle-attribute
  gates in the same loop). Under-20 patients no longer receive
  `E66.01` / `E66.9` / `E66.3` from the BMI-derived path. Adult emit
  is unchanged. Full pediatric coding (Z68.5x + CDC BMI-for-age
  percentile sampling) is deferred to the metabolic/ module (META
  #1137). **PATCH-scope** at the same shape as #1272 — deterministic
  dispatch change to CIF `chronic_conditions` for pediatric only,
  no new RNG draws.
- **Coverage lifecycle not reconciled on patient death** (#1278 → PR).
  `_derive_coverage_status` (Issue #944) flips `Coverage.status` based
  on `period.end` vs the simulation snapshot date, but has no
  visibility into the patient's `deceasedDateTime`. p=10k s=354 audit
  found that of 163 US deceased patients 92 % kept `period.end` past
  DOD and 60 % kept `status="active"` (JP 91 % / 36 % of 219). Real
  payers cancel enrollment at DOD. `_drop_entries_after_death` already
  treats Coverage as start-gated (Issue #1219); the reconciliation
  step now also clamps surviving `period.end` down to DOD and flips
  `status="active"` → `status="cancelled"` (the FHIR R4 value the
  builder already uses for expired FY rows). **PATCH-scope**:
  FHIR-emit-only, no CIF change, RNG-neutral.
- **`_drop_entries_after_snapshot` — nested `Specimen.collection.collectedDateTime`
  bypass** (#1273 → PR). `_snapshot_ts_iter` walked only top-level date
  fields, so a `Specimen` whose collection timestamp landed one level
  deeper at `Specimen.collection.collectedDateTime` silently survived
  the CIF-snapshot cutoff filter — while its sibling `ServiceRequest`
  / `DiagnosticReport` / `Procedure` (all top-level date fields) were
  correctly dropped. Result: orphan `Specimen` rows with no
  matching request/report/procedure. Surfaced during the fresh
  p=10k s=352 acceptance verify on JP: 1 newborn metabolic-screen
  Specimen (`spec-54d2dce97809`, `collectedDateTime = 2026-09-15` past
  the 2026-09-12 sim end) had no sibling SR/DR/Procedure. Fix walks
  `Specimen.collection.collectedDateTime` and the FHIR-valid
  alternative shape `Specimen.collection.collectedPeriod.start` — the
  latter following the same `Period.start` policy the docstring
  already applied to other nested Period fields. Deliberately scoped
  to `Specimen` (the only R4 resource with a nested date-of-event); a
  generic recursive dict walk would over-filter (see the docstring's
  note on `Period.start` policy vs. projected-end policy for ongoing
  infusions). Verified end-to-end at s=352 p=10 000 JP: metabolic
  Specimen count now 69 (matches SR/DR/Procedure), total
  `Specimen.ndjson` down 49 rows (other past-snapshot Specimens also
  correctly caught). **PATCH-scope**: FHIR-emit filter granularity;
  no CIF change; RNG-neutral; sibling `_drop_entries_after_death`
  benefits from the same iterator improvement.

### Added

- **BMI-derived `E66.3` (Overweight, BMI 25-29.9) Condition emit**
  (#1272 → PR). Completes the 3-band ICD-10-CM E66 dispatch declared
  by #1126 (Issue #1137 metabolic-cluster scope). Pre-#1272 the BMI-
  derived Condition insertion block in
  `clinosim.modules.population.engine` had only two branches (E66.9
  for BMI ≥ 30, E66.01 for BMI ≥ 40), so patients in the overweight
  band (BMI 25-29.9 — ~30 % of US adults, ~20 % of JP adults) had no
  ICD Condition emitted at all. Downstream analytics keying on `E66.3`
  saw an empty cohort even though the BMI Observation itself was
  correctly emitted. Fix adds the missing `elif bmi >=
  BMI_OVERWEIGHT_THRESHOLD` branch (deterministic, RNG-neutral —
  same shape as the existing two branches) and registers `E66.3
  Overweight / 過体重` in `codes/data/icd-10-cm.yaml`. Verified
  end-to-end at s=352 p=1 000: US `E66.3=180 / E66.9=269 / E66.01=27`
  (was `0 / 269 / 27`); JP `E66.3=125 / E66.9=13` (was `0 / 13`).
  CIF `chronic_conditions` gains an `E66.3` entry for BMI 25-29.9
  patients — existing narrative-CIF files that reference
  `chronic_conditions` on these patients need a fresh `narrate` run
  to surface the new code (same class as #1251, #1126).

- **Newborn metabolic screen full FHIR shape** (#1252 sub-scope N6b →
  PR). The N6 slice emitted only a `Procedure` for the heel-stick event;
  downstream consumers querying `ServiceRequest.ndjson`,
  `Specimen.ndjson`, or `DiagnosticReport.ndjson` for a newborn screening
  panel saw nothing. N6b adds the three sibling resources so the
  diagnostic-workflow evidence a real EHR produces (order → specimen →
  aggregate report) is emitted alongside the physical-event Procedure:
    - `ServiceRequest` — LOINC 54089-8 "Newborn screening panel", SNOMED
      108252007 laboratory-procedure category, `status=completed /
      intent=order`, `authoredOn=admission` + `occurrenceDateTime=heel-
      stick`. `subject` + `encounter` refs to the newborn's Patient +
      birth admission.
    - `Specimen` — SNOMED 122554006 "Capillary blood specimen"
      (tx.fhir.org $lookup-verified 2026-09-11), `status=available`,
      `collection.collectedDateTime=heel-stick timestamp`, body-site +
      collection-method emitted as text only (no SNOMED coding — the
      repo's verified-code rule forbids fabricating unverified
      terminology bindings; verified heel / heel-stick codes are not on
      the tx-server used elsewhere in this codebase).
    - `DiagnosticReport` — LOINC 54089-8, HL7 v2-0074 "LAB" category,
      `status=final`, `basedOn → SR`, `specimen → Specimen`,
      `conclusionCode` carries the SNOMED pass / refer outcome from the
      shared sub-seed. The per-analyte `.result[]` is a follow-up scope
      (N6c); this MVP slice ships the overall verdict + workflow shape.
  All four resources (SR + Specimen + DR + Procedure) share the same
  sub-seed keyed on `patient_id`, so `DR.conclusionCode` and
  `Procedure.outcome.coding` are guaranteed byte-identical. Cross-ref IDs
  (`DR.basedOn → SR.id`, `DR.specimen → Specimen.id`) derived
  deterministically from `patient_id`. New per-locale yaml block under
  `newborn_screening.yaml::metabolic_screen.{service_request, specimen,
  diagnostic_report}` (all shared across JP / US; text-only body-site +
  method are locale-branched EN / JA). Verified end-to-end at s=351
  p=500: US 6/6 babies (6 SR + 6 Specimen + 6 DR + 6 Procedure), JP 3/3
  (3 SR + 3 Specimen + 3 DR + 3 Procedure); all cross-refs and verdict
  invariants held 100 %. **PATCH-scope**: additive FHIR emit + new
  `extensions["newborn"]["metabolic_screen"]` slot (parallel to the
  existing bilirubin / cchd_pulse_ox slots which shipped as PATCH);
  narrative CIF does not reference these resources; RNG unchanged (the
  sub-seed was already sampled by `build_metabolic_screen_procedure` in
  N6, and the new helper recomputes from the identical seed key
  deterministically).

### Fixed

- **Newborn metabolic screen: US schedule_day mismatch** (#1263 → PR).
  `build_metabolic_screen_procedure` used a single shared `schedule_day: 4`
  slot — JP-appropriate (before a 5-day discharge), but past the 2-day US
  birth-admission LOS, so the defensive discharge gate silently skipped
  the tandem-MS `Procedure` emission for every US well-newborn. Empirical
  gap at s=351 p=10k: JP 85/86 (99 %) vs **US 43/125 (34 %)** — 82
  US babies were missing the single most-important neonatal screening
  event. `newborn_screening.yaml::metabolic_screen.schedule_day` is now a
  per-locale dict (`jp: 4`, `us: 1` — heel-stick day 1, 24 h post-birth,
  per AAP Guidelines for Perinatal Care 8th ed. / US EHDI Act universal-
  screening cohort). SNOMED procedure code + category + pass/refer
  distribution remain locale-invariant. Verified end-to-end at s=351
  p=500: US 6/6 (100 %) offset ≈ 0.99 d; JP 3/3 (100 %) offset ≈ 3.98 d.
  **PATCH-scope**: additive US Procedure emission (screen was silently
  absent, no consumer was reading it); JP behavior unchanged; RNG
  independent (sub-seed keyed on `patient_id`).

- **US newborn MedicationAdministration.text truncated to first token**
  (#1264 → PR). The FHIR MedAdmin resolver runs a longest-prefix match of
  the CIF `drug_name` against `code_mapping_drug.yaml`; on a US catalog
  miss `base_name` stays at `.split(" ")[0]`, so US newborn drugs shipped
  useless single-word `.text`:
  `"Vitamin K1 (phytonadione) 1 mg IM"` → **`"Vitamin"`** (indistinguishable
  from adult Vitamin D supplement), and `"Erythromycin 0.5% ophthalmic
  ointment (Ilotycin)"` → **`"Erythromycin"`** (indistinguishable from
  systemic erythromycin antibiotic). Fixed by adding two multi-word
  catalog keys (`"Vitamin K1 (phytonadione)"` and `"Erythromycin 0.5%
  ophthalmic ointment"`) — the resolver's longest-prefix match now lands
  on the clean drug identifier and populates `.coding` with the
  authoritative RxNorm SCD (312424 = "0.5 ML vitamin K1 2 MG/ML Injection"
  and 310149 = "erythromycin 0.005 MG/MG Ophthalmic Ointment"). **Both
  RxCUIs verified 2026-09-11 via NLM RxNav `/REST/rxcui/<cui>.json`
  (TTY=SCD).** The RxCUIs `977786` and `313418` previously declared in
  `newborn_screening.yaml` at #1256 / #1262 were fabricated (`{"idGroup":
  {}}` on RxNav lookup — no such concepts exist in RxNorm) and are
  replaced with the verified ones here; they were never actually reached
  by the FHIR emit path (the resolver reads the US drug catalog, not the
  yaml `rxnorm_code` field), so the correction is emit-invisible.
  Verified end-to-end at s=351 p=500: US 6 babies × 2 MARs = 12 baby MARs,
  100 % emit the clean `.text` + RxNorm coding; JP unchanged
  (`ケイツーシロップ`). **PATCH-scope**: US drug catalog + rxnorm.yaml +
  newborn yaml (rxnorm_code field only, unused by emit) additions; no
  CIF schema change; no CIF byte drift; JP unaffected.

- **OPH (ophthalmic) route missing SNOMED coding on MedicationAdministration**
  (#1265 → PR). `_ROUTE_SNOMED` in `clinosim.modules.output.fhir_r4.lib
  .reference_data` had no entry for `OPH`, so `build_route_concept` fell back
  to `{"text": "OPH"}` with no `coding` for the newborn erythromycin
  ophthalmic prophylaxis (#1252 N7 US). Companion drugs on the same run
  (Vitamin K IM etc.) shipped a proper SNOMED route — only OPH was
  text-only. Fixed by registering `OPH → 54485002` (SNOMED CT "Ophthalmic
  route"). Both invariants held: JP display `点眼` added to `_ROUTE_JA`
  (`_validate_route_maps` keys⊇ guard), and the SNOMED display is a
  registered Synonym (verified 2026-09-11 via `tx.fhir.org/r4/CodeSystem
  /$lookup?system=http://snomed.info/sct&code=54485002` — module=core,
  active, FSN `Ophthalmic route (qualifier value)`). Verified end-to-end
  at s=351 p=500 US: 6/6 baby erythromycin MARs emit `{coding: [{system:
  snomed.info/sct, code: 54485002, display: "Ophthalmic route"}], text:
  "OPH"}`. **PATCH-scope**: FHIR-emit-only; no CIF change; JP unaffected
  (JP branch is a no-op for ophthalmic prophylaxis).

- **US `admission_hp` HPI doubled-space fingerprint** (#1266 → PR).
  `_build_hpi` / `_build_present_illness` / `_build_present_illness_ref`
  emitted `"Patient presented with {ctx.severity} symptoms."` as their
  no-disease-protocol fallback. For records with no graded severity
  (newborn Z38.0 US — Z38.0 is not a graded illness) `ctx.severity`
  was empty, so the raw f-string interpolated `""` and produced the
  doubled-space fingerprint `"Patient presented with  symptoms."` in
  every affected Composition's HPI section. Empirical at s=351 p=10k:
  **256 / 897 US admission_hp (28.5 %)** carried the fingerprint; JP
  cosmetically weaker (`"の症状で受診。"` leading-の) but not on the
  double-space class. Fixed with a symmetric empty-severity guard on
  all three sites: when severity is empty the sentence becomes
  `"Patient presented for evaluation."` (US) / `"受診となった。"` (JP),
  and `_build_present_illness` uses the `... for evaluation and
  admission.` variant. Verified end-to-end at s=351 p=500 US: **0/54
  admission_hp** now carry the doubled-space pattern; baby samples
  emit `"Patient presented for evaluation."`. **PATCH-scope**: narrative
  template-string fallback only; no CIF change; no RNG.

### Added

- **Newborn bilirubin + CCHD SpO2 + US ophthalmic prophylaxis** (#1252 →
  PR, sub-scope N7 — final slice of the newborn workup roadmap).
  * **Transcutaneous bilirubin (TcB) daily monitoring** — one reading
    per birth-admission day (1 / 2 / 3, per `newborn_screening.yaml
    ::bilirubin.schedule_days`), sampled from a normal distribution
    keyed on `patient_id`. Day-3 mean higher than day 1 (physiological
    jaundice peaks day 3-5). LOINC 58941-6, mg/dL (UCUM). New bundle-
    builder `_bb_newborn_bilirubin`.
  * **CCHD pulse-oximetry screening** — Right-hand + foot SpO2 at ≥ 24 h
    post-birth. Well-newborn cohort ~99.9 % pass. LOINC 59408-5 with
    SNOMED `bodySite` (368208006 right upper arm / 22335008 foot) to
    distinguish pre- vs post-ductal readings. New bundle-builder
    `_bb_newborn_cchd_pulse_ox`.
  * **US erythromycin ophthalmic prophylaxis** — 1 cm ribbon each eye
    within 1 h of birth, US CDC-standard for gonococcal ophthalmia
    prevention. JP branch declares `drug_name = ""` and returns no
    MAR entry (not JP standard). RxNorm 313418. Reuses existing
    `MedicationAdministration` emit — no new bundle-builder.
  Verified end-to-end at JP p=500 seed 342 — every baby now emits 3
  bilirubin Observations + 2 CCHD Observations. **PATCH-scope**:
  additive; uses `extensions` dict + existing MAR pipeline; no schema
  change.

- **Newborn tandem-MS metabolic screening** (#1252 → PR, sub-scope N6,
  minimum-viable slice). `clinosim.modules.newborn.engine
  .build_metabolic_screen_procedure` emits a `ProcedureRecord` for the
  heel-stick capillary blood collection event of the neonatal
  metabolic mass-screening (新生児マス・スクリーニング) — day 4 of
  birth admission by default (per `newborn_screening.yaml
  ::metabolic_screen.schedule_day`), SNOMED procedure code 405058008
  (Neonatal screening test), category 103693007 (diagnostic).
  Result outcome sampled from yaml (fresh sub-seed keyed on
  `patient_id`): ~99.7 % pass (SNOMED 385669000) / ~0.3 % refer
  (385671000), matching real cohort detection rates. Skipped when LOS
  is shorter than schedule_day (defensive). Full `ServiceRequest` +
  `Specimen` + `DiagnosticReport` per-analyte results are deferred to
  a follow-up scope — this PR emits the Procedure alone so consumers
  see evidence "screening happened with outcome X". Appended to
  `record.procedures` — flows through the existing `_bb_procedures`
  bundle-builder. **PATCH-scope**: additive; no schema change.

- **Newborn AABR hearing screen** (#1252 → PR, sub-scope N5).
  `clinosim.modules.newborn.engine.build_hearing_screen_procedure` emits
  a `ProcedureRecord` for the automated auditory brainstem response
  (AABR) hearing screen — scheduled 24 h into the birth admission
  (`newborn_screening.yaml::hearing_screen`), SNOMED procedure code
  232717001 (AABR screening test), category 103693007 (diagnostic).
  Result sampled from the yaml distribution using a fresh sub-seed keyed
  on `patient_id`: ~97 % pass (outcome 385669000) / ~3 % refer (385671000),
  matching AAP JCIH 2019 well-newborn cohort rates. Appended to
  `record.procedures` — flows through the existing `_bb_procedures`
  bundle-builder to emit a FHIR `Procedure` resource with correct SNOMED
  code + outcome. Skipped if the screen would land past discharge
  (defensive gate for LOS < 24 h). Verified end-to-end at JP p=500 seed
  342. **PATCH-scope**: additive; leverages existing `record.procedures`
  emit pipeline; no schema change.

- **Newborn Apgar score at 1 min / 5 min** (#1252 → PR, sub-scope N4).
  `clinosim.modules.newborn.engine.build_apgar_scores` samples from the
  distribution in `newborn_screening.yaml::apgar.minute_{1,5}_score_weights`
  (well-newborn cohort per AAP / MHLW 出生調査 — 1-min median 8, 5-min
  median 9) using a fresh sub-seed keyed on `patient_id`. Stored under
  `record.extensions["newborn"]["apgar"]`. New FHIR bundle-builder
  `_bb_newborn_apgar` (in `clinosim/modules/newborn/fhir_emit.py`,
  registered next to `_bb_anthropometrics`) renders LOINC 9271-8 (1 min)
  and 9274-2 (5 min) `Observation` resources with UCUM `{score}`
  valueQuantity and survey category. Verified end-to-end at JP p=500
  seed 342: every baby emits 2 Apgar Observations, 5-min mean > 1-min
  mean (matches real cohort transition physiology). **PATCH-scope**:
  additive; no CIF schema change (uses the pre-existing `extensions`
  dict); narrative CIF unchanged.

### Added

- **Newborn shift-cadence vital signs** (#1252 → PR, sub-scope N3). The
  observation module's vitals engine is disease-anchored (needs a
  `physiological_states` trajectory to perturb `baseline_vitals`); healthy
  Z38.0 newborns have no such trajectory, so the vitals emit was silent
  and every newborn shipped with zero timestamped vital signs across the
  birth admission — no heart rate, temperature, respiratory rate, SpO2,
  or blood pressure entries. `clinosim.modules.newborn.engine` now emits
  a shift-cadence `VitalSignRecord` series: 1 at admission + one per
  shift boundary (night 00:00 / day 08:00 / evening 16:00, per
  `newborn_screening.yaml::shift_vitals`) across the birth-admission LOS,
  using the neonatal `baseline_vitals` seeded by N1. Deterministic; no
  RNG. Verified end-to-end at JP p=500 seed 342: every baby now emits
  16 vital sets (5-day JP LOS × 3 shifts + 1 arrival) → FHIR renders 64
  vital-signs Observations per BABY cohort across all LOINCs (HR 8867-4,
  T 8310-5, RR 9279-1, SpO2 2708-6, blood-pressure panel 85354-9, level
  of consciousness 80288-4) — every axis was 0 pre-N3. **PATCH-scope**:
  additive; no schema change; narrative CIF was never using these entries.

### Fixed

- **Newborn `baseline_vitals` + occupation are age-appropriate** (#1252 → PR,
  sub-scope N1). `_build_newborn_patient` inherited the `PatientProfile`
  defaults (`BaselineVitals` HR 72 / BP 120/75 / RR 16 — adult values;
  `occupation="other"`), producing clinically implausible reference
  vitals on every baby and a nonsensical FHIR US Core Patient Occupation
  observation "その他 / Other occupation" on every 0-day-old. Now seeded from
  `perinatal.yaml::newborn` — HR 130 / BP 68/40 / RR 40 / T 36.7 / SpO2 97
  (term-newborn medians per AHA / Nelson Pediatrics 21st ed. + JP MHLW
  母子保健統計), and occupation `"infant"` (乳児 / Infant, aligned with the
  framework's Issue #360 G7 developmental-stage labels). PATCH-scope:
  patient-attribute defaults; no CIF schema change; narrative CIF was
  never using the previous adult values.

### Added

- **`clinosim/modules/newborn/` — birth-admission clinical workup** (#1252 → PR,
  sub-scope N2). New module that fills the gap between `simulator/perinatal.py`
  (owns Encounter + Patient shells) and `clinosim.modules.pediatric`
  (post-discharge well-child scope). Fires only on records whose
  `condition_event.condition_type == "newborn_birth"`; non-newborn records are
  a no-op. First slice ships Vitamin K prophylaxis (`MedicationAdministration`):
  JP Konakion oral 2 mg × 2 doses (day 0 within 24 h, day 7 before discharge —
  per MHLW 新生児 ビタミン K 欠乏性出血症予防, 2011 改訂), US Vitamin K1 1 mg
  IM × 1 dose (within 6 h of birth — per AAP Guidelines for Perinatal Care 8th
  ed.). Config-driven from `newborn_screening.yaml`; deterministic (no RNG).
  Enricher registered as POST_ENCOUNTER order 92 — after every encounter-level
  enricher populates its own data, before the document enricher (95) so
  downstream narratives that reference Vitamin K administration find the MAR
  entry in place. Verified end-to-end at JP p=500 seed 342: every baby now
  emits 1 Vitamin K MAR (day 0). Follow-up sub-scopes N3–N7 stack Apgar,
  hearing screen, metabolic screen, bilirubin monitoring, CCHD SpO2 screen,
  and (US) ophthalmic prophylaxis in the same module seam. **PATCH-scope**
  (additive CIF field, no schema change; narrative CIF still valid — the new
  MAR entries were absent before, so no consumer was reading them yet).

### Fixed

- **Newborn Patient.contact inherits guardian (mother) info** (#1246 → PR).
  `_build_newborn_patient` previously emitted an empty `ContactInfo`, so
  every newborn shipped without any FHIR `Patient.contact[]` entry —
  downstream chart / appointment / emergency-contact pipelines had no
  route to reach any responsible adult. Now the newborn's
  `ContactInfo.emergency_contact_*` carries the mother's name +
  preferred phone (`phone_mobile` fallback to `phone_home`) with
  `relationship = "MTH"`; the shared household landline is copied to
  the baby's own `phone_home`; the personal telecom (mobile / email)
  stays empty because a real newborn cannot be reached directly.
  Verified end-to-end at JP p=500 seed 342 — every baby now emits
  `Patient.contact[0]` with the mother's telecom.
  **PATCH-scope**: FHIR-Patient emit only.

- **Newborn given-name registration window** (#1247 → PR). `_build_newborn_patient`
  in `clinosim/simulator/perinatal.py` unconditionally emitted `given_name=""`
  for every newborn, so babies remained nameless in the CIF and FHIR output
  even months after birth. Now models JP 戸籍法 §49 (14-day birth-registration
  window): given name stays empty for the first 14 days after delivery and is
  sampled from the locale name pool afterwards using a fresh sub-seed keyed on
  the newborn's patient id (RNG-neutral against every other draw). Family
  name inheritance from the mother is unchanged. **PATCH-scope**: FHIR-Patient
  emit only; CIF-narrative that historically ignored the empty given name is
  unaffected (baby narratives already use "新生児" placeholders).

- **Pediatric immunization series: dose-gap silent-fabrication** (#1248 → PR).
  `generate_immunizations` drew each dose in a `pediatric_series` schedule
  entry with an independent coverage roll, so a missed dose 1 (coverage
  fail or "declined" record) did not gate the subsequent doses.
  Downstream: newborn Immunization records with `doseNumber = 2` (or 3)
  present without any `doseNumber = 1` in the record — implying an
  impossible "past vaccination" for a patient born inside the sim window.
  At v0.6.1 JP p=10k this affected 21 % of babies (21 of 99). Now the
  series discontinues on the first missed dose: dose N cannot be
  administered without dose N-1, matching real clinical practice. RNG
  cascade: the new `series_discontinued` gate is checked *before* any
  rng draw, so cross-series RNG for patients whose earlier doses fell
  outside the sim window (the pre-fix skip path) is unchanged — the shift
  is scoped to pediatric-series cohorts. **MINOR-scope** (CIF layer:
  immunization records removed; narrative CIF referencing those records
  needs a re-narrate).

## [0.6.1] - 2026-09-10

**PATCH** — 2026-09-08 wave (14 PRs). Cumulative dangling-FHIR-reference
cleanup, VAX companion encounter follow-through, full JP national YJ
CodeSystem ship, and JP mental-health prevalence config gap fix. Every
change either preserves CIF ↔ narrative-CIF consistency directly (FHIR
emit-only fixes: dangling-ref scrubbers, per-encounter dispatch gates,
`nocoded` slice elimination) or has a narrow scope where a re-`narrate`
against the new structural CIF is a small refresh, not a full rebuild
(F33/F41.1 config addition affects ≲2 % of JP adults; YJ code catalog
replacements swap 16 fictitious codes for real MEDIS-registered codes on
1-2 drugs per patient at most). Version bump from 0.6.0 is PATCH — the
2026-09-08 wave delivers audit-driven quality improvements without the
schema-level breaks that trigger a MINOR bump.

### (2026-09-08 → 2026-09-10) fixes

#### Fixed (FHIR reference-integrity cascade — dangling refs 2,509 → 0 at p=10k)

- **Composition.section.entry scrubber for post-death drops** (PR
  [#1226](https://github.com/TomoOkuyama/clinosim/pull/1226)). The
  `_drop_entries_after_death` filter (Issue #926) removed post-mortem
  Observation resources but left their references on surviving
  Composition sections. 1,866 dangling refs at JP p=10k in-hospital-
  death cohorts. Added a second-pass scrubber
  (`_scrub_refs_one_pass`) that walks every survivor and drops
  Reference items whose target is in the drop set.
- **MedicationAdministration.request gate on post-dedup MR set** (PR
  [#1225](https://github.com/TomoOkuyama/clinosim/pull/1225)). MR dedup
  (Issue #1177 byte-identical + Issue #1176/#1179 same-class) drops
  duplicate MRs, but the MA builder's dangling-ref gate used the raw
  order set. 357 dangling MA→MR refs. `BundleContext.emitted_mr_ids`
  now threads the actual emitted MR ids through so the gate reflects
  the true post-dedup surface.
- **Encounter after-death allow with start-gated invariant** (PR
  [#1224](https://github.com/TomoOkuyama/clinosim/pull/1224)). 5 IMP
  encounters in p=10k in-hospital-death cohorts were silently dropped
  because `Encounter.period.end` (body-out timestamp) exceeded dod.
  New `_AFTER_DEATH_START_GATED_RESOURCE_TYPES = {Encounter, Coverage,
  CareTeam}` gates on `period.start` only; `period.end` past dod stays
  legitimate. Bogus admission-after-death (`period.start > dod`) still
  drops — Issue #926 invariant preserved.
- **Procedure.reasonReference Z-code visit-reason gate** (PR
  [#1223](https://github.com/TomoOkuyama/clinosim/pull/1223)). Three
  Procedure emit sites (`procedures.py`, `oxygen_therapy.py`,
  `lib/inline_bb.py`) unconditionally emitted `reasonReference` while
  `conditions.py` (Issue #916) skips Condition emit for Z-chapter
  visit-reason codes (Z00.0/Z09/Z12/Z13/Z23/Z25-29/Z71/Z76). 45
  dangling refs. Symmetric `is_visit_reason_zcode` gate at all three
  Procedure emit sites.
- **Procedure Z-code gate uses per-encounter dx** (PR
  [#1227](https://github.com/TomoOkuyama/clinosim/pull/1227)). Residual
  41 refs from PR #1223 because the gate read record-level dx only;
  companion vax encounters (`ENC-VAX-*`) carry encounter-scoped Z23.
  New `encounter_primary_dx_code(record, encounter_id)` helper prefers
  per-encounter dx.
- **Encounter.diagnosis[] + reasonReference[] scrubber** (PR
  [#1232](https://github.com/TomoOkuyama/clinosim/pull/1232)). PR
  #1226 covered Composition / DR / MR / SR / MA / DocRef but missed
  `Encounter.diagnosis[*].condition.reference` (nested single Reference
  inside a BackboneElement list) and `Encounter.reasonReference[]`. 6
  JP + 1 US dangling in the in-hospital-death case.
- **MR/MA/Procedure.reasonReference scrub** (PR
  [#1236](https://github.com/TomoOkuyama/clinosim/pull/1236)). PR
  #1232 pattern extended to the 3 remaining resource types that also
  carry `reasonReference` lists to Condition. 118 JP + 31 US dangling
  refs closed.

#### Fixed (VAX companion encounter follow-through — Issue #1197 Pass 5+)

- **Per-encounter reasonCode with VAX Z23 stamp + attending physician**
  (PR [#1216](https://github.com/TomoOkuyama/clinosim/pull/1216)). The
  companion vaccination encounter (`ENC-VAX-*`, 2026-09-06 PR #1214)
  inherited the record's primary IMP admission dx as its FHIR
  `Encounter.reasonCode` — a burn patient's flu-shot visit was tagged
  T30.0. New `Encounter.admission_diagnosis_code` field on the CIF
  encounter dataclass carries the per-encounter dx; the enricher
  stamps Z23 on the VAX companion; the FHIR encounter builder prefers
  the encounter-scoped code when set, falling back to record-level.
  Same PR adds real attending physician stamping (was
  `Practitioner/UNKNOWN`).
- **VAX narrative dispatch — idempotent document_enricher re-invoke**
  (PR [#1229](https://github.com/TomoOkuyama/clinosim/pull/1229)).
  `document_enricher` runs at POST_ENCOUNTER; `enrich_immunizations`
  runs at POST_RECORDS and appends VAX encounters afterwards, so those
  encounters had no document stub / narrative. The enricher is now
  idempotent (skips encounters with existing docs) and
  `enrich_immunizations` re-invokes it after VAX creation — narrative
  dispatch: 0/1,478 → 1,478/1,478 (100%).
- **Narrative pass binds each stub to its OWN encounter context** (PR
  [#1238](https://github.com/TomoOkuyama/clinosim/pull/1238)). Even
  after PR #1229 delivered VAX stubs, the Stage 2 pass fell back to
  `encounters[0]` (parent IMP) for context, so 5,521 US / 1,387 JP
  VAX narratives ended up with stroke/burn/newborn subjective content.
  `_run_unit` now indexes encounters by id, per-stub `_build_context`
  is cached per encounter, and the written narrative's `encounter_id`
  reflects the stub's own encounter. Also fixes the same latent bug
  for `-ED` synth-bridge encounters.

#### Fixed (JP CodeSystem — 41.8 % NOCODED → 0.5 %)

- **Full JP national YJ CodeSystem shipped as clinosim artifact** (PR
  [#1230](https://github.com/TomoOkuyama/clinosim/pull/1230)). The
  jpfhir-terminology 2.2606.0 CodeSystem ships as `content=fragment`
  (first 2000/25,542 concepts, psychiatric/neurological drugs only),
  causing the emit path to route 41.8 % of MR / 25.1 % of MA to the
  JP-CLINS eCS `nocoded` slice for cardiovascular / respiratory /
  oncology YJ codes. `clinosim/codes/authoritative/JP_MedicationCode
  YJ_CS_full.json` (`content=complete`, 23,923 concepts, MEDIS-
  sourced) replaces the tx-server-fragment dependency; the emit gate
  (`_is_yj_code_valid`) checks against the full CS. Also curates 16
  historical clinosim yj.yaml codes that had been fictitious to real
  MEDIS-registered codes (Diclofenac / Milnacipran / Aminophylline /
  Disopyramide / Carvedilol / Nicardipine / Mannitol / Codeine /
  Mg-sulfate / Vasopressin / Levothyroxine / Adrenaline /
  Norepinephrine / Ferrous-citrate / Ringer's / Alendronate).
  Refresh script: `scripts/refresh_authoritative_yj_full.py`.
- **17 oncology / hormonal / supplement drug codes added to yj.yaml**
  (PR [#1234](https://github.com/TomoOkuyama/clinosim/pull/1234)).
  Oxaliplatin / Fluorouracil / Leucovorin / Capecitabine / Trastuzumab
  / Osimertinib / Pemetrexed / Carboplatin / Sorafenib / Bicalutamide
  / Lenvatinib / Leuprorelin / Tamoxifen / Anastrozole / Folic-acid /
  Cefcapene / ICS+LABA — real MEDIS 2026-08-31 版 codes. English
  drug-name lookups added to `code_mapping_drug.yaml`; fictitious code
  comments in `drug_names_ja.yaml` refreshed. MR NOCODED 3.36 % →
  0.49 %, MA NOCODED 0.97 % → 0.08 %.

#### Fixed (JP demographics + audit metric)

- **JP F33 (recurrent depression) + F41.1 (GAD) chronic prevalence
  config** (PR
  [#1240](https://github.com/TomoOkuyama/clinosim/pull/1240)). US
  `demographics.yaml` declared F33 / F41.1 (2026-09-05 addition) but
  JP mirror was missing — F33 = 0 / F41.1 = 0 at JP p=10k despite F32
  = 297. Added `F33: {40-59: 0.015, 60-99: 0.02}` (~1-2% MHLW
  epidemiology) and `F41.1: {40-59: 0.012, 60-99: 0.015}` (~0.8-1.5%
  JP GAD). Also added F33 / F41.1 to `codes/data/icd-10.yaml` (JP
  code catalog) with canonical JA display so Condition emit resolves
  the display lookup cleanly.
- **AMB counting scope refinement — NAMCS-comparable slice**
  (PR [#1242](https://github.com/TomoOkuyama/clinosim/pull/1242)). The
  audit fork's US "AMB rate 6.29/adult/yr vs NAMCS 3.78" finding was a
  metric-definition mismatch, not code drift — clinosim's total AMB
  legitimately includes companion vax encounters (Issue #1197 Pass 5),
  chemo cycle visits, and post-discharge follow-ups outside NAMCS's
  office-based physician-visit scope. `verify_medical_stats.py` now
  prints `total_amb_per_adult_yr` (broader) alongside
  `namcs_amb_per_adult_yr` (excludes `ENC-VAX-*` / reasonCode Z23) so
  the audit can compare the narrow slice against the NAMCS 3.0-4.5/yr
  band directly.

### (2026-09-08 → 2026-09-10) verification

- **JP p=10,000 s=329, window 2025-09-10 → 2026-09-10**: 2,509 → 0
  dangling FHIR references (all 7 scrubber PRs), MR NOCODED 41.8 % →
  0.49 %, MA NOCODED 25.1 % → 0.08 %, 100 % Immunization.encounter
  linkage (in-sim doses), 100 % VAX reasonCode Z23-only (was 73/74
  polluted at Pass 5), 100 % VAX CareTeam attending real Practitioner
  (was 74/74 UNKNOWN), 100 % VAX narrative populated with the correct
  encounter's context (was 1,387 files with parent IMP content).
- **US p=10,000 s=329, same window**: same class of fixes verified —
  100 % Immunization linkage, 100 % VAX reasonCode Z23, 5,521 VAX
  narratives populated with own context, 90.7 % MR
  `expectedSupplyDuration` populate, 100 % `Practitioner.display`
  populate, LOINC 64295-9 / 34895-3 sections emitted, age-cap gates
  hold (mammography>74 = 0, colonoscopy>75 = 0, annual-physical>89
  = 0).

## [0.6.0] - 2026-09-07

**MINOR** — the wave of feature + defect-fix work accumulated across
2026-09-01 → 2026-09-07 is cut as v0.6.0. The
initial v0.6.0 tag was attempted on 2026-08-31 and **un-released the
same day** because META Issues #914 Bucket B / #957 remaining slices
/ #757 remaining mappings were left as follow-up. 2026-09-01 → 2026-09-06
closed those remaining sub-items and added a substantial further
feature + narrative-quality wave. All CIF ↔ narrative-CIF consistency
invariants required a MINOR bump per the versioning policy: seven of
the 30+ PRs since 0.5.0 are RNG-cascade or CIF-shape changes; a fresh
`narrate` run is required against the new structured CIF.

### (2026-09-06 → 2026-09-07) additions

#### Added

- **Patient-profile realism keys for LLM narrative prompts** (PR
  [#1164](https://github.com/TomoOkuyama/clinosim/pull/1164)). Three
  new context keys populated by
  `replacement_strategy._build_extra_context` — `patient_demographics`
  (age / sex / employment / smoking / alcohol / marital / insurance
  anchor), `patient_biometrics` (Ht / Wt / BMI / blood type),
  `health_literacy_tag` (`low` / `medium` / `high` band). Bundle
  prompt v14 → v15 gains new Rule 6 HEALTH-LITERACY TONE consumer.
  SOAP-shaped docs (progress_note / outpatient_soap / ed_note) that
  previously saw only the coarse `patient_bucket` now get exact
  demographics + biometrics; discharge_instructions and
  family_communication tone matches the reader's literacy band.
  RNG-cascade — cache signature widens to include patient profile.
- **Disease-specific nursing content pilot** (PR
  [#1165](https://github.com/TomoOkuyama/clinosim/pull/1165)). New
  `clinosim/modules/document/reference_data/nursing_content.yaml`
  registers 5 acute-disease pilot entries
  (copd_exacerbation / diabetic_ketoacidosis /
  heart_failure_exacerbation / bacterial_pneumonia /
  cerebral_infarction) plus the 6 grandfathered chronic ICD-10
  prefixes. `_build_nursing_diagnosis` / `_build_care_plan` /
  `_build_patient_education` now merge acute-first, chronic-second,
  deduplicated. Pre-104 nursing content was chronic-only — every
  COPD-exacerbation admission produced the same nursing text as any
  other. Post-104, pilot disease admissions surface NANDA-I-grounded,
  disease-specific nursing diagnoses / NIC care actions / patient
  education topics. Byte-diff on non-pilot encounters is zero (the
  chronic axis reproduces the pre-104 hardcoded map verbatim). RNG-
  cascade on pilot-disease encounters (narrative text change).

#### Fixed

- **admission_hp EN Kanji heading leak** (PR
  [#1169](https://github.com/TomoOkuyama/clinosim/pull/1169),
  closes #1167). H100 verify surfaced 4 / 859 US narrative docs
  emitting bare 評価 / 薬物療法 / 検査 Kanji headings inside English
  admission-H&P `assessment_and_plan`. Bundle prompt v15 → v16 splits
  the REQUIRED heading list by locale (target_language=ja →
  【評価】/【薬物療法】/…, target_language=en →
  **Assessment / Medications / Diagnostics / Patient Education /
  Planned Length of Stay**). Non-admission_hp doc types unchanged;
  no RNG effect.
- **JP narrative EN-leak (14 oncology drug names + Rule 5
  descriptors)** (PR
  [#1170](https://github.com/TomoOkuyama/clinosim/pull/1170),
  partially closes #1168). H100 JP verify surfaced ~280 English-
  token leaks that are not Japanese-EHR-common medical acronyms. Two
  root causes:
  - 14 chronic-medication + chemo drugs (Osimertinib / Sorafenib /
    Lenvatinib / Anastrozole / Bicalutamide / Capecitabine /
    Carboplatin / Folic acid / Leucovorin / Leuprorelin / Oxaliplatin
    / Pemetrexed / Tamoxifen / Trastuzumab) had `drug_ja` katakana in
    `chronic_medications.yaml` but no entry in `drug_names_ja.yaml`
    → localizer missed them → EN name leaked to JA output. Added
    them under a new `# --- Oncology / 抗癌剤・分子標的薬 ---`
    section with MHLW YJ / brand annotations.
  - Rule 5 LOCALIZATION Section A pre-104 only covered severity
    (mild/moderate/severe). Verify surfaced 216+ bare
    Stage / Mild / Moderate / persistent / intermittent / Level
    tokens. v15 → v16 Section A now enumerates these + Grade,
    states case-insensitivity, and demonstrates compound severity
    forms ("Mild persistent" → 「軽度持続」).
  Category C leaks (Ice pack application / Elastic bandage wrap /
  Silver sulfadiazine cream / "mg PO daily" / Xray / daily) are
  deferred — mixed CIF-source root causes tracked as #1168 remainder.
- **Progress-note calendar-day filter** (PR
  [#1171](https://github.com/TomoOkuyama/clinosim/pull/1171),
  closes #1166). H100 US verify surfaced a progress-note whose
  Assessment cited "new fever spike to 38.5°C" while the same doc's
  Objective showed T 36.8°C. The 38.5°C reading was real but
  belonged to a different calendar day than the doc was labeled for.
  Root cause: `_filter_vitals_for_day` and 3 sibling per-day filters
  (2026-09-05 lab/med filters) used `(ts - adm_dt).days` — a
  `timedelta.days` floor that buckets sub-daily admission times into
  24-h windows spanning two calendar days. Fix: switch to
  `(ts.date() - adm_dt.date()).days` in all four sites so day_index=N
  = Nth calendar day since admission (matches the
  `hospital_day_label` rendering the LLM sees). Byte-diff on
  encounters admitted late in a calendar day; no RNG effect.

#### Chore

- **dependabot: ruff 0.16.4 → 0.16.5** (PR
  [#1162](https://github.com/TomoOkuyama/clinosim/pull/1162)).
- **Documentation drift sweep** (PR
  [#1163](https://github.com/TomoOkuyama/clinosim/pull/1163)).
  CHANGELOG + AGENTS + module READMEs + docs/architecture updated to
  reflect the 2026-09-05 wave that had landed on master without
  documentation follow-up. See PR body for the drift punch-list.

### 2026-09-05 → 2026-09-06 additions

### Added (2026-09-05 — natural_death lifecycle end-to-end)

- **New `clinosim.modules.natural_death` enricher module** (C11g).
  Actuarial-driven per-patient mortality sampling replaces the prior
  "everyone survives the simulation window" fiction:
  - **C11g-1 (PR #1147)**: new
    `clinosim/locale/shared/actuarial_life_table.yaml` carrying
    single-year-age qₓ (probability of dying within 1 year given alive
    at age x) tables for US (CDC 2020) and JP (MHLW 2020),
    male / female / total, ages 0–110. Provenance block + citation
    URLs pinned in the yaml.
  - **C11g-2 (PR #1150)**: `NaturalDeathEnricher` samples death within
    the sim window from qₓ using a per-`person_id` sub-RNG (RNG cascade
    isolation, `feedback_rng_neutral_additive_field` pattern). Assigns
    `PersonRecord.death_datetime` when death is drawn; otherwise no-op.
  - **C11g-3a (PR #1152)**: `is_alive_at(t)` gate threaded into the 4
    event dispatchers (calendar, month-loop, healthcare-calendar,
    perinatal) so no encounter is generated for a patient after their
    `death_datetime`.
  - **C11g-3b / 4 / 5 (PR #1153)**: FHIR alignment —
    `Patient.deceasedDateTime` emitted on every dead patient,
    `Patient.active = false` on the same records, US Bundle profile
    kept. Cohort measurement (US p=50k s=325 5-year): 942 / 31,065
    patients (3.03 %); US p=10k s=326 1-year: 191 / 6,177 patients
    (3.09 %); zero encounters starting after death (date-strict).

### Added (2026-09-05 — US insurance Coverage emit, PR #1149)

- **`Coverage` FHIR resource now emitted for US patients** with 9
  synthetic payor categories: Employer-sponsored group plan (~32 %),
  Medicare Part A/B (~14 %), Medicaid (~13 %), Medicare Advantage
  Part C (~9 %), Private individual-market (~9 %), Self-Pay / Uninsured
  (~7 %), CHIP (~7 %), VA / TRICARE / other public (~7 %), dual
  eligible (~3 %). Profile: `us-core-coverage`. Cohort measurement
  US p=10k s=326 1-year: 9,720 Coverage rows on 6,177 patients
  = 1.57 rows/patient (multi-year enrollment periods).
- **JP Coverage** (被用者保険被扶養者 / 被保険者 / 国民健康保険 /
  後期高齢者医療制度) continues to emit as before via the pre-existing
  `--jp-insurance` path; JP p=10k s=326 measurement:
  9,378 / 5,529 = 1.70 rows/patient.

### Added (2026-09-05 — narrative CIF density round-out)

- **PR #1158 (Issue #1154)**: progress-note **per-day filter** for
  `assessment` (abnormal labs) and `plan` (medications) — was reading
  a non-existent `lab.day` / `med.day` field on CIF, so every
  progress-note day cited the same first-6 admission-day labs +
  medications verbatim across an 8-day stay. Two-path day resolution
  now honors explicit `.day` when present, falls back to
  `result_datetime` / `actual_datetime | scheduled_datetime` minus
  `encounter.admission_datetime`. Locale-agnostic (JP + US both
  benefit).
- **PR #1159 (Issue #1156)**: admission H&P EN branch —
  `physical_examination` prepends locale-neutral vitals line
  (`Vital signs: BP …/… mmHg, HR …/min, T …°C, SpO2 …% (RA), RR …/min.`),
  `assessment_and_plan` becomes CIF-derived (chief_complaint +
  working_diagnosis + severity + comorbidities + LOS + initial meds).
  JA branch was already correct; the fix parallels its structure into
  EN.
- **PR #1160 (Issue #1155)**: progress-note SOAP EN branch —
  `subjective` composer added (`Hospital day N. …` + abnormal-flag
  guards); `objective` now uses `_compose_pe_vitals_line`. Prior:
  bare `No special findings` on both slots for every US progress note.
- **PR #1161 (Issue #1157)**: `NarrativeOutput.structured` field
  dropped from serialised on-disk JSON when empty (was 100 % of docs
  carrying an empty `{}` slot; still preserved on the dataclass so
  QUESTIONNAIRE_RESPONSE emit has a clean insertion point).

### Added (2026-09-05 — perinatal + imaging + JP pneumonia band)

- **PR #1146**: perinatal per-year stage counters instrumented for
  the pregnancy lifecycle (conception → prenatal 12/24/36 → delivery →
  postpartum 7d/28d → closed).
- **PR #1148 (Issue #1116)**: `perinatal.yaml::lifecycle.annual_conception_rate`
  recalibrated to CDC pregnancy-rate target (6–8 %). US p=10k
  measurement: 6.40 % conception rate; delivery emit share 3.54 %
  (target 3.5–6.5 %).
- **PR #1151**: `CT_soft_tissue` / `Soft_tissue_US` / `MRI_Lumbar`
  imaging code inference — was falling through to generic Imaging
  stub. Post-fix stub share 19.4 % → 3.2 %; measurement on US p=10k:
  0.0 % (0 / 217 imaging procs).
- **PR #1145 (Issue #1115)**: JP pneumonia `J18` hospital-cohort
  verifier band widened to (4, 14) — reflects Japan's higher
  hospitalisation-for-pneumonia rate in aging catchment cohorts.

### Added (2026-09-05 — US demographics epidemiology bundle)

- **PR #1138 (Issue #1126)**: BMI-derived `E66` obesity `Condition`
  emit — was silently absent from cohort output despite the BMI
  field being present on every patient. Post-fix US p=10k: 49.24 %
  adults (target NHANES 35–50 %).
- **PR #1139 (Issue #1130/#1131/#1136)**: US cancer + dementia +
  osteoporosis prevalence-bump bundle. Post-fix US p=10k: cancer
  6.82 % adults (target 4–8), osteoporosis M81 9.12 % adults
  (target 4–15), dementia 6.84 % 65+ (still under Alzheimer Assoc
  13–33 target; residual gap tracked as 2026-09-05 known defer).
- **PR #1140**: chronic prevalence recalibration for depression
  (F32 + F33) + anxiety (F41.1) + young-adult HTN (18–39 band).
  Post-fix US p=10k: depression 11.56 % (10–15), anxiety 2.44 %
  (2–5), HTN 13.55 % (4–15 NHANES).
- **PR #1141 (Issue #1134)**: SDOH-derived Substance Use Conditions —
  `F17.210` (nicotine dependence, uncomplicated) + `F10.20` (alcohol
  dependence, uncomplicated) emitted from the SDOH-linked chronic
  activator. Post-fix US p=10k: tobacco F17 17.87 % adults (HC 10–25),
  alcohol F10 15.10 % (HC 5–15).
- **PR #1142 (Issue #1133)**: US `I21` MI + `I63` stroke incidence
  reduced ~35 % to match AHA benchmark (target 2–5 per 1000
  adult-yr). Post-fix US p=10k: MI 4.30 /kadult-yr, stroke
  6.76 /kadult-yr (broad prefix I63/I64/I61).
- **PR #1144 (Issue #1129)**: engine healthcare-calendar bug — was
  looping only over the `--start` year, not the full `[start_y, end_y]`
  window. Post-fix US p=10k: AMB per adult/yr 6.15 (up from
  the pre-fix 0.81; NAMCS target range clears when de-skewed for
  hospital-cohort catchment).

### Added (2026-09-05 — hospital-cohort target-band verifier + prev calibrations)

- **PR #1121 (Issue #1108)**: US HTN 3-band recalibration into NHANES
  target (young / middle / senior bands independently tuned).
- **PR #1122 (Issue #1109/#1110/#1111)**: `HOSPITAL_COHORT_TARGET`
  dict in `scripts/verify_medical_stats.py` — flags axes where a
  Medicare-user (hospital-catchment) cohort legitimately deviates
  from general-population benchmarks (COPD, DM, dyslipidemia,
  median_age, outpatient_share). Emits `OK-HC` verdict instead of
  `FAIL` for these axes. YAML-side intent is now discoverable via
  the yaml `# Medicare-user cohort target` comment.
- **PR #1123 (Issue #1113)**: US `N18` CKD + `I50` CHF prevalences
  brought into benchmark band.
- **PR #1124 (Issue #1112)**: JP cancer prevalence −30 % into MHLW
  benchmark band.
- **PR #1125 (Issue #1117)**: hospital-cohort bands for `median_age`
  and `outpatient_share` added to the verifier.

### Added (2026-09-05 — pre-release hardening bundle)

- **PR #1094 (Issue #1092)**: past-pregnancy marker `Z37.9` → `Z87.59`
  (Personal history of other specified conditions). Z37 stays on the
  active encounter; Z87.59 becomes the durable personal-history
  marker.
- **PR #1097 (Issue #1090)**: `Observation.code` alias for
  `Total_bilirubin` → `T_Bil` (canonical lab-name registry match).
- **PR #1095 (Issue #1091)**: LDL derivation via Friedewald equation
  when direct LDL absent, coded as LOINC 13457-7 (calculated LDL) to
  distinguish from measured LOINC 2089-1.
- **PR #1096 (Issue #1089)**: `MedicationAdministration.dosage`
  backfill from parent `Order` for bolus IV meds — was silently
  dropping dose on empty-MA IV paths.
- **PR #1098 (Issue #1088)**: US RxNorm coding added for 19
  top-missing drugs (2026-09-03 code-review surfacing).
- **PR #1093 (Issue #1087)**: prophylaxis Enoxaparin auto-issue now
  consults the drug_safety gate before issuing (previously bypassed
  the anticoag+bleeding-risk contraindication check).
- **PR #1101 (Issue #1100)**: drug_safety gate universalised to every
  post-admission MR path (was originally scoped only to activator +
  order paths).
- **PR #1102 (Issue #1099)**: ED-course `MedicationRequest.status`
  set to `completed` at emergency encounter close (was leaking
  `active` on discharged ED visits).
- **PR #1120 (Issue #1103)**: TP (Total Protein) `Observation` emit
  from annual health-screening panel (was in the panel spec but not
  reaching the emit side).

### Added (2026-09-03, prophylaxis — Issue #1071)

- **New `clinosim.modules.prophylaxis` enrichment module**: standard-of-care
  DVT (VTE) chemoprophylaxis for inpatient encounters ≥ 48 h. Registered as
  POST_ENCOUNTER order 75 (after `device` 70, before `hai` 80).
- **Enoxaparin 40 mg SC daily** emitted as a `MedicationRequest` (via the
  standard FHIR MR builder — no new adapter) for every eligible IMP
  encounter that is not on therapeutic anticoagulation and does not carry
  a contraindication (active bleeding / recent hemorrhagic stroke / GI
  bleed / delivery / active DVT-PE treatment).
- **Cohort measurement (US p=2000 seed=500, 12-month sim)**:
  IMP ≥ 48 h DVT-prevention coverage 61.2 % → 94.2 %.
  Residual 5.8 % = delivery admissions (Z37 / Z38) intentionally
  skipped — postpartum VTE protocol is out of the generic DVT rule.

### Added (2026-09-03, drug_safety — Issue #1066)

- **New `clinosim.modules.drug_safety` foundation module**: class-based
  contraindication rule engine with severity-graded verdicts
  (allowed / minor / moderate / major / contraindicated) and
  alternative-drug substitution. Invoked synchronously from the `order`
  and `patient` modules, not registered as a POST_* enricher.
- **Contraindication rule set** (8 rules): warfarin+antiplatelet,
  anticoagulant+NSAID, β-blocker+non-DHP CCB, ACEi/ARB+K supplement,
  ACEi/ARB+K-sparing diuretic, statin+CYP3A4 strong inhibitor,
  allopurinol+thiopurine, SSRI+MAOI.
- **Alternative drug substitution**: revives Issue #437 dead-data
  `alternative_*` blocks in 15 disease YAMLs via `_indication_tag`
  markers + new `locale/shared/drug_substitution.yaml` generic pool.
- **CIF trace field `PatientProfile.safety_skip_log`** carrying the
  per-patient list of skipped candidates (candidate + active_conflict
  + verdict + substituted_with + context_hint). NOT emitted into FHIR
  structured resources (matches real EHR CPOE behavior).
- **`MedicationRequest.note[]` caution passthrough** for moderate DDI
  co-prescriptions (`authorReference.display = "clinosim drug_safety v1"`).
- **Narrative surfacing across all 4 layers**:
  - Layer 1 (context): `NarrativeContext.safety_skips` +
    `build_narrative_context` filter.
  - Layer 2 (template): `template_generator._render_safety_skips_line`
    appends deterministic avoidance bullets to A&P / Plan.
  - Layer 3 (production LLM prompt): `narrative_seed_bundle.yaml` v13
    → v14 gains `considered_but_not_prescribed` context key + Rule 2
    REQUIRED INCLUSION.
  - Layer 4: sync-note comments on 6 reserved individual prompts.
- **AD-60-style audit plug-in** `audit_drug_safety(patients)` — post-hoc
  missed-gate detector, direct-invocation (full AD-60 4-axis registration
  deferred).
- **verify_medical_stats.py `contraindicated_pair_count` metric**
  (target: 0 per cohort).

### Changed (2026-09-03, drug_safety)

- **Contraindicated home-med pairs no longer form** in the activator
  (chronic-med derivation) or the admission-order pipeline (acute
  first-line drugs vs home meds). US p=1000 seed=500 baseline vs fix:
  30 contraindicated pairs → 0. MR total 2576 → 2572 (skipped or
  substituted). Cohort statistics (HTN prev / encounter mix / mortality
  / incidence) shifted only within small-sample noise.
- **Order-emit RNG shape shifts** where skips or substitutions occur.
  Consumer ETLs that hardcoded MR counts or specific-pair presence
  need to re-baseline against v0.6.0.
- **`clinosim.types.encounter.Order` gains a `notes: list[dict]` field**
  (empty default). MR builder passes non-empty entries into
  `MedicationRequest.note[]`.
- **`clinosim.types.patient.PatientProfile` gains `safety_skip_log:
  list[SafetySkipEntry]` field** (empty default, TYPE_CHECKING import
  to break the types→modules cycle).
- **`clinosim.types.document.NarrativeContext` gains `safety_skips:
  list[dict]` field** (encounter-filtered projection).
- **Issue #437 sibling scope closed**: the 4 previously-dead
  `alternative_*` block families in disease YAML now have a runtime
  reader (`disease.protocol.alternatives_by_indication`).
- **Test updates**: `test_I63_antiplatelets_can_coexist` tightened to
  no-anticoag subset (post-gate coexistence is verifiable only when no
  anticoagulant was picked first). `test_I63_can_yield_anticoag_plus_antiplatelet`
  renamed to `test_I63_anticoag_plus_antiplatelet_blocked_by_default`
  and now asserts the aspirin+anticoag pair is zero — the core B1 defect.
  The whitelist for narrow-indication exceptions (post-PCI+AF, mechanical
  valve) is a post-MVP follow-up.

### Migration notes (2026-09-03, drug_safety)

- Downstream ETLs counting `warfarin+aspirin` / `warfarin+NSAID` /
  `β-blocker+verapamil` co-prescription events will see counts drop
  significantly. Re-baseline against v0.6.0.
- New MR.note authorReference `clinosim drug_safety v1` — note parsers
  that allowlist authorReferences must add it.
- No new FHIR resource types emitted, no bundle-structural change, no
  DetectedIssue.

### Added

- **Pregnancy lifecycle refactor: `TemporalStatePeriod` framework +
  biology-consistent obstetric emit (META #957 Incr 1).** Introduces a
  general-purpose time-boxed state pattern (`TemporalStatePeriod` on
  `PersonRecord.state_periods` + `PatientProfile.state_periods` with
  `has_active_state` / `get_active_state` / `state_history` query API)
  and migrates pregnancy off the pre-Incr-1 "Z34 as chronic condition"
  proxy model. The new `_pregnancy_lifecycle_events` scheduler consumes
  age-banded annual conception Bernoulli (MHLW 2022 / CDC NVSR 2022
  age-specific fertility rates in `perinatal.yaml::lifecycle`) →
  opens a pregnancy period with LMP + EDD (LMP + 280 d) → emits
  prenatal visits at gestational weeks 12/24/36 → emits delivery
  (EDD ± 7 d jitter) + two postpartum visits (7 d / 28 d) → closes the
  period with `outcome="delivered"`. Abortion path closes with
  `outcome="aborted"` and emits a single abortion encounter.
  Cross-year pregnancies carry via `state_periods`; year N+1's call
  short-circuits the conception Bernoulli via `get_active_state`.
  FHIR emit consequences: **Z34 problem-list-item goes to zero**
  (pregnancy is not a chronic condition); **Z37 problem-list-item is
  now derived from `state_history("pregnancy")` delivered periods**
  (one per delivered pregnancy, biology-consistent; replaces the
  2026-09-01 s95-z37 chronic proxy). Prenatal supplements (folic acid,
  iron via `chronic_medications.yaml::Z34`) still emit via an
  activator-time hook keyed on `state_history("pregnancy")`
  non-empty. Z34 / Z39 now route to `obgyn` in
  `_CHRONIC_DISEASE_SPECIALTY`. Classification: **MINOR** — obstetric
  byte-diff (population-level statistical shift + FHIR resource
  reorganization). **Non-obstetric patients are byte-identical**
  (verified p=1000 US, 596/596 non-obstetric persons matched master's
  encounter lists); the chronic sampling loop consumes Z34/Z37
  Bernoulli draws as no-ops to preserve rng cursor. Deferred to Incr 1.5:
  proper per-encounter MedicationRequest emission for prenatal
  supplements (Incr 1 attaches them as home medications, slightly
  over-emitting past the pregnancy period); trimester-specific
  Z34.0X emit; q4w/q2w/q1w prenatal cadence; O24 GDM / O14
  preeclampsia comorbidities. Regression tests: full unit suite 5168
  pass + new `tests/integration/test_pregnancy_lifecycle_e2e.py` +
  rewritten `tests/unit/simulator/test_perinatal_delivery.py` (14
  tests over lifecycle contract + encounter builder). Author: Claude.

### Fixed

- **Chronic-continuation drugs (anticoagulant / statin / antihypertensive
  / antiplatelet) silently lost across encounters.** Two interacting
  defects caused patients newly started on a lifelong secondary-
  prevention drug at admission #1 to reach admission #2 without it as
  a home medication:
  (1) `discharge_rx.py::_append_item` defaulted `duration_days=7` for
      every discharge item, including those sourced from
      `continue_at_discharge` category blocks that are lifelong by
      design (anticoagulation, statin, antihypertensive, antiplatelet).
  (2) `helpers.py::_deactivate_to_layer1`'s acute-course filter used
      `int(_dur) <= 14` which also matched `duration_days == 0`, the
      disease-YAML convention for "long-term / unspecified" (e.g.
      `atrial_fibrillation_rvr.yaml`'s Apixaban + Metoprolol_succinate
      chronic-continuation entries).
  Together, both classes of lifelong meds cleared the acute filter and
  disappeared from `person.current_medications`, so the next
  admission's `_generate_home_medication_orders` (which reads from
  `patient.current_medications` via the cache) emitted nothing for
  them. Fix: `_append_item` accepts `chronic_continuation=True` from
  the `continue_at_discharge` caller (default 28 days for those); the
  filter now guards `0 < d <= 14` so 0 falls through as chronic.
  Regression tests: `test_continue_at_discharge_items_default_to_28_day_chronic_duration`
  + `test_duration_days_zero_is_chronic_and_carries_forward` +
  `test_duration_days_seven_is_acute_and_dropped` (sibling Bucket B
  guard). Verified end-to-end via the previously-failing integration
  test `test_anticoag_from_admission1_carries_forward_to_admission2_home_meds`
  which now passes. Classification: **PATCH** — bug fix restoring the
  A' Phase 1 invariant (Issue #440) + Bucket B invariant (Issue #914)
  compatibility. Structured-CIF drift limited to patients previously
  dropping chronic-continuation drugs; those now retain them across
  admissions as clinically expected. Author: Claude.
- **Ruff E741 in `tests/unit/test_lab_timeseries.py`.** Renamed
  ambiguous variable `l` (single lowercase L, indistinguishable from
  digit 1 in many fonts) to `row` in two set-comprehensions. Pre-fix
  the informational Quality CI check failed on every PR. No runtime
  behaviour change. Classification: **PATCH**. Author: Claude.

### Changed

- **Statistical tuning: I25 (ischemic heart disease) 70+ chronic_prevalence
  further-tuned 0.06 → 0.04 for MHLW/JCS target alignment (yaml-only).**
  The follow-up p=1000 seed=500 JP audit
  (`scripts/audit_realworld_stats_jp.py`) after the initial 0.10 → 0.06
  drop (#969) still showed emitted I25 70+ at 15.3 % — Δ+5.3pp above the
  冠動脈疾患 JCS 2018 ~10 % benchmark. Root cause: the observed care-seeking
  amplification factor between the sampled marginal (yaml value) and the
  emitted marginal (FHIR Condition prevalence) is ~3× under the current
  engine, not the ~1.7× / ~2.5× previously assumed, and is non-linear at
  low base rates. Fix: **yaml-only** — dropped
  `chronic_prevalence.I25["70-99"]` from 0.06 to 0.04 in
  `clinosim/locale/jp/demographics.yaml`; audit script mirror
  `CHRONIC_CONFIG_TARGETS_JP["I25"]` in
  `scripts/audit_realworld_stats_jp.py` updated to match. Inline citation
  comment updated to record the measured amplification (~3×) and the
  three sample points (0.06 → 15.3 %, 0.04 → 12.0 %, 0.03 → 11.1 %) that
  informed the choice. At 0.04 the emitted marginal lands at 12.0 % —
  well within the JCS 2018 5-15 % range and 3.3pp closer to the ~10 %
  midpoint. Classification: **MINOR** — cohort marginal shifts
  (I25 chronic prevalence), so CIF ↔ narrative-CIF byte-identity across
  the sim window is not preserved; a fresh `narrate` run is required.
  Author: Claude.

### Added

- **Issue #957 (male-C50 activation) — Breast cancer for male patients.**
  Real-world male breast cancer is ~1 % of C50 total (MHLW 患者調査 2020 /
  SEER 2020, primarily age 60+ at ~0.02 % carrier prevalence in the male
  60+ cohort). Pre-fix C50 was hard-locked female-only via
  `icd10_sex_restrictions.yaml`; no male patient could carry C50 as a
  chronic condition and the sibling cancer emit paths (follow-up,
  tumor-marker labs, radiation-therapy Procedure) never fired for male
  BC patients. Fix: (a) lift the sex-lock for C50 (C51-C58 female-genital
  sibling codes stay locked); (b) extend the `chronic_prevalence` YAML
  schema with a `by_sex: {F: {bands}, M: {bands}}` block so male / female
  age profiles are declared independently (female peak 40-60, male peak
  60+, ~1 % rate ratio); (c) US ICD-10-CM splits C50 into female-side
  (`C50.919`) / male-side (`C50.929`) unspecified-site leaves — new
  sex-conditional mapping entry + `map_diagnosis_code(code, country, sex=…)`
  optional kwarg + per-person callers in `_build_conditions` /
  `_build_encounter` / `_build_medication_admin` thread the patient's
  sex through so male BC patients receive the anatomy-appropriate
  billing code. New end-to-end test asserts male C50 → `C50.929`,
  female C50 → `C50.919` (US), and both sexes → `C50` identity
  mapping (JP). Adds `C50.929` display to `codes/data/icd-10-cm.yaml`.
  Classification: **PATCH** — the augmentation is sampled via a
  per-patient sub-RNG (`chronic_augment_sex_seed`), so the master
  population RNG stream stays byte-identical to the pre-#957 path
  for every patient (verified: fresh `p=60 seed=42` regen produces
  POP-000047 with sex=M age=38 chronic=[] — matches master exactly);
  the only structured-CIF drift is the addition of C50 chronic
  conditions on ~0.02 % of male 60+ patients (and the derived FHIR
  MedicationRequest / Condition + follow-up encounter cascade that
  follows). Fresh `narrate` is NOT required — pre-existing patients'
  narrative CIF stays consistent because their structural CIF is
  byte-identical to master.
  Author: Claude. Partial #957.
- **Issue #957 (Tier-3-B slice 1) — Perinatal delivery encounter.**
  Pre-fix the simulator carried Z34 (supervision of normal pregnancy)
  as a chronic marker on childbearing-age women, but emitted zero
  delivery Encounters — the obstetric service line was invisible to
  any FHIR consumer computing "births per year in this hospital".
  This slice adds a mother-side delivery inpatient encounter at a
  scheduled month per Z34 pregnancy-year: new
  `clinosim/locale/shared/perinatal.yaml` declares the encounter
  shape (admission dx `O80` single spontaneous delivery, discharge
  dx `Z37.0` single liveborn — mother-side outcome, LOS 5d JP / 2d
  US) + Procedure billing code (JP: `K894` 分娩介助, US: CPT 59400
  routine obstetric care). New scheduler
  (`_perinatal_delivery_events` in `population/engine.py`) picks the
  delivery month per Z34 woman via a per-(patient, year) sub-RNG
  (`perinatal_delivery_seed`); `simulator/engine.py` dispatches the
  new `delivery` event to `simulate_delivery_encounter`
  (new module `clinosim/simulator/perinatal.py`) which builds the
  inpatient encounter + Procedure. Verified JP p=3000 seed=1: **57
  delivery Encounters + 57 delivery Procedures + 57 Z37.0 discharge
  diagnoses across 57 patients** (perfect 1:1), all patients female
  ages 20-27, delivery dates April-October per config window,
  LOS = 5 days. FHIR Procedure emits `K894` (JP MHLW primary) +
  `59400` (US CPT secondary) coding. RNG contract: scheduler uses
  per-(patient, year) sub-RNG so pre-existing calendar events
  (chronic follow-ups, screenings, flu-vax, mammography, DR
  screening) are byte-identical for both Z34 and non-Z34 patients
  — verified by `test_delivery_scheduler_does_not_shift_non_z34_calendar_stream`.
  Newborn Patient generation + postpartum encounters + Z38
  (newborn-side birth outcome, emitted on the baby's record)
  remain a follow-up slice — multi-patient linked-encounter
  architecture (mother→baby partOf reference infrastructure) is
  deferred. Classification: **MINOR** — Z34-carrying women gain
  one new inpatient Encounter + Z37.0 Condition + delivery
  Procedure per pregnancy-year; CIF ↔ narrative-CIF byte-identity
  is broken for Z34 patients only, fresh `narrate` required for
  them. Author: Claude. Partial #957.
- **Issue #957 (Tier-3-A slice 2) — Chemotherapy per-cycle
  MedicationRequest + MedicationAdministration.** Extends slice 1
  (Encounter + Procedure only) to also emit one `Order`
  (order_type=MEDICATION → FHIR MedicationRequest) and one
  `MedicationAdministration` per drug on the regimen's
  `cycle_orders` list. Any consumer computing "cycles of X received"
  or "drug-days of chemo" now gets real records instead of a
  derived approximation. Verified JP p=5000 seed=1: **381 chemo
  encounters × cycle drugs = 609 CIF MARs + 609 CIF Orders**
  (Trastuzumab_q3w single-drug regimen dominant); FHIR-side
  MedicationAdministration / MedicationRequest per-drug counts
  match. Nurse assignment uses the same `medication_administration
  / department` staffing pool as inpatient MAR. 2 new tests:
  single-drug + multi-drug (FOLFOX) regimens both assert 1 Order
  + 1 MAR per drug with matching `order_id`. Classification:
  **MINOR** — new MedicationRequest + MedicationAdministration
  resources on chemo_visit encounters (scoped to cancer patients
  with an active regimen only). Author: Claude. Partial #957.
- **Issue #957 (Tier-3-A slice 1) — Chemotherapy cycle scheduling.**
  Real chemo regimens are cycle-based (FOLFOX q14d, CarboPem q21d,
  Trastuzumab q3w, LHRH q28d), not continuous daily therapy. Pre-fix
  the simulator carried chemo drugs as chronic daily
  `MedicationRequest`s only — the temporal signature was flat and any
  consumer computing "chemo cycles received in the year" got nonsense.
  This slice introduces a healthcare-calendar-level `chemo_visit`
  event: new `clinosim/locale/shared/chemo_regimens.yaml` declares the
  regimen library (cycle interval, course cycles, per-cycle drugs) +
  a per-cancer-code assignment table (`by_cancer`); the population
  scheduler (`_chemo_cycle_events` in `population/engine.py`) picks a
  regimen per chronic-cancer carrier via a per-patient deterministic
  sub-RNG (`chemotherapy_regimen_seed`) and emits `chemo_visit`
  `LifeEvent`s at the regimen's cycle cadence; `simulator/engine.py`
  dispatches these to `_simulate_outpatient_visit` with a chemo-
  specific `followup_spec` that routes to the oncology department
  and emits a `ProcedureRecord` for the chemotherapy administration
  (JP: G003 抗悪性腫瘍剤注入, US: CPT 96413). Verified on JP p=5000
  seed=1: **422 chemo-cycle encounters + 422 chemotherapy-
  administration Procedures across 36 patients**, cycle spacing
  matches regimen intervals exactly (17/12/13/4 cycles = q21d
  Trastuzumab / q14d FOLFOX / q28d LHRH / q21d CarboPem). Per-cycle
  drug `MedicationRequest` / `MedicationAdministration` remains a
  follow-up slice — oral chemo (Capecitabine, Tamoxifen, Anastrozole,
  Bicalutamide) continues to flow through `chronic_medications.yaml`
  unchanged. RNG contract: the scheduler uses a per-(patient,
  cancer_code) sub-RNG, so pre-existing calendar events (chronic
  follow-ups, screenings, flu-vax, mammography, DR screening) are
  byte-identical for both cancer and non-cancer patients — verified
  by `test_chemo_scheduler_does_not_shift_non_chemo_calendar_stream`.
  Classification: **MINOR** — new `chemo_visit` Encounter +
  Procedure resources shift the FHIR resource inventory; the
  scheduler itself is RNG-shape neutral against the rest of the
  calendar. Author: Claude. Partial #957.
- **Issue #757 (partial) — Chronic-medication-driven monitoring pipeline
  foundation.** New `clinosim/modules/monitoring/` module: YAML-driven
  `(medication → monitoring lab + per-visit probability)` mapping,
  fail-loud loader, pure-function `monitoring_labs_for_patient(current_medications, rng)`
  API supporting both dataclass and dict med shapes. Integration hook
  in `simulator/engine.py::_process_chronic_visit_event` merges the
  returned labs into the visit's `visit_labs` after the existing
  `labs_quarterly` / `labs_annual` mergers. Initial mappings
  (warfarin/Coumadin → PT_INR every visit; levothyroxine → TSH ~q6mo;
  metformin & insulin → HbA1c q3-6mo) close #736 (US warfarin patients
  emit 0 → 4/4 PT_INR at p=500). Digoxin/statin/lithium/immunosuppressant
  remain in the #757 table for later passes. Classification: **MINOR**
  — new `ev_rng.random()` calls in the chronic-visit dispatch shift
  the master-rng stream for warfarin/levothyroxine/DM patients.
  Author: Claude. Closes #736; partial #757.
- **Issue #957 (slice 1) — Tumor-marker reference ranges + baseline
  normals.** `chronic_followup.yaml` declared CEA / CA19-9 / AFP /
  PIVKA-II / CA15-3 / PSA as `labs_quarterly` / `labs_annual` for
  C18 / C22 / C34 / C50 / C61 cancer cohorts, but the outpatient lab
  emit path silent-dropped them because their canonical names were
  missing from both `derive_lab_values` and `BASELINE_LAB_NORMALS`
  (silent-skip gate). Fix: add in-remission-normal baseline values
  (PSA 1.5 ng/mL, CEA 2.5 ng/mL, …) + UCUM units in `LAB_UNITS` +
  reference cutoffs to `locale/{jp,us}/reference_range_lab.yaml` +
  LOINC mapping in US `code_mapping_lab.yaml` (JP intentionally uses
  the JP-CLINS `Uncoded` + `LocalCode` dual-slice pattern via the
  existing coding strategy). Verified JP p=500: 0 → 9 tumor marker
  Observations. Sample emit FHIR-valid (JP_Observation_LabResult
  profile satisfied). RT Procedure / chemo cycle / perinatal chain
  remain in #957 for later slices. Classification: **PATCH** —
  data-only additions, no simulation-logic change, no RNG shift.
  Author: Claude. Partial #957.
- **Issue #965 — Death-certificate + death-discharge-summary
  Compositions for deceased inpatients.** New per-section LLM
  refinement pipeline for 死亡診断書 (LOINC 64297-5) and
  死亡退院サマリー (LOINC 34133-9 extended) with 8+ section templates
  (autopsy status/findings, circumstances of death, complications &
  comorbidities, family communication, terminal course, treatment
  course, admission state). Closes #961.
- **Issue #972 — JP routine 定期予防接種 schedule + chronic-condition
  birthDate gate.** Adds age-appropriate pediatric immunization
  schedule per MHLW 予防接種法 (Hib / PCV13 / DPT-IPV / MR / VZV / JEV);
  clamps `Condition.onsetDateTime` at `birthDate` per Issue #968.
  Closes #917, #968.
- **Issue #954 — Missing procedure catalog entries.** Adds PCI (K546),
  pacemaker implant (K597), craniotomy (K169), ileus tube (K380),
  and bowel resection (K7161) to the procedure emit catalog.
  Closes #939.
- **Issue #951 — Anthropometric vitals emission.** Emits height,
  weight, BMI, and (pediatric) head-circumference `Observation`s per
  visit across every venue. Closes #946.
- **Issue #955 — AllergyIntolerance NKA + polyallergy support.**
  Emits explicit "no known allergies" positive assertion when the
  patient's allergy list is empty; supports multi-allergen patients
  with distinct `AllergyIntolerance` resources per allergen.
  Closes #942.
- **Issue #952 — `hospitalization.admitSource` + `dischargeDisposition`
  dual-slot fix.** Restores populated fields on all 703 IMP encounters
  via `_build_hosp_concept` with the dual-slot (EN coding + locale
  text) pattern. Closes #941.
- **Issue #953 — Universal post-snapshot event filter.** New bundle-
  layer filter drops any resource whose `effectiveDateTime` /
  `authoredOn` / `performedDateTime` falls after `snapshot_date`,
  including cascade-generated MedAdmin / DR entries that pre-date
  fixes only propagate at emit time. Closes #945.

### Fixed

- **Issue #909 — Per-patient singleton Observation ids leaked the
  Patient hex tail.** 32,690 records (2.63 % of all Observations)
  across the alcohol / smoking / occupation / blood-abo / blood-rh /
  carelevel families had `.id` whose 12-hex tail was byte-identical
  to `Patient.id`'s tail — trivially recovering the patient link.
  Root cause: both `resolve_patient_id` and each family's opaque-id
  resolver hashed the same unsalted `patient_id` string, so
  `sha256(patient_id)[:12]` reappeared in both slots. Fix: salt each
  family's hash input with its observation-key kind slug
  (`blood-abo-observation-key:{patient_id}` etc.) so `.id` diverges
  from `Patient.id` and from every other family. Identifier.value
  kept equal to `patient_id` so consumers keep the same round-trip
  path via the `Identifier.system` URI. Regression test parametrized
  over all 6 families verifies the tails diverge. Classification:
  **PATCH** — 6 families' `.id` values change, no other fields
  touched. Closes #909.
- **Issue #918 — ImagingStudy series-as-studies duplication.**
  780 same-encounter same-description pairs within 60 min (189
  head-CT pairs within 30 min) and 0 pairs in the 1-6 h bucket —
  the tell-tale hole between "series-as-studies" cluster and
  legitimate repeat imaging (≥ 6 h). Extreme audit sample
  `pt-02ee09c03138`: 3 head-CTs at 21:20 / 21:37 / 21:40 (medically
  impossible on one scanner). Fix: extend the Issue #822 dedup with
  a wider `(encounter, modality, body_site) within
  _SERIES_AS_STUDIES_WINDOW_MIN (60 min)` criterion; gated to
  CT / MR / US / XA (CR chest-X-ray legitimate ICU repeats left
  alone). Regression tests cover the audit shape + retention of
  legitimate 6h-apart repeats. Classification: **PATCH** — no CIF
  Order records deleted, only the redundant ImagingStudyRecord.
  Closes #918.
- **Issue #916 — 43 % of Conditions were ICD-10 Z-chapter
  visit-reason codes.** 14,384 / 33,188 Conditions were Z09
  (follow-up) / Z00.0 (checkup) / Z23 (immunization) / Z12.x /
  Z13.5 pseudo-diagnoses, every one emitted as `clinicalStatus=resolved`
  with same-day `abatementDateTime` — polluting the problem list
  with non-diseases. Fix: new `is_visit_reason_zcode` predicate
  (Z00-Z02 / Z09 / Z11-Z13 / Z23 / Z25-Z29 / Z71 / Z76 base bands;
  Z80-Z99 personal-history / device-presence codes preserved as
  clinical facts). Gated three emission paths in `conditions.py` +
  `encounter.py` on the predicate: Condition primary/admission emit
  skipped, `reasonReference` and `diagnosis[]` refs suppressed so no
  dangling refs remain. `Encounter.reasonCode` still carries the
  Z-code text + coding. Verified JP p=100: 0/179 Conditions carry
  any Z-code (was ~43 %). Classification: **MINOR** — Condition
  resource count drops by ~43 % (`33,188 → ~18,804`), so cohort
  totals differ. Closes #916.
- **Issue #911 — AVPU + GCS sampled independently produced 52 %
  same-day contradictions (6,152 `AVPU=U + GCS=15` impossible
  pairs).** Three coordinated fixes: (1) `nursing_enricher.py` skips
  GCS emission on vitals without AVPU (removes default-A
  `GCS ≈ 15` records that were unpaired against real AVPU); (2)
  `vitals_pipeline.py` stabilizes AVPU per (patient, day) via an
  isolated per-day sub-RNG from `sha256("avpu:<patient>:<day>")` —
  master-rng consumption preserved by still calling `_loc_for(state,
  disease_id, day, rng)` and discarding (pattern per
  `feedback_rng_neutral_additive_field`); (3) `nursing.py` sets
  GCS = 15 strictly for AVPU = A (jitter skipped; `rng.integers`
  draw still consumed to preserve stream shape). Verified JP p=200:
  in-range % 48 → **100 %** across all AVPU categories, median GCS
  now 15 / 13 / 9 by category (was 14 across every category).
  Classification: **MINOR** — vitals `consciousness_level` /
  `gcs_score` values change per patient-day. Closes #911.
- **Issue #913 — MedicationAdministration ignored parent
  MR.timing.repeat.frequency in 76.5 % of prescriptions.** MAR ran
  on a hardcoded drug-name / route dispatch and defaulted to TID
  (3/day) for oral drugs regardless of prescription frequency, so
  amlodipine 1/day emitted 3 admins/day (3× on-chart over-dose
  signature; 100 % of amlodipine / atorvastatin / candesartan /
  clopidogrel / apixaban / lansoprazole / vitamin D / metformin /
  tiotropium prescriptions mismatched their own MR). Fix: new
  `_admin_hours_from_frequency` helper maps prescribed per-day
  frequency to MAR admin slots (1→[8], 2→[8,20], 3→[8,14,20],
  4→[0,6,12,18], 6→q4h, 8→q3h, ≥12→q4h cap for continuous
  infusions — cap reflects real MAR practice for drips). Ordering:
  antibiotic clinical-override (Q6H β-lactam combos + Q8H
  carbapenem / adv-cephalosporin) → `order.frequency_per_day` →
  legacy drug-name fallback. Verified JP p=100: match rate
  23.5 % → **63.6 %**, under-admin 16.3 % → **0.0 %**.
  Classification: **MINOR** — MedAdmin count per medication order
  changes; downstream Composition / discharge-summary references
  propagate. Closes #913.
- **Issue #914 (Bucket A) — Pyelonephritis 4-drug template
  eliminated.** Pre-fix ~90 % of acute pyelonephritis admissions
  received ≥3 antibiotics simultaneously, with 72/92 receiving the
  identical 4-drug template Ceftriaxone + Cefcapene + Meropenem +
  Levofloxacin. Two root causes: (1) UTI's `discharge_oral` listed
  two alternative oral agents without an `exclusive_classes`
  marker → both emitted; (2) unconditional `escalation` trigger on
  day-3 non-improvement fired the entire escalation drug list
  regardless of clinical criteria. Fix: UTI `discharge_oral` now
  declares `exclusive_classes: ["oral_antibiotic"]` with per-entry
  `drug_class` + probability weights (Levofloxacin 0.65 / Cefcapene
  0.35 JP; Cipro 0.55 / TMP-SMX 0.45 US). Escalation entries gain
  an optional `probability` field consumed by the daily-loop branch
  (Meropenem 0.4 JP, Meropenem 0.4 + Pip-Tazo 0.2 US → ~15 %
  effective escalation, matching IDSA UTI 2010 / JP 尿路感染症 GL
  2015). Verified JP p=300: 4-drug template 72 → **0**; IMP ≥3-drug
  rate 24.5 % → **11.8 %**; 急性腎盂腎炎 ≥3-drug 90 % → **0 %**.
  Bucket B (antibiotics on non-infectious encounters — hypertension /
  dyslipidemia / stable COPD) remains as follow-up in #914.
  Classification: **MINOR** — antibiotic emit rate + escalation
  rate shift per-encounter. Partial #914.
- **Issue #964 — Practitioner qualification population.**
  Populates `Practitioner.qualification` for non-MD / RN roles
  (technicians, therapists, dietitians) with regulatory-appropriate
  identifiers. Closes #962.
- **Issue #970 — MedicationRequest.authoredOn timing invariant.**
  Ensures `MR.authoredOn` precedes every linked MedicationAdministration
  `effectiveDateTime`, restoring the temporal ordering guarantee.
  Closes #967.
- **Issue #973 — IV MedicationRequest infusion rate emission.**
  Populates `dosageInstruction.doseAndRate.rateQuantity` for
  continuous drips and `timing.repeat.duration` for bolus antibiotics
  via `iv_infusion_defaults.yaml`. Closes #966.
- **Issue #974 — Encounter.reasonCode ⊆ diagnosis[] invariant.**
  Ensures every `reasonCode.text` has a matching Condition in
  `diagnosis[]`. Closes #912 (encounter-side sibling of
  conditions-side #912 fix).
- **Issue #975 / #976 — Practitioner allocation balance + surgery
  roster scaling.** Corrects staff allocation across the full roster
  and scales surgery roster to catchment volume. Closes #915,
  #975 GS residual.
- **Issue #977 — I25 (ischemic heart disease) 70+ chronic prevalence
  further tuning (0.06 → 0.04).** Follow-up to #969 that landed
  emitted marginal at 15.3 % (above JCS 2018 ~10 % benchmark);
  measured amplification is ~3× not the assumed ~1.7-2.5×. Adjusts
  `chronic_prevalence.I25["70-99"]` + audit script mirror. Emitted
  marginal now 12.0 %, within JCS 2018 5-15 % range. Closes #969
  follow-up.
- **Issue #978 — ServiceRequest.authoredOn ≤ DR.issued invariant.**
  Sibling of #967: ensures `SR.authoredOn` precedes every linked
  `DiagnosticReport.issued`. Closes #971.
- **Issue #949 — ICD-10 sex-lock dispatch.** Sex-gates ICD-10
  dispatch to eliminate anatomically-impossible diagnoses (e.g. male
  patients with pregnancy codes). Closes #947.
- **Issue #950 — Adult social-history age gate.** Adult smoking /
  alcohol / LTCI carelevel Observations are now suppressed for
  pediatric patients (< adolescence). Closes #938, #940.

### Narrative CIF

- **Issue #987 — Vitals prepended to physical_examination narrative
  + chief complaint × physical exam consistency guard.** Closes
  #979, #980.
- **Issue #988 — ED workup / disposition from CIF orders + FamilyHistory
  narrative + 100+ per-disease chief-complaint variants.** Closes
  #981, #982, #983.
- **Issue #989 — HPI enrichment (ROS / home meds / prior care) +
  assessment personalization (patient-specific values) + discharge
  instructions expansion (32 disease templates).** Closes #984, #985,
  #986.

### LLM prompts

- **Issue #993 — LLM refinement enabled for referral_note (紹介状).**
  `template_only` → `template_seed_bundle` refinement path. Closes
  #990.
- **Issue #994 — PROCEDURE_NOTE (処置記録, LOINC 28570-0) DocumentType +
  LLM refinement pipeline.** Closes #992.
- **Issue #995 — OPERATIVE_NOTE (手術記録, LOINC 11504-8) DocumentType +
  LLM refinement pipeline.** Closes #991.
- **Issue #996 — LLM prompt v11 → v12 bundle cross-ref cleanup + full
  audit report.**
- **Issue #1001 — 14 dormant per-task prompts marked as reserved +
  DDS autopsy naming drift fix + missing DDS complications prompt.**
  Closes #999, #1000.
- **Issue #1002 — Per-doc-type LLM guidance blocks for operative_note /
  procedure_note / death_certificate / death_discharge_summary in
  `narrative_seed_bundle.yaml` v13.** Closes #997, #998.

- **Issue #912 — Inpatient `Encounter.reasonCode` orphaned from
  `Encounter.diagnosis[]`.** Pre-fix, 35.7 % (30/84) of IMP encounters
  at JP p=1000 seed=500 emitted a `reasonCode.text` whose Condition
  did not exist in the patient's record — `diagnosis[]` linked to a
  chronic comorbidity or refined discharge Condition instead. Two
  paths converged:
  (a) `admission_diagnosis_code` (e.g. `J44.1` COPD急性増悪, `N10`
  急性腎盂腎炎) drove `reasonCode`, but the encounter-primary
  Condition was built from `discharge_diagnosis_code` and could carry
  a different ICD (`N20.0` 腎結石 for the pyelonephritis case);
  (b) when the discharge dx merged into a chronic problem
  (`is_chronic_primary` path — COPD-exacerbation admissions whose
  chronic list contains `J44`), the encounter-primary was suppressed
  entirely and `diagnosis[]` only carried the chronic (`J44`), while
  `reasonCode` retained the leaf `J44.1` — never matched. Fix: new
  `needs_admission_diagnosis_condition` helper in
  `conditions/primary_ref.py` decides whether the admission dx
  round-trips via the primary/chronic Conditions; when not,
  `_build_conditions` emits an extra `Condition` (opaque id derived
  from `{encounter_id}-admission`, category `encounter-diagnosis`,
  `text` = leaf-code display so `.text` matches `reasonCode.text`, JP
  eCS `admitting` diagnosis-type extension) and `_build_encounter`
  appends a matching `diagnosis[]` entry with `use=AD` at the trailing
  rank. Both builders route the decision through the same helper so
  ids stay consistent. Verified on JP p=1000 s=500: mismatched IMP
  encounters 30 → 0 (35.7 % → 0.0 %). PATCH-scope — CIF unchanged,
  new FHIR Condition rows only fire for encounters that would
  otherwise fail the invariant.
  Closes #912.
- **Issue #966 — IV MedicationRequests now carry infusion rate /
  bolus duration.** Pre-fix, 421/421 IV-route `MedicationRequest`
  resources emitted on JP p=1000 s500 (post-#920) had no
  `dosageInstruction.doseAndRate.rateQuantity` (and no
  `timing.repeat.duration`) — leaving downstream drug-safety alerts
  (KCl > 10 mEq/h, vancomycin > 10 mg/min, phenytoin > 50 mg/min)
  unreproducible and nursing-side administration reconstruction
  impossible. Fix: new `augment_iv_dosage_with_rate` helper (called
  from both `build_dosage_instruction` and
  `_build_discharge_medication_request`) resolves per-drug defaults
  from a new yaml catalog
  `clinosim/locale/shared/iv_infusion_defaults.yaml` — continuous
  drips (saline, KCl, insulin drip, pressors) get
  `doseAndRate.rateQuantity`; intermittent bolus drugs
  (antibiotics, PPI, blood products) get
  `timing.repeat.duration` + `durationUnit = "min"`; IV push
  drugs (< 5 min: naloxone, fentanyl, ketorolac, morphine push)
  intentionally get NEITHER, per feedback_semantic_correctness
  _over_coverage — a fabricated rate on a push drug is worse than
  an honest absence. Priority order at emit: explicit rate already
  in the dose text (`12 U/kg/h`, `100 mL/h`) wins over catalog.
  Post-fix coverage: 301/318 (94.7 %) on JP p=1000 s500; the
  remaining 17 are all catalog-declared push drugs. Constants live
  in yaml (`feedback_constants_live_in_external_config.md`) so
  pharmacists / nurses can tune rates without a code change; the
  catalog covers 74 drugs plus a `default` fallback (30-min bolus).
  Closes #966.
- **Issue #915 — Practitioner allocation broken (16 % (18/116)
  Practitioners never referenced by any Encounter/CareTeam).** Pre-fix,
  ED encounters hardcoded `assign_staff(..., "internal_medicine", ...)`
  in `simulator/emergency.py`, so all 4 emergency-medicine specialists
  (DR-EM-*) in the roster were unreferenced — every `EMER` encounter was
  attributed to an internist. Radiology `DiagnosticReport.performer` /
  `resultsInterpreter` fell back to the encounter attending, so all 4
  radiologists (DR-RAD-*) were also unreferenced. Allied-health staff
  (PT/OT/ST/RD/MSW + rehabilitation MDs) appeared in `Practitioner.ndjson`
  but no clinical resource ever named them. And `generate_roster`
  created 2 physicians each for `nutrition` and `medical_social_work`
  service lines (DR-NU-*, DR-ME-*) — depts that are staffed by
  dietitians / social workers, not MDs — leaving 4 perpetually-
  unreferenced practitioners. Fix (four coordinated changes):
  (1) `simulator/emergency.py:116` — ED attending drawn from
  `emergency_medicine` pool (falls through to any physician when roster
  has no DR-EM);
  (2) `output/fhir_r4/labs/diagnostic_report.py` — imaging DR
  performer / resultsInterpreter deterministically picks a radiologist
  from the roster via `sha-lite(role-salt + study_id + order_id)` hash
  (RNG-neutral additive per `feedback_rng_neutral_additive_field`);
  (3) `output/fhir_r4/encounters/care_team.py` — inpatient CareTeam
  gains PT / OT / ST / RD / MSW / rehab-physician participants via
  role-salted encounter-id hash, mirroring the pharmacist pattern
  (SNOMED role codes 36682004, 80546007, 159026005, 159033005,
  106328005, 309362007);
  (4) `modules/staff/engine.py` — physician generation skipped for
  `nutrition` and `medical_social_work` depts. Verified on JP p=1000:
  **112/112 Practitioners referenced (0 unreferenced)**, DR-EM own
  100+ EMER encounters each, DR-RAD signs 60+ radiology DRs each,
  allied-health each get 60+ CareTeam refs. MINOR — CIF
  `attending_physician_id` changes on `EMER` encounters (RNG cascade
  at `rng.choice`) and new CareTeam participants require a fresh
  `narrate` run. Closes #915.

### Changed

- **Statistical tuning: comorbidity multipliers + I25 70+ prevalence + PPSV23
  coverage aligned to MHLW audit targets (yaml-only).** The p=1000 seed=500
  JP audit (`scripts/audit_realworld_stats_jp.py`) flagged three cohort
  marginals that had drifted under the v0.5.0 marginal-preserving engine:
  (1) chronic conditions/patient MEAN was 2.99 vs MHLW 国民生活基礎調査
  2019 target 2.3 (65+ 平均 2.3, 全年齢 1.4), (2) I25 (ischemic heart
  disease) 70+ prevalence was 18.8% vs 冠動脈疾患 JCS 2018 target 10%
  (Δ+8.8pp), (3) PPSV23 lifetime 65+ M was 35.8% vs config target 40%
  (Δ-4.2pp) — under-shoot after care-seeking + min_age eligibility filtering.
  Fix: **yaml-only** — (1) reduced every `comorbidity_correlations`
  multiplier in `clinosim/locale/jp/demographics.yaml` by ~15% (e.g.,
  I10→E78 2.2→1.9, E11.9→N18 2.5→2.1) keeping JSH/JCS correlation SHAPE;
  US mirror in `clinosim/locale/us/demographics.yaml` applied the same
  ~15% reduction. (2) `chronic_prevalence.I25["70-99"]` lowered 0.10 →
  0.06 in `clinosim/locale/jp/demographics.yaml`; audit script mirror
  `CHRONIC_CONFIG_TARGETS_JP["I25"]` in `scripts/audit_realworld_stats_jp.py`
  updated to match. (3) `pneumococcal_ppsv23.coverage_by_age_sex["65-99"]`
  in `clinosim/locale/jp/immunization_schedule.yaml` bumped 0.40/0.42 →
  0.45/0.47 (M/F). Inline citation comments preserved; numeric values
  only. Per the marginal-preserving engine, the yaml value IS the target
  sampled marginal — adjustments picked so the emitted marginal lands
  near the MHLW benchmark. Classification: **MINOR** — cohort marginals
  shift (chronic prevalence + comorbidity load + immunization rate), so
  CIF ↔ narrative-CIF byte-identity across the sim window is not
  preserved; a fresh `narrate` run is required.
  Author: Claude.

### Added

- **Issue #961 — Death certificate (死亡診断書) Composition for deceased
  inpatients.** Pre-fix, 47/6,389 deceased patients on the JP p=6,389
  dataset (`Patient.deceasedDateTime` set) all received the same
  generic 退院時サマリー Composition as ambulatory discharges — zero
  死亡診断書 were emitted despite 医師法第 20 条 mandating one for
  every physician-certified death. Fix: **additive** new
  `death_certificate` document spec (LOINC 64297-5, verified via
  loinc.org LONG_COMMON_NAME) with a new `discharge_once_if_deceased`
  generation frequency that fires whenever
  `encounter.discharge_disposition == "exp"` (already populated by
  `inpatient.py:537` when `death_occurred`). Emits **alongside** the
  existing 退院時サマリー (never replaces it — the discharge summary
  remains required for billing/administrative discharge processing).
  Sections cover the 医師法第 20 条 legally-defined fields: 直接死因
  (immediate cause, sourced from `clinical_diagnosis.discharge_diagnosis_code`),
  直接死因までの期間, 原死因, 影響を及ぼした傷病名, 死因の種類, 解剖の有無.
  JP dispatch uses `jpfhir-doc-typecodes` CS with 死亡診断書 title
  (dual-slot in `.text` per feedback_dual_slot_at_emit_site_not_post_process);
  US dispatch uses LOINC + "Death certificate" title. Verified on
  JP p=1000 seed=500 2025-01-01→2026-03-31: 1/1 deceased patient
  received a death certificate, 0 false positives. Classification:
  **PATCH** — the fix is a new FHIR Composition emit derived from an
  existing CIF field (`Encounter.discharge_disposition`); no structured
  CIF byte drift beyond the additive `ClinicalDocument` stub entries
  which the narrative CIF ↔ structured CIF contract already covers via
  the two-pass lifecycle.
  Author: Claude.

### Changed

- **Issue #939 — Procedure catalog gaps for cardiology / neurosurgery /
  GI-obstruction admissions.** Pre-fix, the Procedure catalog was 65 codes
  / ~440 records across 40,066 encounters and completely omitted the
  standard-of-care interventions for four common admission reasons: 0/17
  MI admits had PCI, 0/101 HF admits had pacemaker/ICD/CRT, 0/6 ICH
  admits had craniotomy/hematoma-evacuation, 0/9 ileus admits had ileus
  tube or bowel resection. Root cause: the bedside procedure engine
  (`clinosim/modules/procedure/engine.py`) held disease → procedure
  dispatch rules only for orthopedic + general-surgery admissions.
  Fix: **additive** — five new entries added to `_BEDSIDE_PROCEDURES` +
  `_PROCEDURE_METADATA` (`coronary_pci`, `pacemaker_implant`,
  `craniotomy_hematoma_evacuation`, `ileus_tube_placement`,
  `bowel_resection`) with real MHLW K-codes (K546, K597, K164-1, J034-2, K719)
  added to
  `clinosim/codes/data/k-codes.yaml` and CPT codes (92920, 33208, 61312,
  44500, 44140) added to `clinosim/codes/data/cpt.yaml`. Dispatch table
  `_ISSUE939_PROCEDURE_RULES` maps `acute_mi` → PCI @ 0.85,
  `heart_failure_exacerbation` → pacemaker @ 0.10, `hemorrhagic_stroke`
  / `subdural_hematoma` → craniotomy @ 0.35, `ileus` → tube @ 0.60 +
  resection @ 0.20 (JCS / JSNS baseline uptake). Each dispatch draws
  from a per-(encounter, proc_type) sub-RNG
  (`issue939_procedure_seed`) so the additive emissions do NOT cascade
  the shared patient-scoped rng — every existing lab / imaging /
  discharge-Rx / memoize consumer keeps its pre-fix byte-shape; only
  the new Procedure records join the CIF. Consequence: structured CIF
  gains Procedure rows for the four admission-reason cohorts (rates
  match spec on the 500-encounter cohort test), so a fresh `narrate`
  run is required for CIF ↔ narrative-CIF consistency — MINOR (v0.6.0).
  Closes #939.
- **MINOR driver** — `chronic_prevalence` yaml values for **E11.9 (T2DM)**,
  **N18 (CKD)**, and **J44 (COPD)** in both `clinosim/locale/jp/demographics.yaml`
  and `clinosim/locale/us/demographics.yaml` restored to hospital-user
  cohort targets. The Issue #739 ~0.5× downscale was double-compensation
  under the v0.5.0 marginal-preserving engine (#902) and caused the
  emitted cohort to under-shoot the intended hospital / Medicare-user
  targets (JP E11.9 70+ 13.27% vs ~20%, N18 60-69 7.26% vs ~15%, etc.).
  US also restores E78 downscale. YAML-only fix — no code change; the
  marginal-preserving engine already handles the new base_prev values
  correctly. B-3 phase 2 completion. Closes #919.
- **Issue #927 — Ambulatory (AMB) encounter length by visit type.**
  Pre-fix, every outpatient encounter (~37k in JP p=10000) had
  `Encounter.length` drawn from a uniform `rng.integers(15, 45)`
  regardless of visit purpose, producing a flat 15-44 min plateau that
  excluded the 5-10 min 再診 (return-visit) peak that dominates JP
  primary-care volume. Length is now drawn from a per-visit-type
  triangular distribution whose parameters live in
  `clinosim/locale/<country>/ambulatory_visit_length.yaml`
  (grand-design rule: tunable constants live in yaml, not code):
  JP `chronic_followup` triangular(5, 9, 20) — the 再診 short tail;
  JP `health_screening` triangular(20, 30, 45) — 特定健診 intake;
  plus buckets for `post_discharge` and `pediatric_visit` and US
  equivalents keyed on AHRQ MEPS / CPT E/M reference visit lengths.
  The sampler routes through the `clinosim.determinism` proxy
  (cross-platform bit-reproducible) via a per-encounter sub-RNG
  (`ambulatory_visit_length_seed`), which isolates the length draw
  from the caller's `opd_rng` — downstream RNG consumers (staff, vitals,
  labs, prescription sampling) keep their pre-fix byte-shape. The
  removed constants `OUTPATIENT_VISIT_DURATION_MIN_MIN` and
  `OUTPATIENT_VISIT_DURATION_MAX_MIN` have no external callers.
  Home-visit / inpatient / ED length logic is intentionally unchanged.
  Consequence: Structured CIF `Encounter.length` distribution changes
  for outpatient encounters — this is the intended fix; a fresh
  `narrate` run is required for consistency, so the next release is
  MINOR (v0.6.0).

- **Issue #926 — Post-mortem event emission gate.** Every FHIR bundle
  went through a bundle-finalize walk that dropped resources whose
  timestamps fall after the subject `Patient.deceasedDateTime`, and
  `Patient.active` now flips to `false` for deceased patients (was
  `true` for 5/5 deceased at p=1000 baseline). The immunization
  enricher additionally clamps `_as_of` at date_of_death so the
  annual flu scheduler cannot pick a post-mortem November. The
  bundle-level filter is belt-and-braces — it walks
  effectiveDateTime / issued / authoredOn / occurrence / recorded /
  collected / date / performed / started + Period.start/end mirrors,
  drops YYYY-MM-DD > deceasedDateTime, and keeps same-day terminal
  activity (labs, MAR, death certificate). RNG shape is preserved
  for living patients; deceased-subset immunization records shift
  slightly because the shortened `as_of` window changes the number of
  `rng.random()` draws inside `generate_immunizations`. Closes #926.
- **Issue #921 — Adult vaccine timing seasonality.** Flu was
  single-month (100% of 22,538 doses in November across 10 seasons)
  and COVID-19 was uniform-monthly with no wave structure. New
  yaml-driven `seasonal_distribution` block per country selects flu
  month from Oct-Feb (JP, Nov peak) / Sep-Feb (US, Oct-Nov peak); new
  `wave_epochs` block per country drives COVID-19 with a two-stage
  sampler (age-weighted epoch pick → monthly_curve within the clipped
  epoch window). Both fall back to legacy behavior when yaml is
  absent (bit-identical for callers without the config). Preserves
  the #928 death gate via the `_as_of` clamp. RNG cascade limited to
  the immunization sub-RNG stream
  (`ENRICHER_SEED_OFFSETS['immunization']`); master untouched.
  Micro-simulation (500 JP patients, 10y): Nov = 40% of flu, COVID
  wave peaks 2021-06 / 2021-11 / 2022-11 / 2023-11 / 2024-11 with
  documented gaps. → **PATCH** per commit body. Closes #921.
- **Issue #922 — Pediatric over-representation and elderly
  under-representation.** JP emitted cohort ran 0-14 at 17.42% vs
  MHLW 患者調査 2020 5.4% target and 65+ at 44.34% vs 56%. Root cause:
  well-child + immunization pediatric schedule fired 9.56
  encounters/patient at severity=0.0, bypassing the care-seeking
  gate. Three composed structural fixes:
  (1) `clinosim/config/pediatric_schedule.yaml` well_child_infant
  [6,7,8] → [3,4,5], well_child_early [2,3] → [1,2],
  immunization_infant [2,3] → [1,2] toward MHLW 乳幼児健康診査 cadence.
  (2) New `care_seeking.age_conditional` block in
  `locale/{jp,us}/demographics.yaml` (mirrors the sex_ratio pattern);
  resolved via `_care_seeking_threshold_mean` — RNG-shape neutral
  (only the `mean` argument to `rng.normal(mean, sd)` changes).
  (3) `modules/pediatric/calendar.py` participation gate at top of
  `generate_pediatric_events` — one `prng.random()` per person-year
  decides whether the family skips this year's entire schedule.
  Post-fix p=1000 s=500 audit: 0-14 8.0%, 65+ 50.0%, 75+ 30.6%; all
  bands 25-84 pass ±3pp vs 患者調査. Cohort-shape RNG cascade →
  **MINOR** (v0.6.0). Closes #922.
- **Issue #947 — Sex-locked ICD-10 dispatch.** Six female patients
  in the p=6389 v0.5.0 snapshot emitted `N41.0` (acute prostatitis)
  from the UTI differential picker. Root cause: two per-file inline
  `_SEX_RESTRICTED_ICD = {"N40": "M"}` tables covered exactly BPH;
  every other anatomy-locked ICD (N41, N70-N77, O00-O9A, C50-C63,
  etc.) could silently emit onto the opposite-sex patient. Fix — new
  canonical yaml `clinosim/locale/shared/icd10_sex_restrictions.yaml`
  + `clinosim/simulator/sex_gating.py` (loader + two helpers:
  `is_sex_locked_for` / `pick_sex_compatible_dx_code`). The
  differential picker in `modules/diagnosis/engine.py::
  get_current_diagnosis_code` walks the already-probability-sorted
  candidate list to the next sex-compatible entry — no fresh RNG
  state consumed, preserving cross-platform bit-reproducibility.
  Every candidate locked → falls back to `UNRESOLVED_DIAGNOSIS_ICD`
  (R69) rather than emit a locked code. Also unifies the two inline
  tables through the helper. New regression tests at
  `tests/unit/simulator/test_sex_gating.py` cover N41.0 on females /
  O-chapter on males / neutral codes never blocked / unknown sex
  never blocks. Closes #947.
- **Issues #938 + #940 — Age gates for adult social-history and
  LTCI.** Adult alcohol / smoking Observations and LTCI carelevel
  Observations previously emitted for every patient regardless of
  age. New `age_gates.{alcohol,smoking}_min_age` (default 15 per
  USPSTF / MHLW 高校 health-checkup) in
  `modules/sdoh/reference_data/social_history.yaml` — pediatric rows
  are now absent (spec-clean, no placeholder). New
  `eligibility_gates` in `modules/care_level/reference_data/
  care_level.yaml` implements the 介護保険 rules: 第1号被保険者 (universal)
  age ≥ 65; 第2号被保険者 (requires 相当疾病) age 40-64 with a
  chronic condition in the F00 / G30 / G20 / J44 / I60-I69 / G12.2 /
  M80 subset that clinosim actually emits. Eligibility filter runs
  after the per-patient sub-RNG draw, so RNG shape is unchanged for
  skipped patients. p=1000 s=500 verification: 0-14 alcohol/smoking
  0 (was 8), 40-64 carelevel 0 (was ~1-2% category error), 65+
  carelevel 19 (was universal). Closes #938 + #940.

### Fixed

- **JP Coverage.period + insurance-type age gate** (Issue #923). Two
  defects converged into ≥32 % of JP encounters being emitted without a
  valid Coverage row:
  - Every `Coverage.period` was a single hard-coded fiscal year
    (`2025-04-01 .. 2026-03-31`), leaving 32.9 % of encounters (11,908
    before start + 1,270 after end at p=10000) outside any Coverage.
  - The identity-driven `Coverage.type.text` sampler had no age gate:
    142 patients aged ≥ 75 carried non-`後期高齢者医療制度` insurance
    (`高齢者の医療の確保に関する法律` §50 requires all ≥ 75 residents to
    enrol in 後期高齢者医療制度), and 157 minors (< 18) were booked as
    `被用者保険（被保険者）` — a role a child cannot legally hold.
  Fix: `_build_coverage_resources` now emits **one Coverage row per
  fiscal year** the patient has encounters in (JP FY = 4/1 → 3/31,
  boundaries in `locale/jp/identity.yaml::fiscal_year`), with the
  category re-evaluated per FY: ≥ 75 at period end → `後期高齢者医療制度`
  (payor swapped to the 後期高齢者 insurer, 1割 copay); < 18 at period
  start on an employee policy → demoted to `被扶養者`. The JP identity
  provider (`_sample_scheme`) additionally refuses to nominate a minor
  as a household subscriber (all-minor households fall back to 国保).
  Verified on p=1000 seed 500 (2025-01-01 → 2026-08-31): encounters
  outside any Coverage.period 0/4011 (0.00 %, was ~40 %); minors on
  被保険者 0 (was 157). PATCH-scope — CIF unchanged, FHIR emit only.
- **Issue #924 — Referral letter self-loop.** JP-CLINS 診療情報提供書
  (LOINC 57133-1) previously emitted `Organization/hospital-main` in
  BOTH `920` (紹介元) and `910` (紹介先) `entry.reference`, giving a
  self-loop in 100% of referral Compositions while the narrative
  asserted `紹介先:他院`. Fix: new catalog
  `clinosim/locale/jp/external_organizations.yaml` (10 plausible 診療所
  / 病院 / 大学病院) + `documents/referral_orgs.py` samples an entry from
  `(patient_id, encounter_id)` via `sha256 % N` (RNG-neutral per
  `feedback_rng_neutral_additive_field.md`; no master-RNG
  consumption, stable across processes and platforms). The referral
  Composition builder overrides `910`'s entry + narrative with the
  sampled facility; `920` still pins hospital-main since all fire
  paths model outgoing referrals. `_bb_compositions` appends only the
  Organizations actually referenced by an emitted letter (orphan
  catalog entries stay out of ndjson). Verified on JP p=500 s=500:
  self-loops 8 → 0, distinct 910 destinations 1 → 5, narrative reads
  e.g. `紹介先:佐藤ファミリークリニック。`. FHIR-emit-only,
  byte-identity preserved for non-referral outputs. → **PATCH**.
  Closes #924.
- **Issue #920 — Discharge / outpatient-renewal MedicationRequests
  missing structured dose.** `_build_discharge_medication_request`
  populated `dosageInstruction` with only `route` and free-text
  `dose`; the structured `doseAndRate.doseQuantity` was never
  written, so 91.2% of MedicationRequests (83,506 / 91,532 at
  p=10000) shipped with no numeric dose — a Japanese prescription
  without a dose is legally invalid. Fix parses `item.dose` (e.g.
  `"5mg"`) + `item.frequency` (`"bid"`) via the same
  `parse_dose_string` / `_FREQ_PER_DAY` helpers the inpatient
  `build_dosage_instruction` path uses (single-source parsing).
  Emits `doseAndRate.doseQuantity` when parseable, `timing.repeat`
  when a frequency is available, and `rateQuantity` for IV
  continuous-infusion patterns (`"/h"`, `"continuous"`, `"drip"`);
  unparseable dose → element omitted rather than fabricated
  (`feedback_semantic_correctness_over_coverage`). Two
  `chronic_medications.yaml` entries with empty `dose` from the
  earlier bare-name migration (#442) restored with 添付文書-cited
  defaults (Adoair 250 Diskus 1回1吸入 1日2回, サルタノールインヘラー
  100μg 発作時頓用). JP p=200 s=500 verification: has_dose 8.5% →
  97.9%; residual 2.1% is genuine no-fixed-dose supportive IV /
  vaccine / mEq range strings. Closes #920 and closes #910 (subsumed
  — audit shows anti-thrombotics are already 100% oral in JP output).
- **Issue #925 — Composition.section.entry empty.** At v0.5.0 the
  SOAP-note (34131-3) and JP-CLINS discharge-summary (18842-5)
  Composition builders emitted `section.title` / `section.code` /
  `section.text.div` but never populated `section.entry[]`, so a
  document-first FHIR consumer had no structured link from a
  Composition to its underlying MRs / Observations / Procedures /
  Conditions (37,028 SOAP notes + 668 DS at p=10000). Fix: single
  `_build_encounter_resource_index(entries)` walk in
  `documents/composition.py` buckets already-emitted resources by
  `(encounter.reference, resourceType)`; the index is refreshed in
  `_build_bundle` immediately before the first Composition builder
  fires and threaded through `BundleContext.encounter_resource_index`.
  `_SECTION_ENTRY_TYPES` maps section-title → resourceType-bucket
  (plan → MR+SR+Procedure, objective → Obs+DR, assessment →
  Condition, etc.); narrative-only sections (subjective / HPI / chief
  complaint) stay text-only. JP-CLINS eDS section builder extends
  `_JP_DS_MULTI_ENTRY_TYPES` for 342 / 344 / 444 (333 hospital_course
  intentionally omitted — pinned to `JP_DocumentReference`).
  Encounter-id resolution routes CIF ids through
  `resolve_encounter_id` before lookup with a fall-through so unit
  tests pre-keying the index still work. Zero eligible resources →
  `entry` omitted rather than `entry: []`. JP p=500 s=500 verification:
  34131-3 SOAP 0/1713 → 1713/1713 populated, 18842-5 DS 0/39 → 39/39
  populated; narrative-only slugs (10164-2 HPI etc.) correctly stay
  empty per spec. FHIR-emit-only → **PATCH**. Closes #925.
- **Issue #944 — Coverage.status vs snapshot_date.** Pre-fix,
  `Coverage.status` was hard-coded `"active"` for every per-FY row,
  regardless of whether `period.end` fell before CIF `snapshot_date`
  (FHIR R4 requires "cancelled" for expired coverage). New
  `_derive_coverage_status(period_end, snapshot_date)` helper:
  returns `"cancelled"` iff `period.end < snapshot_date`; boundary
  (`period.end == snapshot_date`) inclusive → still active;
  `snapshot_date is None` defaults to `"active"` (identity-only
  tests / legacy CIF without metadata — backward compatible).
  `_build_coverage_resources` gains an optional `snapshot_date` arg;
  `BundleContext` gains a `snapshot_date` field populated by
  `convert_cif_to_fhir` reading `cif/metadata.json` (soft-failure).
  Verification (JP p=1000 s=500, snapshot 2026-03-31): 1016 Coverage
  → 554 active (FY2025 current) + 462 cancelled (FY2024 expired,
  previously all falsely active). Zero mismatch between period.end
  and status. Closes #944 (remaining part after #934 fixed multi-FY
  + age-gate portions).
- **Issue #941 — Encounter.hospitalization.admitSource +
  dischargeDisposition dual-slot regression.** Reporter measured
  0/703 populated IMP encounters, but the emit path DOES set
  `coding.code` correctly; the visible failure was that
  `coding.display` carried the JP label and the
  `_strip_japanese_display_on_english_only_systems` post-processor
  stripped it (HL7 admit-source / discharge-disposition CodeSystems
  are on the English-only-CS prefix allowlist), while `.text` was
  never populated at emit site. Fix pairs an EN-canonical
  `coding[0].display` (survives HAPI validation AND the strip walker)
  with a locale-resolved `.text` slot per the dual-slot pattern
  documented in `feedback_dual_slot_at_emit_site_not_post_process`.
  Also honours `deceased=True` when the CIF-side discharge_disposition
  is unset — falls back to yaml-configured `deceased_code` (`"exp"`)
  instead of `fallback_code` (`"home"`); defence in depth for
  hospital-mortality analytics. Fallback + deceased codes + JP-CLINS
  ValueSet binding URLs live in
  `clinosim/locale/shared/encounter_disposition_defaults.yaml`.
  JP p=1000 s=500 verification: admitSource populated 0/87 → 87/87;
  dischargeDisposition 0/87 → 82/87 (5 in-progress IMPs correctly
  have no discharge); deaths 5/5 marked `exp`. Emit-only, no CIF
  schema addition, no byte-diff on already-populated `.text` →
  **PATCH**. Closes #941.
- **Issue #945 — Universal post-snapshot event filter.** For
  inpatients whose admission was still open at CIF `snapshot_date`,
  the generator pre-emitted planned future events (nursing notes,
  vitals, MAR, imaging, DR, MR, Composition) with
  `effectiveDateTime` / `date` / `started` AFTER snapshot — 4,798
  leaked event resources at v0.5.0 p=10000, furthest event 28 days
  past snapshot. New `_drop_entries_after_snapshot` universal filter
  placed after the #928 death filter in `_build_bundle`, walks every
  non-dimensional bundle entry, extracts every gating timestamp
  (effectiveDateTime / issued / authoredOn / occurrence / recorded /
  collected / date / performed / started plus Period.start on period
  / effectivePeriod / performedPeriod / occurrencePeriod plus
  DocumentReference.context.period.start), and drops the entry when
  any YYYY-MM-DD prefix exceeds `ctx.snapshot_date` (inclusive on
  snapshot day). `_POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES` whitelists
  Patient / Encounter / Coverage / CareTeam / Practitioner /
  PractitionerRole / Organization / Location / Endpoint / Device /
  Medication — `Encounter.period.end` for open admissions and
  `Coverage.period.end` for active insurance legitimately reach past
  snapshot (#944 already flips Coverage.status). Uses `.start` only
  (not the `.end` mirror the death filter uses) so an infusion begun
  before snapshot with a projected end past snapshot survives. A
  second-pass reference scrubber removes dangling `.result[]` /
  `.section[*].entry[]` / `.hasMember[]` / `.derivedFrom[]` /
  `.basedOn[]` / `.report[]` / `.context.related[]` /
  `MedicationAdministration.request` after cascade-drop (fixed-point
  bounded at 3 passes), closing the 51 dangling references that
  otherwise broke `reference_integrity` on US p=100 shards. Per-type
  drop counts surface via `snapshot_filter_dropped` in `simulator.log`.
  RNG-shape neutral (post-process filter, no draws). JP p=1000 s=500
  verification: 437 event-typed entries with datetime > snapshot →
  0; filter log `{"ClinicalImpression": 51, "Observation": 182,
  "DocumentReference": 204}`. **PATCH** per commit body. Closes #945.
- **Vulture false-positive whitelist for `load_allergens`.**
  Vulture (60% confidence) reported `load_allergens` unused after
  #942 added a sibling `load_allergen_config`, splitting the intent
  path. Both functions are kept (legacy catalog shape vs the new
  NKA + polyallergy blocks) and `load_allergens` is called at
  `engine.py:153` in `allergy_enricher`, imported by two unit
  tests, and documented as public API — whitelist entry added to
  `vulture_whitelist.py`.

### Added

- **Issue #946 — Anthropometric vitals (height / weight / BMI /
  head-circumference).** Pre-fix, not a single body-height /
  body-weight / BMI / head-circumference Observation was emitted in
  v0.5.0 (0 records across 6,389 patients / 1,243,667 Observations),
  breaking BMI analytics, weight-based drug-dose verification,
  pediatric growth-chart consumers, frailty / sarcopenia assessments,
  and 栄養管理計画書 Composition consistency. Per encounter now
  emits four LOINC-coded Observations (`category = vital-signs`):
  8302-2 body height (cm), 29463-7 body weight (kg), 39156-5 BMI
  (kg/m²), 8287-5 head circumference (cm — pediatric only, WHO / AAP
  routine-measurement cutoff age ≤ 3, tunable in yaml). Adults use
  fixed `patient.height_cm` + per-encounter weight drift; pediatric
  values come from per-age × per-sex p50 medians in
  `clinosim/locale/shared/anthropometric_reference.yaml` (WHO /
  MHLW / MEXT for JP; WHO / CDC for US); BMI is computed at emit
  time from emitted height and weight so the triple is internally
  consistent. Per-encounter noise derived via
  `hashlib.sha256(f"{patient_id}|{encounter_id}|<suffix>")` →
  Gaussian quantile through `mpmath.erfinv` (prec=128) — the same
  pattern as `_derive_rh_factor`, RNG-neutral per
  `feedback_rng_neutral_additive_field.md` (master stream untouched).
  All tunables (clamp bounds, pediatric medians, head-circ max age,
  adult-path threshold, per-encounter noise SDs) live in the
  anthropometric_reference.yaml. JP p=1000 s=500 verification:
  8302-2 / 29463-7 / 39156-5 each 3,654 records / 576 patients;
  8287-5 69 records / 12 pediatric patients (age ≤ 3). BMI
  consistency spot-check within ±0.1 rounding. Introduces new
  CIF-independent Observations tied to encounter-time values →
  **MINOR** (v0.6.0) per `feedback_versioning_policy_
  cif_narrative_consistency`. Closes #946.
- **Issue #942 — AllergyIntolerance NKA positive assertion +
  polyallergy.** Pre-fix, 84.9% of patients had zero
  `AllergyIntolerance` records (5,424/6,389 at JP p=1000 s=500) and
  polyallergy was 0% — "absent" was ambiguous between "no known
  allergy" and "not assessed". Every patient now carries at least
  one record. NKA emit uses SNOMED `716186003` "No known allergy"
  with localized `code.text` (`アレルギー歴なし` JP /
  `No known allergies` US), `clinicalStatus=resolved` /
  `verificationStatus=confirmed`; `type` / `category` /
  `criticality` omitted per NKA shape. Bypasses the JFAGY JP-Core
  substitution — NKA is a status code, not a JFAGY allergen.
  Polyallergy: age-conditional conditional probability given ≥ 1
  allergen (child 10% / adult 25% / elderly 55%), +15%
  chronic-illness bonus (C / N18 / D80-D84), 2-4 records with
  `additional_count_weights` (60/30/10). Secondary allergens
  sampled without replacement from the catalog; penicillin biases
  next-allergen category weights toward medication (+20%
  cross-reactivity). All tunables live in
  `allergens.yaml` under `nka` / `polyallergy` / `cross_reactivity`
  blocks (`feedback_constants_live_in_external_config`). RNG shape:
  per-patient sub-RNG via `derive_sub_seed` (SHA256 pattern) —
  master stream untouched, only the `AllergyIntolerance` emission
  stream shifts. Narrative `_build_allergies` collapses a
  single-NKA cohort to the NKDA fallback phrasing rather than
  surfacing "no known allergy" verbatim. p=1000 s=500 verification:
  0 patients with zero records (was 5,424/6,389), polyallergy 4.17%
  overall, elderly 5.21% > adult 3.45%. `AllergyIntolerance` CIF
  reshapes → narrative regeneration required → **MINOR** (v0.6.0).
  Two `test_document_chain*.py` baseline_prevalence expectations
  widened 5-30 → 95-150 (per-patient rate now ≥ 100%; load-bearing
  detections preserved). Closes #942.
- **Issue #943 — Cancer + obstetric service lines.** Closes the
  0-emission gap for oncology and obstetrics and dilutes the I10
  hypertension dominance that skewed the encounter reasonCode
  distribution to 41%. Oncology: five MHLW / SEER-calibrated cancers
  added — C18 colon / C22 liver / C34 lung / C50 breast (F-only) /
  C61 prostate (M-only) — via `chronic_prevalence` in JP + US
  `demographics.yaml` with age gates, quarterly surveillance visits
  in `chronic_followup.yaml` with tumor markers, and representative
  regimens in `chronic_medications.yaml` (Capecitabine/Oxaliplatin,
  Sorafenib/Lenvatinib, Osimertinib/Pemetrexed/Carboplatin,
  Tamoxifen/Anastrozole/Trastuzumab, Bicalutamide/Leuprorelin).
  C22 added to ICD-10 + ICD-10-CM catalogs. Obstetrics: Z34
  (supervision, F 20-44 active-pregnancy proxy) + Z37 (delivery
  outcome marker, F 25-64 past-birth marker); Z34/Z37/Z38 added to
  ICD-10 catalog, Z34.90/Z37.9 to CM catalog; Z34 monthly prenatal
  follow-up with folic acid + iron supplements. I10 dilution:
  `chronic_followup` interval 1 → 4 months (JSH quarterly cadence
  for stable HTN); JP prevalence 0.20/0.50/0.65 → 0.11/0.30/0.40
  by age band; US 0.33 → 0.22. JP p=1000 s=500 verification: cancer
  Conditions 0 → 46, obstetric Conditions 0 → 33 (Z34: 13, Z37:
  20), I10 encounter reasonCode share 41% → 24.7%, chemo/prenatal
  MedicationRequests 0 → 259. Scope limitations tracked in
  follow-up **Issue #957** (deep chemo cycle scheduling — FOLFOX
  infusion days, taxane pre-med; delivery Encounter + mother-baby
  link + newborn Patient generation + Z38 birth event; no radiation-
  therapy Procedure emission K722/K731; no oncology-specific
  Composition). RNG cascade across every seed / country (new
  chronic codes cascade sampling, I10 retuning) → **MINOR**
  (v0.6.0). `test_memoize_hit_bit_identical` xfail loosened to
  `strict=False` — the specific p=100/s=42 fixture no longer
  triggers with the shifted cohort; underlying defect class
  unchanged (other seeds still exhibit it). Fixture updates:
  `test_fhir_family_history` accepts any `C50*` prefix for US
  billable-leaf resolution (`C50.919`);
  `test_anticoag_carryforward` reseeded 49 → 55 (same maintenance
  pattern as 2026-07-07 / 89 B-3 / 90 determinism / #933 restore).
  Closes #943.
- **Anticoag-carryforward integration test scouted to seed=49** (post
  #933 restore). The B-3 chronic-prevalence restore reshaped the US
  E11.9 / E78 / J44 / N18 marginals, causing seed=45 to lose the
  AFib + 2-admission + newly-started-anticoag candidate; seed=49 is
  the first that retains the fixture (POP-000360). Fixture-only
  change; same maintenance pattern as the seed=42 → 43 migration in
  the v0.5.0 release notes. (Later re-scouted to seed=55 in #956;
  see the Added entry for Issue #943.)

## [0.5.0] - 2026-08-28

**MINOR** — Two independent MINOR drivers folded into this release:

1. B-3 marginal-preserving chronic-condition sampler reshapes
   `chronic_conditions` per patient (Structured CIF change; fresh
   `narrate` required).
2. Cross-platform bit-reproducible RNG variates for byte-identity
   between Mac ARM and x86 Linux (RNG shape changes; fresh CIF+narrate
   required).

2026-08-28 post-Issue-#854 audit resolutions + 2026-08-28 cross-platform
determinism + narrative-review follow-ups (pediatric localization,
per-day lab filter). See
[`docs/reviews/2026-08-28-post-p1000-audit.md`](docs/reviews/2026-08-28-post-p1000-audit.md)
and
[`docs/reviews/2026-08-28-cross-platform-determinism.md`](docs/reviews/2026-08-28-cross-platform-determinism.md)
for the per-finding timelines and technical summaries.

### Changed

- Progress-note narrative now filters labs to the correct hospital day
  and adds two new context fields for the LLM. Prior behavior:
  `_render_abnormal_labs` filtered on `lab["day"]` but CIF lab_results
  carry only `result_datetime`, so every day's progress note cited the
  day-0 admission labs verbatim (POP-000021 DKA case: 12 progress notes
  all quoting Glucose 518 / pH 7.18 / HCO3 10.1 despite CIF showing
  day-by-day recovery). New `clinosim/modules/document/narrative/lab_timeseries.py`
  module (5 pure helpers, 17 unit tests) computes day-of-lab from
  `result_datetime - admission_datetime` and exposes:
  * `abnormal_labs_today` — today's measured H / L / critical labs
    (existing key; filter now works)
  * `lab_trend_today` — per today-measured lab: prior value + flag +
    direction (改善 / 悪化 / 不変 / 初回測定 in JA; improving /
    worsening / stable / initial in EN)
  * `lab_current_state` — carry-forward: abnormal labs from earlier
    days not redrawn today, cited with `(day N)` suffix
  Prompt template (JA + EN) rules pin `lab_trend_today` as the ONLY
  authorized source of trend claims (LLM must not invent trend not
  listed). H100 post-fix regen on the DKA case confirms day-3
  progress note now cites day-3 labs with trend words + carry-forward
  of earlier-day abnormals with proper day suffix. **PATCH** — CIF
  byte-identical to pre-fix; only narrative rendering changes.
- Bit-reproducible RNG variates for cross-platform byte-identity.
  ``numpy.random.Generator.beta`` / ``.normal`` / ``.exponential``
  reach ``libm`` for ``log`` / ``exp`` / ``pow`` / ``cos``, and IEEE 754
  mandates correct rounding only for basic arithmetic + ``sqrt`` — not
  for transcendentals. Apple Silicon and x86 Linux ``libm``
  implementations differ at the last few ULP, which shifts every
  downstream ``rng.random()`` cursor. In session s88j-late this drift
  produced 13-file delta and content differences in every "common"
  file when regenerating ``p=10000 s=500`` on Mac vs H100.
  New ``clinosim.determinism`` module reimplements the three variates
  on top of ``rng.random()`` (pure integer arithmetic — bit-identical
  across platforms) and ``mpmath`` transcendentals (pure Python integer
  arithmetic — bit-identical across platforms). Precision constant
  lives in ``clinosim/config/determinism.yaml`` (grand-design
  principle: tunables outside code). A tiny ``_DeterministicRngProxy``
  wraps every ``np.random.default_rng(...)`` at the ten simulator
  entry points; downstream call sites see the same Generator API and
  keep the same signatures, so no domain-code edits were needed for
  the ~81 ``rng.{beta,normal,exponential}`` call sites the codebase
  contains today. Cross-platform byte-identity verified against fresh
  regen on Mac ARM + H100 x86: US p=100 s=42 → 24/24 files identical,
  US p=500 s=42 → 25/25 files identical. RNG shape changes →
  structured CIF regenerates (algorithms differ from numpy's Cheng /
  Ziggurat), narrative CIF regenerates alongside → **MINOR** bump
  under the versioning policy. New dep: ``mpmath>=1.3`` (pure Python,
  ~200 KB).
- Population chronic-condition sampling now preserves marginal prevalence
  (B-3). `demographics.yaml → chronic_prevalence[code][band]` is now
  semantically the target marginal prevalence in the **sampled synthetic
  population** (the pipeline input; the emitted patient cohort skews
  sicker via care-seeking + encounter-emission filters and is by design).
  `clinosim/modules/population/engine.py` rescales per-patient sampling
  probability by the population-expected compound (comorbidity × BMI ×
  smoking) multiplier so `E[final_prev] ≈ base_prev` across the age × sex
  band, while each multiplier still shapes WHICH patients get the
  condition. Discovered via post-Issue-#854 p=1000 audit: under the old
  multiplicative pipeline, chronic marginals over-shot targets by 2-5× on
  cascading-comorbidity codes (JP p=1000 s=42 examples: I25 age 70+ 0.488
  vs target 0.10, E78 age 70+ 0.824 vs 0.45, mean chronic conditions/
  patient 3.24 vs MHLW 65+ 2.3). Post-fix regen at JP p=1000 s=42: I25
  70+ 0.161, E78 70+ 0.520, mean 2.63 — the residual over-shoot is care-
  seeking filter bias which is by design (hospital-catchment skew).
  The previous "reduce base_prev" workaround (Issue #739 for
  E11.9/N18/US T2DM/COPD) was surgical and did not generalize — the
  new engine handles the systematic case with no per-code manual
  tuning. New pure helpers on `population/engine.py`:
  `_target_prev_at_age`, `_bmi_category_probabilities`,
  `_smoking_status_probabilities`, `_expected_lifestyle_multiplier`,
  `_expected_comorbidity_multiplier`. No new tunable constants — all
  inputs come from existing yaml (grand-design principle). The
  Issue #739 base_prev downscales in `chronic_prevalence` are now
  over-compensations against the new engine and will be restored to
  their intended hospital-cohort targets in a follow-up recalibration
  PR (B-3 phase 2). Structured CIF changes on `chronic_conditions`
  list per patient, narrative CIF referencing those records will
  regenerate → **MINOR** bump under the versioning policy.
- Anticoag-carryforward integration test scouted to seed=43 (was 42).
  The B-3 marginal-preserving sampler reshapes chronic conditions
  cohort-wide, so seed=42 no longer contains the required AFib +
  2-inpatient-admissions + newly-started-anticoag fixture; seed=43
  retains one such patient. The test's own docstring already
  authorizes seed migration when the fixture drifts. Fixture-only
  change; no invariant relaxation.

### Docs

- Clarify per-season vs cumulative-record semantics on
  `coverage_by_age_sex` in `clinosim/locale/{jp,us}/immunization_schedule.yaml`
  and add a "Cumulative record vs per-season" section to
  `modules/immunization/README.md` (+ ja). Discovered via post-Issue-#854
  p=1000 audit: raw "% of 65+ patients with ≥1 Immunization record"
  hits ~100%, which looked like a bug against MHLW インフルエンザ 65+
  ~53% (per-season). Per-vaccine per-scheduled-dose measurement on the
  same sample confirms actuals match config within ±5% (flu M 0.503
  vs 0.55, F 0.570 vs 0.58, COVID lifetime M 0.906 vs 0.90, F 0.952 vs
  0.92, PPSV23 M 0.355 vs 0.40, F 0.441 vs 0.42). Aggregate "≥1 record"
  vs per-season MHLW is an apples-to-oranges error — with
  `history_years=10` a moderate per-season rate accumulates to ~1.0
  over the EHR window, which is the correct behavior for a
  hospital-attending elderly patient. No code / config value change.
  → **PATCH** under the versioning policy.
- Clarify hospital-catchment skew on `age_distribution` in
  `clinosim/locale/{jp,us}/demographics.yaml` and add a "Cohort skew vs
  sampled population" section to `modules/population/README.md` (+ ja).
  Discovered via the same p=1000 audit: JP 65+ share in the emitted
  cohort is 48% vs the `age_distribution` config target 30% (Census).
  Root cause is by-design — the `age_distribution` table is the
  **sampled population** target (matching each country's Census), then
  the care-seeking threshold + encounter-emission gate filter out
  non-visiting persons, so the emitted patient cohort skews
  elderly-heavy by construction. Against MHLW 患者調査 2020 (65+ ≈ 56%
  of hospital patients) the emitted cohort is far closer than against
  Census. Do NOT re-weight `age_distribution` to make the cohort match
  Census — that would break the general-population sampling contract
  depended on by comorbidity / life-expectancy / seasonal-risk
  calculations. No code / config value change. → **PATCH**.
- Add `scripts/audit_realworld_stats_jp.py` — JP cohort vs real-world
  statistics audit with corrected benchmarks (MHLW 患者調査 for age,
  per-vaccine per-scheduled-dose for immunization, MHLW / JCS / JDS /
  JSN guideline prevalence for chronic diseases). Replaces the ad-hoc
  scratchpad script the p=1000 audit used. Registered under
  "Data-refresh helpers" in `scripts/README.md`. Diagnostic only; not
  a hard gate. → **PATCH**.
- Clarify `AllergyIntolerance` scope in
  `clinosim/modules/allergy/reference_data/allergens.yaml`,
  `modules/allergy/README.md` (+ ja), and
  `scripts/audit_realworld_stats_jp.py` (B-4). The 15% overall gate
  models the fraction of patients with a **clinically documented FHIR
  `AllergyIntolerance`** (medication + severe food + environmental) —
  a narrower surface than "any allergic disease". Hay fever (J30) and
  food intolerance (K90.4) emit as `Condition`, not `AllergyIntolerance`.
  Post-Issue-#854 p=1000 audit flagged 13.5% actual vs 30-40% (MHLW
  アレルギー疾患実態調査) as a deviation — that comparison was
  apples-to-oranges: MHLW 30-40% includes J30 + K90.4 which are
  out-of-scope for `AllergyIntolerance`. The correct band for clinically
  documented `AllergyIntolerance` in real hospital EHR is 10-20%, and
  the current 15% sits comfortably in that range. Documentation-only;
  no code / config value change. → **PATCH** under the versioning policy.

### Fixed

- Chronic-condition age gate on implied-chronic assignment
  (`simulator/inpatient.py::_IMPLIED_CHRONIC_BY_DISEASE`). Discovered
  via post-Issue-#854-close p=500 review: 6- and 7-year-old male
  patients were being assigned `J44` (COPD) as a chronic condition
  because the `bacterial_pneumonia` → COPD implied-chronic path had
  only a sex gate (`N40` BPH male-only), no age gate. Now every
  age-restricted ICD code (COPD / CKD / heart failure / dementia /
  Parkinson's / atrial fibrillation / hypertension / Type 2 DM /
  osteoporosis / knee OA / BPH / chronic liver disease) has a
  minimum-age gate mirroring the `demographics.yaml chronic_prevalence`
  lower bounds. Verified against JP p=500 s=42 regen: 61 minors, 0
  age-restricted chronic conditions (previously 2 minors had J44 COPD).
  Structured CIF changes on affected minor records (`chronic_conditions`
  list); narrative CIF referencing those records will regenerate —
  **MINOR** bump under the new versioning policy.
- `Composition.section.code` now carries `.text` alongside the LOINC
  `.coding[].display`. Discovered via post-Issue-#854-close p=500
  review: 11,050 section codes on the JP p=500 s=42 sample had their
  `coding.display` (JP) stripped by the
  `_strip_japanese_display_on_english_only_systems` post-process
  walker but no sibling `.text` on the CodeableConcept, so JP
  consumers were left with a bare LOINC code and no user-facing
  label. Fixed at both emit sites:
  `_build_composition_generic` (general Composition) and
  `_build_radiology_imaging_report_composition` (imaging report
  Findings / Impression sections). Now the dual-slot pattern
  (`coding.display` may be stripped by locale walker; `text` carries
  the locale display) holds throughout. Verified against JP p=200
  s=42 regen: 4,278 stripped-display section codes, 100% have JP
  `.text`. FHIR-emit-only, structured CIF unchanged, narrative CIF
  unaffected → **PATCH** under the new versioning policy.
- Discharge MedicationRequest `identifier:rpNumber` is now `"2"` on
  inpatient encounters (was uniformly `"1"`, colliding with the
  inpatient-orders MR set that also uses `"1"`). Discovered via
  post-Issue-#854-close p=500 review: on JP p=500 s=42, 42 (patient,
  encounter) groups had duplicate `(rpNumber, orderInRp)` pairs because
  the discharge builder restarted its `orderInRp` counter from `1`
  while sharing `rpNumber=1` with the inpatient MRs, so an inpatient
  MR and a discharge MR would both claim `(rp=1, orderInRp=3)`. Model
  the discharge prescription as a distinct Rp group (`rpNumber=2`) on
  inpatient encounters — the JP-CLINS `rpNumber` semantic
  ("処方箋内 RP 番号 / 剤番号") accommodates multiple Rp groups within
  one prescription. Outpatient renewal has no inpatient orders to
  collide with, so `rpNumber=1` remains correct there. Verified against
  JP p=500 s=42 regen: 0 duplicate `(rpNumber, orderInRp)` pairs
  (previously 42 groups). FHIR-emit-only, structured CIF unchanged,
  narrative CIF unaffected → **PATCH** under the new versioning policy.
- mb-org / mb-sus Observation `.category[].text` is now populated
  (previously absent, so the JP `_normalize_jp_observation_category`
  post-process swap left the category with a bare `{system, code}`
  pair and no user-facing label). Discovered via post-Issue-#854-close
  p=500 review: 59/87,627 (0.07%) `JP_SimpleObservationCategory_CS`
  category entries lacked `.text` — all localized to microbiology
  Observations (mb-org / mb-sus) whose emitter set `coding.display` but
  omitted the parent CodeableConcept `.text`. Now `microbiology.py`
  populates `.text` on the lab category with a locale-appropriate
  label ("検査" on JP, "Laboratory" on US) so the post-process
  normalizer carries it forward. Verified against JP p=200 s=42 regen:
  all 46/46 mb-* Observation categories have `.text` (previously all
  46 lacked it). FHIR-emit-only, structured CIF byte-unchanged,
  narrative CIF unaffected → **PATCH** under the new versioning
  policy.

### Changed

- `MedicationAdministration.id` now emits opaque `mar-<12hex>` (16
  chars, fixed) instead of the pre-fix compound
  `mar-{encounter_id or patient_id}-{index:05d}`. Discovered via the
  post-Issue-#854-close p=500 review — MA was overlooked in the
  original sweep. New PUBLIC constants
  `MEDICATION_ADMINISTRATION_ID_PREFIX = "mar-"` and
  `MEDICATION_ADMINISTRATION_KEY_SYSTEM = "urn:clinosim:identifier:medication-administration-key"`;
  the compound structural key round-trips on
  `MedicationAdministration.identifier[]` alongside any JP-specific
  `rpNumber` / `orderInRp` identifiers. MA is a leaf in the FHIR
  reference graph — no other resource type references MA by id — so
  this is a stand-alone-tail migration with no downstream cascade.
  Byte-output changes on MA NDJSON only (~20k records on JP p=500
  s=42 sample, none on other resource types); structured CIF is
  byte-unchanged and narrative CIF is unaffected — PATCH under the
  new versioning policy. (Post-#854 remainder.)
- **Issue #854 CLOSE** — `Patient.id` now emits opaque `pt-<12hex>`
  (15 chars, fixed) instead of the pre-#854 simulation-generation slug
  `POP-{n:06d}`. The `POP-{n}` slug is preserved on
  `Patient.identifier[]` under the new PUBLIC
  `POPULATION_SLUG_KEY_SYSTEM = "urn:clinosim:identifier:population-slug"`
  so consumers who key on the human-readable generation id (iris4h-ai
  clinical cockpit, integration tests) can still recover it. 44
  downstream cross-ref sites across 29 modules (Observation /
  MedicationRequest / MedicationAdministration / Procedure /
  DiagnosticReport / ImagingStudy / DocumentReference / Composition /
  ClinicalImpression / CareTeam / Condition / AllergyIntolerance /
  Encounter / Immunization / FamilyMemberHistory / Coverage / HAI /
  blood_type / smoking_alcohol / care_level / inline_bb) route through
  the shared `patient_ref(cif_patient_id)` helper — never string-format
  the CIF value directly. Design decision rationale: 4-axis eval (data
  quality, clinical consistency, module responsibility decomposition,
  OSS code structure) all favour full opaque; narrative CIF is
  patient-id-agnostic by design (fact_extractor emits `patient.age` /
  `patient.sex` / chronic conditions, never patient_id), so no narrate
  regen is required. External URL contract breakage
  (`/Patient/POP-000002` → `/Patient/pt-<hex>`) is a consumer/deploy
  concern (iris4h-ai UI update) tracked separately. Byte-output changes
  on Patient NDJSON + every downstream slice carrying a
  `.subject.reference` (~all resource types on JP p=10000 s500 sample);
  structured CIF unchanged, narrative CIF unaffected — **PATCH** under
  the new versioning policy. Row 18 CLOSES Issue #854. (Continues
  PR #857 / #863 / #867 / #868 / #869 / #878 / #879 / #880 / #881 /
  #882 / #883 / #884 / #885 / #886 / #887 / #888 / #889 / #890 / #892
  opaque-id pattern.)
- Bucket C patient-scoped stand-alone `Resource.id` now emits opaque
  `{prefix}-<12hex>` (fixed length) for all four resource kinds:
  `Immunization.id` = `imm-<12hex>` (16 chars),
  `FamilyMemberHistory.id` = `fmh-<12hex>` (16 chars),
  `Coverage.id` = `cov-<12hex>` (16 chars),
  `AllergyIntolerance.id` = `allergy-<12hex>` (20 chars). All four are
  stand-alone in the FHIR reference graph (no downstream cross-ref
  cascade), so no callers need updating. Structural keys round-trip on
  each resource's `.identifier[]` under per-kind
  `urn:clinosim:identifier:{kind}-key` systems. `Coverage.identifier[]`
  gains the structural-key entry as a second slot alongside the
  pre-existing JP member-id composite (`保険者番号:記号:番号:枝番`) —
  both consumers keep working. Byte-output changes on Immunization
  (~29k) / FamilyMemberHistory (~19k) / Coverage (~7k) /
  AllergyIntolerance (~1k) records on the JP p=10000 s500 sample.
  Structured CIF is byte-unchanged (opaque-id migration is FHIR-emit
  only) and narrative CIF is unaffected, so under the new versioning
  policy this ships as a PATCH bump. Row 18 (`Patient.id`) deferred
  — the external identity contract with downstream consumers
  (iris4h-ai, HAPI validator, integration tests) requires a maintainer
  design decision. (Issue #854 Bucket C rows 14-17; continues PR #857 /
  #863 / #867 / #868 / #869 / #878 / #879 / #880 / #881 / #882 / #883 /
  #884 / #885 / #886 / #887 / #888 / #889 / #890 opaque-id pattern.)

## [0.4.1] - 2026-08-27

Issue #854 Bucket A + Bucket B closeout — every per-patient-event FHIR
`Resource.id` now emits an opaque `sha256`-derived short id, and every
downstream cross-reference resolves via a shared writer-owned helper. The
pre-#854 compound key is preserved on each resource's `.identifier[]`
under a per-kind `urn:clinosim:identifier:{resource}-key` system for
round-trip. **LEAK ROOT** (`Encounter.id`) migrated — 33 emit sites
across 22 modules re-routed through the shared `encounter_ref` helper.

The change is FHIR-emit-only: structured CIF is byte-unchanged and the
narrative CIF from the previous `narrate` run stays valid. Under the
CIF↔narrative-CIF-consistency versioning policy (documented above) this
ships as PATCH.

Byte-diff across the JP p=10000 s500 sample is comprehensive on the FHIR
side (every resource type that carries a compound-id or an
`encounter.reference`); determinism holds by construction (SHA-256 is
deterministic, same `(seed, config)` → identical opaque ids across runs).

Remaining opaque-id work (`Patient.id` — row 18 of the plan) is deferred
— it requires a maintainer design call on external identity.

Note: this release was initially tagged as v0.5.0 on 2026-08-27 before
the CIF↔narrative-CIF-consistency versioning policy was formally
documented. The v0.5.0 tag has been retracted from remote and the
release renumbered to v0.4.1 to align with the new policy.

### Changed

- **LEAK ROOT** — `Encounter.id` now emits opaque `enc-<12hex>` (16 chars,
  fixed) instead of the pre-#854 shape `ENC-POP-{patient}-{encounter}`
  (~24-30 chars, plus optional `EMER`/`OP`/`-ED` suffixes). Every
  downstream cross-reference site (Observation / MedicationRequest /
  MedicationAdministration / Procedure / DiagnosticReport / ImagingStudy /
  DocumentReference / Composition / ClinicalImpression / CareTeam /
  Condition / AllergyIntolerance / Specimen — 33 emit sites across 22
  modules) now routes through the shared `encounter_ref(cif_encounter_id)`
  / `resolve_encounter_id(cif_encounter_id)` helpers exported by
  `clinosim.modules.output.fhir_r4.encounters.encounter`. New PUBLIC
  constant `ENCOUNTER_KEY_SYSTEM = "urn:clinosim:identifier:encounter-key"`
  carries the pre-#854 CIF `encounter_id` on `Encounter.identifier[]` for
  round-trip. Synth-ED bridge encounters (structural key
  `{IMP_id}-ED`, materialised at `lib/inline_bb.py` when the IMP has
  `admit_source=EMD`) also flip to opaque; `lib/ed_reattribution.py`
  computes both IMP and bridge opaque targets via the resolver so the
  ED→IMP routing walker keeps matching correctly. Byte-output changes on
  Encounter NDJSON + every downstream slice that carries an
  `encounter.reference` (~all resource types on JP p=10000 s500); MINOR
  bump still batched at v0.5.0. (Issue #854 Bucket B — PR-encounter;
  continues PR #357 / #863 / #867 / #868 / #869 / #878 / #879 / #880 /
  #881 / #882 / #883 / #884 / #885 / #886 / #887 / #888 / #889 opaque-id
  pattern.)
- Lab `Observation.id` now emits opaque `lab-<12hex>` (16 chars, fixed)
  instead of the pre-#854 compound `lab-{encounter_id}-{idx:04d}` (~33
  chars). `DiagnosticReport.result[]` references funnel through the same
  `lab_observation_id(enc_id, idx)` resolver the writer uses, so
  reference-integrity is preserved by construction. The pre-#854 compound
  key is round-tripped on `Observation.identifier[]` under the new
  `urn:clinosim:identifier:lab-observation-key` system so consumers can
  recover the source-path metadata without string-parsing the id. Byte-
  output changes on the lab-`Observation` NDJSON slice (~4,267 records
  on the p=200 sample, ~243,543 records on the JP p=10000 s500 sample);
  MINOR bump will be batched with the rest of the Bucket A row 4 sweep
  (`obs-vs` / `obs-standalone` / `obs-microbiology`) at v0.5.0.
  (Issue #854 Bucket A row 4 — PR-obs-lab; continues PR #357 / #863 /
  #867 / #868 / #869 opaque-id pattern.)
- Vital-sign / GCS / NEWS2 `Observation.id` now emits opaque
  `vs-<12hex>` (15 chars), `gcs-<12hex>` (16 chars), `news2-<12hex>`
  (18 chars) instead of the pre-#854 compounds
  `vs-{enc_or_patient}-{index:04d}-{suffix}` (~33-42 chars),
  `gcs-{enc_or_patient}-{i}`, `news2-{enc_or_patient}-{i}`. Three new
  PUBLIC key-system URIs — `urn:clinosim:identifier:vital-sign-observation-key`
  (one system covers all 4 vs-* emit sites: per-parameter vitals,
  BP-panel, AVPU `loc`, supplemental-oxygen `o2`),
  `urn:clinosim:identifier:gcs-score-observation-key`, and
  `urn:clinosim:identifier:news2-score-observation-key` — carry the
  pre-#854 compound structural key on `Observation.identifier[]` for
  round-trip. All three families are stand-alone (no cross-reference
  cascade). Byte-output changes on ~15,314 vs / 3,989 gcs / 3,989 news2
  Observation records on the p=200 sample (~827,244 vs + 211,928 gcs +
  211,928 news2 on the JP p=10000 s500 sample); MINOR bump still batched
  at v0.5.0. (Issue #854 Bucket A row 4 — PR-obs-vs; continues PR #857 /
  #863 / #867 / #868 / #869 / #878 opaque-id pattern.)
- `Composition.id` now emits opaque `comp-<12hex>` (17 chars, fixed)
  across both emit paths (general via `_build_composition_generic` +
  radiology via `_build_imaging_report_composition`). Composition.identifier
  is 0..1 in FHIR R4 and JP-CLINS eDS/eReferral pins its `.system` to the
  JP resource-instance URI, so a structural-key round-trip identifier
  cannot be attached — callers needing the pre-#854 id must derive it
  deterministically via `_resolve_composition_id(structural_key)`; the
  existing single `Composition.identifier.value` slot continues to carry
  the opaque `.id`. Structural keys:
    - general: pre-#854 id body (CIF-doc-id body with `doc-` prefix
      stripped)
    - radiology imgrpt: `{encounter_id}-imgrpt-{seq}`
  Cross-reference migrated: `DocumentReference.relatesTo[].target.reference`
  in the health-checkup DR builder now routes through the shared
  `_resolve_composition_id` helper. Byte-output changes on the
  Composition NDJSON slice (~969 records on p=200 JP, ~51,967 records
  on JP p=10000 s500); MINOR bump still batched at v0.5.0. (Issue #854
  Bucket B — PR-composition; continues PR #857 / #863 / #867 / #868 /
  #869 / #878 / #879 / #880 / #881 / #882 / #883 / #884 / #885 / #886
  opaque-id pattern.)
- `DocumentReference.id` now emits opaque `doc-<12hex>` (16 chars, fixed)
  instead of the pre-#854 compound `doc-{encounter_id}-{task_type}` set
  on the CIF-side `doc.document_id`. New PUBLIC constant
  `DOCUMENT_REFERENCE_KEY_SYSTEM = "urn:clinosim:identifier:document-reference-key"`
  carries the pre-#854 structural key on `DocumentReference.identifier[]`
  alongside the pre-existing `urn:clinosim:documentreference-id`
  identifier. Cross-references migrated: `DR.relatesTo[].target.reference`
  (sibling DR chain for `appends`) routes through the new
  `document_reference_id_for_cif_doc_id` helper; `Composition.section[].entry`
  populated by `_bb_compositions`' `enc_to_free_text` precomputed map,
  now stores the OPAQUE id instead of the CIF-doc-id compound. The CIF-
  side `doc.document_id` field itself is unchanged. Byte-output changes
  on the DocumentReference NDJSON slice + every cross-ref site (~904
  records on p=200 JP, ~57,166 records on JP p=10000 s500); MINOR bump
  still batched at v0.5.0. (Issue #854 Bucket B — PR-document-reference;
  continues PR #857 / #863 / #867 / #868 / #869 / #878 / #879 / #880 /
  #881 / #882 / #883 / #884 / #885 opaque-id pattern.)
- `ImagingStudy.id` now emits opaque `imgst-<12hex>` (18 chars, fixed)
  instead of the pre-#854 compound `imgst-{encounter_id}-{idx}` set on
  the CIF-side `study.study_id`. New PUBLIC constant
  `IMAGING_STUDY_KEY_SYSTEM = "urn:clinosim:identifier:imaging-study-key"`
  carries the pre-#854 structural key on `ImagingStudy.identifier[]`
  alongside the pre-existing `urn:dicom:uid` identifier. Cross-references
  (`DiagnosticReport.imagingStudy[]`, `DR.media[].link`) migrated to
  route through the shared `imaging_study_id_for_cif_study_id` helper —
  every reference site derives the opaque id from the same CIF
  `study.study_id` the writer uses, byte-consistent by construction.
  The CIF `study.study_id` field itself is unchanged (`imgst-{enc}-{idx}`),
  preserving the 1:1 pairing with `report.report_id = imgrpt-{enc}-{idx}`
  that consumers rely on for radiology-report ↔ study joining. Byte-
  output changes on the ImagingStudy NDJSON slice + every cross-ref
  site (~65 records on p=200 JP, ~4,735 records on JP p=10000 s500);
  MINOR bump still batched at v0.5.0. (Issue #854 Bucket B —
  PR-imaging-study; continues PR #857 / #863 / #867 / #868 / #869 /
  #878 / #879 / #880 / #881 / #882 / #883 / #884 opaque-id pattern.)
- `DiagnosticReport.id` now emits opaque across all 3 emit paths — each
  family keeps its historical prefix so consumers filtering by
  `.startswith("dr-mb-")` / `.startswith("imgrpt-")` keep working:
  lab-panel `dr-<12hex>` (15 chars), microbiology `dr-mb-<12hex>` (18
  chars), radiology `imgrpt-<12hex>` (19 chars). Three PUBLIC key-system
  URIs (`urn:clinosim:identifier:lab-panel-diagnostic-report-key` /
  `mb-diagnostic-report-key` / `radiology-diagnostic-report-key`) carry
  the pre-#854 compound structural key on `DiagnosticReport.identifier[]`
  for round-trip. DR is a leaf resource on the p=200 sample (nothing
  references DR.id back) so no cross-ref cascade guard needed — the
  `imaging_report.py` Composition builder still uses the CIF-side
  `report.report_id` (unchanged) for seq extraction. Byte-output changes
  on the DR NDJSON slice (~715 records on p=200 JP, ~42,514 records on
  JP p=10000 s500); MINOR bump still batched at v0.5.0. (Issue #854
  Bucket B — PR-diagnostic-report; continues PR #857 / #863 / #867 /
  #868 / #869 / #878 / #879 / #880 / #881 / #882 / #883 opaque-id
  pattern.)
- `Condition.id` now emits opaque `cond-<12hex>` (17 chars, fixed) instead
  of the pre-#854 compounds `cond-{encounter_id}-primary` (encounter-
  diagnosis path) and `cond-chronic-{patient_id}-{i:02d}` (chronic
  problem-list path). New PUBLIC constant `CONDITION_KEY_SYSTEM =
  "urn:clinosim:identifier:condition-key"` carries the pre-#854
  structural key on `Condition.identifier[]` for round-trip. Resolver
  helpers `encounter_primary_condition_id` / `chronic_condition_id` /
  `_resolve_condition_id` in `conditions/primary_ref.py` — the existing
  `primary_condition_ref()` / `primary_condition_ref_from_codes()` public
  helpers now return the opaque id, so every downstream reader that goes
  through them (Encounter.reasonReference + Encounter.diagnosis[] +
  Procedure.reasonReference + MedicationRequest.reasonReference +
  ClinicalImpression.finding[] + Composition.section[].entry via the
  precomputed enc_to_primary_cond map) inherits opaque cross-refs
  automatically. Four inline compound builders migrated
  (procedures.py fallback, encounter.py chronic-fan-out,
  composition.py unit-test fallback). Byte-output changes on the
  Condition NDJSON slice + every cascade site (~776 records on p=200 JP,
  ~39,179 records on JP p=10000 s500); MINOR bump still batched at
  v0.5.0. Largest single Bucket B PR by touched-file count. (Issue #854
  Bucket B — PR-condition; continues PR #857 / #863 / #867 / #868 /
  #869 / #878 / #879 / #880 / #881 / #882 opaque-id pattern.)
- `Specimen.id` now emits opaque `spec-<12hex>` (17 chars, fixed) instead
  of the pre-#854 compounds `spec-{enc or patient_id}-{i}` (microbiology
  cultures) and `spec-lab-{obs_id_body}` (companion post-process). Both
  producers — `labs/microbiology.py::_bb_microbiology` and
  `post_process/specimen.py::_build_companion_specimen` — funnel through
  a shared `_resolve_specimen_id` resolver. New PUBLIC constant
  `SPECIMEN_KEY_SYSTEM = "urn:clinosim:identifier:specimen-key"` carries
  the pre-#854 structural key on `Specimen.identifier[]` for round-trip
  (existing `urn:clinosim:specimen-id` clinosim-internal identifier
  preserved alongside; existing `urn:clinosim:identifier:hai-event-id`
  HAI identifier on microbiology Specimens preserved). Cross-references
  (`Observation.specimen`, `DiagnosticReport.specimen[]`) receive
  `spec_id` via variable propagation from the emit site, so
  reference-integrity is preserved by construction — no cross-ref site
  needs touching. Byte-output changes on the Specimen NDJSON slice
  (~4,271 records on p=200 JP sample, ~243,803 records on JP p=10000 s500
  per Issue #854); MINOR bump still batched at v0.5.0. This is the first
  per-type PR of Bucket B. (Issue #854 Bucket B — PR-specimen; continues
  PR #857 / #863 / #867 / #868 / #869 / #878 / #879 / #880 / #881
  opaque-id pattern.)
- Microbiology `mb-org-*` (organism isolate) and `mb-sus-*` (per-antibiotic
  susceptibility) `Observation.id` now emit opaque `mb-org-<12hex>` /
  `mb-sus-<12hex>` (19 chars each, fixed) instead of the pre-#854 compounds
  `mb-org-{enc or patient_id}-{i}` / `mb-sus-{enc or patient_id}-{i}-{j}`.
  Two new PUBLIC key-system URIs — `urn:clinosim:identifier:mb-organism-observation-key`
  and `urn:clinosim:identifier:mb-susceptibility-observation-key` — carry
  the pre-#854 compound structural key on `Observation.identifier[]` for
  round-trip. `DiagnosticReport.result[]` cross-references funnel through
  the same resolvers so the reference edge stays byte-consistent by
  construction (same reference-integrity guard as PR #878 lab). The
  existing `HAI_EVENT_ID_SYSTEM` identifier is preserved alongside the
  structural-key identifier (HAI cross-ref audit path still works).
  Closes Bucket A row 4 for all Observation families (4 PRs total —
  lab / vs+gcs+news2 / stand-alones / microbiology). Byte-output changes
  on ~12 records on the p=200 sample (~1k on JP p=10000 s500); MINOR
  bump still batched at v0.5.0. (Issue #854 Bucket A row 4 —
  PR-obs-microbiology; continues PR #857 / #863 / #867 / #868 / #869 /
  #878 / #879 / #880 opaque-id pattern.)
- 13 stand-alone `Observation.id` families now emit opaque `<prefix>-<12hex>`
  instead of the pre-#854 compounds. Nursing: `braden-*` / `morse-*` /
  `barthel-*` / `intake-*` / `urine-*` / `output-*`. Demographics + SDOH:
  `blood-abo-*` / `blood-rh-*` / `smoking-*` / `alcohol-*` /
  `occupation-*`. Encounter + condition: `carelevel-*` / `codestatus-*`.
  Each family owns its own PUBLIC `urn:clinosim:identifier:<kind>-observation-key`
  URI carrying the pre-#854 compound structural key on
  `Observation.identifier[]` for round-trip. All 13 families are
  stand-alone (no cross-reference cascade). Byte-output changes on
  ~5,845 records on the p=200 JP sample (~40k on JP p=10000 s500); MINOR
  bump still batched at v0.5.0. This closes Bucket A row 4 alongside
  PR-obs-lab / PR-obs-vs / PR-obs-microbiology. (Issue #854 Bucket A row
  4 — PR-obs-standalone; continues PR #857 / #863 / #867 / #868 / #869 /
  #878 / #879 opaque-id pattern.)

## [0.4.0] - 2026-08-26

MINOR bump — 4 opaque-id refactors (Device / DUS / Procedure / ServiceRequest + basedOn cascade)
change `Resource.id` byte-output for the same seed, and `Order.clinical_intent_ja` is a new
CIF-side field. Per the determinism guarantee at the top of this file, MINOR is required.

Cumulative volume impact on the JP p=10000 s500 sample:
- 5 opaque-id refactors (this + #863 in v0.3.0): 100 % of `.id` on 5 resource kinds (Device / DUS / Procedure / SR / MR) now `<prefix>-<12hex>`; 0 dangling cross-refs on 336,510+ links
- 4 JA localization fixes (#870 / #871 / #872 + #862): ~290k `.text` fields (mostly SR.reasonCode) shift from English to Japanese where writers were migrated
- 5 CIF-quality fixes (#846 / #848 / #850 / #851 / #852): DR conclusionCode consistency, no double-admission, day-0 first dose, MA.dosage backfill, medication `.text` multi-word JA

### Changed

- **`ServiceRequest.id` is now opaque + cross-references (`DR.basedOn`, `Observation.basedOn`, `ImagingStudy.basedOn`) resolve through the shared helper** (Issue #854 Bucket A, row 1 — 274,806 records, second-largest volume after Observation). Extends the opaque-id pattern (PR #357 → #863 → #867 → PR #868) to ServiceRequest. Pre-#854 shape: `sr-{order_id}` for stand-alone lab / imaging orders (`sr-ORD-ENC-POP-000012-...`, up to 53 chars — Bucket A row 1 max in Issue #854) and `sr-{encounter_id}-{panel_key}-{N}` for panel lab orders (`sr-enc1-CBC-1`). Post-#854 shape: `sr-<12hex>` (15 chars, fixed) for all paths. New module-private helper `_resolve_service_request_id(structural_key)` in `clinosim/modules/output/fhir_r4/labs/service_request.py` — structural key = pre-#854 SR id body without the `sr-` prefix (i.e. `order_id` for stand-alone, `{encounter_id}-{panel_key}-{N}` for panel). New PUBLIC constant `SERVICE_REQUEST_KEY_SYSTEM = "urn:clinosim:identifier:service-request-key"` for the identifier[] round-trip. `order_to_sr_id` now internally computes the structural key via a new module-private `_order_to_sr_structural_key(order, panel_counter)` split-out helper (single source of truth for the compound derivation) then passes it through the resolver — every caller (DR.basedOn via `_sr_ids_for_group`, Observation.basedOn via direct `order_to_sr_id` call, panel bucketing in `_bb_service_requests`) automatically inherits opaque behavior. Two direct-string readers explicitly updated to use the resolver: `imaging_study.py::_build_imaging_study.basedOn` and `diagnostic_report.py:radiology_dr.basedOn`. Both emit sites (`_build_standalone_sr` for lab standalone / `_build_imaging_sr` for imaging / `_build_panel_sr` for panel) call the resolver and populate `identifier[]` with the structural-key round-trip alongside the pre-existing PLAC placer identifier (`_build_sr_skeleton` extended to always append the structural-key entry — `placer_value` doubles as the structural key input). `_build_panel_sr` signature extended with `panel_counter` so `placer_value` can be rebuilt from the anchor Order (was: `placer_value = sr_id[len(SR_ID_PREFIX):]`, which post-#854 would strip to the opaque hex — now the human-readable panel key is preserved for hospital ordering systems). Downstream: `modules/order/audit.py:155` `.startswith(SR_ID_PREFIX)` gate still fires correctly (`sr-<12hex>` still starts with `sr-`); `audit/axes/clinical.py` `.removeprefix("ServiceRequest/")` walkers are id-shape-agnostic — no changes needed. `modules/order/audit.py::_build_order_proof` panel-SR detection updated to consult `ServiceRequest.identifier[]` under `SERVICE_REQUEST_KEY_SYSTEM` (since the panel-name substring no longer lives in the opaque id). Visible effects on the JP p=10000 s500 sample: (a) `ServiceRequest.id` length drops from up to 53 chars to a fixed 15, giving 49 chars of headroom under FHIR R4's 64-char cap. (b) Patient identifier no longer leaks into `ServiceRequest` URLs. (c) All 3 downstream cross-referencing resources — 42,514 `DiagnosticReport.basedOn`, 1,580,109 `Observation.basedOn`, 4,735 `ImagingStudy.basedOn` — automatically match the opaque `.id` by construction (no dangling references possible). Byte output changes across ServiceRequest + DR + Observation + ImagingStudy NDJSON — MINOR-bumpable at next release. Test coverage: existing `tests/unit/output/test_fhir_service_request.py`, `test_fhir_service_request_imaging.py`, `test_fhir_observations_basedon.py`, `test_fhir_radiology_dr.py`, `test_fhir_diagnostic_report_basedon.py`, `test_fhir_imaging_study.py` updated to compare `.id` and cross-refs via `_resolve_service_request_id(<structural_key>)` calls instead of literal `sr-{compound}` shapes (16+ assertion sites across 6 files). `tests/unit/test_diagnostic_report_panels.py::_order` factory hardened to set `order_id` (pre-#854 the factory relied on the tolerant fall-through that emitted meaningless `sr-`; post-#854 `derive_opaque_id` correctly rejects empty structural keys). `tests/unit/test_imaging_inference.py` literal-id assertion swapped for a resolver-driven expected value. 1,022 existing `tests/unit/output/` tests still pass; 4495 whole-tree unit tests still pass. P=200 seed=500 sim + FHIR emit verify: 4,552 SR records, all opaque (non-opaque = 0, missing structural-key ident = 0), 5,744 downstream `basedOn` cross-refs (1,412 DR + 4,267 Observation + 65 ImagingStudy) resolve without a single dangling reference. Third per-type PR of Issue #854 Bucket A per the recipe in `docs/plans/2026-08-25-issue-853-854-non-hai-mr-opaque-id.md` Appendix A row 3. Final remaining Bucket A row: Observation (1.58M records) — land as the immediate follow-on to close the "intermediate deploy carries mismatched-shape basedOn window" the plan warned about.
- **`Procedure.id` is now opaque across every emit path** (Issue #854 Bucket A, row 2). Extends the opaque-id pattern (PR #357 → #863 → #867) to `Procedure`. Three distinct emit sites all resolve through the SAME `_resolve_procedure_id` shared helper: `procedures.py::_build_procedure` (CIF-driven surgery/bedside/rehab, sample pre-#854 id `ENC-POP-000003-635459597438-PROC-POP-000003-002` — note the **patient id embedded twice** per Issue #854), `inline_bb.py::_bb_procedures` (order-derived, sample pre-#854 `proc-order-ORD-ENC-POP-000004-346099516150-ED-T0` up to 58 chars = Bucket A row 2's max), and `oxygen_therapy.py` (O2 procedures, sample pre-#854 `proc-o2-ENC-POP-000170-152552432067` with a 3-way fallback chain on order_id / enc_id / patient_id-seq). Post-#854 all three emit `proc-<12hex>` (17 chars, fixed). Each callers composes its own source-path-specific structural key (preserving the encounter-scoping property in the CIF path — `{enc_id}-{procedure_id}` — and the source-slot property in the order / O2 paths); the resulting compound is preserved on `Procedure.identifier[]` under a new PUBLIC constant `PROCEDURE_KEY_SYSTEM = "urn:clinosim:identifier:procedure-key"` via `wrap_as_identifier`, computed via `structural_key_system()` from the Phase-1a foundation (`clinosim/modules/output/fhir_r4/lib/ids.py`). No new foundation code. `Procedure.reasonReference[]` continues to point at `Condition/*` — those ids stay compound (Bucket B) until a future PR migrates Condition. Visible effects on the JP p=10000 s500 sample: (a) `Procedure.id` length drops from up to 58 chars (Bucket A row 2 ceiling) to a fixed 17, giving 47 chars of headroom under FHIR R4's 64-char cap. (b) Patient identifier no longer leaks into `Procedure` URLs, matching the "Resource.id is opaque" intent PR #357 established for antibiotic MR. (c) The "patient id embedded twice" anti-pattern (Issue #854 explicitly called out) is gone. Byte output changes across the Procedure NDJSON — MINOR-bumpable at next release. Test coverage: new file `tests/unit/output/test_fhir_procedure_opaque_id_854.py` (10 cases pinning the resolver contract, canonical PROCEDURE_KEY_SYSTEM URI, and `_build_procedure` emit path — CIF-driven, opaque .id on JP/US, structural-key round-trip on `identifier[]`, fallback shapes when encounter_id / procedure_id are missing). Existing `test_fhir_oxygen_therapy_procedure.py::test_procedure_emitted_from_vitals_only_when_no_o2_order` updated to assert the opaque .id equals `_resolve_procedure_id("proc-o2-ENC-1")` and the structural key survives on `identifier[]` — pre-#854 it asserted the literal compound shape. 1,032 existing `tests/unit/output/` tests still pass. P=200 seed=500 sim + FHIR emit verify: 39 Procedure records, non-opaque = 0, missing structural-key ident = 0, length distribution = 17 (single length, all opaque). Second per-type PR of Issue #854 Bucket A per the recipe in `docs/plans/2026-08-25-issue-853-854-non-hai-mr-opaque-id.md` Appendix A row 2; follow-on: ServiceRequest → Observation (land close together to minimize DR/Observation `basedOn[]` mismatched-shape deploy window).
- **`Device.id` and `DeviceUseStatement.id` are now opaque** (Issue #854 Bucket A, first per-type PR). Extends PR #863's opaque-id pattern (`derive_opaque_id` + `identifier[]` round-trip via `structural_key_system`) to the Device / DUS pair. Pre-#854 shape: `Device.id = "dev-ENC-POP-{patient}-{encounter}-{kind}-{seq}"` (up to 55 chars, Bucket A row 5 in Issue #854), `DUS.id = "dus-{device_id}"` (up to 59 chars, Bucket A row 3 — MAX id length across all resource types in the JP p=10000 s500 sample). Post-#854 shape: `Device.id = "dev-<12hex>"` (16 chars, fixed), `DUS.id = "dus-<12hex>"` (16 chars, fixed). Both resolvers hash the SAME structural key (CIF `DeviceRecord.device_id`) so a viewer can trivially pair DUS ↔ Device by matching the trailing 12 hex chars — only the 4-char prefix differs. `DUS.device.reference` goes through the same `_resolve_device_id` derivation as `Device.id`, keeping the cross-reference byte-consistent by construction. Two new module-private helpers in `clinosim/modules/output/fhir_r4/procedures/device.py`: `_resolve_device_id(structural_key)` and `_resolve_device_use_statement_id(structural_key)`. Two new canonical Identifier.system URIs (PUBLIC constants — writer/reader shared): `DEVICE_KEY_SYSTEM = "urn:clinosim:identifier:device-key"` and `DEVICE_USE_STATEMENT_KEY_SYSTEM = "urn:clinosim:identifier:device-use-statement-key"`, both computed via `structural_key_system()` from the Phase-1a foundation (`clinosim/modules/output/fhir_r4/lib/ids.py`). Both resources unconditionally emit `identifier[{system, value: cif_device_id}]` for round-trip. Visible effects on JP p=10000 s500 sample: (a) `Device.id` and `DUS.id` length drops from up to 55 / 59 chars to a fixed 16, giving 48 chars of headroom under FHIR R4's 64-char cap. (b) Patient identifier no longer leaks into `Device` / `DeviceUseStatement` URLs — Bucket A ids now match the FHIR R4 "Resource.id is an opaque logical identifier" intent that PR #357 established for antibiotic MR and PR #863 widened to all MR. (c) Cross-reference `DUS.device.reference` is byte-consistent with the parent `Device.id`. Scope: `_bb_device` and `_bb_device_use` in `procedures/device.py` (CIF-driven emit path — 98 Device + 98 DUS records in the sample). The single facility-level fixture Device (`dev-infusion-pump` emitted from `encounters/facility.py:151`, a shared asset per the CY8-20 dangling-reference closure) is intentionally NOT touched — it is master data (Bucket D per Issue #854), not per-patient-event data, and consumers reference it by its stable hand-authored id (`medications/medications.py:1432`). Byte output changes on Device and DeviceUseStatement NDJSON — MINOR-bumpable at next release. Test coverage: new file `tests/unit/output/test_fhir_device_opaque_id_854.py` (14 cases pinning opaque `.id`, deterministic + cross-key-distinct resolvers, canonical Identifier.system URIs, identifier[] round-trip on both Device and DUS, DUS.device.reference byte-consistency with Device.id, US locale + placement_date empty edge cases). 1,036 existing `tests/unit/output/` tests still pass. P=200 seed=500 sim + FHIR emit verify: 3 Device (1 facility, 2 CIF-driven), 2 DUS — all CIF-driven ids opaque, 0 missing structural-key ident, 0 dangling `DUS.device.reference`, s88k-fu #852 English single-word `.text` invariant preserved at 0. This lands the first row of Issue #854 Bucket A per the recipe in `docs/plans/2026-08-25-issue-853-854-non-hai-mr-opaque-id.md` Appendix A; remaining Bucket A rows (Procedure, ServiceRequest, Observation) follow in subsequent per-resource PRs.

### Fixed

- **`ServiceRequest.reasonCode.text` no longer ships as English on JP output** (Issue #871). 274,806 / 274,806 (100 %) of JP `ServiceRequest.reasonCode.text` entries shipped the English `Order.clinical_intent` verbatim on the iris4h-ai 2026-08-26 deploy verify (master `74a72f608e`, JP p=10000 s500) — `"Chronic-medication monitoring (Atorvastatin): Statin hepatotoxicity monitoring …"`, `"Outpatient follow-up: Creatinine"`, `"Admission workup: Na"`, `"Escalation day 3: Vancomycin (no improvement)"`, `"ED workup: CBC"`, etc. The CIF field `Order.clinical_intent` is behavior-load-bearing — `_sr_intent_from_clinical_intent` maps its EN keywords to FHIR `SR.intent` values (`"outpatient follow-up"` → `instance-order`, `"ed workup"` / `"ed imaging"` → `original-order`), `medication_pipeline._determine_route` reads `"bid"` for route inference, `validator.consistency` gates on `"HELD"`, and `medications.py` behavior branches on 3 sites — so localizing the CIF field in place is unsafe. Fix: add parallel display-only slot `Order.clinical_intent_ja: str = ""` at `types/encounter.py:182` (same writer/reader locale-split pattern established by `Encounter.chief_complaint` / `Encounter.chief_complaint_ja` for Issue #360 G1). New shared helper `_pick_reason_text(source, lang)` in `clinosim/modules/output/fhir_r4/labs/service_request.py` prefers the JA slot on JP output when populated, falls back to the EN `clinical_intent` when empty — silent-no-op fallback preserves pre-#871 behavior for writers that have not been migrated. Applied to both SR emit sites (`_build_standalone_sr` + `_build_panel_sr`). Writers migrated to populate both fields (32 sites across 8 modules): `modules/monitoring/enricher.py` (dominant volume via `medication_monitoring.yaml` — 8 `rationale_ja` + 6 `drug_ja` slots added; composes `慢性投薬モニタリング ({drug_ja}): {rationale_ja}` template), `modules/order/engine.py` (9 sites — `_build_lab_order` extended with `clinical_intent_ja=""` param; admission workup / admission imaging / first-line / supportive / day monitoring; imaging orders read new `clinical_indication_ja` from disease-YAML spec with graceful fallback for un-migrated YAMLs), `modules/health_checkup/engine.py` (`"health_checkup"` → `"健康診断"`), `simulator/outpatient.py` (`Outpatient follow-up: {test_name}` → `外来フォローアップ: {test_name}`), `simulator/emergency.py` (3 sites — ED workup / ED imaging / ED treatment), `simulator/daily_loop.py` (8 sites — Day archetype workup / imaging / stop / new medication / device-therapy / new procedure / escalation / diet), `simulator/unknown_condition.py` (5 sites — Unknown {complaint} initial / imaging / med intent / Day 4 fever / Day monitoring), `simulator/medication_pipeline.py` (4 sites — Home medication continue + 3 Chronic monitoring branches read new `intent_ja` from disease-YAML with graceful fallback). Downstream behavior parsers (`_sr_intent_from_clinical_intent`, `medication_pipeline._determine_route`, `validator.consistency`, `medications.py` 3 gates) all continue reading `clinical_intent` (EN) verbatim — the JA slot is display-only and never drives behavior (regression-pinned by `test_sr_intent_mapping_still_reads_en_field`). Parameter values (drug names, lab names, exam names, complaint text, archetype identifiers) inside the JA templates are kept as-is — full parameter localization would require per-YAML `_ja` slot authoring across 20+ disease YAMLs and is deferred to a follow-on PR; template shells are translated so the human-readable half of every `reasonCode.text` is JP-native on JP output. New: `tests/unit/output/test_fhir_sr_reason_code_ja_871.py` (13 tests) — 5 direct-helper tests (`_pick_reason_text`: JA-populated → JA; JA-empty → EN fallback; US locale ignores JA; dict-shape accepted; empty-both), 3 end-to-end tests via `_bb_service_requests` covering JP-with-JA / JP-fallback / US-ignores-JA, 1 regression pin against `_sr_intent_from_clinical_intent` reading EN, 2 monitoring-enricher composition tests (JA composed from YAML `drug_ja` + `rationale_ja` / empty-`rationale_ja` leaves JA slot empty), 1 yaml coverage guard (every drug entry has `drug_ja`; every monitoring entry has `rationale_ja`), 1 no-EN-in-JA-value guard. 4,532 whole-tree unit tests still pass; ruff check + format clean. Post-fix target on the same deploy sample: EN-like `SR.reasonCode.text` drops from 274,806 → 0 for records emitted by migrated writers; residual EN comes from disease-YAML `clinical_indication` / `chronic_monitoring[].intent` fields that have not yet been extended with `_ja` siblings (silent-no-op fallback keeps them working, subsequent PRs can extend the YAMLs incrementally). No behavior parser touched — pre-#871 SR.intent mapping / route derivation / validator behavior byte-preserved. Consistent with `feedback_fhir_emit_bug_no_direct_patch.md` (fix stays at CIF-authoring + FHIR-emit reader layer; no derived state patched).
- **`ImagingStudy.reasonCode.text` no longer ships as English on 30 chief-complaint vignette phrases** (Issue #872). 3,608 `ImagingStudy` records (76.2 % of the 4,735 that carry `reasonCode`) in the JP p=10000 s500 sample (iris4h-ai 2026-08-26 deploy verify) shipped the English `Encounter.chief_complaint` verbatim via the CY7-03 walker at `clinosim/modules/output/fhir_r4/labs/imaging_study.py:80-88` — e.g. `"Sudden onset weakness, speech difficulty, facial droop"`, `"Dyspnea on exertion, orthopnea, lower extremity edema"`, `"Displaced distal radius fracture requiring ORIF"`. The remaining 1,127 records already localized to Japanese because those encounters' disease YAMLs authored `chief_complaint` as a plain-JA string (so CIF `chief_complaint` = JA, not EN). Fix: introduce `_CHIEF_COMPLAINT_JA` (30 entries covering every distinct EN vignette observed on the deploy) and a `_localize_chief_complaint(text, lang)` helper in `labs/imaging_study.py`; the walker invokes it once per encounter before writing to `_enc_reason_by_id`. JP-only lookup — US output preserved unchanged. Unknown values pass through as-is so the 1,127 already-JA records are preserved and a future disease-YAML EN vignette degrades gracefully to the CIF text rather than a placeholder. Longer-term the disease YAMLs should author `chief_complaint: {en, ja}` (dict form) so `_disease_chief_complaint_ja` populates `Encounter.chief_complaint_ja` and the emit path can prefer that; that CIF-authoring work is deferred to a follow-on PR. New: `tests/unit/output/test_fhir_imaging_study_ja_reason_code_872.py` (17 tests) — 7 direct-helper parametrize cases, US-passthrough / unknown-passthrough / already-JA-passthrough / empty-string safety pins, 30-vignette inventory coverage guard (mirrors the 2026-07-22 slug-guard pattern from `test_fhir_composition_section_title_jp.py`), no-EN-in-JA-value guard, and 4 end-to-end regression tests via `_bb_imaging_studies` covering JP-localize / US-preserve / already-JA-passthrough / novel-EN-passthrough. 4,536 whole-tree unit tests still pass. Post-fix target on the same sample: EN-like `ImagingStudy.reasonCode.text` → 0 (assuming the deploy chief-complaint vignette set is unchanged). No CIF-side changes; FHIR-emit-only fix via the inline dict — consistent with `feedback_fhir_emit_bug_no_direct_patch.md`.
- **`Composition.section.title` no longer leaks 16 raw English snake_case section keys on JP output** (Issue #870). 11,536 `Composition.section.title` entries (5.2 % of 221,265) in the JP p=10000 s500 sample shipped raw slugs — `ed_workup` / `disposition` (2,938 each), `treatment_plan` / `test_schedule` / `surgery_schedule` / `special_nutrition_management` / `other_plans` / `estimated_los` (878 each), `discharge_estimate` / `explanation_consent` (878-tier), and the rehab-plan block `session_frequency` / `rehab_team` / `policy` / `goals` / `functional_status` / `basic_movement` (49 each) — instead of the Japanese display used by the other 94.8 % of section titles. `_localize_section_title` at `clinosim/modules/output/fhir_r4/documents/composition.py:218` looks the section up in `_SECTION_TITLE_JA` and falls back to the raw slug when the key is missing — the 16 keys above were not registered so they passed through verbatim. Fix: add the 16 keys to `_SECTION_TITLE_JA` (`ed_workup → 救急外来での評価`, `disposition → 転帰`, `treatment_plan → 治療計画`, `test_schedule → 検査予定`, `surgery_schedule → 手術予定`, `special_nutrition_management → 特別栄養管理`, `other_plans → その他の計画`, `estimated_los → 予定入院期間`, `discharge_estimate → 退院見込み`, `explanation_consent → 説明と同意`, and the 6 rehab keys). US output preserved unchanged (`_localize_section_title` is a no-op for `lang != "ja"`). The intentional silent-no-op fallback stays — a future new template slug still emits with its raw form rather than crashing. New: added 16 parametrize cases + 1 inventory-guard test (`test_all_iris4h_ai_2026_08_26_flagged_slugs_covered`) + 1 end-to-end regression covering ED- and rehab-shaped section dicts to `tests/unit/output/test_fhir_composition_section_title_jp.py`. 4,537 whole-tree unit tests still pass. Post-fix target on the same sample: snake_case leak → 0. No CIF-side changes; fix is entirely at FHIR emit time via the `_SECTION_TITLE_JA` dict extension — consistent with `feedback_fhir_emit_bug_no_direct_patch.md`.
- **`Procedure.code.text` no longer ships as untranslated English on 3 order-derived procedure kinds** (Issue #861). 15 `Procedure` records (0.50% of 3,011) in the JP p=10000 s500 sample carried English CIF-template strings in `code.text` with no `coding[]` fallback, so a JA-locale consumer had no way to render a Japanese label. All three go through the same emit site (`clinosim/modules/output/fhir_r4/lib/inline_bb.py:697`, `_code_text = _localize_drug_name(display, ctx.country)`) but missed `drug_names_ja.yaml` entries. Fix: add 3 cleaned-form entries (post-":" split, matching `_localize_drug_name`'s step-2 strip-prefix lookup): `graduated compression stocking on unaffected leg` → `弾性ストッキング(患側外・段階的圧迫)` (8 records — DVT prophylaxis), `cervical collar until cleared` → `頚椎固定(頚椎カラー・画像判定まで)` (6 records — trauma admission), `emergent dialysis stat` → `緊急透析` (1 record — dialysis order). US output preserved unchanged (helper is a no-op for `is_us(country)`). New: 5 regression tests in `tests/unit/output/test_fhir_procedure_jp_text.py` covering each phrase + US passthrough + yaml integrity. 1009 existing output/ unit tests still pass. P=200 seed=500 sim + FHIR emit verify: English-only `.code.text` Procedure records drop 15 → 0. No CIF-side changes; fix is entirely at FHIR emit time via the yaml dictionary lookup.
- **`ImagingStudy.description` no longer ships as English on 34 stub-only exam kinds** (Issue #862). 1,060 `ImagingStudy` records (**22.4%** of 4,735) in the JP p=10000 s500 sample shipped English CIF stub descriptions (`ECG`, `Echocardiogram`, `ECG_12lead`, `Echocardiography_TTE`, `Carotid_ultrasound`, `Ankle_Xray`, `FAST_Ultrasound`, `CT_Angiography_Chest`, `MRCP`, `Slit_lamp_exam`, etc. — 34 distinct kinds) via the Issue #822 stub-only fallback branch at `clinosim/modules/output/fhir_r4/labs/imaging_study.py:240`. The body_sites-based procedure lookup returns nothing for these disease-YAML-sourced exam names (`- {test: "FAST_Ultrasound"}` in `traffic_accident_severe.yaml` and 33 other kinds), so `_stub_desc` from `study.description` emitted through unchanged; no `procedureCode[]` or `coding[]` fallback exists on `ImagingStudy` to recover a JA form. Fix: add 34 entries in a new `# --- Imaging exam names (Issue #862)` section of `clinosim/locale/shared/drug_names_ja.yaml` covering every English-only description observed on the sample, plus a new module-private `_localize_imaging_exam_name(exam_name: str) -> str` helper in `labs/imaging_study.py` that normalizes underscores to spaces and does a case-insensitive lookup. Called only on JP output (`lang == "ja"`); US output preserved unchanged. Unknown keys pass through as-is so the surface degrades gracefully to the CIF English name rather than a placeholder. Coverage vs. deploy inventory: top-15 exam kinds account for 991 / 1,060 records (93.5%); the remaining 19 tail kinds (`Wrist_CT`, `Hand_CT`, `MRI_Lumbar`, `CT_perfusion`, `Repeat_compression_ultrasound`, etc.) are also fully covered — post-fix count of English-only descriptions drops 1,060 → 0. New: 13 regression tests in `tests/unit/output/test_fhir_imaging_study_ja_description_862.py` covering the direct helper (top-volume + multi-word + unknown-key passthrough + case insensitivity) and the full `_build_imaging_study` emit path (stub-only JP → JA, US → English preserved, unknown-key JP → English preserved, top-15 yaml integrity gate). 1,017 existing `tests/unit/output/` tests still pass. P=200 seed=500 sim + FHIR emit verify: English-only `.description` on ImagingStudy resources drops 0 → 0 (P=200 sample happens not to include any of the affected exam kinds); the invariant is pinned at unit level for full coverage. No CIF-side changes; fix is entirely at FHIR emit time via the yaml dictionary lookup — consistent with `feedback_fhir_emit_bug_no_direct_patch.md`.

### Changed

- **`MedicationRequest.id` is now opaque across every emit path** (Issue #853 + Issue #854 Bucket A entry). Extends PR #357's Phase-1b antibiotic-MR pattern (`mr-{sha256(order_id)[:12]}` + `identifier[]` round-trip via `urn:clinosim:identifier:medication-request-key`) to non-HAI inpatient orders (~108k in the JP p=10000 s500 sample), discharge-Rx (`rxdc-{sha256(structural_key)[:12]}` — was `rxdc-{encounter_id}-{seq:02d}`), and outpatient-Rx (`rxopd-{sha256(structural_key)[:12]}` — was `rxopd-{encounter_id}-{seq:02d}`). `MedicationAdministration.request.reference` (359k in the sample) resolves through the same widened `_resolve_mr_id` derivation so cross-references stay byte-consistent with the parent MR's `.id` by construction. Rename: `_resolve_antibiotic_mr_id` → `_resolve_mr_id` (drop the `startswith(ABX_ORDER_ID_PREFIX)` guard); two new siblings `_resolve_dc_rx_id` / `_resolve_opd_rx_id` share the same `derive_opaque_id` foundation with prefix retained per Issue #445 intent. `_build_medication_request_identifiers` drops the `is_antibiotic_mr: bool` parameter — every MR now unconditionally carries the structural-key identifier. Visible surface effects on the JP p=10000 s500 sample: (a) the 8-char drug-slug truncation (`-Aminophy` / `-Meropene` / `-Ampicill` / etc., 576 records in the ESC-D*-\* / STOP-D*-\* codepath — Issue #853's motivating symptom) no longer appears in `MedicationRequest.id`; the compound Order.order_id is preserved in `identifier[]` for consumers that need to string-parse it. (b) `MedicationRequest.id` length drops from up to 50 chars (compound) to a fixed 15 (`mr-`) / 17 (`rxdc-`) / 18 (`rxopd-`), giving 46–49 chars of headroom under FHIR R4's 64-char cap. (c) Patient identifier no longer leaks into every `MedicationRequest` / `MedicationAdministration` URL — the FHIR R4 "Resource.id is an opaque logical identifier" intent that PR #357 established for antibiotic MR now holds for every MR. Byte output changes across the MR and MA NDJSON — MINOR-bumpable at next release. `sanitize_id_token(drug_name, 8)` at `clinosim/simulator/daily_loop.py:514` (the CIF-side source of the truncation) is intentionally NOT touched — CIF Order.order_id retains the compound shape as the structural-key input to `derive_opaque_id`; consumers that need the drug slug can recover it from `identifier[]`. Downstream: audit gate `_medication_request_structural_key` at `clinosim/audit/axes/clinical.py:838-839` (`if ABX_ORDER_ID_PREFIX not in structural_key: continue`) still correctly filters antibiotic MR — non-antibiotic order_ids do not contain the antibiotic prefix so the caller's continue-branch fires exactly as before, just with a real string instead of `""`. `clinosim/modules/output/fhir_r4/lib/inline_bb.py` follows the rename (`_resolve_antibiotic_mr_id` → `_resolve_mr_id`). Test coverage: new file `tests/unit/output/test_fhir_medication_non_hai_opaque_id.py` (12 cases pinning opaque .id, deterministic + cross-order-distinct resolver, structural-key round-trip on both US and JP, discharge/outpatient prefix distinction, MA cross-ref byte-consistency). Existing `test_fhir_medication_opaque_id.py` retained with 3 pre-#853 "non-antibiotic unchanged" tests deleted and 1 audit-gate test inverted (their new coverage lives in the sibling file, no duplication). Two integration-adjacent tests fixed: `test_fhir_discharge_medication_request::test_us_output_has_no_jp_identifier_slices` asserts absence of JP-Core slices instead of absence of identifier[] entirely, and `::test_inpatient_and_outpatient_get_distinct_id_prefixes` + `::test_seq_drives_both_id_suffix_and_order_in_rp` assert prefix retention + structural-key round-trip instead of literal compound-id shape. 4474 unit tests pass; ruff dead-code (F401/F841) + format clean; P=200 seed=500 sim + FHIR emit verify: 0 non-opaque MR.id (was 2077), 0 missing structural-key ident (was 2077), 0 dangling MA.request.reference, 0 ids > 64 chars, English single-word `.text` invariant from s88k-fu #852 preserved at 0. This lands #853 in full and puts the Bucket A recipe from Issue #854 in place (`docs/plans/2026-08-25-issue-853-854-non-hai-mr-opaque-id.md` Appendix A) for follow-on per-resource-type PRs (ServiceRequest / Observation / DeviceUseStatement / Procedure / Device).

### Fixed

- **`medicationCodeableConcept.text` JA multi-word extension now fires even when `Order.order_code` is pre-set** (Issue #852 follow-up). PR #856 landed the multi-word JA-dict extension INSIDE the `if not code_value and drug_name_clean:` block in `_resolve_medication_concept` and `_build_medication_admin`. When the disease YAML supplied `Order.order_code` up front (e.g. Magnesium Sulfate = MHLW HOT7 `2355002`, and similarly for Normal saline / Regular insulin / Potassium chloride / Lactated Ringer / Hypertonic Saline / Unfractionated Heparin), `code_value` was truthy at the top of the block, the whole block including the JA extension was skipped, and `.text` fell back to the first whitespace token (`"Magnesium"` / `"Regular"` / `"Potassium"` / `"Lactated"` / `"Hypertonic"` / `"Unfractionated"` / `"Normal"`) even though `drug_names_ja.yaml` carried the multi-word entry. JP p=10000 s500 sample: **6,327 records (165 MR + 6,162 MA)** leaked English single-word `.text` while `coding[0].display` on the same resource was already Japanese (e.g. `硫酸マグネシウム水和物`). Missed by the original PR #856 verification because the P=200 s800 sample did not include drugs with disease-YAML-supplied pre-set codes. Fix: dedent the JA multi-word extension out of the `code_value` gate (hoist `normalized` / `tokens` computation so both blocks can share them). Applied symmetrically to both `_resolve_medication_concept` (MR builder) and `_build_medication_admin` (MA builder). Verified on P=200 seed=500 (which does include Magnesium sulfate at POP-000012 ESC-D3): all 11 English single-word truncation patterns now = 0 on both MR and MA. New: 5 regression tests in `tests/unit/output/test_fhir_medication_text_full_name.py` covering Magnesium/Normal saline/Regular insulin/Unfractionated Heparin with pre-set `order_code`, plus the MA builder path with `mar.code_yj` pre-set — all fail on the pre-fix code, all pass on the post-fix code. 998 existing unit tests still pass.
- **In-hospital new-disease events no longer open a second concurrent inpatient encounter** (issue #848). The population life-event stream can fire a new disease event for a patient who is still admitted for an earlier event (POP-000170 in the JP p=10000 s500 sample developed acute coronary syndrome on hospital day 37 of a 46-day pancreatitis admission). Prior behavior: `run_beta` dispatched the new event as a wholly separate `_simulate_patient` call, and two admissions coexisted for the patient in the same physical hospital — 17 cross-department overlaps + 8 same-department overlaps in the sample. `run_beta` now gates every admission with `_find_active_inpatient_record` (point-in-time; main inpatient loop) or `_find_overlapping_inpatient_record` (period-overlap with a 30-day LOS estimate; readmission loop — needed because it runs after the main loop, so `patient_records` already contains later life-event admissions whose start is after the readmission's scheduled admit time but whose period overlaps). When a gate hits, `_merge_disease_into_active_encounter` records the new disease as an in-hospital complication on the existing encounter: appends to `complications_occurred`, promotes `condition_event.condition_type` to `"mixed"`, appends to `condition_event.ground_truth_diseases`, and adds a `working_diagnoses` entry carrying `disease_id` + `onset_day` (days since admission, clamped to `0` when the readmission dispatch merges an earlier-scheduled readmission into a later-admitting life-event encounter) + `onset_datetime` + `source="in_hospital_complication"`. Full order/lab/vital simulation for the complication is deliberately deferred — the per-disease protocol's LOS pacing and discharge date logic cannot be dropped into the middle of another admission's timeline without a substantial refactor of `_simulate_patient`; the diagnostic fact + working-diagnosis entry preserve the clinical signal (this patient developed X on day N) without fabricating a treatment timeline that would not agree with the pre-simulated existing admission's flow. Narrative side: `NarrativeContext.working_diagnoses` is a new field wired through `build_narrative_context` (structural CIF path) and `NarrativePass` (LLM path); the discharge-summary hospital-course sentence 2 in `template_generator.py` now emits `入院第N日目 <disease>` / `<disease> (onset day N)` when an onset day is present (falls back to the plain disease id for legacy `complications_occurred` entries without a matching `working_diagnoses` record); `replacement_strategy.py::_build_extra_context` exposes both `complications_during_stay` (with hospital-day annotations) and a dedicated `in_hospital_new_diagnoses` key to the LLM prompt so generated narrative can say `入院第30日目に急性心筋梗塞を発症` instead of listing the disease as an admission-day finding. New: `tests/unit/test_engine_inpatient_overlap.py` (21 tests) covers point-in-time active detection, period-overlap detection with 30-day window, merge idempotency, condition-type promotion, working-diagnoses entry structure, and negative-onset-day clamp. Measured impact on the JP p=10000 s500 sample after applying the fix to the existing snapshot as a data patch: **25 → 0** inpatient encounter overlaps; 22 later encounter CIF files + narratives deleted; primary encounters carry the merged disease facts. 4404 existing unit tests still pass; s88k / PR #845 / PR #847 invariants (MHLW oral 85.88% / non-oral-MHLW = 0, four narrative leak metrics 0.00%, outpatient dept resolver POP-000911 = general_surgery, DR normal-contradict = 0) preserved on the regenerated FHIR.
- **`MedicationRequest.dosageInstruction[].patientInstruction` is now route-aware** (Issue #848). Prior emit derived the JA phrase from the frequency label alone and every generated template ended in `"内服してください"` ("take orally") — so a saline IV drip (`route.text="静注"`) shipped with `patientInstruction="毎日1回、指示された時間帯に内服してください"` and the two fields inside one resource disagreed on the route. The mismatch touched **3,592 / 10,886 populated JP `patientInstruction` (33.0 %)** in the JP p=10000 s500 sample; saline (`生理食塩液`) was 100 % wrong at 838 records ("take saline orally"). New `_resolve_patient_instruction_ja(route, freq, freq_per_day)` picks the phrasing template from a route-family table `_PI_ROUTE_FAMILIES_JA` (parenteral IV/SC/IM/drip → `医師の指示のもと、看護師が投与します`; inhalation → `指示された方法で吸入してください`; rectal / suppository → `指示された時間に直腸内に挿入してください`; transdermal patch → `指示された部位に貼付してください`; topical / ointment → `指示された部位に塗布してください`; eye drop → `指示された時間に点眼してください`; nasal → `指示された時間に点鼻してください`; sublingual → `指示された時に舌下に投与してください`; enteral / NG / PEG → `看護師が経管より投与します`; oral → freq-composed `毎日N回、指示された時間帯に内服してください`) and folds a freq-per-day / interval prefix into the oral case only. Timing-only labels (`qhs` / `ac` / `pc` / `qam` / `qpm` / `prn` / `頓服` / `頓用`) still emit their route-independent phrase unchanged. Unknown routes yield the empty string so `patientInstruction` is omitted (FHIR cardinality `0..1`) rather than emitted with a value that would contradict the resource's own `route.text` — matching the alternative Issue #848 recommends. Explicit CIF-authored `Order.patient_instruction` (Issue #476 opt-in) still wins over the derived phrase. New: `tests/unit/output/test_fhir_dosage_patient_instruction_route.py` (16 tests) covering the oral freq composer, each non-oral route family, unknown-route omission, authored-instruction precedence, timing-only labels, and the saline-IV regression case; existing 2026-08-10 `test_fhir_p25_reasoncode_and_patientinstruction.py` continues to pass with the expanded `_PI_ROUTE_FAMILIES_JA` markers (`ORAL` / `BY MOUTH` / `INTRAVENOUS` etc. added so pre-localization EN route strings resolve correctly).
- **`medicationCodeableConcept.text` now uses the full multi-word drug name for JA localization** (Issue #852). Prior emit truncated the base name to the first whitespace token before localizing, so multi-word product-family names (`Cefcapene pivoxil`, `Cefditoren pivoxil`, `Magnesium sulfate`, `Normal saline`, `Regular insulin`, `Potassium chloride`, `Lactated Ringer`, `Hypertonic Saline`, `Unfractionated Heparin`, `Calcium/Vitamin D`, `ICS/LABA inhaler`) whose only JA-dict key was the full form never localized — 8,283 (2.3 %) `MedicationAdministration.text` + 1,113 (1.0 %) `MedicationRequest.text` shipped Latin single-word strings (`"Magnesium"` / `"Cefcapene"` / `"Normal"` / `"Regular"` / `"Potassium"` / `"Lactated"` / `"Hypertonic"` / `"Unfractionated"` / `"ICS/LABA"` / `"Calcium/Vitamin"` / `"Cefditoren"`) while `coding[0].display` on the same resource was already Japanese. Fix: after the code_mapping multi-token prefix loop (which is optimized for the JP MHLW YJ table and misses product-family qualifiers), extend `base_name` to the longest multi-word prefix that has a matching entry in `drug_names_ja.yaml`, but only when the prefix begins with the already-chosen first token — the constraint preserves the Issue #775 invariant that `.text` must not carry dose text, since dose / route / freq tails cannot slip in as an unrelated prefix. Applied symmetrically to `MedicationRequest` (`_resolve_medication_concept`) and `MedicationAdministration` (`_build_medication_admin`). Also added missing `ICS/LABA inhaler` → `吸入ステロイド／β2刺激薬配合吸入剤` and `ICS/LABA` → `吸入ステロイド／β2刺激薬配合` entries to `clinosim/locale/shared/drug_names_ja.yaml`. New: `tests/unit/output/test_fhir_medication_text_full_name.py` (10 tests) verifies all 11 flagged drugs localize to JA, the `ICS/LABA` short-form resolves, US output passes through unchanged, and the yaml has the required entries. Existing 2026-08-10 `test_fhir_medication_jp_hot_uri.py` (Issue #775 dose-exclusion invariant) continues to pass — the JA-dict extension respects the same first-token boundary that keeps dose out of `.text`.
- **`MedicationAdministration.dosage` (route + text) now backfills from the parent Order** (Issue #851). Prior emit dropped the entire `dosage` element on **23,543 / 359,023 (6.56 %)** of JP p=10000 s500 sample MAs — continue-home-med / sliding-scale / PRN orders had no numeric dose at either MA or Order level, so `_parse_dose_for_mar` yielded no structured `dose_quantity`, and the historic mad-1 emit gate (require `dose` OR `rateQuantity` before emitting the dosage element) discarded the entire block — losing route and free-text description as well. Fix (a): `_build_medication_admin` accepts a new `parent_order: dict | None` parameter; when `mar.dose` is empty or a drug-name fallback (`"Fluticasone/Salmeterol"` in the `dose` slot for the same drug), the builder backfills text + route from the parent Order's structured `dose_quantity` / `dose_unit` / `frequency` / `route` fields. Fix (b): the mad-1 emit gate is relaxed so `dosage` emits whenever it carries at least a route or a meaningful (non-drug-name) text — the eMAR-rendering need outweighs the FHIR R4 mad-1 preference, which is SHOULD not SHALL. Text that merely repeats the drug name is treated as empty so `.dosage.text` never shadows `medicationCodeableConcept.text`. Caller (`inline_bb.py::_bb_medication_administrations`) builds a one-shot `order_id → Order` lookup and passes the matching parent to the builder. New: `tests/unit/output/test_fhir_medication_admin_dosage_backfill.py` (8 tests) covers the Fluticasone/Salmeterol home-med case, composed-text carries freq/route, structured-dose backfill from parent, drug-name-fallback empty treatment, dosage emitted for sliding-scale (route only, no dose), still-omitted when nothing meaningful is available, structured-path unchanged when MA.dose is parseable (`"500mL"`), and no-parent-Order defensive path. 4,414 existing unit tests still pass.
- **Late-admission placed medications now get a day-0 first dose** (Issue #850). `_generate_mar` computed day-0 slots off `admission_time`'s calendar day at the fixed `admin_hours` for the drug (`[8]` for daily; `[0, 8, 16]` for IV default; `[0, 6, 12, 18]` for Q6H; etc.) and rejected every slot that fell before `admission_time`. For a patient admitted at 09:02 to an Enoxaparin `daily` order (only slot `[8]`) or admitted at 16:43 to an IV order (`[0, 8, 16]`), every day-0 slot was rejected. When the encounter's LOS was short enough that day 1's first slot never fired, the order ended up with ZERO MedicationAdministration records — 3 orphan inpatient MedicationRequests (`status="completed"`, 0 linked MA) in the JP p=10000 s500 sample. Fix: on day 0, when every scheduled slot is before `admission_time` and no STAT ad-hoc first dose already applies, insert an ad-hoc first-dose slot at `admission_time + jitter` (same 30–60 min shape as the existing STAT first-dose path, reusing `MAR_STAT_FIRST_DOSE_DELAY_MIN` / `_MAX_EXCLUSIVE`). Guarded on `stat_first_dose_time is None` so STAT orders keep their bundle-mandated first-dose timing unchanged, and gated on `day == 0` so subsequent days use their normal fixed slots. New: `tests/unit/simulator/test_mar_late_admission_first_dose.py` (5 tests) — Enoxaparin daily late admission, IV saline late admission, admit-before-first-slot uses scheduled slot not ad-hoc, STAT unchanged, day 1+ unchanged.
- **DiagnosticReport.conclusionCode now derives from result flags / impression negation** (issue #846). The lab-panel DR emit path read the overall abnormality signal from ``getattr(group, "any_abnormal", False)`` — a field that was never set on the ``_GroupedPanel`` NamedTuple, so every lab DR emitted ``conclusionCode = 17621005`` (Normal) even when its own ``.conclusion`` listed ``参照範囲外: XXX`` and per-value ``[H]`` / ``[L]`` flags. 44.82 % of the 42,903 DRs in the JP p=10000 s500 sample carried this internal contradiction (19,229 Normal-verdict reports with abnormal markers in their own text). Additionally, the imaging-DR fallback path used a naive substring search that flipped ``impression_text`` to Abnormal whenever the text contained any of ``異常`` / ``認め`` / ``consolidation`` / ``fracture`` / ``骨折`` — regardless of negation. Radiology impressions such as ``急性期異常所見を認めず`` ("no acute abnormality found") were classified Abnormal because the search matched ``異常`` and ``認め`` without noticing the ``認めず`` negation (2,857 imaging DRs affected). Fix: ``_build_lab_panel_conclusion`` now returns ``(text, has_abnormal)`` so a single walk over the panel's Observations drives both the free-text summary and the SNOMED verdict — the code and the text cannot disagree within one resource by construction; and ``_derive_imaging_conclusion_code`` checks negation phrases (``認めず`` / ``認めない`` / ``所見なし`` / ``異常なし`` / ``正常`` / ``no acute`` / ``no evidence of`` / ``negative for`` / ``unremarkable`` / ``within normal limits`` / ``normal study``) BEFORE the abnormal-keyword scan, so ``no acute consolidation`` is Normal. When ``orders`` is unavailable to the lab path, ``conclusionCode`` is omitted rather than emitted with a value we cannot back with the resource's own data (FHIR cardinality is ``0..*``). New: ``tests/unit/output/test_fhir_dr_conclusion_code.py`` (17 tests) covers all-normal / single-flag / critical-flag lab cases with both dataclass and dict fixtures, the code↔text single-walk invariant, JA and EN imaging negation phrases, JA and EN abnormal-keyword recognition, and empty-impression Normal defaults. Measured impact on the JP p=10000 s500 sample: Normal-with-abnormal-text drops **19,229 → 0**; residual 495 Abnormal-without-lab-marker reports are the correctly-Abnormal 134 microbiology growth-positives (culture wells emit no ``[H]`` / ``[L]``) plus 361 imaging reports with genuine positive findings (fractures, edema, effusions, masses).
- **Outpatient follow-up department is now resolved per visit** (this PR).
  `outpatient.py::_simulate_outpatient_visit` used to hard-code
  `department_id="internal_medicine"` and `assign_staff("rounds",
  "internal_medicine", ...)` for every outpatient follow-up encounter it
  produced, sending 100 % of them into 内科 regardless of the
  underlying inpatient service (for post-discharge visits) or the
  chronic condition being followed. A new resolver
  `simulator/outpatient_dept.py::resolve_outpatient_department(visit_type,
  code, prior_department_id, hospital_ops)` composes two layers: a
  disease/screening → clinical specialty map (chronic IHD/AFib/HF →
  cardiology; chronic gastro codes → gastroenterology; M81 osteoporosis
  → orthopedics; colonoscopy_screening → gastroenterology; well-child /
  mammography / annual health check / immunization → primary_care;
  everything else, incl. HTN/DM/COPD/CKD, → internal_medicine per
  Japanese primary-care realism) and the existing
  `hospital_ops.resolve_department` (which consults
  `hospital_operations.yaml::department_rollup` — extended here with
  `pediatrics: primary_care`, `obgyn: primary_care`, `dermatology:
  primary_care` so OPD-only specialties that this small community
  hospital does not staff land in 総合診療外来 rather than falling
  through to 内科). Post-discharge follow-ups short-circuit both stages
  and inherit the prior inpatient encounter's `department_id`
  (continuity of care — a trauma / surgical / cardiology / GI patient
  is followed up by the same service, not general internal medicine).
  Callers in `engine.py` (post-discharge / chronic-visit / pediatric-
  visit / health-screening dispatches) now compute the department via
  the resolver and pass it explicitly. Measured on the JP p=10000 s500
  sample: **265 / 775 (34.2%) post-discharge follow-ups** were going to
  internal_medicine when the inpatient stay had been in
  cardiology/orthopedics/gastroenterology/general_surgery, and
  **15,316 chronic + screening encounters** were mis-routed
  (cardiac chronic to internal_medicine, colonoscopy to internal_medicine,
  screening / well-child / immunization to internal_medicine instead of
  primary_care). New: `tests/unit/test_outpatient_dept_resolver.py`
  (22 tests) covers post-discharge inheritance, chronic specialty
  routing, screening dispatch, small-clinic rollup fallback, and
  null-config safety. NB: because `assign_staff("rounds", dept, ...)`
  now picks from a different roster pool for the newly-routed visits,
  the RNG stream inside each affected outpatient encounter shifts
  (per-encounter phase RNG — no cross-encounter contamination), so
  regenerated snapshots will differ byte-for-byte from prior 0.3.0
  output for outpatient follow-up records; inpatient / ED / narrative
  paths are unchanged.

## [0.3.0] - 2026-08-22

### Added (2026-08-10)

- **MHLW `MedicationUsage_ePrescription` heuristic** at FHIR emit time (PRs #836/#837/#838/#840/#841). `_populate_jp_medication_dosage_ecs_fields` now calls `_resolve_mhlw_usage_code(drug_text, freq, period, period_unit, route_text)` which dispatches through a 5-path resolver: **(1)** route filter — non-oral routes (`_NON_ORAL_ROUTE_MARKERS` = 静注/皮下注/筋注/吸入/舌下/貼付/塗布/点眼/直腸/経腸/etc.) return None so the walker falls to the JP-CLINS dummy uncoded code (spec-legit; MHLW oral CS has no injection/inhalation/etc. code family); **(2)** PRN condition codes via `_DRUG_PRN_MHLW_CODE` (アセトアミノフェン→発熱時、サルブタモール→喘息発作時); **(3)** fixed-interval Q3H via `_HOURLY_CADENCE_MHLW_CODE` (`1028…`); **(4)** daily-cadence meal-context via `_FREQ_CONTEXT_TO_MHLW_CODE` (9 canonical codes) driven by the drug-class → meal-context tables `_DRUG_{QD,BID,TID}_MEAL_CONTEXT` (~50 drugs across statins/PPIs/bisphosphonates/diuretics/antihypertensives/anticoagulants/antibiotics/etc.); **(5)** drug-implied freq when `timing.repeat` is missing entirely via `_DRUG_IMPLIED_FREQ_{QD,BID,TID}` sets. Semantic invariant: MHLW oral code is emitted **only** when `route.text == "経口"`. JP p=10000 s500 sample coverage: **99,252 / 115,599 dosages (85.86%) with a real MHLW code, all clinically correct**; residual 14.14% dummy is MHLW-CS-unmappable routes.
- **`comp-{encounter_id}-imgrpt-{n}` id pattern for imgrpt Composition** (PR #835, Issue #818 fu). Prior `comp-imgrpt-…` prefix sorted after every `comp-ENC-…` id so consumer alphabetic-`id` pagination (e.g. `_count=500`) missed all 4,823 imgrpt records. New pattern interleaves them among the same-encounter documents — a first-500 sample now includes ~37 imgrpt.
- **Non-stub ImagingStudy description + canonical dedup** (PR #834, Issue #822 fu). Non-stub ImagingStudy path now sets `description = order.display_name`; the emit fallback that used to leave `description=""` is closed. Dedup extracted to top of the per-order loop, applied to both stub and non-stub via `_canonicalize_display(name)` (lowercase + `_`/`-`→space + drops `and`/`of`/`with`/`for`) so cosmetic variants like `Chest_Xray_PA_Lateral` and `Chest X-ray PA and Lateral` no longer double-emit.
- **`_resolve_staff_name(staff_id, roster_map, is_ja)` template helper** (PR #831, Issue #819 fu). New `NarrativeContext.roster_map` field, populated by `NarrativePass._load_roster()` from `hospital.json`, threaded through `context.py::build_narrative_context`. 4 template call-sites (nursing shift note / progress-note nurse line / ACP other-staff / NCP ward+physician) now emit resolved names (`加瀬 幸男 医師`) before the LLM sees them — no more raw `DR-CA-002` id leak into narrative text. The FHIR-emit-time `_localize_practitioner_ids_in_text` walker (PR #828) is retained as defence-in-depth.
- **Documentation** (PRs #839, #842): narrative module README (EN + JA) documents the roster/template staff-name resolution + JA token localization + relationship to the composition.py walker; fhir_r4/post_process README (EN + JA) documents the full MHLW usage-code heuristic dispatch chain including the route filter and updated coverage numbers.

### Fixed (2026-08-10)

- **JA localization of `severity` / `oxygen_device` / `fall_risk_level` enum tokens** in narrative templates (PRs #832, #833). Three admission_hp HPI fallback branches used to embed raw `moderate` / `mild` / `severe` in JA text; `_build_nursing_shift_status` used to embed `酸素投与: nasal_cannula` and `転倒リスク high、` verbatim. All now route through the existing `_localize_severity_ja` / `_localize_oxygen_device_ja` / inline fall-level maps.

### Changed (2026-08-10)

- **iris4h-ai deploy** (`~/workspace/iris4h-ai/fhir_r4/`) regenerated from patched CIF via `clinosim export-fhir`. Post-regen quality on the JP p=10000 s500 cohort: staff_id / severity / o2_device / fall_lvl narrative leaks all 0.00 % on DocumentReference + Composition; imgrpt Composition present in first-500 alphabetically sorted; ImagingStudy empty description = 0, 3-tuple dup = 0; MedRequest MHLW oral code = 85.86 % (all 経口 route, 100 % clinically correct).

### Refactored (2026-08-07)

- **Test import migration to canonical modules + re-export facade removal** (PR #540, PR #541):
  All test suites migrated to import directly from extracted `_fhir_*` sibling modules instead of the backward-compat re-export facade in `fhir_r4_adapter.py`. This allows deletion of the re-export block and further shrinkage of `fhir_r4_adapter.py`.
  - **PR #540**: 3 test files migrate `_build_discharge_rx` imports from `clinosim.simulator.inpatient._build_discharge_rx` (back-compat alias, deprecated in PR #532) to canonical `clinosim.simulator.discharge_rx.build_discharge_rx`. Back-compat alias removed from both `inpatient.py` and `discharge_rx.py`.
  - **PR #541**: 32 test files migrate 104 symbol references from `clinosim.modules.output.fhir_r4_adapter` facade to canonical modules (`_fhir_common`, `_fhir_inline_bb`, `_fhir_post_process`, etc.). The re-export block (109 symbols with `# noqa: F401`) is removed, and `fhir_r4_adapter.py` shrinks 689 → 543 lines (-146 lines). Module boundary now explicit: adapter holds only orchestration (`convert_cif_to_fhir` + `_build_bundle` + registry), leaf symbols live in canonical modules.
  - Verification: both PRs byte-diff neutral (2026-08-07 protocol: unit + E2E + byte-diff), all CI checks green.

### Added (2026-08-07)

- **New `AGENTS.md`** at repo root (agentmd.dev convention). AI coding
  agents (Claude Code, Codex, Cursor, Gemini CLI, Copilot, …) all
  discover repo-level instructions from a single, tool-agnostic
  filename. `CLAUDE.md` remains as a thin pointer for backward
  compatibility with older sessions. PR #527.
- **Coverage reporting in CI** (unit tests, PR #533): `pytest --cov=clinosim`
  now runs on every PR with `--cov-report=xml`, XML uploaded as a
  workflow artifact (30-day retention), soft floor `--cov-fail-under=80`
  (regression visible in log, doesn't block merge). Codecov integration
  scaffolded (commented) — enable via `CODECOV_TOKEN` secret. Baseline
  coverage: **84%** across `clinosim/`.
- **`docs/development/publishing-to-pypi.md`** — step-by-step runbook
  for both PyPI publishing paths (Trusted Publisher / API token). The
  `release.yml` workflow already builds sdist + wheel + dataset presets
  on tag push; PyPI upload is commented out until a maintainer
  completes one of the paths in the runbook. PR #533.
- **Nightly cron workflow** (`.github/workflows/nightly.yml`, PR #530):
  runs the reproducibility gate (`scripts/reproduce.sh`, byte-diffs the
  output for a fixed seed) and Python 3.11 unit tests once a day. Moves
  these rate-of-change gates off the PR path.
- **Escalation `type: "procedure"` signal** (Issue #460, PR #521): disease
  YAML `drugs.escalation[*]` now accepts an explicit `type` field
  (`"procedure"` or `"medication"`). A new 3-stage classifier
  (`classify_escalation_treatment`) routes each escalation on explicit
  type first, keyword fallback second, default MEDICATION third. Six
  latent misclassify entries (Hemodialysis / Vertebroplasty / Kyphoplasty
  / Catheter-directed thrombolysis) now emit as FHIR `Procedure` instead
  of `MedicationRequest`. Import-time validator raises on legacy
  `code_*: "procedure"|"N/A"` markers and on `type: "procedure"` +
  `route:` co-occurrence.
- **Chronic-medication + discharge-prescription sub-RNG isolation**
  (Issue #439, PR #522): new `chronic_medication_seed(patient_id)` and
  `discharge_prescription_seed(patient_id, encounter_id)` helpers in
  `clinosim/simulator/seeding.py` (AD-16 pattern, sibling of
  `panel_specimen_seed` / `individual_lab_seed`). YAML edits to
  `chronic_medications.yaml` or `drugs.discharge_oral` no longer shift
  unrelated patients' cohorts.
- **`baseline_chronic_medications` immutable field** on `PatientProfile`
  (Issue #433, PR #523): activation-time snapshot of the chronic
  regimen. The discharge chronic loop iterates `baseline ∪
  current_medications`, so a drug held during an AKI admission is
  re-emitted at the next admission when renal function recovers — the
  "chronic drug permanently lost after renal-hold" defect is fixed.
- **`drug_name_ja` threading** through `discharge_prescription.items[]`
  (Issue #440, commit c7f0c31071): 3 writer sites (inpatient / outpatient
  / chronic transcribe) now emit `drug_name_ja` so `_deactivate_to_layer1`
  preserves the JP display on round-trip.
- **Module README coverage gate** (PR #531): 31/31 real modules now ship
  a `README.md`, and a durable unit test
  (`tests/unit/test_module_readme_coverage.py`) will fail any future
  module added under `clinosim/modules/` without one.

### Changed (2026-08-07)

- **CI PR-gate simplification** (PR #530): PR-level check count reduced
  from 13 to 9. Drops the empty `integration_serial` job, drops Python
  3.11 from the unit matrix (moved to nightly), combines `lint` +
  `typecheck` into a single `quality` job, moves `reproducibility` to
  nightly, and adds a `paths` filter to the JP-CLINS gate so docs-only
  PRs skip the JP cohort run.
- **`_build_discharge_rx` extracted** into
  `clinosim/simulator/discharge_rx.py` (PR #532). `inpatient.py`
  shrinks 2560 → 2338 lines. Backward-compat alias
  `_build_discharge_rx = build_discharge_rx` remains for existing test
  imports.
- **`cli.py` split by subcommand family** (PR #534): 1845 → 780 lines.
  Each `_run_*` handler moves to a dedicated sibling module
  (`cli_test_encounter` / `cli_test_disease` / `cli_regenerate` /
  `cli_narrate` / `cli_enumerate` / `cli_export_fhir`), shared print /
  export / debug helpers to `cli_common.py`. Back-compat re-exports
  keep existing test imports working.
- **`fhir_r4_adapter.py` inline `_bb_*` builders extracted** into
  `clinosim/modules/output/_fhir_inline_bb.py` (PR #535): 2382 → 1808
  lines. 11 bundle builders + `_build_order_in_rp_map` moved. The
  `_BUNDLE_BUILDERS` registry stays with `_build_bundle` in the
  adapter.

### Fixed (2026-08-07 — subsumed under Added / Changed above)

Detailed defect-fix notes for the three Issue tickets (#460 / #439 / #433)
are recorded in the corresponding PR bodies (#521 / #522 / #523). All
three preserve deterministic output for pre-existing cohorts — byte-diff
verified on US + JP p=3000 seed=42 (Observation.ndjson identical, no
regression).

### Repo hygiene (2026-08-07)

- `.tar.gz` maintainer artifacts (3 files) untracked, `.gitignore`
  unified (PR #524).
- 13 `docs/session-*.md` snapshots archived under
  `docs/history/session-prompts/` (PR #525); 30 `scratchpad/` audit
  artifacts under `docs/history/scratchpad-archive/` (PR #526); the
  root `scratchpad/` directory is now gitignored.
- Historical `spec.md` (2026-04) + `DES_MIGRATION.md` moved under
  `docs/history/` with an index README (PR #528).
- `test_data/` (5392 files / 200 MB of accumulated LLM narrative eval
  outputs) untracked; `.gitignore` prevents re-add (PR #529).

### Added

- **Synthea comparison adapter** (P1-10):
  [`clinosim eval`](docs/eval.md) can now score a
  [Synthea](https://synthetichealth.github.io/synthea/) `fhir/`
  output directory directly. Point `-d` at the Synthea directory;
  the new `clinosim/eval/synthea_adapter.py` auto-detects the
  per-patient Bundle layout and fans it into per-`ResourceType`
  NDJSON under `<cohort>/../synthea-normalized/` (or the
  `--synthea-normalize` override). Deterministic conversion so scores
  are reproducible. Synthea is an **optional** dependency — nothing
  in clinosim imports it at runtime. Full comparison walk-through at
  `docs/synthea-comparison.md`; 7 unit tests cover the adapter.
- **Clinical contradiction checks** (P1-9): two new checks on the
  `clinical` axis of `clinosim eval` — `condition_lab_coherence`
  (aggregate over 8 canonical pairings: sepsis-lactate, DKA-HCO₃,
  MI-troponin, CKD-creatinine, T2DM-HbA1c, pneumonia-WBC, anemia-Hgb,
  CHF-BNP) and `medication_lab_coherence_warfarin` (PT-INR therapeutic
  band on warfarin patients). Each pairing draws laboratory
  observations within ±7 days of the Condition onset and scores the
  overall violation rate against thresholds PASS ≤ 5% / WARN ≤ 25% /
  FAIL > 25% with per-pairing detail on the report. Full rule catalog
  with clinical rationale + literature source lives at
  `docs/eval-rules.md`; `docs/eval.md` clinical-axis table updated;
  new page wired into the docs site nav under Reference. 5 new unit
  tests. Clinical axis check count 5 → 7.
- **FHIR server ingestion guide** (P1-12):
  [`docs/fhir-server-ingestion.md`](docs/fhir-server-ingestion.md)
  walks through loading a generated cohort into a FHIR R4 server via
  the Bulk Data Access `$import` operation, using HAPI FHIR (Docker)
  as the concrete OSS example and listing InterSystems IRIS for Health,
  Microsoft FHIR Server, and Google Cloud Healthcare API as
  vendor-neutral alternatives. Covers per-file POST for small cohorts,
  `$import` for larger ones, dependency-ordered loading to avoid
  reference-integrity errors, JP Core profile validation notes, and a
  round-trip determinism check. Wired into the docs site nav under
  Guides. Vendor-neutral by design: no code path depends on any
  specific FHIR server product.
- **MkDocs documentation site** (P1-11): `mkdocs.yml` at repo root
  configures a Material-themed site at
  [tomookuyama.github.io/clinosim](https://tomookuyama.github.io/clinosim/)
  organized into Home / Getting started / Concepts / Reference / Guides
  / Development / Governance tabs. Existing `docs/` markdown and
  transcluded root files (`README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`,
  `MODULES.md`, `DESIGN.md`, ...) are referenced via
  `mkdocs-include-markdown-plugin` so there is no duplication or drift.
  Internal-only subtrees (`audit-cycles/`, `reviews/`, `design-notes/`,
  `superpowers/`) are excluded from the published site; contributors
  read them directly on GitHub. New `docs` optional dependency group in
  `pyproject.toml` (`pip install -e ".[docs]"`) installs the build
  toolchain. New `.github/workflows/docs.yml` builds on every PR and
  deploys to `gh-pages` on master push. README documentation badge +
  link added. GitHub Pages must be enabled manually once at
  Settings → Pages → "Deploy from a branch: gh-pages / (root)".
- **`clinosim eval` public evaluation framework** (P1-8): new package
  `clinosim/eval/` scoring any generated cohort on three axes
  (**structural** / **clinical** / **locale**). 15 checks total
  (5 per axis, severity-weighted). Auto-detects US vs JP from cohort
  content when the layout is flat. Emits JSON (machine-readable) +
  Markdown (human) via `--json` / `--md`; `--strict` exits 1 on any
  FAIL. Distinct from `clinosim audit run` (internal per-Module PR
  gate) — `eval` targets external researchers grading synthetic
  cohorts before use. 16 unit tests + 2 end-to-end tests
  (us-100 + jp-100 presets). Full reference at `docs/eval.md`. First
  real bug the tool caught (US Composition CJK leak from
  hpi_template.onset_pattern) filed as `good first issue` #149.
- **Dataset presets** (P1-6): `datasets/` directory with four named
  presets — `us-100`, `us-1000`, `jp-100`, `jp-1000` — each carrying a
  `spec.yaml` (params) and a dataset card in HuggingFace format. New
  CLI `clinosim dataset list` / `clinosim dataset build <name> -o <dir>`
  subcommand under `clinosim/dataset/` reads the spec and delegates to
  `clinosim generate` so no logic is duplicated. Zenodo integration
  (`.zenodo.json` at repo root) mints a DOI on every tagged release.
  Release workflow extended to build all four presets and attach them
  to the GitHub Release as `clinosim-dataset-<name>-vX.Y.Z.tar.gz`
  starting v0.3.0 onward. 13 unit tests
  (`tests/unit/test_dataset_cli.py`) cover preset discovery, spec
  validation, and CLI wiring; end-to-end smoke tested via
  `clinosim dataset build jp-100`.
- **End-to-end reproducibility gate** (P1-7): `scripts/reproduce.sh`
  runs `clinosim generate` twice per locale (US + JP by default) at
  the same seed and byte-diffs every NDJSON + CIF JSON. Excludes
  wall-clock metadata (`manifest.json` files + `cif/metadata.json`).
  `tests/integration/test_full_reproducibility.py` invokes the script
  as an integration test. New CI `reproducibility` job runs it as a
  hard gate on every push and PR — the SemVer determinism promise now
  has a machine-enforced guarantee. README `Testing → Reproducibility`
  subsection documents the script + environment variable overrides.

### Changed

- **Antibiotic regimen intent metadata moved to FHIR `meta.tag[]`** (Issue #349 Phase 2):
  regimen intent (`empirical` vs `narrowed`) was previously encoded in
  `MedicationRequest.id` suffix (e.g. `...cft-n` for narrowed). This violates
  FHIR R4's specification that `Resource.id` is an opaque identifier, and
  creates a 64-character bottleneck whenever id components grow. Refactored to
  emit intent in proper FHIR fields: `meta.tag[]` with
  `system="urn:clinosim:regimen-intent"` and `code="empirical"|"narrowed"`.
  CIF output (Order.medication_intent) is unchanged; FHIR only. `ABX_NARROW_SUFFIX`
  constant retired; audit gates updated to read `meta.tag[]` instead of id
  patterns. **This is the first phase of a three-phase architectural refactor to
  eliminate compound-key id encoding across all resource types.**

### Fixed

- **Immunization `lot_number` was non-deterministic across runs.**
  `clinosim/modules/immunization/engine.py` used Python's builtin
  `hash()` on strings to synthesize lot numbers; that hash is salted
  per-interpreter (`PYTHONHASHSEED`), so two runs at the same seed
  produced different values like `L591-201506-172` vs `L253-201506-427`.
  Replaced with a `hashlib.sha256`-based helper (`_det_hash`). Uncovered
  by the P1-7 `scripts/reproduce.sh` gate; the byte-diff cascaded from
  FHIR `Immunization.ndjson` into the CIF patient records that store
  the same field, so ~65% of CIF patient files also differed. Both are
  byte-identical now.

### Documentation

- **README positioning** (P0-5): new "Why clinosim?" section up-front
  with three concrete differentiators (physiology-driven coherence /
  JP + US native / YAML-driven extension), a Synthea comparison table
  (nine dimensions + "when to use which"), a sample FHIR Observation
  showing a physiology-derived PT-INR for a warfarin-anticoagulated
  patient, and placeholders for the demo GIF and architecture diagram
  (tracked as good-first-issue backlog).
- Table of Contents updated to include the new sections.
- `README.ja.md` translation of the new sections is intentionally
  deferred to a separate PR (scope discipline).

## [0.2.0] - 2026-07-12

Initial public v0.2 baseline release. Bundles the physiology-driven
generator (2026-06-26-through-46 development) with the packaging /
distribution work that makes it installable.

### Changed

- **Version bumped 0.1.0 → 0.2.0** to align the version string with the
  codebase reality — `CLAUDE.md`, README `[![Status](...v0.2...)]` badge,
  and the "release: v0.2.0" example in the README's Versioning section
  had all been describing v0.2 while `pyproject.toml` still declared
  `0.1.0`. The v0.2 label was the truth; the version string was stale.
- **Removed `requirements.txt`.** It carried a `pip freeze` snapshot
  including a hard-coded `-e <local checkout path>` local
  path, which broke `pip install -r requirements.txt` for anyone else.
  Runtime + development dependencies are now single-sourced from
  `pyproject.toml` `[project.dependencies]` and
  `[project.optional-dependencies]` (`dev` / `llm` / `parquet` / `all`).
  Migration: `pip install -e ".[dev]"` (developers) or
  `pip install clinosim` (users, once on PyPI).

### Packaging & Distribution

- `pyproject.toml`: switch to `dynamic = ["version"]` sourced from
  `clinosim/__init__.py::__version__` (single source of truth).
- Add PyPI-facing metadata: `keywords`, `classifiers`, `project.urls`
  (Homepage / Documentation / Source / Issues / Changelog).
- Explicit `[tool.hatch.build.targets.sdist]` manifest so YAML reference
  data and codes / locale files ship in the source tarball.
- README: pip-install instructions (users vs developers) + Versioning &
  Releases section + two prominent disclaimers (personal project /
  synthetic data only).
- New `CHANGELOG.md` (this file), Keep a Changelog format.
- New `tests/unit/test_packaging.py` — asserts version single-source-of-truth
  and console entry point registration.
- New `LICENSE` file at repo root (prior state: `pyproject.toml` declared
  MIT but no LICENSE text shipped).

### Added

- Population-driven, physiology-based synthetic EHR data simulation
  (13-variable hidden physiological state per patient).
- FHIR R4 Bulk Data Export (one NDJSON per resource type + manifest).
- Multi-country: US and JP locale packs (names, addresses, demographics,
  code mappings, insurance).
- 32 inpatient diseases + 46 ED / outpatient conditions.
- Snapshot date support (`--end` flag): partial data for in-progress
  encounters (AD-32).
- Complete AD-55 base data-enrichment set: microbiology, cardiac markers,
  nursing flowsheets, immunization, family history, code status, extended
  SDOH (smoking / alcohol / JP 要介護度).
- Always-on modules: device, HAI, antibiotic, imaging, allergy, document,
  triage, nursing.
- Opt-in JP insurance enrollment (FHIR Coverage, AD-54).
- 2026-07-12: JP Core meta.profile emission for 16 primary resource types
  (100% emission rate).
- 2026-07-12: drug_names_ja +54 entries + 17 silent-code-substitution
  fixes against MHLW YJ Excel authoritative master.
- Two-pass CIF generation (AD-65): structural + narrative separation.
- Canonical patient profile fixture library (AD-66) + `regenerate-goldens`
  CLI + `pytest -m regression` suite.
- Audit-cycle workflow (`docs/audit-cycles/`) + by-design registry
  (22 entries).

### Determinism guarantees

- Every module derives a sub-seed from a master seed (AD-16); no
  `random.random()` or global state.
- Per-order lab RNG isolation (AD-59): specimen rejection / hemolysis /
  technician / noise are per-order sub-RNGs, so a YAML edit cannot shift
  unrelated patients' cohorts.
- Verified across seed=42/100/200/300/400 in 2026-07-11's 5-seed chain.

### CI / Automation

- **GitHub Actions CI** (`.github/workflows/ci.yml`) — runs on every
  push to `master` and every PR. Hard gates: unit tests on Python 3.11
  + 3.12, integration tests on 3.12, and `python -m build` +
  `twine check` packaging smoke. Informational (non-blocking) jobs:
  `ruff check` / `ruff format --check`, `mypy clinosim/`. Concurrency
  cancels in-flight runs on newer pushes to the same branch.
  Integration timeout set to 60 min after empirical measurement showed
  CI runners run integration ~2.5x slower than the local baseline.
- README CI status badge pointing at the workflow.
- `Makefile` `lint` / `typecheck` / `format` targets pointed at a
  nonexistent `src/` prefix and failed immediately; corrected to the
  real `clinosim/` layout so the CI jobs (and local `make`) work.
- Add `types-PyYAML>=6.0` and `build>=1.0` to the `dev` extras so
  `mypy clinosim/` gets its yaml stubs and CI can build sdist + wheel
  without extra installs.
- **Release automation** (`.github/workflows/release.yml`) — tag push
  (`v*.*.*`) triggers `python -m build` + `twine check` + GitHub
  Release creation with wheel + sdist attached and release notes
  extracted from `CHANGELOG.md`. PyPI upload step is present but
  commented out until `PYPI_API_TOKEN` / trusted publishing is
  configured on the repository.

### Repository hygiene

- `CONTRIBUTING.md` — entry point covering setup, workflow, DCO
  signoff, and quality expectations. Links to
  `docs/CONTRIBUTING-modules.md` for module-level how-to.
- `CODE_OF_CONDUCT.md` — Contributor Covenant 2.1
  (contact: tomo.okuyama@gmail.com).
- `SECURITY.md` — GitHub Security Advisories as the disclosure
  channel; 90-day coordinated-disclosure target.
- `CITATION.cff` — machine-readable citation metadata (CFF 1.2.0)
  that GitHub renders as the "Cite this repository" button.
- `.github/ISSUE_TEMPLATE/{bug_report,feature_request}.yml` +
  `config.yml` disabling blank issues and routing questions to
  Discussions, security to Advisories, and module how-to to
  `docs/CONTRIBUTING-modules.md`.
- `.github/PULL_REQUEST_TEMPLATE.md` — PR checklist with a mandatory
  determinism-impact statement and DCO reminder.
- `.github/workflows/dco.yml` — hard-gate DCO check: every PR commit
  must carry a `Signed-off-by:` trailer (see `CONTRIBUTING.md#dco`
  for how to sign / retro-sign a branch).
- README `Governance & Community` section indexing all of the above.
