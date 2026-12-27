# clinical_course — 臨床経過エンジン

## 目的
経過アーキタイプを選び、生理状態変数の時間変化を (physiology モジュールを通じて) 駆動することで、患者の臨床経過の軌跡を決める。主疾患の軌跡と合併症の連鎖の両方を扱う。

## 入力
- `PatientPhysiologicalProfile` (`clinosim/types/patient.py`): 速度と振幅を調節する個人差パラメータ (`treatment_sensitivity`・`immune_reactivity`・予備能)
- 疾患プロトコルの `course_archetypes`・`archetype_modifiers`・`complications` (`disease` が読み込んで検証する)
- 診断有効性の補正のための、作業診断とその確信度 (`diagnosis` から)
- 合併症の危険因子と 0 に向かう軸のための、現在の生理状態。素の値 (`current_volume`・`current_ph`・`current_glucose`) または `PhysiologicalState`

## 出力
- `StateChangeDirective` (`clinosim/types/clinical.py`): 入院 1 日分の状態変数の変化。physiology モジュールが適用する
- 選んだ経過アーキタイプの名前 (`select_archetype` は文字列を返す)
- 合併症イベント (`evaluate_complications` は `complications.py` のスキーマの dict のリストを返す)

## 依存
- `patient` (個人差パラメータ)
- `disease` (プロトコルの経過アーキタイプ・修飾・合併症)
- `diagnosis` (現在の作業診断)
- `physiology` (状態変数名と `apply_state_delta`)
- `order` (合併症の処置の判断が読む、中止マーカーと持続投与の判定)

退院基準は、`critical_care`・`observation`・`renal` の退院規則と、`locale/<cc>/care_practice.yaml` の診療慣行も読む (後述)。

## 合併症の語彙 (Issue #3991)

`complications.py` (イベントのスキーマ: `build_complication`・`normalize_complication`・`complication_names`)、`complication_dx.py` (合併症のコード化された診断。表は `reference_data/complication_diagnosis_codes.yaml`)、`delirium.py` (記録された AVPU の経過から導くせん妄。規則は `reference_data/delirium_derivation.yaml`) はここにある。document・output・observation・validator が読み、ドメインモジュールは `clinosim.simulator` を import してはならないためである。いずれも乱数は引かない。持続する保留 (`sustained_complication.py`) と処置のハンドラ (`complication_handlers/`) は後述する。

## 合併症の処置の判断 (Issue #4145)

`complication_actions.py` は、合併症が宣言する `actions` の純粋な判断 (処置の正準の綴り、抗菌薬・気道・治療・中止の処置の処方、腎機能と添付文書の用量規則、開始した薬剤の退院時の継続、保留の注記項目) と、その表 `reference_data/complication_actions.yaml` のモデルを持つ。乱数は引かず、simulator のコードも import しない。これらの判断に基づいて動くハンドラは `complication_handlers/` にあり (後述)、それらが動く際の文脈は `clinosim/simulator/daily_loop.py` の日ループが実装する。

