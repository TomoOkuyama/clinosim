---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 8. FHIR building (Layer 4)"
section_ja: "## 8. FHIR の組み立て (Layer 4)"
kind: row
---

## en

| `clinosim/modules/output/fhir_r4/lib/dosage.py` `iv_administration_minutes(display_name, *, route, drug_id, frequency, dose_text)` | Minutes one IV administration runs for, as `augment_iv_dosage_with_rate` times it: the catalog's `duration_min` of a timed (`bolus`) infusion in the mode the order decides; `None` for another route, a dose text that states a rate, a push or a continuous infusion. The chemotherapy visit sequences its drugs and sizes its Procedure from it (Issue #4397). |

## ja

| `clinosim/modules/output/fhir_r4/lib/dosage.py` `iv_administration_minutes(display_name, *, route, drug_id, frequency, dose_text)` | 1 回の静注の投与時間(分)を `augment_iv_dosage_with_rate` と同じ判断で返す: オーダーが決める投与方式で時間を定める(`bolus`)静注ならカタログの `duration_min`。静注以外の経路、速度を書いた用量テキスト、ワンショット(push)、持続静注では `None`。化学療法の受診は薬の順序と Procedure の長さをこれで決める (Issue #4397)。 |
