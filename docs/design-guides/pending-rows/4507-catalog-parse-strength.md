---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/dose_text.py` `parse_strength(text, *, variant)` / `rewrite_dose(text, replacement, *, variant)` / `StrengthVariant` | The first strength of a dose text ("600mg", "4.5g", "875/125mg", "80-125 mL/h") by a named variant, or the text with it replaced. The only place a strength pattern is written (Issue #4507). |

## ja

| `clinosim/modules/order/dose_text.py` `parse_strength(text, *, variant)` / `rewrite_dose(text, replacement, *, variant)` / `StrengthVariant` | 用量テキストの最初の強度 ("600mg"、"4.5g"、"875/125mg"、"80-125 mL/h") を名前付き変種で読み取る、またはそれを置き換えたテキストを返す。強度パターンを書く唯一の場所 (Issue #4507)。 |
