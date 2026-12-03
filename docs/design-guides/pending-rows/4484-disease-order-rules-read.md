---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The order-protocol rules of a disease protocol outside `planned:` are the ones the order engine places (Issue #4484): `order_protocols` holds only `admission_orders` (`labs`, `imaging`, `supportive`) and `daily_monitoring` (`labs`), and a course archetype has no `triggers`. The trigger orders, the free-text discharge criteria, the other monitoring and admission items and the archetype triggers are kept under `planned.order_protocols` and `planned.course_archetypes.<name>.triggers`; implementing one is a new clinical rule, per disease and with sources. | `clinosim/modules/order/engine.py` (`place_admission_orders`, `place_daily_lab_orders`) | `tests/unit/modules/disease/test_unread_order_protocol_rules_4484.py`; `tests/unit/test_disease_yaml_key_coverage.py` |

## ja

| 疾患プロトコルの `planned:` の外にあるオーダープロトコルの規則は、オーダーエンジンが発行するものだけである (Issue #4484)。`order_protocols` は `admission_orders` (`labs`、`imaging`、`supportive`) と `daily_monitoring` (`labs`) だけを持ち、経過アーキタイプは `triggers` を持たない。トリガーオーダー、自由記述の退院基準、その他のモニタリング項目と入院時項目、アーキタイプのトリガーは `planned.order_protocols` と `planned.course_archetypes.<name>.triggers` の下に残す。これらを実装することは疾患ごとの出典を伴う新しい臨床規則である。 | `clinosim/modules/order/engine.py` (`place_admission_orders`、`place_daily_lab_orders`) | `tests/unit/modules/disease/test_unread_order_protocol_rules_4484.py`; `tests/unit/test_disease_yaml_key_coverage.py` |
