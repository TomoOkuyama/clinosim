---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| Every top-level block of a disease protocol outside `planned:` has a reader (Issue #4483). The incidence, seasonal curve and risk multipliers of a disease are read from `locale/<cc>/demographics.yaml` only, so a disease YAML has no `incidence` block and the model rejects one. `outcome_benchmarks` holds per country only `in_hospital_mortality` and `thirty_day_readmission`, and `expected_lab_distributions` only `admission`, the list of the key admission lab names. Unread intent (presenting symptoms, drug interactions, expected lab and vital distributions, the other benchmark targets, vaccine protection, arrival time-of-day patterns) is kept under `planned:`. | `DiseaseProtocol` (`clinosim/modules/disease/protocol.py`) | `tests/unit/modules/disease/test_unread_top_level_blocks_4483.py`; `tests/unit/test_disease_yaml_key_coverage.py` |

## ja

| 疾患プロトコルの `planned:` の外にあるトップレベルのブロックには、すべて読み手がある (Issue #4483)。疾患の発生率、季節変動、リスク乗数は `locale/<cc>/demographics.yaml` からのみ読むため、疾患 YAML は `incidence` ブロックを持たず、モデルはそれを拒否する。`outcome_benchmarks` は国ごとに `in_hospital_mortality` と `thirty_day_readmission` だけを持ち、`expected_lab_distributions` は `admission` (入院時の主要検査名のリスト) だけを持つ。読まれない意図 (主訴症状、薬物相互作用、検査値とバイタルの想定分布、その他のベンチマーク目標、ワクチンの予防効果、来院時刻のパターン) は `planned:` の下に残す。 | `DiseaseProtocol` (`clinosim/modules/disease/protocol.py`) | `tests/unit/modules/disease/test_unread_top_level_blocks_4483.py`; `tests/unit/test_disease_yaml_key_coverage.py` |
