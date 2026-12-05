---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 5. Stopping orders"
section_ja: "## 5. オーダーの中止"
kind: row
---

## en

| An order a later order of its drug replaced before any dose of it was given ends at the switch, not at the discharge (Issue #4569): `supersede_orders` sets the end of a replaced order with no end and no dose kept to the switch (the new order's time, or its first dose when earlier), so `close_orders_at_discharge` does not give it the discharge time. Example: the oral pantoprazole of a US gastrointestinal-bleed admission, replaced five minutes later by the intravenous pantoprazole infusion, ran on the record until the discharge beside the infusion. A replaced order that was given still ends at its last dose. Draws nothing. | `modules/order/supersede.py::supersede_orders` (`_end_replaced_orders`) | `tests/unit/simulator/test_one_running_order_in_stay_4569.py` |

## ja

| 最初の投与の前に同じ薬剤の後のオーダーに置き換えられたオーダーは、退院時刻ではなく切り替えの時刻に終わる(Issue #4569)。`supersede_orders` は、終了時刻がなく残る投与もない置き換えられたオーダーの終了時刻を切り替えの時刻(新しいオーダーの時刻、またはそれより早い場合はその最初の投与)とする。このため `close_orders_at_discharge` が退院時刻を与えない。例: 米国の消化管出血の入院で、入院時の経口パントプラゾールが 5 分後のパントプラゾール静注持続投与に置き換えられたが、記録上は持続投与と並んで退院まで続いていた。投与されたうえで置き換えられたオーダーは、従来どおり最後の投与で終わる。乱数は引かない。 | `modules/order/supersede.py::supersede_orders`(`_end_replaced_orders`) | `tests/unit/simulator/test_one_running_order_in_stay_4569.py` |
