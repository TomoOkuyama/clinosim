# 決定性と乱数 — 仕様

位置づけ: **規範**。乱数を引く・シードを導く・時計を読む・シミュレーション内で動く処理を足す変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md)。背景とクロスプラットフォームの経緯: [`docs/development/reproducibility.md`](../development/reproducibility.md)。[`implementation-rules.ja.md`](implementation-rules.ja.md) §3 の要約は本書を指す。

## 1. 原則

1. **同じオプションなら同じデータ。** 実行はオプション(シード・人口・日付・国・各種ノブ・プロバイダ)だけの純関数で、同じオプションなら出力は実行・マシン・CPU アーキテクチャをまたいでバイト一致する(AD-16、AD-74)。ここでいう決定性はこれがすべてである。コード・YAML・オプションの変更で、他の患者・入院・オーダーのデータが変わってよい。変わらないことは求めない(§4)。
2. **乱数生成器の生成元は一つ。** 乱数生成器はすべて `clinosim.determinism.default_rng` で作る。それ以外で numpy の生成器を作らず、Python の `random` モジュールや大域乱数状態も使わない。
3. **シード導出は一つ。** シードはすべて `clinosim/seeding.py`(登録済みのモジュールオフセットか名前付きシード関数)から得る。Python の `hash()`・時計・オブジェクト id・集合の反復順からは作らない。
4. **その場にある乱数列から引く。** 新しい乱数は、すでにスコープにある生成器から引く。人口の処理なら集団の乱数列、一人の値ならその人の乱数列、入院の中なら入院のフェーズ乱数列である。専用の乱数列を作るのは §3.1 に挙げた理由がある場合だけで、他の出力を動かさないためには作らない。以前の本書は機能ごとに隔離した乱数列を求めていた(AD-59)が、AD-74 がその要求を廃止する。
5. **生成経路で時計を読まない。** シミュレーション上の時刻は設定と生成済みの事象から決まる。実時間は実行メタデータにだけ使う(§5)。
6. **規則には必ずガードがある。** 以下の各規則は、それを強制するテストを示す。テストのない規則は §8 に挙げる。
7. **終了日は時計を止めるだけ。** 前進シミュレーションのどこも終了日(`--end`、スナップショット日)を読まない。終了日は日次ループを止め、出力ビュー(`clinosim/simulator/snapshot_view.py` の `view_records_at`)を選ぶ。ビューは、できあがった記録を後処理の前に 1 回だけ切る。入院は予定の最後まで生成し、院外死亡は暦年まるごとで引くので、終了日が早い実行の記録は、終了日が遅い実行の記録の前半に一致する。ガード `tests/unit/simulator/test_end_date_guard.py` は、終了日を読んでよいモジュールだけを `ALLOWED` 集合に理由つきで列挙する: 出力の writer と集計、ビューとそれが呼ぶ `encounter_setup` の補助関数、ループ境界(`engine`、`_setup`)、コマンドライン、キャッシュのマニフェスト(`memoize`、キャッシュした実行時点のスナップショット)、列挙の補助、設定とメタデータの型、ビューが呼ぶ院内感染の切り取り(`hai/snapshot.py`)、抗菌薬の監査(独自の固定設定)、記録後の enricher(予防接種・健診)。`tests/integration/simulator/test_end_date_independence.py` は 2 つの終了日で実行して早い方までの記録を比べる。

## 2. 乱数を引く

