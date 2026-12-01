---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/renal_placement.py` `decide_home_medication_renal_dose(drug_id, dose, frequency, patient, encounter_id, admission_time, ordered_at, context)`; `clinosim/modules/renal/renal_antibiotic_dose.py` `oral_renal_dose_at_placement(drug_id, dose, per_day, patient, encounter_id, admission_time, first_dose_at, context)` | Deciding the admission order of a continued home drug by the oral renal band its discharge item reads (Issue #4319, `discharge_oral`): from the creatinine resulted by the first dose, else the home creatinine; returns the band decision (withhold, or the dose text and whether it was lowered) with the clearance, `None` without a band or a clearance. The discharge item's `discharge_renal_dose` applies the same band function. |

## ja

| `clinosim/modules/order/renal_placement.py` `decide_home_medication_renal_dose(drug_id, dose, frequency, patient, encounter_id, admission_time, ordered_at, context)`、`clinosim/modules/renal/renal_antibiotic_dose.py` `oral_renal_dose_at_placement(drug_id, dose, per_day, patient, encounter_id, admission_time, first_dose_at, context)` | 継続する持参薬の入院時オーダーを、その退院処方の項目が読む経口の腎機能区分で決める (Issue #4319、`discharge_oral`)。初回投与までに結果が出たクレアチニン、無ければ普段のクレアチニンから決め、区分の判断 (投与見合わせ、または用量の文と下げたかどうか) とクリアランスを返す。区分かクリアランスが無ければ `None`。退院処方の項目の `discharge_renal_dose` も同じ区分の関数を使う。 |
