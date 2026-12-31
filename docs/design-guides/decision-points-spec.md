# Decision points — specification

Status: **normative**. Every change that adds a place where an attribute of a person changes what happens to that person (falling ill, how severe, which course, where the person is discharged to), or that changes how such a place reads its risk factors, follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`decision-points-spec.ja.md`](decision-points-spec.ja.md).

Related specs, linked rather than restated:
- The names a condition may use and how a name is added: [`condition-vocabulary-spec.md`](condition-vocabulary-spec.md).
- The spelling of keys and names (`risk_factors`, `multiplier`, snake_case, comparisons): [`naming-spec.md`](naming-spec.md) §3 and §4.
- How a reference YAML is loaded and checked: [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md) §2.
- Fired counters, which draw no random number: [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md).

## 1. Principles

1. **One list.** A decision point is a place where the simulation decides what happens to a person and an attribute of that person can change the odds. Every decision point is an entry of one list (`clinosim/modules/clinical_course/decision_points.py`, `DECISION_POINTS`): its name, what it decides, the code that decides, what a condition is evaluated on, the file and key a contributor edits, what it reads, and whether it rescales.
2. **Knowledge is YAML.** At a decision point that reads `risk_factors` or a condition list, a new risk factor is one line of YAML and no code. A decision point that reads tables of its own needs code for a new kind of factor; those are listed in §6 until they are moved.
3. **One vocabulary.** A condition is a name of the condition vocabularies. A decision point does not define names of its own.
4. **A wrong line stops the run.** An unknown condition, a condition that is not evaluated yet, an unknown attribute or an unknown level stops the run before anything is drawn, with the file and the key path.
5. **The effect on the overall rate is stated.** Each decision point says whether a factor only moves risk between people (the decision divides by what the factors are expected to multiply to) or also raises the overall rate.
6. **Every rule has a guard.** Each rule names the test that enforces it; a rule without one is listed in §6.

## 2. The decision points

In the order a person meets them. "Reads": `risk_factors` is the list of §3; `conditions` is a list of the condition vocabulary under the key the disease protocols already use; `own_tables` is a table or weights of the decision point's own.

