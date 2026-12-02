---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

`_dose_for_renal` tells the renal rule whether the prescription's anticoagulant treats venous thromboembolism (`renal.renal_antibiotic_dose.treats_venous_thromboembolism`: a pulmonary embolism or deep vein thrombosis stay, or such a chronic condition), and `_generate_home_medication_orders` passes the stay's disease to the admission order's decision (Issue #4285): the Japanese apixaban and rivaroxaban inserts contraindicate that indication below a clearance of 30 mL/min, the US rivaroxaban label below 15 mL/min.

## ja

`_dose_for_renal` は処方の抗凝固薬が静脈血栓塞栓症を対象とするかどうか (`renal.renal_antibiotic_dose.treats_venous_thromboembolism`: 肺血栓塞栓症または深部静脈血栓症の入院、またはその慢性疾患) を腎機能規則に渡し、`_generate_home_medication_orders` は入院の疾患を入院時オーダーの判断に渡す (Issue #4285)。日本のアピキサバンとリバーロキサバンの添付文書はこの適応をクリアランス 30mL/min 未満で禁忌とし、米国のリバーロキサバンの添付文書は 15mL/min 未満で避けるとする。
