# facility — 病院施設の定義と運用状態

## 目的
シミュレートする病院と、その時間変化する運用状態を記述する。モジュールは 2 つの部分からなる。1 つは病院コンフィグ (診療科、病棟、病床、設備数、シフト別の人員、処理時間) で、`clinosim/config/hospital_*.yaml` のデータとして置かれ、`HospitalConfig` が検証する。もう 1 つは `HospitalState` で、コンフィグと時刻から検査・画像・手術室の待ち時間を求める決定的な待ち行列モデルである。すべての臨床活動の施設としての背景はここから来る。

ファイル構成、公開 API、利用側は [`README.ja.md`](README.ja.md) に一覧がある。

## 入力
- 病院コンフィグのファイル。既定の `clinosim/config/hospital_operations.yaml`、または `clinosim simulate --hospital-config PATH` で渡す任意のファイル。どちらも読み込み時に `HospitalConfig` (`hospital_config.py`) で検証される。
- 遅延計算には、時刻、オーダーの資源 (`lab`、`ct`、`mri`、`xray`、`ultrasound`、`or`)、緊急度 (`stat` かそれ以外) を渡す。

## 出力
- 検証済みの dict としてのコンフィグ (既定ファイルは `load_hospital_operations()`)。シミュレータ、スタッフ名簿の生成、外来診療科の解決、FHIR の施設出力が読む。
- `HospitalState.calculate_delay(...)`: 遅延 (分)。

## 依存
- 他の `clinosim.modules.*` には依存しない。`clinosim.datafiles.load_validated_yaml` と `_hospital_state_thresholds.py` の名前付き定数を使う。

## 内部設計

```
modules/facility/
├── SPEC.md / SPEC.ja.md
├── README.md / README.ja.md
├── __init__.py                       ← 空
├── hospital_config.py                ← HospitalConfig (YAML の型付き検証モデル)
├── hospital_state.py                 ← HospitalState、delay_cap_minutes()、load_hospital_operations()
└── _hospital_state_thresholds.py     ← シフトと待ち行列の名前付き定数

clinosim/config/
├── hospital_small.yaml               ← hospital_scale: small
├── hospital_operations.yaml          ← hospital_scale: medium (既定)
└── hospital_large.yaml               ← hospital_scale: large
```

規模ごとに国に依存しないファイルが 1 つある。国によって変わるのは、medium のファイルの `recommended_population` (国コードから住民数への対応) だけで、病院自体は変わらない。

---

## 確定仕様

### 1. 病院コンフィグ (`HospitalConfig`)

すべての階層で未知のキーを拒否する。必須キーは `available_departments`、`department_rollup`、`wards`、`ward_capacity`、`resource_capacity`。それ以外のキーはモデル上は任意で (読む側がフォールバックを持つ)、同梱の 3 ファイルはすべて設定している。

| キー | 意味 |
|---|---|
| `hospital_scale` | `small` / `medium` / `large`。スタッフ名簿の規模を決める。`SimulatorConfig.hospital_scale` より優先される |
| `recommended_population` | 医療圏の住民数。整数、または国コードから整数への対応 (`default` を持つ)。`-p` がないときの人口規模 |
| `imaging.wado_base_url` | 生成する画像 Endpoint リソースに書く基底の Web アドレス |
| `available_departments` | 病院が運営する診療科 |
| `departments_without_physicians` | 独自の医師を持たない診療科 (コメディカル、放射線科、健診) |
| `department_rollup` | 病院が運営しない専門科から、それを担当する診療科への対応 |
| `wards` | 診療科から病棟 ID のリストへ。`ER`、`OPD`、`OPD-*` は病床のない外来の区域 |
| `ward_capacity` | 入院病棟ごとの病床数 |
| `resource_capacity` | `lab_analyzers`、`ct_scanners`、`mri_scanners`、`xray_rooms`、`ultrasound_rooms`、`operating_rooms` の台数・室数と、病床 `ed_beds`、`inpatient_beds`、`perinatal_beds` |
| `staffing` | シフト (`day`、`evening`、`night`: `hours`、`lab_staff`、`radiology_staff`、`nursing_staff`、`pharmacy_staff`、`or_staff`) ごとの人員の充足率 (0.0〜1.0) と `weekend_modifier` |
| `daily_patterns` | 名前付きの混雑時間帯。`hours` の窓かつ/または `weekday`、および `*_queue_delta`、`bed_occupancy_delta`、`ed_crowding_delta` |
| `base_processing_time` | 待ちなし・人員充足時のオーダー 1 件の分数。キーは `<resource>` か `<resource>_stat` / `<resource>_routine` |
| `reporting_time` | 放射線科医が画像を読影して報告する分数 (`stat`、`routine`) |
| `delay_limits` | 資源ごとの `max_load_factor` と `max_delay_minutes.{stat,routine}` |
| `perinatal_wards` | 分娩の経路が入院させる `maternity` と `nursery` の病棟 |

