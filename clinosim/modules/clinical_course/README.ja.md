# `clinosim.modules.clinical_course` — trajectory archetype + 日次 directive engine

## 概要

日 scale の臨床 trajectory を所有する: 入院時に disease YAML の
`course_archetypes` (例 `smooth_recovery`, `gradual_deterioration`,
`sudden_deterioration`, `treatment_resistant`) から 1 つを選出し、
[`clinosim.modules.physiology`](../physiology/README.ja.md) が state
vector に適用する日次 `StateChangeDirective` を評価し、疾患スコープの
リスク条件による合併症を評価し、診断有効度の feedback で trajectory
を補正する。`physiology` が「現時点 state の意味」を決めるのに対し、
`clinical_course` は「翌日以降 state をどう動かすか」を決める。

## Scope

- **In scope**: `sample_archetype` (YAML archetype 確率 — または
  built-in fallback 表 — + 重症度 tier multiplier + per-disease
  `archetype_modifiers` の患者リスク調整、すべて
  `normalize_probabilities(fallback="raise")` を通して正規化);
  `get_daily_directive` (年齢による速度 / 時間伸縮、
  treatment-sensitivity による回復スケール、免疫反応性による
  amplitude modulation、任意の日次 noise を伴う trajectory 補間);
  `evaluate_complications` (合併症ごとの onset window、parent cascade、
  日次確率、`risk_factors` multiplier。条件は `_evaluate_risk_condition`
  が `complication_risk_conditions.py` の語彙 — 年齢 / 性別 / 重症度 /
  不動 / state 変数閾値 / ICD alias / stay context 条件 — で解決、
  Issue #2093); `compute_diagnosis_effectiveness` +
  `apply_diagnosis_modifier` (診断駆動の補正を trajectory に戻す);
  `natural_recovery_directive` (archetype directive に毎日加算する
  小さな自然回復 directive); disease YAML の `course_archetypes` /
  `archetype_modifiers` / `complications[].risk_factors` に対する
  load 時 validator。simulator・document・output・observation・validator
  が読む**合併症の語彙**: イベントスキーマ (`complications.py`:
  `build_complication`, `complication_names`, `normalized_complications`,
  `normalize_complication`)、合併症のコード化した診断 (`complication_dx.py`)、
  意識レベル低下の持続から導出するせん妄 (`delirium.py`。Issue #3991, #3519, #3673)と、合併症トークンの表示ラベル
  (`complication_labels.py`、Issue #3992)。合併症の持続効果
  (`sustained_complication.py`) と院内死亡直前の終末期経過 (`terminal_course.py`)。
  `clinosim/simulator/` から移した (Issue #4188)。
- **Out of scope**: state vector 意味論 + coupling
  ([`clinosim.modules.physiology`](../physiology/README.ja.md))、disease
  YAML schema 本体
  ([`clinosim.modules.disease`](../disease/README.ja.md))、encounter
  timeline ([`clinosim.modules.encounter`](../encounter/README.ja.md))、
  日次 loop mechanics
  ([`clinosim.simulator.daily_loop`](../../simulator/daily_loop.py))。

## Public API

`__init__.py` は空。呼び出し側は `engine.py` と、下に挙げる非アンダースコアのサブモジュールから直接 import:

```python
from clinosim.modules.clinical_course.engine import (
    sample_archetype,                # (severity, profile, rng, protocol_archetypes=None, protocol_modifiers=None, patient=None) -> archetype_name
    get_daily_directive,             # (archetype_name, day, profile, protocol_archetypes=None, age=70, rng=None, time_scale=1.0) -> StateChangeDirective
    course_time_scale,               # (disease_id, severity) -> float — 疾患・重症度別に較正した経過速度 (Issue #3931)
    evaluate_complications,          # (day, state, patient, complications, active_complications, rng, severity="moderate", context=None) -> list[dict]
    compute_diagnosis_effectiveness, # (working_diagnosis, ground_truth_disease, diagnosis_confidence, day, diagnostic_difficulty=0.3) -> float
    apply_diagnosis_modifier,        # (directive, effectiveness, current_volume=0.0, current_ph=0.0, current_glucose=0.0) -> StateChangeDirective — 0 に向かうのが改善の変数はそれ自身の現在値で判定 (Issue #4545)
    natural_recovery_directive,      # (day, disease_id, severity, profile, treatment_effectiveness=1.0, time_scale=1.0, current_volume=0.0) -> StateChangeDirective — 体液量の項は current_volume を両側から 0 へ戻し、0 を越えない (Issue #4545)
    validate_complication_risk_factors,  # (disease_id, complications, *, source="") -> None — ファイルとキーのパスを示す語彙の fail-loud check
    is_supported_risk_condition,     # (condition) -> bool — 評価される名前 (未知でも planned でもない)
    RISK_FACTOR_PREDICATES,          # PredicateRegistry — 解決順に並べた risk factor 語彙 (Issue #4488)
    planned_risk_factor_report,      # () -> dict[str, int] — planned (常に False) の名前と YAML のエントリ数
    validate_course_archetypes,      # (disease_id, course_archetypes) -> None — `course_archetypes[].trajectory[]` の state-variable キーの fail-loud check (disease protocol が load 時に呼ぶ)
    validate_archetype_modifiers,    # (disease_id, modifiers, archetype_names, *, source="") -> None — 疾患の `archetype_modifiers` の fail-loud check (ファイルとキーパスを示す)
    FALLBACK_PROBABILITIES,          # dict[str, float] — 汎用の重症度 archetype 確率 (reference_data/fallback_archetypes.yaml)
)
from clinosim.modules.clinical_course.complication_risk_conditions import (
    ComplicationContext,             # context risk factor 用の stay context (薬剤 / device / 処置)
    DRUG_CLASSES,
)
from clinosim.modules.clinical_course.modifier_conditions import (
    SEVERITY_MODIFIER_PREDICATES,    # PredicateRegistry — severity modifier の語彙 (facts: person record 1 件、Issue #4489)
    ARCHETYPE_MODIFIER_PREDICATES,   # PredicateRegistry — archetype modifier の語彙 (facts: ArchetypeFacts(profile, patient))
    PERSON_CONDITIONS,               # frozenset[str] — person record で評価する患者レベルの名前
    evaluate_person_condition,       # (condition, person) -> bool — planned と未知の名前は False
)
from clinosim.modules.clinical_course.complications import (
    SOURCES,                         # 合併症エントリの `source` に許す値
    build_complication,              # (name, onset_day, onset_datetime, source) -> dict — エントリの唯一のコンストラクタ
    normalize_complication,          # (entry) -> dict — str / dict を正準エントリへ
    normalized_complications,        # (entries) -> list[dict]
    complication_names,              # (entries) -> list[str] — 名前のみ
)
from clinosim.modules.clinical_course.complication_dx import (
    complication_diagnoses,          # (complications, stay_codes, chronic_codes=(), disease_id="") -> (entries, carried): コード化した合併症の日付付き `working_diagnoses` エントリ
    complication_diagnosis_code,     # (token, disease_id="", stay_codes=()) -> 内部診断コード or ""
    complication_diagnosis_codes,    # () -> トークン -> コード表
    diagnosis_category,              # (code) -> 3 文字カテゴリ
    non_diagnosis_tokens,            # () -> 病名を持たないトークン
    pending_tokens,                  # () -> コード待ちのトークン
    WORKING_DIAGNOSIS_SOURCE,        # 合併症の working_diagnoses エントリの出所
    ComplicationDiagnosisCodes,      # reference_data/complication_diagnosis_codes.yaml のモデル
)
from clinosim.modules.clinical_course.complication_labels import (
    complication_label,              # (name, lang) -> str — 合併症トークンの表示ラベル: 指定言語、次に英語、最後に整形したトークン (Issue #3992)
)
from clinosim.modules.clinical_course.delirium import (
    derive_delirium,                 # (vitals, susceptibility, admission_datetime, existing=()) -> エントリ or None
    has_delirium,                    # (complication_names) -> bool
    delirium_code,                   # () -> せん妄の ICD-10-CM / ICD-10 コード
    delirium_token_code,             # (token) -> コード or ""
    load_delirium_rules,                  # () -> DeliriumRules (reference_data/delirium_derivation.yaml)
)
from clinosim.modules.clinical_course.complication_entry import (
    validate_complication_entries,   # (disease_id, entries, *, source="") -> None — プロトコルの合併症ブロックの形の fail-loud check。entries は変更しない (Issue #4138)
    ComplicationEntry,               # 合併症ブロック 1 件のモデル (extra="forbid"、strict。入れ子は ComplicationRiskFactor / SustainedEffectSpec)
    SustainedEffectSpec,             # `sustained_state` 1 件のモデル (sustained_complication.py が読む)
)
from clinosim.modules.clinical_course.complication_actions import (  # simulator/ から移動 (Issue #4145)。乱数なし
    load_complication_action_rules,       # () -> ComplicationActionRules (reference_data/complication_actions.yaml)
    canonical_action,                # (action) -> 合併症 action の正規の表記
    antibiotic_actions_of, airway_actions_of, treatment_actions_of, stop_actions_of,  # (complication) -> 実行する action キー
    regimen_protocol_id,             # (action, complication_name) -> 経験的治療のプロトコル id または None
    first_line_antibiotics,          # (first_line_block, country_key) -> 第一選択の抗菌薬エントリ
    treatment_candidates,            # (action, country_key, severity=None, recurrence_risk=False) -> レジメンのエントリ
    treatment_severity, has_recurrence_risk, renal_decision, step_down_candidates, candidates_in,
    dose_reduction_rule, reduced_dose,  # 添付文書の減量 (エドキサバン, Issue #3896)
    with_reduced_dose,               # (entry, weight_kg: () -> float, active_drugs) -> 減量した用量のエントリ、記述済みの用法文は持たない (Issue #4252)
    is_therapeutic_anticoagulant_order, oral_switch_start, stop_parenteral_course_at,
    complication_discharge_specs, held_home_anticoagulants, complication_stopped_antibiotic_classes,  # 退院時
    held_antithrombotics,            # (orders) -> 出血が保留し何も再開していない抗凝固薬・抗血小板薬 (Issue #4294)
    stop_action_of_marker,           # (order) -> `Order.stop_action` から読んだ、そのマーカーを書いた中止アクション。なければ None (Issue #4337)
    discharge_held_antithrombotics,  # (orders) -> 保留した抗血栓薬のうち退院時にも保留を続けるものと理由の句 (Issue #4337)
    is_hold_marker,                  # (order) -> 中止マーカーが出血のために薬を保留するか: `complication_hold`、またはそのようなアクションを名指す archetype の中止 (Issue #4429)
    complication_held_classes,       # (marker) -> 合併症の保留・中止マーカーが保留する薬効分類と除外する分類 (Issue #4385)
    has_complication_hold_on,            # (orders, order, bleed_hold=None) -> 薬剤オーダーより前の時刻でその薬効分類を保留する合併症の保留・中止マーカーがあるか (Issue #4385)、入院の頭蓋内出血による保留がその分類を除外するか (Issue #4457)
    declares_withheld_anticoagulation, is_intracranial_hemorrhage, complication_note_entry,
    ComplicationActionRules, TreatmentAction, RecurrenceRisk,  # YAML のモデル
    CountedCriteria, DoseReduction,  # dose_reductions の規則: 数える条件 (「N 個以上」) と適用するプロトコル (Issue #4251)
    reduced_home_dose,               # (med, weight_kg, active_drugs, *, protocol, patient, admission_datetime, home_creatinine, results, at) -> 継続する持参薬に規則が与える用量、無ければ None (Issue #4303)
)
from clinosim.modules.clinical_course.discharge_criteria import (  # Issue #4142、RNG を使わない
    DISCHARGE_CRITERIA,              # tuple[DischargeCriterion, ...] — 名前付きの退院基準 (評価順)
    DischargeCriterion,              # (name, blocks_release(inputs) -> bool, keeps_at_ceiling(inputs, los_ceiling) -> bool)
    DischargeInputs,                 # 基準が読む入院日の値。日次ループが 1 日 1 回作る
)
from clinosim.modules.clinical_course.complication_handlers import (  # Issue #4183
    COMPLICATION_ACTION_HANDLERS,    # tuple[ComplicationActionHandler, ...] — 合併症アクションの種類 (実行順)
    run_complication_handlers,       # (event, ctx) -> None — 当てはまる handler を順に実行する (Issue #4185 から 1 回の呼び出しで全種類を実行する)
    complication_discharge_effects,  # (orders, patient, country, *, discharge_datetime, weight_kg, active_drugs) -> ComplicationDischargeEffects — handler の退院時の帰結を順に合わせたもの (Issue #4201)
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionHandler,       # (kind, order, applies(entry) -> bool, run(event, ctx) -> None, discharge_effects=None。Issue #4201)
    ComplicationDischargeContribution,  # handler の discharge_effects の Protocol (引数は complication_discharge_effects と同じ)
    ComplicationActionEvent,         # (entry, onset, day) — 発生した合併症 1 件。entry は protocol の dict
    ComplicationActionContext,       # simulator が実装する Protocol: orders, intubated, airway_escalation_allowed(), start_oxygen_support(kind, at), secure_airway(at), trigger_icu(day)。Issue #4182 から encounter_id, patient_id, country, attending_id, running(drug), running_medication_names(), gate_medication_orders(orders, at, accepted), chart(orders) も。Issue #4184 から still_running(drug), dvt_prophylaxis_planned, protocol_drugs, log_safety_skip(entry) も。Issue #4185 から patient, admission_datetime, lab_results, active_complications, principal_icd_code, encounter_weight_kg(), creatinine_clearance(at), gate_medication_orders_against(orders, at, active) も。Issue #4179 から decide_doses_at_placement(orders) も。Issue #4457 から bleed_hold, record_bleed_hold(stop_action, at) も
    OXYGEN_SUPPORT_NIV,              # 非侵襲的陽圧換気を表す start_oxygen_support の kind
    TREATMENT_ORDER,                 # 20 — 治療 / 中止の handler の order (Issue #4182、Issue #4185 から handler)
)
from clinosim.modules.clinical_course.complication_handlers.stop_orders import (  # Issue #4184、乱数を引かない
    complication_stop_orders,        # (ctx, day, complication, action, onset) -> list[Order] — 中止 action の DISCONTINUE マーカー (返すだけで入院には加えない)
    log_anticoagulation_withhold,    # (ctx, regimen_action, onset, reason_key, complication, blocker, stopped_on_day) -> None — 見送った抗凝固薬を safety-skip ログに記録する
    localize_complication_name,      # (complication, lang) -> str — 指示の意図文や記録に書く合併症の表示名
)
from clinosim.modules.clinical_course.sustained_complication import (  # simulator/ から移動 (Issue #4188)、乱数を使わない
    SustainedHold,                   # 合併症が保つ 1 つの状態変数の量 (spec, reference, held, days)
    sustained_specs,                 # (complication) -> {変数: SustainedEffectSpec}。`sustained_state` の検証済みモデル
    start_holds,                     # (complication, state) -> 発症時の {変数: SustainedHold}。clinical_course.sustained.started を数える
    inflammation_push_hold,          # (level) -> 合併症が加える炎症の SustainedHold (Issue #3838)
    advance_holds,                   # (state, holds) -> None — 1 日分: 各 hold を目標へ動かし、解除済みを除く。clinical_course.sustained.advanced を数える
)
from clinosim.modules.clinical_course.terminal_course import (  # simulator/ から移動 (Issue #4188)
    terminal_state,                  # (state) -> 死亡時の状態 (どの軸も終末期の境界より良くならない)
    apply_terminal_course,           # (vitals, state_history, patient, *, disease_id, death_time, rng, stay_oxygen=None) -> None — 最期の数時間。測定ノイズは入院の `rng` から引く
    drop_results_after_death,        # (orders, lab_results, death_time) -> None — 死亡後の検査オーダー・結果を置かない (Issue #3280)
    drop_orders_after_death,         # (orders, death_time) -> None — 死亡後にどのオーダーも置かない (Issue #4039)
    drop_cultures_after_death,       # (orders, microbiology, death_time) -> None — 死亡後に報告される培養を置かず、そのオーダーを取り消す (Issue #4420)
)
from clinosim.modules.clinical_course.complication_monitoring import (  # Issue #4175、乱数なし
    record_complication_resolutions, # (occurred, entries, held, day) -> None — hold が残っていない宣言済みの経過に resolution_day / duration_days を記録する。clinical_course.complication.resolved を数える
    complications_monitored_on,      # (entries, occurred, day) -> list[dict] — その朝に monitoring_labs を採血する項目。clinical_course.complication.monitored を数える
)
```

`terminal_course` は入院の後に動く enricher にも、報告される結果の死亡の規則を提供する (Issue #4448): `record_death_time(record) -> datetime | None` (死亡した記録の `patient.death_datetime`) と `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter) -> None` (死亡より後の報告を除き、そのオーダーを取り消す。乱数は引かない)。`hai` enricher は培養に、`imaging` enricher はレポートにこれを適用する。

### 退院基準の追加

入院患者の早期退院を妨げる理由、または入院期間の上限で引き留める理由は、`discharge_criteria.py` の `DISCHARGE_CRITERIA` の項目である。日次ループは、退院を妨げる項目が一つもなく状態に基づく判定 (`_check_discharge_ready`) を満たすときだけ早期退院させ、上限では判定自身の状態チェック (`extend_stay_for_symptoms`) またはいずれかの項目が引き留めるとき 1 日延長する。理由を加えるには、その理由を担当するモジュールに 2 つの関数 (`<reason>_blocks_release(...)` と `<reason>_keeps_at_ceiling(..., los_ceiling, ...)`。狭い明示的な引数を取り、副作用がなく、乱数を引かない) を書き、引数を `DischargeInputs` から読む `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` の項目を 1 つ加える。ループがまだ渡していない値が必要なら、`DischargeInputs` にフィールドを加え、ループがそれを作る箇所 (`simulator/daily_loop.py`) で値を入れる (値の隣に `discharge.held.<name>` の fired counter を置く)。担当モジュールは simulator を import しない。項目はリストの順に評価し、引き留める最初の項目で評価を止める。引き留めの判定で fired counter を数える基準 (所見の上限) は、そのカウンタが変わらないよう最後に置く。新しい理由は `tests/unit/simulator/test_discharge_decision_characterization.py` の行と、その関数の単体テストで固定する。

### 合併症アクションの種類の追加

新しいアクションの種類を要さない合併症 (ブロックと 2 つの表の行) は recipe [`docs/recipes/complication.ja.md`](../../../docs/recipes/complication.ja.md) です。

入院日に発生した合併症ごとに、日次ループ (`simulator/daily_loop.py::_apply_complications`) は状態変化、持続 hold、合併症の記録、意識レベルの低下を適用し、その後 `run_complication_handlers` を呼ぶ。`COMPLICATION_ACTION_HANDLERS` のうち `applies(entry)` が真の項目が `order` の順に実行される (抗菌薬 10、治療または中止 20、非侵襲的陽圧換気 30、気道確保 40、ICU 転棟 50、AKI 時の薬剤キャンセル 60。Issue #4185 から全種類が登録項目である)。種類を加えるには、`complication_handlers/` にその `applies` と `run` と `ComplicationActionHandler(kind, order, applies, run)` を書いたファイルを 1 つ置き、実行すべき `order` の位置でリストに加える。handler が入院を読み書きするのは `ComplicationActionContext` を通じてだけである。context にない機能が要るなら、Protocol にメソッドを加え、simulator の context (`daily_loop.py::_StayComplicationActions`) に実装する。handler は simulator を import しない。乱数が要るときは context のメソッド経由で入院の RNG から引く (`chart` が投与のスタッフの抽選を行う)。新しい種類は fake context の単体テスト (`tests/unit/modules/clinical_course/test_complication_handlers_4183.py`) と、その counter を発火させる corpus シナリオで固定する。

種類のアクションが退院処方に引き継がれる (薬を継続する、クラスを除外する、保留した在宅の薬に判断が要る) ときは、その handler に入院のオーダから `ComplicationDischargeEffects` (`clinosim/types/complication_discharge.py`) を返す `discharge_effects` 関数 (`ComplicationDischargeContribution`) を持たせる。退院時に `simulator/inpatient.py::_finalize_discharge` が `complication_discharge_effects` を呼び、寄与を `order` の順に合わせた値をそのまま `build_discharge_rx(complication_effects=)` に渡す (Issue #4201)。simulator は編集しない。現在寄与するのは治療・中止の handler (20) だけである。

## 決定論

- `ENRICHER_SEED_OFFSETS` にサブ seed 未登録。全 entry は caller が
  渡す `rng` に対して pure。encounter simulator (`inpatient.py`) が
  入院の RNG を渡す。
- Archetype 選出は `rng.choice(names, p=weights)` を
  `normalize_probabilities(fallback="raise")` 経由で使う — 総和 0 の
  weight は silent bias にならず raise する。
- 日次 directive 補間は `rng` が `None` のとき
  `(archetype, day, age, profile)` に対して決定論的。caller が `rng` を
  渡すと (daily loop は常に渡す)、trajectory 変数ごとに比例 noise と
  ~10% の "bump day" 摂動を引く。`TRAJECTORY_STATE_VARS` の反復順序は
  RNG 再現性に load-bearing。
- `evaluate_complications` は適格 (未 active・onset window 内・parent
  成立) な合併症ごとに `rng.random()` を 1 回引く。

## 依存

- `clinosim.modules._shared` — `normalize_probabilities`
  (`fallback="raise"`)、`get_attr_or_key` (`terminal_course.py`)。
- `clinosim.modules.observation.hemolysis_redraw` — `is_hemolyzed` (`stay_risk_conditions.py`)。
- `clinosim.modules.order.medication_course` — `medication_courses_in_time_order` (`complication_actions.py` の関数内遅延 import)。
- `clinosim.modules.prophylaxis` — `is_prophylaxis_ended_by_anticoagulation` (`complication_handlers/stop_orders.py` の関数内遅延 import)。
- `clinosim.modules.clinical_course._archetype_modifiers` —
  archetype / 重症度別 multiplier 定数 (Issue #637 refactor)。
- `clinosim.modules.clinical_course._clinical_course_thresholds` —
  `_archetype_modifiers.py` に含まれない残余 threshold
  (Issue #637 refactor)。
- `clinosim.modules.clinical_course.complication_risk_conditions` —
  合併症 risk factor 語彙 + `ComplicationContext` (Issue #2093)。
- `clinosim.modules.physiology.engine` — `canonical_state_vars`。
- `clinosim.types.clinical` — `StateChangeDirective`。
- `clinosim.types.patient` — `PatientPhysiologicalProfile`。
- `clinosim.datafiles` — `load_data_yaml` (合併症の 2 つの YAML)。
- `clinosim.locale.loader` / `clinosim.locale.table` — `load_narrative_complications`, `LocalizedTable` (`complication_labels.py`、lazy import。表は `locale/shared/narrative_complications.yaml`)。
- `clinosim.modules.disease.protocol` — `load_all_disease_protocols`
  (`complication_dx._table()` での lazy import。`protocol_codes` の項目が
  トークンを宣言するプロトコルを指すことの検査)。
- `numpy` — `np.random.Generator`; `yaml`。
- `clinosim.modules.disease.reference_ids` — `disease_yaml_path`（`complication_entry.validate_complication_entries` 内の遅延 import。拒否したブロックのファイル名を示すため）。
- `clinosim.modules.clinical_course.complication_actions` (Issue #4145) — `clinosim.codes.drugs` (`drug_classes`, `drug_key`, `all_drug_ids`)、`clinosim.codes.valuesets` (`has_condition`、lazy)、`clinosim.fired_counters` (`count`)、`clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`)、`clinosim.modules.order.stop_marker` (`STOP_REASON_COMPLICATION_HOLD`、`STOP_REASON_COMPLICATION_STOP`、`is_complication_hold`, `is_stop_marker`, `stopped_drug`)、`clinosim.modules.drug_safety` (`active_medications`、Issue #4191)、`clinosim.modules.order.absolute_dose` (`is_continuous_infusion`、lazy)、`clinosim.modules.disease.protocol` (`load_disease_protocol`、lazy)、`clinosim.locale.i18n` (`t`、lazy)、`clinosim.types.encounter` (`Order`)、`clinosim.types.drug_safety` (`SafetySkipEntry`, `SafetyVerdict`、lazy)。
- `clinosim.modules.clinical_course.discharge_criteria` (Issue #4142) — `clinosim.modules.critical_care.discharge_holds` (`ventilation_blocks_release`, `ventilation_keeps_at_ceiling`, `vasoactive_support_blocks_release`, `vasoactive_support_keeps_at_ceiling`)、`clinosim.modules.observation.ventricular_rate` (`ventricular_rate_blocks_release`, `ventricular_rate_keeps_at_ceiling`)、`clinosim.modules.renal.aki_response` (`AkiCourse`, `findings_unresolved_blocks_release`, `findings_unresolved_keeps_at_ceiling`)、`clinosim.types.encounter` (`OrderResult`, `VitalSignRecord`)。
- `clinosim.modules.clinical_course.complication_handlers.antibiotic` (Issue #4182) — `clinosim.modules.clinical_course.complication_actions` (`antibiotic_actions_of`、`load_complication_action_rules`、`first_line_antibiotics`、`regimen_protocol_id`)、`clinosim.modules.clinical_course.complication_labels` (`complication_label`、遅延 import)、`clinosim.modules.order.engine` (`protocol_medication_orders`、遅延 import)、`clinosim.modules.order.stop_marker` (`is_stop_marker`)、`clinosim.modules.disease.protocol` (`load_disease_protocol`、遅延 import)、`clinosim.modules._shared` (`sanitize_id_token`)、`clinosim.codes.drugs` (`protocol_drug_name`)、`clinosim.locale.i18n` (`t`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`)。
- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `clinosim.modules.prophylaxis.engine` (`dvt_regimen`、遅延 import)、`clinosim.modules.order.stop_marker` (`is_stop_marker`、`stop_marker_order`)、`clinosim.modules.order.medication_course` (`running_order`、Issue #4180)、`clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`、`complication_note_entry`、`treatment_candidates`)、`clinosim.modules.clinical_course.complication_labels` (`complication_label`、遅延 import)、`clinosim.modules._shared` (`COMPLICATION_ANTICOAGULATION_WITHHELD_RULE`)、`clinosim.codes.drugs` (`drug_classes`、`get_drug`、`protocol_drug_name`、`is_same_drug`)、`clinosim.countries` (`country_code`)、`clinosim.locale.free_text` (`localize_drug_name`)、`clinosim.locale.i18n` (`t`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderType`)、`clinosim.types.drug_safety` (`SafetySkipEntry`、context)。
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4185) — `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`、`complication_note_entry`、`declares_withheld_anticoagulation`、`dose_reduction_rule`、`has_recurrence_risk`、`is_intracranial_hemorrhage`、`is_therapeutic_anticoagulant_order`、`oral_switch_start`、`reduced_dose`、`renal_decision`、`step_down_candidates`、`stop_actions_of`、`stop_parenteral_course_at`、`treatment_actions_of`、`treatment_candidates`、`treatment_severity`)、`clinosim.modules.clinical_course.complication_handlers.stop_orders` (`complication_stop_orders`、`localize_complication_name`、`log_anticoagulation_withhold`)、`clinosim.modules.order.engine` (`protocol_medication_orders`、遅延 import)、`clinosim.modules.order.stop_marker` (`is_stop_marker`、`stopped_drug`)、`clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`、`sanitize_id_token`)、`clinosim.codes.drugs` (`drug_classes`、`protocol_drug_name`)、`clinosim.locale.free_text` (`localize_drug_name`)、`clinosim.locale.i18n` (`t`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`)、`clinosim.types.patient` (`PatientProfile`、context)。
- `clinosim.modules.clinical_course.complication_handlers` (Issue #4183) — `clinosim.modules.critical_care.oxygen_course` (`load_oxygen_course_rules`、NIV 開始のアクション)、`clinosim.modules.clinical_course.complication_actions` (`airway_actions_of`)、`clinosim.codes.drugs` (`has_drug`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`)。

- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `clinosim.modules.prophylaxis.engine` (`dvt_regimen`、遅延 import)、`clinosim.modules.order.stop_marker` (`is_stop_marker`、`make_stop_marker`、`make_stop_order_id`)、`clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`、`complication_note_entry`、`treatment_candidates`)、`clinosim.modules.clinical_course.complication_labels` (`complication_label`、遅延 import)、`clinosim.modules._shared` (`COMPLICATION_ANTICOAGULATION_WITHHELD_RULE`)、`clinosim.codes.drugs` (`drug_classes`、`get_drug`、`protocol_drug_name`、`is_same_drug`)、`clinosim.countries` (`country_code`)、`clinosim.locale.free_text` (`localize_drug_name`)、`clinosim.locale.i18n` (`t`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`)、`clinosim.types.drug_safety` (`SafetySkipEntry`、context)。
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4185) — `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`、`complication_discharge_specs`、`complication_note_entry`、`complication_stopped_antibiotic_classes`、`held_home_anticoagulants` (退院時の帰結、Issue #4201)、`declares_withheld_anticoagulation`、`dose_reduction_rule`、`has_recurrence_risk`、`is_intracranial_hemorrhage`、`is_therapeutic_anticoagulant_order`、`oral_switch_start`、`reduced_dose`、`renal_decision`、`step_down_candidates`、`stop_actions_of`、`stop_parenteral_course_at`、`treatment_actions_of`、`treatment_candidates`、`treatment_severity`)、`clinosim.modules.clinical_course.complication_handlers.stop_orders` (`complication_stop_orders`、`localize_complication_name`、`log_anticoagulation_withhold`)、`clinosim.modules.order.engine` (`protocol_medication_orders`、遅延 import)、`clinosim.modules.order.stop_marker` (`is_stop_marker`、`stopped_drug`)、`clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`、`sanitize_id_token`)、`clinosim.codes.drugs` (`drug_classes`、`protocol_drug_name`)、`clinosim.locale.free_text` (`localize_drug_name`)、`clinosim.locale.i18n` (`t`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`)、`clinosim.types.patient` (`PatientProfile`、context)、`clinosim.types.complication_discharge` (`ComplicationDischargeEffects`、Issue #4201)。
- `clinosim.modules.clinical_course.complication_handlers` (Issue #4183) — `clinosim.modules.critical_care.oxygen_course` (`load_oxygen_course_rules`、NIV 開始のアクション)、`clinosim.modules.clinical_course.complication_actions` (`airway_actions_of`)、`clinosim.codes.drugs` (`has_drug`)、`clinosim.fired_counters` (`count`)、`clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`)、`clinosim.types.complication_discharge` (`ComplicationDischargeEffects`、Issue #4201)。
- `clinosim.modules.clinical_course.sustained_complication` と `clinosim.modules.clinical_course.terminal_course` (Issue #4188) — `clinosim.modules.clinical_course.complication_entry` (`SustainedEffectSpec`)、`clinosim.modules.clinical_course.engine` (`load_treatment_response_rules`、遅延 import)、`clinosim.modules.physiology.engine` (`apply_state_delta`, `derive_observed_vitals`)、`clinosim.modules.critical_care.oxygen_course` (`OxygenCourse`, `load_oxygen_course_rules`, `round_oxygen_flow`)、`clinosim.modules.critical_care.oxygen_therapy` (`o2_for`, `o2_target`, `spo2_on_oxygen`)、`clinosim.modules.observation.avpu` (`avpu_from_state`)、`clinosim.modules.observation.pediatric_ranges` (`age_in_completed_months`)、`clinosim.modules.clinical_course._clinical_course_thresholds` (7 つの `TERMINAL_*` 定数)、`clinosim.fired_counters` (`count`)、`clinosim.types.clinical` (`PhysiologicalState`)、`clinosim.types.encounter` (`Order`, `OrderResult`, `OrderStatus`, `OrderType`, `VitalSignRecord`)、`clinosim.types.patient` (`PatientProfile`)。
- `clinosim.modules.clinical_course.complication_monitoring` (Issue #4175) — `clinosim.fired_counters` (`count`)。
- `clinosim.modules.clinical_course.complication_actions` (Issue #4251、`dose_reductions` の数える条件) — `clinosim.modules.renal.aki_response` (`load_aki_response_rules`、クレアチニンの検査名、遅延 import)、`clinosim.modules.observation.pediatric_ranges` (`age_in_completed_months`、遅延 import)、`clinosim.modules.disease.reference_ids` (`known_disease_ids`、遅延 import、規則の `protocols` の確認)。
- `clinosim.modules.clinical_course.complication_actions` (Issue #4303、継続する持参薬の用量) — `clinosim.modules.order.engine` (`parse_dose_string`、遅延 import、規則の用量と在宅での用量の比較)。
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4181) — 追加で `clinosim.modules.drug_safety` (`active_medications`、ゲートが active とみなす持参薬の名前)。
- `clinosim.modules.clinical_course.terminal_course` (Issue #4420、`drop_cultures_after_death`) — `clinosim.modules.observation.microbiology` (`specimen_for_order`)、`clinosim.types.microbiology` (`MicrobiologyResult`)。

## 定数と設定

- reference YAML は `engine.py` の model `_FallbackArchetypes`
  (`_load_fallback_archetypes`) で検証される。不正な
  `fallback_archetypes.yaml` は load 時に例外となる。
- **Fallback archetype 表**
  ([`reference_data/fallback_archetypes.yaml`](reference_data/fallback_archetypes.yaml)、
  `engine._FALLBACK_TRAJECTORIES` / `FALLBACK_PROBABILITIES` に load):
  6 archetype (`smooth_recovery` 0.55、`dip_then_recovery` 0.20、
  `plateau_then_recovery` 0.10、`treatment_resistant` 0.08、
  `gradual_deterioration` 0.05、`sudden_deterioration` 0.02) — disease
  YAML が `course_archetypes` を持たないときの baseline 確率と
  trajectory の単一情報源。重症度 multiplier logic は baseline をここから
  引き、inline 再入力しない — fallback dict 再調整時の drift risk
  排除。
- **Archetype-shape modifier** ([`_archetype_modifiers.py`](_archetype_modifiers.py)、
  Issue #637):
  - `SEVERE_{GRADUAL,SUDDEN}_DETERIORATION_MULT`,
    `SEVERE_SMOOTH_RECOVERY_MULT`,
    `MILD_{SMOOTH_RECOVERY,GRADUAL_DETERIORATION,SUDDEN_DETERIORATION}_MULT`
    — fallback baseline (もしくは YAML 供給 baseline) の上に適用する
    severity tier multiplier。
  - `AGE_SPEED_FACTOR_BANDS`, `AGE_SPEED_FACTORS` — 年齢帯別
    回復速度係数。
  - `AGED_DETERIORATION_AMPLIFIER_BASE` — 高齢者の deterioration
    amplifier baseline。
  - `IMMUNE_REACTIVITY_SCALE` — inflammation amplitude の除数。
  - `TRAJECTORY_NOISE_PROP_SCALE`, `TRAJECTORY_NOISE_FLOOR` — 日次 noise。
- **残余 threshold** ([`_clinical_course_thresholds.py`](_clinical_course_thresholds.py)、
  Issue #637): `ARCHETYPE_PROBABILITY_DEFAULT` /
  `ARCHETYPE_WEIGHT_FLOOR` (archetype 確率欠落時の default と floor)、
  bump-day noise、合併症 default、診断有効度係数、自然回復 / 貧血 /
  症状軸の回復率。終末期経過の 7 つの `TERMINAL_*` 定数 (終末期状態の境界と最後の観察、
  Issue #2985。`simulator/_daily_loop_thresholds.py` から値を変えずに移した、Issue #4188)。
- **合併症 risk factor 語彙**
  ([`complication_risk_conditions.py`](complication_risk_conditions.py)、
  Issue #2093): `PATIENT_CONDITIONS` (`codes/data/valuesets.yaml` の internal value set、severity modifier と共通)、`STATE_ALIASES`、
  `SEVERITY_ALIASES`、`CONTEXT_RESOLVED` (`ComplicationContext` から
  解決)、`CONTEXT_CONDITIONS` (宣言済みだが False 評価)、`DRUG_CLASSES` (文脈の薬分類 → カタログの drug id / 分類、`is_in_drug_class` で判定、Issue #2372)。名前は名前付き述語レジストリ
  ([`predicates.py`](predicates.py)、Issue #4488) のエントリで、
  `build_risk_factor_registry` が解決順に登録し、engine が `RISK_FACTOR_PREDICATES`
  として保持する。`CONTEXT_CONDITIONS` はその `planned` エントリで、
  `planned_risk_factor_report` が数える。
- **severity modifier と archetype modifier の語彙**
  ([`modifier_conditions.py`](modifier_conditions.py)、Issue #4489):
  `severity.modifiers` と `archetype_modifiers` の条件名はレジストリ
  `SEVERITY_MODIFIER_PREDICATES` (患者レベルの名前、患者 value set、
  `archetype_history_conditions.yaml` の履歴の名前と過去の入院数の比較式 (Issue #4676)、
  `planned` としての `RESERVED_INTRINSIC_CONDITIONS`) と
  `ARCHETYPE_MODIFIER_PREDICATES` (`age`・`immune_reactivity`・
  `treatment_sensitivity` の比較式、過去の入院数 `prior_dka_episodes`、患者レベルの名前、
  `anticoagulant_use`、`archetype_history_conditions.yaml` の履歴の名前。`planned` の名前は無い) のエントリ。
  `clinosim.modules.disease.severity` は modifier をこのモジュールで評価し、
  risk factor のレジストリは `PERSON_CONDITIONS` を再利用し、同じ履歴の名前を
  登録する (Issue #4676) ので、一つの名前は三つの語彙で同じ意味を持つ。履歴が変える抽選は
  測定した割合で中心化する (`severity_modifier_expectation.yaml`、
  `risk_factor_expectation.yaml`、`archetype_modifier_prevalence.yaml`)。
  シミュレーション期間より前の履歴は、入院時に
  [`prior_history.py`](prior_history.py) (`seed_prior_history`、
  `prior_history_prevalence.yaml`、Issue #4677) が書く。発症の重症度はそれより前、
  人口の段階で抽選するため、書き込み対象の名前を使う重症度の修飾はシミュレーション期間内の
  入院しか読めない。重症度の修飾にその名前は使わない (テストで検査する。Issue #4715)。
  `prior_history_prevalence.yaml` の 1 項目は過去の入院を 1 件、または `count` 件
  (ケトアシドーシスの 3 回以上の既往) 書き、`countries` に挙げた国に適用する
  (挙げていなければすべての国)。`archetype_modifier_prevalence.yaml` の値は全国共通の
  割合か国ごとの割合で、挙げていない国の割合は 0 である。
- **他モジュールが評価する条件名**
  ([`predicates.py`](predicates.py)、Issue #4490): `NAMED_CONDITIONS` は
  デバイスの留置条件 (`devices.yaml`、`device` が評価) と ROS の
  `contradicted_by` 規則 (`hpi_pertinent_negatives.yaml`、`document` が評価)
  を、所有者・種類・ファイルとキーとともに列挙する。両者の読み込み時の検査は
  `named_conditions` で名前を読む。すべての条件語彙の規則は
  `docs/design-guides/condition-vocabulary-spec.ja.md`。
- **Load 時 validator** (`validate_course_archetypes`、
  `validate_archetype_modifiers`、`validate_complication_risk_factors`、
  `clinosim/modules/disease/protocol.py` から呼ばれる) は disease YAML
  が未知の trajectory state 変数を使う / 未知 archetype 名を参照する /
  modifier の `condition` 文字列が壊れている / 未知の合併症 risk factor
  を使うケースを fail-loud に検出 — silent-no-op 防御。
- **合併症ブロックの形** (`complication_entry.validate_complication_entries`、
  `clinosim/modules/disease/protocol.py` から risk factor の検査より前に呼ばれる、
  Issue #4138): disease YAML の `complications:` の各ブロックを
  `ComplicationEntry` で検査する (未知のキー・型の誤り・`null` 値はファイル・
  ブロック・キーのパスを示して失敗)。プロトコルはブロックを書かれたまま保つので、
  無いキーは引き続き engine の既定値を意味する。

## ディレクトリ構造

```
clinosim/modules/clinical_course/
  __init__.py                        空
  engine.py                          sample_archetype / get_daily_directive / evaluate_complications / 診断 feedback
  _archetype_modifiers.py            重症度 + 年齢 multiplier 定数 (Issue #637)
  _clinical_course_thresholds.py     残余 threshold 定数 (Issue #637)
  complication_risk_conditions.py   合併症 risk factor 語彙 + ComplicationContext (Issue #2093)
  predicates.py                      条件語彙の名前付き述語レジストリ + 比較式パーサ (Issue #4488)、device / document が評価する名前 (Issue #4490)
  stay_risk_conditions.py            その入院自身の記録で判定する合併症リスク因子名 (これまでの検査結果・有効な薬剤) と期待乗数 (Issue #4555)
  modifier_conditions.py             レジストリ上の severity modifier / archetype modifier 語彙 (Issue #4489)
  decision_points.py                 判定点の一覧 (Issue #5361)
  risk_factors.py                    判定点が組み立てて適用する共通の risk_factors リスト (Issue #5361)
  person_attributes.py               個人の属性の宣言のローダー: 条件名、by 表に使える水準、水準の慢性疾患コード (Issue #5362)
  complications.py       合併症イベントスキーマヘルパー (simulator/ から移動, Issue #3991)
  complication_labels.py             complication_label: 合併症トークンの表示ラベル (Issue #3992)
  complication_entry.py              ComplicationEntry: disease プロトコルの合併症ブロック 1 件のモデル (Issue #4138)
  delirium.py            せん妄リスク (delirium_susceptibility) が高い患者の意識レベル低下
                         (AVPU) が数日続いた場合にせん妄を導出: 合併症エントリ (発症・
                         持続・回復) と副診断 ICD-10-CM / ICD-10 F05。乱数なし (Issue #3519)
  complication_dx.py     診断名を持つ入院中の合併症を、その合併症自身の発症時刻を持つ
                         `working_diagnoses` エントリにする (入院が既に持つコードは省く。省いた合併症は
                         それを担うコードと共に `clinical_diagnosis.carried_complications` に残す、
                         Issue #3905)。FHIR では
                         副診断の encounter-diagnosis Condition になる。表は
                         `reference_data/complication_diagnosis_codes.yaml`。乱数なし (Issue #3673)。
                         プロトコルが起こしうる合併症トークンは全て、コード化か `non_diagnosis`
                         (病名を持たない事象) に分類する (ガードテスト。`pending` は空で、
                         新しい病名トークンをコード化するまでの置き場)。`distinct_code_categories`
                         (E10, E11, E87, F10, K86, T79, T81) は初回発症規則を完全コードで判定する (Issue #3872)。
                         `protocol_codes` は特定プロトコルでのトークンに別のコードを与える
                         (敗血症性心筋症、熱傷創感染、外傷性横紋筋融解症)。糖尿病入院の低血糖は
                         病型に応じた E10.649 / E11.649 とする (Issue #3907)
  complication_actions.py  合併症に疾患 YAML が宣言する抗菌薬 `actions`: 表記を 1 つの正規
                         キーに統一し、合併症ごとに指定したプロトコルの第一選択抗菌薬を
                         発症時に薬剤安全性ゲート経由で発注。乱数なし (Issue #3543)。気道の action
                         (`intubation` / `mechanical_ventilation`) は発症時に状態駆動の経路で
                         気道を確保 (人工呼吸器・ICU・絶食・手技) (Issue #3639)。呼吸不全・ARDS の
                         病名は complication_dx.py が日付付きの診断にする (Issue #3673)。
                         抗凝固の action (Issue #3864): `start_anticoagulation` は DVT
                         プロトコルの第一選択のうち、クレアチニンクリアランス (エントリの
                         `renal_adjustment`) と薬剤安全性ゲートが許す最初の薬を発注し、
                         予定していた VTE 予防をその時刻で置き換える。ブロックに経口薬が
                         続く場合はヘパリンを導入期間だけ投与して経口薬へ移り、退院処方が
                         これを継続する。`hold_anticoagulation` は実行中の抗凝固薬と予定の
                         予防薬ごとに中止マーカーを書く (中止後の投与は退院後に
                         `order/supersede.py` が除く)。`IV_PPI` は消化管出血プロトコルの
                         静注 PPI を 3 日間、続けて経口 PPI を発症後 2 週間まで発注する (残りは退院処方が
                         継続, Issue #3896)。スタッフの乱数は
                         入院の RNG から引く。C. difficile 腸炎 (Issue #3864):
                         `start_oral_vancomycin` (国・重症度・再発リスクで選び参照データに記述, Issue #3896: 日本は 65 歳以上、
                         免疫抑制の慢性疾患または全身性免疫抑制薬の使用 (Issue #3908) ならフィダキソマイシン 200 mg 1 日 2 回 10 日間、それ以外は
                         非重症ならばメトロニダゾール 500 mg 1 日 3 回 10 日間、重症
                         (白血球 15,000/uL 以上またはクレアチニン 1.5 mg/dL 超) ならバンコマイシン
                         経口 125 mg 1 日 4 回 10 日間。米国はバンコマイシン経口) と
                         `stop_offending_antibiotic` (ニトロイミダゾール以外の実行中の抗菌薬に
                         中止マーカー。退院処方には他の全身抗菌薬を載せず、投与の残りを継続)。simulator/ から移動 (Issue #4145)
                         `hold_antithrombotics` (Issue #4295、頭蓋内出血): 投与中の抗凝固薬と抗血小板薬すべてに中止マーカー (始めた経路を問わない)。予定の予防投与も保留する (Issue #4384)
  discharge_criteria.py  入院の名前付き退院基準 (DISCHARGE_CRITERIA、DischargeCriterion、
                         DischargeInputs)。各関数は担当モジュール (critical_care、observation、
                         renal) にある。RNG を使わない (Issue #4142)
  complication_handlers/ 合併症アクションの handler registry (Issue #4183): __init__.py
                         (COMPLICATION_ACTION_HANDLERS、run_complication_handlers)、context.py
                         (ComplicationActionHandler、ComplicationActionEvent、
                         ComplicationActionContext Protocol) と種類ごとの
                         ファイル: antibiotic.py (10、Issue #4182)、niv.py (30)、
                         airway.py (40)、icu_transfer.py (50)、aki_drug_cancellation.py (60)。
                         抗菌薬は投与を記録する (スタッフの抽選は入院の RNG)。
                         stop_orders.py: 治療 / 中止の段階 (20) の中止マーカーと抗凝固の見送り。
                         乱数を引かない (Issue #4184)。
                         treatment.py: handler 20。中止 action、治療の指示、見送りを行い、
                         入院の RNG で投与を記録する (Issue #4185)
  sustained_complication.py          合併症の `sustained_state` と炎症の上乗せを原因が続く間保つ。乱数なし (Issue #3827, #3838, #4188)
  terminal_course.py                 院内死亡直前の数時間と、死亡後のオーダー・結果を置かないこと (Issue #2985, #3280, #4039, #4188)
  complication_monitoring.py         合併症の monitoring_labs を採血する期間 (活動中) と、記録する消退。乱数なし (Issue #4175)
  reference_data/
    fallback_archetypes.yaml         built-in 6 archetype (trajectory + 確率)
    condition_thresholds.yaml        疾患ファイルの条件名の背後にあるカットオフと薬効分類 (modifier_conditions.py)
    person_attributes/<id>.yaml      個人の属性ごとの宣言 (smoking_status, alcohol_use, bmi, occupation, marital_status)。docs/design-guides/person-attributes-spec.ja.md
    stay_risk_factors.yaml           入院の記録から判定する合併症リスク因子の検査・薬剤条件 (stay_risk_conditions.py)
    treatment_response.yaml          悪化型経過が反転する時点: 反応遅延日数と炎症の最小低下量
                                     (Issue #3838)
    course_time_scale.yaml           疾患・重症度別の経過速度 (臨床的安定までの日数に較正, Issue #3931)
    delirium_derivation.yaml         導出せん妄のリスク閾値・エピソード規則・コード (delirium.py)
    complication_diagnosis_codes.yaml  合併症トークン -> 入院の診断コード (complication_dx.py)
    complication_actions.yaml        合併症が宣言する `actions` の動作: 正規キー、レジメン、中止と保留の規則 (complication_actions.py)
  SPEC.md                            拡張設計参考 (runtime data ではない)
```

**`enricher.py` / `audit.py` は存在しない** — 疾患別 archetype データは
disease YAML (`clinosim/modules/disease/reference_data/`) に在る。

## Enricher 配線

該当なし — 本モジュールは encounter simulator が imperative に呼び出す
形態で、`register_builtin_enrichers` に登録されない。
`ENRICHER_SEED_OFFSETS` にも seed 未登録。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | 入院時に `sample_archetype` を呼び、結果を `encounter.clinical_course_archetype` に書き込む。 |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 入院日ごとに `get_daily_directive` → `compute_diagnosis_effectiveness` / `apply_diagnosis_modifier` → `natural_recovery_directive` を呼び、合算 directive を `physiology.update` に渡す。`ComplicationContext` 付きで `evaluate_complications` を呼ぶ。 |
| 退院判定 | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_run_daily_loop`) | 入院日ごとに `DischargeInputs` を 1 回作り、`DISCHARGE_CRITERIA` に対して `any(blocks_release)` / `any(keeps_at_ceiling)` を評価する (Issue #4142)。 |
| 合併症アクション | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_apply_complications`) | 発生した合併症ごとに、その `ComplicationActionContext` である `_StayComplicationActions` の上で `run_complication_handlers` を実行する (Issue #4183)。 |
| 持続 hold と終末期経過 | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_advance_state`, `_apply_complications`, `_record_terminal_course`, `_drop_orders_after_death`) | 入院の持続 hold を開始・前進させ、その日に死亡が決まったら終末期経過を適用し、死亡後のオーダーと結果を除く (Issue #4188)。 |
| 合併症のモニタリング | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_place_complication_monitoring_orders`) | 1 日目以降の毎朝、hold が残っていない宣言済みの経過の消退を記録し、`complications_monitored_on` が返す合併症の `monitoring_labs` を指示する (Issue #4175)。 |
| Disease-protocol integration | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | 全 disease YAML に対し load 時に `validate_archetype_modifiers`、`validate_course_archetypes`、`validate_complication_risk_factors` を実行。 |
| Complication block shape | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | 全 disease YAML に対し load 時に `validate_complication_entries` を実行 (Issue #4138)。 |

## テスト

```bash
pytest tests/unit -k "clinical_course or diagnosis_feedback" -q
```

個別ファイル:

- [`tests/unit/modules/clinical_course/test_clinical_course.py`](../../../tests/unit/modules/clinical_course/test_clinical_course.py)
  — `sample_archetype` 分布 + `get_daily_directive` 決定論。
- [`tests/unit/modules/clinical_course/test_diagnosis_feedback.py`](../../../tests/unit/modules/clinical_course/test_diagnosis_feedback.py)
  — `compute_diagnosis_effectiveness` + `apply_diagnosis_modifier`
  補正。
- [`tests/unit/modules/clinical_course/`](../../../tests/unit/modules/clinical_course/)
  — module-scoped unit test (`archetype_modifiers`)。
- [`tests/unit/modules/clinical_course/test_complication_risk_factors.py`](../../../tests/unit/modules/clinical_course/test_complication_risk_factors.py)、
  [`tests/unit/modules/clinical_course/test_context_risk_factors.py`](../../../tests/unit/modules/clinical_course/test_context_risk_factors.py)
  — risk factor 語彙 / context 解決 (Issue #2093)。
- [`tests/unit/modules/clinical_course/test_symptom_recovery_effectiveness.py`](../../../tests/unit/modules/clinical_course/test_symptom_recovery_effectiveness.py)
  — `natural_recovery_directive` の症状軸スケーリング (Issue #2097)。
- [`tests/unit/modules/clinical_course/test_complication_entry_model_4138.py`](../../../tests/unit/modules/clinical_course/test_complication_entry_model_4138.py)
  — 合併症ブロックのモデル。読み込んだリストが書かれたとおりに直列化されること (Issue #4138)。
- [`tests/unit/modules/clinical_course/test_complication_handlers_4183.py`](../../../tests/unit/modules/clinical_course/test_complication_handlers_4183.py)
  — 登録された種類と順序、simulator を import する handler がないこと、fake context 上の各 handler (Issue #4183)。
- [`tests/unit/modules/clinical_course/test_complication_antibiotic_handler_4182.py`](../../../tests/unit/modules/clinical_course/test_complication_antibiotic_handler_4182.py)
  — fake context 上の抗菌薬 handler: レジメンの指示、アレルギー時の代替薬、投与中の薬、レジメンなし (Issue #4182)。
- [`tests/unit/modules/clinical_course/test_complication_stop_orders_4184.py`](../../../tests/unit/modules/clinical_course/test_complication_stop_orders_4184.py)
  — fake context 上の中止マーカーと抗凝固の見送り: マーカーの id、名前、時刻、意図文 (`_no_replacement` の意図文)、予定の予防薬、既に中止された薬、ログの項目、カウンタ (Issue #4184)。
- [`tests/unit/modules/clinical_course/test_complication_treatment_handler_4185.py`](../../../tests/unit/modules/clinical_course/test_complication_treatment_handler_4185.py)
  — fake context 上の治療 / 中止の handler: 出血による見送り、投与中の抗凝固薬、クリアランスで避ける項目、導入期と経口への切り替え、NSAID の切り替え、頭蓋内出血による見送り、条件付きの体重の読み取り (Issue #4185)。
- [`tests/unit/modules/clinical_course/test_complication_monitoring_4175.py`](../../../tests/unit/modules/clinical_course/test_complication_monitoring_4175.py)
  — 合併症のモニタリング日 (発症の翌日から、記録された消退まで、または退院まで) と、宣言済みの経過の消退 (Issue #4175)。
- [`tests/unit/modules/clinical_course/test_reports_after_death_4448.py`](../../../tests/unit/modules/clinical_course/test_reports_after_death_4448.py) — 死亡後に院内感染の培養も画像検査のレポートもない: 死亡後に報告される結果は除かれそのオーダーは取り消され、死亡前の報告と生存者の報告は残る (Issue #4448)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
