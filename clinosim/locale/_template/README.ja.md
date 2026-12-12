# 国 scaffold テンプレート (`_template`)

このディレクトリは **schema-only scaffold** であり、実行可能な国では
ない。各 YAML ファイルにはプレースホルダ値 (`__TODO_...__` または
空リスト) と schema-shape コメントが入っている。フォルダを
`<xx>/` locale ディレクトリにコピーし、プレースホルダを権威
ソースからのデータで置き換える。

完全な walk-through は [`docs/add-your-country.md`](../../../docs/add-your-country.ja.md)
参照。

## ファイル

| File | Required? | Purpose |
| --- | --- | --- |
| `country.yaml` | ✓ | 国プロファイル: 言語、タイムゾーン、コード体系、FHIR プロファイルのファミリー、機能、名前付き実装。プロファイルとその背後の用語パッケージはデータのみで足りる (`fhir_profile_families.yaml` と `clinosim/codes/sources.yaml`)。このファイルのプレースホルダー参照 |
| `names.yaml` | ✓ | Given / family 名 + 頻度重み |
| `addresses.yaml` | ✓ | Region / 郵便番号 |
| `demographics.yaml` | ✓ | 年齢 / 血液型 / 慢性疾患 prevalence / 疾患 incidence |
| `formatting.yaml` | ✓ | 日付 / 時刻 / 数値フォーマット |
| `code_mapping_diagnosis.yaml` | ✓ | 内部疾患 id → 国別 diagnosis コード |
| `code_mapping_lab.yaml` | ✓ | 内部 lab 名 → 国別 lab コード |
| `code_mapping_drug.yaml` | ✓ | 内部薬剤名 → 国別薬剤コード |
| `code_mapping_procedure.yaml` | ✓ | 内部 procedure 名 → 国別 procedure コード |
| `reference_range_lab.yaml` | ✓ | 性別 / 年齢別 lab 参照範囲 |

## Non-runnable 警告

Scaffold は意図的に対応国**ではない** (`_` で始まるディレクトリは国に
ならず、`_country_dir` が拒否する)。`clinosim simulate --country _template` の実行は fail
する。これは「プレースホルダデータでの偶発実行」エラーを防止する。

## これらのファイルの読み方

テンプレートの各ファイルは、実際のロケールファイルと同じ平易なヘッダ (内容・影響する出力・読み込み元・編集方法・単位・出典・用語) で始まり、国を追加する人向けに書かれている。`__TODO__` (または `__TODO_<名前>__`) は、使用前に信頼できる出典の実データへ置き換えるべきプレースホルダで、残っているとローダーが拒否または誤処理する。構造とキー名は `locale/us/` と `locale/jp/` と同じなので、完全な実例はそちらの対応ファイルを参照。
