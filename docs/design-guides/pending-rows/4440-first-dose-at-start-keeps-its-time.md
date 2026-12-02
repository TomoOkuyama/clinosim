---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| After a first dose given at the start of an order (`first_dose_at_start`, charted at `administer_from`: the basal insulin of a resolved diabetic ketoacidosis, Issue #4402, the oral agent after a heparin lead-in, Issue #4088, the oral step-down of an IV course, Issue #4104, the replacement of a renal dose change, Issue #4316), the following doses keep the first dose's clock time, one dosing interval apart (Issue #4440): the first dose plus every multiple of the interval of the order's slots (24 hours divided by the number of the day's slots, or the cadence of a frequency longer than a day), instead of the regular slots, for the rest of the order. Every gap between two doses is then the interval. The alternative, the next regular slot at least one interval after the first dose and the regular slots after it, makes the second dose up to almost two intervals late when the first dose falls just after a once-daily slot, and the regular slots used before (the spacing of half an interval) gave the second dose too late (DKA basal at 00:00, then 08:00 of the next day: 32 hours) or too early (a once-daily drug first given at 20:00, then 08:00: 12 hours). Forced moderate DKA stays (woman aged 34, seed 42, 20 per country): first-to-second basal gap 32 h before, 24 h after (US 2 stays with a second dose, JP 20). Draws nothing: the times are arithmetic and the charting jitter is a hash of the administration. | `modules/order/mar_schedule.py::anchored_dose_times`, `modules/order/mar.py::generate_mar` | `tests/unit/modules/order/test_first_dose_at_start_anchor_4440.py`, `tests/integration/test_dka_basal_second_dose_4440.py` |

## ja

| オーダーの開始時の初回投与 (`first_dose_at_start`、`administer_from` に記録: 改善した糖尿病ケトアシドーシスの基礎インスリン (Issue #4402)、ヘパリンの導入期間のあとの経口薬 (Issue #4088)、静注の投与期間のあとの経口への切り替え (Issue #4104)、腎機能による用量変更の後継オーダー (Issue #4316)) のあと、以後の投与は初回投与の時刻を保ち、投与間隔ごとに行う (Issue #4440)。初回投与にオーダーの枠の間隔 (24 時間をその日の枠の数で割った時間、1 日より長い投与頻度ではその間隔) の倍数を足した時刻で、オーダーの終わりまで通常の枠の代わりに使う。これで二つの投与の間はすべて投与間隔になる。もう一つの案 (初回投与から投与間隔以上あとの最初の通常の枠、以後は通常の枠) は、1 日 1 回の枠の直後に初回投与があると 2 回目が投与間隔のほぼ 2 倍遅れる。以前の通常の枠 (投与間隔の半分の間隔) では 2 回目が遅すぎる (DKA の基礎インスリンが 00:00、次が翌日の 08:00 で 32 時間) か早すぎる (1 日 1 回の薬を 20:00 に初回投与し、次が 08:00 で 12 時間) ことがあった。中等症 DKA の強制シナリオ (34 歳女性、シード 42、各国 20 例) で基礎インスリンの 1 回目から 2 回目の間隔は修正前 32 時間、修正後 24 時間 (2 回目のある入院は米国 2 例、日本 20 例)。乱数は引かない: 時刻は算術で、記録時刻のゆらぎは投与のハッシュ。 | `modules/order/mar_schedule.py::anchored_dose_times`, `modules/order/mar.py::generate_mar` | `tests/unit/modules/order/test_first_dose_at_start_anchor_4440.py`, `tests/integration/test_dka_basal_second_dose_4440.py` |