読み込み時に検査するキー間の規則: `wards` の診療科はすべて `available_departments` にある。`wards` の入院病棟 (`ER`、`OPD`、`OPD-*` でないもの) は `ward_capacity` のキーと過不足なく一致する。`ward_capacity` の合計は `inpatient_beds + perinatal_beds` に等しい。`perinatal_wards` の各病棟には病床数がある。`department_rollup` の対応先はすべて `available_departments` にある。

### 2. 同梱の 3 病院

病床は `inpatient_beds` と `perinatal_beds` (産科病床と新生児室の収容数。一般病棟の占有とは別に数える) の和。

- small: 10 + 8 床。検査機器 1 台、X 線室 1、超音波室 1、手術室 1、CT・MRI なし。救急病床 3。診療科は内科、救急、プライマリケア、産婦人科、放射線科、健診。一般病棟 1 つと産科病棟・新生児室。`recommended_population` は 12000。
- medium (既定): 50 + 12 床。検査機器 2 台、CT 1、MRI なし、X 線室 2、超音波室 1、手術室 2。救急病床 8。診療科 14 (内科、循環器内科、消化器内科、外科、整形外科、救急、プライマリケア、リハビリテーション科、栄養管理科、医療社会事業科、腫瘍内科、産婦人科、放射線科、健診センター)。一般病棟 6 つと産科病棟・新生児室。`recommended_population` は US 40000、JP 10000、`default` 40000。
- large: 200 + 36 床。検査機器 5 台、CT 2、MRI 1、X 線室 3、超音波室 2、手術室 4。救急病床 20。診療科 19 (呼吸器内科、脳神経内科、腎臓内科、脳神経外科、精神科を独立の診療科として持つ)。一般病棟 11 と産科病棟・新生児室。`recommended_population` は 50000。

人員の充足率、処理時間、`daily_patterns` もファイルごとに異なる。値はコメントとともに YAML にある。

### 3. シフトと週末の人員 (`HospitalState.update_for_time`)

シフトはタイムスタンプの時刻で決まる。`8 <= hour < 16` が日勤、`hour >= 16` が準夜、それ以外が夜勤 (`SHIFT_DAY_START_HOUR`、`SHIFT_DAY_END_HOUR_EXCLUSIVE`、`SHIFT_EVENING_START_HOUR`)。そのシフトの `lab_staff`、`radiology_staff`、`nursing_staff`、`pharmacy_staff`、`or_staff` が状態の人員水準になり、欠けている項目は `_hospital_state_thresholds.py` のフォールバック (検査 0.5、放射線 0.5、看護 0.5、薬剤 0.0、手術室 0.1) を取る。土曜と日曜 (`weekday() >= 5`) は、検査・放射線・薬剤・手術室の水準に `staffing.weekend_modifier` (フォールバック 0.6) を掛ける。看護には掛けない。YAML のシフトの `hours` キーは時間帯の説明であり、コードは上記の定数を使う。

### 4. 待ち行列の利用率

資源ごとに `[0, 0.95]` の待ち行列値 (`DELAY_QUEUE_UTILIZATION_FLOOR`、`DELAY_QUEUE_UTILIZATION_CEILING`) があり、`update_for_time` のたびに、資源の基準値 (データクラスの既定値: 検査 0.1、CT 0.1、MRI 0.1、X 線 0.05、超音波 0.05、手術室 0.1) と、進行中の作業と、その時刻に有効な `daily_patterns` すべての `*_queue_delta` の和として再計算される。パターンが有効なのは、時刻が `hours` の窓 (`[start, end)`。`end <= start` なら日付をまたぐ) の中にあり、`weekday` があればそれと曜日が一致するときである。delta は更新のたびに再計算され、累積しない。

`add_to_queue(resource, hospital_ops, until)` は、進行中の作業を `1 / capacity` (capacity は `resource_capacity` のその資源の値。フォールバック 5) だけ、完了時刻 `until` まで加える (既定は、状態のタイムスタンプからの通常の基本処理時間)。`update_for_time` は完了時刻を過ぎた作業を解放し、`release_from_queue` は 1 単位をすぐに解放する。

`bed_occupancy` (既定 0.7) と `ed_crowding` (既定 0.3) は単なる水準である。パターンの `bed_occupancy_delta` と `ed_crowding_delta` は更新のたびに入れ替えられる。コホート実行では、ディスパッチャが入院と退院のたびに `bed_occupancy` を `1 / inpatient_beds` ずつ動かし、値は進行ログに書かれる。どちらの水準も遅延の計算には使われない。

