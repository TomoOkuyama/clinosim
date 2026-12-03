---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The `drugs` block of a disease protocol is checked at load by the models of `disease/protocol_blocks.py` (Issue #4495): a drug block is a list of entries, or a mapping of country lists keyed by the disease-YAML country slots (`japan` / `us`) beside the block settings `_indication_tag`, `continue_at_discharge`, `exclusive_classes`, `select` (`all` / `one_of`), `indication` and `start_timing`; a drug entry has the keys its readers use (`drug_id`, `dose`, `route`, `frequency`, `duration_days` > 0, `dose_text`, `instruction`, `renal_adjustment` keyed `eGFR_below_<n>` / `eGFR_<low>_<high>`, `home_dose: resume`, `start_dose`, `step_down`, `type` `medication` / `procedure`, and the others listed on `DrugEntry`). An unknown key in a block or an entry fails naming the file and the key path. The cross-key drug rules (route and duration fallbacks, step-down, discharge dose schema, escalation type signal, localized-dose key typos, name-only drugs, supportive fluid identity, route vocabulary, inline JP codes) stay the validators of `disease/protocol.py`, which run before the model with their messages. `alternatives_by_indication` reads the country's slot through `countries.country_slot(..., scheme="legacy_japan")`. | `clinosim/modules/disease/protocol_blocks.py` (`DrugEntry`, `DrugBlockSettings`, `drugs_problems`), through `validate_blocks`; `clinosim/modules/disease/protocol.py::alternatives_by_indication` | `tests/unit/modules/disease/test_protocol_blocks_4495.py` |

## ja

| disease プロトコルの `drugs` ブロックは、読み込み時に `disease/protocol_blocks.py` のモデルで検査する (Issue #4495)。薬剤ブロックは項目の一覧か、疾患 YAML の国スロット (`japan` / `us`) をキーとする国別一覧と、ブロックの設定 `_indication_tag`、`continue_at_discharge`、`exclusive_classes`、`select` (`all` / `one_of`)、`indication`、`start_timing` からなるマップである。薬剤項目は読み手が使うキー (`drug_id`、`dose`、`route`、`frequency`、0 より大きい `duration_days`、`dose_text`、`instruction`、`eGFR_below_<n>` / `eGFR_<low>_<high>` をキーとする `renal_adjustment`、`home_dose: resume`、`start_dose`、`step_down`、`medication` / `procedure` の `type`、その他 `DrugEntry` に列挙したもの) を持つ。ブロックや項目の未知のキーはファイルとキーのパスを示して失敗する。キーをまたぐ薬剤の規則 (route と期間の既定値、step-down、退院時用量の形式、escalation の type、ローカライズ用量キーの綴り誤り、名前だけの薬剤、supportive の輸液の識別、route の語彙、JP コードの直書き) は `disease/protocol.py` の検証関数のままで、モデルより先に動き、それぞれのメッセージを保つ。`alternatives_by_indication` は国のスロットを `countries.country_slot(..., scheme="legacy_japan")` で読む。 | `clinosim/modules/disease/protocol_blocks.py` (`DrugEntry`、`DrugBlockSettings`、`drugs_problems`)、`validate_blocks` 経由; `clinosim/modules/disease/protocol.py::alternatives_by_indication` | `tests/unit/modules/disease/test_protocol_blocks_4495.py` |
