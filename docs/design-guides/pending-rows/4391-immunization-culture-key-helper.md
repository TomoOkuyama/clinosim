---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 8. FHIR building (Layer 4)"
section_ja: "## 8. FHIR の組み立て (Layer 4)"
kind: row
---

## en

| `clinosim/modules/output/fhir_r4/lib/ids.py` `immunization_structural_key` / `immunization_occurrences`, `culture_structural_key` / `culture_occurrences`, `susceptibility_structural_key` / `susceptibility_occurrences` | The keys of an Immunization (patient, vaccine code, date), of a microbiology culture (encounter, specimen, collection time; the Specimen, organism, susceptibility and report ids derive from it) and of a susceptibility result (culture key, antibiotic); a rank among twins, never list position (Issue #4391). |

## ja

| `clinosim/modules/output/fhir_r4/lib/ids.py` `immunization_structural_key` / `immunization_occurrences`, `culture_structural_key` / `culture_occurrences`, `susceptibility_structural_key` / `susceptibility_occurrences` | Immunization (患者・ワクチンコード・日付)、微生物検査の培養 (受診・検体・採取時刻。Specimen・菌・感受性・レポートの id はこれから導く)、感受性結果 (培養キー・抗菌薬) のキー。双子の中での順位を使い、リスト位置は使わない (Issue #4391)。 |
