---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/observation/engine.py` `anticoagulation_indication(diseases, chronic_conditions)` | The indication a patient on an anticoagulant is treated for (the stay's disease protocol, else the patient's chronic condition), passed as `indication` to `determine_flag` / `therapeutic_range` to choose the therapeutic range row (Issue #4372). |

## ja

| `clinosim/modules/observation/engine.py` `anticoagulation_indication(diseases, chronic_conditions)` | 抗凝固薬を服用している患者の適応 (入院の疾患プロトコル、無ければ患者の慢性疾患)。`determine_flag` / `therapeutic_range` に `indication` として渡し、治療域の行を選ぶ (Issue #4372)。 |
