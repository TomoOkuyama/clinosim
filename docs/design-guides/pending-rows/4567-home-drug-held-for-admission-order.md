---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
---

## en

| A continued home medication and an admission order of the same drug (`codes.drugs.same_drug`, the catalog `drug_id` the record invariant `medication.ingredient_running_twice` compares) in another route class are not both placed (Issue #4567; therapeutic duplication): the admission order, the inpatient treatment plan, runs unchanged and states in a note the home medication it replaces ("Replaces the home medication Acetaminophen 500mg"), and the home order is held on admission: not placed, and logged on the patient's safety-skip log as a hold at the admission time with the reason `Therapeutic duplication: home drug replaced by the inpatient order of the same drug` (`medication_hold_reasons.yaml`; a change, not a stop, so no admission stop marker ends the drug, and the narrative words it as "replaced by the inpatient order of the same drug"). Example: the home acetaminophen 500 mg PO TID of a sepsis stay beside the protocol's acetaminophen 1000 mg IV q6h PRN. The home medication stays on the home-medication list and the discharge prescription. Applied after the admission drug-safety gate, after the same-route rule of Issue #4041; draws nothing. | `simulator/medication_pipeline.py::reconcile_home_and_admission_orders` (`_hold_home_for_admission_order`, `HOME_DUPLICATE_HOLD_REASON`; called in `simulator/inpatient.py`); reason displays in `locale/shared/medication_hold_reasons.yaml` | `tests/unit/simulator/test_home_drug_held_for_protocol_order_4567.py`, `tests/invariants/` (`medication.ingredient_running_twice`) |

## ja

| 継続する在宅薬と、同じ薬剤(`codes.drugs.same_drug`。記録の不変条件 `medication.ingredient_running_twice` が比べるカタログの `drug_id`)で別の投与経路区分の入院時オーダーは両方を発注しない(Issue #4567。重複投与)。入院時オーダー(入院中の治療方針)をそのまま続け、どの在宅薬の代わりかを注記に書き(「持参薬のアセトアミノフェン 500mg から本オーダーに切り替え」)、在宅薬のオーダーは入院時に保留する。発注せず、患者の安全スキップ記録に入院時刻の保留として理由 `Therapeutic duplication: home drug replaced by the inpatient order of the same drug` (`medication_hold_reasons.yaml`)とともに記録する。中止ではなく変更なので、入院時の中止マーカーは書かず、叙述は「入院中の同一薬剤オーダーに切り替え」と書く。例: 敗血症の入院で、在宅のアセトアミノフェン 500mg 経口 1 日 3 回と、プロトコルのアセトアミノフェン 1000mg 静注 6 時間毎頓用。在宅薬は在宅薬リストと退院処方に残る。入院時の薬剤安全ゲートの後、Issue #4041 の同一経路の規則の後に適用する。乱数は引かない。 | `simulator/medication_pipeline.py::reconcile_home_and_admission_orders`(`_hold_home_for_admission_order`、`HOME_DUPLICATE_HOLD_REASON`。`simulator/inpatient.py` から呼ぶ)。理由の表示は `locale/shared/medication_hold_reasons.yaml` | `tests/unit/simulator/test_home_drug_held_for_protocol_order_4567.py`、`tests/invariants/`(`medication.ingredient_running_twice`) |
