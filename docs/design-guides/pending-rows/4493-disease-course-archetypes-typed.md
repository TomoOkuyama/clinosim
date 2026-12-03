---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The `course_archetypes` and `archetype_modifiers` blocks of a disease protocol are checked by `DiseaseProtocol` itself (so every constructed protocol is checked, a loaded one included) against the models of `disease/protocol_blocks.py`, with `extra="forbid"` and strict types at every level: an archetype has an optional `probability` in [0, 1] (no sum rule: the weights are normalized), `description`, `trajectory` (state variable -> day >= 0 -> delta), and `order_modifications` / `treatment_modifications` keyed by `day_<n>`; an order day step has `add_labs` / `add_imaging`; a treatment day step has `start` (keyed by a disease-YAML country slot or `all`), `stop`, `stop_action` (only beside a non-empty `stop`) and `complication_treatment` (exactly `complication` and a non-empty `actions` list); a modifier has `condition`, `effect` and an optional `note`. The error names the file and the key path (Issue #4493). The trajectory variable names, the modifier conditions and the archetype names an effect targets are checked by `validate_course_archetypes` and `validate_archetype_modifiers` of `clinical_course.engine`, called by the same validator. | `clinosim/modules/disease/protocol_blocks.py::validate_course_archetype_blocks`, called by `DiseaseProtocol` | `tests/unit/modules/disease/test_protocol_blocks_4493.py` |

## ja

| disease プロトコルの `course_archetypes` と `archetype_modifiers` ブロックは、`DiseaseProtocol` 自身が `disease/protocol_blocks.py` のモデル (`extra="forbid"`、全階層で厳密な型) で検査する (構築したプロトコルはすべて検査され、読み込んだものも含む)。archetype は任意の `probability` ([0, 1]。重みは正規化されるので合計の規則はない)、`description`、`trajectory` (状態変数 -> 0 以上の日 -> 変化量)、`day_<n>` をキーとする `order_modifications` / `treatment_modifications` を持つ。オーダーの日ステップは `add_labs` / `add_imaging` を、治療の日ステップは `start` (疾患 YAML の国スロットか `all` をキーとする)、`stop`、`stop_action` (空でない `stop` と並ぶときだけ)、`complication_treatment` (ちょうど `complication` と空でない `actions` の一覧) を持ち、modifier は `condition`、`effect`、任意の `note` を持つ。エラーはファイルとキーのパスを名指す (Issue #4493)。trajectory の状態変数名、modifier の条件、effect が対象とする archetype 名は、同じ検証から呼ぶ `clinical_course.engine` の `validate_course_archetypes` と `validate_archetype_modifiers` が検査する。 | `clinosim/modules/disease/protocol_blocks.py::validate_course_archetype_blocks`、`DiseaseProtocol` が呼ぶ | `tests/unit/modules/disease/test_protocol_blocks_4493.py` |
