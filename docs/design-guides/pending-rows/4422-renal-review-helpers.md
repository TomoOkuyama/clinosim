---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/renal/renal_antibiotic_dose.py` `has_renal_review_rule(order, country)`, `written_renal_regimen(order)` | Whether the daily renal review reads an order (an antibiotic rule, or an oral order of a drug with an oral band, Issue #4422), and the regimen fields of an order as written before a band rewrites it (`Order.renal_written_regimen`). Never test the rule tables or copy the regimen fields by hand. |

## ja

| `clinosim/modules/renal/renal_antibiotic_dose.py` `has_renal_review_rule(order, country)`、`written_renal_regimen(order)` | 毎日の腎機能による見直しがオーダーを読むかどうか (抗菌薬の規則、または経口の区分を持つ薬剤の経口オーダー、Issue #4422) と、区分が書き換える前の書かれたとおりのオーダーの用法の項目 (`Order.renal_written_regimen`)。規則の表を直接調べたり、用法の項目を手で写したりしない。 |
