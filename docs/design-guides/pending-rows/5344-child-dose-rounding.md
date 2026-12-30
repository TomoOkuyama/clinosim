---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A child's dose computed from the weight is written as a dose that can be measured (Issue #5344): it is rounded to the step of its band in `rounding_steps` of `dose_rounding.yaml` (0.01 mg below 1 mg, 0.1 mg below 10 mg, 1 mg below 50 mg, 5 mg below 100 mg, 10 mg below 500 mg, 50 mg from 500 mg; each within 5 % of the computed dose), and never above the drug's maximum or the written adult dose. The second ingredient of a combination is rounded by the same steps. The same function rounds the emergency department orders, the take-home prescriptions, the inpatient orders and the discharge prescriptions of a child, and the amount FHIR output states for a child's prescription written per kg (`fhir_r4/lib/dosage.py::prescribed_absolute_dose`). An adult's weight-based dose keeps the exact amount. It draws nothing. | `modules/order/dose_rounding.py::rounded_mg`; data `modules/order/reference_data/dose_rounding.yaml` | `tests/unit/modules/order/test_child_dose_rounding_5344.py` |

## ja

| 体重から計算した小児の用量は、量れる用量として書く (Issue #5344)。 `dose_rounding.yaml` の `rounding_steps` の該当する帯の刻みに丸める (1 mg 未満は 0.01 mg、10 mg 未満は 0.1 mg、50 mg 未満は 1 mg、100 mg 未満は 5 mg、500 mg 未満は 10 mg、500 mg 以上は 50 mg。いずれも計算値の 5 % 以内)。薬の最大量と、書かれた成人量は超えない。合剤の 2 つ目の成分も同じ刻みで丸める。小児の救急外来のオーダー、持ち帰り処方、入院のオーダー、退院処方と、kg あたりで書かれた小児の処方について FHIR 出力が示す量 (`fhir_r4/lib/dosage.py::prescribed_absolute_dose`) を、同じ関数が丸める。成人の体重あたり用量は計算値のまま。乱数は引かない。 | `modules/order/dose_rounding.py::rounded_mg`; data `modules/order/reference_data/dose_rounding.yaml` | `tests/unit/modules/order/test_child_dose_rounding_5344.py` |
