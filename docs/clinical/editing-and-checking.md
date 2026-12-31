# Editing, checking and submitting a clinical change

Japanese: [`editing-and-checking.ja.md`](editing-and-checking.ja.md). Index: [`README.md`](README.md).

## How a disease file is organized

An inpatient disease file is one complete protocol. The worked example is `clinosim/modules/disease/reference_data/sepsis.yaml`. Every file begins with a header comment (sources) and the keys below. A misspelled top-level key stops the program when the file is loaded; the message names the key (see [when your change fails a check](when-a-check-fails.md)).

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
| `order_protocols` | Admission orders (labs with urgency and probability, imaging, supportive care) and daily monitoring. The `type` of a supportive line is lower-case words joined by `_` (`fall_precautions`); only a listed abbreviation is in capitals (`IV_fluid`, `NPO`, `DVT_prophylaxis`, `O2`). Another spelling (`iv_fluid`) stops the load with the spelling to write. |
| `likelihood_ratios`, `diagnostic` | How findings raise or lower the probability of each competing diagnosis; diagnostic difficulty |
| `expected_lab_distributions` | The key admission labs that the progress note follows |
| `drugs` | First-line and alternative drugs per country (`japan`, `us`): dose, route, renal adjustment, pregnancy safety, oral step-down and its criteria. A `route` is written as its token in upper case (`PO`, `IV`, `SC`, `IM`, `SL`, `PR`, `INH`, `NEB`, `OPH`, `TOPICAL`, `TRANSDERMAL`, `NASAL`, ...); another spelling such as `inhaled` stops the load and the message names the token to write. A `frequency` keeps the cadence in lower case (`daily`, `bid`, `q6h`) and writes as-needed as `PRN` (`q6h PRN`); `BID` or `prn` stops the load the same way |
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

Flags such as `causes_vte` and `causes_myocardial_injury` raise lab values at generation time; they are explained in [`SCENARIO_FLAGS.md`](../../SCENARIO_FLAGS.md). The condition names used inside a file (`age >= 75`, `ckd`, `coagulation_status > 0.3`) come from a closed list described in [`docs/design-guides/condition-vocabulary-spec.md`](../design-guides/condition-vocabulary-spec.md); an unknown name stops the load.

A limit on a number is always written as a comparison, never inside a name: `age >= 75`, `bun > 80` (the latest BUN of the stay), `icu_days > 7` (more than seven days in the ICU). The words you may compare are a closed list too; a comparison on an unknown word stops the load. A comparison such as `age >= 75` is typed with half-width characters: switch the Japanese input method off, then type `>` (Shift + `.`) and `=` as two keys (`<` is Shift + `,`). Some editor fonts draw the two characters `>=` as one `≥` sign (a ligature); the file still holds two characters and is correct. If a comparison was typed with full-width characters or with the single character `≥` / `≧`, the load stops and the message shows the text to write, which you can copy into the file: `unknown severity modifier condition 'age ≧ 75'; write 'age >= 75'`.

An ED or outpatient condition file, for example `clinosim/modules/encounter/reference_data/renal_colic.yaml`, is shorter:

| Key | Clinical meaning |
|---|---|
| `metadata`, `condition_id`, `icd_code` | Identifier and diagnosis (burn and laceration have no code and are coded by severity elsewhere) |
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

Use one convention for every new edit: a structured `sources` list inside the file's `metadata`. It is defined by `DataSource` in `clinosim/datafiles.py`, which accepts exactly these fields (a value that no source supports is recorded with kind `modelling_choice`, and the comment beside it says so):

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Short label, unique within the file |
| `kind` | yes | One of `guideline`, `label`, `statistic`, `paper`, `terminology`, `modelling_choice` (no external source), `other` |
| `title` | yes | Title of the document, with the issuing body |
| `version` | no | Edition, year or version |
| `read_date` | no | Date you read it (`2026-12-10`) |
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
      read_date: 2026-12-10
