---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| A stay of an unknown condition times its physiological states as a known disease does (Issue #4419): the state of hospital day `i` is at the admission time plus `i` days (the clock step of `physiology.engine.update_state`, without its physiology), not at the admission time for every day, so the course cut above drops the states after the snapshot day and the document engine's length proxy (the number of states of an open stay) reads the stay's real days. No draw is added. | `simulator/unknown_condition.py::_simulate_unknown_condition` | `tests/unit/simulator/test_unknown_condition_state_clock_4419.py`, corpus scenario `1000_open_unknown_condition_stay_cut` |

## ja

| 原因不明の病態の滞在も、既知疾患と同じく生理状態に時刻を付ける (Issue #4419)。入院 `i` 日目の状態は入院時刻に `i` 日を足した時刻であり (`physiology.engine.update_state` の時計の進め方で、生理の計算は伴わない)、全日が入院時刻ということはない。これにより上の経過の切り落としがスナップショット日より後の状態を落とし、文書エンジンの在院日数の代用値 (継続中の滞在の状態数) も滞在の実際の日数を読む。乱数の引きは増えない。 | `simulator/unknown_condition.py::_simulate_unknown_condition` | `tests/unit/simulator/test_unknown_condition_state_clock_4419.py`、corpus シナリオ `1000_open_unknown_condition_stay_cut` |
