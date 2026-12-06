---
target: docs/design-guides/determinism-and-rng-spec.md
section: "## 6. Verifying"
section_ja: "## 6. 検証"
kind: item
---

## en

- A test reaches a path by forcing it, not by choosing a seed (`tests/factories/stays.py::build_stay`, the `stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` hands the stay a population death date; the mortality draw is made as before) and `ForcedScenario.force_alive_through_day` (no release before the day, the stay ceiling past it, a mortality draw that is made and ignored up to it; `daily_loop._dies_today`) are read by `run_forced` only and are unset in every population run, so a run with them unset is byte-identical to one without the fields; guard: `tests/unit/factories/test_stay_factory_4591.py`.

## ja

- テストは seed を選ぶのでなく経路を強制して到達する (`tests/factories/stays.py::build_stay`、`stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` が stay に母集団の死亡日を渡す。死亡判定の乱数は従来どおり引く) と `ForcedScenario.force_alive_through_day` (その日まで退院させず、stay の上限をその日より後にし、死亡判定はその日まで引いたうえで無視する。`daily_loop._dies_today`) は `run_forced` だけが読み、母集団実行では常に未設定なので、未設定の実行はこのフィールドが無い場合とバイト単位で同一; ガード: `tests/unit/factories/test_stay_factory_4591.py`。
