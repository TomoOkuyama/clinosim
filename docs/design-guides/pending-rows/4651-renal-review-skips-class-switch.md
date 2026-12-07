---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| The daily renal review does not review or re-order a drug a class switch has replaced (Issue #4651). The supersede pass that ends the replaced order runs after the stay, so in the day loop the replaced order still looks like the running order of its drug; `class_switch_replacement` reads the same class-switch rule (`medication_supersede.yaml`) over the orders placed so far, and a course whose running order has a switch order of another drug placed after it, at or before the review's time, is skipped (`renal.antibiotic_dose.review.replaced_by_class_switch`). A review dated before the switch stands. Record invariant `medication.renal_change_after_class_switch`: a `renal_dose_change` marker does not stop an order that ends as `superseded` or `superseded_with_another`. Draws nothing. | `order/supersede.py::class_switch_replacement`, `order/renal_placement.py::renal_dose_changes`; invariant `tests/invariants/rules/renal_change_after_class_switch.py` | `tests/unit/modules/order/test_renal_review_after_class_switch_4651.py`, `tests/invariants/` (cohort, nightly) |

## ja

| 毎日の腎機能による見直しは、系統の切替が置き換えた薬剤を見直さず、再オーダーしない (Issue #4651)。置き換えられたオーダーを終わらせる supersede の処理は入院の後に走るため、日次ループでは置き換えられたオーダーがその薬剤の実行中のオーダーに見える。`class_switch_replacement` は、これまでに出したオーダーに対して同じ系統切替の規則 (`medication_supersede.yaml`) を読み、実行中のオーダーのあとに、見直しの時刻以前に別の薬剤の切替オーダーが出ているコースは見直さない (`renal.antibiotic_dose.review.replaced_by_class_switch`)。切替より前の日時の見直しはそのまま残る。記録の不変条件 `medication.renal_change_after_class_switch`: `renal_dose_change` の停止マーカーは、最終的に `superseded` または `superseded_with_another` で終わるオーダーを止めない。乱数は引かない。 | `order/supersede.py::class_switch_replacement`、`order/renal_placement.py::renal_dose_changes`; 不変条件 `tests/invariants/rules/renal_change_after_class_switch.py` | `tests/unit/modules/order/test_renal_review_after_class_switch_4651.py`、`tests/invariants/` (コホート、夜間) |
