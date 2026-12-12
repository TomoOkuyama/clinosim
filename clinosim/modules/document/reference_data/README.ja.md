# `clinosim/modules/document/reference_data/`: これらのファイルの読み方

このディレクトリの YAML は、シミュレートされた患者記録から診療文書 (入院時記録、経過記録、退院時要約、看護記録、死亡時要約、ケアプラン) を書き起こすときの文言・規則・小さな表を収めています。ここにあるものは測定値・診断・処方を変えません。変わるのは文書の言い回しと、文書が触れる項目だけです。各ファイルの冒頭には 7 つのラベル (What it is / Affects / Read by / How to edit / Units / Source / Terms) のコメントがあり、このページはそれらに共通する構造を説明します。医学用語・データ形式の用語は [`docs/reference/glossary.ja.md`](../../../../docs/reference/glossary.ja.md) にあります。

## 共通の構造

- **`metadata:` ブロック。** どのファイルにも `metadata:` (`kind`、多くは `name` と `source`) があります。読み込み時に取り除かれ、ファイルの説明だけを担います。`source: clinosim` は、内容がこのシミュレータの作者の判断であることを示します。
- **言語マップ。** 言語で変わる文は `{en: "...", ja: "..."}` (または入れ子の `en:` / `ja:`) で書きます。英語が必須で、足りない言語は英語に落ちます。日本語だけのファイル (例: `cc-pe-consistency-keywords.yaml` の照合キーワード) もあり、そのファイルの冒頭に明記してあります。
- **プレースホルダ。** 文中の `{value}`、`{drugs}`、`{weeks}` などの波括弧は、文書を書くときに置き換えられます。ローダが期待する名前は変更・削除しないでください (未知の名前はそのまま文に残ります)。
- **重症度。** 多くの表は `mild` / `moderate` / `severe` (軽症・中等症・重症) をキーにします。`all` はすべての重症度に共通です。
- **他のデータを指すキー。** 疾患キーは `clinosim/modules/disease/reference_data/` の疾患 id、所見名 (`fever`、`tachycardia` など) は `clinosim/modules/observation/reference_data/clinical_findings.yaml` で定義、`chronic_monitoring.act_control_review` のような文言キーは `clinosim/locale/shared/narrative_phrases.yaml` で定義されています。綴りの誤りは読み込み時に報告されます。
- **文のバリエーション。** 同等の文が複数あるときは、乱数ではなく患者 ID と受診 ID のハッシュで 1 つを選びます。同じ受診は常に同じ文になり、他の出力に影響しません。
- **順序。** 順序に意味のある一覧 (優先順位の段、上から試す年齢帯、極値を表示する順など) は、ファイル内のコメントで示しています。編集時は順序を保ってください。

## 編集のルール

- 編集はテキストとして行います。YAML ライブラリで読み込んで書き戻すと、コメントが消えキーが並び替わります。
- 説明だけの変更が無害であることは `python scripts/check_yaml_comment_only.py --base origin/master` (変更前後の解析結果を比較) で確かめます。
- 7 ラベルの冒頭コメントは `python scripts/check_yaml_headers.py <ファイル>` で検査します。
- 文は「見つけたこと・行ったこと」を記し、読み手への指示にはしません。患者記録にない所見を断定しません。

## 複数のファイルで使う用語

- **SOAP**: 主観的所見・客観的所見・評価・計画。外来記録・経過記録の 4 部構成。
- **H&P**: history and physical、入院時記録。
- **HPI**: 現病歴。**ROS**: 系統的レビュー (尋ねて否定した症状の一覧)。
- **AVPU**: 意識の 4 段階 (A 清明、V 声に反応、P 痛みに反応、U 無反応)。**JCS** / **GCS**: 日本式 / グラスゴー式の意識レベル尺度。
- **LOINC**: 検査・文書セクションの標準コード体系。**ICD-10**: 疾病分類。

## 大きいファイルの読み方

- **`document_type_specs.yaml`** は文書種別の一覧です。`specs:` の前のコメントが列挙値 (`generation_frequency`、`stage2_strategy`、`authored_at`) を説明します。LOINC の表示名はここには無く、`clinosim/codes/data/loinc.yaml` から取得します。
- **`clinosim-nursing-content.yaml`** は 4 系統の引き当て (`acute_disease`、`neonatal`、`diagnosis_category`、`chronic_icd10`) を持ちます。引き当てと結合の順序はヘッダの Notes にあります。文はすべて `ja` / `en` の対です。
- **`visit_reason_soap.yaml`** は受診の種類ごとの SOAP の行を並べます。`{プレースホルダ}` に値が無い受診ではその行は出力されません。`{no_rx}`、`{all_normal}`、`{no_labs}`、`{labs_pending}` は意図的に空の値を取り、その場合にだけ行が書かれます。
- **`nursing_shift_items.yaml`** は順序付きの一覧です。`items` の順序が看護の勤務帯記録の行の順序になり、各 `id` は記録を読む関数の名前でもあります。
- **小さな設定ファイル** (`interval_events.yaml`、`outpatient_results.yaml`、`progress_course.yaml`、`progress_symptoms.yaml`、`hospital_course.yaml`、`death_course.yaml`、`referral_recipients.yaml`、`chronic_control_targets.yaml`): 各キーに単位を書いたコメントがあります。`max_listed` のような件数は、1 つの文が「ほか N 件」と言う前に挙げる数を制限します。
