# Naming — specification

Status: **normative**. Every change that adds a name — a function, a field, a constant, a module or file, a YAML file or key, a condition name, an enumerated value, an id, a counter, a test file, an error message — follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`naming-spec.ja.md`](naming-spec.ja.md).

Related specs, linked rather than restated:
- Which names a condition vocabulary resolves and how a name is added: [`condition-vocabulary-spec.md`](condition-vocabulary-spec.md).
- How reference YAML is loaded and validated, shared key formats: [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md).
- Code-system keys and internal codes: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md).
- `Resource.id` construction: [`fhir-data-generation-logic.md`](fhir-data-generation-logic.md) §D.1.
- Folders, files and classes: [`design-principles.md`](../architecture/design-principles.md) §9.

## 1. Principles

1. **One name per meaning.** The same thing has the same name in every file. A second spelling is a defect, even when both work.
2. **A name says what a reader needs.** The unit of a number, whether a function draws a random number, whether a value is a date or a date and time, are in the name.
3. **Written for the person who edits YAML.** A clinician who has learned one file can write the next. Names in YAML are lower-case words joined by `_`, without abbreviations the field does not use.
4. **Held by a count that only falls.** Names that predate a rule are counted per rule in a committed baseline. A total may not rise; a new name follows the rule. Existing names are renamed in changes of their own, and a rename that changes generated output says so.

## 2. Python

