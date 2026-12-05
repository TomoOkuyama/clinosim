---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| A renal drug decision reads one renal value of the patient at the decision, never a diagnosis or a unitless state (Issue #4548): the renal holds of the renal drug list at admission, at discharge and at the visit read the eGFR or the Cockcroft-Gault clearance of the decision's creatinine from the `renal` module, as the label states it; a CKD diagnosis code (`N18`), the unitless `renal_function` and the static `renal_reserve` are not inputs, and metformin has no hold of its own beside the list. A decision without a value (no creatinine resulted; for a clearance, no weight or a minor; for an eGFR, an age no equation covers) holds nothing and is counted (`drug_safety.renal_hold.no_value`); an outpatient visit that cannot compute the value keeps an open renal hold. Draws nothing. | `modules/drug_safety/admission_holds.py::renal_list_hold`; `modules/renal/renal_antibiotic_dose.py` (`estimated_gfr_of_creatinine`, `estimated_gfr_at`, `clearance_of_creatinine`, `creatinine_clearance`); `simulator/medication_pipeline.py::_generate_home_medication_orders`; `simulator/discharge_rx.py::_renal_list_hold`; `simulator/outpatient.py::_renal_rule_at_visit` | `tests/unit/simulator/test_renal_drug_decisions_one_clearance_4548.py` |

## ja

| 腎機能による薬剤の判断は、判断時点の患者の腎機能の値を 1 つだけ読み、診断や単位のない状態は読まない (Issue #4548): 入院時・退院時・受診時の腎機能の薬剤一覧による保留は、判断のクレアチニンによる eGFR または Cockcroft-Gault クリアランスを、添付文書が示す指標で `renal` モジュールから読む。CKD の診断コード (`N18`)、単位のない `renal_function`、静的な `renal_reserve` は入力にせず、メトホルミンに一覧とは別の保留はない。値がない判断 (クレアチニンの結果がない。クリアランスでは体重がないか未成年、eGFR では推算式が対象としない年齢) は保留せず、数える (`drug_safety.renal_hold.no_value`)。値を計算できない外来受診では腎機能による保留を続ける。乱数は引かない。 | `modules/drug_safety/admission_holds.py::renal_list_hold`、`modules/renal/renal_antibiotic_dose.py`(`estimated_gfr_of_creatinine`、`estimated_gfr_at`、`clearance_of_creatinine`、`creatinine_clearance`)、`simulator/medication_pipeline.py::_generate_home_medication_orders`、`simulator/discharge_rx.py::_renal_list_hold`、`simulator/outpatient.py::_renal_rule_at_visit` | `tests/unit/simulator/test_renal_drug_decisions_one_clearance_4548.py` |
