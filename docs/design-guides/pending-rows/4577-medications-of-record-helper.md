---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/patient/medication_timeline.py` `medications_of_record(record)` / `with_medications(patient, medications)` | The home medications a record's encounter began with (the record's `home_medications_at_admission`, else `medications_on` at the start of its first encounter), which the CIF writer writes as the record's `patient.current_medications` and the monitoring enricher reads; and the patient with a given medication list (the same object when it is the current one, else a copy), for a reader that takes a patient (Issue #4577). |

## ja

| `clinosim/modules/patient/medication_timeline.py` `medications_of_record(record)` / `with_medications(patient, medications)` | 記録の encounter 開始時の常用薬(記録の `home_medications_at_admission`、無ければ最初の encounter 開始時点の `medications_on`)。CIF writer が記録の `patient.current_medications` として書き、モニタリング enricher が読む。および指定の薬リストを持つ患者(現在のリストと同じなら同じオブジェクト、違えばコピー)。患者を受け取る処理のため(Issue #4577)。 |
