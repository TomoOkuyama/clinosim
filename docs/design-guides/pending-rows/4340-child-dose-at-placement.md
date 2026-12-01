---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A minor's weight-based dose is decided when the order is placed, like the renal dose (Issue #4340): every placement site of the day loop (the admission orders on day 0, the archetype starts, the escalation, the co-disease, response and basal orders, the antithrombotic plan and the complication antibiotic and treatment orders) makes one call, `order.dose_placement.decide_dose_at_placement`, so a minor's medication order carries the dose that is given before the gate's later steps, the repeat checks of the starts and the escalation and the complication handlers read it, and the MAR generator only charts it (`generate_mar` re-doses nothing; the day loop no longer re-doses its orders after the last day). Order of application: a minor (`stay.child`) gets the weight-based dose (`pediatric_dose.dose_orders_for_child`, Issue #3004) and no renal dose, as the weight-based dose is the dose a child is given; an adult gets the renal dose of an antibiotic with a renal dose rule. Both decisions are idempotent. The hospital-acquired infection antibiotics are dosed for a minor when the regimen is built (`antibiotic.enricher`) and are not charted by `generate_mar`. The supportive orders of an unknown-condition stay are dosed by neither (it passes no child dosing). Draws nothing. | `modules/order/dose_placement.py::decide_dose_at_placement` over `modules/order/pediatric_dose.py::dose_orders_for_child`; `simulator/daily_loop.py::_decide_dose_at_placement` | `tests/unit/order/test_child_dose_at_placement_4340.py`; corpus scenario `180_child_inpatient_dosing` |

## ja

| 未成年の体重換算の用量は、腎用量と同じく、オーダーを出す時点で決める (Issue #4340)。日次ループのどのオーダー発行箇所 (入院 0 日目の入院時オーダー、アーキタイプの開始、エスカレーション、併存疾患・反応・基礎オーダー、抗血栓療法計画、合併症の抗菌薬と治療のオーダー) も一つの呼び出し `order.dose_placement.decide_dose_at_placement` を通すので、未成年の薬剤オーダーは投与する用量を持った状態で出され、後続のゲート処理、開始とエスカレーションの重複確認、合併症ハンドラーはその用量を読み、MAR 生成は記録するだけである (`generate_mar` は用量を再計算せず、日次ループも最終日の後にオーダーを再計算しない)。適用順序: 未成年 (`stay.child`) は体重換算の用量 (`pediatric_dose.dose_orders_for_child`、Issue #3004) とし腎用量は決めない (体重換算の用量が小児に投与する用量であるため)。成人は腎用量 rule をもつ抗菌薬の腎用量を決める。どちらの判断も冪等である。院内感染の抗菌薬は処方の組み立て時に未成年用に換算され (`antibiotic.enricher`)、`generate_mar` では記録しない。原因不明の病態の入院の支持療法オーダーはどちらも決めない (小児用量の情報を渡さない)。乱数は引かない。 | `modules/order/dose_placement.py::decide_dose_at_placement` と `modules/order/pediatric_dose.py::dose_orders_for_child`、`simulator/daily_loop.py::_decide_dose_at_placement` | `tests/unit/order/test_child_dose_at_placement_4340.py`、corpus シナリオ `180_child_inpatient_dosing` |
