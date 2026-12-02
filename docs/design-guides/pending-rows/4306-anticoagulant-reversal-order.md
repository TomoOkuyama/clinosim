---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A home anticoagulant a protocol holds at admission is reversed when the protocol authors `drugs.anticoagulant_reversal` (hemorrhagic stroke, Issue #4306): once the admission day's results are drawn, the entries whose catalog drug carries the antidote class of the held drug (`anticoagulant_reversal.yaml` `reversals`: warfarin, dabigatran, apixaban, rivaroxaban, and edoxaban in Japan only) are placed through the stay's drug-safety gate as one-time doses, 10 minutes after the latest PT-INR: the prothrombin complex concentrate at the units per kg of the pre-treatment PT-INR band (2 to below 4: 25, 4 to 6: 35, above 6: 50; weight capped at 100 kg; none below 2) beside the protocol's vitamin K, andexanet alfa as the label's low or high bolus and its two-hour infusion by the inhibitor and its last dose (the time since that dose taken as unknown), idarucizumab 5 g. | `order/anticoagulant_reversal.py::anticoagulant_reversal_orders` (`prothrombin_complex_units_per_kg`, `factor_xa_reversal_regimen`); `simulator/daily_loop.py::_reverse_held_anticoagulants`; rules in `modules/order/reference_data/anticoagulant_reversal.yaml` | `tests/unit/modules/order/test_anticoagulant_reversal_4306.py`, `tests/unit/simulator/test_anticoagulant_reversal_stay_4306.py` |

## ja

| プロトコルが `drugs.anticoagulant_reversal` を定める場合 (出血性脳卒中、Issue #4306)、入院時にプロトコルが保留した在宅の抗凝固薬を中和する: 入院日の検査結果が出た後、保留した薬の拮抗薬クラス (`anticoagulant_reversal.yaml` `reversals`: ワルファリン、ダビガトラン、アピキサバン、リバーロキサバン、日本のみエドキサバン) をカタログ上で持つ項目を、最新の PT-INR の 10 分後に単回投与として入院の安全ゲートを通して置く: プロトロンビン複合体製剤は投与前 PT-INR の区分ごとの単位/kg (2 以上 4 未満: 25、4〜6: 35、6 超: 50。体重は 100 kg まで、2 未満では投与しない) でプロトコルのビタミン K とともに、アンデキサネット アルファは阻害薬と最終の 1 回量による添付文書の低用量または高用量のボーラスとそれに続く 2 時間の点滴 (最終投与からの時間は不明として扱う)、イダルシズマブは 5 g。 | `order/anticoagulant_reversal.py::anticoagulant_reversal_orders` (`prothrombin_complex_units_per_kg`、`factor_xa_reversal_regimen`)、`simulator/daily_loop.py::_reverse_held_anticoagulants`、規則は `modules/order/reference_data/anticoagulant_reversal.yaml` | `tests/unit/modules/order/test_anticoagulant_reversal_4306.py`、`tests/unit/simulator/test_anticoagulant_reversal_stay_4306.py` |
