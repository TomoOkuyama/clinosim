---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

The in-hospital order of a continued home medication of a drug with an oral renal band is decided by the same band (Issue #4319): after the label-dose step, `_generate_home_medication_orders` calls `order.renal_placement.decide_home_medication_renal_dose` (the band function of `discharge_renal_dose`, through `renal.renal_antibiotic_dose.oral_renal_dose_at_placement`) for the clearance of the patient's usual creatinine at the order time; a lowered dose is ordered with an intent that names it and the home dose (`order_intent.home_med_renal_label_dose`), a clearance the label rules out leaves the drug unordered and logs it like a renal admission hold (`renal.home_medication_dose.withheld`), and the order records the clearance (`renal.home_medication_dose.clearance_recorded`).

## ja

経口の腎機能区分を持つ薬剤の継続する持参薬は、入院中のオーダーも同じ区分で決める (Issue #4319)。添付文書の基準による用量の手順の後、`_generate_home_medication_orders` は `order.renal_placement.decide_home_medication_renal_dose` (`renal.renal_antibiotic_dose.oral_renal_dose_at_placement` を通した `discharge_renal_dose` と同じ区分の関数) を、オーダー時刻での患者の普段のクレアチニンによるクリアランスについて呼ぶ。下げた用量はその用量と在宅での用量を述べるオーダー目的 (`order_intent.home_med_renal_label_dose`) でオーダーし、添付文書が投与対象外とするクリアランスではその薬をオーダーせず腎機能による入院時保留と同じように記録し (`renal.home_medication_dose.withheld`)、オーダーはクリアランスを記録する (`renal.home_medication_dose.clearance_recorded`)。
