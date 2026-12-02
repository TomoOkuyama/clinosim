---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/age_bands.py` `age_in_years(dob, at)` | Completed years of age on a date (`date`, `datetime` or ISO string); `None` when either date is unknown, negative before birth. The one entry point for "age on a date"; callers keep their own fallback and clamping (Issue #4504). |

## ja

| `clinosim/age_bands.py` `age_in_years(dob, at)` | ある日の満年齢 (`date`、`datetime`、ISO 文字列)。どちらかの日付が不明なら `None`、誕生前は負。「ある日の年齢」の唯一の入口で、代替値と切り上げは呼び出し側が持つ (Issue #4504)。 |