添付文書の用量規則 (`dose_reductions`、Issue #3896) は、患者のどの経路でも一つの規則である (Issue #4252)。合併症の治療とその退院時の継続は `reduced_dose` を適用し、脳卒中の抗血栓計画の入院中の薬剤 (simulator の `_apply_antithrombotic_plan`) は `with_reduced_dose` で作る。これは減量した用量を持ち、記述された `dose_text` (基本用量の文) を持たない項目を返す。減量した用量は独自の記述を持たず、ほかの用量と同様に用量の文字列から描く。

規則は基準を数えてもよい (Issue #4251)。`at_least_of` (`CountedCriteria`) は、年齢の上限 (入院時の満年齢)・体重の上限 (記録した体重)・血清クレアチニンの上限 (判断時刻までに結果が出た直近のクレアチニン。呼び出し側が渡す結果から読む) のうち `at_least` 個以上を満たすとき、減量した用量を与える。不明な値は何も満たさない。`protocols` は規則を、添付文書の適応のプロトコルの項目に限る。米国のアピキサバンの非弁膜症性心房細動の規則 (1 日 2 回 2.5 mg。80 歳以上・60 kg 以下・クレアチニン 1.5 mg/dL 以上のうち 2 つ) は心房細動と脳卒中のプロトコルに適用し、静脈血栓塞栓症の治療には適用しない。退院処方は入院のプロトコルと結果を渡し、抗血栓計画は入院のプロトコル・結果・オーダー時刻を渡す。

規則の適応は慢性の診断でもよい (Issue #4303)。`chronic_conditions` (ICD-10 カテゴリ) は `protocols` の範囲を、そのいずれかを持つ患者の継続中の持参薬へ広げる。心房細動 (I48) の患者の持参アピキサバンは、どのプロトコルの入院でも数え上げ基準で用量が決まる。`reduced_home_dose` は両方の持参薬の経路 (院内のオーダーと退院時の慢性疾患の継続) に共通の唯一の呼び出しで、入院のプロトコルと患者の慢性疾患コードを渡し、判断時刻までに結果が出たクレアチニン、なければ患者の通常のクレアチニン (`home_creatinine`) を読み、規則の用量が持参の用量より低いときだけ適用する。範囲を持たないエドキサバンの体重・相互作用による減量も、持参のエドキサバンに同様に適用する。

## 確定仕様

### 臨床経過のアーキタイプ

表は組み込みのフォールバック (`reference_data/fallback_archetypes.yaml`、`FALLBACK_PROBABILITIES`) で、YAML に `course_archetypes` のない疾患に使う。それを持つ疾患 YAML は自前の確率と軌跡を持ち、`select_archetype` は重症度で拡縮し (`severe`: `gradual_deterioration` x2.0・`sudden_deterioration` x2.0・`smooth_recovery` x0.6、`mild`: `smooth_recovery` x1.3・`gradual_deterioration` x0.3・`sudden_deterioration` x0.3。定数は `_archetype_modifiers.py`)、疾患の `archetype_modifiers` を適用し、正規化して抽出する。アーキタイプは入院時に一度だけ選び、入院中は変わらない。

| アーキタイプ | 確率 | 説明 |
|---|---|---|
| `smooth_recovery` | 55% | 着実な改善 |
| `dip_then_recovery` | 20% | 最初の数日に一時的に悪化 (フォールバックの軌跡は 2-3 日目で反転) し、その後改善 |
| `plateau_then_recovery` | 10% | 停滞期の後に改善 |
| `treatment_resistant` | 8% | 初期治療に反応しない。変更が必要 |
| `gradual_deterioration` | 5% | ゆっくり悪化し ICU 転棟 |
| `sudden_deterioration` | 2% | 突然の重篤な悪化 |

### 未実装

「未知の」状態変化の生成器 (病態生理・個人差パラメータ・アーキタイプによる優先順位つきの説明と、制約つきの確率的フォールバックおよび相互排他規則) は設計されたが存在しない。状態変化は、アーキタイプの軌跡・自然回復・診断補正・ここに述べる合併症からだけ生じる。

## 設計メモ

> **実装状況。** 単一の `evaluate()` の入口はない。daily loop (`clinosim/simulator/daily_loop.py`) が `get_daily_directive` (YAML の `trajectory` を非公開の `_interpolate` で補間する)、`compute_diagnosis_effectiveness` / `apply_diagnosis_modifier`、`natural_recovery_directive`、`evaluate_complications` を別々に呼ぶ。`trigger_orders` はこのモジュールでは評価しない。[`README.ja.md`](README.ja.md) を参照。

### 呼び出しのタイミング (encounter モジュールから)
- daily loop は朝の回診で `get_daily_directive` を呼ぶ。現在の `PhysiologicalState` とアーキタイプを受け取り、次の 24 時間の `StateChangeDirective` を作る。
- アーキタイプが軌跡の形を決め、個人差パラメータ (patient モジュール) が振幅とタイミングを調節する。有効な日は `day x 速度係数` (年齢帯 50 / 70 / 80 / 90 歳未満で 1.2 / 1.0 / 0.85 / 0.7、それ以上は 0.55。`_archetype_modifiers.py`)、炎症の変化は `immune_reactivity` で拡縮し、腎機能と灌流の正の変化は速度係数と `treatment_sensitivity` の積で拡縮し、負の変化は高齢者で増幅し、乱数が渡されるときは小さな日々のノイズと、ときおり大きな「バンプの日」が加わる。
- encounter モジュールは、得られた状態を退院基準と悪化の閾値に照らして、次の encounter の状態 (治療継続・退院調整・ICU 転棟) を決める。

### 疾患モジュールからの入力
- 疾患プロトコルの YAML は、`trajectory` (各状態変数の日ごとの変化) を持つ `course_archetypes` を定義する。
- `archetype_modifiers` は、患者のプロファイル (immune_reactivity・年齢・treatment_sensitivity) に基づいて選択確率を調整する。
- clinical_course モジュールは `get_daily_directive` (非公開の `_interpolate`) で、鍵となる日の間の状態変化を補間する。
- 疾患プロトコルの trigger orders や、経過アーキタイプの `triggers` (例: 「3 日目、炎症がまだ高い」) を評価するコードはない。疾患 YAML の `planned:` に保持している (Issue #4484)。
- アーキタイプの `treatment_modifications.day_N` (中止・開始する薬剤。±1 日のゆらぎ) と `order_modifications.day_N` (追加の検査・画像) は daily loop (`_apply_archetype_modifications`) が適用する。変わるのはオーダーであって、入院中固定のアーキタイプではない。最後の `treatment_modifications` 項目の日は、悪化する経過が反転する日を決める (次節)。

### 治療効果のモデル
- 治療効果は二値でなく**連続**である。疾患プロトコルの `trajectory` が連続的な日ごとの変化を定義し、`treatment_sensitivity` で調節する。

## 悪化する経過の治療への反応 (Issue #3838)

`gradual_deterioration` と `treatment_resistant` の軌跡は最初の数日だけ記述されており、最後の値はかつて永遠に保持されていた。そのため開いたままの上昇する尾が炎症と、それに伴う体温を数週間高いままにしていた。`reference_data/treatment_response.yaml` が反転を定める。アーキタイプの最後の治療変更 (`treatment_modifications`。なければ記述された最後の軌跡の日) の `response_delay_days` 後から、炎症の変化は 1 日あたり最大 `resolution_inflammation_delta` になる (記述された回復のほうが速ければそれを保つ)。どちらも経過の記述日で数える。治療変更は、その番号の入院日にオーダーされる。この日は圧縮した経過 (`course_time_scale`) でも早まらないので、記述日では `変更日 * 倍率` にあたる。遅れは経過とともに短くなるが、変更がオーダーされる前に経過が反転することはない (Issue #5214)。反転するまでは記述どおり悪化する。合併症が加える炎症 (`state_impact.inflammation_level`) は同じ遅れの間そのまま保持し、同じ速度で解放する (`sustained_complication.py`)。そのため治療より長く続かない。

## 0 に向かう軸 (Issue #4545)

`volume_status`・`ph_status`・`glucose_status` は 0 が健常で、どちらの側でも異常である。`natural_recovery_directive` の自然な体液量の回復は、現在の体液量を、1 日あたり `VOLUME_RECOVERY_RATE_PER_UNIT_SEVERITY × 重症度の尺度 × 経過の時間尺度` だけどちらの側からも 0 に向かって動かし、0 で止まる: `-sign(volume) × min(rate, |volume|)` (この速度は出典のないモデル上の選択)。効果のない治療のもとでの回復の変化の抑制 (`apply_diagnosis_modifier`) は、0 に向かう各変数を、その変数自身の現在値で判断する。したがって DKA (血糖が 0 より上、pH が 0 より下) での血糖を下げる変化は改善である。daily loop は現在の体液量・pH・血糖を渡す。

経過の回復の変化と自然な貧血の回復は、慢性の基準を持つ軸 (腎機能・貧血・ナトリウム。Issue #4542、#4543) の急性のずれに作用する。`physiology.apply_state_delta` はそれらを患者の慢性の値で止めるため、CKD 患者の慢性の貧血や心不全患者の慢性の低ナトリウム血症は、入院中に正常まで回復しない (physiology の SPEC「慢性の基準を持つ軸」)。

## 疾患と重症度ごとの経過の速さ (Issue #3931)

`course_archetypes` の軌跡と日々の自然回復は、日本の在院日数 (`target_los.japan`) で記述されている。そこには、回復した患者を慣行で留める日が含まれる。患者が臨床的に安定するのは米国の目標在院日数のあたりである (米国の診療は安定した時点で退院させる)。そこで `reference_data/course_time_scale.yaml` が疾患と重症度ごとに、経過が記述より何倍速く進むかを持つ: `target_los.japan の平均 / target_los.us の平均` を `min_scale` / `max_scale` で挟んだ値。尺度はどの国でも同じ (テストが表をその比と等しく保つ)。`course_time_scale(disease_id, severity)` がそれを返し (なければ 1.0)、`get_daily_directive` は各日に `day * scale` から `scale` 日分の記述上の変化の合計を与え、`natural_recovery_directive` は炎症・体液量・症状軸の回復に尺度を掛ける。したがって経過の総変化は保たれ、期間だけが短くなる。貧血軸の骨髄の回復は拡縮しない。桁の目安: Halm ら、JAMA 1998;279:1452-7、市中肺炎の臨床的安定までの時間の中央値は 3 日 (最も寛容な定義) から 7 日 (最も保守的な定義)。

国の診療慣行は別である。`locale/<cc>/care_practice.yaml` の `hold_stable_patient_to_sampled_target` (日本は true) は、臨床的に安定した患者を、その入院で抽出した目標在院日数まで留める。退院のゲート (発熱・灌流・昇圧薬の離脱・腎機能) は、どちらの国でも不安定な患者を留める。

## 疾患プロトコルの合併症ブロック (Issue #4138)

疾患 YAML の `complications:` リストの各ブロックは、プロトコル読み込み時に `complication_entry.ComplicationEntry` が `validate_complication_entries(disease_id, entries, source=...)` を通して検査する。これは `load_disease_protocol` が危険因子の語彙検査の前に呼ぶ。モデルは `extra="forbid"` で、すべての深さで厳密な型を持つ (各 `risk_factors` 項目、各 `sustained_state` 項目)。ブロックのキーが `null` と書かれていれば拒否する。エンジンが既定値 (`COMPLICATION_ONSET_RANGE_DEFAULT` とその仲間) に戻るのはキーが存在しないときだけだからである。エラーはファイル・ブロック (添字と名前)・キーのパスを名指しする。検証だけを行い、プロトコルの `complications` は書かれたままの dict で、キーの順序もそのまま保つ (`state_impact` と `risk_factors` の順序は乱数の抽出順と確率の積の順序である)。既定値は加えず、ガードのテストが、全プロトコルについてシリアライズしたリストを YAML と比べる。ブロックは `detection`・`cascade`・`onset_days_after_parent`・`note` のキーを持たない (Issue #4486、#4155)。合併症を明らかにする検査、それが導きうる後続の合併症、親の後の遅れ、自由記述の注記は、どのコードもモデル化しない臨床上の意図で、疾患 YAML の `planned.complications.<name>` (ブロックはリストなので合併症名をキーとする) に保持する。ブロックがすでに `monitoring_labs` として引いている検出検査は、計画に移さず削除した。子の合併症は、自身の `parent_complication` (`evaluate_complications` が読む) だけで親に結びつく。この 4 つのキーを再び加えると、ファイルを名指しして読み込みで失敗する。

## 退院基準 (Issue #4142)
`discharge_criteria.py` は `DISCHARGE_CRITERIA` に、入院患者の早期の退院を妨げる、または在院の上限に留める、名前のついた理由を並べる (ADR AD-72): 人工呼吸または NIV と昇圧薬 (`critical_care/discharge_holds.py`)、コントロールされていない心室レート (`observation/ventricular_rate.py`)、未解決の AKI・発熱・代謝の所見・直近の透析 (`renal/aki_response.py`)。各 `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` は、日ループが入院日ごとに一度作る `DischargeInputs` だけを読む。ループが患者を早期に退院させるのは、退院を妨げる基準がなく、状態に基づくゲート (`simulator/discharge_gate.py::_check_discharge_ready`) を満たすときだけで、ゲート自身の状態検査 (`extend_stay_for_symptoms`) またはいずれかの基準が留めるなら、上限でさらに 1 日留める。基準はリストの順に評価し、最初に留めたものが評価を終える。そのため、上限が `aki.discharge_extension.*` の fired counter を数える所見の基準は最後である。基準は状態を変えず、乱数も引かない。未知の病態の入院 (`simulator/unknown_condition.py`) は独自の退院の論理を持ち、このリストを読まない。
## 合併症の処置ハンドラ (Issue #4183)
`complication_handlers/` は、起きた合併症が入院日に実行する処置のレジストリである (ADR AD-72)。日ループ (`simulator/daily_loop.py::_apply_complications`) は、起きた合併症ごとに、状態への影響・持続する保留・合併症の記録・意識の低下を適用し、続いて `run_complication_handlers(event, ctx)` を呼ぶ (抗菌薬 kind 10 と、治療または中止 kind 20 は、Issue #4182 と #4185 以来ハンドラ。後述)。これは `COMPLICATION_ACTION_HANDLERS` のうち `applies(entry)` が真のすべての `ComplicationActionHandler(kind, order, applies, run)` を `order` の順に実行する。非侵襲的換気 30 (`critical_care/reference_data/oxygen_course.yaml` の NIV 開始の処置。`ctx.start_oxygen_support("niv", onset)`)、気道 40 (`complication_actions.yaml` の実行される気道の処置。患者が挿管されておらず、挿管を拒否していないとき、発症時に気道を確保する。`complication.airway.secured`)、ICU 転棟 50 (`icu_transfer` の処置、または挿管された患者の気道の処置。同じ合併症の気道ハンドラも同様。`ctx.trigger_icu(day)`、最初に起動した日が転棟日。`complication.icu_transfer`)、AKI の薬剤取り消し 60 (`acute_kidney_injury`: 発注済みのメトホルミンの薬剤オーダーはすべて `CANCELLED` になる。`complication.aki.metformin_cancelled`。挙動を変える Issue が YAML で宣言するまではコード中の直書き)。`event` は `ComplicationActionEvent(entry, onset, day)` で、`entry` はプロトコルの素の dict である。ハンドラは入院に対して `ComplicationActionContext` (`complication_handlers/context.py` の `Protocol`: 動いている `orders`・`intubated`・`airway_escalation_allowed()`・`start_oxygen_support(kind, at)`・`secure_airway(at)`・`trigger_icu(day)`、オーダーの補助 `running`・`gate_medication_orders`・`decide_doses_at_placement`・`chart`・`still_running`、入院の読み取り専用の見方 `patient`・`lab_results`・`active_complications`・`creatinine_clearance` など) を通してのみ作用する。simulator が入院に対してこれを実装し (`daily_loop.py::_StayComplicationActions`)、どのハンドラも simulator を import しない。乱数を引くのは `chart` だけ (発注したオーダーの投与のスタッフ抽出) で、入院の乱数を使う。抽出が必要な kind は、文脈のメソッドを通して行う。
## 合併症の抗菌薬ハンドラ (Issue #4182)
感染性の合併症の経験的抗菌薬 (Issue #3543) は `complication_handlers/` のハンドラ 10 (`antibiotic.py`、`ANTIBIOTIC`) で、実行される抗菌薬の処置を宣言する合併症に適用する (`complication_actions.yaml` の `antibiotic_actions`)。そうした処置ごとに、宣言順に重複なく、処方のプロトコル (`regimen_protocol_id`) を解決し、指名がなければ何もしない。`stop_marker.complication_antibiotic.accepted_filter` を数え、動いている薬剤名を一度だけ取り (`ctx.running_medication_names()`)、ブロック `first_line`、次に `alternative_penicillin_allergy` について、`ctx.country` に対するそのブロックの経験的抗菌薬を一つ取り (`first_line_antibiotics`)、その薬剤がすでに動いていれば (`ctx.running(drug)`) 戻り、そのオーダーを `order.engine.protocol_medication_orders` で作り (オーダー ID `ORD-{encounter}-COMPABX-D{day}-{complication token}-{index}`、発症日の `order_hour` に書く。オーダーごとに `complication.label.treatment_order`)、入院の drug-safety ゲートに通す (`ctx.gate_medication_orders(orders, at, accepted)`: 持参薬、次いで実行中のもの)。ゲートがオーダーを受理した最初のブロックが採用される。受理されたオーダーは、発注される時点で腎機能の用量が決まり (`ctx.decide_doses_at_placement(orders)`、Issue #4179: 初回投与までに結果が出たクレアチニン、なければ持参のクレアチニンから)、`ctx.orders` に加えられ (`complication.antibiotic.ordered`)、その日の残りは `ctx.chart(orders)` により発注されたとおりに記録される。抗菌薬 (10) は、レジストリの順で治療の段階 (20、`TREATMENT_ORDER`) の前に来る。
## 合併症の中止マーカーと保留 (Issue #4184)
治療/中止の段階 (kind 20、`TREATMENT_ORDER`) のうち、何も発注しない半分は `complication_handlers/stop_orders.py` にあり、`ComplicationActionContext` を通して入院に作用する。`complication_stop_orders(ctx, day, complication, action, onset)` は、中止の処置 `action` (`complication_actions.yaml` の `stop_actions`) の `DISCONTINUE` マーカーを返す。`ctx.orders` に中止マーカーがあれば `stop_marker.complication_stop_orders.marker_skipped` を数え、中止マーカーでない薬剤オーダーを順に見て、記載の `duration_days` が発症日の `order_hour` の時点で終わっているものを飛ばし、処置の `classes` に属し `spared_classes` に属さない、まだ動いている (`ctx.still_running(drug)`: その薬剤の後の `DISCONTINUE` マーカーがない) すべての薬剤を、薬剤ごとに一度だけ残す。`planned_prophylaxis` と `ctx.dvt_prophylaxis_planned` があり、発症までに発注された合併症の抗凝固薬がすでに予防を終えていなければ (`prophylaxis.prophylaxis_ended_by_anticoagulation`、Issue #4384)、その国の VTE 予防薬 (`prophylaxis.engine.dvt_regimen`) を、まだ残していなければ加える。意図は処置の `intent` で、処置が `ctx.protocol_drugs` にない `replacement_block` を指名していれば `<intent>_no_replacement`。各マーカーは `order.stop_marker.stop_marker_order` を通して作る (`encounter, day, index, drug` の ID に合併症の保留マーカー、名称 `DISCONTINUE: <name>`)。緊急で、発注済み、発症日の `order_hour` で、型付きの中止イベント (Issue #4180) を持つ。`stops_order_id` は `ctx.orders` 中のその薬剤の動いているオーダー (`order.medication_course.running_order`。まだどのオーダーも与えていない予定の予防では空)、`stop_reason` は処置の `stop_reason` (`complication_hold` または `complication_stop`)。マーカーごとに `stop_marker.complication_stop_orders.written`、その数で `complication.stop_markers.<action>` を数える。呼び出し側がそれを追加する (治療ハンドラが、各中止の処置について) か、保持する (開始した抗凝固薬の NSAID の中止)。`log_anticoagulation_withhold(ctx, regimen_action, onset, reason_key, complication, blocker, stopped_on_day)` は、`ctx.country` に対する `regimen_action` の最初の治療候補を取り (なければ何もしない)、`complication.treatment.withheld_for_<blocker>` を数え、`complication_note_entry(event_type="hold", ...)` を `ctx.log_safety_skip` に渡す。`localize_complication_name(complication, lang)` は合併症のラベルである (`complication.label.treatment_order`)。いずれも乱数は引かない。
## 合併症の治療ハンドラ (Issue #4185)
合併症の治療または中止の段階 (Issue #3864、#3896、#3960、#3972、#4088、#4104) は `complication_handlers/` のハンドラ 20 (`treatment.py`、`TREATMENT`、順序 `TREATMENT_ORDER`) で、実行される中止の処置 (`stop_actions_of`)、実行される治療の処置 (`treatment_actions_of`)、または頭蓋内出血の保留が名指しする抗凝固 (`declares_withheld_anticoagulation`) を宣言する合併症に適用する。次の順に実行する。各中止の処置のマーカー (`complication_stop_orders`、`ctx.orders` に追加)、各治療の処置、そして合併症が保留される抗凝固を宣言し `ctx.principal_icd_code` が頭蓋内出血 (`is_intracranial_hemorrhage`) のときは、発症の入院日 (`ctx.admission_time` から) で `log_anticoagulation_withhold`。治療の処置は `stop_marker.complication_treatment.running_filter` を数える。`blocked_by` の有効な合併症 (`ctx.active_complications`) が抗凝固薬を除外し、治療量の抗凝固薬が動いていなければ、出血による保留を記録する。ブロックされている間、または治療量の抗凝固薬がまだ動いている間 (`ctx.still_running`) は、何も発注しない。そうでなければ、発症日の `order_hour` のクレアチニンクリアランスを取り (`ctx.creatinine_clearance(at)`)、`stop_marker.complication_treatment.accepted_filter` を数え、動いている薬剤名、候補 (`treatment_candidates` に、`ctx.lab_results` に対する `treatment_severity` と `ctx.patient` に対する `has_recurrence_risk`)、入院時の体重 (`ctx.encounter_weight_kg()`) を、候補が減量規則を持つときだけ取る。`stops_interacting` があれば NSAID の中止マーカーを作り、中止する NSAID を実行中と持参の名前から外す。すでに動いておらず、`renal_adjustment` によって避けられず、発注時の入院の drug-safety ゲート (`ctx.gate_medication_orders_against(orders, at, active)`、active = 残した持参薬と実行中のもの) が受理する最初の候補が発注される (`ORD-{encounter}-COMPTX-D{day}-{complication token}-{index}`、緊急、`order_hour`、処置の意図、オーダー上のクリアランス、期間としての `course_days`)。続いて、残した NSAID のマーカーが、その `switch` の safety-skip 項目 (`complication.stop.nsaid_for_anticoagulation`、`stop_marker.complication_treatment.nsaid_named`) とともに追加される。非経口の導入 (`lead_in_days`) の後、次の経口の項目を、非経口の名前を有効として作ってゲートに通す。受理されれば、非経口のコースは導入の終わりで止まり、経口薬は `oral_switch.after_infusion_stop_hours` 後に始まる (`complication.treatment.lead_in_to_oral`)。`step_down` があれば、経口のステップダウンの項目を静注コースの終わりから `total_days - course_days` 日分作る (`complication.treatment.step_down_built`、ゲートが一つ受理すれば `step_down_switch`。これはそのとき静注コースも止める)。最後に `complication.treatment.<action>` を数え、オーダーを追加して `ctx.chart(orders)` で記録する。

## 持続する影響と終末期の経過 (Issue #4188)

`sustained_complication.py` は、合併症の `sustained_state` の影響 (Issue #3827) と、合併症が加える炎症 (Issue #3838) を、原因が続く間保持する。発症時に `start_holds`、入院日ごとに一度 `advance_holds` で、乱数は使わない。`sustained_state` の項目に `direction: lower` があると、保持量を変数から差し引く (ショックの合併症は `perfusion_status` の低下を保持する。`physiology/_vital_signs_thresholds.py` のショック閾値を下回ると、バイタルサイン導出が収縮期・拡張期血圧をさらに下げるため、入院は低血圧を示し、昇圧薬開始規則が働く。Issue #5085)。fired counter の `clinical_course.sustained.started` (開始した保留ごと) と `clinical_course.sustained.advanced` (進めた保留ごと) が経路を示す。`terminal_course.py` は院内死亡の直前の数時間にその経過を与え (Issue #2985)、死亡の後の日付のオーダーと検査結果を取り除く (Issue #3280、#4039)。その測定ノイズは入院の乱数から抽出し (`apply_terminal_course(..., rng=)`)、酸素は `critical_care.oxygen_therapy` (`o2_for`・`o2_target`・`spo2_on_oxygen`) と `critical_care.oxygen_course` から、7 つの `TERMINAL_*` 定数は `_clinical_course_thresholds.py` から取る。daily loop が両方を呼ぶ。

## 有効な間の合併症のモニタリング (Issue #4175)

`complication_monitoring.py` は、どの朝に合併症の `monitoring_labs` を抽出するかを決め、経過が宣言された合併症の解消を記録する。daily loop (`simulator/daily_loop.py::_place_complication_monitoring_orders`) は 1 日目から毎朝その両方を呼び、オーダーを発注する。`record_complication_resolutions(occurred, entries, held, day)` は、項目が `sustained_state` を宣言し、宣言した状態変数のどれもその朝の入院の保留キーにない合併症のすべての記録に、`resolution_day` (= `day`) と `duration_days` (= `day` - 発症日) を加える (発症日以前には行わず、記録ごとに一度。`inflammation_push_hold` の炎症の押し上げは何も解消しない)。`complications_monitored_on(entries, occurred, day)` は、`monitoring_labs` を持ち、記録の発症が `day` より前で、`day` より前に `resolution_day` がない項目を、プロトコルの順に返す。解消の朝は抽出され (回復を示す)、解消の記録がない合併症は退院までモニタリングされる。これは、記録の読み手がみな、経過が記録されていない合併症に与える読みである。Issue #4175 より前は、検査は合併症の持続する保留が保持されている間だけ抽出されていたため、それを持たない合併症はモニタリングされず、DIC のパネルは回復を示す抽出の 1 朝前に止まっていた。乱数は使わない。fired counter の `clinical_course.complication.resolved` (解消した記録ごと) と `clinical_course.complication.monitored` (ある朝に期日の項目ごと) が経路を示す。規則の行: `docs/design-guides/lab-orders-and-results-spec.md` の 4 節。

## 合併症の退院時の影響 (Issue #4201)

入院の合併症が退院処方について決めることは、一つの値 `ComplicationDischargeEffects(extra_specs, excluded_classes, spared_classes, held_anticoagulants, held_antithrombotics, discharge_held, bleed_hold)` (`clinosim/types/complication_discharge.py`) である。`complication_discharge_effects(orders, patient, country, *, discharge_time, weight_kg, active_drugs, bleed_hold=None)` (`complication_handlers/__init__.py`) は空の値から始め、`discharge_effects` が設定された `COMPLICATION_ACTION_HANDLERS` のすべてのハンドラについて、`order` の順に、その寄与を結合する (`combined_with`: 項目と保留薬は追加し、すでに名指しされた保留薬は繰り返さず、クラスの集合は合併する)。治療/中止のハンドラ (20) が唯一の寄与者である。`excluded_classes` / `spared_classes` は `complication_stopped_antibiotic_classes(orders)` から、`extra_specs` は `complication_discharge_specs(orders, country, discharge_time=, weight_kg=, active_drugs=)` から、`held_anticoagulants` は `held_home_anticoagulants(orders, patient)` から、この順に呼ぶ。simulator は死亡で終わらない入院について一度呼び (`simulator/inpatient.py::_finalize_discharge`、入院時の体重と持参薬・院内の薬剤名とともに)、その値をそのまま `build_discharge_rx(complication_effects=)` に渡す。乱数は引かない。

Issue #4294 は値に `held_antithrombotics` を加える。`held_antithrombotics(orders)` から得る、抗凝固薬と抗血小板薬 (`hold_antithrombotics` の中止の処置のクラス) のうち、`complication_hold` の中止マーカーが、止めた入院の経口のオーダーまたは合併症の治療オーダーを名指ししており (退院処方は経口のみ)、入院の終わりまでにその薬剤のオーダーが再び動いていないもの (`medication_courses_in_time_order`) を、マーカーの順に並べたものである。`complication_discharge_specs` も同じコースの見方を読む。中止マーカーがコースを終えたオーダーは、退院時にその状態がまだ placed でも (入院後の段階が設定する) 継続しない。乱数は引かない。カウンタ `stop_marker.held_antithrombotics.held`。

Issue #4337 は値に `discharge_held` を加える。`discharge_held_antithrombotics(orders)` から得る、`held_antithrombotics` の各薬剤のうち、`complication_hold` のマーカーが `discharge_hold` を宣言する中止の処置 (`complication_actions.yaml`。`hold_antithrombotics` だけで、出血性変化の頭蓋内出血) のものの `(薬剤, 理由の語句)` である。出血による保留は中止の理由を共有するため、`complication_stop_orders` は処置のキーを各マーカーに書き (`Order.stop_action`。simulator 内部で、`output.cif_writer.cif_record_dict` は書かない)、`stop_action_of_marker` がそれを読む。退院処方は、そうした持参薬を再開せずに外す (`simulator/discharge_rx.py::_hold_bleed_antithrombotics`)。乱数は引かない。カウンタ `stop_marker.discharge_held_antithrombotics.held`。

Issue #4429: 中止の処置を名指しするアーキタイプの中止 (`treatment_modifications.day_N.stop_action` が `stop` リストと並ぶ。脳梗塞の `sudden_deterioration`、`hold_antithrombotics`) は、その処置のキーを `archetype_switch` のマーカーに書く (`simulator/daily_loop.py::_stop_archetype_medications`)。`held_antithrombotics` と `discharge_held_antithrombotics` はすべての保留マーカー (`is_hold_marker`: 型付きの理由 `complication_hold`、または中止の処置の `stop_reason` が `complication_hold` のマーカー) を読むため、そうしたアーキタイプの中止は合併症の保留と同様に退院へ届く。処置を名指ししないアーキタイプの中止は保留マーカーではない。乱数は引かない。

Issue #4385 は、合併症の保留または中止が入院の残りに何を保持するかを述べる。`complication_held_classes(marker)` は、`stop_reason` が `complication_hold` または `complication_stop` の中止マーカーの `(保留するクラス, 免除するクラス)` で、止める薬剤のクラスのうちその中止の処置が列挙するもの (`Order.stop_action` の処置、なければその中止の理由の処置のうち薬剤のクラスを列挙するもの) と、処置の `spared_classes`。ほかのオーダーでは両方空。`complication_hold_on(orders, order, bleed_hold=None)` は、`orders` の中の、発注済みでそのオーダーより前の日付のそうしたマーカーに、そのオーダーの薬剤が属する保留クラスがあり、属さない免除クラスがあるか、または (Issue #4457) 入院の頭蓋内出血の保留 `bleed_hold` が、そのオーダーの時刻にその薬剤のクラスを除外する (`classes_held_for_stay`、アーキタイプの中止の保留を含む) かどうかである。日ループはそうしたオーダーを発注しない (`simulator/daily_loop.py::_place_medication_orders`、カウンタ `drug_safety_gate.placement.held_by_complication.<source>`)。合併症が保留した薬剤を入院中に再開する規則はない。合併症自身の治療の処置はハンドラが発注し (`blocked_by` の確認つき)、この確認は通らない。乱数は引かない。

Issue #4457: 入院の頭蓋内出血の保留。`record_stay_bleed_hold(current, stop_action, at)` は、入院にすでに保留があれば `current` を返し、そうでなければ `discharge_hold` を宣言する処置 (`hold_antithrombotics` だけ) に `StayBleedHold` (`clinosim/types/complication_discharge.py`: 処置・`at`・その `classes`・その `discharge_hold` の語句) を返し、それ以外は `None` を返す (`complication.stay_bleed_hold.recorded`)。治療ハンドラの `_run` は、各中止の処置のマーカーの後に、マーカーを書いたかどうかにかかわらず `ctx.record_bleed_hold(action, onset at order_hour)` を呼び、日ループのアーキタイプの中止は、アーキタイプの `stop_action` についてその中止のオーダー時刻に記録する。`classes_held_for_stay(hold, at=None)` が唯一の読み手で、`at` が省略されたか保留の時刻より前でなければ保留のクラスを、そうでなければ何も返さない (`complication.stay_bleed_hold.rules_out`)。`_start_complication_treatment` は、`blocked_by` の合併症が有効でないとき、発症日の `order_hour` でそれを読む。保留されたクラスの治療は発注せず、治療量の抗凝固薬が動いていない抗凝固薬については、`log_anticoagulation_withhold` が `intracranial_hemorrhage_withhold` の理由と阻害因子 (`intracranial_hemorrhage`) で、日なしで記録する。`hemorrhagic_transformation` は `start_anticoagulation.blocked_by` に入っていない。`complication_discharge_effects(..., bleed_hold=None)` はその保留をすべての寄与 (`ComplicationDischargeContribution`) に渡し、治療ハンドラはそれを `ComplicationDischargeEffects.bleed_hold` に置く (`combined_with` は最初のものを保つ)。いずれも乱数は引かない。

## 合併症の危険因子の述語 (Issue #4488)

疾患 YAML が `complications[].risk_factors[].condition` に書く名前は、一つの名前つき述語のレジストリ (`predicates.py`、`PredicateRegistry`) の項目で、`complication_risk_conditions.build_risk_factor_registry` が作り、エンジンが `RISK_FACTOR_PREDICATES` として保持する。レジストリは順序つきの段階のリストで、各段階は一種類の正確な名前の表か、名前の形を認識する族である。名前は、それを知る最初の段階の述語に解決される。段階は順に、`age_over_<N>`、`age_under_<N>`、`severity_severe` と `SEVERITY_ALIASES`、`female`、`immobility`、`immobility_days > <n>`、2 つのプロファイルの感受性、続いて正準の生理状態変数に対する `<variable> <op> <number>` (唯一のパーサー `parse_comparison`、小文字と `_` の名前と `<=`・`>=`・`<`・`>`)、`STATE_ALIASES`、`CONTEXT_RESOLVED`、`PATIENT_CONDITIONS`、`malnutrition` / `baseline_malnutrition`、患者レベルの重症度の語彙、そして `planned` の種別としての `CONTEXT_CONDITIONS`。`_evaluate_risk_condition` はその検索で、`planned` または未知の名前と、必要なものを読めない述語 (`ValueError`、`AttributeError`) は False になる。`validate_complication_risk_factors` (`load_disease_protocol` が呼ぶ) は、レジストリが知らない名前を、ファイルと `complications[i].risk_factors[j].condition` を名指しして拒否する。`planned_risk_factor_report` は、出荷されている YAML が使う `planned` の名前とその項目数を列挙する (現在の数は報告の結果である)。評価のたびに fired counter `complication.risk_factor.<kind>` を数え、True のときは `complication.risk_factor.<kind>.holds` も数える。特性テストが、状態・患者・日・重症度・文脈の固定の格子上で、出荷されているすべての名前、すべての語彙の名前、不正な文字列の集合が何に評価されるかを固定する。

## 重症度と経過アーキタイプの修飾の述語 (Issue #4489)

疾患 YAML の `severity.modifiers[].condition` と `archetype_modifiers[].condition` の条件名は、`modifier_conditions.py` の二つの名前つき述語のレジストリの項目である (前節の仕組み)。`SEVERITY_MODIFIER_PREDICATES` は一人の人物の記録を読む。段階は順に、`age_over_65` / `_75` / `_80` / `_85` (年齢 >= N)、`age_under_5`、`obesity` / `obesity_bmi_over_30` (BMI >= 30)、`smoking_current`、`multiple_comorbidities` (慢性疾患 3 つ以上)、`codes/data/valuesets.yaml` の患者の値集合、`archetype_history_conditions.yaml` の既往の名前と、以前の入院の回数の比較 (種別 `history`、`stay_count`。人物の記録から読む: 問題リスト・最新の縦断の病期・`visit_ledger.hospitalizations` のすべての入院。Issue #4676)、そして `planned` としての `RESERVED_INTRINSIC_CONDITIONS`。`planned` 以外のそのほかの名前は `PERSON_CONDITIONS` で、危険因子のレジストリも解決する。危険因子のレジストリは既往の名前も登録する。これらが変える抽出は中心化される。`disease.severity` はカテゴリの重みを `expected_severity_multiplier` (`reference_data/severity_modifier_expectation.yaml`) で割り、合併症の抽出は期待される危険因子の乗数で割る。`prior_history.seed_prior_history` は、シミュレーション期間より前の既往を入院時に書く (`reference_data/prior_history_prevalence.yaml`、Issue #4677)。`ARCHETYPE_MODIFIER_PREDICATES` は `ArchetypeFacts(profile, patient, admitted_on)` を読む。段階は、患者の `age`、プロファイルの `immune_reactivity` / `treatment_sensitivity`、人物のある疾患の以前の入院の回数 (`prior_dka_episodes`) に対する、比較 `<variable> <op> <number>` (唯一のパーサー `parse_comparison`、`\w+` の名前と `<=`・`>=`・`<`・`>`・`==`)、`PERSON_CONDITIONS`、`anticoagulant_use` (持参薬)、そして `reference_data/archetype_history_conditions.yaml` の既往の名前 (問題リストと、`admitted_on` 以前に退院した `visit_ledger.hospitalizations` の入院。Issue #4641)。`planned` の名前はなく、すべての名前が入院時に記録が持つものから評価される。`disease.severity.evaluate_condition` と `engine._eval_archetype_condition` はそれらの検索で、`planned` と未知の名前は False になる。`disease.severity._validate_severity_block` と `validate_archetype_modifiers` (`load_disease_protocol` が呼ぶ) は、レジストリが知らない名前を、ファイルと `severity.modifiers[i].condition` または `archetype_modifiers[i].condition` を名指しして拒否する。Issue #4489 以来、これには経過アーキタイプのどの段階も知らない変数に対する比較も含まれるが、出荷されている YAML にはそう書くものはない。依存の向きは disease -> clinical_course: `disease/severity.py` がこのモジュールを import し、clinical_course のどのモジュールも `disease.severity` を import しない。疾患の重症度の修飾の評価ごとに fired counter `severity.modifier.<kind>`、経過アーキタイプの修飾の評価ごとに `archetype.modifier.<kind>` を数え、True のときは `.holds` を加える。特性テストが、人物の格子とプロファイル x 患者の組の格子上で、出荷されているすべての名前・語彙の名前・端の文字列の集合が何に評価されるか、およびその格子上のすべての疾患の修飾後の重症度分布とアーキタイプの確率を固定する。

## 所有モジュールが評価する条件名と、厳密な名前の族 (Issue #4490)

疾患プロトコルの外にある二つの語彙は、その入力を所有するモジュールが評価する。機器の留置基準 (`devices.yaml`: `devices.<device>.placement_criteria[].any[]`、`device/engine.py::_evaluate_indications` が評価) と、問診の矛盾規則 (`hpi_pertinent_negatives.yaml`: `<disease>[].contradicted_by[]`、`document/narrative/_ros_contradictions.py` が評価)。これらの名前は同じレジストリ `predicates.NAMED_CONDITIONS` (`NamedCondition(name, owner, kind, used_in)`) の項目で、二つの読み込み時の検査は、許される名前を `named_conditions(DEVICE_PLACEMENT)` / `named_conditions(ROS_CONTRADICTION)` を通して読む。評価のコードはこのモジュールにはない。5 つの機器の名前はすべて `devices.yaml` で指名してよく、`high_respiratory_demand` も含む (機器の留置の適応に計算され記録されていたが、以前の名前の集合には載っていなかった)。数を持つ危険因子の名前の族 (`age_over_<N>`、`age_under_<N>`、`immobility_days > <n>`) は名前全体に一致するため、それらの形で始まるだけの名前 (`age_over_x`、`immobility_days >= 3`) は、受理されて常に False に評価されていたが、読み込み時に拒否されるようになった。出荷されている YAML にはそう書くものはない。すべての条件の語彙の規則は `docs/design-guides/condition-vocabulary-spec.md` にある。
