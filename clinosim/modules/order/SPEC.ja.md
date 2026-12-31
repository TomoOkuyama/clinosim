# order — オーダーのライフサイクル管理

> 実装済みの API・ファイル・呼び出し元は [`README.ja.md`](README.ja.md) にあります。このページは振る舞いを定めます。設計したが未実装の設定は末尾の「未実装」にまとめています。

## 目的
疾患プロトコルと encounter から入院の臨床オーダー (検査・画像・薬剤・支持療法) を作り、各オーダーに時刻と結果時刻を与え、何を投与し、止め、置き換えるかを決める薬剤オーダーの規則を持つ。用量文の解析、発注時の腎機能・小児の用量、MAR のスケジュール、中止マーカー、置換、持ち帰り処方の締めである。

## 入力
- 疾患プロトコル (`DiseaseProtocol` の `order_protocols`・`drugs`・`imaging_orders`)、国、患者の年齢と体重、入院時刻。ED 経由の入院では ED の期間
- 結果時刻のための病院の運営状態 (`facility.HospitalState`) と病院運営設定
- 呼び出し側が渡す、その入院の `numpy` 乱数

## 出力
- `Order` (`clinosim/types/encounter.py`): 種別・緊急度・状態・発注時刻・用量・経路・頻度・`prior_order_id`・`stops_order_id`・`stop_reason`・`order_set` など
- 検査・画像オーダーの結果時刻 (`calculate_result_time_from_state`)
- `MedicationAdministration` の記録 (`mar.generate_mar`、`placed_order_mar`)
- 入院後の状態変更 (`discontinue_flip`、`supersede`)

## 依存
- `facility` (病院の状態と遅延の上限)、`observation` (パネル定義・検査名・参照データ)、`imaging` (モダリティ・部位)、`drug_safety` (発注した薬剤の判定)、`renal` (腎機能別の用量区分)、`staff` (投与の看護師)、`clinosim.codes` (薬剤の同一性)、`disease` (プロトコルと `first_line` の選択値)
- 呼び出し元は encounter の simulator と daily loop (`clinosim/simulator/`)。このモジュール独自の enricher はなく、POST_ENCOUNTER の `discontinue_flip` と `supersede_orders` の 2 つがあるのみ。

## 仕様

### オーダーの種別と状態
`OrderType` は 8 値: `lab`・`imaging`・`medication`・`procedure`・`consultation`・`diet`・`therapy`・`infection_control`。支持療法・治療の行は `treatment_classifier.py` (唯一のキーワード表) により `medication`・`procedure`・`therapy` に振り分ける。`OrderStatus` は 7 値: `placed`・`accepted`・`in_progress`・`resulted`・`reviewed`・`cancelled`・`stopped`。オーダーに遷移ごとのライフサイクル (採取・処理・調剤など) はない。オーダーは発注時刻、検査・画像では結果時刻、最終状態を持ち、薬剤オーダーは MAR (後述) で投与される。

