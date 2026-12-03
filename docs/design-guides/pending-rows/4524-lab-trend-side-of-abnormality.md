---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| The direction of a flagged lab in a lab trend (the progress note's key-lab course, the LLM lab-trend context) follows the side of the abnormality (Issue #4524): after the flag-severity and ±10 % band steps, a value on the low side that falls is worsening and one that rises toward the range is improving; a value on the high side the reverse. H / H* name the high side and L / L* the low side; a panic flag (`critical`, `!`) is set on either side of the range, so its side is read from the value against the panic thresholds that set it (`observation/engine.py::panic_side`, the `panic_thresholds` of `lab_constants.yaml`), never from the flag string; a panic flag without a side states no direction (stable). Two potassium results of 2.4 and 2.0 mmol/L, both critical, are "Key labs worsening (K 2.4 → 2.0 mmol/L)" / 「主要検査は増悪 (K 2.4 → 2.0 mmol/L)」. The Issue #4280 range rule (a value now high and lower, or low and higher, counts the previous flag as equal) applies to H* / L* as to H / L. | `clinosim/modules/document/narrative/_state_change.py::LabFlagTrendRule` (`side`, `LabReading.side`); `lab_timeseries.py::LAB_FLAG_TREND`, `lab_timeseries.py::flag_side` | `tests/unit/modules/document/narrative/test_critical_lab_trend_side_4524.py` |

## ja

| 検査値の推移 (経過記録の主要検査の経過、LLM の検査推移コンテキスト) でフラグのついた検査の方向は、異常の側に従う (Issue #4524): フラグの重さと ±10 % の帯の判定の後、低い側の値が下がれば増悪、基準範囲へ向かって上がれば改善であり、高い側の値はその逆である。H / H* は高い側、L / L* は低い側を表す。パニック値のフラグ (`critical`、`!`) は基準範囲のどちらの側にもつくため、その側はフラグの文字列ではなく、フラグをつけたパニック閾値と値の比較から読む (`observation/engine.py::panic_side`、`lab_constants.yaml` の `panic_thresholds`)。側がわからないパニック値のフラグは方向を述べない (不変)。どちらも critical の 2.4 と 2.0 mmol/L のカリウムは「主要検査は増悪 (K 2.4 → 2.0 mmol/L)」/ "Key labs worsening (K 2.4 → 2.0 mmol/L)" となる。Issue #4280 の基準範囲の規則 (いま高い側で前回より低い、または低い側で前回より高い値は、前回のフラグを同じとみなす) は H / L と同じく H* / L* にも適用する。 | `clinosim/modules/document/narrative/_state_change.py::LabFlagTrendRule` (`side`、`LabReading.side`)、`lab_timeseries.py::LAB_FLAG_TREND`、`lab_timeseries.py::flag_side` | `tests/unit/modules/document/narrative/test_critical_lab_trend_side_4524.py` |
