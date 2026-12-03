---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/age_bands.py` `pediatric_upper_age_years()` / `pediatric_upper_age_months()` | The one pediatric cut-off, read from `clinosim/config/pediatric_cutoff.yaml` (18 years): a child is strictly below it. Every clinical "is a child" decision reads it; legal adulthood and the other ages near 18 are separate (Issue #4505). |

## ja

| `clinosim/age_bands.py` `pediatric_upper_age_years()` / `pediatric_upper_age_months()` | 小児の上限年齢の唯一の値で、`clinosim/config/pediatric_cutoff.yaml` (18 歳) から読む。小児はこの値より厳密に下。臨床上の「小児か」の判断はすべてこれを読み、法的な成人年齢や 18 前後のほかの年齢は別概念 (Issue #4505)。 |
