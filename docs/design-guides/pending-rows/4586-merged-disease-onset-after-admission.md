---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A new-disease event merged into a stay as an in-hospital diagnosis (the patient is already admitted, or the new stay overlaps an existing one) is not dated before that stay's admission (Issue #4586): its onset (`onset_datetime` of the `complications_occurred` entry and of the `working_diagnoses` entry, which FHIR exports as the secondary Condition's `onsetDateTime`) is the later of the event time and the admission time, and `onset_day` is counted from it. The time handed to the merge can precede the admission (the discarded stay's own admission earlier the same day, or a readmission date days before a later stay). | `simulator/_dispatch.py::_merge_disease_into_active_encounter` | `tests/unit/simulator/test_onset_after_admission_4586.py` |

## ja

| 新規疾患イベントを入院中の診断として既存の入院へ統合する場合（患者がすでに入院中、または新しい入院が既存の入院と重なる場合）、その疾患をその入院の入院時刻より前の日時にしない（Issue #4586）。発症（`complications_occurred` の項目と `working_diagnoses` の項目の `onset_datetime`。FHIR では副次 Condition の `onsetDateTime` として出力）はイベント時刻と入院時刻の遅い方とし、`onset_day` はそこから数える。統合に渡される時刻は入院時刻より前になりうる（同じ日のより早い時刻に置かれた破棄側の入院の入院時刻や、後の入院より数日前の再入院日）。 | `simulator/_dispatch.py::_merge_disease_into_active_encounter` | `tests/unit/simulator/test_onset_after_admission_4586.py` |
