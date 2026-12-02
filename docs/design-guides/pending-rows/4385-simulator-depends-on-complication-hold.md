---
target: clinosim/simulator/README.md
section: "## Dependencies"
section_ja: "## 依存"
kind: item
---

## en

- `clinosim.modules.clinical_course.complication_actions` (Issue #4385) — `complication_hold_on`: `daily_loop._place_medication_orders` does not place a medication of a drug class a complication's hold or stop marker dated before it holds.

## ja

- `clinosim.modules.clinical_course.complication_actions` (Issue #4385) — `complication_hold_on`: `daily_loop._place_medication_orders` は、それより前の時刻の合併症の保留・中止マーカーが保留する薬効分類の薬剤を置かない。
