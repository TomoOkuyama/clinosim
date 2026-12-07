---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| A delivery stay is cut at the snapshot as a known disease's and an unknown condition's stay are (Issue #4631): when its planned discharge (the delivery plus the length of stay) is after the snapshot day, the mother's and the newborn's encounters are in progress with no discharge or discharge disposition, the mother's discharge prescription is not issued, the orders, vital signs, laboratory results, administrations, assessments and procedures after the snapshot day are not kept, and, after the post-encounter stage, `hai.cut_at_snapshot` and `cut_open_stay_course_at_snapshot` run on each record. Fired counter `simulator.snapshot.delivery_open_stay`. | `simulator/perinatal.py::_delivery_stay_cut_at`, `simulator/perinatal.py::_open_delivery_stay` | `tests/unit/simulator/test_open_delivery_stay_cut_4631.py` |

## ja

| 分娩の滞在も、既知疾患・原因不明の状態の滞在と同じくスナップショットで切る (Issue #4631): 退院予定 (分娩に在院日数を足した日) がスナップショット日より後なら、母と新生児の受診は継続中で退院も退院先も持たず、母の退院処方は発行せず、スナップショット日より後のオーダー・バイタルサイン・検査結果・投与・評価・処置は残さない。受診後ステージの後で、各レコードに `hai.cut_at_snapshot` と `cut_open_stay_course_at_snapshot` を適用する。発火カウンタ `simulator.snapshot.delivery_open_stay`。 | `simulator/perinatal.py::_delivery_stay_cut_at`, `simulator/perinatal.py::_open_delivery_stay` | `tests/unit/simulator/test_open_delivery_stay_cut_4631.py` |
