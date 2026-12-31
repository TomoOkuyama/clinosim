# `clinosim.simulator` — メインシミュレーションエンジンと CLI

## 目的

`clinosim.simulator` は集団定義と有効化モジュール集合を完全な合成
EHR コホートに変換するトップレベルエントリポイントです。集団生成、
全フェーズ (ライフイベント、健康管理カレンダー、ED 受診、再入院、
退院後フォローアップ) を日付順に進める単一の月次 forward ループ、
日毎の患者軌跡、エンカウンターシミュレーション (入院 / 外来 / ED)、
検査 / vitals / 薬剤のパイプラインステップ、退院ゲートロジック、
enricher パス、出力シリアライズ、`clinosim` CLI サブコマンド (canonical は `simulate`。`generate` は
deprecation alias として残存。他: `test-disease` / `test-encounter` /
`validate` / `list-diseases` / `narrate` / `export-fhir` /
`enumerate` / `diff` / `regenerate-goldens` / `check-narratives` /
`catalog-codes` / `terminology` / `load`。
加えて、各パッケージから wire される委譲 subparser `audit` /
`dataset` / `eval` / `benchmark`) をオーケストレートします。

## スコープ

- **In scope**: エンドツーエンドのシミュレーションオーケストレー
  ション、CLI サブコマンド、疾患プロトコルロード、per-encounter
  DES-lite イベントスケジューリング、入院 / 外来 / 緊急シミュレータ、
  退院ゲートロジック、enricher オーケストレーション、per-behavior
  閾値定数、RNG seeding + memoize、
  unknown-condition ハンドリング。
- **Out of scope**: 個別疾患生理学
  ([`clinosim/modules/physiology/`](../modules/physiology/README.ja.md))、
  臨床コンテンツ作成 (`clinosim/modules/*/reference_data/`)、FHIR /
  CIF / CSV シリアライズ
  ([`clinosim/modules/output/`](../modules/output/README.ja.md))、
  audit ゲート ([`clinosim/audit/`](../audit/README.ja.md))、
  評価ゲート ([`clinosim/eval/`](../eval/README.ja.md))、プリセット
  データセットビルド ([`clinosim/dataset/`](../dataset/README.ja.md))。

## 公開 API

```python
from clinosim.simulator import (
    run_beta,                     # 集団駆動メインエントリ
    run_forced,                   # 決定的単一シナリオ実行
    run_alpha,                    # 後方互換単一患者実行
    main,                         # CLI エントリ (`clinosim` console_scripts)
    load_all_disease_protocols,   # プロトコルレジストリローダー
)
```

この 5 つの名前は初回アクセス時に解決される (PEP 562 のモジュール
`__getattr__`)。`import clinosim.simulator` は simulator のサブモジュールを
1 つも読み込まず、`from clinosim.simulator import daily_loop` (他のサブ
モジュールも同様) はそのサブモジュールと、その import 先だけを読み込む。
パッケージ内の各モジュールは単独で・任意の順序で import でき、import 時に
埋まるレジストリは自身のモジュールの import で埋まる
(`clinosim.simulator` を先に import したことには依存しない。ガード:
`tests/unit/simulator/test_lazy_package_init_3988.py`)。

典型的使用:

```python
from clinosim.types.config import SimulatorConfig
from clinosim.simulator import run_beta

config = SimulatorConfig(
    country="JP",
    catchment_population=1000,
    random_seed=42,
    time_range=("2026-01-01", "2026-03-31"),
)
result = run_beta(config)
```

CLI 使用:

```bash
clinosim simulate -p 10000 -o ./output --format cif csv fhir
clinosim test-disease bacterial_pneumonia --archetype treatment_resistant -n 5
```

## 決定性

**決定性の不変条件 — これはプロジェクト全体の根幹となる保証です。** `clinosim.simulator` 内部の全乱数ドローは、master seed
からキー付きサブ seed (`clinosim/seeding.py` の `derive_phase_rng` /
`derive_sub_seed`) で派生するか、呼び出し側から渡された
`numpy.random.Generator` から派生しなければなりません。forward ループ
は各イベントのサブ RNG をイベント自身でキー付けするため、dispatch の
順序がイベント固有の乱数をずらすことはありません。
呼び出し箇所での `random.random()` / `numpy.random.default_rng()`、
壁時計参照、グローバル共有 RNG の導入は review-blocker です。

具体的帰結:

- 同一の `SimulatorConfig` (country / population / seed / 日付範囲)
  + 同一の有効化モジュールレジストリに対して、`run_beta` は毎回、
  IEEE-754 semantics が一致する任意のプラットフォーム上で、バイト
  同一の CIF コホートを生成します。
- [`clinosim/seeding.py`](../seeding.py) (`clinosim.simulator` 外の
  パッケージ直下) が per-phase / per-entity サブ RNG を派生
  (`derive_sub_seed` / `derive_phase_rng`)。`memoize.py` は F4
  スナップショット memoize (`--cache-dir`、非推奨。`--resume` を使う) を提供。新しい乱数は
  スコープにある RNG (入院の判断なら入院の RNG、ED・外来の受診ならその
  受診の RNG) から引く。他の入院の値が動くことは、同一オプションなら
  同一データである限り許される。
- `tests/integration/` 配下の統合テストが代表的集団の固定 seed で
  byte-diff 決定性を pin。

## 依存

- `numpy` — 渡された `numpy.random.Generator` 経由のみ (上の決定性の節を参照)。
- `pyyaml` — 参照データロード用。
- `httpx` — `clinosim load` だけが使う (`fhir_load.py`、`fhir_import.py`)。
- `clinosim.types` — `SimulatorConfig` / `PatientProfile` /
  `Encounter` および他の全 CIF 形状。
- `clinosim.modules.*` — 公開レジストリ経由でロードされる疾患 /
  観察 / 薬剤 / エンカウンター / 出力 / … プロバイダ。
