---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 3. Shared tables"
section_ja: "## 3. 共有の表"
kind: row
---

## en

| A clinical property of a disease that core code reads is a trait in the disease YAML (`traits:`), read through the protocol (`DiseaseProtocol.traits`) or by disease id (`traits_of`), never a set of disease ids written in Python (modular-hooks design §3.2, §8.1 scenario (c)). The block is checked at load (`extra="forbid"`, strict types); an unknown trait names the file and the key. An id without a disease protocol has every trait at its default. Traits are read: a key nothing reads goes under `planned:`. Traits: `emergency_priority` (`Encounter.priority = "EM"`), `critical_monitoring_days` (q1-2h vital signs in the first days), `respiratory_monitoring` (continuous SpO2), `neurological_hypoperfusion` (mild hypoperfusion lowers the level of consciousness). | `clinosim/modules/disease/traits.py` (`DiseaseTraits`, `validate_traits`, `traits_of`, `diseases_with_trait`); `disease/acuity.py` (derived `EMERGENCY_PRIORITY_DISEASES`, `CRITICAL_MONITORING_DISEASES`) | `tests/unit/modules/disease/test_disease_traits_4499.py` |

## ja

| コアのコードが読む疾患の臨床的な性質は、疾患 YAML の trait (`traits:`) とし、プロトコル (`DiseaseProtocol.traits`) か疾患 ID (`traits_of`) で読む。Python に疾患 ID の集合を書かない (modular-hooks 設計 §3.2、§8.1 のシナリオ (c))。ブロックは読み込み時に検査し (`extra="forbid"`、厳密な型)、未知の trait はファイルとキーを名指して失敗する。疾患プロトコルのない ID はすべての trait が既定値になる。trait は読まれるものであり、どのコードも読まないキーは `planned:` の下に置く。trait: `emergency_priority` (`Encounter.priority = "EM"`)、`critical_monitoring_days` (入院初期の 1-2 時間ごとのバイタルサイン)、`respiratory_monitoring` (持続 SpO2)、`neurological_hypoperfusion` (軽度の低灌流で意識レベルが下がる)。 | `clinosim/modules/disease/traits.py` (`DiseaseTraits`、`validate_traits`、`traits_of`、`diseases_with_trait`)、`disease/acuity.py` (導出される `EMERGENCY_PRIORITY_DISEASES`、`CRITICAL_MONITORING_DISEASES`) | `tests/unit/modules/disease/test_disease_traits_4499.py` |
