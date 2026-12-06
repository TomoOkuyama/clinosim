---
target: docs/design-guides/determinism-and-rng-spec.md
section: "## 6. Verifying"
section_ja: "## 6. 検証"
kind: item
---

## en

- The per-patient decision log (`clinosim/decision_log.py`, `clinosim simulate --decision-log`, Issue #4594) is observability like the fired counters: off by default, it draws no random number, no simulation code reads it, and it is written to `<output-dir>/decisions.log`, a name that ends in `.log` so that neither `tests/refactor_corpus/run_corpus.py` `compare` nor the hash of `scripts/reproduce.sh` (every `*.json` and `*.ndjson`) sees it; guard: `tests/unit/log/test_decision_log_4594.py`.

## ja

- 患者単位の判断ログ (`clinosim/decision_log.py`、`clinosim simulate --decision-log`、Issue #4594) は fired counter と同じ観測用の仕組みである: 既定は無効で、乱数を消費せず、シミュレーションのコードは読まず、`<output-dir>/decisions.log` に書く。名前が `.log` で終わるので `tests/refactor_corpus/run_corpus.py` の `compare` も `scripts/reproduce.sh` のハッシュ (`*.json` と `*.ndjson` すべて) も対象にしない; ガード: `tests/unit/log/test_decision_log_4594.py`。
