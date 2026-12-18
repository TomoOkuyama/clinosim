# validator — 整合性検証と現実性ベンチマーク

> 実装済みの API・ファイル・呼び出し元は [`README.ja.md`](README.ja.md) にあります。このページは振る舞いを定めます。設計したが未実装のものは末尾の「未実装」にまとめています。

## 目的
生成した cohort (`CIFDataset`) に対し、報告だけを行う二つの検証を実行する。
1. **集団レベルの現実性ベンチマーク** (`benchmarks.run_benchmarks`): cohort の 6 つの統計量を期待値と範囲に照らす。
2. **レコード単位の整合性検査** (`consistency.run_consistency_checks`): 入院レコードに対する 9 つの規則ベースの不変条件。

どちらもデータは変えない。報告を返し、呼び出し側が表示する (`clinosim validate`) か検証する (エンドツーエンドのテスト)。

## 入力
- `CIFDataset` (`clinosim/types/output.py`) と国 (`"US"` または `"JP"`)
- `reference_data/los_benchmarks.yaml` (国別の在院日数ベンチマーク)

## 出力
- `BenchmarkReport`: `BenchmarkResult` (名前・指標・生成値・期待値・期待範囲・判定・乖離率 %) の一覧と、pass / warn / fail の件数・合格率
- `ConsistencyReport`: `ConsistencyIssue` (患者 ID・重大度 `error` または `warning`・検査名・メッセージ) の一覧、検査した患者数と実行した検査数、error と warning の件数

## 依存
- `observation` (`PHYSIOLOGIC_LIMITS`、`canonical_lab_name`)、`clinical_course` (`complication_names`)、`clinosim.codes` (`has_drug`、`code_exists`、`is_icd10_shaped`、`SURGICAL_PROCEDURE`)、`disease` と `encounter` (宣言済みの ID)、`pediatric` (スケジュールのラベル)

## 仕様

### ベンチマーク
生成値が期待範囲内なら pass、範囲を `[0.5 x 下限, 1.5 x 上限]` に広げた範囲内なら warn、それ以外は fail。乖離率は `|生成値 - 期待値| / 期待値` の百分率。行は次のとおり (期待値、範囲)。
- `mean_age` (72、60-82 歳) と `male_ratio` (0.55、0.40-0.70): 全レコード対象。
- `median_los` と `mean_los`: 在院日数が正の入院 encounter (入院から退院までの暦日数) を対象に `los_benchmarks.yaml` から。米国は中央値 4.5 (3-7)・平均 5.8 (3-8) 日、日本は中央値 14 (10-20)・平均 15.7 (10-22) 日。エントリのない国は `KeyError`。
- `mean_labs_per_patient` (50、20-100) と `mean_vitals_per_patient` (42、15-80): レコードあたり。
在院日数以外の期待値と範囲は `benchmarks.py` の定数で、出典は付いていない。`mean_age` の行は「入院した肺炎患者の平均年齢」と名付けられているが、cohort 全体に適用される。空の cohort では空の報告になる。

### 整合性検査
最初の encounter が入院のレコードすべてに実行する (`checks_run = patients_checked x 9`。`country` は受け取るが使わない)。

| 検査名 | 重大度 | 規則 |
|---|---|---|
| `discharge_hgb` | error | 生存退院 (死亡でなく退院が記録済み) の患者の最終ヘモグロビンが 7.0 g/dL 以上。ヘモグロビン = max(3.0, 基準値 x (1 - 0.7 x 最終 `anemia_level`))、基準値は男性 15・それ以外 13 |
| `deceased_disposition`、`alive_but_expired` | error | 死亡レコードの転帰は `exp`、`exp` になるのは死亡レコードだけ |
| `lab_range` | warning | 数値の検査値がすべて、正規化した検査名の `PHYSIOLOGIC_LIMITS` (`observation/reference_data/lab_constants.yaml`) の内側 |
| `anticoag_in_ich`、`metformin_in_acute` | error | 出血性脳卒中で、意図が HELD でない抗凝固薬のオーダーがない。ground-truth の疾患または合併症が糖尿病性ケトアシドーシス・敗血症・急性膵炎・急性腎障害のとき、有効な (中止・停止でなく、意図が保留でない) メトホルミンのオーダーがない |
| `surgery_no_code`、`surgery_no_approach` | warning | 手術カテゴリの手技に手技コードとアプローチがある |
| `los_mismatch` | warning | 暦日の在院日数と、生理状態の数から 1 を引いた値の差が 1 日以内 |
| `vital_range` | warning | 最初の 5 組のバイタルで、心拍数 20-250、収縮期血圧 40-300、SpO2 50-100 |
| `bph_in_female` | error | 女性患者に前立腺肥大症 (N40) がない |
| `ground_truth_namespace` | error | `ground_truth_diseases` の値がすべて宣言済みの種別を持つ (`event_refs.event_ref_kind`: 疾患 ID、encounter 条件 ID、イベントラベル、小児スケジュールのラベルまたは `unknown_*`、登録済みの ICD-10 / ICD-10-CM コード) |

## 未実装
当初の設計は、コードより広い範囲を述べていた。観察・生理の時系列の検証 (`ObservationTimeline`、`PhysiologicalTimeSeries`)、1 時間あたりの変化率の上限 (CRP・クレアチニン・体温・ヘモグロビン)、相互排他規則 (WBC と CRP、pH と呼吸数、ショックと血圧)、対応の記録を確かめるパニック値の検査、時刻順・因果順 (抗菌薬の前に培養) ・スタッフの妥当性の検査、修正案つきの `ValidationReport` と自動修正、LLM による臨床レビュー (`CONSISTENCY_REVIEW`)、Tier 2 の臨床パターン検証と Tier 3 の専門家ブラインドテスト、疾患別の率 (死亡・ICU 転棟・再入院・合併症) のベンチマークと JSON のベンチマーク報告である。構造・臨床・ロケールの軸による cohort の採点は `clinosim eval`、モジュールの監査は `clinosim audit` が担う (validator の README を参照)。
