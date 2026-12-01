---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 1. Determinism and random draws"
section_ja: "## 1. 決定性と乱数"
kind: row
---

## en

| `clinosim/seeding.py` `ketoacidosis_transition_seed(encounter_id, day)` | The seed of the staff draw of the first basal insulin dose of a ketoacidosis transition on the discharge day, charted with the transition because no day-loop MAR call charts that day (Issue #4402); the stay's own stream is not read. |

## ja

| `clinosim/seeding.py` `ketoacidosis_transition_seed(encounter_id, day)` | 退院日のケトアシドーシスの切り替えで記録する基礎インスリン初回投与の職員の抽選の seed。その日の投与は日ごとのループが記録しないため、切り替えとともに記録する (Issue #4402)。入院の乱数列は読まない。 |
