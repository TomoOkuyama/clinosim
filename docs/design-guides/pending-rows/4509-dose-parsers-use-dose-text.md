---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| The two dose-string parsers read a dose text through `order/dose_text.py` (Issue #4509), each with its own named variants, unchanged. `parse_dose_string` takes the maintenance regimen of a "X loading, then Y" text (`split_loading_dose`) and the first phase of a "x<N> days, then ..." text (`first_phase`), its strength by the first of `ORDER_RATE_ANCHORED` (a rate where `ORDER_FIRST_QUANTITY` starts), `ORDER_PER_BODY`, `ORDER_COMBINATION_FIRST` and `ORDER_AMOUNT`, its route by `RouteVariant.ORDER` and its course length by `stated_course_days`; the frequency stays the order engine's frequency-token lookup. The FHIR administration's `_parse_dose_for_mar` reads `MAR_AMOUNT` (an amount with a per-unit suffix is no amount given) and `RouteVariant.MAR` (without "nebulized"). A "N mL/kg bolus" supportive order reads `ML_PER_KG_BOLUS`. | `modules/order/dose_text.py` (`parse_route`, `split_loading_dose`, `first_phase`, `stated_course_days`); `order/engine.py::parse_dose_string`, `order/engine.py::_apply_weight_based_bolus`, `output/fhir_r4/lib/dosage.py::_parse_dose_for_mar` | `tests/unit/order/test_dose_parsers_delegate_4509.py` |

## ja

| 2 つの用量文字列パーサは `order/dose_text.py` を通して用量テキストを読む (Issue #4509)。それぞれ従来どおりの名前付き変種を使う。`parse_dose_string` は「X loading, then Y」のテキストでは維持レジメン (`split_loading_dose`)、「x<N> days, then ...」のテキストでは第 1 相 (`first_phase`) を取り、強度は `ORDER_RATE_ANCHORED` (`ORDER_FIRST_QUANTITY` の開始位置にある速度)、`ORDER_PER_BODY`、`ORDER_COMBINATION_FIRST`、`ORDER_AMOUNT` の順で最初に一致したもの、投与経路は `RouteVariant.ORDER`、投与期間は `stated_course_days` で読む。頻度はオーダーエンジンの頻度トークン表で引くまま。FHIR 投与記録の `_parse_dose_for_mar` は `MAR_AMOUNT` (単位あたりの接尾辞がある量は投与量ではない) と `RouteVariant.MAR` ("nebulized" を含まない) を読む。「N mL/kg bolus」の支持療法オーダーは `ML_PER_KG_BOLUS` を読む。 | `modules/order/dose_text.py` (`parse_route`、`split_loading_dose`、`first_phase`、`stated_course_days`)。`order/engine.py::parse_dose_string`、`order/engine.py::_apply_weight_based_bolus`、`output/fhir_r4/lib/dosage.py::_parse_dose_for_mar` | `tests/unit/order/test_dose_parsers_delegate_4509.py` |
