---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The nested blocks of a disease protocol are checked at load by the models of `disease/protocol_blocks.py`, with `extra="forbid"` and strict types at every depth, after every other load check; the error names the file and the key path of each problem. The check only reads the blocks: the protocol exposes them as the dicts written, with no default added (Issue #4491, design section 6.5). The identity blocks: `icd_codes` (ICD-10 shaped codes, variant weights >= 0), `target_los` and `outcome_benchmarks` (keyed by the disease-YAML country slots `country_slot(..., scheme="legacy_japan")`, severities `mild` / `moderate` / `severe`, `min <= mean <= max`, rates in [0, 1]), `procedure` (one model for the protocol's operation and a `by_diagnosis` override, `none` for no operation), `external_cause` (keyed by the lower-case country code its reader uses) and `secondary_diagnosis` (ICD-shaped codes with weights > 0), and `medication_holds` (`MedicationHoldSpec`). | `clinosim/modules/disease/protocol_blocks.py::validate_blocks`, called last by `clinosim/modules/disease/protocol.py::load_disease_protocol` | `tests/unit/modules/disease/test_protocol_blocks_4491.py` |

## ja

| disease プロトコルの入れ子ブロックは、読み込み時に他のすべての検査の後で `disease/protocol_blocks.py` のモデル (`extra="forbid"`、全階層で厳密な型) で検査する。エラーは問題ごとにファイルとキーのパスを名指す。検査はブロックを読むだけで、プロトコルはブロックを書かれた dict のまま、既定値を足さずに公開する (Issue #4491、設計 6.5 節)。識別用のブロック: `icd_codes` (ICD-10 の形のコード、variant の重みは 0 以上)、`target_los` と `outcome_benchmarks` (疾患 YAML の国スロット `country_slot(..., scheme="legacy_japan")` をキーとし、重症度は `mild` / `moderate` / `severe`、`min <= mean <= max`、率は [0, 1])、`procedure` (プロトコルの手術と `by_diagnosis` の上書きに共通の 1 つのモデル。手術なしは `none`)、`external_cause` (読み手が使う小文字の国コードをキーとする) と `secondary_diagnosis` (ICD の形のコードと 0 より大きい重み)、`medication_holds` (`MedicationHoldSpec`)。 | `clinosim/modules/disease/protocol_blocks.py::validate_blocks`、`clinosim/modules/disease/protocol.py::load_disease_protocol` が最後に呼ぶ | `tests/unit/modules/disease/test_protocol_blocks_4491.py` |
