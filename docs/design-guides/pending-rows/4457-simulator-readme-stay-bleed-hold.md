---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

The stay's intracranial-bleed hold is recorded once in the daily loop (Issue #4457): `daily_loop._stop_archetype_medications` records it for a course archetype's stop that names an action keeping its hold at discharge, `_StayComplicationActions.record_bleed_hold` for a complication's, whether or not an order was there to hold (`complication_actions.record_stay_bleed_hold`). `_apply_antithrombotic_plan` starts nothing from its time on, `_place_medication_orders` places no medication of a class it holds (`complication_hold_on(..., run.bleed_hold)`, Issue #4385), the complication handlers read it through the context (`bleed_hold`), and `inpatient._finalize_discharge` passes `DailyLoopResult.bleed_hold` to the complication discharge effects, which `discharge_rx._hold_bleed_antithrombotics` and the stroke plan's discharge step read (`classes_held_for_stay`).

## ja

入院の頭蓋内出血による保留は日次ループで一度だけ記録する (Issue #4457)。退院時にも保留を続けるアクションを名指す病態経過の中止では `daily_loop._stop_archetype_medications` が、合併症の中止では `_StayComplicationActions.record_bleed_hold` が、保留するオーダーの有無にかかわらず記録する (`complication_actions.record_stay_bleed_hold`)。`_apply_antithrombotic_plan` はその時刻以降何も開始せず、`_place_medication_orders` は保留する分類の薬剤を置かず (`complication_hold_on(..., run.bleed_hold)`、Issue #4385)、合併症のハンドラーはコンテキスト (`bleed_hold`) から読み、`inpatient._finalize_discharge` は `DailyLoopResult.bleed_hold` を合併症の退院時の影響に渡し、`discharge_rx._hold_bleed_antithrombotics` と脳卒中の計画の退院時のステップが読む (`classes_held_for_stay`)。
