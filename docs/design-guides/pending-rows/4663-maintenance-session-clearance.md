---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A maintenance hemodialysis session of an inpatient stay lowers the labs like an acute one (Issue #4663): the day loop calls `renal_replacement.start_session` for it, so the state's `dialysis_clearance` is set (never below the effect still left) and the next days' potassium, creatinine and urea fall after a session and rise again before the next, wearing off by `daily_decay`. The session does not set the stay's last-session day (`rrt_last_session_day`), which holds the discharge for `discharge_defer_days` after a session and turns off the creatinine-based renal dose review of a stay: a patient dialysed every second day would always have a session in that window and be held for the whole extension, and a patient on maintenance dialysis already takes the label's hemodialysis row whatever the creatinine, so the review has no band to change. | `daily_loop._run_daily_loop` (the call after `inpatient_dialysis.maintenance_session`); `renal/renal_replacement.py::start_session` | `tests/integration/test_inpatient_dialysis_gaps_4662.py` |

## ja

| 入院中の維持血液透析は、急性の透析と同じく検査値を下げる (Issue #4663)。日次ループは透析のたびに `renal_replacement.start_session` を呼び、状態の `dialysis_clearance` を設定する (まだ残っている効果を下回らない)。以後の日のカリウム・クレアチニン・尿素は透析の後に下がり、次の透析の前に `daily_decay` で効果が薄れて再び上がる。透析は入院の最終透析日 (`rrt_last_session_day`) を設定しない。この日付は透析の後 `discharge_defer_days` の間退院を保留し、入院のクレアチニンに基づく腎用量の見直しを止める。1 日おきに透析する患者は常にこの期間内に透析を持ち、延長の上限まで退院を保留されてしまう。また維持透析の患者はクレアチニンによらずラベルの血液透析の行を使うので、見直しで変わる用量帯がない。 | `daily_loop._run_daily_loop` (`inpatient_dialysis.maintenance_session` の後の呼び出し); `renal/renal_replacement.py::start_session` | `tests/integration/test_inpatient_dialysis_gaps_4662.py` |
