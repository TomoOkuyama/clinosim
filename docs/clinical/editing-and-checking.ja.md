# 臨床内容の編集、確認、提出

英語版: [`editing-and-checking.md`](editing-and-checking.md)。目次: [`README.ja.md`](README.ja.md)。

## 疾患ファイルの構成

入院疾患のファイルは、完結した 1 つのプロトコルです。見本は `clinosim/modules/disease/reference_data/sepsis.yaml` です。どのファイルも、冒頭に出典を書いたコメントがあり、続いて下のキーが並びます。最上位のキーを綴り間違えると、ファイルの読み込み時にプログラムが止まり、メッセージにファイル名が出ます。

| キー | 臨床的な意味 |
|---|---|
| `metadata` | ファイルの種類 (`protocol`)、名前、出典 |
| `disease_id`、`traits` | 識別子。プログラムが参照する臨床上の性質 (はい・いいえ。例 `emergency_priority`、`neurological_hypoperfusion`) |
| `chief_complaint` | 主訴 (`en` と `ja`) |
| `department`、`encounter_type`、`requires_surgery`、`minimum_severity`、`readmission_eligible` | 担当診療科、内科か外科か、入院に至る最低の重症度、再入院をモデル化するか |
| `medication_holds` | 入院時に保留する常用薬と理由 (例: 敗血症でのメトホルミン) |
| `icd_codes` | ICD-10 の主コードと、重みつきの派生 (例: 敗血症性ショック)。すべてのコードが `clinosim/codes/data/` のコード表にあること |
| `severity` | 軽症・中等症・重症の割合と、それを動かす患者因子 (年齢、肝硬変、腎疾患、悪性腫瘍) |
| `initial_state_impact` | 重症度別の、隠れた生理状態 (炎症、体液量、灌流、腎、肝、凝固、pH、アニオンギャップなど) の開始値。これは抽象的な状態で検査値ではありません。検査値とバイタルサインはここから導かれます |
| `order_protocols` | 入院時のオーダー (緊急度と確率つきの検査、画像、支持療法) と日々のモニタリング |
| `likelihood_ratios`、`diagnostic` | 所見が競合する各診断の確率をどう上下させるか。診断の難しさ |
| `expected_lab_distributions` | 経過記録が追う主要な入院時検査 |
| `drugs` | 国別 (`japan`、`us`) の第一選択と代替薬。用量、経路、腎機能による調整、妊娠時の安全性、経口への切り替えとその基準 |
| `target_los` | 重症度・国別の在院日数 (平均、標準偏差、最小、最大) |
| `outcome_benchmarks` | 国別の院内死亡率と 30 日再入院率。検証が照合する目標値 |
| `course_archetypes` | 名前のついた日ごとの経過 (順調な回復、一度悪化してから回復、治療抵抗性など)。確率、状態変数の日ごとの変化、日ごとのオーダー・治療の変更 |
| `archetype_modifiers` | 各経過型の確率を動かす患者因子 |
| `imaging_orders` | 日と重症度に応じて行う画像検査 |
| `complications` | 合併症ごとに、1 日の発生確率、発症の時期、乗数つきの危険因子、状態への影響、モニタリング検査、臨床で行う `actions` |
| `narrative` | 病歴の発症様式、経過型別の身体所見の文言、退院指導 (`en` と `ja`) |
| `implied_chronic_codes` | 入院で通常明らかになる慢性疾患の診断 |
| `planned` | まだモデル化されていない挙動の、書き手の意図。**どのコードもこれを読みません。`planned:` ブロックを編集しても出力は何も変わりません。** |
| 任意のキー | `procedure` (手術)、`external_cause` (外傷)、`causes_vte`、`acid_base_type`、`state_based_discharge`、`sequela_code`、`chronic_glycemic_control`、`antithrombotic_plan`、`ventricular_rate`、`admission_route`、`secondary_diagnosis` |

`causes_vte` や `causes_myocardial_injury` のようなフラグは、生成時に検査値を上げます。説明は [`SCENARIO_FLAGS.ja.md`](../../SCENARIO_FLAGS.ja.md) にあります。ファイル内で使う条件名 (`age_over_75`、`CKD`、`coagulation_status > 0.3`) は固定の一覧から選びます。[`docs/design-guides/condition-vocabulary-spec.ja.md`](../design-guides/condition-vocabulary-spec.ja.md) を参照してください。未知の名前は読み込みを止めます。

救急・外来の病態ファイル (例 `clinosim/modules/encounter/reference_data/renal_colic.yaml`) はより短い構成です。

