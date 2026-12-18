# encounter — エンカウンター種別、状態プロトコル、時刻の基本処理

## 目的
あらゆる種別のエンカウンターに共通するものを持つ。エンカウンターの種別と状態の語彙、安定したエンカウンター ID、短時間の救急・外来の状態プロトコルのレジストリ、入院の退院時転帰、時刻つき項目をエンカウンターの期間内に置く処理、エンカウンターの終了後に許される項目の表である。エンカウンターの流れ (来院、検査、入院の日次ループ、退院) 自体は `clinosim/simulator/` でシミュレートされる ([`README.ja.md`](../../simulator/README.ja.md))。すべてのエンカウンターが従う規則 (エンカウンターの開閉の方法を 1 つにすること、エクスポート時のスナップショット、レコードの不変条件) は [`encounter-lifecycle-and-export-spec.ja.md`](../../../docs/design-guides/encounter-lifecycle-and-export-spec.ja.md) にある。このモジュールのファイル構成、公開 API、利用側は [`README.ja.md`](README.ja.md) にある。

## 入力
- エンカウンター ID のために、患者 ID、入院時刻、主訴、診療科、受診番号。
- 状態プロトコル (`reference_data/<condition_id>.yaml`) のために、状態の ID。
- 退院時転帰のために、終了した入院のエンカウンター (と、院内で死亡したかどうか)。
- 時刻の配置のために、時刻と `EncounterWindow`。

## 出力
- `create_inpatient_encounter` が作る `Encounter` (`clinosim/types/encounter.py`)。残りのフィールドはシミュレータが埋める。
- 検証済みの状態プロトコル (dict)。
- 入院の退院時転帰のキー、期間内に置いた時刻、時間的許容の表。

## 依存
- `clinosim.types.encounter` (`Encounter`、`EncounterStatus`、`EncounterType`)、`pydantic`、`yaml`、`clinosim.datafiles`、`clinosim.fired_counters`。プロトコルの項目の検証 (投与経路の語彙、手技コード、検査名) のために、`clinosim.codes`、`clinosim.locale.loader`、`clinosim.modules.observation.engine` を遅延 import する。

## 内部設計

```
modules/encounter/
├── SPEC.md / SPEC.ja.md
├── README.md / README.ja.md
├── __init__.py                     ← 時間的許容の表と参照 ID のヘルパー
├── engine.py                       ← create_inpatient_encounter、日次サイクルの骨組み
├── protocol.py                     ← EncounterConditionProtocol とローダー
├── timing.py                       ← EncounterWindow、place_in_window
├── discharge_outcome.py            ← discharge_outcome
├── temporal_allowances.py          ← 許容の表のモデルとローダー
├── reference_ids.py                ← known_condition_ids、encounter_yaml_path
└── reference_data/
    ├── <condition_id>.yaml         ← 状態プロトコル 47 件
    └── rules/temporal_allowances.yaml
```

---

## 確定仕様

### 1. エンカウンターの種別と状態

`EncounterType` のメンバーは `outpatient`、`emergency`、`inpatient`、`icu`、`day_surgery`、`rehab_inpatient`、`prenatal_visit`、`delivery`、`nicu`、`checkup`。`EncounterStatus` は `planned`、`in_progress`、`completed`、`cancelled`。シミュレータが作るエンカウンターは 4 種類である。

- `inpatient`: 入院 (既知の疾患、原因不明の状態、混合の入院、分娩、新生児の出生時の入院)。ICU への入室、転入、一般病棟への退室は、独立したエンカウンターではなく、入院エンカウンターの中 (その入院の ICU 転入・退室の項目) に記録される。
- `emergency`: 入院に至らない救急受診 (`encounter_type` が `emergency` の救急の状態プロトコル)。救急経由で入院した場合は 1 つの入院エンカウンターで、救急医がそこに記録される。
- `outpatient`: 予定・経過観察の受診、妊婦健診と産後の受診、スクリーニング、透析、リハビリ、化学療法の受診、および `encounter_type` が `outpatient` の救急の状態プロトコル。
- `checkup`: 日本の健康診断。`health_checkup` モジュールが有効で、国が JP のときだけ作られる。

