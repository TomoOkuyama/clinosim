---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| The first diet of a stay follows the reason for admission (Issue #5345). A stay starts nil by mouth when its disease is in `diet.nil_by_mouth_on_admission` of `daily_loop.yaml` (the gut is rested, bleeding or about to be operated on or scoped, or the patient may not swallow safely until screened) or its operation is within `diet.operation_within_days` of admission; it then advances to clear liquids, a soft diet and a regular diet as the inflammation falls. Every other stay starts on a soft or a regular diet by the same inflammation cut-off and never passes through clear liquids. The ventilator, non-invasive ventilation and a reading of P or U still make the patient nil by mouth on any day. The rule draws nothing; the day the diet becomes oral is the day the maintenance fluid stop counts from. | `simulator/daily_loop.py::starts_nil_by_mouth`, `_order_diet`; data `simulator/reference_data/daily_loop.yaml` | `tests/unit/simulator/test_first_diet_by_diagnosis_5345.py` |

## ja

| 入院の最初の食事は、入院の理由で決まる (Issue #5345)。疾患が `daily_loop.yaml` の `diet.nil_by_mouth_on_admission` にある入院 (腸を休ませる、出血している、手術や内視鏡を控えている、嚥下の評価が済むまで安全に飲み込めない) と、手術が入院から `diet.operation_within_days` 日以内の入院は、絶食で始まる。その後は炎症が下がるにつれて流動食、軟食、常食へ進む。それ以外の入院は、同じ炎症の閾値で軟食か常食から始まり、流動食は経ない。人工呼吸、非侵襲的換気、AVPU が P / U の測定は、どの日でも絶食にする。この規則は乱数を引かない。食事が経口になった日が、維持輸液を止める日数の起点になる。 | `simulator/daily_loop.py::starts_nil_by_mouth`, `_order_diet`; data `simulator/reference_data/daily_loop.yaml` | `tests/unit/simulator/test_first_diet_by_diagnosis_5345.py` |
