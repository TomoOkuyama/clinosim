---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `is_hold_marker(order)` | Whether a stop marker holds its drug for a bleed: its typed reason is `complication_hold`, or it carries a stop action (`Order.stop_action`) whose `stop_reason` is `complication_hold` (a course archetype's stop that names `hold_antithrombotics`, Issue #4429); the one test `held_antithrombotics` and `discharge_held_antithrombotics` apply. |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `is_hold_marker(order)` | 中止マーカーが出血のために薬を保留するか: 型付きの理由が `complication_hold` であるか、`stop_reason` が `complication_hold` の中止アクションを持つ (`Order.stop_action`。`hold_antithrombotics` を名指す病態経過の中止、Issue #4429)。`held_antithrombotics` と `discharge_held_antithrombotics` が使う唯一の判定。 |
