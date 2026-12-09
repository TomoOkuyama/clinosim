# Editing, checking and submitting a clinical change

Japanese: [`editing-and-checking.ja.md`](editing-and-checking.ja.md). Index: [`README.md`](README.md).

## How a disease file is organized

An inpatient disease file is one complete protocol. The worked example is `clinosim/modules/disease/reference_data/sepsis.yaml`. Every file begins with a header comment (sources) and the keys below. A misspelled top-level key stops the program when the file is loaded, with the file name in the message.

| Key | Clinical meaning |
|---|---|
| `metadata` | Kind (`protocol`), name and source of the file |
| `disease_id`, `traits` | Identifier; yes/no clinical properties the program reads (for example `emergency_priority`, `neurological_hypoperfusion`) |
| `chief_complaint` | Presenting complaint in `en` and `ja` |
| `department`, `encounter_type`, `requires_surgery`, `minimum_severity`, `readmission_eligible` | Owning specialty, medical or surgical, the lowest severity that is ever admitted, whether readmission is modelled |
| `medication_holds` | Home drugs held on admission, with the reason (for example metformin in sepsis) |
| `icd_codes` | Primary ICD-10 code and weighted variants (for example septic shock). Every code must exist in the code tables under `clinosim/codes/data/` |
| `severity` | Mild, moderate and severe mix, and the patient factors (age, cirrhosis, kidney disease, malignancy) that shift it |
| `initial_state_impact` | Starting values of the hidden physiological state (inflammation, volume, perfusion, renal, hepatic, coagulation, pH, anion gap and others) by severity. These are abstract states, not lab values; labs and vital signs are derived from them |
| `order_protocols` | Admission orders (labs with urgency and probability, imaging, supportive care) and daily monitoring |
| `likelihood_ratios`, `diagnostic` | How findings raise or lower the probability of each competing diagnosis; diagnostic difficulty |
| `expected_lab_distributions` | The key admission labs that the progress note follows |
| `drugs` | First-line and alternative drugs per country (`japan`, `us`): dose, route, renal adjustment, pregnancy safety, oral step-down and its criteria |
| `target_los` | Length of stay (mean, standard deviation, minimum, maximum) by severity and country |
| `outcome_benchmarks` | In-hospital mortality and 30-day readmission by country; targets the validation checks against |
| `course_archetypes` | Named day-by-day trajectories (smooth recovery, dip then recovery, treatment resistant and others) with their probabilities, the daily change of the state variables, and the order and treatment changes per day |
| `archetype_modifiers` | Patient factors that shift the probability of each archetype |
| `imaging_orders` | Studies ordered by day and severity |
| `complications` | For each complication: daily probability, onset window, risk factors with multipliers, effect on the state, monitoring labs, and the `actions` clinicians take |
| `narrative` | Onset type of the history, physical-examination wording per archetype, discharge instructions in `en` and `ja` |
| `implied_chronic_codes` | Chronic diagnoses a stay commonly surfaces |
| `planned` | Authored intent for behavior not modelled yet. **No code reads it: editing a `planned:` block changes nothing in the output.** |
| Optional keys | `procedure` (surgery), `external_cause` (trauma), `causes_vte`, `acid_base_type`, `state_based_discharge`, `sequela_code`, `chronic_glycemic_control`, `antithrombotic_plan`, `ventricular_rate`, `admission_route`, `secondary_diagnosis` |

Flags such as `causes_vte` and `causes_myocardial_injury` raise lab values at generation time; they are explained in [`SCENARIO_FLAGS.md`](../../SCENARIO_FLAGS.md). The condition names used inside a file (`age_over_75`, `CKD`, `coagulation_status > 0.3`) come from a closed list described in [`docs/design-guides/condition-vocabulary-spec.md`](../design-guides/condition-vocabulary-spec.md); an unknown name stops the load.

An ED or outpatient condition file, for example `clinosim/modules/encounter/reference_data/renal_colic.yaml`, is shorter:

| Key | Clinical meaning |
|---|---|
| `metadata`, `condition_id`, `icd10_code` | Identifier and diagnosis (burn and laceration have no code and are coded by severity elsewhere) |
| `chief_complaint` | Presenting complaint in `en` and `ja` |
| `encounter_type`, `department`, `disposition`, `min_age` | Emergency or outpatient, owning specialty, usual disposition, youngest eligible age |
| `severity_distribution`, `ed_stay_hours`, `initial_state_impact` | Severity mix, ED stay length, starting state (pain and others) |
| `workup` | Vital signs, labs with probability, imaging, bedside tests |
| `treatment` | ED treatments, each with an `intent` (wording in `clinosim/locale/shared/treatment_intents.yaml`) |
| `discharge_instructions`, `follow_up`, `discharge_prescriptions` | What the patient is told, where to follow up, take-home drugs |
| `probability`, `age_distribution`, `seasonal` | How often it occurs, age profile, month-by-month seasonality |
| `narrative` | Note wording |
| `planned` | Not read by code, as above |
| Rare keys | Triage levels, disposition by severity, procedures, recurring or screening schedules, chronic-disease-driven visits, diagnosis variants, newborn keys |

