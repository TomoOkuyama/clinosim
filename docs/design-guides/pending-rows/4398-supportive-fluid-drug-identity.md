---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A supportive order's drug is the drug its protocol line declares, never a catalog name found inside the free-text detail (Issue #4398). An `order_protocols.admission_orders.supportive` line of type `IV_fluid` carries `drug_id` (`normal_saline`, `lactated_ringer_solution`; an electrolyte solution of the catalog), which the protocol loader requires and validates; the order takes it as its `drug_id`, and every MAR administration of the order records the order's `drug_id` rather than resolving its name again, so "IV_fluid: NS with thiamine given first" is saline in the order, its administrations and its MedicationRequest, and the thiamine is its own first-line order where the protocol has one (US and JP; JP since Issue #4426). The order keeps its name `<type>: <detail>`, which `maintenance_iv_fluid.yaml` (`order_display_prefix`) still reads to select maintenance fluids. | `modules/order/engine.py::place_admission_orders`, `modules/order/mar.py::generate_mar`, `modules/disease/protocol.py::_validate_supportive_drug_identity` | `tests/unit/modules/order/test_supportive_fluid_drug_identity_4398.py` |

## ja

| 支持療法オーダーの薬剤は、プロトコルの行が宣言した薬剤であり、自由記述の詳細に含まれるカタログ上の名称から決めない (Issue #4398)。`order_protocols.admission_orders.supportive` の `IV_fluid` 行は `drug_id` (`normal_saline`、`lactated_ringer_solution` などカタログの電解質液) を持ち、プロトコルの読込みが必須とし検証する。オーダーはそれを自身の `drug_id` とし、オーダーの各 MAR 投与記録は名称から再解決せずオーダーの `drug_id` を記録する。そのため「IV_fluid: NS with thiamine given first」はオーダー、投与記録、MedicationRequest のいずれでも生理食塩液であり、チアミンはプロトコルが持つ場合 (US と JP。JP は Issue #4426 から) は独立した第一選択のオーダーである。オーダーの名称 `<type>: <detail>` は維持され、`maintenance_iv_fluid.yaml` の `order_display_prefix` が維持輸液の選択に引き続き読む。 | `modules/order/engine.py::place_admission_orders`、`modules/order/mar.py::generate_mar`、`modules/disease/protocol.py::_validate_supportive_drug_identity` | `tests/unit/modules/order/test_supportive_fluid_drug_identity_4398.py` |
