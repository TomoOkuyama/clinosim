# Person attributes: adding one, and making one act

Japanese: [`person-attributes.ja.md`](person-attributes.ja.md). Index: [`README.md`](README.md). The rules behind this page: [`docs/design-guides/person-attributes-spec.md`](../design-guides/person-attributes-spec.md).

An attribute of a person is something the simulator knows about a resident before any illness: smoking status, alcohol use, body mass index, occupation, marital status. An attribute matters only where a decision of the simulation reads it. This page shows the three things a contributor does, from the one that needs no code to the one that needs a developer.

Each attribute has one file, `clinosim/modules/clinical_course/reference_data/person_attributes/<id>.yaml`. Open `smoking_status.yaml` next to this page: it is the worked example.

## Before you start: one command

```bash
clinosim check-attributes
```

It lists every declared attribute with the decision points it acts at and the condition names it gives, and prints `FAIL` with the file and the key for anything that does not hold. Run it after every edit described here.

## 1. Make an attribute act on a disease (no code)

You know from a source that an attribute changes how often a disease occurs, how severe it is, or which complications follow. You write one line where that decision is made.

1. Find the name to write. `clinosim check-attributes` prints the condition names of each attribute (`smoking_current`, `obesity`, `malnutrition`, `alcohol_dependence`). An attribute with levels can also be used as a whole in a `by` table (one multiplier per level).
2. Write the line in the list of the decision point. The decision points and their files are listed in [`decision-points-spec.md`](../design-guides/decision-points-spec.md) §2.

   How often a disease starts, in `clinosim/locale/<country>/demographics.yaml`:

   ```yaml
   disease_incidence:
     bacterial_pneumonia:
       risk_factors:
         - {condition: obesity, multiplier: 1.3, source: "<the source you read and the figure>"}
         - by: smoking_status
           multipliers: {current: 2.0, former: 1.3}
           source: "<the source you read and the figure>"
   ```

   How severe it is, in the disease file `clinosim/modules/disease/reference_data/<disease>.yaml`:

   ```yaml
   severity:
     modifiers:
       - {condition: smoking_current, severe_multiplier: 1.5}
   ```

3. If the attribute did not act at that decision point before, add a line under `acts_on` of its declaration:

   ```yaml
   acts_on:
     - decision_point: severity
       through: condition      # or: by
       description: "smoking_current in severity.modifiers of a disease file."
   ```

4. Run `clinosim check-attributes`. Then look at the effect (section 4).

A line raises the overall number of cases unless it says otherwise. To move the cases towards the people the line applies to and keep the total, add `keeps_overall_rate: true` to a line of `disease_incidence` ([`decision-points-spec.md`](../design-guides/decision-points-spec.md) §3).

## 2. Give an attribute a new condition name (no code)

The name you need does not exist yet, for example heavy drinking as a condition of its own.

A level of an attribute with levels: the name is the attribute id and the level (a final `_status` of the id is left out).

```yaml
conditions:
  - {name: alcohol_use_heavy, level: heavy}
```

A limit on a number: put the limit in `clinosim/modules/clinical_course/reference_data/condition_thresholds.yaml` and name its key.

```yaml
conditions:
  - {name: obesity, threshold: obesity_bmi_from, holds_when: at_or_above}   # or: below
```

The name can then be written in every list of section 1. A name that no list uses is allowed; an `acts_on` line that no list backs is not.

## 3. Add an attribute (needs a developer for two steps)

1. **Plan first.** In the attribute's issue, write for each decision point (how often a chronic disease is present, yearly onset, monthly incidence, care seeking, severity, course, complications, death in hospital, discharge destination, readmission, death in the community, emergency visits, the ADL ceiling) which file gets which line, the source you read, and the number that will show the effect. Say where the attribute deliberately does not act. The plan is reviewed before anything is written.
2. **The field** (developer). The value needs a field on the person record and on the patient, which changes the exported record.
3. **The declaration.** Copy the template below to `<id>.yaml` and fill it in. Put the numbers of each country in that country's `demographics.yaml` with their source; a table by sex needs no code.
4. **A draw of another shape** (developer). A distribution by age band, or one that depends on another attribute or a disease, needs a drawing function, named under `sampled_by`.
5. **The lines** at the decision points, as in section 1.
6. **The effect**, as in section 4, in the pull request.

```yaml
# What it is: <one sentence a clinician understands>
# Affects: <what changes in generated records>
# Read by: clinosim/modules/clinical_course/person_attributes.py (load_person_attributes); checked by
#   `clinosim check-attributes`.
# How to edit: Text edit only. Keep every key.
# Units: <units of the numbers in this file, or none>
# Source: <what you read for this file; the numbers of a country are cited in the country file>
# Terms: <abbreviations a reader may not know>

metadata:
  kind: reference
  name: person_attribute_<id>
  source: clinosim

id: <id>                       # lower-case words joined by _, the file name
description: <what it is>
field: <id>                    # the field of the person record
value_type: category           # or: number (then give unit: instead of levels:)
levels:
  <level>: <plain explanation>
  <level>: <plain explanation>

distribution:
  form: by_sex                 # a table {M: {level: share}, F: {...}} in the country file
  file: demographics.yaml
  key: <key of the table>
  varies_by: [sex]
  min_age: 20                  # optional: a younger person gets the level below and nothing is drawn
  level_below_min_age: <level>

change_over_time:
  kind: fixed                  # or: yearly (name the longitudinal file under written_at), on_event
  description: <what a reader of the record sees over the years>

derived_conditions: []         # optional: {level: <level>, icd_code: <code>} puts the code on the problem list
conditions:
  - {name: <id>_<level>, level: <level>}

acts_on:                       # at least one line; each must be backed by a line in a file
  - decision_point: <name from the decision-points list>
    through: condition         # condition | by | own_table (own_table also needs read_in: <code file>)
    description: <where the line is and what it says>

exported_as:
  - "<file>: <what is written>"

effect_indicators:             # what `clinosim check-attributes --cohort` prints per level
  - measure: chronic_condition_share      # or encounters_per_1000_patients, severe_share, facility_discharge_share
    icd_code: <code prefix>
    description: <what the number is>
    expected: <what a reader should see>
```

## 4. See the effect

Generate a cohort and print the declared indicators per level:

```bash
clinosim simulate --country US -p 20000 -s 42 --start 2025-01-01 --end 2025-12-31 --format cif -o ./out
clinosim check-attributes --cohort ./out --attribute smoking_status
```

```text
smoking_status in out
  chronic_condition_share[J44]: Share of patients with COPD on the problem list. Expected: current above former above never.
  never: patients=...  chronic_condition_share[J44]=...  encounters_per_1000_patients[J44]=...
  former: ...
  current: ...
```

Two things to keep in mind when you read the numbers. A cohort holds the people who came to the hospital in the period, so a share is among patients, not among all residents. And levels differ in age (retired people, widowed people): compare within an age range with `--min-age` and `--max-age`.

## 5. Propose a decision point

If no decision point fits (for example, whether a patient keeps a follow-up appointment), open an issue that says what is decided, on which facts, and which attributes should be able to change it. A decision point is added by a developer to the list in `clinosim/modules/clinical_course/decision_points.py` and to [`decision-points-spec.md`](../design-guides/decision-points-spec.md); from then on its risk factors are YAML.
