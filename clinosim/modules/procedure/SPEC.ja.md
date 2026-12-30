# procedure — 手術・手技のワークフロー

> 実装済みの API・ファイル・呼び出し元は [`README.ja.md`](README.ja.md) にあります。このページは振る舞いを定めます。設計したが未実装のものは末尾の「未実装」にまとめています。

## 目的
入院の手技記録を生成する。手術を要するプロトコルの手術 1 件、疾患と重症度に応じたベッドサイドおよびインターベンションの手技、気道の閾値を越えたときの気管挿管、術後の理学療法セッション。

## 入力
- 患者 (年齢・慢性疾患)、疾患 ID、encounter ID と入院時刻、重症度、国
- 疾患プロトコルの `procedure` ブロック (`type`、`typical_duration_minutes`、`estimated_blood_loss_ml`、`anesthesia`、`time_to_surgery`、`approach`、`implants`、`alternatives`、`by_diagnosis`。検証は `disease/protocol_blocks.py`)
- 手技カタログ (`clinosim.codes.procedures`、`codes/data/clinosim-procedure-catalog.yaml`) と `reference_data/procedure_rules.yaml`
- `locale/<cc>/care_practice.yaml` (`time_to_surgery_hours`、`rehab_session_minutes`)
- 呼び出し側が渡す入院の乱数と、simulator が割り当てる実施者 ID (主治医・執刀医・麻酔科医・リハビリ療法士)

## 出力
- `ProcedureRecord` と `RehabSession` (`clinosim/types/procedure.py`)
- 手術では、呼び出し側が適用する生理の変化量 (`state_impacts`)

## 依存
- `disease` (プロトコル、脳卒中の病変側)、`imaging` (股・膝・手首の手術の側)、`document` (encounter 条件のための疾患診察文)、`encounter` (条件 ID)、`clinosim.codes` (手技カタログと SNOMED メタデータ)、`locale` (診療慣行、コード対応表)
- 呼び出し元は `simulator/inpatient.py` (手術・ベッドサイド・リハビリ)、`simulator/emergency.py` (ベッドサイド)、`simulator/daily_loop.py` (気管挿管)

## 仕様

### 手術 (`simulate_surgery`)
プロトコルの `requires_surgery` がその入院の診断に対して成り立つとき `simulator/inpatient.py` が呼ぶ (`surgery_for_diagnosis`。プロトコルは `procedure.by_diagnosis` で診断ごとに術式を指定、または手術なしにできる)。手術室数は病院運営設定の `resource_capacity.operating_rooms` (既定 2)。プロトコルのキーが上書きしない限り、値は `reference_data/procedure_parameters.yaml` にある (手術・ベッドサイド処置・リハビリ。`_parameters.py` が読み込む)。状態への影響の係数は `_surgery_thresholds.py` にある。
- 手術までの時間: 正規分布の 1 回の抽出。`care_practice.yaml` の国の既定 (平均・SD・下限、時間単位。日本 48・24・12、米国 24・12・6)、またはプロトコルの `procedure.time_to_surgery.<country>` (`mean_hours`、`sd_hours`。宣言した平均の半分が下限より低ければ、下限はその値に下がる)。
- 手術時間: 正規分布の抽出。プロトコルの `typical_duration_minutes`、なければ 90 分 (SD 30)。最低 30 分。
- 麻酔: プロトコルの `anesthesia` の文 (既定 "spinal or general")。脊椎麻酔を許すなら確率 0.6 で脊椎麻酔、それ以外は全身麻酔。
- ASA クラス: 既定は 2。慢性疾患 2 つ以上または 80 歳以上で 3。慢性疾患 3 つ以上かつ 85 歳以上で 4。
- 推定出血量: 正規分布の抽出。プロトコルの `estimated_blood_loss_ml`、なければ 300 mL (SD 150)。最低 50 mL。
- 術中合併症: 過剰出血が確率 0.03 (出血量は 2 倍)、麻酔による低血圧が確率 0.01。転帰は合併症なしなら「success」、あれば「partial」。合併症ごとに SNOMED コードがある (`codes/data/procedure-snomed-metadata.yaml`)。
- 術式: プロトコル自身の `procedure` (`by_diagnosis` の診断別の上書きを統合) か、`alternatives` から確率で選んだ一つ (大腿骨近位部骨折: ORIF か人工骨頭置換。選択肢が implant の選択を持つときは implant も抽出)。コード (日本は K コード、米国は CPT)、手術の `approach`、`implants_used` (プロトコルの一覧、なければカタログ)、`specimens_sent` (カタログ)、手術室 (`loc-or-N`、N は室数から抽出) を記録する。側・アクセス部位・標的血管は `details.procedure_details` から (脳卒中の病変側や撮像した側など、入院の正準の側があればそれを使い、なければ 1 回抽出)。
- 状態への影響: 出血量が 200 mL を超えると `anemia_level` に +`EBL / 5000`、`volume_status` に +0.10、`inflammation_level` に +0.10、出血量が 800 mL を超えると `perfusion_status` に -0.10。
- 出血量と ASA クラスを記録するのは手術だけで、ほかの `ProcedureRecord` では未設定のまま。