| キー | 臨床的な意味 |
|---|---|
| `metadata`、`condition_id`、`icd10_code` | 識別子と診断 (熱傷と裂傷にはコードがなく、別の場所で重症度に応じてコード化される) |
| `chief_complaint` | 主訴 (`en` と `ja`) |
| `encounter_type`、`department`、`disposition`、`min_age` | 救急か外来か、担当診療科、通常の転帰、対象となる最低年齢 |
| `severity_distribution`、`ed_stay_hours`、`initial_state_impact` | 重症度の割合、ED の滞在時間、開始時の状態 (疼痛など) |
| `workup` | バイタルサイン、確率つきの検査、画像、ベッドサイド検査 |
| `treatment` | ED の治療。それぞれに `intent` (文言は `clinosim/locale/shared/treatment_intents.yaml`) |
| `discharge_instructions`、`follow_up`、`discharge_prescriptions` | 患者への説明、フォローアップ先、持ち帰りの処方 |
| `probability`、`age_distribution`、`seasonal` | 発生頻度、年齢分布、月ごとの季節性 |
| `narrative` | 記録の文言 |
| `planned` | 上と同じくコードは読まない |
| まれなキー | トリアージレベル、重症度別の転帰、処置、定期またはスクリーニングのスケジュール、慢性疾患に伴う受診、診断の派生、新生児用のキー |

## 出典の書き方

新しい編集では、1 つの書き方に統一します。ファイルの `metadata` の中に、構造化した `sources` のリストを置きます。`clinosim/datafiles.py` の `DataSource` で定義されており、受け付けるフィールドは次のとおりです。

| フィールド | 必須 | 意味 |
|---|---|---|
| `id` | はい | ファイル内で重複しない短いラベル |
| `kind` | はい | `guideline`、`label`、`statistic`、`paper`、`terminology`、`other` のいずれか |
| `title` | はい | 文書の題名と発行元 |
| `version` | いいえ | 版、年、バージョン |
| `read_on` | いいえ | 読んだ日 (`2026-12-10`) |
| `url` | いいえ | アドレス |

例:

```yaml
metadata:
  kind: protocol
  name: heart_failure_exacerbation
  sources:
    - id: hf-guideline
      kind: guideline
      title: "読んだガイドラインの題名と発行学会"
      version: "読んだ版または年"
      read_on: 2026-12-10
```

ルール:

- **実際に読んだものだけを引用します。** 記憶や、又聞きの要約から引用しないでください。添付文書は、規制当局のサイト (DailyMed、PMDA) で読めます。出典を読めなかったときは、PR にそう書き、値は変えないか、出典なしとして挙げてください。
- 出典はファイル単位で、1 つの数値を指すものではありません。どの値がどの出典に由来するかは PR に書きます。既存のファイルは混在した書き方をしています (冒頭コメント、自由記述の `metadata.source`、ルールごとの `source:` 文字列、長期経過ファイル末尾のリスト)。移行は不要ですが、PR で変更するファイルには構造化した項目を加えてください。`source: clinosim` は既定のプレースホルダで、出典ではありません。
- `sources` の形式が不正だと、読み込みが止まりファイル名が示されます。

## コードを書かずに変更を確認する

コマンドは `clinosim` です (パッケージと一緒にインストールされます)。ソースの取得物からは、`PYTHONPATH=. python -c "from clinosim.simulator.cli import main; main()"` に続けて同じ語を書いても同じことができます。どのコマンドも `--help` でオプションが分かります。全一覧は [`docs/reference/cli.ja.md`](../reference/cli.ja.md) にあります。

