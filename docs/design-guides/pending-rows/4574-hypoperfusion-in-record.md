---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A stay is kept past its sampled length for hypoperfusion, and a patient is discharged to a skilled nursing facility for it, only while the record shows it (Issue #4574): a systolic blood pressure below 90 mmHg or a lactate above 2 mmol/L in the 24 hours up to the latest recorded blood pressure (the SHARC cardiogenic shock definition, Circulation 2023;148:1113-1126, Table 1). A low perfusion state alone does neither; the early-release gate still reads the state. Acute kidney injury keeps a stay only while its creatinine is still rising to a new peak (higher than the result before it and every result since the injury began). | `simulator/discharge_gate.py` (`hypoperfusion_recorded`, `unsafe_for_home`, `extend_stay_for_symptoms`, `discharge_disposition_for`); values in `simulator/_discharge_gate_thresholds.py`; `renal/aki_response.py::AkiCourse.worsening` | `tests/unit/simulator/test_hold_reason_in_record_4574.py`, `tests/integration/test_us_stay_follows_target_los_3931.py` |

## ja

| 入院を抽出した入院期間より延長する理由としての低灌流、および低灌流を理由とする介護施設への退院は、記録がそれを示している間に限る (Issue #4574): 最新の血圧記録までの 24 時間に、収縮期血圧 90 mmHg 未満または乳酸 2 mmol/L 超があること (SHARC の心原性ショック定義、Circulation 2023;148:1113-1126、Table 1)。灌流の状態が低いだけではどちらも行わない。早期退院の判定は引き続き状態を読む。急性腎障害が入院を延長するのは、クレアチニンが新たなピークへ上昇している (一つ前の結果および障害開始以降のすべての結果より高い) 間に限る。 | `simulator/discharge_gate.py` (`hypoperfusion_recorded`, `unsafe_for_home`, `extend_stay_for_symptoms`, `discharge_disposition_for`)。値は `simulator/_discharge_gate_thresholds.py`。`renal/aki_response.py::AkiCourse.worsening` | `tests/unit/simulator/test_hold_reason_in_record_4574.py`, `tests/integration/test_us_stay_follows_target_los_3931.py` |