| 規則 | 正準コード | ガード |
|---|---|---|
| 生成器は `determinism.default_rng(seed)` だけで作る。numpy PCG64 のプロキシで、`normal` / `standard_normal` / `beta` / `exponential` をビット再現なアルゴリズム(固定精度の `mpmath`)で引き、それ以外(`random`, `integers`, `choice` …)は整数演算がどこでも同一な numpy に委ねる。 | `clinosim/determinism.py`(`default_rng`, `normal`, `beta`, `exponential`) | `tests/unit/core/test_rng_through_determinism_2529.py`(`determinism.py` 以外に `np.random.default_rng` が無い)、`tests/unit/core/test_determinism.py` |
| 生成経路で Python の `random` モジュールを import しない。 | — | `tests/unit/docs/test_determinism_spec_guards.py::test_no_stdlib_random` |
| YAML 由来の確率ベクトルは `rng.choice(p=...)` の前に `normalize_probabilities(p, fallback="raise")` を通す。 | `clinosim/modules/_shared.py::normalize_probabilities` | `implementation-rules.ja.md` §4(レビュー) |
| 複数の層が ID だけから同じ値を再計算しなければならない値(FHIR 出力やナラティブでの、看護師・左右・時刻などの安定した「ランダム風」の選択)は、生成器でなくハッシュを使う。乱数を消費しないので、どの層も同じ値を導ける。 | `determinism.sha_quantile` / `select_sha_bernoulli` / `sha_normal` / `sha_lognormal` / `sha_weighted_choice` / `sha_index`、`seeding.rendezvous_pick` / `id_hashes`、`seeding.morse_fall_history_unit` | `tests/unit/core/test_hash_draws_use_determinism_2837.py`(`determinism.py` / `seeding.py` の外で `sha256` → `int.from_bytes` の抽選を書かない、ratchet リスト。`sha_index` / `sha_quantile` の式)、`tests/unit/modules/order/test_mar_hash_draws_2815.py`(`sha_*` の抽選)、`tests/unit/simulator/test_ed_slot_stable_pick_2357.py`(`rendezvous_pick`)、`tests/unit/modules/observation/test_morse_items_2692.py`(`morse_fall_history_unit`) |

## 3. シードを導く

