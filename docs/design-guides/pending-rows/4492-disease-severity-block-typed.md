---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The `severity` block of a disease protocol is checked at load by the model `SeverityBlock`, with `extra="forbid"` and strict types at every level: `distribution` holds the weights of exactly `mild`, `moderate` and `severe` (none negative, a positive sum), and each `modifiers` entry holds a `condition` known to the severity-modifier registry, optional `<category>_multiplier` values > 0 and an optional `note`. A misspelled key such as `severe_multipler` fails naming the file and the key path; `minimum_severity` must be a category (Issue #4492). | `clinosim/modules/disease/protocol_blocks.py::SeverityBlock`, through `clinosim/modules/disease/severity.py::_validate_severity_block`, called by `load_disease_protocol` | `tests/unit/modules/disease/test_protocol_blocks_4492.py`; `tests/unit/modules/disease/test_severity_validation.py` |

## ja

| disease プロトコルの `severity` ブロックは、読み込み時にモデル `SeverityBlock` (`extra="forbid"`、全階層で厳密な型) で検査する。`distribution` はちょうど `mild`、`moderate`、`severe` の重み (負でなく、合計が正) を持ち、`modifiers` の各項目は重症度修飾子のレジストリが知る `condition`、0 より大きい任意の `<category>_multiplier`、任意の `note` を持つ。`severe_multipler` のような綴り誤りのキーはファイルとキーのパスを示して失敗する。`minimum_severity` は重症度カテゴリでなければならない (Issue #4492)。 | `clinosim/modules/disease/protocol_blocks.py::SeverityBlock`、`clinosim/modules/disease/severity.py::_validate_severity_block` 経由で `load_disease_protocol` が呼ぶ | `tests/unit/modules/disease/test_protocol_blocks_4492.py`; `tests/unit/modules/disease/test_severity_validation.py` |
