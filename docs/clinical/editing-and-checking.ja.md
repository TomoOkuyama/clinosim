# 臨床内容の編集、確認、提出

英語版: [`editing-and-checking.md`](editing-and-checking.md)。目次: [`README.ja.md`](README.ja.md)。

## 疾患ファイルの構成

入院疾患のファイルは、完結した 1 つのプロトコルです。見本は `clinosim/modules/disease/reference_data/sepsis.yaml` です。どのファイルも、冒頭に出典を書いたコメントがあり、続いて下のキーが並びます。最上位のキーを綴り間違えると、ファイルの読み込み時にプログラムが止まり、メッセージにそのキー名が出ます ([変更がチェックに失敗したとき](when-a-check-fails.ja.md) 参照)。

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
| `order_protocols` | 入院時のオーダー (緊急度と確率つきの検査、画像、支持療法) と日々のモニタリング。支持療法の行の `type` は小文字の語を `_` でつなぎます (`fall_precautions`)。大文字で書くのは一覧にある略語だけです (`IV_fluid`、`NPO`、`DVT_prophylaxis`、`O2`)。別の綴り (`iv_fluid`) は読み込み時に止まり、書くべき綴りが表示されます。 |
| `likelihood_ratios`、`diagnostic` | 所見が競合する各診断の確率をどう上下させるか。診断の難しさ |
| `expected_lab_distributions` | 経過記録が追う主要な入院時検査 |
| `drugs` | 国別 (`japan`、`us`) の第一選択と代替薬。用量、経路、腎機能による調整、妊娠時の安全性、経口への切り替えとその基準。`route` は大文字のトークンで書きます (`PO`、`IV`、`SC`、`IM`、`SL`、`PR`、`INH`、`NEB`、`OPH`、`TOPICAL`、`TRANSDERMAL`、`NASAL` など)。`inhaled` のような別の綴りは読み込み時に止まり、書くべきトークンがメッセージに出ます。`frequency` は周期を小文字 (`daily`、`bid`、`q6h`) で、頓用を `PRN` と書きます (`q6h PRN`)。`BID` や `prn` は同じように読み込み時に止まります |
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

`causes_vte` や `causes_myocardial_injury` のようなフラグは、生成時に検査値を上げます。説明は [`SCENARIO_FLAGS.ja.md`](../../SCENARIO_FLAGS.ja.md) にあります。ファイル内で使う条件名 (`age >= 75`、`ckd`、`coagulation_status > 0.3`) は固定の一覧から選びます。[`docs/design-guides/condition-vocabulary-spec.ja.md`](../design-guides/condition-vocabulary-spec.ja.md) を参照してください。未知の名前は読み込みを止めます。

数値の限界は必ず比較式で書き、名前の中には入れません: `age >= 75`、`bun > 80` (入院中の最新の BUN)、`icu_days > 7` (ICU 在室が 7 日を超える)。比較できる語も固定の一覧で、一覧にない語の比較式は読み込みを止めます。`age >= 75` のような比較式は半角文字で打ちます。日本語入力をオフにして (「英数」キー)、`>` (Shift + `.`) と `=` を 2 つのキーとして続けて打ちます (`<` は Shift + `,`)。エディタのフォントによっては、2 文字の `>=` が 1 つの `≥` の形に描かれます (合字)。その場合もファイルの中身は 2 文字で、正しい書き方です。全角文字や 1 文字の `≥` / `≧` で打ってしまった場合は、読み込みが止まり、書くべき文字列がメッセージに出ます。そのままファイルにコピーできます: `unknown severity modifier condition 'age ≧ 75'; write 'age >= 75'`。

救急・外来の病態ファイル (例 `clinosim/modules/encounter/reference_data/renal_colic.yaml`) はより短い構成です。

| キー | 臨床的な意味 |
|---|---|
| `metadata`、`condition_id`、`icd_code` | 識別子と診断 (熱傷と裂傷にはコードがなく、別の場所で重症度に応じてコード化される) |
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
| `kind` | はい | `guideline`、`label`、`statistic`、`paper`、`terminology`、`modelling_choice` (外部の出典がない)、`other` のいずれか |
| `title` | はい | 文書の題名と発行元 |
| `version` | いいえ | 版、年、バージョン |
| `read_date` | いいえ | 読んだ日 (`2026-12-10`) |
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
      read_date: 2026-12-10
