---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

The day loop names a hospital day with one clock (Issue #4385): `daily_loop.loop_day_order_time` times every order of the archetype work-up, stop and start, the day-3 escalation and the stroke plan step of a loop day (day 0 two hours after admission, day N >= 1 between 10:00 and noon of its calendar date), so a complication of that day (noon onset, markers at 13:00) comes after the day's course change in time as in call order and its hold stops it. `daily_loop._place_medication_orders` does not place a medication of a drug class a complication held or stopped earlier in the stay (`clinical_course.complication_actions.complication_hold_on`).

## ja

日次ループは入院日を 1 つの時計で表す (Issue #4385)。`daily_loop.loop_day_order_time` は、ループ日のアーキタイプの追加検査・中止・開始、第 3 病日の治療強化、脳卒中計画の手順のオーダーの時刻を決める (ループ日 0 は入院の 2 時間後、ループ日 N (N >= 1) はその暦日の 10 時から正午まで)。そのためその日の合併症 (発症は正午、マーカーは 13 時) は呼び出し順と同じく時刻でもその日の経過の変更の後になり、その保留が変更を止める。`daily_loop._place_medication_orders` は、入院中にそれより前に合併症が保留・中止した薬効分類の薬剤を置かない (`clinical_course.complication_actions.complication_hold_on`)。
