---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A patient on maintenance dialysis (`PatientProfile.maintenance_dialysis`, the marker of Issue #4644) takes the label's hemodialysis row of a renally dosed antibiotic instead of a clearance band (Issue #4646): the dose, the interval and, where the label states one, the supplemental dose after each hemodialysis session, at placement, at the daily renal review and for the antibiotics of a stay's infections (one rule, `_apply_band`). The rows are data (`renal_antibiotic_dosing.yaml`, `hemodialysis:` of a country rule or of a column), each quoted from the label read (openFDA, PMDA); a drug and country whose label states no hemodialysis dose keeps its lowest band, as at a clearance of 0. The supplemental dose is stated in the order's intent and, for a stay with hemodialysis sessions, charted after each of them (Issue #4657). An oral band drug (discharge item, admission order of a home drug, outpatient visit) is decided at the lowest band, since no oral label read states a hemodialysis dose (`oral_band_decision(..., dialysis=True)`). Counted `renal.antibiotic_dose.dialysis.hemodialysis_row` and `.lowest_band`. Draws nothing. | `renal/renal_antibiotic_dose.py::_apply_band`, `renal/renal_antibiotic_dose.py::on_maintenance_dialysis`, `renal/renal_antibiotic_dose.py::oral_band_decision`; data `modules/renal/reference_data/renal_antibiotic_dosing.yaml` | `tests/unit/modules/renal/test_hemodialysis_dose_rows_4646.py` |

## ja

| 維持透析中の患者 (`PatientProfile.maintenance_dialysis`。Issue #4644 のマーカー) は、腎機能で用量を決める抗菌薬について、クリアランスの区分ではなく添付文書の血液透析の行を適用する (Issue #4646): オーダー時、毎日の腎機能の見直し、入院中の感染症の抗菌薬のいずれでも、用量、投与間隔、添付文書が定める場合は血液透析のたびの追加投与を使う (規則は `_apply_band` の一つ)。行はデータ (`renal_antibiotic_dosing.yaml` の国別規則または列の `hemodialysis:`) で、それぞれ読んだ添付文書 (openFDA、PMDA) から引用する。血液透析時の用量を添付文書が定めない薬剤と国は、クリアランス 0 の場合と同じく最も低い区分を保つ。追加投与はオーダーの意図に記し、血液透析のある入院ではその透析のたびに投与として記録する (Issue #4657)。経口の区分をもつ薬剤 (退院処方の項目、持参薬の入院オーダー、外来受診) は、読んだ経口の添付文書に血液透析時の用量を定めるものがないため、最も低い区分で決める (`oral_band_decision(..., dialysis=True)`)。`renal.antibiotic_dose.dialysis.hemodialysis_row` と `.lowest_band` を数える。乱数は引かない。 | `renal/renal_antibiotic_dose.py::_apply_band`、`renal/renal_antibiotic_dose.py::on_maintenance_dialysis`、`renal/renal_antibiotic_dose.py::oral_band_decision`; データ `modules/renal/reference_data/renal_antibiotic_dosing.yaml` | `tests/unit/modules/renal/test_hemodialysis_dose_rows_4646.py` |
