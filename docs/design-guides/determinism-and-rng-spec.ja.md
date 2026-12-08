# 決定性と乱数 — 仕様

位置づけ: **規範**。乱数を引く・シードを導く・時計を読む・シミュレーション内で動く処理を足す変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md)。背景とクロスプラットフォームの経緯: [`docs/development/reproducibility.md`](../development/reproducibility.md)。[`implementation-rules.ja.md`](implementation-rules.ja.md) §3 の要約は本書を指す。

## 1. 原則

1. **同じ入力なら同じ出力。** 実行は設定(人口・シード・日付・国・プロバイダ)だけの純関数で、出力は実行・マシン・CPU アーキテクチャをまたいでバイト一致する(AD-16)。
2. **乱数生成器の生成元は一つ。** 乱数生成器はすべて `clinosim.determinism.default_rng` で作る。それ以外で numpy の生成器を作らず、Python の `random` モジュールや大域乱数状態も使わない。
3. **シード導出は一つ。** シードはすべて `clinosim/seeding.py`(登録済みのモジュールオフセットか名前付きシード関数)から得る。Python の `hash()`・時計・オブジェクト id・集合の反復順からは作らない。
4. **局所ストリーム。** 各判断は、その判断の対象(患者・入院・オーダー・日)をキーにしたストリームから引く。ある判断を変えても別の判断の乱数はずれない(AD-59)。
5. **生成経路で時計を読まない。** シミュレーション上の時刻は設定と生成済みの事象から決まる。実時間は実行メタデータにだけ使う(§5)。
6. **規則には必ずガードがある。** 以下の各規則は、それを強制するテストを示す。テストのない規則は §8 に挙げる。

## 2. 乱数を引く

| 規則 | 正準コード | ガード |
|---|---|---|
| 生成器は `determinism.default_rng(seed)` だけで作る。numpy PCG64 のプロキシで、`normal` / `standard_normal` / `beta` / `exponential` をビット再現なアルゴリズム(固定精度の `mpmath`)で引き、それ以外(`random`, `integers`, `choice` …)は整数演算がどこでも同一な numpy に委ねる。 | `clinosim/determinism.py`(`default_rng`, `normal`, `beta`, `exponential`) | `tests/unit/core/test_rng_through_determinism_2529.py`(`determinism.py` 以外に `np.random.default_rng` が無い)、`tests/unit/core/test_determinism.py` |
| 生成経路で Python の `random` モジュールを import しない。 | — | `tests/unit/docs/test_determinism_spec_guards.py::test_no_stdlib_random` |
| YAML 由来の確率ベクトルは `rng.choice(p=...)` の前に `normalize_probabilities(p, fallback="raise")` を通す。 | `clinosim/modules/_shared.py::normalize_probabilities` | `implementation-rules.ja.md` §4(レビュー) |
| ストリームを要さない選択(看護師・左右・時刻などの安定した「ランダム風」の選択)は生成器でなくハッシュを使う。乱数を消費しないので、足してもストリームはずれない。 | `determinism.sha_quantile` / `sha_bernoulli` / `sha_normal` / `sha_weighted_choice` / `sha_index`、`seeding.rendezvous_pick` / `id_hashes`、`seeding.morse_fall_history_unit` | `tests/unit/core/test_hash_draws_use_determinism_2837.py`(`determinism.py` / `seeding.py` の外で `sha256` → `int.from_bytes` の抽選を書かない、ratchet リスト。`sha_index` / `sha_quantile` の式)、`tests/unit/modules/order/test_mar_hash_draws_2815.py`(`sha_*` の抽選)、`tests/unit/simulator/test_ed_slot_stable_pick_2357.py`(`rendezvous_pick`)、`tests/unit/modules/observation/test_morse_items_2692.py`(`morse_fall_history_unit`) |

## 3. シードを導く

