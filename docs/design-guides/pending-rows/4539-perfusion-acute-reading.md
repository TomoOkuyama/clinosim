---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/physiology/engine.py` `perfusion_acute_reading(state)` / `lactate_perfusion_deficit(state)` / `perfusion_healthy_reference(profile)` | The perfusion an acute decision reads (the level plus the chronic shortfall of the baseline below the healthy reference of the age), the deficit the lactate and the pH lactic term read, and that healthy reference. A new reader of `perfusion_status` takes one of these or the level, and is listed with its class in the physiology SPEC "Readers of `perfusion_status`" (Issues #4539, #4540). |

## ja

| `clinosim/modules/physiology/engine.py` `perfusion_acute_reading(state)` / `lactate_perfusion_deficit(state)` / `perfusion_healthy_reference(profile)` | 急性の判断が読む灌流 (値に、基準値が年齢の健常参照値を下回る慢性の不足分を加えたもの)、乳酸と pH の乳酸項が読む低下、およびその健常参照値。`perfusion_status` の新しい読み手はこれらか値そのものを使い、physiology SPEC の「Readers of `perfusion_status`」に区分とともに載せる (Issues #4539, #4540)。 |