```

ルール:

- **実際に読んだものだけを引用します。** 記憶や、又聞きの要約から引用しないでください。添付文書は、規制当局のサイト (DailyMed、PMDA) で読めます。出典を読めなかったときは、PR にそう書き、値は変えないか、出典なしとして挙げてください。
- 出典はファイル単位で、1 つの数値を指すものではありません。どの値がどの出典に由来するかは PR に書きます。既存のファイルは混在した書き方をしています (冒頭コメント、自由記述の `metadata.source`、ルールごとの `source:` 文字列、長期経過ファイル末尾のリスト)。移行は不要ですが、PR で変更するファイルには構造化した項目を加えてください。`source: clinosim` は既定のプレースホルダで、出典ではありません。
- `sources` の形式が不正だと、読み込みが止まりファイル名が示されます。

## 書く内容のルール

### 国ごとに異なる値: その国自身の出典を引用する

国ごとの値 (疾患ファイルの `japan` と `us` の枠、`clinosim/locale/jp/` や `us/` の locale ファイル) は、その国自身の出典から引用します。

| | 日本 | 米国 |
|---|---|---|
| 薬剤の用量、投与経路、腎機能による調整、禁忌 | PMDA の添付文書、または該当する日本の学会のガイドライン | FDA ラベル (DailyMed)、または該当する米国のガイドライン |
| 疾患の管理 | 日本の学会のガイドライン | 米国の学会のガイドライン |
| 在院日数、死亡率、各種の率 | 日本の統計 (たとえば厚生労働省の調査) | 米国の統計 (たとえば HCUP、CDC) |

もう一方の国の出典がそう書いているからといって、米国の値を日本の枠に、あるいはその逆に持ち込まないでください。診療が国で異なる場合 (一方でのみ承認された用量、未発売の薬剤) は、その違い自体が内容です。国ごとの枠に記録してください。読んだ出典が、ファイルにある値や、もう一方の国の出典と食い違うときは、PR の本文に書いてください。両方の出典を挙げ、両方の値を引用し、どちらを適用したかとその理由を書きます。本当に食い違う場合はメンテナが判断します。ご自身で解決する必要はありません。

### 外部の出典がない値は「モデリング上の選択」と明記する

公表された出典がない数値もあります。シミュレーションに値が必要なために存在するもの (確率表の重み、レジメンの来院間隔など) です。データファイルは値のそばのコメントでそのことを述べます ("a modelling choice" や "a modelling assumption")。そのようなコメントを持つファイルは、kind が `modelling_choice` の `metadata.sources` の項目も持ち、一覧できるようになっています (`python scripts/check_yaml_headers.py --modelling-choices`)。同じようにしてください。

- 値のそばに、たとえば `# modelling choice, no external source` というコメントを書き、その値がなぜ妥当かを添えます。
- 作り物の引用を `metadata.sources` に入れたり、`source: clinosim` のようなプレースホルダを残したりしないでください。
- どの値がモデリング上の選択かを PR の本文に書きます。出典がまだ欲しい間は、メンテナが `needs-source` ラベルを付けます。後で出典が見つかれば、`metadata.sources` に追加し (kind は `guideline`、`label`、`statistic`、`paper`)、コメントを外します。
- モデリング上の選択は臨床的な主張ではありません。出典が述べている値を変えるために使わないでください。出典のある値は、その出典によってのみ変更します。

### 書く YAML のコメントとヘッダ

すべての YAML は、7 つのラベル付きコメント行 (`What it is`, `Affects`, `Read by`, `How to edit`, `Units`, `Source`, `Terms`) で始め、医療の外の読者にも分かるようにします。医学用語・略語の初出、単位が自明でない数値、列挙値、順序に意味のあるリストにはコメントを付けます。レビュー項目: 変更が触れた YAML のヘッダを読み、平易な英語で、単位と出典が書かれ、冒頭に Issue 番号がないことを確かめます。規則は [`documentation-and-code-quality-policy.ja.md`](../design-guides/documentation-and-code-quality-policy.ja.md) §4.1、共通用語は[用語集](../reference/glossary.ja.md)にあり、機械的な部分は `python scripts/check_comments.py --ratchet` で確認できます。

### 日本向けの内容の日本語表記

日本語の出力は、日本の電子カルテのように読めるものにします。

- 臨床内容 (疾患、薬剤、処置、所見、指示の名称と文) は日本語で書きます。英語表記を残すのは、日本の診療録でも英語で書かれるものだけです。たとえば CRP、HbA1c、CT、MRI、ECG などの略語と、mg/dL などの単位です。
- 読み手に表示される文は、`ja:` と `en:` の組で書きます (英語が先)。英語は必須です。日本語はデータ形式上は任意ですが、日本の記録に表示されるものには期待されます。
- 言語が欠けても、キー、内部 ID、コードが出力に出ることはありません。日本語が欠ければ英語の文に戻り、英語が欠けるのはデータの誤りで、テストが検出します。したがって、`ja:` が未翻訳でも壊れた文字列ではなく英語が表示されます。英語の文だけを先に提出し、日本語を依頼することもできます。
- 薬剤名やコードの名称はコード表から取られ、ご自身が書く文からは取られません。薬剤はカタログ上の名称、診断はコード化された名称で表示されます。別の表示名を手で書かないでください。

