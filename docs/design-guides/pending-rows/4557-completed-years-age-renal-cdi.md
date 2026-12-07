---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| The age that the Cockcroft-Gault clearance of the renal doses (the minor gate and the formula's age term) and the age gate of the C. difficile recurrence risk read is the age in completed years on the admission date (`age_bands.age_in_years`, the age field when the birth date is unknown), the age every other part of the record states for that day; it is not days divided by 365.25 (Issue #4557). | `renal/renal_antibiotic_dose.py::_clearance`, `clinical_course/complication_actions.py::has_recurrence_risk` | `tests/unit/modules/renal/test_completed_years_age_4557.py` |

## ja

| 腎機能による用量の Cockcroft-Gault クリアランス (未成年の判定と式の年齢の項) と、C. difficile 感染の再発リスクの年齢の閾値が読む年齢は、入院日の満年齢 (`age_bands.age_in_years`。生年月日が不明なときは年齢フィールド) であり、記録のほかの部分がその日について述べる年齢と同じである。日数を 365.25 で割った値ではない (Issue #4557)。 | `renal/renal_antibiotic_dose.py::_clearance`, `clinical_course/complication_actions.py::has_recurrence_risk` | `tests/unit/modules/renal/test_completed_years_age_4557.py` |
