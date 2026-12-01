---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| A stay of an unknown condition is cut at the snapshot as a known disease's is (Issue #4345): when its planned discharge (the admission plus the target length) is after the snapshot day, the encounter is in progress with no discharge, the orders, vital signs, laboratory results and administrations after the snapshot day are not kept, and, after the post-encounter stage, `hai.cut_at_snapshot` and `cut_open_stay_course_at_snapshot` run on the record, the same functions at the same point as for a known disease. Fired counter `simulator.snapshot.unknown_condition_open_stay`. | `simulator/unknown_condition.py::_simulate_unknown_condition`, `simulator/encounter_setup.py::snapshot_end_of_day` | `tests/unit/simulator/test_open_unknown_condition_stay_cut_4345.py`, corpus scenario `1000_open_unknown_condition_stay_cut` |

## ja

| 原因不明の状態の滞在も、既知疾患の滞在と同じくスナップショットで切る (Issue #4345): 退院予定 (入院日に目標在院日数を足した日) がスナップショット日より後なら、入院は継続中で退院なしとし、スナップショット日より後のオーダー・バイタルサイン・検査結果・投与は残さない。受診後ステージの後で `hai.cut_at_snapshot` と `cut_open_stay_course_at_snapshot` をレコードに適用する (既知疾患と同じ関数を同じ位置で呼ぶ)。発火カウンタ `simulator.snapshot.unknown_condition_open_stay`。 | `simulator/unknown_condition.py::_simulate_unknown_condition`, `simulator/encounter_setup.py::snapshot_end_of_day` | `tests/unit/simulator/test_open_unknown_condition_stay_cut_4345.py`、コーパスのシナリオ `1000_open_unknown_condition_stay_cut` |
