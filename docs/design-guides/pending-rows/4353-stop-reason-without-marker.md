---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
table: 2
---

## en

| An order stopped without a stop marker records why it stopped (Issue #4353): every site that sets a medication order stopped calls one function, which sets the status and `Order.stop_reason`, a key of `STOP_REASONS` with an English and a Japanese phrase (`fhir_emit_text.medication_stop_reason_<key>`), and rejects an unknown key. The reason is the decision of that site, never the encounter ending: `oral_intake_resumed` / `maintenance_fluid_day_limit` (maintenance IV fluid), `subcutaneous_insulin_transition` (ketoacidosis infusions), `hemodynamics_stable` (a weaned vasopressor), `de_escalation` (an empirical antibiotic narrowed to the culture), `renal_dose_change` / `therapeutic_anticoagulation` (VTE prophylaxis), `superseded` (a later order of the drug or of a drug that replaces it; an order that had already ended at or before the switch with a reason keeps it). The post-stay stop flip records on each order it stops the reason of the marker that ends its course, and does not stop a one-time dose (a loading dose, a bolus), which was given and ran its course: its request is completed. An order that completes its course or ends at discharge is not stopped and has no reason. The FHIR MedicationRequest states the order's own reason before a naming marker's (US `statusReason.text` when `status` is `stopped`; JP the reason note). Draws nothing. | `modules/order/stop_marker.py::stop_order`; `fhir_r4/medications/medications.py::order_stop_reason` | `tests/unit/modules/order/test_order_stop_reason_4353.py`, `tests/integration/test_stopped_orders_state_a_reason_4353.py` |

## ja

| 中止マーカーなしで中止されたオーダーは、中止の理由を記録する (Issue #4353): 薬剤オーダーを stopped にするすべての箇所は一つの関数を呼び、その関数が status と `Order.stop_reason` (`STOP_REASONS` のキー。英語と日本語の文言 `fhir_emit_text.medication_stop_reason_<key>` を持つ) を設定し、未知のキーは拒否する。理由はその箇所の判断であり、入院の終了ではない: `oral_intake_resumed` / `maintenance_fluid_day_limit` (維持輸液)、`subcutaneous_insulin_transition` (ケトアシドーシスの持続静注)、`hemodynamics_stable` (離脱した昇圧薬)、`de_escalation` (培養に基づき狭域化した経験的抗菌薬)、`renal_dose_change` / `therapeutic_anticoagulation` (VTE 予防)、`superseded` (同じ薬剤またはそれを置き換える薬剤の後のオーダー。切替の時刻以前に自身の理由で終わっていたオーダーはその理由を保つ)。入院後の中止フリップは、止める各オーダーに、その投与経過を終える中止マーカーの理由を記録し、1 回投与 (負荷量、ボーラス) は止めない: 投与済みで経過を終えているので、そのリクエストは completed となる。経過を完了したオーダーや退院で終わるオーダーは中止ではなく、理由を持たない。FHIR の MedicationRequest は、オーダー自身の理由を、オーダーを指すマーカーの理由より先に述べる (US は `status` が `stopped` のとき `statusReason.text`、JP は理由の note)。乱数は引かない。 | `modules/order/stop_marker.py::stop_order`; `fhir_r4/medications/medications.py::order_stop_reason` | `tests/unit/modules/order/test_order_stop_reason_4353.py`, `tests/integration/test_stopped_orders_state_a_reason_4353.py` |
