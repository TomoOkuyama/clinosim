---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| Every order the daily loop builds (the archetype's start, device and procedure orders and work-up, a complication's monitoring order, the diet and non-invasive-ventilation orders) carries the stay's encounter id from the moment it is built (Issue #4393), so a rule that reads it at placement sees the stay: the renal dose of an antibiotic (§3, Issue #4179) takes the Cockcroft-Gault clearance with the weight charted on that encounter, not the weight of encounter id `""`. No draw is added. | `simulator/daily_loop.py::_start_archetype_treatments`, `_add_archetype_workup`, `_append_diet_order` | `tests/unit/simulator/test_day_loop_orders_carry_encounter_4393.py` |

## ja

| 日次ループが作るすべてのオーダー(アーキタイプの開始・機器・処置オーダーと追加検査、合併症の監視オーダー、食事と非侵襲的換気のオーダー)は、作った時点からその入院の encounter id を持つ (Issue #4393)。配置時にそれを読む規則は入院を見るので、抗菌薬の腎用量 (§3、Issue #4179) の Cockcroft-Gault クリアランスは encounter id `""` の体重ではなく、その encounter で記録された体重を使う。乱数の引きは増えない。 | `simulator/daily_loop.py::_start_archetype_treatments`、`_add_archetype_workup`、`_append_diet_order` | `tests/unit/simulator/test_day_loop_orders_carry_encounter_4393.py` |
