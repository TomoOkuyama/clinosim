---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

The discharge day is charted up to the discharge (Issue #4430): the loop charts hospital days `0 .. actual_los - 1`, and the discharge falls on the calendar day `actual_los`, so after the loop `daily_loop._discharge_day_doses` starts that day (vasoactive wean, ketoacidosis transition, maintenance IV-fluid stop) and charts the orders still running with the stay's holds (staff draw from `seeding.discharge_day_mar_seed`); `DailyLoopResult.discharge_day_mars` carries the whole calendar day, and `inpatient._record_discharge` keeps the doses at or before the drawn discharge time (`medication_pipeline.doses_before_discharge`) before `missed_single_doses` runs. Nothing is charted after a death; the snapshot cut drops what an open stay would have after the snapshot.

## ja

退院日は退院時刻まで投与を記録する (Issue #4430)。ループは病日 `0 .. actual_los - 1` を記録し、退院は暦日 `actual_los` にあるので、ループのあとに `daily_loop._discharge_day_doses` がその日を始め (昇圧薬の離脱、ケトアシドーシスの切り替え、維持輸液の中止)、まだ続いているオーダーを入院の保留とともに記録する (職員の抽選は `seeding.discharge_day_mar_seed`)。`DailyLoopResult.discharge_day_mars` は暦日全体を持ち、`inpatient._record_discharge` は `missed_single_doses` の前に、抽選した退院時刻以前の投与を残す (`medication_pipeline.doses_before_discharge`)。死亡のあとは何も記録せず、スナップショット時点で入院中の入院のスナップショット以後はスナップショットの切り取りで除く。