| 知りたいこと | コマンド | 分かること |
|---|---|---|
| どの疾患・病態が、どのファイル名で存在するか | `clinosim list-diseases` | すべての入院疾患プロトコルと救急・外来の病態を、ファイル名と主訴つきで一覧表示します。読み込めないファイルがあると、そのファイル名を出して止まります |
| 1 つの疾患が生成できるか、強制したシナリオがどう見えるか | `clinosim test-disease sepsis --severity severe --archetype treatment_resistant -n 3 --country JP` | ファイルを読み込み (スキーマの誤りはここで止まりファイル名が出る)、指定した重症度と経過で患者を生成し、患者ごとにバイタルサイン、検査、薬剤、合併症、水分出納の要約を表示します。`--format fhir-r4 -o <フォルダ>` を付けると完全な記録が書き出され、オーダー、薬剤、検査、記録文を読めます |
| 1 つの救急・外来の病態が生成できるか | `clinosim test-encounter renal_colic --age 35 --sex F --country JP` | 病態ファイルについて同じことを行う |
| コホート全体が臨床的に整合しているか | `clinosim simulate -p 500 -s 1 --country JP --format fhir-r4 -o <フォルダ>` に続けて `clinosim eval -d <フォルダ>` (臨床の検査だけなら `--only-axes clinical`、問題があれば失敗させるなら `--strict`) | 生成したコホートを、構造、臨床的な整合性 (たとえば病態と検査、ワルファリンと INR)、国のプロファイルで採点します。各検査の説明は [`docs/eval-rules.ja.md`](../eval-rules.ja.md) にあります |
| 記録文が記録と一致しているか | `clinosim check-narratives --cif-dir <フォルダ> --version <記録文のバージョン>` | 生成された記録文の 5 つの意味的な検査 |
| 在院日数や死亡率が公表されたベンチマークに合うか | `clinosim validate -p 5000 --country JP` | 生成した集団を `clinosim/modules/validator/reference_data/los_benchmarks.yaml` のベンチマークと比較します。データを生成する処理で、構文の検査ではありません |
| ファイルがモデルと、そのモジュールのテストに合うか | `python -m pytest tests/unit/modules/disease -q -n 3` (フォルダはご自身のモジュールに置き換え) | 疾患のテストには、未知のキーや疾患別の表の検査が含まれます |

存在するものを一覧するには、フォルダ (`clinosim/modules/disease/reference_data/` と `clinosim/modules/encounter/reference_data/`) か [診療科別](specialties.ja.md) を見てください。出力フォルダとシード値 `-s` は自分で決め、古い出力フォルダを再利用しないでください。

変更後は、必ず 1 人分の生成された患者を読んでください。検査は構造には強く、意味には弱いからです。

### 読み込み時に検査されるものと、されないもの

| ファイルの種類 | 読み込み時に検査されるか |
|---|---|
| 入院疾患のファイル (`clinosim/modules/disease/reference_data/`) | される。綴り間違いや未知のキー、誤った型、未知の条件名、不正な薬剤ブロックは読み込みを止め、ファイル名が出る。モデルは `clinosim/modules/disease/protocol.py` の `DiseaseProtocol` |
| 救急・外来の病態ファイル (`clinosim/modules/encounter/reference_data/`) | される。`clinosim/modules/encounter/protocol.py` の `EncounterConditionProtocol` による |
| `clinosim/modules/*/reference_data/` と `clinosim/simulator/reference_data/` のその他のファイル | される。それぞれにモデルがあり、不正なキーや型は読み込みで失敗する |
| locale のファイル (`clinosim/locale/`) | 一部のみ。約 160 ファイルはどのモデルにも検証されず、`tests/unit/unvalidated_locale_yamls.txt` に一覧がある。基準範囲、コード対応、発生率の表、文言の表でキーを綴り間違えても気付かれずに通り、その値が使われないだけになる |
| コード表 (`clinosim/codes/data/`) | モデルなし。テストが `clinosim/codes/authoritative/` の公式スナップショットと照合するが、表示名の誤記や誤った対応は通る可能性がある |
| 長期経過のパターンファイル (`clinosim/locale/shared/longitudinal/`) | パターンが使われるとき、専用のローダが検査する |
| 検証されるファイルの自由形式の部分 | 任意の形を受け付けるフィールドがある (開いた対応表として型づけされたブロック。たとえば `narrative` の一部)。その中の誤記は気付かれずに通る |
| `planned:` ブロック | 読まれず、検査されず、影響もない |

したがって、locale のファイル、コード表、自由形式の文を編集した後は、その値を使うはずの患者を生成し、値が現れることを確認してください。

## コードにあるものと、変更の依頼方法

次の臨床ルールは Python の定数またはロジックで、データとして編集できません。変更を依頼するには、ルール、提案する値、読んだ出典を書いて [臨床データ訂正 issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) を起こしてください。重大度の定義は [`docs/development/issue-severity.ja.md`](../development/issue-severity.ja.md) にあります。

