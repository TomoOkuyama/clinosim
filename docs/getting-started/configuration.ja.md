# 設定

実行時設定は `clinosim/config/*.yaml` からロードされます。以下の
テーブルは最も使用される CLI フラグと環境変数を列挙します。決定的な
machine-readable リストは `clinosim simulate --help` を実行。

## 主要 CLI フラグ (`clinosim simulate`)

| Flag | Default | 意味 |
| --- | --- | --- |
| `--country {US,JP}` | `US` | Locale — 氏名 / 住所 / 保険 / コードシステムを制御 |
| `--population N` | hospital config の catchment デフォルト | 集団サイズ (人) |
| `--seed N` | `42` | 決定的 seed: 同じ seed と同じオプションなら同じデータ |
| `--start YYYY-MM-DD` / `--end YYYY-MM-DD` | 前日終了の過去 1 年 | シミュレーションウィンドウ |
| `--output PATH` | `./output` | 出力ディレクトリ |
| `--format {cif,fhir-r4,csv}` | `cif` | 1 つ以上の出力形式 (`fhir` は `fhir-r4` の alias)。形式ごとにサブディレクトリ (`cif/` / `fhir_r4/` / `csv/`) に出力 |
| `--hospital-config PATH` | `clinosim/config/hospital_operations.yaml` | 病院形状 override YAML |
| `--jp-insurance` / `--no-jp-insurance` | on | (JP のみ) 保険加入 / 被保険者番号を FHIR Coverage として出力 |
| `--allow-legacy` | off | (JP のみ、テストハーネス用の逃げ道でデータ生成には使わない) JP-CLINS パッケージ無しで続行し、JP-CLINS 非準拠の旧 5 桁 JLAC10 コードを出力 (指定しないとパッケージ無しの JP 実行はエラー終了) |
| `--save-state HOME` | 未設定 | 後で続けられるように、実行のエンジン状態をデータセットホーム `HOME` に保存する ([増分生成](../reference/incremental-generation.ja.md)) |
| `--resume HOME` | 未設定 | `HOME` に保存した実行を `--end` まで続け、変化分だけを書き出す |
| `--full-recompute` | off | `--resume` と併用: 全患者を再計算する (確認用。結果は同じ) |
| `--cache-dir PATH` | 未設定 | 非推奨。`--save-state` と `--resume` を使う ([増分生成](../reference/incremental-generation.ja.md)) |
| `--log-file PATH` | `<output>/simulator.log` | 構造化 JSONL シミュレータログ |
| `--decision-log [RULE_PREFIXES]` | off | 患者ごとの判断ログを `<output>/decisions.log` に書く (大きい。生成レコードは変えない)。ルール接頭辞をカンマ区切りで渡すと、対象を絞って小さくできる |

## 主要環境変数

| 変数 | Default | 意味 |
| --- | --- | --- |
| `CLINOSIM_TERMINOLOGY_DIR` | プラットフォームのユーザーキャッシュ | `clinosim terminology fetch` がパッケージを保存し、実行が探す場所。[用語体系の取得と更新](terminologies.ja.md)参照 |
| `CLINOSIM_JP_CLINS_PKG_DIR` | 未設定 | JP-CLINS と jpfhir-terminology のパッケージファイルを置いたフォルダ。キャッシュより先に探されます。オフラインのコピーにだけ必要で、通常は `clinosim terminology fetch --country jp` で足ります ([用語体系](terminologies.ja.md)) |
| `CLINOSIM_LOG_LEVEL` | `INFO` | シミュレータの Python logging level (`DEBUG` / `INFO` / `WARNING` / `ERROR`) |
| `CLINOSIM_LANG` | 国の言語 | 用語パッケージが無いときに表示するメッセージの言語 (`en` または `ja`) |
| `CLINOSIM_ACCEPT_LICENSE` | 未設定 | ライセンスを持つソース id のカンマ区切り (スクリプトや CI 用)。`clinosim terminology fetch --accept-license` の非対話版。任意の SNOMED CT 内容にだけ必要 |
| `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG` | 未設定 | テストハーネス用の逃げ道 (利用者向けではない): `1` を設定すると `--allow-legacy` と等価 (JP 実行が JP-CLINS パッケージ無しで続行し、旧 5 桁 JLAC10 コードを出力) |
| `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | AWS デフォルトチェーン | AWS Bedrock narrative provider (`--provider bedrock`) にのみ必要 |

## 名前付きプリセットデータセット

プリセット config bundle 経由の再現可能リリース:

```bash
clinosim dataset list                           # 利用可能プリセット表示
clinosim dataset build jp-100 --output ./jp-100-out
```

## 病院設定 override

デフォルト病院形状 (ベッド数、ward mix、スタッフ roster) は
`clinosim/config/hospital_operations.yaml` からロード。
`hospital_small.yaml` (10 床) と `hospital_large.yaml` (200 床) も
同梱。カスタム形状を使うには `--hospital-config path/to/your.yaml` を
渡す。スキーマは
[`clinosim/config/README.ja.md`](https://github.com/TomoOkuyama/clinosim/blob/master/clinosim/config/README.ja.md)
参照。
