---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A minor's unknown-condition stay is dosed by the weight charted at admission, as every other inpatient path is (Issue #4427): `_simulate_unknown_condition` takes the stay's child dosing (`pediatric_dose.child_dosing`, the age and the admission weight; None for an adult) once and places each supportive order (acetaminophen, the maintenance normal saline and the empiric ceftriaxone when it is written) through `order.dose_placement.decide_dose_at_placement`, so a listed drug is given `mg_per_kg` × weight (never more than the written adult dose) and the maintenance saline runs at the Holliday-Segar rate of `pediatric_dosing.yaml` `maintenance_fluid_bands` (never more than the written rate), with no renal dose; an adult's orders are decided as before (the renal dose of an antibiotic with a renal dose rule from the home creatinine). The stay's MAR calls pass the same child dosing, so a per-kg dose is given per kg of that weight. Counted by `order.child_dosing.unknown_condition`. Draws nothing. | `simulator/unknown_condition.py::_simulate_unknown_condition` over `modules/order/dose_placement.py::decide_dose_at_placement`, `modules/order/pediatric_dose.py::child_dosing`; data `modules/order/reference_data/pediatric_dosing.yaml` | `tests/unit/simulator/test_unknown_condition_child_dosing_4427.py` |

## ja

| 未成年の原因不明の病態の入院は、他のすべての入院経路と同じく、入院時に記録した体重で用量を決める (Issue #4427)。`_simulate_unknown_condition` は入院の小児用量の情報 (`pediatric_dose.child_dosing`: 年齢と入院時体重。成人は None) を一度求め、支持療法の各オーダー (アセトアミノフェン、維持輸液の生理食塩液、記載される場合は経験的治療のセフトリアキソン) を `order.dose_placement.decide_dose_at_placement` を通して出す。このため一覧にある薬剤は `mg_per_kg` × 体重 (記載された成人用量を超えない)、維持輸液の生理食塩液は `pediatric_dosing.yaml` の `maintenance_fluid_bands` による Holliday-Segar の速度 (記載された速度を超えない) となり、腎用量は決めない。成人のオーダーは従来どおり決める (腎用量 rule をもつ抗菌薬は持参時のクレアチニンによる腎用量)。この入院の MAR の呼び出しにも同じ小児用量の情報を渡すので、体重あたりの用量はその体重で投与する。`order.child_dosing.unknown_condition` で計数する。乱数は引かない。 | `simulator/unknown_condition.py::_simulate_unknown_condition` と `modules/order/dose_placement.py::decide_dose_at_placement`、`modules/order/pediatric_dose.py::child_dosing`、データ `modules/order/reference_data/pediatric_dosing.yaml` | `tests/unit/simulator/test_unknown_condition_child_dosing_4427.py` |
