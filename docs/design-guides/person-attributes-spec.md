# Person attributes — specification

Status: **normative**. Every change that adds an attribute of a person (smoking, alcohol use, frailty, living arrangement, ...), or that changes how an attribute is drawn, named or read, follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`person-attributes-spec.ja.md`](person-attributes-spec.ja.md). The step-by-step guide for a contributor, with templates: [`docs/clinical/person-attributes.md`](../clinical/person-attributes.md).

Related specs, linked rather than restated:
- The places where an attribute can act and the `risk_factors` list: [`decision-points-spec.md`](decision-points-spec.md).
- The names a condition may use: [`condition-vocabulary-spec.md`](condition-vocabulary-spec.md); their spelling: [`naming-spec.md`](naming-spec.md) §4.
- How a reference YAML is loaded and checked, and how a value no source states is marked: [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md).
- Draw order and seeds: [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md).

## 1. Principles

1. **One declaration per attribute.** An attribute of a person is declared in one YAML file, `clinosim/modules/clinical_course/reference_data/person_attributes/<id>.yaml`: what it is, its levels or unit, where its numbers are, how it changes over time, which chronic code a level brings, which condition names it gives the disease files, at which decision points it acts, where it is exported, and the numbers that show its effect.
2. **The declaration is read by the code.** It is not a description kept beside the code. The condition names are registered from it, a `by` table may name an attribute because it is declared with levels, a table by sex is drawn from it, and the chronic code of a level is taken from it. A fact stated twice (in the declaration and in code) is a defect.
3. **No attribute without an effect.** An attribute lists at least one decision point under `acts_on`, and each line is backed by a file: a condition of the attribute is written in a list of that decision point, a `by` table names the attribute, or the code of an own table reads the field. A declaration that fails this does not pass the check.
4. **Each owner keeps its part.** The numbers of a country are in the country's files (`clinosim/locale/<country>/`). Drawing belongs to `population` (or the module the declaration names), the yearly change to `longitudinal`, export to `output`, evaluation of condition names to `clinical_course`. The declaration names these parts; it does not move them.
5. **The effect is measured, not assumed.** A declaration names indicators, and `clinosim check-attributes --cohort` prints them per level from a generated cohort. A pull request that adds an attribute or a line of `acts_on` shows these numbers.
6. **Every rule has a guard.** Each rule below names the test or the load check that enforces it.

## 2. The declared attributes

<!-- BEGIN PERSON ATTRIBUTES -->
| Attribute | What it is | Type | Condition names | Acts at (through) |
|---|---|---|---|---|
| `alcohol_use` | How much alcohol the person drinks | category | `alcohol_dependence` | `chronic_prevalence` (own_table), `chronic_onset` (by), `acute_incidence` (condition), `severity` (condition), `course_archetype` (condition), `complication` (condition) |
| `bmi` | The body mass index of the person | number | `malnutrition`, `obesity` | `chronic_prevalence` (own_table), `acute_incidence` (condition), `severity` (condition), `course_archetype` (condition), `complication` (condition), `community_mortality` (own_table) |
| `marital_status` | Whether the person is married, was never married, is widowed or is divorced | category | — | `discharge_destination` (own_table) |
| `occupation` | What the person does for work, or the stage of life of a child or a retired person | category | — | `acute_incidence` (by), `ed_visit_condition` (own_table) |
| `smoking_status` | Whether the person smokes cigarettes now, used to, or never did | category | `smoking_current` | `chronic_prevalence` (own_table), `chronic_onset` (by), `acute_incidence` (by), `severity` (condition) |
<!-- END PERSON ATTRIBUTES -->

"Through": `condition` is a condition name written in a list of the decision point; `by` is a `by` table of a `risk_factors` list; `own_table` is a table of the decision point's own, read by code. A condition name that is not declared by the attribute itself (`alcohol_dependence`) holds because a level brings a chronic code that the code group of that name contains.

## 3. Rules

