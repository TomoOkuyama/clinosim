---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| A thiazide is not given while the sodium is low (Issue #5346): a scheduled inpatient dose of a drug in `classes` of `low_sodium_hold.yaml` is charted as held, with the sodium as the reason ("Na 127 mmol/L"), while the latest sodium resulted at or before the dose is below `hold_below_mmol_l`; it is given again once a later sodium is at or above the level. The labels forbid a thiazide at a clearly low sodium and name no value, so the level is a modelling choice recorded in the file. The check runs second of the hold checks (vasoactive, sodium, potassium, AKI, lactate; the last applying check gives the reason). A sodium that resulted late re-judges the doses already charted after it. The potassium level at which an ACE inhibitor or an ARB is held stays the treatment threshold of `hyperkalemia_response.yaml`, which its sources state. The rule draws nothing. | `modules/drug_safety/sodium_hold.py::SodiumCourse.reason_at`, `sodium_course`, `hold_doses_after_late_sodium`; `modules/drug_safety/mar_holds.py::mar_hold_reason`; data `modules/drug_safety/reference_data/low_sodium_hold.yaml` | `tests/unit/modules/drug_safety/test_low_sodium_thiazide_hold_5346.py` |

## ja

| ナトリウムが低い間、サイアザイドは投与しない (Issue #5346)。`low_sodium_hold.yaml` の `classes` に入る薬の入院中の予定投与は、投与時刻までに結果が出た直近のナトリウムが `hold_below_mmol_l` を下回る間、保留として記録し、理由にナトリウムの値を書く (「Na 127 mmol/L」)。後のナトリウムが閾値以上になれば再び投与する。添付文書はナトリウムが明らかに低い患者へのサイアザイドを禁じるが値は示さないので、閾値はこのファイルに記録したモデル上の選択である。このチェックは保留チェックの 2 番目に走る (昇圧薬、ナトリウム、カリウム、AKI、乳酸の順。最後に当てはまったチェックが理由になる)。遅れて結果が出たナトリウムは、その後の記録済みの投与を判定し直す。ACE 阻害薬・ARB を保留するカリウムの値は、出典が示す `hyperkalemia_response.yaml` の治療閾値のままとする。この規則は乱数を引かない。 | `modules/drug_safety/sodium_hold.py::SodiumCourse.reason_at`, `sodium_course`, `hold_doses_after_late_sodium`; `modules/drug_safety/mar_holds.py::mar_hold_reason`; data `modules/drug_safety/reference_data/low_sodium_hold.yaml` | `tests/unit/modules/drug_safety/test_low_sodium_thiazide_hold_5346.py` |
