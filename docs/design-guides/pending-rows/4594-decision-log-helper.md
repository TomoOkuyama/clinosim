---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 1. Determinism and random draws"
section_ja: "## 1. 決定性と乱数"
kind: row
---

## en

| `clinosim/decision_log.py` `decision(rule, *, patient_id, encounter_id, fired, reason, day, **fields)` / `configure(path, rules=)` | The per-patient decision log (Issue #4594): why did a rule fire or not for one patient and encounter. Off by default (a call returns at once); `clinosim simulate --decision-log` writes `<output-dir>/decisions.log`, one JSON object per decision, named in the namespace of the fired counters. Draws nothing, read by no simulation code, and the `.log` name keeps it out of the corpus comparison and the reproducibility hash. |

## ja

| `clinosim/decision_log.py` `decision(rule, *, patient_id, encounter_id, fired, reason, day, **fields)` / `configure(path, rules=)` | 患者単位の判断ログ (Issue #4594): ある患者・受診でルールが発火した/しなかった理由。既定は無効 (呼び出しはすぐ戻る)。`clinosim simulate --decision-log` が `<output-dir>/decisions.log` に 1 判断 1 行の JSON を書き、ルール名は fired counter と同じ名前空間。乱数を消費せず、シミュレーションのコードは読まず、`.log` という名前によりコーパス比較と再現性ハッシュの対象外になる。 |
