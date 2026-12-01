---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
table: 2
---

## en

| The VTE prophylaxis eligibility rule reads the drugs that run in the stay's orders from the medication courses, not from order names (Issue #4379): `dvt_prophylaxis_skip` passes on the placed medication orders of `order.medication_course.medication_courses` (an order counts whether or not a stop marker ends its course later in the orders read), so a `DISCONTINUE: <drug>` stop marker is never taken for a running therapeutic anticoagulant, and cancelled or stopped orders are not read. An anticoagulant a complication started (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`) ends the prophylaxis at its order time even when a bleed or a later order stopped it afterwards (only a cancelled one does not): the prophylaxis given before it stays on the record and its last order is stopped with the reason `therapeutic_anticoagulation` at that time, the doses end there, and no prophylaxis is ordered again after the anticoagulant is stopped (the bleed's hold marker of the planned prophylaxis, written during the stay, then names no order). The planning check at the start of the stay reads the same rule over the admission orders. Draws nothing. | `modules/prophylaxis/engine.py` (`dvt_prophylaxis_skip`, `_started_for_complication`, `build_dvt_prophylaxis_orders`), `modules/order/medication_course.py::medication_courses` | `tests/unit/modules/prophylaxis/test_stop_marker_not_running_4379.py` |

## ja

| VTE 予防投与の適格性規則は、入院のオーダーのうち実行される薬を薬剤名ではなく投与コースから読む (Issue #4379): `dvt_prophylaxis_skip` は `order.medication_course.medication_courses` の実施中の薬剤オーダー (読むオーダーの後のほうで中止マーカーがそのコースを終わらせるかどうかによらない) を渡すので、`DISCONTINUE: <drug>` の中止マーカーを実行中の治療量の抗凝固薬とみなすことはなく、取り消し・中止されたオーダーは読まない。合併症が始めた抗凝固薬 (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`) は、後で出血や後続のオーダーにより中止されても (取り消されたものを除き)、その指示時刻で予防投与を終わらせる: それより前の予防投与は記録に残り、最後のオーダーはその時刻に理由 `therapeutic_anticoagulation` で中止され、投与もそこで終わる。抗凝固薬が中止された後に予防投与を再び発注することはない (入院中に書かれた予定の予防投与に対する出血の保留マーカーは、どのオーダーも指さない)。入院開始時の計画判定は同じ規則を入院時オーダーに対して読む。乱数は引かない。 | `modules/prophylaxis/engine.py` (`dvt_prophylaxis_skip`, `_started_for_complication`, `build_dvt_prophylaxis_orders`)、`modules/order/medication_course.py::medication_courses` | `tests/unit/modules/prophylaxis/test_stop_marker_not_running_4379.py` |