```

Rules:

- **Cite only what you have actually read.** Do not cite from memory or from a summary of a summary. A drug label can be read at the regulator's site (DailyMed, PMDA). If you could not read the source, say so in the PR and leave the value as it is, or list it as unsourced.
- A source describes the file, not one number: say in the PR which values come from which source. Existing files cite in mixed styles (header comments, a free-text `metadata.source`, a `source:` string on a rule, a list at the end of a longitudinal file); they need not be migrated, but a file you change in a PR should gain a structured entry. `source: clinosim` is the default placeholder and is not a citation.
- A malformed `sources` list stops the load and names the file.

## Rules for the content you write

### Values that differ by country: cite the country's own source

A value that is per country (the `japan` and `us` slots of a disease file, a locale file under `clinosim/locale/jp/` or `us/`) is cited from that country's own source:

| | Japan | United States |
|---|---|---|
| Drug dose, route, renal adjustment, contraindication | The PMDA package insert (添付文書), or the guideline of the relevant Japanese society | The FDA label (DailyMed), or the relevant US guideline |
| Disease management | A Japanese society guideline | A US society guideline |
| Length of stay, mortality, rates | Japanese statistics (for example MHLW surveys) | US statistics (for example HCUP, CDC) |

Do not carry a US value into the Japanese slot, or the reverse, because the other country's source says so. Where the two countries differ in practice (a dose approved in one and not the other, an agent not marketed), the difference is the content: record it in the country slots. If a source you read disagrees with the value that is in the file, or with the source of the other country, say so in the PR text: name both sources, quote both values and state which one you applied and why. A maintainer decides on a real disagreement; you do not have to resolve it.

### A value with no external source is a modelling choice: say so

Some numbers have no published source. They exist because the simulation needs a value (a weight in a probability table, the spacing of a regimen's visits). The data files say so in a comment beside the value (the words "a modelling choice" or "a modelling assumption"), and a file with such a comment also lists a `metadata.sources` entry of kind `modelling_choice`, so that these files can be found (`python scripts/check_yaml_headers.py --modelling-choices`). Do the same:

- Write the comment next to the value, for example `# modelling choice, no external source`, and say why the value is plausible.
- Do not put a made-up citation in `metadata.sources` and do not leave a placeholder such as `source: clinosim`.
- State in the PR text which values are modelling choices. A maintainer adds the `needs-source` label while a source is still wanted; if you later find one, add it to `metadata.sources` (kind `guideline`, `label`, `statistic` or `paper`) and remove the comment.
- A modelling choice is not a clinical claim. Do not use it to change a value that a source states; a value that a source states is changed only with that source.

### Comments and header of the YAML you write

Every YAML file starts with seven labelled comment lines (`What it is`, `Affects`, `Read by`, `How to edit`, `Units`, `Source`, `Terms`) that a reader outside medicine can follow, and a comment on the first use of each medical term or abbreviation, on each number whose unit is not obvious, on each enumerated value and on each list whose order matters. Review item: read the header of every YAML the change touches and check that it is plain, in English, names the unit and the source, and has no issue number in its first lines. The rules are in [`documentation-and-code-quality-policy.md`](../design-guides/documentation-and-code-quality-policy.md) §4.1; shared terms are in the [glossary](../reference/glossary.md); `python scripts/check_comments.py --ratchet` checks the mechanical part.

### Japanese wording for Japanese content

Japanese output should read as a Japanese electronic health record does:

- Write Japanese terms for clinical content (the disease, drug, procedure, finding and instruction names, and sentences). Keep the English form only where Japanese hospital records also use it, for example abbreviations such as CRP, HbA1c, CT, MRI, ECG, and units such as mg/dL.
- Give every text that is shown to a reader as a pair, `ja:` and `en:`, English first. English is required; Japanese is optional in the data format but is expected for anything a Japanese record will show.
- A missing language never produces a key, an internal id or a code in the output: a missing Japanese text falls back to the English text, and a missing English text is a data error that a test reports. So an untranslated `ja:` shows English, not a broken string, and you can submit the English text first and ask for the Japanese.
- Names of drugs and codes come from the code tables, not from the text you write: a drug is shown with its catalog name, a diagnosis with its coded name. Do not type a different display by hand.

