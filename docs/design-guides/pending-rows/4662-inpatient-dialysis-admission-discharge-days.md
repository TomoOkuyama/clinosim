---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| Every schedule day of a maintenance-dialysis patient inside the span of an inpatient stay has exactly one hemodialysis session, inpatient or outpatient (Issue #4662). The stay replaces the outpatient session of a day when it is still running at the session's start, which is `OUTPATIENT_CALENDAR_VISIT_HOUR` plus the minute the calendar draws for that day's `dialysis_visit` event (`dialysis_visits.outpatient_session_start`, the calendar's own first draw taken from its own stream, so nothing moves). On the admission day the stay places a session when it is admitted before that start plus the longest session; on the discharge day, whose date is known once the discharge hour is drawn, it places an inpatient session when the patient is discharged after that start: it starts at `discharge_day_session_hour` of `renal_replacement.yaml`, or earlier when it would not end `discharge_day_session_gap_minutes` before the discharge, so the patient goes home after it, and the label's supplemental dose is charted after it as after any session. A patient discharged at or before the outpatient start attends the outpatient session. Nothing is drawn. | `simulator/inpatient_dialysis.py::discharge_day_session`, `discharge_day_records` (called from `inpatient._assemble_record`) and `maintenance_session`; `simulator/dialysis_visits.py::outpatient_session_start` | `tests/unit/simulator/test_inpatient_dialysis_gaps_4662.py`; `tests/integration/test_inpatient_dialysis_gaps_4662.py` |

## ja

| 維持透析を受ける患者の入院の期間内にある透析日はすべて、入院または外来のいずれかでちょうど 1 回の血液透析を持つ (Issue #4662)。入院が外来透析を代わるのは、その透析の開始時刻に入院が続いているときである。開始時刻は `OUTPATIENT_CALENDAR_VISIT_HOUR` に、カレンダーがその日の `dialysis_visit` イベントに引く分を足したもの (`dialysis_visits.outpatient_session_start`。カレンダー自身の最初の乱数を専用の系列から取るので、他の系列は動かない)。入院日は、この開始時刻に最長の透析時間を足した時刻より前に入院したとき透析を置く。退院日は退院時刻を引いた後に日付が決まり、この開始時刻より後に退院するとき入院の透析を置く。透析は `renal_replacement.yaml` の `discharge_day_session_hour` に始まり、退院の `discharge_day_session_gap_minutes` 分前までに終わらないときはそれより早く始めるので、退院は透析の後になり、ラベルが定める補充投与も他の透析と同じく透析の後に記録する。外来透析の開始時刻以前に退院する患者は外来透析を受ける。乱数は引かない。 | `simulator/inpatient_dialysis.py::discharge_day_session`、`discharge_day_records` (`inpatient._assemble_record` から呼ぶ)、`maintenance_session`; `simulator/dialysis_visits.py::outpatient_session_start` | `tests/unit/simulator/test_inpatient_dialysis_gaps_4662.py`; `tests/integration/test_inpatient_dialysis_gaps_4662.py` |