| Topic | Rule | Canonical function or file | Guard |
|---|---|---|---|
| File | One file per attribute, named `<id>.yaml`; `id` is lower-case snake_case and equals the file name. The file starts with the header comment of every data YAML and a `metadata` block. | `person_attributes.load_person_attributes()` | load check; `test_a_level_condition_is_named_by_the_rule` |
| Keys | `id`, `description`, `field` (the field of `PersonRecord` and `PatientProfile` that holds the value), `value_type` (`category` or `number`), `levels` (a category: level → plain explanation) or `unit` (a number), `distribution`, `change_over_time`, `derived_conditions`, `conditions`, `acts_on`, `exported_as`, `effect_indicators`. An unknown key stops the load. | `person_attributes.PersonAttribute` | load check (`extra="forbid"`); `test_every_attribute_is_a_field_of_the_person_and_of_the_patient` |
| Numbers | The numbers a person is drawn from are in the country file `distribution.file` under `distribution.key`, with their sources there. `form: by_sex` is a table `{M: {level: weight}, F: {...}}` and needs no drawing code. `form: own_code` names the function that draws under `sampled_by` (`<module>:<function>`), following the draw-verb rule of the naming spec. `min_age` with `level_below_min_age`: a younger person gets that level and nothing is drawn. `fallback` is drawn when a country file has no table. | `population.attributes.sample_category()`, `category_probabilities()` | `check_person_attributes` (the function exists; a country table draws only declared levels); `test_a_by_sex_attribute_is_drawn_as_its_declaration_says` |
| Change over time | `change_over_time.kind` is `fixed`, `yearly` (a pattern of the longitudinal module, its file under `written_at`) or `on_event`. The description says what a reader of the record sees. | — | load check |
| Chronic code of a level | A level that puts a chronic code on the problem list states it under `derived_conditions` (`{level, icd_code}`). The population module reads the code from there. | `person_attributes.derived_icd_code()` | `test_a_level_brings_its_chronic_code_and_the_names_that_test_it` |
| Condition names | A level condition is `{name, level}` and is named `<id>_<level>`, a final `_status` of the id left out (`smoking_current`). A number condition is `{name, threshold, holds_when}`: `threshold` is a key of `clinical_course/reference_data/condition_thresholds.yaml`, `holds_when` is `at_or_above` or `below` (a value of 0 is unknown and is not below). A name is declared by one attribute. The names are evaluated on a person record and are part of the person vocabulary, so severity modifiers, archetype modifiers, complication risk factors and every `risk_factors` list may write them. The kind of the name in the registry is the attribute id. | `person_attributes.attribute_condition_evaluators()`, read by `modifier_conditions.build_severity_modifier_registry()` | load check; `test_the_condition_names_are_registered_from_the_declarations` |
| `by` tables | An attribute with levels may be named by a `by` entry of a `risk_factors` list. Nothing else is registered for it. | `person_attributes.attribute_level_readers()` → `risk_factors.PERSON_CATEGORIES` | `test_a_by_table_may_name_every_attribute_with_levels` |
| Acting | `acts_on` is not empty. A line is `{decision_point, through, description}`, with `read_in` (the code file) for `own_table`. The decision point is a name of `DECISION_POINTS`. | `simulator.attribute_check.check_person_attributes()` | load check; `test_an_attribute_without_a_decision_point_does_not_load`, `test_an_acts_on_line_no_file_backs_is_a_fault`, `test_the_shipped_declarations_hold` |
| Export | `exported_as` lists `<file>: <what is written>`; the file exists and names the field. | `check_person_attributes()` | `test_the_shipped_declarations_hold` |
| Effect | `effect_indicators` lists `{measure, icd_code, description, expected}`. The measures are a closed list: `chronic_condition_share` (share of patients with a chronic code of that prefix), `encounters_per_1000_patients` (visits and stays whose diagnosis starts with the code), `severe_share` (share of graded visits and stays that are severe), `facility_discharge_share` (share of the inpatient stays of survivors that end somewhere other than home). A cohort holds the people who came to the hospital, so a share is among patients, not residents. | `simulator.attribute_check.cohort_indicators()`; `clinosim check-attributes --cohort <dir> [--attribute <id>] [--min-age N] [--max-age N]` | `test_the_cohort_indicators_count_per_level`, `test_the_command_checks_and_prints` |
| Planned names | A condition name that is accepted and never holds (`planned`) is a debt: a disease file names something no attribute or finding stands behind. The number of planned names of the person vocabulary (28) and of the stay vocabulary (104) may only fall. | `modifier_conditions.RESERVED_INTRINSIC_CONDITIONS` | `test_the_number_of_planned_condition_names_only_falls` |
| This document | The table of §2 is generated from the declarations. | — | `test_the_specification_lists_every_declared_attribute` |

## 4. How to

The guide [`docs/clinical/person-attributes.md`](../clinical/person-attributes.md) has the templates. In short:

- **Make a declared attribute act on a disease.** Write its condition name, or a `by` table, in the list of the decision point ([`decision-points-spec.md`](decision-points-spec.md) §4), with the source. If the attribute did not act at that decision point before, add the line under `acts_on`. Run `clinosim check-attributes`.
- **Add a condition name to a declared attribute.** Add it under `conditions`. No code.
- **Add an attribute.** (1) Write the impact table in the attribute's issue and have it reviewed: for each decision point, which file gets which line, the source, and the indicator; and where the attribute deliberately does not act. (2) Add the field to `PersonRecord` and `PatientProfile` (a change of the exported record: it needs the schema version and the approval the configuration spec states). (3) Write the declaration and the country tables. A table by sex needs no drawing code; another form needs a `sample_<what>` function and its place in the draw order of `population.engine._generate_member` (a new draw shifts the random stream of the people after it; say so in the PR). (4) Write the lines at the decision points. (5) Export it. (6) Run `clinosim check-attributes --cohort` and put the numbers in the PR.

## 5. Prohibited patterns

- An attribute that is drawn and exported and listed at no decision point.
- A condition name of an attribute registered in code instead of the declaration.
- A level, a chronic code of a level or a minimum age written in code as well as in the declaration.
- The numbers of a country in the declaration instead of the country file.
- An `acts_on` line written before the YAML line that backs it.

## 6. Gaps

| Gap | Tracked by |
|---|---|
| `bmi`, `occupation` and `marital_status` are drawn by code of their own (`form: own_code`); a distribution by age band, or conditional on another attribute or a chronic condition, is not a declared form yet. | #5357 |
| The conditions `obesity` and `malnutrition` apply the adult limits to children: most children with a normal BMI for age are below 18.5. | #5402 |
| The value of `bmi` that the conditions read is the one drawn at creation; the yearly value lives in the snapshot of each year and is read only by the yearly onset. | #5404 |
| Japan's `demographics.yaml` has no `physiology.bmi` table: the mean and spread of Japanese adults are defaults in `population/_population_thresholds.py`. | #5403 |
| `alcohol_use` has no condition name of its own; it acts through the alcohol-dependence code of its `heavy` level. `health_literacy`, the family history and the Japanese care level are not declared: they are not read by a decision point. | #5357 (stage 1) |
| The progression of a chronic condition's stage reads `smoking_status` (`population/aging.py`, `requires_smoking_in`) and is not a registered decision point. | #5357 |
| `own_table` lines are checked by the presence of the field name in the code file, not by which table is read. | #5357 |