The full rules, the fallback order and the cases where a code system is English-only are in [`docs/design-guides/code-mapping-and-localization-spec.md`](../design-guides/code-mapping-and-localization-spec.md) (sections 5 and 6).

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
| Inpatient disease files (`clinosim/modules/disease/reference_data/`) | Yes. A misspelled or unknown key, a wrong type, an unknown condition name or an invalid drug block stops the load. The message names the key, or the file and the place in it; what each looks like is shown in [when your change fails a check](when-a-check-fails.md). The model is `DiseaseProtocol` in `clinosim/modules/disease/protocol.py` |
| ED and outpatient condition files (`clinosim/modules/encounter/reference_data/`) | Yes, by `EncounterConditionProtocol` in `clinosim/modules/encounter/protocol.py` |
| Other files under `clinosim/modules/*/reference_data/` and `clinosim/simulator/reference_data/` | Yes, each has a model; a bad key or type fails at load |
| Locale files (`clinosim/locale/`) | Only partly. About 160 are not validated by any model, listed in `tests/unit/unvalidated_locale_yamls.txt`. A misspelled key in a reference range, a code mapping, a rate table or a wording table passes silently and the value is simply not used |
| Code tables (`clinosim/codes/data/`) | No model. Tests compare them with the official sources (the unmodified files in `clinosim/codes/upstream/` and the snapshots in `clinosim/codes/authoritative/`), but a mistyped display name or a wrong mapping may pass |
| Longitudinal pattern files (`clinosim/locale/shared/longitudinal/`) | Checked by their own loaders when a pattern is used |
| Free-form parts of a validated file | Some fields accept any shape (blocks typed as an open mapping, for example parts of `narrative`). A typo inside them passes silently |
| `planned:` blocks | Never read, never checked, no effect |

So after editing a locale file, a code table or free-form text, generate a patient that should use the value and confirm that it appears. For example, after changing a country's reference range, run `clinosim test-disease <disease> -n 3 --seed 42 --country JP --format fhir-r4 -o <new folder>` for a disease that orders that lab and search the output (`Observation.ndjson`) for the value. If the value is not there, the key is probably misspelled or the value is not read from this file; ask in the PR or an issue.

## Known caveats: not every clinical number is data yet

Two things can make an edit have no effect. Both are known.

