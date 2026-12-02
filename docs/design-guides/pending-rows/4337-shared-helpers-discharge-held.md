---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `stop_action_of_marker(order)` / `discharge_held_antithrombotics(orders)` | The stop action whose marker an order is, read from `Order.stop_action`, which the action's marker writer sets (the bleed holds share their stop reason; the field is simulator-internal, not written to CIF), and the drugs of `held_antithrombotics` whose hold is kept at discharge, each with the action's `discharge_hold` reason phrase (the intracranial bleed's `hold_antithrombotics`): the discharge prescription leaves such a home medication off instead of resuming it (Issue #4337). |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `stop_action_of_marker(order)` / `discharge_held_antithrombotics(orders)` | オーダーがどの中止アクションのマーカーかを、マーカーを書くときに設定する `Order.stop_action` から読む (出血による保留は中止理由が共通。このフィールドは CIF に書かない内部値)。また `held_antithrombotics` の薬のうち退院時にも保留を続けるものを、アクションの `discharge_hold` の理由の句とともに挙げる (頭蓋内出血の `hold_antithrombotics`)。退院処方はそのような在宅薬を再開せず外す (Issue #4337)。 |
