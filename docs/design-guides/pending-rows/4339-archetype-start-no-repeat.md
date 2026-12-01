---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A disease-course archetype's medication start (`start:` of `treatment_modifications`) places no order that repeats the running order of its drug (Issue #4339), by the rule of the day-3 escalation (Issue #4083): compared as both are placed (its renal dose decided first, Issue #4179), a start with the same drug, dose, dose unit, route and frequency as the order of that drug still running (the admission order, or the same start one day earlier by the archetype day jitter) changes nothing and is not placed (counted `archetype.start.repeat_of_running_order_skipped`). A start of the running drug at another regimen is a change and is placed as before (the supersede pass ends the running order at its time and links it, §5); a rate or dose change of the running order (`adjusts_active: true`) is always placed, and a one-time dose (a bolus given again on a later day) runs no course and is never a repeat. No draw is added. The record invariant `medication.repeat_of_running_order` counts later orders that repeat the regimen of a running order of their drug. | `simulator/daily_loop.py::_repeats_running_order`, `_start_archetype_treatments`; `modules/order/engine.py::repeats_order` | `tests/unit/simulator/test_archetype_start_no_repeat_4339.py`; `tests/unit/invariants/test_repeat_of_running_order_4339.py` |

## ja

| 疾患経過アーキタイプの薬剤開始(`treatment_modifications` の `start:`)は、その薬剤の実施中のオーダーを繰り返すだけのオーダーを置かない (Issue #4339)。第 3 病日のエスカレーションと同じ規則 (Issue #4083) で、両者を配置時の形(先に腎用量を決めたもの、Issue #4179)で比べ、薬剤・用量・用量単位・経路・頻度が実施中のその薬剤のオーダー(入院時オーダー、またはアーキタイプの日のずれで 1 日前に置かれた同じ開始)と同じ開始は何も変えないので置かない(`archetype.start.repeat_of_running_order_skipped` で数える)。実施中の薬剤を別の用法で開始するのは変更であり、従来どおり置く(supersede パスがその時刻で実施中のオーダーを終了してつなぐ、§5)。実施中のオーダーの速度・用量変更(`adjusts_active: true`)は常に置く。単回投与(後の日に再び行うボーラス)は継続するオーダーではないので繰り返しとみなさない。乱数の引きは増えない。記録の不変条件 `medication.repeat_of_running_order` は、その薬剤の実施中のオーダーと同じ用法を繰り返す後のオーダーを数える。 | `simulator/daily_loop.py::_repeats_running_order`、`_start_archetype_treatments`;`modules/order/engine.py::repeats_order` | `tests/unit/simulator/test_archetype_start_no_repeat_4339.py`;`tests/unit/invariants/test_repeat_of_running_order_4339.py` |