### オーダーの発注
- `place_admission_orders` は `order_protocols.admission_orders` (`labs`・`imaging`・`supportive`) と国別のプロトコルの `drugs` ブロックを読み、入院時オーダーを返す。検査の一覧はパネルにまとめ (`panel_grouping.classify_lab_specs`、優先順 `ABG, CBC, BMP, LFT, Lipid, Coag, UA, Checkup`。単独の検査はそれ自身で 1 オーダー)、薬剤の項目は 1 オーダー (または 1 回だけの負荷量オーダーとそれを置き換える維持オーダー、あるいはボーラスと持続投与) になり、支持療法の行は薬剤の節を指すだけのものを除いてオーダーになり、すべてのオーダーが `order_set` (`admission_initial` か `admission_care`) を持つ。各オーダーは入院時刻に、`_order_placement_timing.py` から抽出した発注のずれを加えた時刻で書く (検査 5 分、薬剤 30、画像 20、支持療法 45。標準偏差は 3・10・8・15)。ED 経由の入院では、最初の精査は ED の期間内に発注する。
- `place_daily_lab_orders` は入院日ごとに `daily_monitoring.labs` を読む。`probability` が 1 未満の項目は抽出し、`every_3_days` は 3 日ごと、`daily` の項目は、`modifier x lab_frequency_multiplier` が 1 未満のとき確率 `1 - その積` でその日を省く (`japan_modifier` は項目ごとの任意のキーで既定 1、`lab_frequency_multiplier` は `clinosim/config/<country>.yaml` の国別の値で、日本 1.3、米国 0.8)。
- `place_imaging_orders` はプロトコルの `imaging_orders` (`day`・`only_if_severity` を持つ構造化項目) を発注し、画像オーダー連鎖の唯一の入口である。
- drug-safety のゲート (`drug_safety`) は、発注した薬剤オーダーに呼び出し側 (`simulator/medication_pipeline.py::apply_drug_safety_gate_to_orders`) が適用する。このモジュールでは適用しない。

### 結果時刻
病院の状態がないとき (`calculate_result_time_from_state` はこれに戻る):
- 検査 (`calculate_lab_result_time`): 基本の遅延は正規分布で、`stat` は 45 分 (SD 15)、それ以外は 120 分 (SD 30)。週末は 1.5 倍 (`stat` でなければさらに 1.3 倍)。確率 0.15 で指数分布の追加遅延 (平均 30 分)。夕方 (17:00-22:00) は 1.2 倍。15 分を下回らない。夜間 (22:00-06:00) に採取した定時オーダーは朝の 06:30 の検査枠を待ち、その 90 分 (SD 30) 後に結果が出る。`stat` は繰り延べず、ED 入院の ED 相で採取した検体 (`ed_collected`) も繰り延べない。遅延は `lab_result_time` が病院運営設定の上限 (`delay_limits.lab.max_delay_minutes`) で抑える。これは二つの検査モデルに共通の規則である。
- 画像 (`calculate_imaging_result_time`): 緊急度とモダリティによる予約の遅延 (`stat` の CT/MRI 60 分 SD 20、`stat` のその他 30 分 SD 10、定時 MRI 24 時間 SD 8 時間、定時 CT 4 時間 SD 2 時間、定時の心エコー・超音波 3 時間 SD 1 時間、定時のその他 60 分 SD 30)。週末は 1.5 倍で、定時 MRI はさらに 24 時間後ろへ。夜間の定時オーダーは 06:00 を待つ。これに読影の遅延 (`stat` 30 分 SD 10、定時 4 時間 SD 2 時間) を加え、合計で 15 分を下回らない。
病院の状態があるとき (通常はこちら。`HospitalState` は実行ごとに作る): 遅延は `facility.HospitalState.calculate_delay(resource, urgency, hospital_ops)` (資源の基本処理時間を、1 から待ち行列の利用率を引いた値とスタッフ配置で割り、資源の `delay_limits` で抑えた値) に `1 + N(0, 0.2)` を掛け、10 分以上とし、上限で抑え、定時検査は単独モデルと同様に朝の検査枠へ繰り延べる。資源は結果時刻まで使用中のままになる。`order_resource_type` はオーダーを `lab`・`ct`・`mri`・`xray`・`ultrasound` に対応づける。薬剤・食事などのオーダーは資源を持たず、結果のずれは 5 分。`replay_order_to_state` は、キャッシュされた入院のオーダーの待ち行列への影響を再現する。時間の定数はすべて `_lab_result_timing.py`・`_imaging_result_timing.py`・`_order_placement_timing.py`・`_state_delay_thresholds.py` にある。