| Rule | Canonical form | Example | Guard |
|---|---|---|---|
| Modules, functions, variables and fields are snake_case; classes are PascalCase; module constants are UPPER_SNAKE_CASE. | — | `state_engine.py`, `PatientProfile`, `MAX_STAY_DAYS` | ruff `N` rules where enabled; review |
| A function that reads a YAML file is `load_<what>` (private: `_load_<what>`). An accessor that returns one part of loaded data is named for the part and does not read a file itself: it calls the loader. A function that walks a list of files (a report, an audit) reads each inside its loop with `load_data_yaml` and is named for what it produces. | `load_<what>()` | `load_dose_rounding()`, not `dose_rounding_rules()` / `_table()` / `get_config()` | `loader_prefix` |
| A function annotated to return `bool` reads as a statement. A state or a possession starts with `is_`, `has_`, `can_` or `should_`. A sentence with its own verb keeps that verb in the third person, first or after its subject (`matches_<what>`, `ventilation_blocks_release`, `procedure_is_emergent`); the verbs are the closed list `PREDICATE_VERBS` of `tests/unit/naming.py`, and a new verb is added there in the same change. A function that does work and returns whether it did starts with its action verb (`apply_`, `mark_`, `evaluate_`, `check_`, `sample_`; the list `ACTION_VERBS`). A property follows the same rule (`course.is_active`). | `is_<state>`, `has_<thing>`, `<subject>_<verb>s_<object>` | `is_nil_by_mouth()`, not `nil_by_mouth()`; `is_in_window()`, not `in_window()`; `has_home_anticoagulant()`, not `home_anticoagulant()` | `predicate_prefix` |
| The verb says whether a function draws. `sample_<what>` draws from a distribution: it takes the generator, or builds one from a seed of its own arguments (`default_rng(seed_of(person_id))`). `select_<what>` chooses by rule and takes none; a choice by a stable hash of an id is a rule. `pick_`, `draw_`, `choose_` and `roll_` are not used. | `sample_` / `select_` | `sample_ward(department, hospital_ops, rng)`, `sample_marital_status(person_id, …)`, `select_external_hospital(patient_id, …)` | `draw_verb` |
| Other verbs have one meaning each: `build_` assembles an output structure from given facts; `derive_` computes a value from other values without drawing; `resolve_` looks a name or code up in a table; `apply_` changes the object it is given; `validate_` raises on a fault; `render_` produces text. `get_` is not used for a function that computes or reads a file. | — | `build_condition()`, `derive_egfr()`, `resolve_display()` | review |
| A cached function without parameters uses `@cache`. One with parameters uses `@cache` when its arguments come from a closed set the repository defines (a country, a language, a code system key, a YAML table name), and `@lru_cache(maxsize=N)` when they come from the data (a patient, a code, a value), with N at least the number of distinct arguments of one run: a smaller N misses on every call. Both are imported by name (`from functools import cache, lru_cache`). | `@cache` / `@lru_cache(maxsize=N)` | not `@functools.cache`, not `@lru_cache(maxsize=1)` on a function without parameters | `cache_spelling` (the spelling and the function without parameters; the choice for a function with parameters is reviewed) |
| A date is `<event>_date`; a date and time is `<event>_datetime`. The bounds of a period are `<period>_start` / `<period>_end` (or `start` / `end` inside a period type). `date_of_birth` and `date_of_death` keep their established form. | `_date` / `_datetime` | `admission_datetime`, not `admitted_on` / `admission_time` / `resulted_at` / `timestamp` | `time_field` |
| A number carries its unit as a suffix in full, plural words: `_days`, `_hours`, `_minutes`, `_weeks`, `_months`, `_years`; `_mg`, `_ml`, `_kg`, `_cm`; a rate is `_per_<unit>` (`_ml_per_hour`). A day or hour that is a position, not a length, is singular (`start_day`, `rounds_hour`). | — | `wait_minutes`, not `wait_min`; `rate_ml_per_hour`, not `_per_h` | `unit_suffix` |
| A probability ends in `_probability`; a part of a whole between 0 and 1 ends in `_share`; a percentage ends in `_pct`; a ratio of two quantities ends in `_ratio`; a factor a rate is multiplied by is `multiplier` or ends in `_multiplier`. | — | `admit_probability`, not `admit_prob`; `recorded_share`, not `_fraction` | `unit_suffix` |
| A bound is the prefix `min_` / `max_`, never a suffix, so `_min` is not read as minutes. | `min_<what>` / `max_<what>` | `max_age`, `min_spo2`, not `age_max` / `spo2_min` | `unit_suffix` |
| A constant is named for what it is and ends in its unit by the rules above; a threshold ends in `_THRESHOLD`. Constants of a module live in `_<topic>_thresholds.py` or `_<topic>_defaults.py`. | — | `OLIGURIA_ML_PER_KG_PER_HOUR_THRESHOLD`, `STAT_LAB_BASE_MEAN_MINUTES`, `MAX_HR_CLAMP`, not `STAT_LAB_BASE_MEAN_MIN` / `HR_CLAMP_MAX` | `unit_suffix` (suffix part); review |
| The string value of an `Enum` member, and a value a `Literal` enumerates, is lower-case snake_case. A code of an external standard keeps the standard's spelling (HL7 `EM` and `other-hcf`, administrative sex `M` / `F`, country `JP`); an enum of such codes is listed in `EXTERNAL_CODE_ENUMS` of `tests/unit/naming.py`. The verdict of a check or a finding is upper case, the same in every report: `PASS`, `WARN`, `FAIL`, `INFO`, `N/A`. | `lower_snake` | `"skilled_nursing_facility"`, not `"Skilled-Nursing"` | `enum_value` |
| The prefix of the id of a record the encounter simulators write is upper case (`ENC-`, `ORD-`, `PROC-`, `RX-`, `COND-`). The prefix of a FHIR `Resource.id`, and of a record a module adds whose id is also its `Resource.id` (`hai-`, `dev-`, `doc-`, `abx-`), is lower case. A lower-case prefix outside the FHIR builders is a module constant, not a literal in the f-string, so writers and readers share it. One record type has one prefix. | `<WHAT>_ID_PREFIX` | `ORD-…` in the record, `sr-…` in FHIR; `f"{HAI_EVENT_ID_PREFIX}{…}"`, not `f"hai-{…}"` | `id_prefix` |
| A fired-counter path is lower-case snake_case segments joined by dots, from the module to the event: `<module>.<subject>.<event>`. | — | `order.maintenance_iv_fluid.oral_diet_not_in_force` | `counter_path` (0 deviations) |
| An error message starts in lower case, or with the file, key path, value or code name (`EventSpec`, `RateModifier.when`) it is about, and has no final period. A fault in a data file reads `<file>: <key path>: <what is wrong>`. | — | `pneumonia.yaml: severity.modifiers[2].condition: unknown name 'ckd_stage'` | `error_message` |

## 3. YAML