<!-- BEGIN DECISION POINTS -->
| Name | Decides | Decided by | Evaluated on | Written at | Reads | Rescaling |
|---|---|---|---|---|---|---|
| `chronic_prevalence` | which chronic conditions a person has when the population is created | `clinosim.modules.population.engine:_sample_chronic_conditions` | age, sex, BMI class, smoking status and the conditions already drawn | `clinosim/locale/<country>/demographics.yaml: chronic_prevalence, comorbidity_correlations, lifestyle_risk_multipliers` | `own_tables` | divides by the expected product of the multipliers for the age and sex |
| `chronic_onset` | whether a chronic condition, a complication of one or a step of its treatment starts in a year | `clinosim.modules.longitudinal.patterns.event:step` | the person in the year of the draw: the record, the age and the latent values (HbA1c, blood pressure, ...) | `clinosim/locale/shared/longitudinal/<kind>/<event>.yaml: risk_factors` | `risk_factors` | none: a factor raises the overall rate |
| `acute_incidence` | whether an acute disease or an injury starts in a month | `clinosim.modules.population.engine:_disease_event` | one person record | `clinosim/locale/<country>/demographics.yaml: disease_incidence.<disease>.risk_factors` | `risk_factors` | a line with keeps_overall_rate is divided by its mean over the people of the same age band and sex; any other line raises the overall rate |
| `care_seeking` | whether an onset brings the person to the hospital | `clinosim.modules.population.engine:_disease_event` | the severity drawn for the onset, the person's care-seeking threshold and age | `clinosim/locale/<country>/demographics.yaml: care_seeking, disease_incidence.<disease>.hospitalization_threshold_modifier` | `own_tables` | none: a factor raises the overall rate |
| `severity` | how severe an onset is | `clinosim.modules.disease.severity:sample_severity` | one person record | `clinosim/modules/disease/reference_data/<disease>.yaml: severity.modifiers[].condition` | `conditions` | the conditions read from the person's history are centred on their measured share |
| `course_archetype` | which course a stay follows (smooth recovery, slow response, deterioration, ...) | `clinosim.modules.clinical_course.engine:sample_archetype` | the physiological profile, the patient and the day of the admission | `clinosim/modules/disease/reference_data/<disease>.yaml: archetype_modifiers[].condition` | `conditions` | the conditions the record decides at admission are centred on their expected share |
| `complication` | whether a complication starts on a day of a stay | `clinosim.modules.clinical_course.engine:_evaluate_risk_condition` | the state of the day, the patient, the day of the stay, the severity and the stay so far | `clinosim/modules/disease/reference_data/<disease>.yaml: complications[].risk_factors[].condition` | `conditions` | the conditions read from the person's history are centred on their measured share |
| `in_hospital_mortality` | whether a patient dies on a day of a stay | `clinosim.simulator.discharge_gate:_evaluate_mortality` | age, the worst consciousness and oxygenation of the stay, the disease's mortality rate | `clinosim/simulator/reference_data/discharge_gate.yaml: mortality` | `own_tables` | divides the state multiplier by its average over the disease's severity mix |
| `discharge_destination` | whether a patient is discharged to a facility instead of home | `clinosim.simulator.discharge_gate:facility_discharge_probability` | age, the Barthel index at discharge and the marital status | `clinosim/locale/<country>/care_practice.yaml: discharge_facility` | `own_tables` | divides by the expected product of the weights of the age band |
| `readmission` | whether a discharged patient is readmitted within 30 days | `clinosim.simulator.discharge_gate:_evaluate_readmission` | age, the inflammation at discharge and whether a diagnosis was missed | `clinosim/simulator/reference_data/discharge_gate.yaml: readmission` | `own_tables` | none: a factor raises the overall rate |
| `community_mortality` | whether a person dies outside the hospital in a year | `clinosim.modules.population.mortality:annual_death_probability` | age, sex and the problem list (a mortality ratio per condition) | `clinosim/locale/shared/condition_mortality_smr.yaml` | `own_tables` | divides by the mean ratio of the people of the same age band and sex |
| `ed_visit_condition` | which condition an emergency visit that does not end in an admission is for | `clinosim.simulator.phases._ed_slot:_ed_condition_weight` | age, the month, the problem list and the occupation | `clinosim/locale/<country>/demographics.yaml: occupation_risk_multipliers; clinosim/modules/encounter/reference_data/<condition>.yaml` | `own_tables` | the weights of one visit are relative to each other; a condition that needs a chronic condition is divided by the share of residents who have it |
| `adl_ceiling` | the highest score an item of the Barthel index can reach during a stay | `clinosim.simulator.adl_ceiling:barthel_item_caps` | the stage of a chronic condition of the patient | `clinosim/simulator/reference_data/adl_functional_ceilings.yaml` | `own_tables` | not a draw |
<!-- END DECISION POINTS -->

## 3. The `risk_factors` list