`icu`、`day_surgery`、`rehab_inpatient`、`prenatal_visit`、`delivery`、`nicu` は enum にあるが、その種別のエンカウンターを作るコードはない (分娩は入院、中絶は外来の受診で、どちらも `clinosim/locale/shared/perinatal.yaml` で設定する)。`clinosim/types/encounter.py` の `TIME_RESOLUTION` は種別ごとの時間刻みを与える (外来・妊婦健診・健診はスナップショット、救急と日帰り手術は 30 分、入院は 1 時間、ICU と NICU は 15 分、分娩は 5 分、リハビリは 1 日)。`Encounter` は作成時にこれを `time_resolution` に写すが、これを読むループはない。

### 2. エンカウンター ID

`create_inpatient_encounter(patient_id, admission_datetime, chief_complaint, department_id, visit_number)` は、種別 `inpatient`、状態 `in_progress`、時間刻み 1 時間、担当医なしの `Encounter` を返す。ID は `ENC-<patient_id>-<n>` と `EP-<patient_id>-<n>` (同じ 12 桁の `n`)、疾患イベントは `DE-<patient_id>-001`。接尾辞 `n` は、`patient_id|入院時刻 (ISO)|主訴|診療科|受診番号` の SHA-256 の先頭 6 バイトを整数にして 10^12 で割った余りである。そのエンカウンター自身の素性だけで決まるので、スナップショット日だけが異なる 2 回の実行や、先に作られた他のエンカウンターの数が違う実行でも、同じ ID になる。ID が一意であればよいのは、1 人の患者の中だけである。シミュレータは、入院と同じ型で作るすべてのエンカウンター (救急受診と周産期の受診も含む) にこの関数を使い、そのあとで種別、状態、ほかのフィールドを設定する。

### 3. 日次サイクルの骨組み (シミュレータは使っていない)

`generate_daily_cycle(encounter, day_number)` は、固定の時刻の `DailyCycleEvent` を 7 つ返す (06:00 朝のバイタル、06:30 朝の採血、09:00 回診、14:00 午後のバイタル、18:00 夕のバイタル、18:30 夕の投薬、22:00 夜間の確認)。`generate_encounter_timeline(encounter, total_days)` は、これに `admission` (入院時刻)、`admission_assessment` (+30 分)、`admission_orders` (+1 時間)、0〜`total_days - 1` 日目の日次サイクル (入院時刻より前のイベントは除く)、`total_days` 日目の `discharge_decision` (10:00) と `discharge` (14:00) を加え、時刻順に並べる。どちらも乱数を引かない。定義され export されているが、シミュレータのコードは呼んでいない。入院の日ごとのループは `clinosim/simulator/daily_loop.py` で、その時刻はシミュレータのバイタルのスケジュール、検査とオーダーの時刻の定数から来る。

### 4. 状態プロトコル (`protocol.py`)

`reference_data/<condition_id>.yaml` が、短時間の救急・外来の状態ごとに 1 つのプロトコルを持つ。47 ファイルで、`encounter_type: emergency` が 35、`outpatient` が 12 (外来にはスクリーニングと予定受診のプロトコルを含む)。`EncounterConditionProtocol` は `condition_id`、`chief_complaint` (文字列または `{en, ja}` の対応)、`encounter_type`、`department`、そして `icd10_code` と `diagnosis_variants` (受診ごとに変わる診断の、国別の重み付きコード。`site` と SNOMED CT の部位を持てる) のうちちょうど 1 つを必須とする。受け付けるほかのキーはすべて宣言されており、未知のキーは検証に失敗する (`extra="forbid"`)。宣言されているグループは次のとおり。