| 規則 | 正準コード | ガード |
|---|---|---|
| モジュールのストリームは `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS[<モジュール>], <対象キー>)`。オフセットはモジュール名を表す 2 文字の ASCII 略号を 16 ビット値にしたもの(`"IM"` → `0x494D`、`0x10000` 未満)で一度だけ登録し、モジュール間で重複しない。`identity` と `microbiology` は既存の 10 進値を維持する。 | `seeding.derive_sub_seed`, `seeding.ENRICHER_SEED_OFFSETS` | `tests/unit/core/test_enricher_seed_offsets.py`(重複なし・16 ビット・既存値の維持)、`tests/unit/core/test_seeding.py`(`derive_sub_seed` の式を固定) |
| シミュレーションフェーズのストリームは `derive_phase_rng(master_seed, PHASE_<名>, key)`。フェーズの salt は `_PHASE_OFFSETS` に登録する。 | `seeding.derive_phase_rng`, `PHASE_LIFE_EVENT` / `PHASE_INPATIENT_SIM` / `PHASE_READMISSION` / `PHASE_OUTPATIENT_CAL` / `PHASE_ED_VISIT` | `tests/unit/core/test_seeding.py` |
| 繰り返し使う対象ごとのストリームには名前付きシード関数があり、呼び出し側はみな同じ導き方をする。 | `seeding.py`: `panel_specimen_seed`(検査パネル)、`individual_lab_seed`(検査オーダー)、`chronic_medication_seed`, `discharge_prescription_seed`, `ambulatory_visit_length_seed`, `issue939_procedure_seed`, `chronic_augment_sex_seed`, `chronic_isolated_seed`, `longitudinal_event_seed`, `perinatal_delivery_seed`, `chemotherapy_regimen_seed`, `daily_output_seed`, `text_seed`, `radiation_therapy_seed`, `avpu_day_seed`, `newborn_seed`, `pregnancy_outcome_seed`, `newborn_conditions_seed`, `enumeration_case_seed`, `identity_person_seed` | `tests/unit/core/test_seeding.py`(`panel_specimen_seed` の式を固定)、`tests/unit/core/test_rng_through_determinism_2529.py`(`text_seed` の式を固定)。他の名前付きシードは呼び出し側のテストでのみ確かめる(§8) |
| シードは `hashlib.sha256` で計算し、`hash()`(`PYTHONHASHSEED` でプロセスごとに変わる)は使わない。 | `seeding.derive_sub_seed`, `seeding.text_seed` | `tests/unit/docs/test_determinism_spec_guards.py::test_no_builtin_hash_call` |
| 合併症アクションの種類 (`clinical_course.complication_handlers` の handler) が使う乱数は、`complication_action_seed(kind, encounter_id, day, complication)` で seed した生成器から引く。これは `complication-action:{kind}:{encounter_id}:{day}:{complication}` の `text_seed` であり、salt が種類を名指すので、新しい種類を加えても `seeding.py` に項目は増えない。handler は入院の RNG から引かない (AD-72)。抗菌薬と治療の段階は `complication_antibiotic_seed` と `complication_treatment_seed` のまま。 | `clinosim/modules/clinical_course/complication_handlers/context.py` (`complication_action_seed`) | `tests/unit/modules/clinical_course/test_complication_handlers_4183.py::test_a_new_kind_seed_is_a_named_digest_of_the_kind`(式を固定) |
| 人の基礎バイタルサインと慢性疾患によるバイタルの上乗せは、活性化の乱数列ではなく `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))` から引く。年の間に疾患が増えても、その人の安静時心拍数・血圧・SpO2 は動かない。`activate_patient` を呼ぶ側は、実行の seed を `master_seed` として渡す。活性化の乱数列は、これらのために引いていた乱数を引いて捨て続け、その人の他の乱数は動かない。 | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |
| 人のスナップショットを引いた後に問題リストへ加わる慢性 code の最初のステージは、共有ストリームではなく人物単位の生成器から引く。 | `seeding.longitudinal_stage_seed(person_id, icd_base)`、`longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |

## 4. 変更で乱数をずらさない

新しい機能・項目・モジュール・修正は、変えないものの乱数を動かしてはならない。優先順:

1. **乱数を引かない。** 生成済みのデータかハッシュ(§2 最終行)から値を導く。例: 左右のある画像検査の側(`imaging_laterality`)、脳卒中の側(`disease.laterality.stroke_weakness_side`。病巣側 `stroke_lesion_side` はその反対側で、入院時診察と頭部画像レポートが共有する滞在ごとの 1 値)、配置オーダーの投与看護師(`placed_order_mar.stable_nurse`)、Morse 転倒歴項目。
2. **新しい局所ストリームから引く。** 対象をキーにサブシードを作る(`derive_sub_seed(seed, offset, f"{encounter_id}:{specimen}:{n}")`)。新モジュールなら新しいオフセットを登録する。
3. **既存ストリームに引きを挿入しない。** 引きの順序を入れ替えない。新しいデータで引くかどうかを分岐させない。いずれもそのストリームの以降の引きをすべてずらし、背後にキャッシュされた患者(人物キャッシュの F4 メモ化)もずらす。

結果を変えざるを得ない変更(モデル変更)は、どのストリームが動いたかと、コホートへの効果(§6)を PR に書く。

## 5. 時計

| 規則 | 正準コード | ガード |
|---|---|---|
| 生成は実時間を読まない。シミュレーション時刻は `--start` / `--end` と事象から決まる。必須時刻のデータクラス既定値は番兵 `_UNSET_DATETIME`(1970-01-01)で、`datetime.now()` ではない。 | `clinosim/types/clinical.py`, `clinosim/types/encounter.py`(`_UNSET_DATETIME`) | `tests/unit/types/test_wallclock_sentinel_defaults.py`, `tests/unit/output/test_fhir_bundle_no_wallclock.py` |
| 実時間は実行メタデータにだけ使う: Bulk Data マニフェストの `transactionTime`、`_generator_metadata.json`、CIF メタデータの `generation_timestamp`、ナラティブ版の `generated_at`、CLI の既定値(`--end` の既定は前日)、レポート。これらはバイト差分の対象外。 | ガードで許可したファイル | `tests/unit/docs/test_determinism_spec_guards.py::test_wall_clock_only_in_run_metadata` |

## 6. 検証

- `bash scripts/reproduce.sh` は実行を再現し、全出力ファイルの sha256 を比べる。
- 出力不変のはずの変更は、同じ基点コミットから作った master に対して CIF・FHIR のバイト差分 0 を示す(US と JP)。
- リファクタリングは `scripts/refactor-diff.sh <base> <head>` で示す。US・JP コホートに強制シナリオのコーパス(`tests/refactor_corpus/`)を加え、移した経路ごとの発火回数を表示する(`docs/development/testing.ja.md`)。発火カウンタ(`clinosim/fired_counters.py` の `count`)は乱数を消費せず CIF にも FHIR にも書かれないので、カウンタ呼び出しは常に RNG 中立。ガード: `tests/unit/core/test_fired_counters_3976.py`。`ForcedScenario.force_complications` を読むのは `run_forced` だけで、人口ベースの実行は読まない(`tests/unit/simulator/test_forced_complications_3976.py`)。
- 結果を変える変更は、同じ基点コミットのコホートを比べ、変わったパス(例 `orders[].result`, `microbiology`)と差分のある患者数を PR に書く。意図しないストリームのずれが見えるようにするため。
- テストは seed を選ぶのでなく経路を強制して到達する (`tests/factories/stays.py::build_stay`、`stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` が stay に母集団の死亡日を渡す。死亡判定の乱数は従来どおり引く) と `ForcedScenario.force_alive_through_day` (その日まで退院させず、stay の上限をその日より後にし、死亡判定はその日まで引いたうえで無視する。`daily_loop._dies_today`) は `run_forced` だけが読み、母集団実行では常に未設定なので、未設定の実行はこのフィールドが無い場合とバイト単位で同一; ガード: `tests/unit/factories/test_stay_factory_4591.py`。
- 患者単位の判断ログ (`clinosim/decision_log.py`、`clinosim simulate --decision-log`、Issue #4594) は fired counter と同じ観測用の仕組みである: 既定は無効で、乱数を消費せず、シミュレーションのコードは読まず、`<output-dir>/decisions.log` に書く。名前が `.log` で終わるので `tests/refactor_corpus/run_corpus.py` の `compare` も `scripts/reproduce.sh` のハッシュ (`*.json` と `*.ndjson` すべて) も対象にしない; ガード: `tests/unit/log/test_decision_log_4594.py`。

## 7. 反復順とキャッシュ

- 引きにつながる集合・辞書の走査は先に並べ替える。並べ替えない集合の順序は文字列ハッシュに依存する。
- `@lru_cache` ローダーの戻り値は共有物で、書き換えない(`implementation-rules.ja.md` §3)。
- enricher の順序(`stage` + `order`)と `NarrativePass` の走査順は固定。変えるとストリーム変更になる(§4)。

## 8. 未対応

既知の例外と、テストが強制していない規則。新たな例外は、ガードの許可リストへの追加とともにここに記す。

| 未対応 | 場所 |
|---|---|
| `sha_*` 補助関数より前からある 3 つのインラインのハッシュ抽選は、切り替えると既存の出力が変わるため独自の式のまま残す: `modules/output/fhir_r4/labs/anthropometrics.py`、`modules/document/narrative/_narrative_utils.py`、`modules/population/_demographics.py`。ratchet の残り 2 件(`modules/imaging/engine.py`、`modules/encounter/engine.py`)はハッシュから識別子を作るだけで、抽選はしない。 | `tests/unit/core/test_hash_draws_use_determinism_2837.py` の `_RATCHET`(縮小のみ) |
| YAML 由来の全ベクトルに `normalize_probabilities(p, fallback="raise")` を通す規則(§2)には完全なガードが無い。`tests/unit/modules/population/test_fallback_raise_callsites.py` は既知の 10 か所を確かめ、新しい呼び出し箇所はレビューで確かめる。 | レビュー |
| `panel_specimen_seed` と `text_seed` 以外の名前付きシード関数(§3)は式を固定していない。 | レビュー |
| キャッシュ付きローダーの戻り値を書き換えない(§7)。 | レビュー |