規則の全文、フォールバックの順序、英語のみのコード体系の扱いは [`docs/design-guides/code-mapping-and-localization-spec.ja.md`](../design-guides/code-mapping-and-localization-spec.ja.md) (5 章と 6 章) にあります。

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
| 入院疾患のファイル (`clinosim/modules/disease/reference_data/`) | される。綴り間違いや未知のキー、誤った型、未知の条件名、不正な薬剤ブロックは読み込みを止める。メッセージにはキー名、またはファイル名とその中の位置が出る。実際の見え方は [変更がチェックに失敗したとき](when-a-check-fails.ja.md) にある。モデルは `clinosim/modules/disease/protocol.py` の `DiseaseProtocol` |
| 救急・外来の病態ファイル (`clinosim/modules/encounter/reference_data/`) | される。`clinosim/modules/encounter/protocol.py` の `EncounterConditionProtocol` による |
| `clinosim/modules/*/reference_data/` と `clinosim/simulator/reference_data/` のその他のファイル | される。それぞれにモデルがあり、不正なキーや型は読み込みで失敗する |
| locale のファイル (`clinosim/locale/`) | 一部のみ。約 160 ファイルはどのモデルにも検証されず、`tests/unit/unvalidated_locale_yamls.txt` に一覧がある。基準範囲、コード対応、発生率の表、文言の表でキーを綴り間違えても気付かれずに通り、その値が使われないだけになる |
| コード表 (`clinosim/codes/data/`) | モデルなし。テストが公式の出典 (`clinosim/codes/upstream/` の無改変ファイルと `clinosim/codes/authoritative/` のスナップショット) と照合するが、表示名の誤記や誤った対応は通る可能性がある |
| 長期経過のパターンファイル (`clinosim/locale/shared/longitudinal/`) | パターンが使われるとき、専用のローダが検査する |
| 検証されるファイルの自由形式の部分 | 任意の形を受け付けるフィールドがある (開いた対応表として型づけされたブロック。たとえば `narrative` の一部)。その中の誤記は気付かれずに通る |
| `planned:` ブロック | 読まれず、検査されず、影響もない |

したがって、locale のファイル、コード表、自由形式の文を編集した後は、その値を使うはずの患者を生成し、値が現れることを確認してください。たとえば国の基準範囲を変えたら、その検査をオーダーする疾患で `clinosim test-disease <疾患> -n 3 --seed 42 --country JP --format fhir-r4 -o <新しいフォルダ>` を実行し、出力 (`Observation.ndjson`) でその値を検索します。値がなければ、キーの綴り間違いか、その値がこのファイルから読まれていない可能性があります。PR か issue で尋ねてください。

## 既知の注意点: すべての臨床数値がデータになっているわけではない

編集が効かない原因になるものが 2 つあります。どちらも既知です。