| Rule | Canonical code | Guard |
|---|---|---|
| An entry has one of two forms. `{condition: <name>, multiplier: <number>}`: the multiplier applies to a person the condition holds for. `{by: <attribute>, multipliers: {<level>: <number>}, otherwise: <number>}`: one multiplier by the level of an attribute that has exactly one level per person; a level the table does not list takes `otherwise`, which is 1.0 when absent. An entry with both forms, with neither, or with a key of the other form stops the load. | `clinosim/modules/clinical_course/risk_factors.py` (`RiskFactor`) | `tests/unit/modules/clinical_course/test_risk_factors_5361.py` |
| A `condition` is a name of the person vocabulary that is evaluated on one person record (`copd`, `obesity`, `age >= 75`, `prior_stroke`). An unknown name, a retired spelling and a `planned` name (it would never hold) stop the load. A yes/no fact is a `condition`; the levels of one attribute with a multiplier each are one `by` entry. A decision point whose facts hold more than a person record may add forms of its own, stated in its row below. | `risk_factors.py` (`resolve_person_risk_condition`, `compile_risk_factors(resolve=...)`), `modifier_conditions.py` (`SEVERITY_MODIFIER_PREDICATES`) | `test_risk_factors_5361.py` |
| The attributes a `by` entry may name are `occupation` and `smoking_status` (`PERSON_CATEGORIES`). A level outside the levels the country declares (the working-age occupations of `occupation_distribution` and the occupations given by age; the smoking statuses of `lifestyle_distribution`) stops the load. | `risk_factors.py` (`PERSON_CATEGORIES`, `compile_risk_factors(levels=...)`), `clinosim/modules/population/engine.py` (`_risk_factor_levels`) | `tests/unit/modules/population/test_incidence_risk_factors_5361.py` |
| The multipliers of the entries that apply are multiplied in the order written. A condition is evaluated once per person and moment, whatever the number of lists that name it. | `risk_factors.py` (`RiskFactors.apply`) | `test_risk_factors_5361.py` |
| An entry may carry `source`, the publication the number was read from. An empty source says that none is stated; it is not filled with a guess. | `RiskFactor.source` | review |
| An entry may carry `keeps_overall_rate: true`. The line then moves the events towards the people it applies to and leaves the calibrated rate where it was: the decision point divides each person's rate by the mean product of such lines over the people the rate was calibrated on. At the monthly incidence those are the people of the same `age_rates` band and sex who can have the event that month, so the sum of the rates of every band and sex is unchanged; the mean is taken over the generated population each month, and nothing is drawn for it. In a band with very few people the mean follows those few people, so the line shows its effect in cohorts of a realistic size. A band where every product is 0 is left as it is. A decision point that cannot take such a mean (the yearly onset) stops the load when a line says so. | `risk_factors.py` (`RiskFactor.keeps_overall_rate`, `RiskFactors.rescaled_product`), `clinosim/modules/population/engine.py` (`_rescaling_means`, `_calibrated_monthly_rate`) | `test_risk_factors_5361.py`, `tests/unit/modules/population/test_incidence_rescaling_5361.py` |
| A list is compiled by `compile_risk_factors(<decision point>, ...)`, and the decision point named is one of §2 whose "Reads" is `risk_factors`. A decision point of §2 that reads `risk_factors` has such a call in the module of its owner. | `risk_factors.py` (`compile_risk_factors`), `decision_points.py` | `tests/unit/modules/clinical_course/test_decision_points_5361.py` |
| The table of §2 and `DECISION_POINTS` are equal, and every owner named exists. | `decision_points.py` | `test_decision_points_5361.py` |
| Each evaluation counts a fired counter, which draws nothing and is not output: `<decision point>.risk_factor.<kind>` once per person, moment and condition (with `.holds` when it holds), and `<decision point>.risk_factor.by_<attribute>.listed` when the person's level is in the table. | `clinosim/fired_counters.py::count` in `RiskFactors.apply` | `scripts/refactor-diff.sh` (counter table) |
| **Monthly incidence** (`acute_incidence`). The list is `disease_incidence.<disease>.risk_factors` of `clinosim/locale/<country>/demographics.yaml`. The monthly rate (age band, sex ratio, month) is multiplied by the list, then by 1.5 for a person hospitalised for the same disease before. A line raises the overall rate of the disease unless it says `keeps_overall_rate: true` (row above); a line for a common factor that does not say so is added together with a lower `age_rates` or with a recalibration. `risk_factors: []` says that the disease was considered and has none; a disease of the disease module without the key fails the completeness gate unless the allow-list gives the reason. A wrong line stops the run when the population is created. | `clinosim/modules/population/engine.py` (`incidence_risk_factors`, `_disease_event`) | `test_incidence_risk_factors_5361.py`, `tests/unit/modules/disease/test_disease_entry_completeness.py` |
| **Yearly onset** (`chronic_onset`). The list is `risk_factors` of an event file under `clinosim/locale/shared/longitudinal/` (`event/`: a diagnosis starts; `med/`: a step of a treatment starts). It is evaluated on the person in the year of the draw: `age` is the age in that year, the problem list is the one of that moment (an earlier event of the same year may have added a code, so nothing is kept between events), and every other attribute is read from the person record. Besides the names of the person vocabulary, a condition may compare a latent value of the same year: `"<latent> <op> <number>"` with `<=`, `>=`, `<` or `>` (`"hba1c > 9.0"`). A comparison on a latent the person does not have does not hold; a comparison on a latent no attribute produces stops the load. The yearly rate (the country's rate by age when it has one) is multiplied by every line that holds and limited to 0–1; a multiplier of 0.0 switches the event off for those people. The multipliers are not rescaled. A `by` entry is not read here and stops the load. | `clinosim/modules/longitudinal/patterns/event.py` (`EventSpec`, `OnsetFacts`, `resolve_onset_condition`), `clinosim/modules/longitudinal/loader.py` (`_check_latents_read`) | `tests/unit/modules/longitudinal/test_event_risk_factor_validation.py`, `tests/unit/longitudinal/test_risk_factor_named_condition.py` |
| The tables of a country are keyed by one kind of id: `lifestyle_risk_multipliers` by chronic codes (read when the chronic conditions are drawn), `occupation_risk_multipliers` by emergency-visit conditions (read by the emergency-visit draw). A disease id in either stops the test. | `clinosim/locale/<country>/demographics.yaml` | `test_incidence_risk_factors_5361.py` |

## 4. How to

**Add a risk factor to the incidence of a disease** (no code).

1. Open `clinosim/locale/<country>/demographics.yaml` and find the disease under `disease_incidence`.
2. Add a line to its `risk_factors`: `- {condition: ckd, multiplier: 1.8, source: "<publication>"}`, or for an attribute with levels `- {by: smoking_status, multipliers: {current: 2.0, former: 1.3}}`. The names a `condition` may use are those of [`condition-vocabulary-spec.md`](condition-vocabulary-spec.md) §2 (severity modifiers) that are not `planned`.
3. Decide what the line does to the overall rate (§3). When the published number is a relative risk between people and the `age_rates` are already calibrated to the whole population, add `keeps_overall_rate: true`: the rate of each age band and sex stays. Without it the line raises the overall rate: lower the `age_rates` of the disease accordingly, or measure the admissions per 1,000 people again and state both in the pull request.
4. Run `pytest tests/unit/modules/population tests/unit/modules/clinical_course -q`; a wrong name fails with the file and the key path.

**Add a risk factor to the yearly onset of a chronic condition** (no code). Open the event file under `clinosim/locale/shared/longitudinal/event/` and add a line to its `risk_factors`: `- {condition: ckd, multiplier: 1.5}` or `- {condition: "hba1c > 9.0", multiplier: 4.0}`. The line raises the overall rate of that onset (§3); state the yearly onsets before and after in the pull request. Run `pytest tests/unit/modules/longitudinal tests/unit/longitudinal -q`.

**Move a decision point to `risk_factors`.** Change its "Reads" in `DECISION_POINTS` and in §2, compile its list with `compile_risk_factors` in the module of its owner, move its tables to lists with the output unchanged (`scripts/refactor-diff.sh` and a cohort comparison), and remove its line from §6.

**Add a decision point.** Add it to `DECISION_POINTS` and to §2 (English and Japanese) in the pull request that adds the code. A decision that an attribute of a person can change, and that is not in the list, is a finding of review.

## 5. Prohibited patterns

- A new table of multipliers keyed by a code, an occupation or a habit next to a `risk_factors` list.
- A multiplier of a person attribute written as a constant in code.
- A table keyed by two kinds of id (chronic codes and disease ids).
- A condition evaluated by an `if` on the name outside the condition vocabularies.
- A `source` that was not read.

## 6. Gaps

| Gap | Where |
|---|---|
| Eight decision points read tables of their own (§2, "Reads" = `own_tables`): a new kind of factor there needs code. | #5357 |
| The yearly onset cannot divide by what its factors are expected to multiply to (the engine advances one person at a time and has no mean over the people of a year at hand): every line there raises the overall rate. | #5357 |
| No `risk_factors` line of the countries states a `source`. The lists were moved from tables whose comments name organisations for a whole table. | `clinosim/locale/<country>/demographics.yaml` |
| The 1.5 for an earlier hospitalisation for the same disease is a constant in code, not a line of a list. | `PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER` |
| The decisions of preventive care, follow-up visits and prescription fills are not reviewed and not in §2. | #5357 |
| The levels of a `by` attribute come from the country tables that draw it; an attribute has no declaration of its own. | #5362 |
