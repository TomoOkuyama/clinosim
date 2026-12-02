---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A disease or encounter protocol may hold a top-level `planned:` block: authored data for behavior that is intended but not yet modelled, written at the path it will have once modelled (for example `planned: {order_protocols: {trigger_orders: [...]}}`). The typed model accepts any content there (`planned: dict[str, Any]`, left out of `model_dump()`); an unknown key outside it still fails the load. No generator reads it: the encounter loaders return the protocol without it, and only `clinosim/datafiles.py` names the key. The dotted paths of its leaves are listed per file, and the configuration guard prints their total. | `clinosim/datafiles.py::planned_keys`, `planned_keys_report`, `without_planned`; `DiseaseProtocol.planned` (`clinosim/modules/disease/protocol.py`), `EncounterConditionProtocol.planned` (`clinosim/modules/encounter/protocol.py`) | `tests/unit/test_configuration_spec_guards.py::test_no_generator_reads_the_planned_block`, `::test_planned_keys_report`; `tests/unit/modules/disease/test_planned_block_4482.py`, `tests/unit/modules/encounter/test_planned_block_4482.py` |

## ja

| 疾患プロトコルと受診プロトコルはトップレベルに `planned:` ブロックを持てる。意図しているがまだモデル化されていない挙動のために書かれたデータを、モデル化後に置かれるパスのまま書く (例: `planned: {order_protocols: {trigger_orders: [...]}}`)。型付きモデルはその中身を何でも受け入れ (`planned: dict[str, Any]`、`model_dump()` には含めない)、ブロックの外の未知キーは従来どおり読み込みで失敗する。生成コードはこれを読まない。受診プロトコルのローダーはブロックを除いたプロトコルを返し、キー名を書くのは `clinosim/datafiles.py` だけである。葉のドット区切りパスをファイルごとに列挙し、設定ガードがその総数を出力する。 | `clinosim/datafiles.py::planned_keys`, `planned_keys_report`, `without_planned`; `DiseaseProtocol.planned` (`clinosim/modules/disease/protocol.py`), `EncounterConditionProtocol.planned` (`clinosim/modules/encounter/protocol.py`) | `tests/unit/test_configuration_spec_guards.py::test_no_generator_reads_the_planned_block`, `::test_planned_keys_report`; `tests/unit/modules/disease/test_planned_block_4482.py`, `tests/unit/modules/encounter/test_planned_block_4482.py` |
