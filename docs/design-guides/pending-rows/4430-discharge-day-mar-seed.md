---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 1. Determinism and random draws"
section_ja: "## 1. 決定性と乱数"
kind: row
---

## en

| `clinosim/seeding.py` `discharge_day_mar_seed(encounter_id)` | The seed of the staff draw of the medication administrations of the discharge day, charted after the day loop up to the discharge time (Issue #4430; it replaces the seed of the first basal insulin dose of a ketoacidosis transition on that day, Issue #4402); the stay's own stream is not read. |

## ja

| `clinosim/seeding.py` `discharge_day_mar_seed(encounter_id)` | 退院日の投与記録の職員の抽選の seed。退院日の投与は日ごとのループのあとに退院時刻まで記録する (Issue #4430。その日のケトアシドーシスの切り替えでの基礎インスリン初回投与の seed (Issue #4402) に代わる)。入院の乱数列は読まない。 |
