---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 1. Determinism and random draws"
section_ja: "## 1. 決定性と乱数"
kind: row
---

## en

| `clinosim/seeding.py` `post_dialysis_mar_seed(encounter_id, day)` | The seed of the staff draw of the supplemental doses charted after a hemodialysis session of the stay (Issue #4657); the stay's own stream is not read. |

## ja

| `clinosim/seeding.py` `post_dialysis_mar_seed(encounter_id, day)` | 入院中の血液透析のあとに記録する追加投与の職員の抽選の seed (Issue #4657)。入院の乱数列は読まない。 |
