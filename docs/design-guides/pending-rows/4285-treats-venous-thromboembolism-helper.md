---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/renal/renal_antibiotic_dose.py` `treats_venous_thromboembolism(patient, disease_id="")` | Whether a patient's anticoagulant treats venous thromboembolism (Issue #4285): the stay's disease is a venous thromboembolism disease or the patient carries a chronic condition of a venous thromboembolism code (`renal_antibiotic_dosing.yaml` `venous_thromboembolism`). The oral renal rules (`discharge_renal_dose(..., vte=...)`, `oral_renal_dose_at_placement(..., disease_id)`) then apply the stricter limit of that indication (`vte_withhold_max_crcl`). |

## ja

| `clinosim/modules/renal/renal_antibiotic_dose.py` `treats_venous_thromboembolism(patient, disease_id="")` | 患者の抗凝固薬が静脈血栓塞栓症を対象とするかどうか (Issue #4285): 入院の疾患が静脈血栓塞栓症の疾患であるか、患者が静脈血栓塞栓症のコードの慢性疾患を持つ場合 (`renal_antibiotic_dosing.yaml` の `venous_thromboembolism`)。経口の腎機能規則 (`discharge_renal_dose(..., vte=...)`、`oral_renal_dose_at_placement(..., disease_id)`) はそのとき、その適応のより厳しい制限 (`vte_withhold_max_crcl`) を適用する。 |
