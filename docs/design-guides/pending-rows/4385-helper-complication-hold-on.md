---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/complication_actions.py` `complication_held_classes(marker)` / `complication_hold_on(orders, order, bleed_hold=None)` | The drug classes a complication's hold or stop marker holds for the rest of the stay (the stopped drug's classes that its stop action lists, with the action's spared classes), and whether a marker among a stay's orders, dated before a medication order, holds that order's class, or the stay's intracranial-bleed hold rules it out at its time (Issue #4457): the day loop does not place such an order (Issue #4385). |

## ja

| `clinosim/modules/clinical_course/complication_actions.py` `complication_held_classes(marker)` / `complication_hold_on(orders, order, bleed_hold=None)` | 合併症の保留・中止マーカーが入院の残りの期間保留する薬効分類 (止めた薬の分類のうち中止アクションが挙げるもの。アクションの除外分類とともに返す) と、入院のオーダーのうち薬剤オーダーより前の時刻でその分類を保留するマーカーがあるか、または入院の頭蓋内出血による保留がその時刻にその分類を除外するか (Issue #4457)。日次ループはそのようなオーダーを置かない (Issue #4385)。 |