### 薬剤オーダー
- `enrich_medication_order` / `parse_dose_string` は自由記述の用量から用量・単位・経路・頻度を読む。エンジンが解決できない間隔の語句は、毎日として扱わずに例外にする。`protocol_medication_orders` はプロトコルの薬剤項目からオーダーを作る。用量の範囲はプロトコル読み込み時に一度だけ解決し (`dose_range.py`)、体重・体表面積ベースの量は `absolute_dose.py` が計算する。
- 用量はオーダーの発注時に決まる。未成年の体重ベースの用量 (`pediatric_dose`)、なければ腎機能の用量 (`renal_placement`)。いずれも `dose_placement.decide_dose_at_placement` を通る。国ごとの添付文書の用量上限 (`label_dose`) は ED と持ち帰り処方に適用する。
- `mar.generate_mar` は、発注済みの各オーダーの頻度 (`mar_schedule`) から入院日の投与を書く。初回投与の遅れ・PRN の扱い・`drug_safety` の保留を反映し、乱数を引くのは担当者の割り当てだけ。daily loop の外で発注したオーダーには、乱数を使わない投与を `placed_order_mar` が作る。
- `supersede` は、同じ薬剤の後のオーダー、または列挙されたクラスの切り替え (`reference_data/medication_supersede.yaml`) で置き換わる、先のオーダーを止め、切り替え後の先のオーダーの投与を落とす。`prescription_supersede.prescription_closures` は出力時に持ち帰り処方を締める。
- オーダーの範囲外: 抗菌薬の処方そのもの (`antibiotic`)、オーダーの背後にある診断 (`diagnosis`)、FHIR の ServiceRequest (`output/fhir_r4/labs`)。

### 薬剤コースの見方 (Issue #4187)

`medication_course.py` は、1 つの encounter のオーダー一覧から、乱数も新しいオーダーも使わず、一覧の順に「この薬剤をいま与えているのはどのオーダーか」に答える。読むのは発注済みの薬剤オーダーだけ。発注したオーダーはその薬剤のコースを始めるか、進行中のコースに加わる (後のオーダーが投与するもの)。`DISCONTINUE: <drug>` の中止マーカー (`stop_marker.py` を通して読む) は、その薬剤の進行中のコースを終える。進行中のコースのない薬剤のマーカーは何も終えない。二つの参照が同じ薬剤なのは `codes.drugs.is_same_drug` が成り立つとき (空でない `drug_key` が等しいとき) で、コースは `drug_key` で区別する。`medication_courses(orders)` はコース (`clinosim/types/medication_course.py` の `MedicationCourse`: `drug_id`・`orders` / `order_ids`・`start`・`stop`) を返し、`running_order(orders, drug)` はマーカーが終えていない、その薬剤のコースの最後のオーダー、`has_placed_order(orders, drug)` はマーカーを考えず、その薬剤の発注済みオーダーが一つでもあるかという別の問いである。見たマーカーはすべて `stop_marker.running_order.marker_seen` に数える。この見方は `TemporalStatePeriod` ではない (AD-71)。時刻に基づく問い (ある時刻に実行中か、2 つの時刻の間に止まったか) は、利用側が必要としたときに加える。

### 入院後の中止の反映を時刻順で (Issue #4195)

`discontinue_flip.enrich_discontinue_flip` は入院後に実行され、`DISCONTINUE: <drug>` のマーカーがコースを終える、発注済みの薬剤オーダーを `STOPPED` にする。読み方は `medication_course.medication_courses_in_time_order` で、前述と同じコースの見方を `ordered_datetime` 順に読み、同時刻ではマーカーをオーダーの前に、それ以外は一覧の順に置く (`orders` 自体は並べ替えない)。決めるのは一覧の位置でなく時刻である。日ループのマーカーの後に POST_ENCOUNTER の予防 enricher が追記する、入院日付の VTE 予防オーダーは、後の出血による薬剤の保留で止まる。マーカーと同時刻かそれ以降に発注した同じ薬剤のオーダー (静注バンコマイシンを保留した際に C. difficile のために始める経口バンコマイシン) は、経路にかかわらず新しいコースを始め、有効のままになる。これは `supersede.drop_doses_after_stop` が投与を切る規則 (マーカーは厳密にそれより前に発注したオーダーを終える) と同じで、オーダーの状態と投与が一致する。薬剤の同一性は `codes.drugs.drug_key` (`is_same_drug`) で、安全ログの薬剤ごとに 1 回の `switch` 項目・その代替薬と臨床意図・`align_switch_stop_days` の MAR による日付づけにも使う。以前の語頭キーは廃止した。マーカーが有効になるのは、その ID が中止マーカーを示し、発注済みであるときである。見方が読んだマーカーごとに `stop_marker.course_in_time_order.marker_seen` を数える。

