# Longitudinal attribute catalog

One yaml per clinical attribute. Each file carries the common frontmatter (`attribute_id`, `pattern`, `depends_on`, `clinical_scope`) plus the pattern-specific body. See the full design at `docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md` for schema details.

`clinosim/modules/longitudinal/loader.py` loads every `*.yaml` under this directory recursively (`rglob`). Current contents (64 files; patterns: 4 `ar1`, 19 `markov`, 41 `event`):

- `hba1c_trajectory.yaml` — AR(1) HbA1c latent for E11 / E10 adults
- `labs/` (1) — LDL trajectory
- `vitals/` (1) — SBP trajectory
- `anthropometry/` (1) — BMI drift
- `stage/` (19) — Markov stage transitions (CKD, COPD, heart failure, ischemic heart disease, atrial fibrillation, dementia, Parkinson, MS, liver fibrosis / alcoholic liver disease, stroke sequelae, cancer stages)
- `event/` (35) — event-firing attributes: chronic-disease onset (`*_onset.yaml`) and DM complication onset (nephropathy / neuropathy / retinopathy)
- `med/` (6) — treatment escalation (DM: insulin / SGLT2i; HTN: third / fourth agent; lipids: the high-intensity statin switch and the ezetimibe add-on are retired at rate 0 — statins are stepped up and ezetimibe added on the measured LDL by `modules/metabolic/statin_monitoring.py`)

## How to read these files

Every file here describes one thing that changes in a person from year to year (a disease stage, a lab value, a new diagnosis, a drug added). The simulator walks each person forward one year at a time and applies every file whose conditions the person meets. All files share the same top keys; the YAML headers of the individual files only say what is specific to that file.

Common keys (all files):

| Key | Meaning |
|---|---|
| `attribute_id` | Unique name of this attribute inside the simulator. |
| `pattern` | Which kind of file this is: `ar1`, `markov` or `event` (see below). |
| `depends_on` | Other attributes that must be computed first (for example `hba1c`). Empty = none. |
| `clinical_scope` | Who the file applies to: `requires_chronic_codes` (the person must carry one of these ICD-10 codes; a code such as `E11` also covers `E11.9`), `requires_age_band` (`[low, high]` age in years), `requires_sex` (`M` or `F`). |
| `narrative_label` | Name shown in generated narratives, in English and Japanese (`en`, `ja`). |
| `source` | The literature or guideline the numbers come from. |

`pattern: ar1` (a continuous value such as HbA1c, LDL, systolic blood pressure or BMI): next year's value is `phi` times this year's distance from `mean_reversion_target`, plus a random change with standard deviation `sigma`; `clamp` is the hard lower and upper limit; `initial` gives the starting value (a lognormal: `mu` and `sigma` on the natural-log scale). "AR(1)" means autoregressive of order 1 (only last year matters).

`pattern: markov` (a disease stage): `states` lists the stages from mildest to most severe; `initial_distribution` is the share of people who start in each stage (adds up to 1.0); `new_case_states` (optional) lists the stages in which a disease that begins during the run may start; `transitions` gives, for each stage, the chance per year of moving to a stage. A stage with `{}` is terminal. `initial_distribution_by_age` overrides the starting mix for an age range. `icd_base` is the ICD-10 code the stage belongs to.

`pattern: event` (something that happens once, such as a new diagnosis or a drug being added): `event_name` names it; `emits_icd` is the diagnosis it adds; `emits_meds` / `removes_meds` are drugs added to or taken off the medication list; `base_annual_rate` is the chance per year; `base_rate_by_age_band` replaces it by age (`min_age` to `max_age`, `rate`); `risk_factors` lists the conditions that multiply the rate: each line is `{condition: <name>, multiplier: <number>}`, where the condition is a name of the person vocabulary (`diabetes`, `heart_failure`, `age >= 75`) or a comparison on a tracked value of the same year (`"hba1c > 9.0"`, `"sbp <= 140.0"`); a line `{by: <attribute>, multipliers_from: lifestyle_risk_multipliers.<attribute>, keeps_overall_rate: true}` moves the event towards a level of an attribute (heavy drinkers) without changing how many people get it, and takes the number from each country's `demographics.yaml`; a multiplier of 0.0 blocks the event for the people the condition holds for (rules: `docs/design-guides/decision-points-spec.md` §3); `one_shot: true` means it can fire only once per person; `fire_marker` is the label recorded when it fires; `latent_effect` shifts a tracked value after the event (`delta`, in that value's own unit).

Units: rates and probabilities are per person per year, between 0.0 and 1.0.