- 救急の抽選: `probability` (基準の重み。既定 0.05)、`min_age` / `max_age`、`age_distribution`、月ごとの倍率 `seasonal`、`severity_distribution`、`requires_chronic_prefix`、`triage_level_min` / `triage_level_max`、`triage_temperature_c`、新生児のフィールド (`min_age_days`、`max_age_days`、`incidence_per_1000_births`、`procedures_by_age_days`)、`admitted_with_inpatient_unit`。
- 受診の内容: `ed_stay_hours`、`initial_state_impact`、`acid_base_type`、`workup` (`probability`、重症度別の異常率、国と部位の絞り込み、`required_if` の危険徴候をもつ検査と画像)、`treatment`、`discharge_prescriptions` (それぞれ用量つき)、`disposition` と `disposition_by_severity`、`by_chronic_prefix`。
- 退院時の文面: `discharge_instructions`、`follow_up`、`follow_up_by_closure`。
- 予定の受診: `screening_schedule`、`screening_labs`、`procedures`、`recurring_schedule`、`condition_schedule`、`preadmission_schedule`、`scheduled_after`。
- ノート: `narrative` (`EncounterNarrativeSpec`: 外来 SOAP、救急ノート、救急トリアージのテンプレート)。

`planned:` ブロックは、まだモデル化していない挙動のために書かれたデータを持つ。ローダーはファイルを検証してこのブロックを除いて返すので、どの生成器も読まない。

`load_encounter_condition(condition_id)` (64 件までキャッシュ) は 1 ファイルを検証し、`route:` の値をすべて共通の投与経路の語彙 (`clinosim/codes/route.py`) と照合する。`load_all_encounter_conditions()` (キャッシュ) は全ファイルに同じことを行い、失敗したときは問題のファイル名を示す。`known_condition_ids()` は何も読み込まずにファイル名から ID を一覧する。プロトコルの一部を読むヘルパーは `screening_schedule`、`recurring_schedule`、`condition_schedule`、`preadmission_schedule`、`scheduled_after`、`protocol_min_age`、`discharge_instructions_for_age`、`visit_follow_up`、`ordered_treatment_names`、`study_in_country`、`study_in_site`、`imaging_red_flag`。

### 5. 退院時転帰 (`discharge_outcome`)

`discharge_outcome(encounter, deceased=...)` は、終了した入院の転帰を、日本の DPC の様式にあわせて返す。値は `improved`、`remission`、`unchanged`、`worsened`、`death_from_condition`、`death_other`、`other` のいずれか。`clinosim/locale/shared/discharge_outcomes.yaml` の順序つきの規則 (規則は `deceased`、入院時診断の接頭辞、退院先、経過のアーキタイプ、施設退院が記録から決まったかどうかで一致する) を順に調べ、最初に一致したものを返す。最後の規則は無条件の既定値 (`improved`)。FHIR の Encounter 出力は、これを各国の `code_mapping_discharge_disposition.yaml` でコード化する。

### 6. 期間内への配置 (`timing.py`)

`EncounterWindow(start, end=None)` はエンカウンターの期間である (`end` が `None` なら開いたまま)。`place_in_window(when, window, policy="clamp")` は、`when` を期間内に収めて返す。開始より前の時刻は開始に、閉じた終了より後の時刻は終了になり、動かした時刻は発火カウンター `encounter.window.clamped` に数える。時刻は抽選 (基準時刻に正規分布のずれを足す) のあとで置くので、乱数ストリームは変わらない。方式は `clamp` だけで、ほかを指定すると `ValueError`。呼び出し元は、救急の検査・画像・治療のオーダー (期間の開始は来院時刻)、入院時の検査オーダー (救急経由の入院は救急の来院時刻、それ以外は入院時刻)、混合の入院の併存疾患のオーダーである。

### 7. 時間的許容

