---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
table: 2
---

## en

| A renal withhold in the stay is a typed stop event (Issue #4422): the marker that stops the running oral order of a drug whose label rules it out at the clearance of a creatinine of the stay has the reason `renal_withhold` (a key of `STOP_REASONS`, phrase `fhir_emit_text.medication_stop_reason_renal_withhold`) and names that order (`stops_order_id`); its intent states the clearance (`order_intent.renal_withhold_stop`). It is a stop: the stop flip records the reason on the stopped order and logs the stop, and the daily note lists the drug as stopped. Draws nothing. | `modules/order/stop_marker.py::STOP_REASON_RENAL_WITHHOLD`; writer `modules/order/renal_placement.py::renal_dose_changes` | `tests/unit/simulator/test_home_drug_renal_review_4422.py`, `tests/unit/modules/order/test_typed_stop_event_4180.py` |

## ja

| 入院中の腎機能による投与見合わせは型付きの中止イベントである (Issue #4422): 入院中のクレアチニンによるクリアランスで添付文書が投与対象外とする薬剤の実行中の経口オーダーを止めるマーカーは、理由 `renal_withhold` (`STOP_REASONS` のキー。文言は `fhir_emit_text.medication_stop_reason_renal_withhold`) を持ち、そのオーダーを指す (`stops_order_id`)。オーダー目的はクリアランスを述べる (`order_intent.renal_withhold_stop`)。これは中止である: 中止フリップは止めたオーダーに理由を記録して中止を記録し、日々の記録はその薬を中止として挙げる。乱数は引かない。 | `modules/order/stop_marker.py::STOP_REASON_RENAL_WITHHOLD`。書き手は `modules/order/renal_placement.py::renal_dose_changes` | `tests/unit/simulator/test_home_drug_renal_review_4422.py`、`tests/unit/modules/order/test_typed_stop_event_4180.py` |
