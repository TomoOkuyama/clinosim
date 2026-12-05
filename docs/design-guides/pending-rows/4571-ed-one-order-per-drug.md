---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| An ED or clinic visit gives a drug once: a `treatment[]` item of a drug the visit has already ordered (`codes.drugs.same_drug`, the catalog `drug_id` the record invariant `medication.ingredient_running_twice` compares; any route) is not placed (Issue #4571). The earlier order, the item listed first (in Japan the intravenous acetaminophen 1000 mg that replaces ketorolac in the low back pain order set, before its oral acetaminophen 1000 mg item), is given and states in a note that no second order was written ("One dose of Acetaminophen 1000mg in this visit; no second order of the drug written"). Both items were one-time doses within minutes of each other, 2000 mg in total; the acetaminophen package inserts give at most 1000 mg a dose with 4 to 6 hours or more between doses. The dropped item's probability and order time are still drawn, so the other orders of the visit keep their times. | `simulator/emergency.py::_ed_treatment_orders` (`_ed_order_of_same_drug`); note text `order_intent.ed_one_order_per_drug` in `locale/shared/narrative_phrases.yaml` | `tests/unit/simulator/test_ed_one_order_per_drug_4571.py` |

## ja

| 救急外来・外来の受診では 1 つの薬剤を 1 回だけ投与する。その受診ですでにオーダーした薬剤(`codes.drugs.same_drug`。記録の不変条件 `medication.ingredient_running_twice` が比べるカタログの `drug_id`。投与経路は問わない)の `treatment[]` 項目は発注しない(Issue #4571)。先に並ぶ項目のオーダー(日本の腰痛の指示セットでは、ケトロラクの代わりのアセトアミノフェン 1000mg 静注。経口のアセトアミノフェン 1000mg の項目より前)を投与し、2 つ目のオーダーを出さないことを注記に書く(「本受診でのアセトアミノフェン 1000mg は 1 回のみとし、同じ薬剤の 2 つ目のオーダーは出さない」)。両項目は数分違いの単回投与で計 2000mg だった。アセトアミノフェンの添付文書では 1 回 1000mg まで、投与間隔は 4〜6 時間以上である。発注しない項目の確率と発注時刻の乱数は従来どおり引くので、その受診の他のオーダーの時刻は変わらない。 | `simulator/emergency.py::_ed_treatment_orders`(`_ed_order_of_same_drug`)。注記の文言は `locale/shared/narrative_phrases.yaml` の `order_intent.ed_one_order_per_drug` | `tests/unit/simulator/test_ed_one_order_per_drug_4571.py` |
