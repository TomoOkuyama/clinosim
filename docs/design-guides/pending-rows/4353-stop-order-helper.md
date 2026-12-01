---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/stop_marker.py` `stop_order(order, *, stop_reason)` | Stopping an order without a stop marker: sets `status` stopped and `Order.stop_reason` (a key of `STOP_REASONS`; an unknown key raises) and counts `order.stop_reason.recorded.<key>`. Every site that stops an order itself calls it, and the post-stay stop flip calls it with the reason of the marker that ends the order; the end time is the caller's. No draws (Issue #4353). |

## ja

| `clinosim/modules/order/stop_marker.py` `stop_order(order, *, stop_reason)` | 中止マーカーなしでオーダーを中止する: `status` を stopped にし、`Order.stop_reason` (`STOP_REASONS` のキー。未知のキーは例外) を設定し、`order.stop_reason.recorded.<key>` を数える。オーダーを自ら中止するすべての箇所がこれを呼び、入院後の中止フリップはオーダーを終える中止マーカーの理由でこれを呼ぶ。終了時刻は呼び出し側が決める。乱数は引かない (Issue #4353)。 |
