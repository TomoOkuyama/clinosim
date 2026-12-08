---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A GemNabP Day-1 dose delayed for a low blood count (Issue #4689) is re-checked by a visit of the same cycle day `count_dose_rule.recheck_days` later (`chemo_regimens.yaml`: one week, the spacing of the regimen's own visits; neither label gives an interval), and the cycle moves: the calendar dispatch returns the re-check event to the forward loop, adds the days waited to the course's `visit_ledger.chemo_cycle_shift_days` (by protocol source, disease and year), and every later chemotherapy visit of the course (Day 8 and 15, the next cycles) is dispatched that many days later. A combination regimen is delayed as a whole: a Day-1 count that delays one ruleset's drugs delays them all. A re-check of the next calendar year is not queued (that year's calendar starts its own cycles). A dose level a count reduction left carries to the next cycle of the same course and year: `visit_ledger.chemo_dose_levels` holds the level of the last dose given in each cycle, and a later cycle's dose is stepped down by it on top of the day's table level (to the lowest level the ruleset has; the label's discontinuation after the 2nd reduction is not modelled). Draws no random number. | `modules/order/chemo_count_dose.py::carried_level`, `with_carried_level`, `recheck_days`; `simulator/outpatient_oncology.py::_count_decisions`; `simulator/phases/_healthcare_calendar.py::chemo_recheck_event`, `chemo_cycle_move`, `dispatch_calendar_event`; `simulator/phases/_forward_loop.py::run_forward_loop` | `tests/unit/simulator/test_gemnabp_cycle_delay_4689.py` |

## ja

| 血球数低下で延期された GemNabP の Day 1 の用量 (Issue #4689) は、`count_dose_rule.recheck_days` 日後 (`chemo_regimens.yaml`: 1 週間。レジメン自身の受診間隔で、どちらの添付文書も間隔を定めない) の同じ周期日の受診で再確認され、周期が動く。カレンダーの dispatch は再確認のイベントを前進ループへ返し、待った日数をコースの `visit_ledger.chemo_cycle_shift_days` (投与元・疾患・年ごと) に加え、コースのそれ以降の化学療法受診 (Day 8 と 15、次の周期) はその日数だけ後に dispatch される。併用レジメンは全体として延期される: Day 1 の血球数が一つのルールセットの薬剤を延期すれば、すべてを延期する。翌暦年にかかる再確認は積まない (その年のカレンダーが自分の周期を始める)。血球数による減量が残した用量段階は同じコース・同じ年の次の周期へ引き継がれる: `visit_ledger.chemo_dose_levels` が各周期で最後に投与した段階を持ち、後の周期の用量はその日の表の段階にその分を足して下げる (ルールセットの最低段階まで。第 2 減量後の中止は模擬しない)。乱数は使わない。 | `modules/order/chemo_count_dose.py::carried_level`、`with_carried_level`、`recheck_days`、`simulator/outpatient_oncology.py::_count_decisions`、`simulator/phases/_healthcare_calendar.py::chemo_recheck_event`、`chemo_cycle_move`、`dispatch_calendar_event`、`simulator/phases/_forward_loop.py::run_forward_loop` | `tests/unit/simulator/test_gemnabp_cycle_delay_4689.py` |
