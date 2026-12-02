---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A strength is read out of a dose text ("Ibuprofen 600mg", "4.5g IV q6h", "875/125mg", "80-125 mL/h") only by `order/dose_text.py` (Issue #4507): a caller names one variant of `StrengthVariant` and calls `parse_strength` (the first strength, as a match) or `rewrite_dose` (the first strength replaced). The variants are the patterns the callers used before, unchanged, so the same text gives the same result: `MG_ONLY` (label dose, pediatric order name, statin intensity), `MG_ONLY_ANCHORED` (statin titration, the dose field's leading strength), `MG_OR_G` (pediatric prescription and order, renal bands), `COMBINATION` (pediatric, one tablet of two ingredients), `VOLUME` (pediatric fluid bolus), `RATE_ML_H` (pediatric fluid rate), `MG_PER_KG` (renal per-kg strength), `NARRATIVE_UNITS` (the hospital-course note). Unit conversion stays with the caller. No other file compiles a strength pattern; the per-kg and per-m² units of `order/absolute_dose.py`, the per-kg bolus of `order/engine.py`, the given rate of the FHIR administration and the dose-in-name check of `encounter/protocol.py` are the listed exceptions. | `modules/order/dose_text.py` (`StrengthVariant`, `parse_strength`, `rewrite_dose`); callers `order/label_dose.py`, `order/pediatric_dose.py`, `renal/renal_antibiotic_dose.py`, `metabolic/statin_monitoring.py`, `physiology/statin_response.py`, `document/narrative/_hospital_course.py` | `tests/unit/order/test_dose_text_strength_4507.py` |

## ja

| 用量テキスト ("Ibuprofen 600mg"、"4.5g IV q6h"、"875/125mg"、"80-125 mL/h") から強度を読み取るのは `order/dose_text.py` だけである (Issue #4507)。呼び出し側は `StrengthVariant` の変種を 1 つ指定し、`parse_strength` (最初の強度を match として返す) または `rewrite_dose` (最初の強度を置き換える) を呼ぶ。各変種は呼び出し側が従来使っていたパターンそのままであり、同じテキストは同じ結果を返す: `MG_ONLY` (添付文書用量、小児オーダー名、スタチン強度)、`MG_ONLY_ANCHORED` (スタチン増量、用量欄先頭の強度)、`MG_OR_G` (小児の処方とオーダー、腎用量帯)、`COMBINATION` (小児、2 成分 1 錠)、`VOLUME` (小児の輸液ボーラス)、`RATE_ML_H` (小児の輸液速度)、`MG_PER_KG` (腎の体重あたり強度)、`NARRATIVE_UNITS` (入院経過の文書)。単位換算は呼び出し側が行う。他のファイルは強度パターンをコンパイルしない。例外として列挙するのは `order/absolute_dose.py` の体重あたり・体表面積あたり単位、`order/engine.py` の体重あたりボーラス、FHIR 投与記録の投与速度、`encounter/protocol.py` の名称内用量チェックである。 | `modules/order/dose_text.py` (`StrengthVariant`、`parse_strength`、`rewrite_dose`)。呼び出し側 `order/label_dose.py`、`order/pediatric_dose.py`、`renal/renal_antibiotic_dose.py`、`metabolic/statin_monitoring.py`、`physiology/statin_response.py`、`document/narrative/_hospital_course.py` | `tests/unit/order/test_dose_text_strength_4507.py` |
