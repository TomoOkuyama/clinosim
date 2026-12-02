---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `record_stay_bleed_hold(current, stop_action, at)` / `classes_held_for_stay(hold, at=None)` | The stay's hold of antithrombotics for an intracranial bleed (`StayBleedHold`), recorded once by the first stop whose action keeps its hold at discharge (`discharge_hold`), from a complication or a course archetype's stop, whether or not an order was there to hold; and the one reader of it, the classes it rules out at a time (at discharge when `at` is omitted): a later complication's anticoagulant, the stroke plan's steps, the day loop's placement gate (`complication_hold_on`) and the discharge prescription read it (Issue #4457). |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `record_stay_bleed_hold(current, stop_action, at)` / `classes_held_for_stay(hold, at=None)` | 入院の頭蓋内出血による抗血栓薬の保留 (`StayBleedHold`)。退院時にも保留を続ける (`discharge_hold`) 中止アクションの最初の中止が、合併症か病態経過の中止かを問わず、保留するオーダーの有無にかかわらず一度だけ記録する。もうひとつはそれを読む唯一の関数で、ある時刻 (`at` を省くと退院時) に除外する薬効分類を返す。後の合併症の抗凝固薬、脳卒中の計画のステップ、日次ループの配置ゲート (`complication_hold_on`)、退院処方が読む (Issue #4457)。 |
