# `clinosim.modules.order` — 発注 + panel grouping + treatment classifier

## 概要

encounter timeline 上で labs / imaging / medication / supportive
treatment をスケジュールするために simulator が使う「臨床発注構築」
一切を所有する。3 責務を包含:

1. **発注配置** (`engine.py`) — admission + 日次 lab + imaging 発注
   構築、medication order enrichment (自由テキスト dose を構造化
   dose / route / frequency に parse)、結果時刻計算 (STAT / routine
   base + shift + weekend modifier + M/M/1 風 hospital-state 遅延)。
2. **Panel grouping** (`panel_grouping.py`) — lab spec のリストを
   panel (ABG, CBC, BMP, LFT, Lipid, Coag, UA, Checkup) と stand-alone
   に分類する単一 edit point。`observation/reference_data/lab_panels.yaml`
   駆動。全 lab-ordering call site は `classify_lab_specs` を経由
   MUST ([`AGENTS.md`](../../../AGENTS.md) — `derive_lab_values` flag
   helper と同じ AD-59 兄弟 pattern)。
3. **Treatment classifier** (`treatment_classifier.py`) — supportive
   / treatment 文字列を `MEDICATION` / `PROCEDURE` / `THERAPY`
   `Order` に振り分ける単一 keyword 表。以前 inpatient
   `supportive[]` と encounter `treatment[]` が各々自前の inline
   keyword 表を持ち drift していた J5 pattern を解消する。

さらに本モジュール専用の [`audit.py`](audit.py) を所有 — HAI と
antibiotic に続く 3 番目の AD-60 per-module audit plug-in。canonical
constants cross-check、`_bb_service_requests` に対する synthetic-Order
`lift_firing_proof`、および全 LAB Observation の 100 % が existing
ServiceRequest への `basedOn` を持つことを要求する
`basedon_coverage` clinical-axis gate を含む。

## Scope