| 規則 | 正準コード | ガード |
|---|---|---|
| モジュールのストリームは `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS[<モジュール>], <対象キー>)`。オフセットはモジュール名を表す 2 文字の ASCII 略号を 16 ビット値にしたもの(`"IM"` → `0x494D`、`0x10000` 未満)で一度だけ登録し、モジュール間で重複しない。`identity` と `microbiology` は既存の 10 進値を維持する。 | `seeding.derive_sub_seed`, `seeding.ENRICHER_SEED_OFFSETS` | `tests/unit/core/test_enricher_seed_offsets.py`(重複なし・16 ビット・既存値の維持)、`tests/unit/core/test_seeding.py`(`derive_sub_seed` の式を固定) |
| シミュレーションフェーズのストリームは `derive_phase_rng(master_seed, PHASE_<名>, key)`。フェーズの salt は `_PHASE_OFFSETS` に登録する。 | `seeding.derive_phase_rng`, `PHASE_LIFE_EVENT` / `PHASE_INPATIENT_SIM` / `PHASE_READMISSION` / `PHASE_OUTPATIENT_CAL` / `PHASE_ED_VISIT` / `PHASE_DEATH_DEFERRAL` / `PHASE_ROSTER` | `tests/unit/core/test_seeding.py` |
| 繰り返し使う対象ごとのストリームには名前付きシード関数があり、呼び出し側はみな同じ導き方をする(残るのは人物・入院の整合用のシードだけ。この表の下の最終状態の注記を参照)。 | `seeding.py`: `baseline_vitals_seed`, `chronic_medication_seed`, `chemotherapy_regimen_seed`, `longitudinal_stage_seed`, 緊急連絡先・保護者連絡先(と電話)のシード, `marital_status_seed`, `enumeration_case_seed`, `identity_person_seed` | 呼び出し側のテストで確かめる(§8) |
| シードは `hashlib.sha256` で計算し、`hash()`(`PYTHONHASHSEED` でプロセスごとに変わる)は使わない。 | `seeding.derive_sub_seed` | `tests/unit/docs/test_determinism_spec_guards.py::test_no_builtin_hash_call` |
| 合併症アクションの種類 (`clinical_course.complication_handlers` の handler) は専用のシードを持たない。記録する投与のスタッフの抽選 (`ComplicationActionContext.chart(orders)`) は入院の RNG で行い、ほかに乱数が要る種類は context のメソッド経由で同じストリームから引く (AD-72、AD-74)。 | `clinosim/modules/clinical_course/complication_handlers/context.py` (`chart`)、`simulator/daily_loop.py::_StayComplicationActions` | `tests/unit/simulator/test_complication_treatment_3864.py::test_the_staff_draw_of_the_doses_is_made_on_the_stays_stream` |
| 人の基礎バイタルサインと慢性疾患によるバイタルの上乗せは、活性化の乱数列ではなく `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))` から引く。年の間に疾患が増えても、その人の安静時心拍数・血圧・SpO2 は動かない。`activate_patient` を呼ぶ側は、実行の seed を `master_seed` として渡す。活性化の乱数列は、これらのために乱数を引かない。 | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |
| 人のスナップショットを引いた後に問題リストへ加わる慢性 code の最初のステージは、人物と code の関数である。シミュレートされた入院と、再生された(キャッシュ)入院の書き戻しの双方が seed し、結果は一致しなければならない。 | `seeding.longitudinal_stage_seed(person_id, icd_base)`、`longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |

最終状態。AD-74 は機能ごとの隔離を廃止し、そのためだけに存在した名前付きシード関数の削除は完了した。集団・縦断・活性化・入院中・臨床・周産期の判断は、その場にある生成器(集団のストリーム、その年の life-event ストリーム、人ごとのストリーム、入院または受診のストリーム、enricher のストリーム)から引く。`text_seed`、YAML の `rng_isolated` フラグ、`generate_monthly_events(master_seed=)` 引数、burn(乱数列の長さを保つために引いて捨てる乱数)はなくなった。新しい名前付きシード関数、新しい `rng_isolated` フラグ、新しい burn は足さない。残る名前付きシードは、必要な全箇所に同じ値を与えるためのもので、隔離ではなく一人の人物または一回の入院の整合性である: `baseline_vitals_seed`、`chronic_medication_seed`、`chemotherapy_regimen_seed`、`longitudinal_stage_seed`、緊急連絡先・保護者連絡先(と電話)のシード、`marital_status_seed`、`identity_person_seed`、`enumeration_case_seed`。年次の活性化は人の常用薬をその人専用のストリームで再導出するので、`_required_coverage_fills` は SHA 塩付きの選択を残す(ここで乱数を引くとステージが変わった年に後続の薬が動く)。投与記録(`order/mar.py`)の拒否とタイミングのゆらぎは、投与ごとのハッシュのまま残す。腎用量の見直しはオーダー 1 件だけを記録して用量時刻を読む(`renal_placement._doses_at`)ので、その時刻が入院の MAR が記録する時刻と一致しなければならないためである。ロスターは集団の前に 1 回、自分のストリーム `derive_phase_rng(master_seed, PHASE_ROSTER, "roster")` から生成する。次のものは複数の層や複数年の処理が再計算するので id のハッシュのまま残す。1 入院の心エコーの表現型と LVEF (`imaging/cardiac_report.py`、同じ入院の複数の心エコーは一致する必要がある)、不整脈入院の心室レート (ED のバイタルと入院のバイタル)、受診ごとの身体計測 (`encounter_anthropometry.py`、FHIR 出力・ナラティブ・健診が再計算する)、JP の自己負担の所得分位 (どの受診でも同じ人物の特性)、一度きりの固定月齢の小児受診日と受診可否 (毎年評価し直すので答えが変わってはならない)、シフト記録の記載者 (`nursing/engine.py`、document モジュールの純粋な計画関数)。挿管を断る判断は、複数の段階が尋ねるため、最初の気道処置の判断時に 1 回だけ引いて run に保持する(`_Run.airway_decided`)。入院後に enricher が引く蘇生の継続時間は、`code_status` と同じく `ENRICHER_SEED_OFFSETS["resuscitation"]` を使う。

### 3.1 残すものと理由

| 残すもの | 理由 |
|---|---|
| `clinosim/determinism.py`(`default_rng` プロキシ、`normal` / `beta` / `exponential`) | プラットフォームをまたぐビット再現性。定義のうち、特別なコードを要する唯一の部分(AD-16)。 |
| `--cache-dir`(人物キャッシュの F4 メモ化)、`derive_phase_rng` と `PHASE_*` の乱数列 | キャッシュとフェーズ乱数列により、コホートの再生成が安く済み、入院内の処理が先行する人数に左右されない。実行の構造であって、機能ごとの隔離ではない。 |
| enricher のサブシード(`derive_sub_seed`、`ENRICHER_SEED_OFFSETS`、`api.py`) | enricher の乱数列は対象の実体をキーにするので、入院の後に走る enricher が共有カーソルを要さない。 |
| 予防接種歴の接種枠ごとの stream (患者の enricher stream の 1 回の draw と枠 — ワクチンとシーズン、系列の回、間隔年、妊娠 — から `derive_sub_seed`) | 終了日より前に入る枠の数は run の長さで変わる。共有 stream だと同じ患者の過去の接種歴が別のものになる (終了日の規則 §1.7)。 |
| `rng.spawn(len(persons))` による人物ごとの乱数列 | 一人の乱数はその人自身の乱数列から引く。 |
| 一人の値を年ごとの再活性化をまたいで同じに保つ人物単位の乱数列: 基礎バイタル、慢性疾患の薬、化学療法レジメン、緊急連絡先・保護者連絡先、婚姻状況 | 同じ人が、年のプロファイルが変わるたびに安静時心拍数・レジメン・連絡先・婚姻状況を変えてはならない。他の機能からの隔離ではなく、人物の整合性のためである。婚姻状況は専用のシードで 1 回だけ引いて保存するので、年をまたいで固定するのはシードではなく保存された値である。 |
| `sha_*` と、FHIR 出力・ナラティブ・複数の層が再計算する、状態を持たない ID 由来の値 | 乱数列を共有できない層どうしが、同じ ID から同じ値を導く必要がある。 |
| 順序の補助: `rendezvous_pick`、`id_hashes`、整列した反復(§7) | 順序とプール構成が安定する。乱数は引かない。 |
| 実時間のガード(§5) | 生成経路で時計を読まない。 |
| `scripts/reproduce.sh` とリファクタリング差分ツール(§6) | 定義を検査し、リファクタリングが何も変えないことを示す。 |
| `enumeration_case_seed` | 列挙したケースをシードで名指しし、再現できるようにする。 |

## 4. 結果を変える変更

コード・YAML・オプションの変更が、対象としていない患者・入院・オーダーの出力を変えてよい。決定性は「同じオプションなら同じデータ」(§1)であり、「他の出力が変わらないこと」ではないからである。したがって新しい機能・項目・モジュール・修正は次のとおりにする。

1. **その場にある乱数列から引く**(§1.4)。他の出力を守るための新しい乱数列・ハッシュ・捨てる乱数は要らない。
2. **すでに生成したデータから値が決まるなら、引かずに導く**(左右のある画像検査の側、脳卒中の側、Morse 転倒歴項目)。これはモデル上の選択であって、隔離のための措置ではない。
3. **どの出力がなぜ動いたかを PR に書く**。変わったパス(例 `orders[].result`、`persons[]` の慢性疾患)、差分のある患者数、理由(モデル変更、または同じ事実を別の乱数列から引くようになった)を書く。比較は同じ基点コミットから作ったコホートで行う(§6)。
4. **リファクタリングのみの PR は、これまでどおり CIF・FHIR のバイト差分 0 を示す**。同じ基点コミットから作った master と比べる(§6)。リファクタリングは、出力を一切動かしてはならない唯一の種類の変更である。

## 5. 時計

| 規則 | 正準コード | ガード |
|---|---|---|
| 生成は実時間を読まない。シミュレーション時刻は `--start` と事象から決まる。`--end` は日次ループを止めて出力ビューを選ぶだけである(§1.7)。必須時刻のデータクラス既定値は番兵 `_UNSET_DATETIME`(1970-01-01)で、`datetime.now()` ではない。 | `clinosim/types/clinical.py`, `clinosim/types/encounter.py`(`_UNSET_DATETIME`) | `tests/unit/types/test_wallclock_sentinel_defaults.py`, `tests/unit/output/test_fhir_bundle_no_wallclock.py` |
| 実時間は実行メタデータにだけ使う: Bulk Data マニフェストの `transactionTime`、`_generator_metadata.json`、CIF メタデータの `generation_timestamp`、ナラティブ版の `generated_at`、CLI の既定値(`--end` の既定は前日)、レポート。これらはバイト差分の対象外。 | ガードで許可したファイル | `tests/unit/docs/test_determinism_spec_guards.py::test_wall_clock_only_in_run_metadata` |

## 6. 検証

- `bash scripts/reproduce.sh` は実行を再現し、全出力ファイルの sha256 を比べる。
- リファクタリングのみの変更は、同じ基点コミットから作った master に対して CIF・FHIR のバイト差分 0 を示す(US と JP)。
- リファクタリングは `scripts/refactor-diff.sh <base> <head>` で示す。US・JP コホートに強制シナリオのコーパス(`tests/refactor_corpus/`)を加え、移した経路ごとの発火回数を表示する(`docs/development/testing.ja.md`)。発火カウンタ(`clinosim/fired_counters.py` の `count`)は乱数を消費せず CIF にも FHIR にも書かれないので、カウンタ呼び出しは乱数を引かない。ガード: `tests/unit/core/test_fired_counters_3976.py`。`ForcedScenario.force_complications` を読むのは `run_forced` だけで、人口ベースの実行は読まない(`tests/unit/simulator/test_forced_complications_3976.py`)。
- 結果を変える変更は、同じ基点コミットのコホートを比べ、変わったパス(例 `orders[].result`, `microbiology`)と差分のある患者数を PR に書く(§4)。何が動いたかをレビュアーが確認できるようにするため。
- テストは seed を選ぶのでなく経路を強制して到達する (`tests/factories/stays.py::build_stay`、`stay_factory` fixture): `ForcedScenario.force_death_day` (`run_forced` が stay に母集団の死亡日を渡す。死亡判定の乱数は従来どおり引く) と `ForcedScenario.force_alive_through_day` (その日まで退院させず、stay の上限をその日より後にし、死亡判定はその日まで引いたうえで無視する。`daily_loop._dies_today`) は `run_forced` だけが読み、母集団実行では常に未設定なので、未設定の実行はこのフィールドが無い場合とバイト単位で同一; ガード: `tests/unit/factories/test_stay_factory_4591.py`。
- 患者単位の判断ログ (`clinosim/decision_log.py`、`clinosim simulate --decision-log`、Issue #4594) は fired counter と同じ観測用の仕組みである: 既定は無効で、乱数を消費せず、シミュレーションのコードは読まず、`<output-dir>/decisions.log` に書く。名前が `.log` で終わるので `tests/refactor_corpus/run_corpus.py` の `compare` も `scripts/reproduce.sh` のハッシュ (`*.json` と `*.ndjson` すべて) も対象にしない; ガード: `tests/unit/log/test_decision_log_4594.py`。

## 7. 反復順とキャッシュ

- 引きにつながる集合・辞書の走査は先に並べ替える。並べ替えない集合の順序は文字列ハッシュに依存する。
- `@lru_cache` ローダーの戻り値は共有物で、書き換えない(`implementation-rules.ja.md` §3)。
- enricher の順序(`stage` + `order`)と `NarrativePass` の走査順は固定。変えると出力が変わる(§4)。

## 8. 未対応

既知の例外と、テストが強制していない規則。新たな例外は、ガードの許可リストへの追加とともにここに記す。

| 未対応 | 場所 |
|---|---|
| `sha_*` 補助関数より前からある 3 つのインラインのハッシュ抽選は、切り替えると既存の出力が変わるため独自の式のまま残す: `modules/population/encounter_anthropometry.py`、`modules/document/narrative/_narrative_utils.py`、`modules/population/_demographics.py`。ratchet の残り 2 件(`modules/imaging/engine.py`、`modules/encounter/engine.py`)はハッシュから識別子を作るだけで、抽選はしない。 | `tests/unit/core/test_hash_draws_use_determinism_2837.py` の `_RATCHET`(縮小のみ) |
| YAML 由来の全ベクトルに `normalize_probabilities(p, fallback="raise")` を通す規則(§2)には完全なガードが無い。`tests/unit/modules/population/test_fallback_raise_callsites.py` は既知の 10 か所を確かめ、新しい呼び出し箇所はレビューで確かめる。 | レビュー |
| 名前付きシード関数(§3)は式を固定していない。 | レビュー |
| キャッシュ付きローダーの戻り値を書き換えない(§7)。 | レビュー |
