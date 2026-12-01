---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| The "in-progress" ClinicalImpression of a stay still open at the snapshot is the last impression that exists (Issue #4388, AD-32): the snapshot day's, not the planned last day, which the snapshot cut removes. Without a snapshot the planned last day keeps the flag; every earlier day and every impression of a completed stay is `completed`. FHIR `ClinicalImpression.status` follows the record's flag. Fired counter `document.clinical_impression.in_progress_moved_to_snapshot_day` (an open stay whose planned last day lies after the snapshot). | `modules/document/engine.py::_clinical_impression_records` | `tests/unit/modules/document/test_open_stay_impression_in_progress_4388.py`, corpus scenarios `790_open_stay_course_cut` and `880_open_stay_icu_cut` |

## ja

| スナップショット時点で入院継続中の滞在の「in-progress」の ClinicalImpression は、存在する最後の評価である (Issue #4388、AD-32)。予定の最終日ではなく、スナップショット日の評価で、予定の最終日はスナップショットの切り取りで落ちる。スナップショットが無ければ予定の最終日が印を持つ。それ以前の日と、退院済みの滞在のすべての評価は `completed`。FHIR `ClinicalImpression.status` は記録の印に従う。発火カウンタ `document.clinical_impression.in_progress_moved_to_snapshot_day` (予定の最終日がスナップショットより後の継続中の滞在)。 | `modules/document/engine.py::_clinical_impression_records` | `tests/unit/modules/document/test_open_stay_impression_in_progress_4388.py`、コーパスシナリオ `790_open_stay_course_cut` と `880_open_stay_icu_cut` |
