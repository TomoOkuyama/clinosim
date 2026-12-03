---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/modules/disease/protocol_blocks.py` `validate_blocks(disease_id, data, source=...)` / `block_problems(block, adapter, value)` | The shape check of the nested blocks of a disease protocol (unknown keys and wrong types fail at any depth, naming the file and key path); the blocks are only read, so key order and absent keys are kept. |

## ja

| `clinosim/modules/disease/protocol_blocks.py` `validate_blocks(disease_id, data, source=...)` / `block_problems(block, adapter, value)` | disease プロトコルの入れ子ブロックの形の検査 (どの深さでも未知のキー・型の誤りはファイルとキーのパスを示して失敗)。ブロックは読むだけなので、キーの順序と無いキーは保たれる。 |
