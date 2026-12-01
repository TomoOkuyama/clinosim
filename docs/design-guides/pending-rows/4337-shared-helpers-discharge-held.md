---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `stop_action_of_marker(order)` / `discharge_held_antithrombotics(orders)` | The stop action whose marker an order is, read from the intent text the action writes (the bleed holds share their stop reason), and the drugs of `held_antithrombotics` whose hold is kept at discharge, each with the action's `discharge_hold` reason phrase (the intracranial bleed's `hold_antithrombotics`): the discharge prescription leaves such a home medication off instead of resuming it (Issue #4337). |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `stop_action_of_marker(order)` / `discharge_held_antithrombotics(orders)` | オーダーがどの中止アクションのマーカーかを、そのアクションが書く意図の文から読む (出血による保留は中止理由が共通)。また `held_antithrombotics` の薬のうち退院時にも保留を続けるものを、アクションの `discharge_hold` の理由の句とともに挙げる (頭蓋内出血の `hold_antithrombotics`)。退院処方はそのような在宅薬を再開せず外す (Issue #4337)。 |