- **In scope**: `place_admission_orders`, `place_daily_lab_orders`,
  `place_imaging_orders` (画像検査オーダー連鎖の単一の入口)、
  `drop_legacy_duplicate_imaging` (旧 `admission_orders.imaging` の
  表示名 order は、同 modality・同 report group の構造化 day-0 imaging
  order があるとき、または全身 study で同 modality の構造化 order が
  あるときに除く, #3394。旧 order は先に placement するので stay の
  RNG stream は不変)、
  `drop_redundant_scalar_labs` (同じ呼び出しのパネルオーダーまたは先の
  単独オーダーがすでに含む項目の単独検査オーダーは、乱数をすべて引いた
  後に除く。一回の採血に同じ項目の結果が二つ付かない、#3869)、
  `enrich_medication_order` + `parse_dose_string` (「X loading, then Y」
  の用量文字列は維持量 Y として解析する。`place_admission_orders` では
  1 回限りの負荷投与オーダー X と、それを `prior_order_id` で置き換え
  `administration_start` で翌日から投与する維持オーダー Y に分ける、#3002、
  `split_loading_dose`)、
  「X bolus, then Y」(Y が速度を明示するもの。「60U/kg bolus (max 4000U),
  then 12U/kg/h IV (max 1000U/h)」) は、1 回限りの bolus オーダーと、
  bolus から続けて明示された速度で投与する持続オーダーに分ける。
  速度の明示がない「10% bolus then 60min infusion」は 1 件のまま、
  #3865、`split_bolus_then_infusion`。用量に添えた上限は
  `Order.dose_max_quantity` に保持する)、
  `calculate_lab_result_time` (STAT / routine + 夜勤 deferral)、
  `calculate_imaging_result_time` (scheduling + reporting delay)、
  `calculate_result_time_from_state` (`facility.HospitalState` 経由
  の M/M/1 遅延。state が無いときは画像オーダーなら画像モデル、
  それ以外は検体検査モデルにフォールバック、#2202。両検体検査モデルは
  `lab_result_time` で終わり、所要時間を設定の `delay_limits` の上限で抑え、ED で採取した検体は朝まで待たせない、#4082、#4099)、`order_resource_type` (`Order` を hospital-state
  resource key `"lab"` / `"ct"` / `"mri"` / `"xray"` /
  `"ultrasound"` または `None` に写す単一 mapping)、
  `replay_order_to_state` (F4 cache-hit の queue replay、
  `simulator/_dispatch.py` が使用)、`enrich_discontinue_flip`
  (`discontinue_flip.py`、`DISCONTINUE: X` marker の元 order を
  `STOPPED` に flip する POST_ENCOUNTER enricher)、
  `enrich_supersede_orders` (`supersede.py`、新しい薬剤 order に
  置き換えられた旧 order を停止する POST_ENCOUNTER enricher。同一薬剤
  または登録済の class 切替 (β ラクタム同士の切替など) を対象とし、切替の
  投与枠にある旧薬剤の投与を落とし (`_supersede_thresholds.py`)、同時刻に
  出た重複 order を取り消し、単回投与は対象外とする。Issue #2983。同時に出て
  記載された投与期間が前後に続く 2 つの order (静注の投与期間と経口への切り替え)
  は重複でなく連続とし、退院以後に開始する予定で投与の無い order は取り消す。
  Issue #4095。新 order は
  置き換えたその薬剤の最も新しい order を先行 order とし、置き換えられた order は
  切替より後に終わらない。Issue #4041。その前に
  `drop_doses_after_stop` が、各 order をその後の最初の `DISCONTINUE:` 中止
  marker の時刻で終え、それ以降の投与を除く。Issue #4015)、
  `prescription_closures` (`prescription_supersede.py`)、日次 loop 外
  発注の MAR helper (`placed_order_mar.py`)、体重 / 体表面積基準の
  投与量 (`absolute_dose.py`)、
  `classify_lab_specs` + `load_panel_definitions` +
  `PANEL_PRIORITY_ORDER` (`("ABG", "CBC", "BMP", "LFT", "Lipid",
  "Coag", "UA", "Checkup")`)、3 種 `classify_*` treatment
  classifier。
- **Out of scope**: lab 値そのものの導出
  ([`observation.engine.generate_lab_result`](../observation/README.ja.md))、
  lab / imaging 結果が依存する physiology state
  ([`physiology`](../physiology/README.ja.md))、hospital state
  ([`facility.HospitalState`](../facility/README.ja.md))、FHIR
  ServiceRequest emission
  ([`output/fhir_r4/labs/service_request.py`](../output/fhir_r4/labs/service_request.py))、
  抗菌薬 regimen 構築 ([`antibiotic`](../antibiotic/README.ja.md))。

### 化学療法サイクル order emission

`chemo_visit` LifeEvent (詳細は
[`clinosim.modules.population`](../population/README.ja.md)) ごとに、外来
encounter builder が
[`clinosim/locale/shared/chemo_regimens.yaml`](../../locale/shared/chemo_regimens.yaml)
の regimen 定義を消費し、regimen の `cycle_orders` list の各薬剤について
`MedicationRequest` と `MedicationAdministration` を **同一 `order_id`
で 1 対 emit** する。cycle 薬剤ごとに Order + MAR を対で持つ形で、単一の慢性
常用薬とは異なる。
経口毎日 chemo (Capecitabine、Tamoxifen、Anastrozole、Bicalutamide)
は従来通り `chronic_medications.yaml` 経由の常用薬 path を流れる —
これらは日常常用薬であって cycle 薬ではない。MR / MAR は投与日に
`intent="order"` / `status="completed"` を付与する。部分に分けて投与する薬は部分ごとの
項目とし、FOLFOX のフルオロウラシルは急速静注と 22 時間持続静注 (受診中のポンプ接続から
22 時間後までの単回オーダー、開始時刻に記録し、FHIR では 22 時間の `effectivePeriod`)、
BCG は国でコードされた製品の 1 バイアル (Issue #4348)。薬はレジメンの順序と時間で投与し
(`cycle_orders` の項目の `starts`。FOLFOX はオキサリプラチンとロイコボリンを同時に 120 分、
続いてフルオロウラシル急速静注、その後ポンプ)、投与の Procedure は受診内で投与した最後の薬が
終わるまで続く (Issue #4397)。
`administration: oral` の regimen (Temozolomide) は投与 Procedure も投与 record も持たず、
細胞傷害性 regimen の `pretreatment_labs: [CBC]` は投与前に結果が出る血算を order する
(Issue #3568)。目標 AUC (「AUC5」) で書かれたカルボプラチンは、CarboPem が投与前に採る
クレアチニンからの Cockcroft-Gault クリアランスに対する Calvert の式の mg 量でオーダー・投与し、
オーダーは用量テキストに「AUC5」を保つ (Issue #4292)。

## Public API

`__init__.py` は panel-grouping 3 symbol を再 export。それ以外の
entry は submodule から直接 import:

```python
# 再 export
from clinosim.modules.order import (
    PANEL_PRIORITY_ORDER,               # tuple[str, ...]
    classify_lab_specs,                 # (lab_specs, panels) -> (panel_groups, stand_alones)
    load_panel_definitions,             # () -> dict (@lru_cache=1)
)

# Order engine (各 simulator が直接 import)
from clinosim.modules.order.engine import (
    place_admission_orders,             # (protocol, patient_id, encounter_id, admission_datetime, country, rng, ordered_by="", patient_age=None, patient_weight_kg=None, id_infix="", ed_period=None, course_time_scale=1.0) -> list[Order]
    place_daily_lab_orders,             # (protocol, patient_id, encounter_id, day_number, order_time, lab_frequency_multiplier, rng, ordered_by="") -> list[Order]
    place_imaging_orders,               # (disease_protocol, encounter_id, patient_id, admission_dt, day_index, severity, rng, sequence_counter, ed_period=None) -> list[Order]
    drop_legacy_duplicate_imaging,      # (admission_orders, structured_orders) -> list[Order]
    drop_redundant_scalar_labs,         # (orders) -> list[Order]  (#3869)
    enrich_medication_order,            # (order, dose_str="") -> Order
    parse_dose_string,                  # (dose_str) -> dict: dose_quantity, dose_unit, frequency, frequency_per_day, route、および文中に投与期間があれば duration_days (Issue #3640)
    repeats_order,                      # (candidate, order) -> candidate が order を完全に繰り返すか (薬剤・用量・単位・経路・頻度が同じ)。そのオーダーは書かない (Issue #4083)
    protocol_medication_orders,         # (med_spec, *, order_id, encounter_id, patient_id, country, ordered_datetime, ordered_by, urgency="stat", order_set=...) -> list[Order]; 1 件のオーダー、または初回投与 + 維持のオーダー (Issue #3002)。用量に投与間隔がなければエントリーの `frequency` キー、`instruction` はオーダーの注記 (Issue #4269)。抗菌薬は用法を記した名前 `regimen_order_name` (Issue #4341)
    first_line_alternative_groups,      # (protocol, encounter_id, country, id_infix="") -> tuple[tuple[order_id, ...], ...]; `select: one_of` と宣言した `drugs.first_line` のオーダー ID (Issue #3274)
    pre_incision_leads,                 # (protocol, encounter_id, country) -> {order_id: 切開前の分数}; 切開前の予防投与の項目 (`pre_incision_minutes`、Issue #5261)
    protocol_drug_order_code,           # (spec, country) -> 疾患 YAML の薬剤項目のオーダーコード (Issue #2351)
    protocol_drug_order_code_system,    # (spec, country) -> その code system キー、コードが無ければ "" (Issue #2378)
    dosing_interval_days,               # (frequency) -> 1 日より長い周期の投与間隔 (日)、それ以外は None (Issue #2982。3 か月 / 6 か月 / 年 1 回のトークンを含む、Issue #3912)
    unrecognized_cadence,               # (text) -> 用量・頻度文字列のうちエンジンが解決できない最初の周期表現、すべて解決できれば None。enrich_medication_order では DAILY にせず例外にする (Issue #3912)
    imaging_study_keys,                 # (orders) -> 画像オーダーの (modality, report group) の集合 (Issue #3392)
    calculate_lab_result_time,          # (order, rng, hospital_ops=None, *, ed_collected=False) -> datetime
    lab_result_time,                    # (order, delay_minutes, cap_minutes, *, after_run_minutes=0.0, ed_collected=False) -> datetime。両検体検査モデルの結果時刻の唯一の規則: 上限、次に routine の夜間オーダーの朝の測定待ち (Issue #4082)。ED で採取した検体は待たせない (Issue #4099)
    lab_turnaround_cap_minutes,             # (urgency, hospital_ops) -> delay_limits.lab.max_delay_minutes.<stat|routine> (設定が無ければ既定の病院設定)、未設定なら None
    morning_run_start,                  # (order) -> routine の夜間オーダーが待つ朝の測定開始、それ以外は None
    calculate_imaging_result_time,      # (order, rng) -> datetime
    calculate_result_time_from_state,   # (order, hospital_state, hospital_ops, rng, *, ed_collected=False) -> datetime
    order_resource_type,                # (order) -> "lab" | "ct" | "mri" | "xray" | "ultrasound" | None
    replay_order_to_state,              # (order, hospital_state, hospital_ops) -> None
)

# Frequency labels (cadence and as-needed facts)
from clinosim.modules.order.frequency import (
    frequency_in_text,                  # (text) -> 用量文の中に書かれた頻度ラベル ("70mg PO weekly" -> "weekly")、無ければ ""。末尾の PRN は残す (Issue #2613)
    is_as_needed_frequency,             # (freq_raw) -> 頻度ラベルが頓用か ("prn", "q4-6h PRN", "PRN up to 3x/day")。外来処方とそのノートの唯一の PRN 判定 (Issue #1318, #3878)
    resolve_timing_repeat,              # (freq_raw, freq_per_day=None) -> (FHIR timing.repeat 形の頻度 dict | None, is_prn)。FHIR アダプターはこれから Timing を組み立てる (Issue #1348, #4508)
)

# Treatment classifier (単一情報源 keyword 表)
from clinosim.modules.order.treatment_classifier import (
    classify_encounter_treatment,       # (display_name) -> OrderType
    classify_inpatient_supportive,      # (display_name, type_hint) -> OrderType
    classify_escalation_treatment,      # (esc_drug: object) -> OrderType
)

# POST_ENCOUNTER enricher (simulator/enrichers.py で登録)
from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip  # (ctx) -> None
from clinosim.modules.order.supersede import (
    enrich_supersede_orders,            # (ctx) -> None
    drop_doses_after_stop,              # (orders, administrations) -> kept administrations (ends stopped orders)
    supersede_orders,                   # (orders, administrations) -> kept administrations (stops orders in place)
    is_as_needed,                       # (order) -> bool, an as-needed (PRN) order (prn_markers)
    close_orders_at_discharge,          # (encounters, orders, administrations) -> None
)

# 体重 / 体表面積基準の投与量 (Issue #2750)
from clinosim.modules.order.absolute_dose import (
    absolute_dose,                      # (value, unit, height_cm, weight_kg, *, text="", cap_quantity=None) -> (amount, unit) | None。text の "max N mg" で上限 (Issue #2991)
    is_per_body_unit,                   # (unit) -> bool ("mg/kg", "mg/m2")
    body_surface_area,                  # (height_cm, weight_kg) -> m2 (Mosteller)
    is_continuous_infusion,             # (frequency, name="") -> bool
    is_one_time_infusion,               # (name) -> bool — 繰り返しのない「IV over 2h」は単回投与 (Issue #3043)
    target_auc,                         # (text) -> float | None — 「AUC5」の目標 AUC (Issue #4292)
    calvert_dose,                       # (auc, gfr_ml_per_minute) -> mg — Calvert の式、GFR の上限 125 mL/min (Issue #4292)
)

# 日次 MAR loop 外で発注された order の投与記録 (Issue #2607)、RNG-free
from clinosim.modules.order.placed_order_mar import (
    daily_times,                        # (start, end, hour) -> list[datetime]
    stable_nurse,                       # (roster, key, *, ward="", department="") -> staff_id
    administrations_for,                # (order, times, nurse_id) -> list[MedicationAdministration]
)

# MAR の投与時刻枠と初回投与の helper、RNG-free (Issue #4208)
from clinosim.modules.order.mar_schedule import (
    admin_hours_from_frequency,         # (freq_per_day) -> list[int] — the MAR admin hours of a prescribed frequency
    first_dose_time,                    # (order, day, admission_datetime, *, given_from, order_day, admin_hours, patient_id) -> datetime | None
    first_dose_delay_min,               # (patient_id, order_id, kind) -> int — hash-based minutes to a first dose
    first_dose_spacing_sec,             # (interval_hours) -> float — seconds the next slot is held back after a first dose
    start_day,                          # (order, admission_datetime) -> int — first hospital day of a scheduled order
    given_dose_text,                    # (order, patient, weight_kg=None) -> str — the dose an administration records
    prn_category,                       # (drug_name) -> "opioid" | "non_opioid" | "benzodiazepine" | None
    is_triggered_prn,                   # (order) -> bool
    no_amount_dose_text,                # (order) -> str — 量も速度も無いオーダーの投与記録の用量: 用量指示、無ければ "" (薬剤名にしない、Issue #4291)
    anchored_dose_times,                # (order, day, admission_datetime, interval_hours, *, first_dose_at=None) -> list[datetime] | None — 開始時の初回投与のあと、その時刻を保つ投与間隔ごとの投与 (Issue #4440)。腎機能調整の抗菌薬の指示どおりの初回投与のあとも同じ (Issue #4115)
)

# 発注済み薬剤オーダーの日々の MAR (Issue #4206、simulator の medication pipeline から移動)
from clinosim.modules.order.mar import generate_mar  # (patient, orders, day, admission_datetime, *, department="internal_medicine", roster, rng, potassium_hold=None, child=None, aki=None, dose_floor=None, lactate=None, sodium=None) -> list[MedicationAdministration]; draws from rng only for the staff assignment
from clinosim.modules.order.mar import earliest_dose_time  # (order, admission_datetime, dose_floor=None) -> datetime — オーダーの最も早い投与時刻。腎機能による用量を決める初回投与 (Issue #4179)
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement  # (order, patient, admission_datetime, context, *, dose_floor=None) -> None — オーダーを出す時点で腎機能による用量を決め、添付文書が固定する初回量を記録する (Issue #4179)
from clinosim.modules.order.renal_placement import decide_home_medication_renal_dose  # (drug_id, dose, frequency, patient, encounter_id, admission_datetime, ordered_at, context) -> OralRenalDose または None — 継続する持参薬の入院時オーダーを、退院処方の項目が読む経口区分で決める (Issue #4319)

from clinosim.modules.order.renal_placement import renal_dose_changes  # (orders, patient, admission_datetime, context, *, day, not_before, encounter_id, patient_id, ordered_by, dose_floor=None, renal_replacement=False, disease_id="") -> list[Order] — 後のクレアチニンで腎機能の用量区分が変わった実行中の薬剤ごとの中止マーカーと置き換えオーダー (Issue #4316)。経口の区分が投与対象外とする実行中の経口薬の中止マーカー (理由 renal_withhold、Issue #4422)

from clinosim.modules.order.dose_placement import decide_dose_at_placement  # (order, patient, admission_datetime, renal_context, *, child, country, dose_floor=None) -> None — オーダーを出す時点で、未成年は体重換算の用量、成人は腎機能による用量を決める (Issue #4340)

# 持ち帰り処方の更新、FHIR export 時に計算 (Issue #2610)
from clinosim.modules.order.prescription_supersede import prescription_closures  # (records, run_end) -> {(encounter_id, seq): Closure}

# プロトコルの薬剤項目の用量: 在宅処方の継続、なければ開始量、なければ項目自身の値 (Issue #4186)、乱数なし
from clinosim.modules.order.entry_dose import resolve_entry_dose  # (spec, home_meds, weight_kg) -> {"dose", "route", "frequency"}; weight_kg() は基礎インスリンの規則のときだけ呼ぶ

# プロトコルの注射の投与期間のあとの院内の経口への切り替え (Issue #4113)。乱数を引かない
from clinosim.modules.order.step_down import step_down_entry  # (drugs, country, drug_id) -> `first_line` の項目の `step_down` が指定する `discharge_oral` の項目、無ければ None
from clinosim.modules.order.step_down import link_step_down  # (course_orders, oral_orders, admission_datetime) -> None。投与期間は最終日の翌日の経口薬の最初の定時投与まで続き、経口のオーダーはそのときに開始してそれを置き換える
from clinosim.modules.order.step_down import step_down_days_left  # (orders, administrations) -> {drug_id: 日数}。経口への切り替えの各投与期間の退院時の残り日数
from clinosim.modules.order.antibiotic_step_down import meets_criteria, step_down_courses, step_down_orders, end_iv_course  # (criteria_key, vitals, day_start, *, oral_intake) -> bool。`step_down_criteria` を持つ `first_line` の項目 (course archetype が開始した投与には `antibiotics_if_infectious` の項目、Issue #4716) の、基準による注射から経口への抗菌薬の切り替え。各病院日の開始時に判定する (Issue #4112)
from clinosim.modules.order.step_down import continue_parenteral_while_nil_by_mouth  # (orders, on_date, nil_by_mouth_at) -> [新しいオーダー]。その日の MAR の前に、患者が経口薬を服用できない間は注射薬を投与する: 切り替えを 1 日遅らせるか、次の経口投与まで注射薬を再開する (Issue #4466)

# 小児 ED 投与量の体重換算 (Issue #2857)
from clinosim.modules.order.pediatric_dose import pediatric_order_name  # (name, age_months, weight_kg, country, age_days=None) -> 再計算した名称 (成人 / 非掲載薬はそのまま) | None (最低年齢未満)
from clinosim.modules.order.pediatric_dose import redose_order_for_child  # (order, age_months, weight_kg, country, age_days=None) -> None; 未成年の入院オーダーをその場で再計算 (Issue #3004)
from clinosim.modules.order.pediatric_dose import pediatric_dose_text  # (drug, dose, age_months, weight_kg, country, age_days=None) -> 未成年の処方用量テキスト
from clinosim.modules.order.pediatric_dose import maintenance_fluid_ml_per_h  # (weight_kg) -> Holliday-Segar の mL/h
from clinosim.modules.order.pediatric_dose import child_dosing  # (patient, encounter_id, admission_datetime, country) -> ChildDosing | None (成人は None); 未成年の用量の基準になる入院時の年齢と体重 (Issue #3004, #3999)
from clinosim.modules.order.pediatric_dose import dose_orders_for_child  # (orders, child) -> None; 未成年の投薬オーダーをその場で再計算、None なら何もしない (Issue #3004, #3999)

# 投与経路のヒューリスティック (Issue #2295, #2389, #3999)
from clinosim.modules.order.route import determine_route  # (drug_name, clinical_intent, drug_id="") -> "IV" | "SC" | "IM" | カタログの既定経路 | "PO"

# 維持輸液の中止 (Issue #3409, #3999)
from clinosim.modules.order.maintenance_iv_fluid import is_maintenance_iv_fluid  # (order) -> bool; オーダーの fluid_regimen が維持輸液 (Issue #4398)
from clinosim.modules.order.maintenance_iv_fluid import stop_maintenance_iv_fluid  # (orders, day, oral_diet_since_day, day_start) -> 中止したオーダー

# AKI 晶質液の輸液負荷の終了 (Issue #4876)
from clinosim.modules.order.volume_gated_orders import (  # Issue #4887: 体液過剰の患者にだけ出す薬 (AKI のフロセミド)
    is_fluid_overloaded,              # (state) -> bool: volume status が水分制限に入る水準以上
    volume_gated_order_ids,        # (drugs, country_key, encounter_id) -> `only_if: fluid_overload` エントリのオーダー ID
    volume_gated_orders,           # (drugs, *, state, encounter_id, patient_id, country_key, attending_id, ordered_at, existing) -> 出したオーダー (過剰でなければ無し、1 入院 1 回)
    end_resolved_overload_courses, # (orders, state, at, gated_ids) -> 終了したオーダー: 体液量が正常を超えなくなった
)
from clinosim.modules.order.crystalloid_course import end_crystalloid_courses  # (orders, day_start=, io_records=, potassium=, dialysis_starts=) -> 終了が早まったオーダー
from clinosim.modules.order.crystalloid_course import bound_fluid_course  # (order, spec) -> None; 維持輸液を頭打ちにし、bolus/titrated/resuscitation/周術期の輸液オーダーをコース終了で止める (Issue #4895, #4896)

# 許容性高血圧の期間と降圧薬の保留 (Issue #3557, #3999)
from clinosim.modules.order.permissive_hypertension import permissive_windows  # (orders) -> tuple[PermissiveWindow, ...]
from clinosim.modules.order.permissive_hypertension import permissive_hold_reason  # (drug, at, systolic_bp, windows) -> 保留理由 | None

# 国別の添付文書用量上限 (Issue #3012)
from clinosim.modules.order.label_dose import within_label  # (name, frequency, country) -> 添付文書内に収めた (name, frequency)

# 用量テキストの強度を名前付き変種で読む (Issue #4507)。強度パターンを書く唯一の場所
from clinosim.modules.order.dose_text import StrengthVariant  # MG_ONLY、MG_ONLY_ANCHORED、MG_OR_G、COMBINATION、VOLUME、RATE_ML_H、MG_PER_KG、NARRATIVE_UNITS。parse_dose_string / MAR の変種 ORDER_FIRST_QUANTITY、ORDER_RATE_ANCHORED、ORDER_PER_BODY、ORDER_COMBINATION_FIRST、ORDER_AMOUNT、MAR_AMOUNT、ML_PER_KG_BOLUS (Issue #4509)
from clinosim.modules.order.dose_text import parse_strength  # (text, *, variant) -> 最初の強度 (re.Match | None)
from clinosim.modules.order.dose_text import rewrite_dose  # (text, replacement, *, variant) -> 最初の強度を置き換えたテキスト
from clinosim.modules.order.dose_text import RouteVariant, parse_route  # (text, *, variant) -> 最初の投与経路 (大文字) | None。ORDER、MAR (Issue #4509)
from clinosim.modules.order.dose_text import split_loading_dose  # (dose_str) -> 「X loading, then Y」の (負荷量, 維持レジメン) | None (Issue #3002)
from clinosim.modules.order.dose_text import first_phase  # (text) -> 「<相> x<N> days, then ...」の第 1 相 | None (Issue #3864)
from clinosim.modules.order.dose_text import stated_course_days  # (text) -> 用量テキストが示す投与日数 | None (Issue #3640)

# 出血での入院時に保留した在宅抗凝固薬の中和 (Issue #4306)、乱数なし
from clinosim.modules.order.anticoagulant_reversal import anticoagulant_reversal_orders  # (block, 保留した在宅薬, 検査結果, ...) -> 単回オーダー
from clinosim.modules.order.anticoagulant_reversal import prothrombin_complex_units_per_kg  # (投与前 PT-INR) -> 単位/kg | None
from clinosim.modules.order.anticoagulant_reversal import factor_xa_reversal_regimen  # (薬, 在宅の用量, 国) -> "low" | "high"

# 1 入院のオーダーから見た薬剤の投与経過: どのオーダーがまだ薬剤を投与しているか (Issue #4187)
from clinosim.modules.order.medication_course import (
    medication_courses,                 # (orders) -> list[MedicationCourse] (clinosim.types.medication_course): drug_id、orders / order_ids、start、stop | None。発注順
    running_order,                      # (orders, drug) -> その薬剤の発注済みオーダーのうち、後の中止マーカーで止められていない最新のもの。無ければ None
    has_placed_order,                   # (orders, drug) -> その薬剤の発注済みオーダーがあるか。中止マーカーは考慮しない
    medication_courses_in_time_order,   # (orders) -> 同じ投与経過を時刻順に読んだもの (同時刻ではマーカーが先)。入院後の中止フリップが読む (Issue #4195)
)

# 中止マーカー: DISCONTINUE: オーダーと型付きの中止イベントを書く唯一の関数 (Issue #3989、#4180)
from clinosim.modules.order.stop_marker import (
    stop_marker_order,                  # (drug_name, *, stops_order_id, stop_reason, encounter_id, day, label, patient_id, ordered_datetime, urgency, clinical_intent, clinical_intent_ja, id_drug="", stop_action="") -> Order
    STOP_REASONS,                       # frozenset: archetype_switch、antithrombotic_plan、complication_hold、complication_stop、interaction_yield、admission_hold、および (Issue #4353) superseded、superseded_with_another、oral_intake_resumed、maintenance_fluid_day_limit、subcutaneous_insulin_transition、hemodynamics_stable、de_escalation、renal_dose_change、therapeutic_anticoagulation、および (Issue #4422) renal_withhold、ketoacidosis_resolved (Order.stop_reason)
    stop_order,                         # (order, *, stop_reason) -> None: マーカーなしでオーダーを中止し、その理由を記録する (Issue #4353)
)
```

## 決定論

- 検査結果は lab pipeline (`simulator/lab_pipeline.py`) が入院の RNG
  から引く。panel order は 1 検体 (親の棄却 draw は 1 回)、individual
  scalar order は各自 1 検体。本モジュールの発注関数は `Order` を返す
  だけで、結果の乱数は引かない。
- 本モジュール専用のサブ seed offset は `ENRICHER_SEED_OFFSETS` に
  存在しない。発注構築は encounter simulator が imperative に呼び、
  per-encounter RNG を渡す。`discontinue_flip` /
  `supersede_orders` enricher は RNG を使わない (日次 loop 終了後に
  order の status を書き換え / 以降の MAR を除くのみ)。
  `placed_order_mar.stable_nurse` も RNG ではなく key の hash で
  看護師を選ぶ。
- Panel-priority 分類は決定論的 (pin された `PANEL_PRIORITY_ORDER`
  tuple の dict lookup)。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key` (engine) と
  `MED_STOP_ORDER_ID_MARKER` (`discontinue_flip.py`)。
- `clinosim.codes.drugs` — `drug_ref`, `get_drug`,
  `protocol_drug_name`, `jp_drug_code_for_name` (engine、
  `supersede.py`、`prescription_supersede.py`)、`clinosim.codes.display`。
- `clinosim.datafiles` — `load_validated_yaml` (panel YAML)、
  `load_data_yaml` (`medication_supersede.yaml`)。
- `clinosim.locale` — `i18n.t`, `localized.language_slot`,
  `loader.load_frequency_tokens` / `load_narrative_archetypes` /
  `resolve_localized_display`。
- `clinosim.modules.drug_safety.verdict` (engine)。
- `clinosim.modules.staff.engine` — `scoped_nurses`
  (`placed_order_mar.stable_nurse`)。
- `clinosim.modules.facility.hospital_state` — `delay_cap_minutes`,
  `load_hospital_operations` (検体検査の所要時間の上限、#4082)。
- `clinosim.modules.imaging.engine` — `place_imaging_orders` 用の
  `load_modalities`, `load_body_sites`,
  `resolve_imaging_procedure_code_key`, `body_site_key_from_snomed`
  (`drop_legacy_duplicate_imaging` と `imaging_study_keys` でも使用)。
- `clinosim.types.enricher` — `EnricherContext`
  (`discontinue_flip.py`)。
- `clinosim.modules.order._imaging_result_timing`,
  `_lab_result_timing`, `_order_placement_timing`,
  `_state_delay_thresholds` — 全 timing / delay scalar (Issue #637
  4-file sweep)。
- `clinosim.codes.code_exists` — panel
  validation (`hai/engine.py` 兄弟 pattern)。
- `clinosim.audit.registry` (`audit.py` 経由) — AD-60 audit 登録。
  `audit.py` は `output/fhir_r4/labs/service_request.py` の SR builder
  と定数も import する。
- `clinosim.types.encounter` — `Order`, `OrderType`, `OrderStatus`,
  `MedicationAdministration`。
- `numpy`, `pydantic`。
- `clinosim.modules.disease` — `FIRST_LINE_SELECT_ALL`, `FIRST_LINE_SELECT_ONE_OF`（関数内の遅延 import）。
- `clinosim.modules.drug_safety` — 追加で `SafetySkipEntry`, `SafetyVerdict`（関数内の遅延 import）。
- `clinosim.modules.imaging` — 追加で `infer_imaging_metadata`（関数内の遅延 import）。
- `clinosim.modules.observation` — `lab_analytes`, `lab_panel_components`（関数内の遅延 import）。
- `clinosim.modules.output` — 追加で `BundleContext`, `LAB_CATEGORY_SNOMED`, `LAB_CATEGORY_V2_0074`, `PLACER_ORDER_NUMBER_SYSTEM`, `SERVICE_REQUEST_KEY_SYSTEM`, `SR_ID_PREFIX`, `build_panel_counter`, `order_to_sr_id`。
- `clinosim.modules.observation` — 追加で `PANEL_PRIORITY_ORDER`, `lab_panels_yaml_path`, `load_lab_panels`、`age_in_completed_months`（関数内の遅延 import）。
- `clinosim.modules.population` — `encounter_weight_kg`（関数内の遅延 import）。
- `clinosim.modules.drug_safety` — 追加で `MarHolds`, `mar_hold_flags`, `mar_hold_reason`, `PotassiumHold`, `vasoactive_hold_reason`, `vasoactive_infusions`（`mar.py`、Issue #4206）。
- `clinosim.modules.renal` — `AkiCourse`, `LactateCourse`（`mar.py`、Issue #4206）、`RenalDoseContext`, `apply_renal_dose_at_placement`, `has_renal_dose_rule`, `keeps_first_dose`（`renal_placement.py`、Issue #4179）。
- `clinosim.modules.staff.engine` — 追加で `assign_staff`, `FALLBACK_NURSE_ID`, `StaffRoster`（`mar.py`、Issue #4206）。

## 定数と設定

- **Panel 優先順** (`PANEL_PRIORITY_ORDER`, `panel_grouping.py`):
  `("ABG", "CBC", "BMP", "LFT", "Lipid", "Coag", "UA", "Checkup")`。
  順序は load-bearing — HCO3 は ABG ∧ BMP 両方に属するが、ABG が
  先に現れるため classifier は ABG に割り当てる。
- **Panel YAML**: [`observation/reference_data/lab_panels.yaml`](../observation/reference_data/lab_panels.yaml)
  — panel は本来「発注概念」のため `output/reference_data/` から
  ここに移動。header コメントに priority tuple が列挙されており
  import 時に cross-verify (Pydantic model `LabPanels`。`PANEL_PRIORITY_ORDER` とともに
  observation module の `observation/lab_panels.py` が持つ)。
- **Timing threshold** (Issue #637 4-file sweep):
  - [`_lab_result_timing.py`](_lab_result_timing.py) — STAT vs
    routine base delay、夜勤の翌朝 deferral 挙動、urgency 乗数。
  - [`_imaging_result_timing.py`](_imaging_result_timing.py) —
    scheduling delay (order → exam) + reporting delay を分離管理。
  - [`_order_placement_timing.py`](_order_placement_timing.py) —
    encounter event からの per-order placement offset。
  - [`_state_delay_thresholds.py`](_state_delay_thresholds.py) —
    `calculate_result_time_from_state` の hospital-state 遅延。
- **Treatment classifier keyword** (`treatment_classifier.py`) —
  display 名を `MEDICATION` / `PROCEDURE` / `THERAPY` に dispatch
  する 3 keyword tuple (`PROCEDURE_KEYWORDS`,
  `PROTOCOL_TEXT_KEYWORDS`, `THERAPY_KEYWORDS`) と 2 type-hint
  frozenset (`MEDICATION_TYPE_HINTS`, `CARE_PLAN_TYPE_HINTS`)。text-based 部分文字列 match で、英語
  encounter-YAML 名と英語 disease-YAML detail の両方をカバー。
  JP への localization は FHIR builder に意図的に deferred。
- **用量の範囲** ([`reference_data/dose_range_resolution.yaml`](reference_data/dose_range_resolution.yaml)、
  `dose_range.py` が読む; Issue #3265): 疾患プロトコルは用量を範囲
  ("25-100mg PO daily"、"15-20mg/kg IV q12h"、"NS 80-125 mL/h") で書くことが
  あるが、オーダー・処方・MAR は 1 つの用量を示す。`load_disease_protocol` が
  `dose` / `detail` の範囲を読み込み時に 1 回だけ単位ごとの規則で 1 つに
  決める: 既定は開始用量 (下限)、mL/h の維持輸液速度のみ上限 (MAR が従来
  記録してきた速度であり、小児の Holliday-Segar 則が上限とする成人速度)。
  書かれた範囲は `titration_range` として項目に残る。`discharge_oral` の維持薬は `duration_days` に 28 日 (継続処方の供給日数) を書く (0 や "ongoing" は不可)。急性コース上限 (14 日) を超える退院処方は FHIR で継続的な治療コースになる。用量単位を持たない範囲
  ("target INR 1.5-2.5"、"q6-8h")、"target" や比較記号の後の範囲は用量でない
  ので触れない。乱数は引かない。
- **インスリン開始量** ([`reference_data/insulin_initiation.yaml`](reference_data/insulin_initiation.yaml)、
  `insulin_initiation.py` が読む; Issue #3462, #3450): インスリン未使用の患者の基礎インスリン開始量は、
  `units_per_kg` (0.2、ADA Standards of Care 2025 section 16 の低用量基礎インスリン 0.15-0.3 単位/kg
  の範囲内のモデル選択) に受診時の体重を掛けて整数単位に丸めた値で、投与経路と頻度は別フィールド。
  `discharge_oral` の項目が `start_dose: {rule: basal_insulin}` として参照し、患者に当該薬の自宅レジメンが
  なければ退院処方 (`simulator/discharge_rx.py`) がこの値を使う (`home_dose: resume`)。乱数は引かない。
- **小児投与量** ([`reference_data/pediatric_dosing.yaml`](reference_data/pediatric_dosing.yaml)、
  `pediatric_dose.py` が読み、`PediatricDosingFile` (`extra="forbid"`) で
  検証): 薬剤ごとの `mg_per_kg` / `max_mg` /
  `min_age_months`。小児の上限年齢 (`age_bands.pediatric_upper_age_years`、18) 未満の患者への ED 処方は、掲載薬なら
  体重から用量を再計算し、最低年齢未満なら投与しない。`withheld_below_age_months` (Issue #3829) は
小児用量のない薬剤 (シクロベンザプリン、ブチルスコポラミン) の投与禁止年齢。
"875/125mg" のような配合strength は第 1 成分で再計算し、錠剤の比率を保つ
("280/40mg")。計算した用量は [`reference_data/dose_rounding.yaml`](reference_data/dose_rounding.yaml) の
`rounding_steps` の帯の刻みに丸める (`dose_rounding.py::rounded_mg`。kg あたりで書かれた小児の処方に
FHIR 出力が示す量も同じ関数が丸める。100〜500 mg は 10 mg、
それ以上は 50 mg。計算値の 5 % 以内で、最大量と書かれた成人量は超えない。Issue #5344)。
どちらの表にもない薬剤は記載量のままで、小児が到達しうる
該当薬剤を列挙するガードテストがあり、増やしてはならない。`fluids` は IV 晶質液の
  `ml_per_kg` (Issue #2977): 成人量で書かれた小児のボーラス
  ("IV normal saline 1000mL") は `ml_per_kg` × 体重とし、記載量を超えない。
  `country_overrides.<CC>` は国別に薬剤の rule を置き換える (Issue #3012:
  JP のイブプロフェンはブルフェン添付文書に従い 4 mg/kg、1 回 200 mg まで、
  5 歳以上)。
  入院 (Issue #3004): `redose_order_for_child` は未成年の入院中の薬剤オーダー
  (掲載薬の mg 用量) と維持輸液 (掲載輸液の時間量、`maintenance_fluid_bands`
  の Holliday-Segar 4-2-1 則) を入院時の体重で、`pediatric_dose_text` は
  退院処方の用量を再計算する。いずれも成人の記載量・速度を超えない。
  抗菌薬 (Issue #3082): 1 回 mg/kg と上限は Harriet Lane Handbook / AAP Red
  Book に従う。g で書かれた用量 ("1g"、"3.375g") も mg で再計算し、
  antibiotic enricher が入院後に追加する regimen も `pediatric_dose_text` を通す。
  新生児 (Issue #3063): `neonatal_drugs` は薬剤ごとの生後日数帯
  (`max_postnatal_age_days`、`mg_per_kg`、`interval_hours`) で、生後 28 日
  までは通常の rule に代わり、成人上限は適用しない。アンピシリン 50 mg/kg
  8 時間ごと、ゲンタマイシン 4 mg/kg 24 時間ごと、セフォタキシム 50 mg/kg を
  生後 1 週以内は 12 時間ごと、それ以降は 8 時間ごと。ED と入院は
  `child_dosing` (`age_days`) から同じ rule 解決を通り、入院オーダーは帯の
  投与間隔を頻度とする。
- **抗凝固薬の中和** ([`reference_data/anticoagulant_reversal.yaml`](reference_data/anticoagulant_reversal.yaml)、
  `anticoagulant_reversal.py` が読み、`AnticoagulantReversalFile` で検証):
  保留した在宅抗凝固薬ごとの中和薬クラスと添付文書が適応とする国、PT-INR から
  オーダーまでの分数、投与前 PT-INR 区分ごとのプロトロンビン複合体製剤の単位/kg
  (体重は 100 kg まで)、阻害薬と最終の 1 回量ごとのアンデキサネット アルファの
  低用量・高用量 (KCENTRA・ANDEXXA・PRAXBIND の添付文書とケイセントラ・オンデキサ・
  プリズバインドの添付文書をファイル内に引用、Issue #4306)。
- **添付文書の用量上限** ([`reference_data/label_dose_limits.yaml`](reference_data/label_dose_limits.yaml)、
  `label_dose.py` が読み、`LabelDoseLimitsFile` で検証): 国別・カタログ薬剤
  ごとの 1 回量・1 日回数・1 日最大量 (JP イブプロフェン 200 mg、1 日 3 回、
  600 mg/日、Issue #3012)。`within_label` は書かれた 1 回量を添付文書の量に
  下げ、それでも 1 日量が上限を超えるときは 1 日回数を下げる (頓用は頓用の
  まま)。ED の治療オーダー、ED / 外来の持ち帰り処方、産後の退院処方に適用。
  encounter YAML の処方も JP の用法を `locale_name` / `locale_frequency` で
  持つ。
- **培養に基づく退院時抗菌薬** ([`reference_data/culture_guided_discharge.yaml`](reference_data/culture_guided_discharge.yaml)、Issue #5260): 菌ごとに使える薬と必要な感受性結果、血液から検出された場合に静注で治療する菌、プロトコルの薬が支持されないときに試す経口薬と静注薬。
- **Calvert の式による用量** ([`reference_data/calvert_dosing.yaml`](reference_data/calvert_dosing.yaml)、
  `absolute_dose.calvert_dose` が読み、`CalvertDosing` で検証、Issue #4292):
  目標 AUC で書かれたカルボプラチンの用量は
  `auc x (min(GFR, gfr_cap_ml_per_minute) + nonrenal_clearance_ml_per_minute)` mg (添付文書の
  Calvert の式、推算 GFR への FDA の 125 mL/min の上限)。外来化学療法の
  サイクルは、投与前に採ったクレアチニンからの Cockcroft-Gault クリアランスを渡す。
- **入院時オーダーセット** ([`reference_data/admission_order_sets.yaml`](reference_data/admission_order_sets.yaml)、
  `engine.load_admission_care_supportive_types` が読み、`_AdmissionOrderSets`
  (`extra="forbid"`) で検証、Issue #3242): `place_admission_orders` が出す
  オーダーと入院日の `place_imaging_orders` のオーダーは `Order.order_set`
  `"admission_initial"` (初期検査と初期治療。救急外来経由の入院では救急外来で
  出たオーダー) を持つ。ただし `care_supportive_types` の種類の支持療法
  オーダー (安静度、食事、カテーテル、各種予防策、病棟での予防投与) は
  `"admission_care"` を持つ。薬剤安全性チェックによる代替薬は置き換えた
  オーダーの order_set を引き継ぐ。それ以外のオーダー (持参薬の継続、
  連日・以後のオーダー、救急外来受診のみのオーダー) は `""`。入院患者の
  救急外来記録は、記載時点までに出された `"admission_initial"` のオーダーだけを
  検査・処置として記載する。生成時に設定し、乱数は引かない。
- **薬剤セクション参照行** (同ファイルの `drugs_section_pointer_phrases`、`engine.is_drugs_section_pointer`、Issue #3596): 詳細に「... (see drugs section)」のような句を含む支持療法行は、プロトコルの `drugs` セクションを指すだけなので、`place_admission_orders` は薬剤オーダーにしない (そのままだと代替薬の先頭 1 剤を既定の PO 経路で出していた)。薬剤・用量・経路は `drugs.first_line` の患者の国のエントリから来る。
- **薬剤名を含む supportive 行** (Issue #3917): `MEDICATION_TYPE_HINTS` の type は薬剤オーダーになる (`stress_ulcer_prophylaxis`: ファモチジン注 20mg 静注 12時間毎 x7 日、`renal_antibiotic_dosing.yaml` で腎機能調整)。カタログ薬剤名を含みながら therapy のままの行は、プロトコルの first-line 薬剤を指すケア計画の言い換え (虫垂炎 `antibiotic_prophylaxis` など) か、処方でない行として列挙されたものに限る。`tests/unit/order/test_sepsis_stress_ulcer_order_3917.py` が全プロトコルで検証する。
- **成分ごとに 1 オーダー** (Issue #3915): 同一成分 (薬剤カタログの同一性) の薬剤オーダーが first-line 薬剤または先行する supportive 行として既にある場合、supportive の薬剤オーダーは出さない。先のオーダーが残る (`engine._is_ingredient_already_ordered`)。COPD 急性増悪のコルチコステロイドは `drugs.first_line` から 1 回だけ発行される。
- **アーキタイプの中止マーカー** (`daily_loop._stop_archetype_medications`、Issue #3596): `treatment_modifications.<day>.stop` は国別ではないため、`DISCONTINUE: <薬剤>` マーカーは、その入院に当該薬剤の実行中オーダーがあるときだけ書く (`medication_course.running_order`)。その国のレジメンが使わない薬剤の中止 (米国入院でのセフメタゾール) や、中止済みの薬剤の再中止は何も書かない。乱数は引かない。
- **救急外来経由入院のオーダー時刻** (Issue #3434): 救急外来経由で入院する
  患者には、simulator が `ed_period=(救急外来到着, 入院)` (救急外来の期間は
  `[入院 - admitted_ed_stay(), 入院]`) を `place_admission_orders` と入院日の
  `place_imaging_orders` に渡す。初期オーダーセット (検査、画像、第一選択薬、
  酸素・ネブライザー・輸液ボーラスなどの初期支持療法) は、救急外来到着時刻
  に従来と同じ発注オフセットを足した時刻 (救急外来の期間内に収める、
  `workup_order_time`) に出る。病棟ケア (`care_supportive_types`) と維持輸液
  (`regimen` が `maintenance` のプロトコル行、Issue #4398) は入院時刻の
  まま。変えるのは基準時刻だけで、乱数の追加・順序変更はない。検体採取、
  結果時刻、画像検査時刻、MAR の初回投与 (`generate_mar(dose_floor=救急外来到着)`)
  はオーダー時刻に従う。

## ディレクトリ構造

```
clinosim/modules/order/
  __init__.py                        panel 3 symbol を再 export
  engine.py                          admission + 日次 + imaging 発注、結果時刻計算
  panel_grouping.py                  classify_lab_specs + load_panel_definitions + PANEL_PRIORITY_ORDER
  treatment_classifier.py            classify_{encounter,inpatient,escalation}_* keyword 表
  discontinue_flip.py                POST_ENCOUNTER enricher: DISCONTINUE marker → それより前に発注された同じ薬剤の order を時刻順に読んで STOPPED に (Issue #1346、#4195)。`align_switch_stop_days` は切替イベントの日付を薬剤の最終投与日に合わせる (`supersede_orders` から呼ぶ、Issue #3914)
  supersede.py                       POST_ENCOUNTER enricher: 同一薬剤の新 order / 登録済 class 切替が旧 order を停止 (Issue #2615)
  stop_marker.py                     DISCONTINUE: の文言と -STOP- / -COMPHOLD- の id 標識を知る唯一の場所 (Issue #3989)
  prescription_supersede.py          prescription_closures — FHIR export 時に持ち帰り処方の更新 / 供給終了で終了を決定 (Issue #2610)
  _supersede_thresholds.py           supersede pass の定数 (Issue #2983)
  placed_order_mar.py                daily_times + stable_nurse + administrations_for — 日次 loop 外で発注された order の RNG-free MAR (Issue #2607)
  mar_schedule.py                    admin_hours_from_frequency + first_dose_time + first_dose_delay_min + first_dose_spacing_sec + start_day + given_dose_text + prn_category + is_triggered_prn — MAR の純粋な投与時刻枠 helper (Issue #4208)
  mar.py                             generate_mar — 発注済み薬剤オーダーの日々の MAR (Issue #4206)
  post_dialysis_dose.py              post_dialysis_administrations — 血液透析のたびの追加投与を添付文書が定める薬剤について、透析の終了時刻にその投与を記録する (Issue #4657)
  renal_placement.py                 decide_renal_dose_at_placement — 抗菌薬の腎機能による用量をオーダーを出す時点で決める (Issue #4179)
                                     decide_home_medication_renal_dose — 持参薬の入院時オーダーを経口の腎機能区分で決める (Issue #4319)

                                     + renal_dose_changes — 後のクレアチニンで区分が変わったときに腎機能による用量を見直す (Issue #4316)

  dose_placement.py                  decide_dose_at_placement — オーダーを出す時点で、未成年は体重換算の用量、成人は腎機能による用量を決める (Issue #4340)
  _mar_thresholds.py                 MAR 生成の定数 (Issue #637, #4106, #4109)
  absolute_dose.py                   absolute_dose + body_surface_area + is_continuous_infusion + is_one_time_infusion — per-kg / per-m2 投与量の絶対量 (Issue #2750)、投与形態の判定 (Issue #3043)。target_auc + calvert_dose — 目標 AUC の用量の mg 量 (Issue #4292)
  dose_rounding.py                   rounded_mg — 計算した mg の用量を丸める刻み (Issue #5344)
  frequency.py                       is_as_needed_frequency + frequency_in_text + resolve_timing_repeat — 頻度ラベルの頻度と頓用 (PRN) の判定。simulator・narrative・FHIR アダプターが読む (Issue #4508)
  insulin_initiation.py              basal_insulin_start_dose — 体重換算の基礎インスリン開始量 (Issue #3462, #3450)
  entry_dose.py                      resolve_entry_dose — プロトコルの薬剤項目の用量。退院処方とケトアシドーシスの移行が共有 (Issue #4186)
  culture_guided_discharge.py        is_supported + reported_isolates + parenteral_days_left — 退院時の抗菌薬を入院中の感受性結果と照合する (Issue #5260; reference_data/culture_guided_discharge.yaml)
  antibiotic_step_down.py            meets_criteria + step_down_courses + step_down_orders + end_iv_course — 基準による注射から経口への抗菌薬の切り替え (Issue #4112、reference_data/antibiotic_step_down.yaml)
  archetype_antibiotic_course.py     responding_courses + end_course + archetype_changes_course — 経過の型が開始した点滴抗菌薬の、改善による終了と、型が抗菌薬を変える日に経口への切り替えを決めない判定 (Issue #4717, #4721、reference_data/archetype_antibiotic_course.yaml)
  step_down.py                       step_down_entry + link_step_down + step_down_days_left — `first_line` の項目が指定する院内の経口への切り替えと、その退院時の残り日数 (Issue #4113)。continue_parenteral_while_nil_by_mouth — 絶飲食の間の注射薬 (Issue #4466)
  dose_steps.py                      link_dose_steps + step_end_days + end_scheduled_steps — 入院中に段階的に投与する薬 (`first_line` エントリの `schedule`、ADR AD-73 の経過クロック。COPD 増悪の気管支拡張薬の減量、Issue #4048)
  prn_bronchodilator.py              is_bronchodilator_due — 頓用の短時間作用性気管支拡張薬の呼吸困難トリガー (Issue #4048)
  chemo_count_dose.py                化学療法の来院日の好中球・血小板数に従う投与量 (GemNabP; Issue #4665, #4689)
  source_control_course.py           手術入院の抗菌薬コースの長さ (ソースコントロール後の日数) と、その経口 step-down・退院時の継続 (Issue #4718)
  dose_range.py                      resolve_dose_ranges / resolve_protocol_dose_ranges — プロトコルの用量範囲を 1 つの用量にする (Issue #3265)
  pediatric_dose.py                  pediatric_order_name / redose_order_for_child / pediatric_dose_text — 小児投与量の体重換算 (Issue #2857, #3004); child_dosing / dose_orders_for_child — 未成年の入院時用量の基準になる年齢と入院時体重 (Issue #3999)
  route.py                           determine_route — 投与経路のヒューリスティック (Issue #2295, #3999)
  maintenance_iv_fluid.py            入院時の維持輸液オーダーの中止 (Issue #3409, #3999)
  crystalloid_course.py              AKI 晶質液の輸液負荷の終了 (Issue #4876)
  volume_gated_orders.py             体液過剰の間だけ出すプロトコル薬 (Issue #4887)
  permissive_hypertension.py         許容性高血圧オーダーの期間と降圧薬の保留 (Issue #3557, #3999)
  label_dose.py                      within_label — 国別の添付文書用量上限 (Issue #3012)
  dose_text.py                       StrengthVariant + parse_strength + rewrite_dose — 用量テキストの強度を名前付き変種で読む。強度パターンはここだけ (Issue #4507)。parse_dose_string と FHIR の MAR パーサが読む投与経路・相・投与期間 (Issue #4509)
  anticoagulant_reversal.py          anticoagulant_reversal_orders — 出血での入院時に保留した在宅抗凝固薬の中和 (Issue #4306)
  medication_course.py               medication_courses + running_order + has_placed_order — 1 入院のオーダーから見た薬剤の投与経過 (Issue #4187)
  audit.py                           AD-60 audit plug-in (per-module) — 7-check lift_firing_proof + basedon_coverage
  _lab_result_timing.py              STAT / routine / 夜勤 定数 (Issue #637)
  _imaging_result_timing.py          scheduling + reporting delay 定数 (Issue #637)
  _order_placement_timing.py         placement offset 定数 (Issue #637)
  _state_delay_thresholds.py         hospital-state delay 定数 (Issue #637)
  reference_data/
    medication_supersede.yaml        supersede.py が読む class 切替 + PRN marker (Issue #2615, #2983)
    insulin_initiation.yaml          基礎インスリン開始量 単位/kg (Issue #3462, #3450)
    dose_range_resolution.yaml       プロトコルの用量範囲のどちらの端を示すか (単位別、Issue #3265)
    pediatric_dosing.yaml            pediatric_dose.py が読む薬剤ごとの mg/kg・上限・最低年齢、輸液ごとの mL/kg、国別上書き、Holliday-Segar 帯、新生児の生後日数帯 (Issue #2857, #2977, #3012, #3004, #3082, #3063)
    dose_rounding.yaml               用量の帯ごとの丸めの刻み。dose_rounding.py が読む (Issue #5344)
    label_dose_limits.yaml           label_dose.py が読む国別の 1 回量・1 日回数・1 日最大量 (Issue #3012)
    anticoagulant_reversal.yaml      anticoagulant_reversal.py が読む中和薬クラス・PCC の INR 区分・アンデキサネットの用法 (Issue #4306)
    admission_order_sets.yaml        入院時オーダーセットのうち病棟ケアにあたる支持療法オーダーの種類 (Issue #3242)
    maintenance_iv_fluid.yaml        維持輸液オーダーの終了条件、maintenance_iv_fluid.py が読む (Issue #3409)
    crystalloid_course.yaml          AKI 晶質液の輸液負荷の長さと早期終了の条件、crystalloid_course.py が読む (Issue #4876)
    volume_gated_orders.yaml         ゲート名・オーダー時刻・コース終了の条件、volume_gated_orders.py が読む (Issue #4887)
    permissive_hypertension_hold.yaml  許容性高血圧の間、収縮期血圧が上限未満なら保留する降圧薬、permissive_hypertension.py が読む (Issue #3557)
    calvert_dosing.yaml              absolute_dose.calvert_dose が読む Calvert の式の定数と推算 GFR の上限 (Issue #4292)
    prn_bronchodilator_trigger.yaml  頓用の短時間作用型気管支拡張薬の呼吸窮迫トリガと最小投与間隔 (prn_bronchodilator.py が読む) (Issue #4048)
  SPEC.md                            order module の仕様 (実装どおり)
```

**`enricher.py` は存在しない** — 発注配置は encounter simulator が
imperative に呼び出す (`register_builtin_enrichers` 経由でない)。
例外は `discontinue_flip.py` と `supersede.py` (下記)。

## Enricher 配線

発注配置は enricher ではなく imperative に呼ばれる。
`discontinue_flip.enrich_discontinue_flip` は
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) に
`discontinue_flip` (stage `POST_ENCOUNTER`、order `91`、常時有効、
RNG を使わないため `ENRICHER_SEED_OFFSETS` entry なし) として、
`supersede.enrich_supersede_orders` は `supersede_orders` (stage
`POST_ENCOUNTER`、order `91` — 名前順で `discontinue_flip` の後 —
常時有効、RNG-free) として登録される。`audit.py` module は import 時に audit framework に
(`register_audit_module`) `order_service_request` の名前で登録される
— 3 番目の AD-60 per-module plug-in。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | `place_admission_orders` (内部で `supportive[]` を `classify_inpatient_supportive` で分類) + `place_imaging_orders` + `enrich_medication_order` を呼ぶ。 |
| Emergency encounter | [`clinosim/simulator/emergency.py`](../../simulator/emergency.py) | `treatment[]` に `classify_encounter_treatment`、`enrich_medication_order`、ED lab はその受診の RNG、小児の治療 / 退院処方用量に `pediatric_order_name`。 |
| Outpatient encounter | [`clinosim/simulator/outpatient.py`](../../simulator/outpatient.py) | `enrich_medication_order` (chemo `cycle_orders` 含む)。lab はその受診の RNG から引く。 |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | `place_daily_lab_orders` + `place_imaging_orders`、treatment / escalation 発注に `classify_encounter_treatment` / `classify_escalation_treatment`。 |
| Unknown-condition walkthrough | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | lab 結果に `calculate_result_time_from_state`。 |
| Lab pipeline | [`clinosim/simulator/lab_pipeline.py`](../../simulator/lab_pipeline.py) | observation engine を通して検体・ノイズ・技師を入院の RNG から引く。結果時刻に `calculate_result_time_from_state`。 |
| F4 memo replay | [`clinosim/simulator/_dispatch.py`](../../simulator/_dispatch.py) | cache-hit path で `replay_order_to_state`。 |
| Medication pipeline | [`clinosim/simulator/medication_pipeline.py`](../../simulator/medication_pipeline.py) | `enrich_medication_order` + `parse_dose_string` で MedicationRequest / MedicationAdministration 入力を構築。 |
| FHIR ServiceRequest / DiagnosticReport builder | [`labs/service_request.py`](../output/fhir_r4/labs/service_request.py), [`labs/diagnostic_report.py`](../output/fhir_r4/labs/diagnostic_report.py) | `load_panel_definitions()` と各 Order の `panel_key` を読む。SR builder は `audit.py` が cross-verify する `SR_ID_PREFIX` / `PLACER_ORDER_NUMBER_SYSTEM` 定数を所有。 |

## テスト

```bash
pytest tests/unit -k "order or panel_grouping or treatment_classifier" -q
pytest tests/integration -k "order or lab_pipeline" -q
clinosim audit run -d <cohort_dir> --module order_service_request   # AD-60 axis 実行
```

`audit run --module order_service_request` が [`audit.py`](audit.py) docstring 記載の
7 `lift_firing_proof` equality check + `basedon_coverage`
clinical-axis gate を exercise する。green audit run が本モジュールの
load-bearing 検証。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
