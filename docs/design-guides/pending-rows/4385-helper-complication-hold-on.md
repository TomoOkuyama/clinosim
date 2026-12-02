---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `complication_held_classes(marker)` / `complication_hold_on(orders, order)` | The drug classes a complication's hold or stop marker holds for the rest of the stay (the stopped drug's classes that its stop action lists, with the action's spared classes), and the marker among a stay's orders, dated before a medication order, that holds that order's class: the day loop does not place such an order (Issue #4385). |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `complication_held_classes(marker)` / `complication_hold_on(orders, order)` | 合併症の保留・中止マーカーが入院の残りの期間保留する薬効分類 (止めた薬の分類のうち中止アクションが挙げるもの。アクションの除外分類とともに返す) と、入院のオーダーのうち薬剤オーダーより前の時刻でその分類を保留するマーカー。日次ループはそのようなオーダーを置かない (Issue #4385)。 |
