---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The `order_protocols`, `diagnostic`, top-level `likelihood_ratios` and `expected_lab_distributions` blocks of a disease protocol are checked at load by the models of `disease/protocol_blocks.py` (Issue #4494), replacing their key allowlists in the test suite: `order_protocols` has `admission_orders` (`labs`, `imaging`, `supportive`) and `daily_monitoring` (`labs`); `diagnostic` has `diagnostic_difficulty`, `differential` (candidates with an ICD-shaped code and a prior in [0, 1]), `confirmation_threshold`, `diagnosis_progression` (`[threshold, ICD code, name]` steps) and `likelihood_ratios` (`pos` / `neg` > 0 per candidate); the top-level table has `positive_LR` / `negative_LR` > 0 per candidate and an optional `note` per finding; `expected_lab_distributions` has the `admission` lab names. Both likelihood-ratio locations are modelled as they are. An unknown key at any level fails naming the file and the key path. | `clinosim/modules/disease/protocol_blocks.py` (`OrderProtocolsBlock`, `DiagnosticBlock`, `ExpectedLabDistributions`), through `validate_blocks` | `tests/unit/modules/disease/test_protocol_blocks_4494.py` |

## ja

| disease プロトコルの `order_protocols`、`diagnostic`、トップレベルの `likelihood_ratios`、`expected_lab_distributions` ブロックは、読み込み時に `disease/protocol_blocks.py` のモデルで検査する (Issue #4494。テストスイートのキー許可リストを置き換える)。`order_protocols` は `admission_orders` (`labs`、`imaging`、`supportive`) と `daily_monitoring` (`labs`) を持つ。`diagnostic` は `diagnostic_difficulty`、`differential` (ICD の形のコードと [0, 1] の事前確率を持つ候補)、`confirmation_threshold`、`diagnosis_progression` (`[閾値, ICD コード, 名前]` の段階)、`likelihood_ratios` (候補ごとに 0 より大きい `pos` / `neg`) を持つ。トップレベルの表は候補ごとに 0 より大きい `positive_LR` / `negative_LR` と、所見ごとに任意の `note` を持つ。`expected_lab_distributions` は `admission` の検査名を持つ。尤度比の 2 つの置き場所はそのままモデル化する。どの階層でも未知のキーはファイルとキーのパスを示して失敗する。 | `clinosim/modules/disease/protocol_blocks.py` (`OrderProtocolsBlock`、`DiagnosticBlock`、`ExpectedLabDistributions`)、`validate_blocks` 経由 | `tests/unit/modules/disease/test_protocol_blocks_4494.py` |
