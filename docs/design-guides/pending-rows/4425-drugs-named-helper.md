---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 4. Codes and display text"
section_ja: "## 4. コードと表示名"
kind: row
---

## en

| `clinosim/codes/drugs.py` `drugs_named(text)` | Every distinct catalog drug a free-text string names (`identify_drug` returns one); used to check that a protocol supportive line names exactly one. |

## ja

| `clinosim/codes/drugs.py` `drugs_named(text)` | 自由記述の文字列が名指すカタログ上のすべての薬剤 (重複なし。`identify_drug` は 1 つだけ返す)。プロトコルの支持療法の行が薬剤をちょうど 1 つ名指すことの確認に使う。 |