## Citing sources

Use one convention for every new edit: a structured `sources` list inside the file's `metadata`. It is defined by `DataSource` in `clinosim/datafiles.py`, which accepts exactly these fields:

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Short label, unique within the file |
| `kind` | yes | One of `guideline`, `label`, `statistic`, `paper`, `terminology`, `other` |
| `title` | yes | Title of the document, with the issuing body |
| `version` | no | Edition, year or version |
| `read_on` | no | Date you read it (`2026-12-10`) |
| `url` | no | Address |

Example:

```yaml
metadata:
  kind: protocol
  name: heart_failure_exacerbation
  sources:
    - id: hf-guideline
      kind: guideline
      title: "Title of the guideline you read, with the issuing society"
      version: "the edition or year you read"
      read_on: 2026-12-10
```

Rules:

- **Cite only what you have actually read.** Do not cite from memory or from a summary of a summary. A drug label can be read at the regulator's site (DailyMed, PMDA). If you could not read the source, say so in the PR and leave the value as it is, or list it as unsourced.
- A source describes the file, not one number: say in the PR which values come from which source. Existing files cite in mixed styles (header comments, a free-text `metadata.source`, a `source:` string on a rule, a list at the end of a longitudinal file); they need not be migrated, but a file you change in a PR should gain a structured entry. `source: clinosim` is the default placeholder and is not a citation.
- A malformed `sources` list stops the load and names the file.

## Checking a change without writing code

The command is `clinosim` (installed with the package). From a source checkout, `PYTHONPATH=. python -c "from clinosim.simulator.cli import main; main()"` followed by the same words does the same thing. Add `--help` to any command for its options. The full list is in [`docs/reference/cli.md`](../reference/cli.md).

| You want to know | Command | What it tells you |
|---|---|---|
| Which diseases and conditions exist, under which file name? | `clinosim list-diseases` | Every inpatient disease protocol and every ED / outpatient condition by file name, with its chief complaint. A file that fails to load stops the listing with its name |
| Does one disease generate, and what does a forced scenario look like? | `clinosim test-disease sepsis --severity severe --archetype treatment_resistant -n 3 --country JP` | Loads the file (a schema error stops here and names the file), generates patients with the severity and trajectory you force, and prints, per patient, a summary of the vital signs, labs, medications, complications and daily intake and output. Add `--format fhir-r4 -o <folder>` to write the full record and read the orders, drugs, labs and notes |
| Does one ED or outpatient condition generate? | `clinosim test-encounter renal_colic --age 35 --sex F --country JP` | The same for a condition file |
| Is the overall cohort still clinically coherent? | `clinosim simulate -p 500 -s 1 --country JP --format fhir-r4 -o <folder>` then `clinosim eval -d <folder>` (add `--only-axes clinical` for the clinical checks, `--strict` to fail on any problem) | Scores a generated cohort on structure, clinical coherence (for example conditions against labs, warfarin against INR) and country profile. Every check is described in [`docs/eval-rules.md`](../eval-rules.md) |
| Do the narrative documents agree with the record? | `clinosim check-narratives --cif-dir <folder> --version <narrative version>` | Five semantic checks on generated notes |
| Do stays and mortality match published benchmarks? | `clinosim validate -p 5000 --country JP` | Compares a generated population with the benchmarks in `clinosim/modules/validator/reference_data/los_benchmarks.yaml`. It generates data; it is not a syntax check |
| Does the file match its model and the tests that guard the module? | `python -m pytest tests/unit/modules/disease -q -n 3` (replace the folder by your module) | The disease tests include the checks of unknown keys and of the per-disease tables |

To list what exists, look at the folders (`clinosim/modules/disease/reference_data/` and `clinosim/modules/encounter/reference_data/`) or at [specialties](specialties.md). Choose your own folder and `-s` seed; do not reuse an old output folder.

Always read one generated patient after a change. The checks are good at structure and poor at meaning.

### What is checked at load, and what is not

| File kind | Checked when loaded? |
|---|---|
| Inpatient disease files (`clinosim/modules/disease/reference_data/`) | Yes. A misspelled or unknown key, a wrong type, an unknown condition name or an invalid drug block stops the load and names the file. The model is `DiseaseProtocol` in `clinosim/modules/disease/protocol.py` |
| ED and outpatient condition files (`clinosim/modules/encounter/reference_data/`) | Yes, by `EncounterConditionProtocol` in `clinosim/modules/encounter/protocol.py` |
| Other files under `clinosim/modules/*/reference_data/` and `clinosim/simulator/reference_data/` | Yes, each has a model; a bad key or type fails at load |
| Locale files (`clinosim/locale/`) | Only partly. About 160 are not validated by any model, listed in `tests/unit/unvalidated_locale_yamls.txt`. A misspelled key in a reference range, a code mapping, a rate table or a wording table passes silently and the value is simply not used |
| Code tables (`clinosim/codes/data/`) | No model. Tests compare them with the official snapshots in `clinosim/codes/authoritative/`, but a mistyped display name or a wrong mapping may pass |
| Longitudinal pattern files (`clinosim/locale/shared/longitudinal/`) | Checked by their own loaders when a pattern is used |
| Free-form parts of a validated file | Some fields accept any shape (blocks typed as an open mapping, for example parts of `narrative`). A typo inside them passes silently |
| `planned:` blocks | Never read, never checked, no effect |