- **Some clinical numbers still live in Python.** They cannot be edited as data. The groups are tracked in [#4753](https://github.com/TomoOkuyama/clinosim/issues/4753) (which moved the tunable values into validated YAML) and are listed in the table of the next section: the coefficients and cut-points of the formulas (vital signs, triage pain, surgery and rehabilitation, discharge and stay) and logic such as complication actions and antithrombotic planning. For these, open a correction issue instead of editing.
- **Some locale files are not checked.** About 160 YAML files under `clinosim/locale/` have no schema yet (the list is `tests/unit/unvalidated_locale_yamls.txt`). A typo in a key of such a file is not an error: the value is silently not used. After editing one, generate a patient that should show the value (see above) and confirm that it appears. If it does not, it was not read.

## What lives in code and how to request a change

These clinical rules are Python constants or logic. They are not editable as data. To request a change, open a [clinical-data correction issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) that names the rule, the value you propose and the source you have read; the severity definitions are in [`docs/development/issue-severity.md`](../development/issue-severity.md).

| Clinical rule | File | What it decides |
|---|---|---|
| Lab values and vital signs from the patient state | `clinosim/modules/physiology/_lab_derivation_thresholds.py`, `_vital_signs_thresholds.py`, `_state_coupling_thresholds.py`, `_coupling_coefficients.py`; logic in `clinosim/modules/physiology/engine.py` | Every coefficient that turns the hidden state into a lab or a vital sign, and how states influence each other. These are kept as named constants on purpose; a clinician steers them through the course of a disease in its file |
| Which condition names a disease file may use (`ckd`, `immunosuppressed`, `age >= 75`) and how each is decided | `clinosim/modules/clinical_course/complication_risk_conditions.py`, `modifier_conditions.py` | The cut-offs and drug classes behind the names are data in `clinosim/modules/clinical_course/reference_data/condition_thresholds.yaml` |
| What a complication `actions` entry does (ICU transfer, airway, non-invasive ventilation, stop orders) | `clinosim/modules/clinical_course/complication_actions.py`, `clinosim/modules/clinical_course/complication_handlers/` | Treatment reaction to a complication |
| Coefficients and decisions left in the stay simulators | `clinosim/simulator/_discharge_gate_thresholds.py`, `_daily_loop_thresholds.py`, `_stay_thresholds.py`, `_ed_thresholds.py`; `clinosim/modules/clinical_course/_clinical_course_thresholds.py` | The severity lift of a readmission, the death risk of low perfusion, treatment escalation, what a transfusion or an emergency treatment does to the patient state. The values of discharge, readmission, mortality, emergency and outpatient visits and the daily routine are data in `clinosim/simulator/reference_data/` (see [cross-cutting](cross-cutting.md)) |
| Discharge-readiness criteria | `clinosim/modules/clinical_course/discharge_criteria.py` | The criteria list is code; the numbers per country are in `clinosim/locale/us/care_practice.yaml` and `clinosim/locale/jp/care_practice.yaml` |
| Vital-sign acuity cut-points and pain formula | `clinosim/simulator/_vitals_schedule_thresholds.py` | The charting schedule is data in `vitals_schedule.yaml`; see [nursing](nursing.md) |
| Braden, Morse and GCS formula coefficients | `clinosim/modules/observation/_nursing_score_thresholds.py` | See [nursing](nursing.md) |
| State changes after surgery and the rehabilitation pain formula (coefficients) | `clinosim/modules/procedure/_surgery_thresholds.py`, `_rehab_thresholds.py` | The other surgery, bedside-procedure and rehabilitation values are data in `clinosim/modules/procedure/reference_data/procedure_parameters.yaml` |
| Airway, shock and ICU escalation | `clinosim/modules/critical_care/escalation.py`, `_critical_care_thresholds.py` | |
| Triage pain model | `clinosim/modules/triage/_triage_thresholds.py` | |
| Antithrombotic class sets, discharge reconciliation | `clinosim/simulator/antithrombotic_plan.py`, `clinosim/simulator/discharge_rx.py` | |
| How a chronic stage becomes physiology | `clinosim/modules/patient/_patient_activator_thresholds.py` | |
| Delivery and perinatal complications | `clinosim/simulator/perinatal.py`, `clinosim/simulator/_perinatal_complications.py` | |
| Country-specific lab and drug coding | `clinosim/countries/jp/lab_coding.py`, `drug_order_code.py`, `drug_system.py` | |

## Submitting

1. Fork the repository on GitHub and create a branch for your change (one clinical topic per branch).
2. Edit the file or files, add the source, and run the checks above.
3. Commit with a sign-off line: `git commit -s -m "fix(heart-failure): ..."`. The sign-off (Developer Certificate of Origin) states that you may contribute the change; every commit needs it. Do not use real patient data. (In the GitHub web editor, GitHub adds the line for you: see [the lighter path](README.md#a-lighter-path-if-you-do-not-use-git).)
4. Open a pull request. In its text, give the source you read, the old and new values, and what you saw in the generated record.
5. Wait for the automatic tests. If a test fails, its message names the missing file or table; for a new item, the matching [recipe](../recipes/README.md) lists everything.

If the failure is about regression goldens, a maintainer handles it: see [when your change fails a check](when-a-check-fails.md). Details and the repository's rules are in [`CONTRIBUTING.md`](../../CONTRIBUTING.md). If a change needs a developer, or you are unsure, open an issue with the clinical-data correction form instead.
