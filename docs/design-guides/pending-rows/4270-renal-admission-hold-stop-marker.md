---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
table: 2
---

## en

| A renal admission hold of a home medication is the same typed stop event as a disease-protocol admission hold (Issue #4270): a home drug the renal drug list holds at admission (`drug_safety.renal_list_hold`: an NSAID, alendronate, metformin by the label's clearance) or the oral renal band of its label withholds (`renal_antibiotic_dosing.yaml` `discharge_oral` `withhold_max_crcl`: the Japanese warfarin, apixaban and edoxaban below 15 mL/min) is logged and gets its stop marker at the admission time with the reason `admission_hold` and an empty `stops_order_id`, so the course the patient took before admission ends on the admission day. The silent metformin skip under renal impairment, which logs nothing, writes none. Draws nothing. | `simulator/medication_pipeline.py` (`_generate_home_medication_orders`, `_admission_hold_stop_marker`) | `tests/unit/simulator/test_admission_renal_hold_stop_marker_4270.py` |

## ja

| 常用薬の腎機能による入院時保留は、疾患プロトコルによる入院時保留と同じ型付きの中止事象である (Issue #4270): 腎機能の薬剤リストが入院時に保留する常用薬 (`drug_safety.renal_list_hold`: NSAID、アレンドロン酸、添付文書のクレアチニンクリアランスによるメトホルミン) と、添付文書の経口腎機能帯が投与しない常用薬 (`renal_antibiotic_dosing.yaml` の `discharge_oral` の `withhold_max_crcl`: 15 mL/min 未満の日本のワルファリン、アピキサバン、エドキサバン) は、保留を記録したうえで入院時刻に理由 `admission_hold`、空の `stops_order_id` の中止マーカーを持ち、患者が入院前に服用していたコースは入院日に終わる。腎機能障害時に何も記録せずメトホルミンを省く処理はマーカーを書かない。乱数は引かない。 | `simulator/medication_pipeline.py` (`_generate_home_medication_orders`、`_admission_hold_stop_marker`) | `tests/unit/simulator/test_admission_renal_hold_stop_marker_4270.py` |