- **一部の臨床数値はまだ Python にあります。** データとして編集できません。該当グループは [#4753](https://github.com/TomoOkuyama/clinosim/issues/4753) で追跡されており (調整する値は検証付き YAML に移行済み)、次の節の表に載っています。計算式の係数と区切り値 (バイタルサイン、トリアージの疼痛、手術とリハビリ、退院と在院) と、合併症への対応や抗血栓薬の計画などのロジックです。これらは編集せず、訂正 issue を起こしてください。
- **一部の locale ファイルは検査されません。** `clinosim/locale/` 下の約 160 の YAML にはまだスキーマがありません (一覧は `tests/unit/unvalidated_locale_yamls.txt`)。そのようなファイルのキーの誤記はエラーにならず、値が黙って使われないだけです。編集後は、その値を表示するはずの患者を生成して (上記参照)、値が現れることを確認してください。現れなければ、読まれていません。

## コードにあるものと、変更の依頼方法

次の臨床ルールは Python の定数またはロジックで、データとして編集できません。変更を依頼するには、ルール、提案する値、読んだ出典を書いて [臨床データ訂正 issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) を起こしてください。重大度の定義は [`docs/development/issue-severity.ja.md`](../development/issue-severity.ja.md) にあります。

| 臨床ルール | ファイル | 決めていること |
|---|---|---|
| 患者の状態からの検査値とバイタルサイン | `clinosim/modules/physiology/_lab_derivation_thresholds.py`、`_vital_signs_thresholds.py`、`_state_coupling_thresholds.py`、`_coupling_coefficients.py`。ロジックは `clinosim/modules/physiology/engine.py` | 隠れた状態を検査値やバイタルサインに変えるすべての係数と、状態どうしの影響。意図的に名前つきの定数として保たれている。臨床の方は、疾患ファイルの疾患の経過を通じてこれを動かす |
| 疾患ファイルで使える条件名 (`ckd`、`immunosuppressed`、`age >= 75`) とその判定方法 | `clinosim/modules/clinical_course/complication_risk_conditions.py`、`modifier_conditions.py` | 条件名の背後にあるカットオフと薬効分類は `clinosim/modules/clinical_course/reference_data/condition_thresholds.yaml` のデータ |
| 合併症の `actions` の項目が行うこと (ICU 転棟、気道、非侵襲的換気、オーダー中止) | `clinosim/modules/clinical_course/complication_actions.py`、`clinosim/modules/clinical_course/complication_handlers/` | 合併症に対する治療の反応 |
| 入院の計算に残る係数と判断 | `clinosim/simulator/_discharge_gate_thresholds.py`、`_daily_loop_thresholds.py`、`_stay_thresholds.py`、`_ed_thresholds.py`。`clinosim/modules/clinical_course/_clinical_course_thresholds.py` | 再入院の重症度の上乗せ、低灌流の死亡リスク、治療の段階引き上げ、輸血と救急治療が状態に与える影響。退院・再入院・死亡・救急・外来・1 日の流れの値は `clinosim/simulator/reference_data/` のデータ ([横断](cross-cutting.ja.md) を参照) |
| 退院可能の基準 | `clinosim/modules/clinical_course/discharge_criteria.py` | 基準の一覧はコード。国別の数値は `clinosim/locale/us/care_practice.yaml` と `clinosim/locale/jp/care_practice.yaml` にある |
| バイタルサインの重症度の区切りと疼痛の式 | `clinosim/simulator/_vitals_schedule_thresholds.py` | 測定頻度の値は `vitals_schedule.yaml` のデータ。[看護](nursing.ja.md) を参照 |
| Braden、Morse、GCS の計算式の係数 | `clinosim/modules/observation/_nursing_score_thresholds.py` | [看護](nursing.ja.md) を参照 |
| 手術後の状態変化とリハビリの疼痛の計算式 (係数) | `clinosim/modules/procedure/_surgery_thresholds.py`、`_rehab_thresholds.py` | 手術・ベッドサイド処置・リハビリのほかの値は `clinosim/modules/procedure/reference_data/procedure_parameters.yaml` のデータ |
| 気道、ショック、ICU への段階的対応 | `clinosim/modules/critical_care/escalation.py`、`_critical_care_thresholds.py` | |
| トリアージの疼痛モデル | `clinosim/modules/triage/_triage_thresholds.py` | |
| 抗血栓薬の分類、退院時の薬剤整理 | `clinosim/simulator/antithrombotic_plan.py`、`clinosim/simulator/discharge_rx.py` | |
| 慢性疾患の病期が生理状態になる仕組み | `clinosim/modules/patient/_patient_activator_thresholds.py` | |
| 分娩と周産期の合併症 | `clinosim/simulator/perinatal.py`、`clinosim/simulator/_perinatal_complications.py` | |
| 国別の検査・薬剤のコーディング | `clinosim/countries/jp/lab_coding.py`、`drug_order_code.py`、`drug_system.py` | |

## 提出

1. GitHub でリポジトリをフォークし、変更用のブランチを作ります (1 ブランチにつき 1 つの臨床テーマ)。
2. ファイルを編集し、出典を追加し、上の確認を実行します。
3. sign-off の行を付けてコミットします。`git commit -s -m "fix(heart-failure): ..."`。sign-off (Developer Certificate of Origin) は変更を提供する権利があることの表明で、すべてのコミットに必要です。実患者のデータは使わないでください。(GitHub の Web エディタでは、この行は GitHub が付けてくれます。[手軽な方法](README.ja.md#git-を使わない場合の手軽な方法) を参照。)
4. プルリクエストを開きます。本文に、読んだ出典、変更前後の値、生成された記録で確認したことを書きます。
5. 自動テストを待ちます。失敗したテストのメッセージには、不足しているファイルや表が示されます。新しい項目の場合は、該当する [recipe](../recipes/README.ja.md) にすべてが載っています。

失敗が回帰テストの golden に関するものなら、メンテナが対応します ([変更がチェックに失敗したとき](when-a-check-fails.ja.md) 参照)。詳細とリポジトリの規則は [`CONTRIBUTING.ja.md`](../../CONTRIBUTING.ja.md) にあります。変更に開発者が必要なとき、または迷うときは、代わりに臨床データ訂正フォームで issue を起こしてください。
