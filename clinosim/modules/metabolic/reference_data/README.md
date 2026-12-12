# How to read the metabolic files

These files set rules about blood sugar, blood fats and body weight: how often an obesity diagnosis is recorded, when the treatment of diabetic ketoacidosis ends, and how blood fats are monitored and statin doses stepped up. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

## Shared conventions

| Item | Meaning |
|---|---|
| `countries` with `US` and `JP` | The rule differs by country; each country has its own block, and a block is read only for patients of that country. |
| `value_set` | A named group of diagnoses (for example `clinical_ascvd`); a rule applies when the patient has a diagnosis of the group. Rules are tried in order and the first match wins; the rule without a `value_set` is the fallback. |
| Doses in mg, lab values in mg/dL, durations in days | Units are stated in the header of each file. |

## Files

| File | What it sets |
|---|---|
| `e66_coding_rates.yaml` | How often overweight / obesity (E66) is recorded for a measured BMI. |
| `ketoacidosis_resolution.yaml` | When the insulin drip of ketoacidosis ends. |
| `statin_monitoring.yaml` | Lipid re-checks, statin steps and the ezetimibe add-on. |

## Editing

Edit as text. Quote the guideline or label for every number you change. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/metabolic/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
