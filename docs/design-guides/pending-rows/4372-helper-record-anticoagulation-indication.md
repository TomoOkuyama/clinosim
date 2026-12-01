---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/observation/engine.py` `record_anticoagulation_indication(record)` | The same indication read from a CIF record (its first ground-truth disease and its patient's chronic conditions), for code that runs after the simulation: the FHIR reference range and the enrichers (Issue #4372). |

## ja

| `clinosim/modules/observation/engine.py` `record_anticoagulation_indication(record)` | 同じ適応を CIF レコード (最初の ground-truth 疾患と患者の慢性疾患) から読む。シミュレーション後に動くコード (FHIR の基準範囲、enricher) が使う (Issue #4372)。 |