- `clinosim.modules.clinical_course` — 合併症の語彙: `complications` (イベントスキーマ、`build_complication`、`complication_names`)、`complication_dx` (コード化した合併症診断)、`delirium` (導出せん妄); `complication_labels.complication_label` (合併症オーダー文に書くラベル); `complication_actions` (合併症が宣言する action の判定, Issue #4145)。
- `clinosim.modules.renal` — 腎機能に基づく診療判断: `renal_antibiotic_dose` (`RenalDoseContext`, `creatinine_clearance`, `oral_band_decision`, `has_oral_band`, `oral_withhold_reason`)、`aki_response` (`AkiCourse`, `LactateCourse`, `aki_course`, `lactate_course`, `date_aki_complications`, `has_unresolved_discharge_findings`, `load_aki_response_rules`, `holds_for_aki`, `holds_for_lactate`: AKI の経過、AKI・乳酸による保留、退院判定)、`renal_replacement` (`load_renal_replacement_rules`, `renal_replacement_step`, `decay_dialysis_clearance`: 血液透析)。
- `clinosim.modules.critical_care` — 臓器サポート: `oxygen_course` (`OxygenCourse`, `load_oxygen_course_rules`, `round_oxygen_flow`)、`icu_step_down` (`day_has_icu_support`, `step_down_day`)、`escalation` (`is_airway_escalation_needed`, `is_in_shock`, `is_icu_escalation_needed`)、酸素療法の閾値 `_oxygen_therapy_thresholds` (`_<topic>_thresholds` モジュールで、規則によりパッケージ間 import を許す)。
- `clinosim.locale` — 国別データ。
- `clinosim.codes` — emit 時のコード lookup。
- `clinosim.log` — 構造化 JSONL シミュレーションログ (`simulator.log`。Issue #3993): `configure`, `info`, `debug`, `record_stage_call`, `flush_stage_totals` (`engine.py`, `enrichers.py`, `cli_simulate.py`, `phases/_forward_loop.py`)。
- `clinosim.modules.clinical_course.complication_handlers` — 合併症アクションの handler (`run_complication_handlers`、`context.ComplicationActionContext`、`ComplicationActionEvent`、`OXYGEN_SUPPORT_NIV`)。`daily_loop._apply_complications` が `_StayComplicationActions` の上で実行する (Issue #4183)。
- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `complication_stop_orders`、`log_anticoagulation_withhold`、`localize_complication_name`。治療 handler (handler 20、`TREATMENT`、Issue #4185) が入院の `_StayComplicationActions` を渡して呼ぶ。
- `_StayComplicationActions` (`daily_loop.py`) は handler の context を実装する: `encounter_id`、`patient_id`、`country`、`attending_id`、`patient`、`admission_datetime`、`lab_results`、`active_complications`、`principal_icd_code`、`running` (`has_placed_order`)、`is_still_running` (`running_order(...) is not None`)、`running_medication_names`、`dvt_prophylaxis_planned`、`protocol_drugs`、`log_safety_skip`、`chart` (`chart_new_orders` の上)、`encounter_weight_kg` (`population.encounter_anthropometry.encounter_weight_kg` の上)、`creatinine_clearance` (`renal.renal_antibiotic_dose.creatinine_clearance` の上)、`gate_medication_orders_against` と `gate_medication_orders` (どちらも `medication_pipeline.apply_drug_safety_gate_to_orders` の上。後者は在宅薬を加える)。`daily_loop._apply_complications` は `run_complication_handlers(event, actions)` を 1 回だけ呼ぶ。
- `clinosim.modules.order.mar` (Issue #4206) — `generate_mar`、日々の MAR (`medication_pipeline.py` から移動)。`daily_loop._run_daily_loop`、`daily_loop.chart_new_orders`、`unknown_condition._simulate_unknown_condition` が呼ぶ。
- `clinosim.modules.order.medication_course` (Issue #4187) — `running_order` と `has_placed_order`。`run.orders` に対する入院中の実施中オーダーの問い (削除した非公開の `_running_order` と `_running_drug` に代わる)。`_StayComplicationActions.is_still_running` は `running_order(...) is not None`、`_StayComplicationActions.running` は `has_placed_order` である。
- `clinosim.modules.order.dose_placement` と `clinosim.modules.order.renal_placement` — オーダーを出す時点で決める用量: `dose_placement.decide_dose_at_placement` (`daily_loop._decide_dose_at_placement` が呼び、日次ループのオーダー発行箇所と `_StayComplicationActions.decide_doses_at_placement` がそれを通る)、`renal_placement.renal_dose_changes` (`daily_loop`)、`renal_placement.decide_renal_dose_at_placement` (`unknown_condition._simulate_unknown_condition`)、`renal_placement.decide_home_medication_renal_dose` (`medication_pipeline._generate_home_medication_orders`)。
- `clinosim.modules.clinical_course.sustained_complication` と `clinosim.modules.clinical_course.terminal_course` (Issue #4188) — 合併症の持続効果 (`SustainedHold`, `start_holds`, `advance_holds`, `inflammation_push_hold`。`daily_loop` が読む) と院内死亡直前の終末期経過 (`apply_terminal_course`, `drop_results_after_death`, `drop_orders_after_death`。`daily_loop._record_terminal_course` と `_drop_orders_after_death` が呼ぶ)。`simulator/` から移した。`vitals_pipeline` は `o2_for`, `o2_target`, `spo2_on_oxygen` を `clinosim.modules.critical_care.oxygen_therapy` から読み、7 つの `TERMINAL_*` 定数は `_daily_loop_thresholds.py` から `clinical_course/_clinical_course_thresholds.py` へ移った。
- `clinosim.modules.drug_safety` (Issue #4249) — `drugs_yielding_to`、`yield_stop_intent`、`yield_stop_entry`、`canonical_name`、`japanese_display`: `daily_loop._gate_medication_orders` (stay の `run` を受け取るようになった) は、二剤 rule が開始薬のために外す投与中の薬 (`keeps`) と開始薬を照合せず、`_stop_yielding_drugs` は開始が受け入れられたらその薬をマーカーと `switch` の安全スキップ記録で中止する。
- `clinosim.modules.drug_safety` (Issue #4258) — `drugs_yielding_to`、`yield_stop_entry`: `medication_pipeline.apply_drug_safety_gate_to_orders` は、二剤 rule がそのオーダーのために外す在宅薬 (`keeps`) と入院時オーダーを照合せず、オーダーが受け入れられたらその在宅薬の継続オーダーを置かずに入院時の保留を記録する (`_hold_leaving_continuations`)。
- `clinosim.modules.drug_safety.admission_holds` と `clinosim.modules.drug_safety.vital_holds` (Issue #4207) — 入院時の腎機能による保留 `load_renal_medication_rules`、`renal_admission_hold_reason`、`has_renal_list_hold` (`medication_pipeline._generate_home_medication_orders` が読む。`discharge_rx.renal_hold_drugs` は `load_renal_medication_rules` を読む) と、バイタルによる投与保留 `apply_vital_holds` (`daily_loop._run_daily_loop` と `unknown_condition._simulate_unknown_condition` が呼ぶ)。`renal_medication_rules.yaml` とともに `medication_pipeline.py` から移した (現在は `drug_safety/reference_data/`)。
- `clinosim.modules.clinical_course.complication_actions` と `clinosim.modules.clinical_course.complication_handlers` (Issue #4302) — `load_complication_action_rules`、`run_complication_handlers`。`daily_loop._start_archetype_treatments` は `complication_treatment` を書いた archetype の日 (骨折の肺塞栓症) について合併症ハンドラを実行する。文脈は `_ArchetypeComplicationActions` (発症日の投与記録をその日の投与記録に任せる `_StayComplicationActions`)。
- `clinosim.modules.order.step_down` (Issue #4113) — `step_down_days_left`。院内で開始した経口への切り替えの投与期間 (喘息発作の静注のあとの経口ステロイド) の退院時の残り日数で、`inpatient._finalize_discharge` が入院中の投与記録から数え、`discharge_rx.build_discharge_rx` に渡す (`course_days_left`)。その薬剤の `discharge_oral` の項目はその日数で処方し、入院中に投与期間が終わったときは処方しない (`discharge.step_down.course_ended_in_hospital`)。
- `clinosim.modules.clinical_course.complication_actions` (Issue #4385) — `has_complication_hold_on`: `daily_loop._place_medication_orders` は、それより前の時刻の合併症の保留・中止マーカーが保留する薬効分類の薬剤を置かない。

## 定数と設定

- **実行時設定** は
  [`SimulatorConfig`](../types/config.py) 経由で
  `clinosim/config/*.yaml` からロード。YAML スキーマは
  [`clinosim/config/README.ja.md`](../config/README.ja.md) 参照。
- **CLI フラグデフォルト** は `cli.py` と各 `cli_*.py` サブコマンド
  ハンドラに存在。`clinosim <subcommand> --help` および
  [`docs/getting-started/configuration.ja.md`](../../docs/getting-started/configuration.ja.md)
  でドキュメント化。
- **振る舞いごとの値** — 入院・救急・外来シミュレータの調整可能な値
  (記録・採血の時刻、退院の限界値、再入院率と死亡率、ED の時間と帰宅基準、
  受診の時間など) は `reference_data/` の YAML にあり、`_parameters.py` が
  読み込んで検査する。モデルの式の係数とカットオフ、および ADL、水分出納、
  スケジューリング、forced scenario、unknown condition の定数は
  `_<area>_thresholds.py` モジュール (10 ファイル、下のディレクトリ構成参照)
  に残る。

## ディレクトリ構成

シミュレーションオーケストレーション:

```
clinosim/simulator/
  __init__.py            公開 API (5 export)
  cli.py                 argparse エントリ、トップレベルサブコマンド
                         dispatch
  engine.py              run_alpha / run_beta / run_forced
  forced_complications.py  run_forced 用のテスト専用強制: プロトコルの合併症を指定日に発症させる
                         (ForcedScenario.force_complications。リファクタリング用コーパス、
                         Issue #3976)
  _setup.py              実行セットアップ / pre-flight ヘルパー (engine が再 export)
  _dispatch.py           病院イベント dispatch + 重複処理
                         (`_dispatch_hospital_events`)
  daily_loop.py          engine から抽出した per-day ループ
  hospital_ops.py        病院運用オーケストレーション
  inpatient.py           入院エンカウンターシミュレータ
  outpatient.py          外来エンカウンターシミュレータ
  emergency.py           ED エンカウンターシミュレータ
  discharge_gate.py      退院タイミング判定ロジック
  oral_intake.py         AVPU が P / U の間と人工呼吸管理中の絶飲食: 食事オーダーを NPO にし、
                         その間の経口投与を保留。乱数なし (Issue #3552;
                         reference_data/oral_intake.yaml)
  _parameters.py        入院・救急・外来シミュレータの調整可能な値を reference_data/ から読み込んで検査する (Issue #4753)
  outpatient_order_timing.py  外来オーダーを受診時間内に置く時刻: 10 分後を短い受診では受診時間の一定割合で頭打ちにする (Issue #3918;
                         reference_data/outpatient_order_timing.yaml)
  outpatient_oncology.py   外来受診の腫瘍治療ステップ: 化学療法サイクル (手技・薬剤オーダー・投与記録) と放射線治療 (Issue #4198)
  dialysis_visits.py       維持透析患者の外来血液透析の来院: 週間スケジュールをカレンダーイベント化 (Issue #4645)
  inpatient_dialysis.py    維持透析患者の入院中の透析日に記録する血液透析 Procedure (Issue #4656, #4662)
  rehab_courses.py         在宅退院後の外来リハビリテーションコース (カレンダーイベントとして計画) (Issue #4680)
  stroke_onset.py        急性脳卒中入院の最終健常確認時刻: 来院時刻からハッシュで引いた発症から来院までの
                         時間を引く。乱数ストリームは消費しない (Issue #3558;
                         reference_data/stroke_onset_to_arrival.yaml)
  vasoactive_support.py  昇圧薬・強心薬の離脱 (MAP 目標達成かつショック離脱) と
                         離脱後に退院まで 1 病日観察する判定 (Issue #3270)
  mixed_condition.py     混合入院 (condition_type "mixed") の併存疾患: 副診断として
                         コード化し、その疾患プロトコルの入院時オーダーを入院の
                         オーダーに統合し (入院時から、遅れて認識した場合は病日 1-3 から)、
                         治療開始後の数日で発症時の生理軸を元に戻す (Issue #3392)
  vasopressor_initiation.py  記録された平均血圧が輸液後も低い場合に昇圧薬を開始する
                         (固定病日ではなく生理状態駆動, Issue #3332)
  discharge_rx.py        退院時処方ビルダー
  antithrombotic_plan.py 脳梗塞の入院中・退院時の抗血栓療法
                         (プロトコルの `antithrombotic_plan`, Issue #3277)
  enrichers.py           enricher レジストリ (post-population / post-encounter / post-records)
  snapshot_view.py       終了日時点の表示: 入院は最後まで丸ごとシミュレートし、`view_records_at` が仕上げの後処理と出力の前に
                         一度だけレコードを切り取る (終了日に継続中の滞在、終了日より後に報告される結果)
  fhir_load.py           生成した FHIR コホートを transaction / batch Bundle で FHIR サーバーに送る (`clinosim load`。
                         設定は clinosim/config/fhir_load.yaml)
  fhir_import.py         `clinosim load --method import`: FHIR Bulk Data の `$import` 操作
  load_cleanup.py        全件のロードが済んだ実行の出力を削除する (`clinosim load --delete-after-load`)
  golden_tokens.py       保存する参照ナラティブ中の、権利者のある用語名称をコード体系とコードに置き換える
                         (reference_data/owner_text_policy.yaml)
  outpatient_dept.py     外来フォローアップ診療科リゾルバ
  prescription_supply.py 患者が持つ自宅薬ごとの supply。処方を継続する受診が、supply がまだ続く薬を飛ばすために使う (Issue #4785)
  perinatal.py           分娩エンカウンター + 新生児 emit (母の退院処方 = 鎮痛薬 + 母の維持的な常用薬の継続。帝王切開と経腟分娩のオーダーセットは `perinatal.yaml` の `cesarean.intraoperative_orders` と `vaginal.intrapartum_orders`、Issue #4199)
  _perinatal_complications.py  分娩合併症が記録に残すもの: `perinatal.yaml complications.effects` による
                         血圧の上書き・検査結果・薬剤オーダー (Issue #3661/#3662)
  unknown_condition.py   疾患プロトコルを持たない慢性疾患のハンドリング
  encounter_setup.py     エンカウンター構築・終了の共通手順 (オーダー紐付け、
                         admit source / disposition / priority 設定)
  ed_procedures.py       ED 受診内のベッドサイド処置のタイミング
  screening_visit.py     エンカウンタープロトコルに基づく定期スクリーニング
                         受診 (workup + スクリーニング検査)
  adl_ceiling.py         病期つき慢性疾患 (認知症 CDR 病期) による
                         病前 Barthel 項目上限
  sleep_study.py         OSA 患者の初回ポリソムノグラフィーの無呼吸低呼吸指数 (Issue #3837)
  diagnosis_rules.py     エンカウンターシミュレータの診断コーディング規則表
                         (reference_data/diagnosis_rules.yaml を読む)
  chronic_reconcile.py   患者の慢性疾患の発症日を受診記録と整合させる (Issue #3263)
  implied_chronic.py     入院が含意する慢性疾患。エンカウンターのプロファイルと人物レコードで同じ規則を使う (Issue #3263;
                         reference_data/implied_chronic_prevalence.yaml)
  injury_coding.py       疾患 YAML からの外傷入院のコーディング: 診断・手術・外因 (Issue #3258)
  sepsis_severity.py     敗血症の退院診断の重症度コード (敗血症性ショック /
                         重症敗血症 / 敗血症) を入院中のバイタル・MAR・検査
                         から決める (Issue #3269)。R65.2x の重症度は
                         A41.x 感染症の後に続く副傷病コードとして記録する
                         (Issue #3448)
  emergency.py (検査・治療) ED 受診のオーダーは 3 つの名前付きステップがこの順に受診の乱数列で作る:
                         _ed_lab_orders (検査オーダーとその結果)、
                         _ed_imaging_orders、_ed_treatment_orders (Issue #4197)
```

forward ループとフェーズ (`phases/`、7 モジュール + `__init__.py`):

```
  phases/_forward_loop.py        ForwardContext / EventQueue / run_forward_loop —
                                 run_beta が回す単一の月次ループ
  phases/_healthcare_calendar.py calendar_events_for_year / newborn_calendar_events /
                                 dispatch_calendar_event
  phases/_ed_slot.py             EDSlotSampler / dispatch_ed_slot
  phases/_readmission.py         schedule_readmission / dispatch_readmission
  phases/_post_discharge.py      schedule_post_discharge / dispatch_post_discharge
  phases/_preoperative.py        待機入院の前に行う外来の術前評価受診、結果は入院で再利用 (Issue #4681, #4701)
  phases/_wound_followup.py      縫合した裂創の ED 受診後の創部確認・抜糸の受診 (Issue #4682)
```

入院中の患者は外来受診しない (Issue #2996)。`dispatch_calendar_event` は
入院期間内に当たったカレンダー受診を退院翌日の同時刻へ延期し (キューに
再投入。暦年をまたぐ場合・スナップショット時点で入院中の場合は取りやめ)、
`dispatch_post_discharge` は後続入院の期間内に当たった退院後フォローアップを
取りやめる (後続入院が自身のフォローアップを予約する)。入院中かどうかの
判定は `_dispatch.InpatientStayIndex` が担う。入院期間内に当たった ED 受診枠も
同様に (繰り延べず) 取りやめる (Issue #3393)。`dispatch_ed_slot` が患者の
アクティベート前に判定する。

がんのサーベイランス処置 (大腸内視鏡・マンモグラフィなど。`chronic_followup.yaml`
の当該ブロックの `procedures:`) はそのがんのために行う (Issue #3868):
`ProcedureRecord.indication_code` が病態を持つ。慢性受診の後にカレンダーが
追加する腫瘍内科サバイバーシップ外来 (`_specialty_fanout_tick`、spec の `fanout`
フラグ) は自身の病態ブロックの処置を取る。無関係な慢性受診は、その期間の
専門外来がまだ後に控えている間 (`_own_visit_follows`、台帳の
`specialty_visits` から判定) はその病態の処置を専門外来に任せ、控えていない
ときは従来どおり受診上で行い、病態を適応とする。乱数は引かない。

予定外来は診療日に行う (Issue #3018)。休診日に当たったカレンダー受診
(慢性疾患フォローアップ、小児・予防接種、化学療法、健診) は次の診療日
(暦年をまたぐ場合は前の診療日) にキューへ入れ、退院後フォローアップは次の
診療日へ移す。休診日は `locale/<country>/clinic_calendar.yaml` を
`clinosim.locale.clinic_calendar` 経由で参照する (JP: 日曜・国民の祝日・休日・
12/29〜1/3、US: 日曜・連邦祝日)。イベントは乱数キーに予定日を使い続けるので
乱数列は動かない。救急受診は対象外。

パイプライン (3 ファイル):

```
  lab_pipeline.py        検査オーダー → サンプル → 結果パイプライン
  vitals_pipeline.py     vitals cadence + キャプチャパイプライン
  medication_pipeline.py 薬剤オーダー → 投与パイプライン
```

決定性とインストルメンテーション (2 ファイル):

```
  memoize.py             F4 スナップショット memoize (`--cache-dir`、非推奨)
  diff.py                スナップショット差分 → FHIR Bundle transaction (`clinosim diff`)
```

ヘルパー (2 ファイル):

```
  helpers.py             後方互換 re-export facade (modules/disease の
                         load_all_disease_protocols 含む)
  enumerate.py           網羅列挙モード (`clinosim enumerate`)
```

CLI サブコマンドハンドラ (14 ファイル):

```
  cli_common.py          共有 CLI ユーティリティ
  cli_simulate.py        `clinosim simulate` サブコマンド (+ `generate` エイリアス)
  cli_validate.py        `clinosim validate` サブコマンド
  cli_list_diseases.py   `clinosim list-diseases` サブコマンド
  cli_diff.py            `clinosim diff` サブコマンド
  cli_enumerate.py       `clinosim enumerate` サブコマンド
  cli_export_fhir.py     `clinosim export-fhir` サブコマンド
  cli_narrate.py         `clinosim narrate` / `check-narratives` サブコマンド
  cli_regenerate.py      `clinosim regenerate-goldens` サブコマンド
  cli_test_disease.py    `clinosim test-disease` サブコマンド
  cli_test_encounter.py  `clinosim test-encounter` サブコマンド
  cli_catalog_codes.py   `clinosim catalog-codes` サブコマンド (リリースが出力しうる全コードのカタログ、Issue #3763)
  cli_terminology.py     `clinosim terminology` サブコマンド (外部の用語集と FHIR パッケージの表示・取得・取り込み)
  cli_load.py            `clinosim load` サブコマンド (FHIR 出力をサーバーに送る)
```

リファレンスデータ (`reference_data/`、19 YAML):

```
  reference_data/adl_functional_ceilings.yaml  認知症 CDR 病期による病前 Barthel 上限 (adl_ceiling.py)
  reference_data/chronic_propagation.yaml     慢性疾患の伝播 (helpers.py)
  reference_data/diagnosis_rules.yaml         診断コーディング規則 (diagnosis_rules.py)
  reference_data/sleep_study.yaml             ポリソムノグラフィー結果の AHI 重症度帯 (sleep_study.py)
  reference_data/vasopressor_initiation.yaml  低血圧と輸液後の昇圧薬開始条件 (vasopressor_initiation.py)
  reference_data/vasoactive_weaning.yaml      昇圧薬・強心薬の離脱条件と離脱後の退院判定 (vasoactive_support.py)
  reference_data/outpatient_order_timing.yaml 外来オーダーを受診時間内に置く時刻 (outpatient_order_timing.py)
  reference_data/oral_intake.yaml             AVPU が P / U の間と人工呼吸管理中の絶飲食と、その間に保留する経口投与 (oral_intake.py)
  reference_data/mixed_condition.yaml         混合入院の併存疾患の遅れた認識・回復・オーダー統合 (mixed_condition.py)
  reference_data/implied_chronic_prevalence.yaml  入院が含意する慢性疾患の有病率 (implied_chronic.py)
  reference_data/stroke_onset_to_arrival.yaml 国別の急性脳卒中の発症から来院までの時間 (stroke_onset.py)
  reference_data/post_discharge_rehab.yaml   在宅退院後にリハビリテーションコースへ通う疾患と、参加確率・開始遅延・回数の帯 (rehab_courses.py)
  reference_data/vitals_schedule.yaml        バイタル測定の日数区分、測定時刻、モニタリング時刻、看護記録の条件 (_parameters.py)
  reference_data/discharge_gate.yaml          退院の安全上の限界、再入院と院内死亡の率・倍率・年齢区分 (_parameters.py)
  reference_data/daily_loop.yaml              朝の採血時刻、検査頻度、日付のずれ、食事の切り替え、気道確保の時刻 (_parameters.py)
  reference_data/stay.yaml                    入院と退院の時刻 (_parameters.py)
  reference_data/ed_workflow.yaml             救急外来の時間、標準検査、処置の順序、帰宅の基準 (_parameters.py)
  reference_data/outpatient_visit.yaml        外来の時間と処方日数 (_parameters.py)
  reference_data/owner_text_policy.yaml       保存する golden に含めてはならない用語名称の判定 (golden_tokens.py)
```

抽出済閾値定数 (10 ファイル、`_<area>_thresholds.py`):

```
  _adl_thresholds.py
  _daily_io_thresholds.py
  _daily_loop_thresholds.py
  _discharge_gate_thresholds.py
  _ed_thresholds.py
  _forced_scenario_thresholds.py
  _scheduling_thresholds.py
  _stay_thresholds.py
  _unknown_condition_thresholds.py
  _vitals_schedule_thresholds.py
```

退院処方 (`discharge_rx.py`、Issue #4189): `build_discharge_rx` は `_DischargeDraft` を 1 つ作り (呼び出しの引数、保留が名指しできる薬剤キー、プロトコルの退院時保留、持参薬、それまでの処方項目・重複判定キー・保留の待ち行列)、候補項目をすべて、それを第 1 引数に取るモジュールレベルの判定関数に渡す: `_append_item` (アレルギー、中止クラス、腎機能による保留、AKI による保留、プロトコルによる保留、重複、抗血栓薬 3 剤併用、併用整理、用量)、`_has_allergy_conflict` (代替薬を `_append_item` 経由で処方する)、`_has_aki_hold`、`_has_reconcile_conflict`、`_record_hold`。各判定は項目を除く・置き換えるときに自身を数える (`discharge.hold.renal`、`discharge.hold.protocol`、`discharge.hold.aki`、`discharge.hold.allergy`、`discharge.reconcile.dropped`、`discharge.reconcile.evicted`。`clinosim/fired_counters.py`)。判定関数は乱数を引かない。乱数を引くのは `build_discharge_rx` に渡す入院の RNG だけで、下記の取得元ステップのうち 2 つの中で `sample_with_exclusive_classes` が引く。

退院処方の取得元 (Issue #4190) は同じ下書きを取るモジュールレベルのステップで、`build_discharge_rx` がこの順に呼ぶ: `_add_protocol_discharge_oral` (プロトコルの `discharge_oral`。排他クラスごとに最大 1 剤。入院の RNG を引く)、`_add_chronic_continuation` (ベースラインと現在の持参薬。28 日分、自宅での用法)、`_add_continue_at_discharge` (`continue_at_discharge` を指定したプロトコルの薬剤区分: 脳卒中プロトコルの抗血栓療法計画、それ以外は区分の経口薬。最初のステップの後に同じ RNG を引く)、`_add_complication_continuation` (合併症が開始した抗凝固薬、抗血栓薬 3 剤併用の制限 `discharge.triple_antithrombotic.checked`、出血で保留した持参抗凝固薬ごとの判断)、`_dose_for_child` (小児の体重換算用量、`order.child_dosing.discharge`)、`_log_pending_holds` (最終処方にない薬剤の保留を記録)。乱数生成器を受け取るのは引く 2 ステップだけ。プロトコル・continue_at_discharge の項目、合併症の抗凝固薬、アレルギー代替薬は `_append_item` の判定をすべて通る。継続する持参薬が通るのは腎機能・AKI・プロトコルの退院時保留 (`_has_protocol_hold`、Issue #4221)・アレルギー・重複・併用整理の判定だけで、中止クラスの保留は通らない。

入院滞在 (`inpatient._simulate_patient`) は段階に分けて進む。入院時の段階は `inpatient._admit` (Issue #4204) で、重症度とアーキタイプ、再入院の持ち越しと発症を反映した生理状態、入院時刻・診療科・担当スタッフ・病棟・病床を持つ encounter、在院日数、入院時オーダーと画像検査、併存疾患のオーダー、入院時の薬剤安全ゲートと照合を経た持参薬、手術、ベッドサイド処置、鑑別診断、疾患が示唆する慢性疾患を扱う。これらをこの順に 5 つの段 (`_admission_state`、`_admission_encounter`、`_admission_orders`、`_admission_home_medications`、`_admission_procedures`) で実行し、戻り値は frozen な `inpatient._Admission` で、続く日次ループ (`daily_loop._run_daily_loop`) は入院時の段階が使い終えた位置から滞在の `rng` を引き継ぐため、乱数を引く順序は変わらない。

日次ループの後の記録組み立ての段階は `inpatient._assemble_record` (Issue #4205) である。`_Admission` と日次ループの `daily_loop.DailyLoopResult` を受け取り、導出したせん妄とエスカレーションの処置を加えてから、次の 4 つの段をこの順に実行する: `_record_diagnosis` (最終診断、コード化した合併症、正解データ)、`_record_discharge` (退院時刻、退院処方を作る `_finalize_discharge`、投与漏れの単回投与)、`_record_procedures` (処置とリハビリの在院期間への当てはめ、心エコーの時刻合わせ、微生物検査)、`_record_death` (院内死亡を患者の死亡とする)。その後 `CIFPatientRecord` を組み立て、encounter 後の段階 (`_run_post_encounter_stage`) を実行する。滞在の `rng` から引くのは最終診断とその後の退院時刻だけで、退院時刻は `_finalize_discharge` の直前のままである。

救急のオーダー (検査、画像、治療)、入院時のワークアップオーダー、併存疾患のオーダーの時刻は、`encounter.timing.place_in_window` で受診の期間 (window) の中に置く (Issue #4202。`clamp` 方針は、抽選した時刻が期間の始点より前なら抽選の後で始点に留め、`encounter.window.clamped` として数える)。救急経由の入院では、ED ブリッジ Encounter の id を `triage.engine.ed_bridge_encounter_id` で記録する。

入院の人物への書き戻し(`helpers._deactivate_to_layer1`)は現在の服用薬を退院処方で置き換え、`_note_held_medications`(Issue #4243)で、入院の疾患プロトコルが退院時に保留した在宅薬(`disease.discharge_holds.held_home_medications`)をそれぞれ `HeldMedication` として `PersonRecord.held_medications` に残し、キャッシュ済みのすべてのプロファイルに同期する。新しい処方がその薬を含む保留中の項目は退院日で終わる(`held_medication.recorded`、`held_medication.ended.prescribed`)。新しい処方が保留の覆うクラスの別の薬を含むときも保留は終わる(`disease.discharge_holds.held_drug_keys`、Issue #4288)。後の年のプロファイルは保留中の項目が覆う薬をすべて除く(`patient.activator`、`held_medication.kept_off.derived`、Issue #4288)。乱数は引かない。

外来の継続処方は保留した在宅薬を規則で再開する(Issue #4288)。処方を継続する受診で、`outpatient._resume_held_medications` は保留中の項目ごとに `disease.discharge_holds.is_resumption_due` に問い合わせる(保留したプロトコルの `resume` 規則: 脳出血の在宅抗凝固薬は、心房細動があれば入院初日から 49 日後)。再開する薬は在宅の用法用量で再び現在の服用薬になり、`_renewal_prescription` がそれを処方に載せ、保留は受診日に結果 `resumed` で終わる(`held_medication.resumed`。有効なアレルギーが除外する薬は保留を続ける、`held_medication.resume.is_allergy_blocked`)。乱数は引かない。保留した薬が、現在の長期服用薬と併用してはならない場合(退院時の併用整理と同じ判定 `drug_safety.reconciliation_drops_candidate`。例: その間に開始した ACE 阻害薬に対する ARB)は、どちらの再開経路でも再開しない。保留は結果 `replaced` で終わり、理由を `safety_skip_log` に記録し、FHIR の `MedicationStatement` は `stopped` になる(`held_replacement`、Issue #4764)。保留が腎機能の回復を待っていて入院最後のクレアチニンが回復を示さない間、退院時には保留中の薬自体(ベースライン一覧からの再開)も、AKI の保留対象でもある併用不可の 2 剤目も処方しない。開始した場合は保留を `replaced` で閉じる。

入院中の合併症が退院処方について決めることは 1 つの値として届く (Issue #4201)。`_finalize_discharge` は死亡で終わらない入院について `clinical_course.complication_handlers.complication_discharge_effects` を呼び、その `ComplicationDischargeEffects` (加える項目、除外するクラスと除外しないクラス、出血で保留した在宅の抗凝固薬) を `build_discharge_rx(complication_effects=)` に渡す。`build_discharge_rx` はこれを `_DischargeDraft` に持ち、`_append_item` のクラスの確認と `_add_complication_continuation(state)` がそのフィールドを読む。合併症アクションの新しい退院時の帰結は `clinical_course` のその handler の `discharge_effects` であり、`inpatient.py` と `discharge_rx.py` は編集しない。
退院処方は入院中のクレアチニンクリアランスを読む (Issue #4176)。`_record_discharge` は日次ループの結果を `_finalize_discharge(lab_results=)` に渡し、`_finalize_discharge` はそれを国とともに `build_discharge_rx(renal=RenalDoseContext(...))` に渡す。すべての追加ステップの後、`_dose_for_renal` は経口の退院時区分がある薬剤 (`renal.renal_antibiotic_dose.oral_band_decision`、区分は `renal/reference_data/renal_antibiotic_dosing.yaml` の `discharge_oral`) の各項目を、退院時刻のクリアランス (入院中の抗菌薬用量と同じ関数 `creatinine_clearance`) で調整する。クリアランスは項目に記録し (`renal_crcl_ml_per_minute`)、下げた用量は項目の用量と記述済みの用量テキストを置き換え (`renal_dose_adjusted`)、そのクリアランスで添付文書が投与対象外とする薬剤は処方から外して退院時保留として記録する (`renal.discharge_dose.adjusted`、`renal.discharge_dose.withheld`)。
`_dose_for_renal` がクリアランスで外した薬剤は、患者が服用していたかどうかに関わらず記録する (Issue #4266)。その保留は `taken` を渡さず、規則 ID `DISCHARGE_RENAL_WITHHOLD_RULE` (`modules/_shared.py`) を使い、退院時サマリーの入院経過が理由と外来で判断する内容とともに記載する。ほかの退院時保留は従来どおり患者が服用した薬だけを記録する (Issue #2992)。
スナップショット時点で入院継続中の滞在は、臨床経過もそこで終わる (Issue #4298)。どの滞在も終了日に関係なく予定の終わりまでシミュレートし、その後 `engine.finish_run` (と `run_forced`) が `snapshot_view.view_records_at` を呼びます。その中の `cut_open_stay_course_at_snapshot` が、スナップショット日より後の合併症・作業診断・生理状態と、その日より後の合併症の軽快の記録を落とす (仕様: `docs/design-guides/encounter-lifecycle-and-export-spec.ja.md` 3 節)。
`_dose_for_renal` は最終的な項目一覧を読むため、継続する持参薬もプロトコルや計画の薬剤と同じ腎機能規則を通る (Issue #4285)。日本では持参のアピキサバン・ワルファリンと脳卒中計画のワルファリンを、添付文書のクリアランス制限未満で処方から外して記録する (持参薬なら `renal.discharge_dose.withheld_home_medication`)。他の抗凝固薬では置き換えない。

同じ切り取りで、継続中の滞在の ICU の経過もスナップショットで終わる (Issue #4343)。スナップショット日より後の ICU 退室日を落とし (患者はまだ ICU におり、FHIR `Encounter.classHistory` は終わりの無い ICU の期間で終わる)、その日より後の ICU 入室日は入室ごと落とす (仕様: `docs/design-guides/encounter-lifecycle-and-export-spec.ja.md` 3 節)。

退院時の照合は、`drug_safety.discharge_reconciliation_keeps_taken` に載る規則 (Issue #4284: DOAC 2 剤) では患者が服用している薬を残す。`_has_reconcile_conflict` が `_keep_taken_agent` を呼び、先後に関わらず現在の常用薬を残してプロトコルの薬を外し、投与の有無に関わらず `DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE` (`modules/_shared.py`、`discharge.reconcile.taken_agent_kept`) で記録する。退院時サマリーの入院経過が、継続する抗凝固薬とともに記載する。
出血による抗血栓薬の保留は、その中止マーカーを通じて退院処方に届く (Issue #4294): `complication_discharge_effects` が `held_antithrombotics` (`clinical_course.complication_actions.held_antithrombotics`: `complication_hold` のマーカーが経口オーダーまたは合併症の治療オーダーを止め、何も再開していない抗凝固薬・抗血小板薬) を与える。`_add_continue_at_discharge` は計画の `discharge_specs` に `hemorrhage=` を渡し、計画は抗凝固薬も抗血小板薬も出さない。`_hold_bleed_antithrombotics` は在宅薬でない各保留薬を `DISCHARGE_BLEED_WITHHOLD_RULE` の退院時保留として記録し (`discharge.hold.bleed`)、退院時サマリーと退院時指導がこれを記載する。

`_dose_for_renal` は処方の抗凝固薬が静脈血栓塞栓症を対象とするかどうか (`renal.renal_antibiotic_dose.treats_venous_thromboembolism`: 肺血栓塞栓症または深部静脈血栓症の入院、またはその慢性疾患) を腎機能規則に渡し、`_generate_home_medication_orders` は入院の疾患を入院時オーダーの判断に渡す (Issue #4285)。日本のアピキサバンとリバーロキサバンの添付文書はこの適応をクリアランス 30mL/min 未満で禁忌とし、米国のリバーロキサバンの添付文書は 15mL/min 未満で避けるとする。

経口の腎機能区分を持つ薬剤の継続する持参薬は、入院中のオーダーも同じ区分で決める (Issue #4319)。添付文書の基準による用量の手順の後、`_generate_home_medication_orders` は `order.renal_placement.decide_home_medication_renal_dose` (`renal.renal_antibiotic_dose.oral_renal_dose_at_placement` を通した `oral_band_decision` と同じ区分の関数) を、オーダー時刻での患者の普段のクレアチニンによるクリアランスについて呼ぶ。下げた用量はその用量と在宅での用量を述べるオーダー目的 (`order_intent.home_med_renal_label_dose`) でオーダーし、添付文書が投与対象外とするクリアランスではその薬をオーダーせず腎機能による入院時保留と同じように記録し (`renal.home_medication_dose.withheld`)、オーダーはクリアランスを記録する (`renal.home_medication_dose.clearance_recorded`)。

退院時に腎機能を理由に外した在宅薬も保留中の薬とする(Issue #4331)。`helpers._note_held_medications` は、入院時の在宅薬のうちその入院の安全スキップログが腎機能で保留したもの(`_renal_withheld_home_medications`: 規則 ID `DISCHARGE_RENAL_WITHHOLD_RULE`、または腎機能保留リストの腎機能低下の理由)を、理由 `renal` と記録された理由の文とともに記録する。年ごとのプロファイルはそれを除き、どの受診でも継続処方しない。処方を継続する受診では `outpatient._restart_renal_holds` が受診のクレアチニンで退院時の腎機能の規則を改めて判断し(`_renal_rule_at_visit`。受診は検査結果を `_renewal_prescription` に渡す。Issue #4548: 受診時の腎機能状態は読まない)、どの規則も外さないときだけ再開する。クレアチニンのない受診では保留が続く。

頭蓋内出血が保留した在宅の抗凝固薬・抗血小板薬も保留中の薬とする(Issue #4337)。合併症の退院時の影響がその保留を退院時にも続けるもの(`discharge_held`)とするとき、`discharge_rx._hold_bleed_antithrombotics` は退院処方から外して `DISCHARGE_BLEED_WITHHOLD_RULE` で記録し、`helpers._note_held_medications` はそのように記録された入院時の在宅薬(`_bleed_withheld_home_medications`。腎機能による保留と共通の `_logged_home_medication_holds`)を、理由 `bleed` と記録された理由の文とともに記録する。どの受診も再開しない(出血性脳卒中プロトコルの再開規則は出血性変化には適用しない)。その薬を載せる後の退院処方で保留は終わる。

急性腎障害のため退院時に保留した在宅薬は、クレアチニンの再検で回復が示されると再開する(Issue #4350)。`helpers._note_held_medications` は AKI 経過が退院時に保留した在宅薬も記録し(`_aki_held_home_medications`、理由 `aki`)、腎機能の回復を読む再開規則の保留には患者の平常時のクレアチニンを基準値として持たせる(生理プロファイルのない患者だけ入院中のクレアチニンの最低値、`_note_baseline_creatinine`、Issue #4433)。`outpatient._renewal_prescription` は処方を継続する受診と退院後受診(`post_discharge`、退院指導が告げる再検)で保留中の薬を改めて判断する。`_resume_held_medications` は受診のクレアチニン(`_visit_creatinine`。`_renal_rule_at_visit` も読む)を `disease.discharge_holds.is_resumption_due` に渡し、`renal_recovered` の薬は受診時に退院時の腎機能の規則が外さない場合だけ再開する。薬を再開した退院後受診は処方を継続する(`held_medication.resumed.is_renal_recovered`、`held_medication.resume.renal_rule_withholds`、`held_medication.recorded.aki`)。

処方を継続する受診は、薬の supply が尽きるときだけその薬を処方する(Issue #4785)。`prescription_supply`(`OutpatientVisitLedger`)が薬ごとに、退院処方または直近の継続処方の supply の終わりと用量を記録し(`prescription_supply.note_supply`。`helpers._deactivate_to_layer1` と `_renewal_prescription` から)、`supply_covers` は受診日から見て supply が `chronic_followup.yaml::_prescription_renewal.refill_margin_days` を超えて残る薬を処方から外す(`outpatient_renewal.supply_covered`)。supply の記録がない薬、用量が変わった薬、supply の終わりが余白以内の薬は処方し、処方するものがない受診は処方を書かない。乱数は引かない。

日次ループは入院日を 1 つの時計で表す (Issue #4385)。`daily_loop.loop_day_order_time` は、ループ日のアーキタイプの追加検査・中止・開始、第 3 病日の治療強化、脳卒中計画の手順のオーダーの時刻を決める (ループ日 0 は入院の 2 時間後、ループ日 N (N >= 1) はその暦日の 10 時から正午まで)。そのためその日の合併症 (発症は正午、マーカーは 13 時) は呼び出し順と同じく時刻でもその日の経過の変更の後になり、その保留が変更を止める。`daily_loop._place_medication_orders` は、入院中にそれより前に合併症が保留・中止した薬効分類の薬剤を置かない (`clinical_course.complication_actions.has_complication_hold_on`)。

archetype の日の `complication_treatment` が治療する合併症を記録する (Issue #4400)。`daily_loop._start_archetype_treatments` は、入院がすでに持つ場合を除き、`_apply_complications` が引いた合併症に使う書き手 `daily_loop._record_complication` (発症日、その日の正午の発症時刻、`source="daily_loop"`) でこれを記録し、`_apply_complications` は記録がすでに持つ合併症を引いても再び記録も治療もしない (`_has_complication`)。入院の乱数の引きは変わらない。

退院日は退院時刻まで投与を記録する (Issue #4430)。ループは病日 `0 .. actual_los - 1` を記録し、退院は暦日 `actual_los` にあるので、ループのあとに `daily_loop._discharge_day_doses` がその日を始め (昇圧薬の離脱、ケトアシドーシスの切り替え、維持輸液の中止)、まだ続いているオーダーを入院の保留とともに記録する (職員の抽選は入院の RNG)。`DailyLoopResult.discharge_day_mars` は暦日全体を持ち、`inpatient._record_discharge` は `missed_single_doses` の前に、抽選した退院時刻以前の投与を残す (`medication_pipeline.doses_before_discharge`)。死亡のあとは何も記録せず、スナップショット時点で入院中の入院のスナップショット以後は終了日時点の表示 (`snapshot_view.py`) で除く。

入院の頭蓋内出血による保留は日次ループで一度だけ記録する (Issue #4457)。退院時にも保留を続けるアクションを名指す病態経過の中止では `daily_loop._stop_archetype_medications` が、合併症の中止では `_StayComplicationActions.record_bleed_hold` が、保留するオーダーの有無にかかわらず記録する (`complication_actions.record_stay_bleed_hold`)。`_apply_antithrombotic_plan` はその時刻以降何も開始せず、`_place_medication_orders` は保留する分類の薬剤を置かず (`has_complication_hold_on(..., run.bleed_hold)`、Issue #4385)、合併症のハンドラーはコンテキスト (`bleed_hold`) から読み、`inpatient._finalize_discharge` は `DailyLoopResult.bleed_hold` を合併症の退院時の影響に渡し、`discharge_rx._hold_bleed_antithrombotics` と脳卒中の計画の退院時のステップが読む (`classes_held_for_stay`)。

## 保存状態 (`state/`)

`clinosim/simulator/state/` は forward ループと仕上げの手順の間のエンジン状態を保存・復元します。`checkpoint.py` (clinosim のバージョンとコミット、設定、終了日を記すチェックポイントファイル)、`store.py` (状態を 1 つの SQLite ファイルに保存。住民 1 人、レコード 1 件、予定イベントの 1 日ごとに 1 行で、行ごとにハッシュを持つ。再開は必要な行だけを読み、`save_changes` は変わった行だけを新しいディレクトリに書き込む)、`engine_state.py` (forward ループが残した状態を保存する `save_engine_state`)、`affected.py` (再開が再計算する患者の決定)、`home.py` (データセットホーム `HOME/state`、`HOME/state.new`、`HOME/state.prev`、`HOME/deltas/<end>` と状態の置き換え)、`ledger.py` (これまでに書き出した全内容の患者ごとのダイジェストと、`clinosim/next_change.py` による各患者の次に変化する日)、`delta.py` (その台帳と比べた実行の差分)、`loaded.py` (各 FHIR サーバーがどの差分まで受け付けたか。`clinosim load` が使う)、`resume.py` (再開する実行がチェックポイントから引き継ぐ設定と、それに矛盾するオプション) から成ります。`clinosim simulate --save-state HOME` がこれらを使います。`clinosim simulate --resume HOME` はその状態を復元して保存された終了日の翌日から実行を続け、結果は全期間を 1 回で実行した場合と同じになります。詳細は [増分生成](../../docs/reference/incremental-generation.ja.md) を参照してください。

## テスト

```bash
pytest tests/unit -k simulator -q          # 単体テスト
pytest tests/integration -q                # エンドツーエンド + byte-diff
```

`clinosim.simulator` を参照するテストファイルは約 600。統合テストは
固定 seed でのフル走行 byte-diff 決定性を網羅。単体テストは個別
パイプラインステージ、退院ゲートエッジケース、閾値定数挙動が中心。

## オーナー

`maintainers@` — [`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md) 参照。

英語版: [`README.md`](README.md)。