### 中止マーカーの型付き中止イベント (Issue #4180)
中止マーカー (`DISCONTINUE: <drug>`) は `stop_marker.stop_marker_order` だけが書き、マーカーオーダーの二つの CIF フィールドを設定する。`stops_order_id` は止めるオーダーの ID (書き手は、マーカーを書く時点の入院のオーダーに前述のコースの見方の `running_order` を適用して渡す。その薬剤の進行中のコースの最後のオーダー)、`stop_reason` は `STOP_REASONS` のキー (`archetype_switch`・`antithrombotic_plan`・`complication_hold`・`complication_stop`・`interaction_yield`)。両方とも必須のキーワード引数で、未知の理由は例外になるため、これらなしにマーカーが書かれることはない。合併症の理由のときは、合併症の保留 ID がマーカーに付く。`stops_order_id` が空になるのは、その薬剤のオーダーがまだ動いていないときだけ (入院の日ループの後に予防 enricher が発注する、出血で保留された予定の VTE 予防)。ほかのオーダーは両フィールドとも空で、止めたオーダーが記録する `stop_reason` (Issue #4353、後述) だけが例外である。マーカーの文・ID・時刻はフィールド導入前に書かれたもので、フィールドを読むのは 2 つ: FHIR の MedicationRequest はマーカーが止めたオーダーの中止理由を述べ (Issue #4300、`stop_reasons_by_stopped_order`)、レコードの不変条件は、マーカーが名指ししたオーダーだけを終えることを確かめる (Issue #4336)。中止の反映・コースの見方・ナラティブはマーカーの薬剤で照合する (腎機能による用量変更のマーカーだけは例外で、`stops_order_id` で読む。Issue #4316)。

理由 `admission_hold` (Issue #4270) は、疾患プロトコル (`medication_holds`) または腎臓のために (腎機能の薬剤一覧、薬剤の添付文書の経口の腎機能別区分) 入院時に保留した持参薬の中止である。simulator の持参薬の段階が、入院時刻にマーカーを `stops_order_id` を空にして書く。その薬剤はこの入院で発注されないからである。マーカーは入院のオーダーのコースを終えない (その薬剤のオーダーが動いていない) ため、中止の反映・MAR・進行中のオーダーの問いは変わらない。observation モジュールは、これを入院前に患者が続けていたコースの終わりと読む。

予定の VTE 予防の出血による保留 (Issue #4299) は、その薬剤のオーダーがまだ動いていないため `stops_order_id` を空にして書く。予防 enricher は、入院の日ループの後で予防オーダーを発注するとき、オーダーを名指ししていない予防薬のマーカーすべてに、そのマーカーが終える予防オーダーの ID を設定する。それはマーカーより厳密に前に発注したオーダーに対する `medication_course.medication_courses_in_time_order` で、マーカーの時刻に進行中だった、その薬剤のコースの最後のオーダー (前述の中止の反映が終えるコース) である。enricher が予防を発注しない保留 (省略規則が当てはまる) は空のままになる。

### マーカーなしで止めたオーダーの中止理由 (Issue #4353)
モジュールが自分で止めるオーダーは、`stop_marker.stop_order(order, stop_reason=...)` を通して理由を記録する。これは `status` を stopped にし、`Order.stop_reason` (`STOP_REASONS` のキー。未知のキーは例外) を設定する。理由は止める箇所の判断である。`oral_intake_resumed` または `maintenance_fluid_day_limit` (`maintenance_iv_fluid.stop_maintenance_iv_fluid`: 食事が経口になった、またはオーダーが最終日に達した)、`subcutaneous_insulin_transition` (`metabolic.ketoacidosis_resolution.stop_ketoacidosis_infusions`: 基礎インスリンのオーダーが置き換えるインスリン持続静注。ほかの持続投与は `ketoacidosis_resolved` で終わる)、`hemodynamics_stable` (`simulator.vasoactive_support.stop_weaned_vasoactive_infusions`)、`de_escalation` (抗菌薬 enricher が経験的な処方を培養に合わせて絞る)、`renal_dose_change` と `therapeutic_anticoagulation` (`prophylaxis.engine.build_dvt_prophylaxis_orders`)、`superseded` (`supersede.supersede_orders`: その薬剤または置き換える薬剤の後のオーダー。切り替えの時点かそれ以前に、独自の理由ですでに終わっていたオーダーはその理由を保つ)。入院後の中止の反映 (`discontinue_flip`) は、止める各オーダーに、そのオーダーのコースを終えるマーカーの理由を記録し、マーカーの前に投与が済んで終わった単回投与 (`single_dose`: 負荷量・ボーラス) は止めない。その依頼は完了となり、`supersede.drop_doses_after_stop` もその終了を保つ。コースの完了や退院で終わるオーダーは止めず、理由もない。乱数は引かない。

---

### 保留した持参の抗凝固薬の中和 (Issue #4306)

`anticoagulant_reversal.anticoagulant_reversal_orders` は、疾患プロトコルの国別の `drugs.anticoagulant_reversal` ブロック (出血性脳卒中のプロトコル) を読む。daily loop は、入院日にその日の結果が出てから、プロトコルの保留が `admission_hold` の中止マーカーを書いた持参薬を渡して呼び、返ったものを入院の drug-safety ゲートに通して発注する。`reference_data/anticoagulant_reversal.yaml` の `reversals` に、その国で載っている保留薬ごとに、カタログの薬剤がその薬剤の拮抗薬クラスを持つブロックの項目はすべて、最新の PT-INR の `order_delay_minutes` 分後 (なければ入院時刻の後) に 1 回の投与 (`single_dose`) として発注する。プロトロンビン複合体濃縮製剤は、治療前の PT-INR の区分ごとの単位/kg に、`max_weight_kg` で上限をかけた体重を掛けた量 (最初の区分未満、または INR がなければ発注しない)、アンデキサネット アルファは `low` か `high` のレジメン (ボーラスの後に、続く持続投与を初回投与の遅れの分だけ後に書き、ボーラスの後に投与が記録されるようにする。`prior_order_id` はボーラスを指す)、そのほかの項目はプロトコルが書く用量。臨床意図は、保留した薬剤と、プロトロンビン複合体では治療前の PT-INR と単位/kg を述べる。observation モジュールは、このオーダーの翌日からワルファリンの INR への効果を終える (`medication_effect_reversal.yaml`)。純粋関数で、乱数は引かない。

## 未実装
当初の設計には、遷移ごとの状態 (採取中・処理中・調剤済み・投与済み・同意済みなど) と遷移ごとの遅延表を持つ状態機械、`place_from_protocol`・`calculate_order_timeline`・`TimingDistribution`・`on_specimen_collected` (採取時刻に抽出する検査値)・`expand_medication_schedule`、栄養相談のオーダー、病院規模別の翌日結果の外注検査、機器の稼働率の閾値 (80% と 95%) と停止、健診シーズンと年末の影響、医師の確認時間、オーダー変更の版、口頭オーダー、院外と院内の薬局の選択、血液製剤の発注連鎖もあった。これらはいずれも存在せず、上述の時間設定がコードの実際の動作である。