### 5. 遅延の式 (`calculate_delay`)

資源と緊急度に対して:

1. `base` は、`base_processing_time[<resource>_stat]` (stat) または `[<resource>_routine]` (それ以外)、なければ `base_processing_time[<resource>]`、それもなければフォールバックの 20 分 (stat) / 45 分 (通常)。
2. `utilization` は資源の待ち行列値を `[0, 0.95]` に収めたもの。`congestion_factor = 1 / max(0.05, 1 - utilization)` で、上限は 5。
3. `staff` は、CT・MRI・X 線・超音波では `radiology_staff`、検査では `lab_staff`、手術室では `or_staff`。`staff_factor = 1 / max(0.1, staff)` で、上限は 4。
4. 画像のみ、`reporting` は `reporting_time.stat` または `.routine` (フォールバック 15 / 120 分) に `staff_factor` を掛けた値。ほかの資源では 0。
5. `delay = base * congestion_factor * staff_factor + reporting`。`delay_limits.<resource>.max_load_factor` があれば、先に積 `congestion_factor * staff_factor` をその値で頭打ちにする。
6. 遅延は、`delay_limits.<resource>.max_delay_minutes.stat` または `.routine` があればそれで頭打ちにし (`delay_cap_minutes` が読む)、なければ 240 分 (stat) / 720 分 (通常) で頭打ちにする。

同梱ファイルが `delay_limits` を置くのは `lab` だけで、`max_load_factor` は 1.5、`max_delay_minutes` は 60 (stat) / 120 (通常)。値は YAML に引用した、公表されている検査所要時間のベンチマークに合わせてある。

### 6. コンフィグの利用側

- シミュレータ (`simulator/engine.py`、`_setup.py`) がファイルを読み、実行ごとに `HospitalState` を 1 つ作り、`hospital_scale` からスタッフ名簿の規模を、`recommended_population` から人口を決める。
- スタッフ名簿の生成 (`modules/staff/engine.py`) は、`available_departments`、`wards`、`departments_without_physicians` から、診療科ごとの医師と入院病棟ごとの看護師を作る。
- `simulator/hospital_ops.py` は、専門科を病院にある診療科へ解決し (その診療科自身、なければ `department_rollup`、なければ内科)、`wards` から病棟を選ぶ。外来の経過観察は `simulator/outpatient_dept.py` が同様に行う。
- オーダーの結果時刻 (`modules/order/engine.py`) は `update_for_time`、`calculate_delay`、`add_to_queue` を呼ぶ。
- FHIR の施設出力 (`modules/output/fhir_r4/encounters/facility.py`) は、診療科・病棟・収容数から Organization と Location を出力し、画像 Endpoint は `imaging.wado_base_url` を使う。

## 未実装

以前の草稿の仕様書は、もっと大きな施設モデルを記述していた。次のものは、コードにもコンフィグにも存在しない。

- 国・規模ごとのテンプレートファイルから範囲内の乱数で作る `HospitalProfile` 型と、スタッフモジュールへ渡す `StaffRequirements` のヒント (病院は固定の YAML ファイルであり、名簿の生成がそれを直接読む)。
- 規模ごとの病床数の範囲と医療圏の区分、および 3 つの YAML にあるもの以外の診療科別の医師・病床の表。
- 台あたりの処理能力、定期保守、計画外停止を持つ診断機器の台帳。あるのは `resource_capacity` の台数だけ。
- 規模別の検査室の能力 (院内対外注のメニュー、バッチのスケジュール、血液バンク、微生物・病理の所要時間)。検査室は 1 つの資源で、上記の遅延の式に従う。
- ベッドサイドや POCT の機器データ (`DeviceReading`、`DEVICE_ARTIFACT_RATES`、機器か手入力かの規則)。シミュレータが置く ICU の機器は [`device`](../device/README.ja.md) のものである。
- あふれ先の診療科への病床割り当て、廊下のベッド、入院待ち、隔離病床、ユニット種別ごとの稼働率の目標。
- このモジュール内での、国・曜日ごとの外来診療スケジュール (診療所の休診日はロケールの `clinic_calendar.yaml` にある)。

## 設計メモ
- 病院の規模と同梱ファイルは、データに最も効くレバーである。同じ疾患でも、10 床の病院と 200 床の病院では、待ち時間、診療科、スタッフが異なる。
- 待ち行列モデルは乱数を引かない。同じ順序で呼べば同じ値を返す。オーダーモジュールが、遅延の上に独自のゆらぎを足す。
- モデルのすべての数値は `_hospital_state_thresholds.py` の名前付き定数なので、上の式を値までたどれる。
