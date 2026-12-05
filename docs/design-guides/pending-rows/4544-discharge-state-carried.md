---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/physiology/discharge_carry.py` `carry_discharge_state(state, patient, at)` / `discharge_state(final, carried_in, discharge_on)` / `carried_offsets(discharges, on)` | The discharge state carried into later encounters (Issue #4544): a live discharge records the acute offsets of the axes with a chronic baseline (`discharge_state`, written by the stay's write-back to `HospitalizationSummary.discharge_state` and `visit_ledger.discharge_states`); every encounter that starts from the chronic state (admission, unknown-condition stay, ED, outpatient visit, monitoring labs, vaccination vitals) adds the decayed, capped offsets of the last discharge right after `initialize_state` with `carry_discharge_state`. Rules in the physiology SPEC "Discharge state carried into later encounters". |

## ja

| `clinosim/modules/physiology/discharge_carry.py` `carry_discharge_state(state, patient, at)` / `discharge_state(final, carried_in, discharge_on)` / `carried_offsets(discharges, on)` | 退院時の状態を後の受診へ持ち越す (Issue #4544)。生存退院では慢性基準値をもつ軸の急性オフセットを記録し (`discharge_state`、入院の書き戻しが `HospitalizationSummary.discharge_state` と `visit_ledger.discharge_states` に書く)、慢性状態から始まるすべての受診 (入院、原因不明入院、救急、外来、モニタリング検査、予防接種時のバイタル) は `initialize_state` の直後に `carry_discharge_state` で直近の退院のオフセットを減衰・上限処理して加える。規則は physiology SPEC の「Discharge state carried into later encounters」。 |
