---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/drug_safety/admission_holds.py` `renal_list_hold(drug, country, crcl, *, impaired)` / `renal_withhold_max_crcl(drug, country)`; `clinosim/modules/renal/renal_antibiotic_dose.py` `clearance_of_creatinine(patient, encounter_id, admission_time, creatinine, country)` | Whether a drug of the renal drug list is held for renal function at admission, at discharge or at the outpatient visit that re-evaluates a renal hold, by the country's label (`renal_medication_rules.yaml`: the clearance limit, else the renal state rule of a label that names no clearance, else no hold), and the Cockcroft-Gault clearance of a creatinine the caller chose (the usual creatinine at admission) by the formula and inputs of `creatinine_clearance` (Issue #4394). |

## ja

| `clinosim/modules/drug_safety/admission_holds.py` `renal_list_hold(drug, country, crcl, *, impaired)` / `renal_withhold_max_crcl(drug, country)`、`clinosim/modules/renal/renal_antibiotic_dose.py` `clearance_of_creatinine(patient, encounter_id, admission_time, creatinine, country)` | 腎機能の薬剤一覧の薬を入院時・退院時・腎機能による保留を見直す外来受診で腎機能を理由に保留するかを、その国の添付文書 (`renal_medication_rules.yaml`: クリアランスの上限、クリアランスを示さない添付文書では腎機能状態の規則、どちらもなければ保留しない) で決める関数と、呼び出し側が選んだクレアチニン (入院時は普段のクレアチニン) の Cockcroft-Gault クリアランスを `creatinine_clearance` と同じ式と入力で求める関数 (Issue #4394)。 |
