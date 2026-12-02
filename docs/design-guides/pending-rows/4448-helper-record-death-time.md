---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/terminal_course.py` `record_death_time(record)` | The time of the death a record's stay ended in, for an enricher that runs after the stay: `patient.death_datetime` of a record marked `deceased`, else None (Issue #4448). |

## ja

| `clinosim/modules/clinical_course/terminal_course.py` `record_death_time(record)` | 入院の後に動く enricher のための、記録の入院が終わった死亡の時刻: `deceased` の記録の `patient.death_datetime`、それ以外は None (Issue #4448)。 |