| Rule | Canonical form | Example | Guard |
|---|---|---|---|
| A YAML file name is snake_case. A variant of one file is `<name>.<variant>.yaml`. A file of `clinosim/codes/data/` named after a code-system key keeps the key's hyphens. | `snake_case.yaml` | `dose_rounding.yaml`, `icd-10-cm.yaml` (code-system key) | `yaml_file_name` |
| A key is lower-case snake_case. A key that is itself data — a code, a lab name in its established spelling (`pH`, `eGFR`), a drug id — keeps the spelling of the data. | `snake_case` | `risk_factors`, `J44`, `pH` | review |
| A numeric key follows the unit, probability and bound rules of §2. | — | `duration_minutes`, `order_probability`, `min_age_days` | `yaml_unit_suffix` |
| A `kind` value (the kind of a data file in `metadata.kind`, of a source, of an update check) is lower-case snake_case, like a key. A hyphen belongs to a code-system key (`icd-10-cm`), which is an identifier of another vocabulary. | `snake_case` | `kind: code_system`, `kind: url_regex`; not `code-system` | `yaml_kind_value` |
| An age band is `min_age` / `max_age` (years unless the key ends in another unit: `min_age_days`). | `min_age` / `max_age` | not `age_lo` / `age_hi` / `age_min` / `age_max` | `yaml_key_synonym` |
| One ICD-10 code is `icd_code`; a mapping that holds several (the `primary` code of a disease and its refinements) is `icd_codes`. A key that says what the code is for carries that in front (`emits_icd`, `sequela_code`). | `icd_code` / `icd_codes` | `{disease: "sepsis", icd_code: "A41.9", prior: 0.5}`; not `icd:` / `icd10_code:` | `yaml_key_synonym` |
| A remark for the person who edits the file is `note`, one string, whether it holds one sentence or several. | `note` | `note: "Hold pre-surgery"`; not `notes:` | `yaml_key_synonym` |
| A drug is named by its catalog id under `drug_id`. Where an entry names it by text instead (a product with its strength, a drug the catalog does not hold), the key is `drug_name`. `drug` alone is the name of a kind of code system (`code_systems.drug`), not of an entry's drug. | `drug_id`; `drug_name` | `{drug_id: amoxicillin, dose: "500mg"}`; `{drug_name: "Acetaminophen 500mg", route: "PO"}`; not `drug:` | `yaml_key_synonym` |
| A frequency label keeps the cadence word as `codes/data/frequency-tokens.yaml` spells it (lower case: `daily`, `bid`, `q6h`, an interval range `q4-6h`) and writes as-needed as the upper-case word `PRN`. The record keeps the label as written, and a label the code writes into an order itself (read from a dose text, a default, a renal interval) has the same spelling, so one cadence has one spelling in the record. Words outside the table (a condition, a cap such as `(max 2/day)`) are free. | `<cadence> [PRN]` | `frequency: "q6h PRN"`, `frequency: bid`; not `BID`, `Q6H PRN`, `prn` | load check (`validate_yaml_frequency_label`), `test_frequency_labels_5360.py` |
| An operation is named by its id in the procedure catalog (`codes/data/clinosim-procedure-catalog.yaml`), snake_case like every id; its name in each language is the catalog's `name`. A description is not an id: the tables keyed by the operation (approach, implants, specimens, body site) use the same id. | `type: <catalog id>` | `type: total_knee_arthroplasty`, `approach: {orif: "…"}`; not `type: "ORIF or hemiarthroplasty"`, not `Total knee arthroplasty` | load check (`ProcedureBlock`), `test_procedure_type_ids_5360.py` |
| A supportive order `type` is lower-case words joined by `_`; an abbreviation listed in `supportive_type_abbreviations` (`modules/order/reference_data/admission_order_sets.yaml`) keeps its capitals, because the type is the head of the order's name as it is recorded (`NPO: Nothing by mouth`). A type has one spelling; a list that names a type (`care_supportive_types`, `always_skipped_supportive_types`, the classifier hints) writes the same one. | — | `type: "IV_fluid"`, `type: "fall_precautions"`; not `iv_fluid`, `Fall_precautions` | load check (`validate_supportive_type`), `test_supportive_type_spelling_5360.py` |
| The bounds of a number that is drawn or accepted are `min` / `max`. `low` / `high` name the two sides of a scale: the limits of a reference or normal interval (the words of a laboratory report), a level (`low` / `moderate` / `high`), or which side of a limit a finding is on. | `min` / `max`; `low` / `high` | `draw_minutes: {min: 10, max: 30}`; `ranges.K: {low: 3.5, high: 5.0}`; `limits.heart_rate: {low: bradycardia, high: tachycardia}` | review |
| A table by sex is keyed by the administrative sex code, `M` / `F`, the value a person's `sex` holds, so the reader looks the person up without translating; a `sex:` value is the same code, in a record too (a patient's `sex`, a family member's `sex`). `male` / `female` are words: the keys of a label vocabulary (`narrative_labels.yaml`) and of the gender-identity answers (`sogi_demographics.yaml`), and the FHIR `gender`. | `M` / `F` | `sex_ratio: {M: 0.49}`, `bmi: {M: {…}, F: {…}}`, `sex: M`; not `male:` / `female:` | `yaml_key_synonym` |
| A key that holds one value is singular; a key that holds a list is plural. | — | `source: "…"`, `sources: [ … ]`; `icd_code`, `icd_codes` | review |
| Evidence is `source` (one citation) or `sources` (a list); not `reference` / `references` / `citation`. A value no source states is marked as a modelling choice as the configuration spec states. | `source` / `sources` | — | `yaml_key_synonym` |
| A limit a value is compared with is `threshold`, not `cutoff`. A switch is `enabled`, not `active`. A plain explanation of an entry is `description`; a remark for the maintainer is `note`. | — | — | `yaml_key_synonym` (`cutoff`); review |
| A list of conditions that change a rate or a weight is `risk_factors`; an entry is `{condition, multiplier, source}`. | `risk_factors[].multiplier` | not `rate_modifiers`, not `factor` | review until the lists are migrated (Issue #5361) |
| A reference to a drug, a disease, a lab or a procedure is the internal id under `<thing>_id`. A table is keyed by one kind of id. | `drug_id` | not `drug` for an id; not ICD codes and disease ids as keys of one table | review |
| An enumerated value is lower-case snake_case, with the exception of §2 for codes of a standard. A sentence for a reader is not an enumerated value: it goes under `description`. | — | `category: social_history`, not `social-history` (the families of §8 are settled in Issue #5360) | review |
| A unit that reaches an emitted quantity is written in a spelling `clinosim.codes.ucum.ucum_code` resolves: a UCUM code, or a token of the unit table `codes/data/ucum-aliases.yaml` (`mmHg` → `mm[Hg]`), which declares each other spelling once. A calibration target of a lab (`expected_lab_distributions`) is in the unit of that lab's reference range row, so it compares with a generated value without a conversion. A calibration target of a vital sign (`expected_vital_distributions`) is not emitted and is written as at the bedside (`mmHg`, `bpm`, `/min`, `C`). A name has one unit across the disease files. | — | `unit: "mm[Hg]"`, `unit: "ug/mL"` for D-dimer everywhere | `test_calibration_target_units_5360.py`, review |

## 4. Condition names

| Rule | Canonical form | Example | Guard |
|---|---|---|---|
| An evaluated condition name is lower-case snake_case, abbreviations included. | — | `ckd`, `prior_mi`, `nsaid_use`, not `CKD` / `prior_MI` | `condition_name` |
| A meaning has one name. A second name for the same test is removed, and loading rejects it with the canonical name. | — | `ckd`, not also `N18` / `CKD_baseline` / `pre_existing_CKD` | value-set guard of Issue #5359 |
| A threshold on a number is the comparison `<variable> <operator> <number>` with `<`, `<=`, `>`, `>=`; it says whether the limit is included, and takes decimals and negative numbers. The operator, the digits and the blanks are half-width (ASCII) characters: `>=` is the two keys `>` and `=`. A full-width or one-character form (`＞＝`, `≥`, `≧`, `７５`) and a reversed operator (`=>`) stop the load with the text to write. A name that encodes the limit is not used. The variable is one a vocabulary declares: `age`, a physiology state variable, a stay lab reading of `stay_risk_factors.yaml` (`bun`, `inr`), a stay duration (`icu_days`), an earlier-stay count, or a variable declared as not read yet (`ejection_fraction`; such a comparison is accepted and reported as planned). Two limits at once (below one or above another) are a name whose limits are in a table (`potassium_derangement`). | `age >= 75`, `bun > 80`, `icu_days > 7` | not `age_over_75` / `bun_above_80` / `icu_stay_over_7_days` | `condition_name` (baseline 0) |
| A level of an attribute is `<attribute>_<level>`; an event before the stay is `prior_<event>`; a current chronic disease is the disease name; taking a drug class is `<class>_use`. | — | `alcohol_use_heavy`, `prior_stroke`, `heart_failure`, `anticoagulant_use` | registry tests of the condition-vocabulary spec |
| The key `condition` holds an evaluated name only. A sentence for a reader (a monitoring trigger) is under `description`. | — | — | review until migrated (Issue #5361) |

## 5. Tests and documents

| Rule | Canonical form | Guard |
|---|---|---|
| A test file is `test_<subject>.py`, or `test_<subject>_<issue>.py` when it pins the behavior of an issue; issue numbers come last. | `test_naming_5358.py` | `test_file_name` |
| A specification is `docs/design-guides/<topic>-spec.md` with a Japanese counterpart `<topic>-spec.ja.md`. | — | documentation tests |

## 6. The ratchet

`tests/unit/naming.py` counts the deviations per rule; `tests/unit/repo/test_naming_5358.py` fails when a total exceeds the total stored in `tests/unit/naming_baseline.json`. A fall passes without an edit, and a moved definition is not a rise (entries are keyed by content, not by path). `python -m tests.unit.naming` prints the totals; `python -m tests.unit.naming --write` lowers the stored totals and refuses to raise one.

Totals when the rules were written (commit `c8a6684a6`): `predicate_prefix` 370, `loader_prefix` 177, `draw_verb` 51, `cache_spelling` 280, `time_field` 86, `unit_suffix` 272, `enum_value` 12, `id_prefix` 14, `counter_path` 0, `error_message` 68, `yaml_file_name` 26, `yaml_key_synonym` 211, `yaml_unit_suffix` 360, `condition_name` 205, `test_file_name` 2.

What the counter reads, so a reader knows its limits: a `bool` return annotation; a call of `load_data_yaml`, `load_validated_yaml` or `safe_load` inside the function and outside a loop or comprehension; a generator parameter named `rng`, `generator`, `gen` or ending in `_rng`; an annotation of `date` / `datetime`; a name ending in `_min`, `_max`, `_mins`, `_h`, `_hr`, `_hrs`, `_prob`, `_percent`, `_percentage`, `_fraction`, `_frac`, `_proportion`; an f-string that starts with letters, a hyphen and a value; a `count(...)` literal; a `raise` with a literal message; `condition` values in the `modifiers`, `risk_factors` and `archetype_modifiers` lists of the disease protocols.

## 7. Renaming existing names

- A rename that leaves generated output unchanged (functions, private names, YAML keys and their readers, condition names) is a refactoring: the refactoring diff is empty.
- A rename that changes a field of the exported record (a CIF field, a CSV column), the value of an exported field (an enumerated value, a record id, a unit) or a file the user edits is a compatibility change: the PR lists every old and new name, and the release notes carry the list.
- A rule is migrated one family per PR, and the PR lowers the stored total.

## 8. Gaps

Rules stated here whose guard is review only, with the issue that adds the guard or the migration:

| Gap | Issue |
|---|---|
| The `condition` key of the `triggers` lists and of the order rules of a disease protocol holds sentences no code evaluates (178 entries). They become evaluated names of a decision point, or move to `description`, with the decision-point registry | #5361 |
| Enumerated values in YAML (the `route` is settled, Issue #5367): the letter case of a `frequency` label is settled (§3). `frequency` still holds sentences beside codes (the frequency of a monitoring lab), a procedure outside the operations is recorded under its English name (`Abdominal ultrasound`, `Hemodialysis`, `CPAP therapy`) where the others have an id, and one key holds the frequency of a medication, of a monitoring lab and of a vaccination series; a vocabulary per use is decided there, with the change to exported values stated | #5360 |
| The list key `risk_factors` and the number `multiplier` at every decision point | #5361 |
| Verbs other than `sample_` / `select_` (`build_`, `derive_`, `resolve_`, `generate_`, `compose_`) are not counted | — |
