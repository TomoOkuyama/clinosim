---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A stroke plan start that the stay's bleed hold ruled out leaves a hold marker (Issue #4566). The hold of a course archetype's stop (the `sudden_deterioration` decline, Issue #4429) is recorded at the loop day's order time, which is also the order time of the plan's first aspirin of an afternoon admission, and the day loop runs the archetype's changes before the plan's step: the start is not given (Issue #4457) but, with no running order to stop, no marker stated the hold. `_record_held_plan_starts` now writes, for each start the plan would have made at the step's time of a class the hold rules out (`classes_held_for_stay`), a stop marker of the planned drug with the typed reason `complication_hold` and the hold's stop action, naming no order (`stops_order_id` is empty: none was placed), dated at the step's order time, with its own order intent. The discharge reads only markers that name an oral order (`held_antithrombotics`), so the discharge prescription is unchanged. Draws nothing. | `simulator/daily_loop.py` (`_record_held_plan_starts`, `_apply_antithrombotic_plan`) | `tests/unit/simulator/test_bleed_hold_before_plan_start_recorded_4566.py`, `tests/integration/test_discharge_rx_chronic_continuation.py` |

## ja

| 入院中の出血保留が除いた脳卒中計画の開始は、保留マーカーを残す (Issue #4566)。コース archetype の中止による保留 (`sudden_deterioration` の悪化、Issue #4429) はその病日の指示時刻に記録され、午後入院の計画の最初のアスピリンの指示時刻と同じになる。病日ループは計画の手順より先に archetype の変更を実行する。開始は行われない (Issue #4457) が、止める実行中のオーダーが無いためマーカーが保留を述べていなかった。`_record_held_plan_starts` は、手順の時刻に計画が行うはずだった開始のうち保留が除く分類のもの (`classes_held_for_stay`) ごとに、計画の薬剤の中止マーカーを書く: 型付きの理由 `complication_hold` と保留の停止アクションを持ち、オーダーを指さず (`stops_order_id` は空: 配置されたオーダーが無い)、手順の指示時刻で、固有のオーダー意図を持つ。退院時は経口オーダーを指すマーカーだけを読む (`held_antithrombotics`) ため、退院処方は変わらない。乱数を使わない。 | `simulator/daily_loop.py` (`_record_held_plan_starts`, `_apply_antithrombotic_plan`) | `tests/unit/simulator/test_bleed_hold_before_plan_start_recorded_4566.py`, `tests/integration/test_discharge_rx_chronic_continuation.py` |