`reference_data/rules/temporal_allowances.yaml` は、エンカウンターの終了後になってもよい時刻つき項目の種別を挙げる。各行は `item_class` (`TIMED_ITEM_CLASSES` のどれか、または `document.<task>`)、`after_end_hours` (0 より大きい)、`basis` (シミュレータ自身の挙動なら `modelling`、出典を引くなら `source`)、`reason`、任意の `source` と `encounter_types` を持つ。一覧にない種別には許容がない。この表を読むのは `tests/invariants/` のレコードの不変条件で、生成には使わない。`reference_data/` 直下の `*.yaml` はすべて状態プロトコルとして読み込まれるので、表はサブディレクトリに置いてある。

### 8. 退院可能の判定 (シミュレータ側)

参考として、入院の状態に基づく退院の判定は `simulator/discharge_gate.py::_check_discharge_ready` にある。炎症レベルが `inflammation_max` 未満、灌流が `perfusion_min` 超、腎機能が `renal_min` 超、体液の状態の絶対値が `volume_abs_max` 未満、pH の状態の絶対値が `ph_abs_max` 未満、貧血が輸血の閾値未満で、状態が自宅に帰れる安全な範囲にあれば退院可能となる。閾値は国ごとに `clinosim/locale/<cc>/care_practice.yaml` にあり、JP は 0.05 / 0.8 / 0.6 / 0.2 / 0.15 (より厳しく、日本の在院を長くする)、US は 0.10 / 0.7 / 0.5 / 0.3 / 0.2。状態によらず患者を留める理由 (血管作動薬の使用、未解決の AKI や発熱、人工呼吸、コントロールされていない心室レート) は `modules/clinical_course/discharge_criteria.py` の基準である。

## 未実装

以前の草稿の仕様書は、もっと大きなエンカウンターのモジュールを記述していた。次のものは存在しない。

- `DiseaseEvent`、`HospitalProfile`、`EncounterEvent`、`EncounterTransition`、`DocumentationRequirement`、`ConsentRecord`、`LLMClinicalContext` の型、およびこのモジュールが進める状態機械 (流れはシミュレータにある。草稿の疑似コードの `staff.assign_*`、`nursing.*`、`order.place_*` の呼び出しは関数名ではない)。
- 独自の状態機械と時間刻みをもつ、ICU、日帰り手術、リハビリ入院、妊婦健診、分娩、NICU のエンカウンター種別 (§1 を参照)。
- `CHRONIC_MANAGEMENT_VISIT`、`PRENATAL_CHECKUP`、`SEASONAL_ALLERGY_FLARE` などのライフイベントが駆動するエンカウンターの種別と流れ。
- 遷移ごとの分布と夜間・週末の補正を持つ時間モデル (`StateTransitionTiming`)。
- 同意記録 (`admission_general`、`informed_consent_procedure`、`blood_transfusion`、`restraint_consent` など)。
- モード 2 の資源制約つきのエンカウンター (稼働率による病床割り当て、救急の待ち時間の患者数による変化)。
- 社会的な遅れの規則を持つ、患者ごとの関数としての国別退院基準の設計 (実装されているのは §8 の判定)。
- エンカウンターのモジュール内での LLM 呼び出し (文書はナラティブのパスが書く。[`llm_service`](../llm_service/SPEC.ja.md) を参照)。

## 設計メモ
- エンカウンター ID はそのエンカウンター自身の素性の関数にしてあるので、スナップショット日だけが違う実行や、無関係なエンカウンターの数が違う実行でも ID が一致する。
- 時刻の配置は抽選のあとで行うので、clamp が乱数ストリームを変えることはない。
- 状態プロトコルはデータである。救急または外来の新しい状態は、モデルを通る新しい YAML ファイルを足すだけで、コードの変更は要らない。全プロトコルを対象とするガードテストが、検査名、治療の量、用量、プレースホルダを検査する。
