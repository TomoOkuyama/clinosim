---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A protocol's instruction that a supportive line follows thiamine is placed only where thiamine is ordered ahead of it (Issue #4426): every `order_protocols.admission_orders.supportive` line whose detail or `dose_text` names thiamine has a thiamine entry in the same country's `drugs.first_line` block, which `place_admission_orders` places before the supportive block. The alcohol withdrawal saline ("NS with thiamine given first", 「チアミン投与後に投与」) follows thiamine 100 mg IV daily for 3 days in the US and thiamine chloride hydrochloride 50 mg IV daily for 3 days in JP (メタボリン注射液50mg, YJ 3121400A4070; the PMDA package insert, 6. 用法及び用量: 「通常、成人1日1～50mgを皮下、筋肉内又は静脈内注射する。」; the 3-day course is a model choice). | data `modules/disease/reference_data/alcohol_withdrawal.yaml`, `codes/data/drugs.yaml`; `modules/order/engine.py::place_admission_orders` | `tests/unit/modules/disease/test_thiamine_before_fluid_4426.py` |

## ja

| 支持療法の行がチアミンの後に投与するというプロトコルの指示は、チアミンがその前にオーダーされる場合にだけ置く (Issue #4426)。詳細または `dose_text` がチアミンを挙げる `order_protocols.admission_orders.supportive` の行には、同じ国の `drugs.first_line` にチアミンの項目があり、`place_admission_orders` はそれを支持療法の前に出す。アルコール離脱の生理食塩液 (「NS with thiamine given first」、「チアミン投与後に投与」) は、US ではチアミン 100 mg 1 日 1 回 3 日間静注、JP ではチアミン塩化物塩酸塩 50 mg 1 日 1 回 3 日間静注 (メタボリン注射液50mg、YJ 3121400A4070。PMDA 添付文書 6. 用法及び用量「通常、成人1日1～50mgを皮下、筋肉内又は静脈内注射する。」。3 日間はモデルの選択) の後に投与する。 | データ `modules/disease/reference_data/alcohol_withdrawal.yaml`、`codes/data/drugs.yaml`。`modules/order/engine.py::place_admission_orders` | `tests/unit/modules/disease/test_thiamine_before_fluid_4426.py` |
