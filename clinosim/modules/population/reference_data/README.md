# How to read the population files

These files hold reference tables used when people are created and charted. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

| File | What it sets |
|---|---|
| `anthropometric_reference.yaml` | Child growth-chart medians by age and sex (US and Japan), spread around them, plausibility limits and visit-to-visit noise for height, weight, BMI and head circumference. Heights and head circumferences are in cm, weights in kg. |
| `condition_mutex.yaml` | Diagnosis codes that cannot both be present, and the vague diabetes code that is hidden when a specific one is present. Codes are ICD-10 prefixes. |

Edit as text. Keep the `metadata.sources` of a growth table in step with the numbers. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/population/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
