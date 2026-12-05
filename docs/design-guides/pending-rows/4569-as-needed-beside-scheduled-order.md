---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
---

## en

| During the stay one order per drug runs (Issue #4569): an as-needed (PRN) order of a drug whose scheduled order runs when it is placed (`running_order` over the stay's orders: a continued home medication or an admission order, of any route) is not placed, because the scheduled doses already cover the as-needed use (the ordering of the Issue #4041 row), and the running scheduled order states it in a note ("Scheduled Acetaminophen 500mg continued; no separate as-needed order written"). Example: the acetaminophen 500 mg PO q6h PRN for fever of a co-disease recognised on hospital day 2 beside the home acetaminophen TID or the admission's scheduled acetaminophen. Applied where the daily loop places an order (`_place_medication_orders`, before the drug-safety gate) and to the orders of a co-disease treated from the admission (`co_disease_orders`, against the primary disease's admission orders; a continued home order is compared by the Issue #4041 rule). An as-needed order beside another as-needed order of the drug, or once a stop marker ended the scheduled course, is placed as before. Draws nothing. | `simulator/medication_pipeline.py::scheduled_order_covering` (called in `simulator/daily_loop.py::_place_medication_orders` and `simulator/mixed_condition.py::co_disease_orders`); note text `order_intent.scheduled_order_covers_as_needed` in `locale/shared/narrative_phrases.yaml` | `tests/unit/simulator/test_one_running_order_in_stay_4569.py`, `tests/invariants/` (`medication.ingredient_running_twice`) |

## ja

| 入院中、1 つの薬剤について動いているオーダーは 1 つとする(Issue #4569)。発注時点でその薬剤の定時オーダー(入院中のオーダーに対する `running_order`。継続する在宅薬または入院時オーダーで、投与経路は問わない)が動いている場合、頓用(PRN)オーダーは発注しない。定時の投与が頓用の用途をすでに満たすためである(Issue #4041 の行の順位と同じ)。動いている定時オーダーにはその旨を注記する(「アセトアミノフェン 500mg を定時で継続し、別の頓用指示は出さない」)。例: 入院 2 日目に認識された併存疾患の発熱時アセトアミノフェン 500mg 経口 6 時間毎頓用と、在宅のアセトアミノフェン 1 日 3 回または入院時の定時アセトアミノフェン。日々のループがオーダーを発注する箇所(`_place_medication_orders`。薬剤安全ゲートの前)と、入院時から治療する併存疾患のオーダー(`co_disease_orders`。主疾患の入院時オーダーと比べる。継続する在宅薬のオーダーは Issue #4041 の規則で比べる)に適用する。同じ薬剤の別の頓用オーダーがある場合や、中止マーカーで定時の投与経過が終わった後は、従来どおり発注する。乱数は引かない。 | `simulator/medication_pipeline.py::scheduled_order_covering`(`simulator/daily_loop.py::_place_medication_orders` と `simulator/mixed_condition.py::co_disease_orders` から呼ぶ)。注記の文言は `locale/shared/narrative_phrases.yaml` の `order_intent.scheduled_order_covers_as_needed` | `tests/unit/simulator/test_one_running_order_in_stay_4569.py`、`tests/invariants/`(`medication.ingredient_running_twice`) |
