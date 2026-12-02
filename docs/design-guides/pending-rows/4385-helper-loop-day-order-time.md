---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/simulator/daily_loop.py` `loop_day_order_time(admission_time, day)` | The time an order of a loop day is placed (the stroke plan step, the archetype work-up, stop and start, the escalation): day 0 two hours after admission, day N >= 1 between 10:00 and noon of its calendar date, before the noon onset of a complication of that day (Issues #4336, #4385). |

## ja

| `clinosim/simulator/daily_loop.py` `loop_day_order_time(admission_time, day)` | ループ日のオーダーを置く時刻 (脳卒中計画の手順、アーキタイプの追加検査・中止・開始、治療強化)。ループ日 0 は入院の 2 時間後、ループ日 N (N >= 1) はその暦日の 10 時から正午までで、その日の合併症の発症時刻である正午より前 (Issues #4336、#4385)。 |
