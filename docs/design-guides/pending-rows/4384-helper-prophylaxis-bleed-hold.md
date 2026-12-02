---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/prophylaxis/engine.py` `prophylaxis_ended_by_anticoagulation(orders, at)`, `bleed_hold_time(orders, drug)` | Whether a complication's therapeutic anticoagulant ordered at or before `at` already ended the stay's planned VTE prophylaxis (a bleed then writes no hold of it), and the time of the first `complication_hold` stop marker of the prophylaxis drug, from which no prophylaxis order starts (Issue #4384). |

## ja

| `clinosim/modules/prophylaxis/engine.py` `prophylaxis_ended_by_anticoagulation(orders, at)`、`bleed_hold_time(orders, drug)` | `at` までにオーダーされた合併症の治療的抗凝固薬が入院の予定の VTE 予防投与をすでに終わらせたか (その場合、出血は予防投与の保留を書かない)、および予防投与薬の最初の `complication_hold` 中止マーカーの時刻 (これ以降に予防投与オーダーは開始しない) (Issue #4384)。 |