### ベッドサイドとインターベンションの手技 (`generate_bedside_procedures`)
`reference_data/procedure_rules.yaml` の規則 (`bedside_rules` は疾患 ID で照合。`isolated_rules` はペースメーカー・開頭術・イレウス管・腸切除で、2 番目のループで抽出。急性心筋梗塞のステント・バイパスはここではなく `revascularization.yaml` が決める) が、候補の手技ごとに基準確率を与える。一致した規則の最大値に重症度 (重症 1.3、中等症 1.0、軽症 0.5、上限 1) を掛け、1 回抽出する。発生した手技は入院の `max(0.5, Exp(平均 6))` 時間後に置き、所要時間は正規分布 (カタログの `duration_minutes`、既定 30 分・SD 10・最低 10)。コード・名称・麻酔はカタログから、実施者はその encounter の主治医。その国のコードがない手技も記録するが、isolated のインターベンションはコードがなければ発生させない。

### 気管挿管 (`build_intubation_procedure`)
気道の閾値を越えたとき daily loop が作る。CPT 31500 / K コード J044、鎮静、カタログの平均所要時間、乱数は引かない。

### リハビリ (`generate_rehab_sessions`)
手術を受けた入院に対し、術後 1 日目から入院の目標在院日数まで 1 日 1 回の PT セッション。初日は必ず実施し、以降の日は確率 0.1 で休む。セッション時間は国の `rehab_session_minutes` (日本 40 分、米国 30 分)、開始は 10:00。活動はフェーズごとの 3 つ。早期は 3 日目まで (ベッド上運動・座位・介助立位)、中期は 14 日目まで (歩行器歩行・階段練習・移乗練習)、後期はそれ以降 (自立歩行・ADL 練習・階段昇降)。疼痛は正規分布 (平均 `4 - 0.1 x 日数`、SD 1.5) を 0-10 に丸め、6 を超えると参加度は「fair」。確率 0.05 で拒否 (経過は「unable_to_assess」)。それ以外は 3 日目を過ぎれば「improved」、それ以前は「stable」。`therapist_id` はその入院の名簿上の理学療法士 (`staff.assign_rehab_therapist`) で、呼び出し側が渡す。`RehabSession` は `session_id`、`therapy_type`、`therapist_id`、`session_datetime`、`duration_minutes`、`day_post_op`、`activities`、`patient_participation`、`pain_score`、`functional_progress` を持つ。

### 手術の記録
- 部位の詳細 (Issue #3549): 左右のある部位の手術 (開頭術・関節形成術・骨折固定) の側、PCI の動脈アクセス部位と標的血管、中心静脈カテーテルの挿入静脈 (と側)。手技記録に残し、手術記録・手技記録の文に書く。
- 手術記録・手技記録には、implant (空なら「none」)、検体、カタログの項目の `aftercare` カテゴリによる術後の計画を載せる。

## 未実装
当初の設計は、コードより広い範囲を述べていた。オーダーから術前評価・同意・日程調整・麻酔・PACU・病棟への帰室へ進むワークフローの状態機械と、その出力 `AnesthesiaRecord`・`PreOpAssessment`・`PostOpOrder`・`ProcedureComplication`、オーダーモジュールから駆動する `execute_procedure` の入口。手技モジュールによる術後合併症 (手術部位感染・DVT/PE・悪心・尿閉・せん妄・創離開) の抽出。術中の影響を `InterventionEffect` として扱うこと (推定出血量 800 mL 超での輸血、術中輸液)。集団全体の ASA クラス分布。日本と米国での同意・外科医の階層・麻酔スタッフの違い。手術室の日程調整・PACU の待ち行列・緊急手術による待機症例の繰り下げ。OT・ST のセッションとリハビリ病院。FIM の採点と大腿骨近位部骨折の FIM 推移。入院の術後合併症は、疾患プロトコルの clinical_course の合併症ブロックから生じる ([clinical_course の SPEC](../clinical_course/SPEC.ja.md) を参照)。