| 臨床ルール | ファイル | 決めていること |
|---|---|---|
| 患者の状態からの検査値とバイタルサイン | `clinosim/modules/physiology/_lab_derivation_thresholds.py`、`_vital_signs_thresholds.py`、`_state_coupling_thresholds.py`、`_coupling_coefficients.py`。ロジックは `clinosim/modules/physiology/engine.py` | 隠れた状態を検査値やバイタルサインに変えるすべての係数と、状態どうしの影響。意図的に名前つきの定数として保たれている。臨床の方は、疾患ファイルの疾患の経過を通じてこれを動かす |
| 放射線レポートを持つ疾患 | `clinosim/modules/imaging/engine.py` (`SUPPORTED_IMAGING_DISEASES`)。オーダー名の認識は `clinosim/modules/imaging/inference.py` | 新しい疾患では、この一覧を `impression_templates.yaml` と併せて編集する |
| 疾患ファイル内の条件名の意味 (`CKD`、`immunosuppressed`、`age_over_75`、低栄養の BMI、薬効分類) | `clinosim/modules/clinical_course/complication_risk_conditions.py`、`modifier_conditions.py` | 条件名の背後にあるカットオフと薬効分類の一覧 |
| 合併症の `actions` の項目が行うこと (ICU 転棟、気道、非侵襲的換気、オーダー中止) | `clinosim/modules/clinical_course/complication_actions.py`、`clinosim/modules/clinical_course/complication_handlers/` | 合併症に対する治療の反応 |
| 入院全体の閾値: 退院、再入院、死亡の重みづけ、安全上の限界 | `clinosim/simulator/_discharge_gate_thresholds.py`、`_daily_loop_thresholds.py`、`_stay_thresholds.py`、`_ed_thresholds.py`、`_outpatient_thresholds.py`。`clinosim/modules/clinical_course/_clinical_course_thresholds.py` | 患者がいつ退院できるか、入院が日ごとにどう進むか |
| 退院可能の基準 | `clinosim/modules/clinical_course/discharge_criteria.py` | 基準の一覧はコード。国別の数値は `clinosim/locale/us/care_practice.yaml` と `clinosim/locale/jp/care_practice.yaml` にある |
| バイタルサインの測定頻度 | `clinosim/simulator/_vitals_schedule_thresholds.py` | [看護](nursing.ja.md) を参照 |
| Braden、Morse、GCS の計算式 | `clinosim/modules/observation/_nursing_score_thresholds.py` | [看護](nursing.ja.md) を参照 |
| 狭域抗菌薬の既定用量 | `clinosim/modules/antibiotic/_narrow_dose_defaults.py` | バンコマイシン、ピペラシリン・タゾバクタム、メロペネムなどの用量 |
| 手術、ベッドサイド処置、リハビリの時期 | `clinosim/modules/procedure/_surgery_thresholds.py`、`_bedside_thresholds.py`、`_rehab_thresholds.py` | |
| 酸素投与デバイスの段階 | `clinosim/modules/critical_care/_oxygen_therapy_thresholds.py` | |
| 気道、ショック、ICU への段階的対応 | `clinosim/modules/critical_care/escalation.py`、`_critical_care_thresholds.py` | |
| トリアージの疼痛モデル | `clinosim/modules/triage/_triage_thresholds.py` | |
| 抗血栓薬の分類、退院時の薬剤整理 | `clinosim/simulator/antithrombotic_plan.py`、`clinosim/simulator/discharge_rx.py` | |
| 慢性疾患の病期が生理状態になる仕組み | `clinosim/modules/patient/_patient_activator_thresholds.py` | |
| 健診の割合と年齢 | `clinosim/modules/health_checkup/engine.py` | |
| 記録が「上昇」「著明」と呼ぶ基準 | `clinosim/modules/document/narrative/_narrative_interpretation_thresholds.py` | |
| 分娩と周産期の合併症 | `clinosim/simulator/perinatal.py`、`clinosim/simulator/_perinatal_complications.py` | |
| 国別の検査・薬剤のコーディング | `clinosim/countries/jp/lab_coding.py`、`drug_order_code.py`、`drug_system.py` | |

## 提出

1. GitHub でリポジトリをフォークし、変更用のブランチを作ります (1 ブランチにつき 1 つの臨床テーマ)。
2. ファイルを編集し、出典を追加し、上の確認を実行します。
3. sign-off の行を付けてコミットします。`git commit -s -m "fix(heart-failure): ..."`。sign-off (Developer Certificate of Origin) は変更を提供する権利があることの表明で、すべてのコミットに必要です。実患者のデータは使わないでください。
4. プルリクエストを開きます。本文に、読んだ出典、変更前後の値、生成された記録で確認したことを書きます。
5. 自動テストを待ちます。失敗したテストのメッセージには、不足しているファイルや表が示されます。新しい項目の場合は、該当する [recipe](../recipes/README.ja.md) にすべてが載っています。

詳細とリポジトリの規則は [`CONTRIBUTING.ja.md`](../../CONTRIBUTING.ja.md) にあります。変更に開発者が必要なとき、または迷うときは、代わりに臨床データ訂正フォームで issue を起こしてください。
