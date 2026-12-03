---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 3. Shared tables"
section_ja: "## 3. 共有の表"
kind: row
---

## en

| Core code does not compare a disease id with a string it writes, nor hold a set of disease ids (modular-hooks design §8.1 scenario (c): adding a disease needs data only). A per-disease choice is a trait (row above), a block of the disease protocol (the operations of `procedure.alternatives`, drawn with one `rng.random()` per choice, every option but the last stating its probability; the stroke `sequela_code`) or a module's reference YAML that lists disease ids (`progress_symptoms.yaml` `withdrawal`, `cardiac_reports.yaml` `acute_mi_diseases`). What remains is an allow-list in the guard, each entry with its reason. | `clinosim/modules/procedure/engine.py::procedure_alternative`, `choose_by_probability`; `clinosim/modules/population/aging.py::_stroke_sequela_promotion`; `document/narrative/_progress_symptoms.py::progress_symptom_rules`; `imaging/cardiac_report.py::_is_acute_mi` | `tests/unit/modules/disease/test_no_disease_id_branches.py`, `tests/unit/modules/disease/test_disease_id_branches_4501.py` |

## ja

| コアのコードは疾患 ID をコード中に書いた文字列と比較せず、疾患 ID の集合も持たない (modular-hooks 設計 §8.1 のシナリオ (c): 疾患の追加はデータだけで済む)。疾患ごとの選択は trait (上の行)、疾患プロトコルのブロック (`procedure.alternatives` の術式。選択ごとに `rng.random()` を 1 回引き、最後以外の選択肢が確率を書く。脳卒中の `sequela_code`)、または疾患 ID を並べたモジュールの参照 YAML (`progress_symptoms.yaml` の `withdrawal`、`cardiac_reports.yaml` の `acute_mi_diseases`) とする。残るものはガードの許可リストに理由とともに置く。 | `clinosim/modules/procedure/engine.py::procedure_alternative`、`choose_by_probability`、`clinosim/modules/population/aging.py::_stroke_sequela_promotion`、`document/narrative/_progress_symptoms.py::progress_symptom_rules`、`imaging/cardiac_report.py::_is_acute_mi` | `tests/unit/modules/disease/test_no_disease_id_branches.py`、`tests/unit/modules/disease/test_disease_id_branches_4501.py` |
