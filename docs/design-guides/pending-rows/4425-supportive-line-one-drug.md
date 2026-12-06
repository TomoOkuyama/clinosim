---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A supportive line of a disease protocol is one order of one drug (Issue #4425): a medication line that declares no `drug_id` and names two catalog drugs ("Acetaminophen 1000mg IV + Fentanyl 50mcg IV PRN") is rejected when the protocol loads, as is one whose country variant (`locale_detail`) does, because the order would be coded as the first drug with the dose and cadence parsed from the whole text and the second drug would not be ordered; a class ("NSAIDs", "opioid") is not an order. Each drug is its own line with its own dose, route and frequency, and a drug the country's first-line block already orders is not placed again (Issue #3915). A line may state a `frequency` (a token of `codes/data/frequency-tokens.yaml`, checked at load) where its detail has none: a titrated infusion with no rate is `CONTINUOUS` (Issue #4335). | `modules/disease/protocol.py::_validate_supportive_drug_identity`, `codes/drugs.py::drugs_named`, `modules/order/engine.py::place_admission_orders` | `tests/unit/modules/order/test_supportive_line_one_drug_4425.py` |

## ja

| 疾患プロトコルの支持療法の行は 1 薬剤 1 オーダーである (Issue #4425)。`drug_id` を宣言せずカタログの薬剤を 2 つ名指す医薬品の行 (「Acetaminophen 1000mg IV + Fentanyl 50mcg IV PRN」) は、国別の差し替え (`locale_detail`) がそうである場合も含めて、プロトコルの読込み時に拒否する。そのままではオーダーは先頭の薬剤として符号化され、用量と頻度は全文から解析され、2 つ目の薬剤はオーダーされないためである。薬剤の分類 (「NSAIDs」「opioid」) はオーダーではない。薬剤ごとに独立した行とし、それぞれが自身の用量・経路・頻度を持つ。その国の第一選択ブロックが既にオーダーする薬剤は重ねて置かない (Issue #3915)。行は詳細に頻度が無い場合に限り `frequency` (`codes/data/frequency-tokens.yaml` のトークン。読込み時に検証) を持てる。速度の無い用量調整の持続輸液は `CONTINUOUS` とする (Issue #4335)。 | `modules/disease/protocol.py::_validate_supportive_drug_identity`、`codes/drugs.py::drugs_named`、`modules/order/engine.py::place_admission_orders` | `tests/unit/modules/order/test_supportive_line_one_drug_4425.py` |