So after editing a locale file, a code table or free-form text, generate a patient that should use the value and confirm that it appears.

## What lives in code and how to request a change

These clinical rules are Python constants or logic. They are not editable as data. To request a change, open a [clinical-data correction issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) that names the rule, the value you propose and the source you have read; the severity definitions are in [`docs/development/issue-severity.md`](../development/issue-severity.md).

| Clinical rule | File | What it decides |
|---|---|---|
| Lab values and vital signs from the patient state | `clinosim/modules/physiology/_lab_derivation_thresholds.py`, `_vital_signs_thresholds.py`, `_state_coupling_thresholds.py`, `_coupling_coefficients.py`; logic in `clinosim/modules/physiology/engine.py` | Every coefficient that turns the hidden state into a lab or a vital sign, and how states influence each other. These are kept as named constants on purpose; a clinician steers them through the course of a disease in its file |
| Which diseases have radiology reports | `clinosim/modules/imaging/engine.py` (`SUPPORTED_IMAGING_DISEASES`); order-name recognition in `clinosim/modules/imaging/inference.py` | A new disease needs this list edited together with `impression_templates.yaml` |
| Meaning of named conditions in a disease file (`CKD`, `immunosuppressed`, `age_over_75`, malnutrition BMI, drug classes) | `clinosim/modules/clinical_course/complication_risk_conditions.py`, `modifier_conditions.py` | The cut-offs and class lists behind the condition names |
| What a complication `actions` entry does (ICU transfer, airway, non-invasive ventilation, stop orders) | `clinosim/modules/clinical_course/complication_actions.py`, `clinosim/modules/clinical_course/complication_handlers/` | Treatment reaction to a complication |
| Whole-stay thresholds: discharge, readmission, mortality weighting, safety limits | `clinosim/simulator/_discharge_gate_thresholds.py`, `_daily_loop_thresholds.py`, `_stay_thresholds.py`, `_ed_thresholds.py`, `_outpatient_thresholds.py`; `clinosim/modules/clinical_course/_clinical_course_thresholds.py` | When a patient may leave, how a stay evolves day by day |
| Discharge-readiness criteria | `clinosim/modules/clinical_course/discharge_criteria.py` | The criteria list is code; the numbers per country are in `clinosim/locale/us/care_practice.yaml` and `clinosim/locale/jp/care_practice.yaml` |
| Vital-sign charting frequency | `clinosim/simulator/_vitals_schedule_thresholds.py` | See [nursing](nursing.md) |
| Braden, Morse and GCS formulas | `clinosim/modules/observation/_nursing_score_thresholds.py` | See [nursing](nursing.md) |
| Narrow-spectrum antibiotic default doses | `clinosim/modules/antibiotic/_narrow_dose_defaults.py` | Doses for vancomycin, piperacillin-tazobactam, meropenem and others |
| Surgery, bedside procedure and rehabilitation timing | `clinosim/modules/procedure/_surgery_thresholds.py`, `_bedside_thresholds.py`, `_rehab_thresholds.py` | |
| Oxygen device ladder | `clinosim/modules/critical_care/_oxygen_therapy_thresholds.py` | |
| Airway, shock and ICU escalation | `clinosim/modules/critical_care/escalation.py`, `_critical_care_thresholds.py` | |
| Triage pain model | `clinosim/modules/triage/_triage_thresholds.py` | |
| Antithrombotic class sets, discharge reconciliation | `clinosim/simulator/antithrombotic_plan.py`, `clinosim/simulator/discharge_rx.py` | |
| How a chronic stage becomes physiology | `clinosim/modules/patient/_patient_activator_thresholds.py` | |
| Health-checkup rates and ages | `clinosim/modules/health_checkup/engine.py` | |
| What a note calls "elevated" or "markedly" | `clinosim/modules/document/narrative/_narrative_interpretation_thresholds.py` | |
| Delivery and perinatal complications | `clinosim/simulator/perinatal.py`, `clinosim/simulator/_perinatal_complications.py` | |
| Country-specific lab and drug coding | `clinosim/countries/jp/lab_coding.py`, `drug_order_code.py`, `drug_system.py` | |

## Submitting

1. Fork the repository on GitHub and create a branch for your change (one clinical topic per branch).
2. Edit the file or files, add the source, and run the checks above.
3. Commit with a sign-off line: `git commit -s -m "fix(heart-failure): ..."`. The sign-off (Developer Certificate of Origin) states that you may contribute the change; every commit needs it. Do not use real patient data.
4. Open a pull request. In its text, give the source you read, the old and new values, and what you saw in the generated record.
5. Wait for the automatic tests. If a test fails, its message names the missing file or table; for a new item, the matching [recipe](../recipes/README.md) lists everything.

Details and the repository's rules are in [`CONTRIBUTING.md`](../../CONTRIBUTING.md). If a change needs a developer, or you are unsure, open an issue with the clinical-data correction form instead.
