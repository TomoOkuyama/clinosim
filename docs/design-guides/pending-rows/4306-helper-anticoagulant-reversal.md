---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/anticoagulant_reversal.py` `anticoagulant_reversal_orders(reversal_block, home_medications, results, *, country, weight_kg, admission_time, encounter_id, patient_id, ordered_by)`, `prothrombin_complex_units_per_kg(inr)`, `factor_xa_reversal_regimen(drug, home_dose, country)` | The one-time reversal orders of the held home anticoagulants from a protocol's `anticoagulant_reversal` block, the prothrombin complex units per kg of a pre-treatment PT-INR, and the andexanet alfa regimen (`low` / `high`) of a factor Xa inhibitor and its dose (Issue #4306). |

## ja

| `clinosim/modules/order/anticoagulant_reversal.py` `anticoagulant_reversal_orders(reversal_block, home_medications, results, *, country, weight_kg, admission_time, encounter_id, patient_id, ordered_by)`、`prothrombin_complex_units_per_kg(inr)`、`factor_xa_reversal_regimen(drug, home_dose, country)` | プロトコルの `anticoagulant_reversal` から保留した在宅抗凝固薬の単回の中和オーダー、投与前 PT-INR に対するプロトロンビン複合体製剤の単位/kg、第Xa因子阻害薬とその用量に対するアンデキサネット アルファの用法 (`low` / `high`) (Issue #4306)。 |
