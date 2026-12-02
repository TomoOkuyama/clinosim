---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| An order of a drug that reverses another (`medication_effect_reversal.yaml`: warfarin by prothrombin complex concentrate or vitamin K, Issue #4306) leaves the reversed drug no effect on lab values from the day after the order's stay day (an order dated before the admission date counts as day 0), so the PT-INR of the order day is the pre-treatment value and the next day's is the off-warfarin value; a later course of the drug rises again over its onset. | `observation/engine.py` (`medication_effect_reversal_drugs`, `_effect_course`, `medication_effect_share`, `medications_in_effect`), `physiology/engine.py::medication_flags_from_context` | `tests/unit/observation/test_reversal_ends_warfarin_effect_4306.py` |

## ja

| 他の薬の作用を中和する薬のオーダー (`medication_effect_reversal.yaml`: ワルファリンはプロトロンビン複合体製剤またはビタミン K、Issue #4306) があると、中和された薬はオーダーの入院日の翌日から検査値に作用しない (入院日より前の日付のオーダーは 0 日目とする)。オーダー日の PT-INR は投与前の値、翌日はワルファリンのない値になる。その薬を後に再開すると、作用は発現の期間で再び上がる。 | `observation/engine.py` (`medication_effect_reversal_drugs`、`_effect_course`、`medication_effect_share`、`medications_in_effect`)、`physiology/engine.py::medication_flags_from_context` | `tests/unit/observation/test_reversal_ends_warfarin_effect_4306.py` |
