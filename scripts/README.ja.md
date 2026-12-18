# scripts/

メンテナ向けのユーティリティと CI の補助スクリプトです。この README は「誰でも安全に実行できるもの」と「メンテナの AWS / EC2 / Bedrock へのアクセスを前提とするもの」を区別します。迷ったらメンテナ専用として扱ってください。

## CI から呼ばれるもの

GitHub Actions のワークフロー (または docs のビルド) から呼ばれます。ワークフローも更新せずに削除・改名しないでください。

| スクリプト | 呼び出し元 | 目的 |
| --- | --- | --- |
| [`ci_split_by_file.py`](ci_split_by_file.py) | `.github/workflows/ci.yml`、`.github/workflows/nightly.yml` | CI の 1 shard が走らせるテストファイルを出力する。`.test_durations` のファイルごとの合計時間でファイル単位に詰めるので、あるファイルの module スコープの fixture は 1 つの shard でしか作られない |
| [`reproduce.sh`](reproduce.sh) | `.github/workflows/nightly.yml` | 同じコホートを国ごとに 2 回生成し (既定は US と JP、人口 50、seed 42。`CLINOSIM_REPRO_*` 変数で変更可)、`manifest.json` を除くすべての NDJSON と CIF JSON の sha256 を比較する。決定性の回帰ゲート |
| [`refactor-diff.sh`](refactor-diff.sh) | `.github/workflows/refactor-diff.yml` | リファクタリングが出力を一切変えないことを示す。2 つの commit で forced scenario のコーパス (`tests/refactor_corpus/`) と US・JP のコホートを作り、すべての出力ファイルを比べる |
| [`validate_jp.sh`](validate_jp.sh) | `.github/workflows/jp-validate.yml` | JP の profile サンプルに HL7 FHIR Validator を走らせる。jar と JP パッケージは `clinosim terminology fetch --country jp --with-validation` と `clinosim terminology validator` で取得する (固定値は `clinosim/codes/sources.yaml`) |
| [`validate_us.sh`](validate_us.sh) | `.github/workflows/us-validate.yml` | US Core 9.0.0 のサンプルに対する同じ処理 (`--country us`) |
| [`fhir_document_bundle.py`](fhir_document_bundle.py) | `validate_jp.sh` | サンプルした文書 Composition と、それが参照するリソースを `type: document` の Bundle にまとめ、validator が entry slice の profile を解決できるようにする |
| [`terminology_update_watch.py`](terminology_update_watch.py) | `.github/workflows/terminology-update-watch.yml` | `clinosim terminology update --check --json` の結果から、定期的な用語更新ウォッチの issue を作成または更新する (`gh` CLI が必要) |
| [`mkdocs_repo_links.py`](mkdocs_repo_links.py) | `mkdocs.yml` (docs ビルドの hook) | docs サイトの外にあるリポジトリのファイルへのリンクを GitHub の URL に書き換え、`mkdocs build --strict` が通るようにする |

## 利用者向け

ローカルで生成したコホートに対して、パッケージの利用者が安全に実行できます。`pip install -e .[dev]` 以外には何も要りません。

| スクリプト | 目的 |
| --- | --- |
| [`verify_bundle.py`](verify_bundle.py) | コホート規模の不変条件の確認: ファイルツリーの完全性、locale と言語の一貫性、機械キーの漏れ、時間的な不変条件、産科の生物学的整合性、参照整合性。使い方: `python scripts/verify_bundle.py <out_dir> {US\|JP}` (`<out_dir>` に `cif/` と `fhir_r4/` がある) |
| [`verify_medical_stats.py`](verify_medical_stats.py) | 疫学の補助確認: 慢性疾患の有病率、急性疾患の発生率、死亡率、encounter の構成を実世界のベンチマーク帯と比べる。期間は 2 年を仮定する (スクリプト内の `SIM_YEARS`)。使い方: `python scripts/verify_medical_stats.py <out_dir> {US\|JP}` |
| [`engine-fingerprint.sh`](engine-fingerprint.sh) | 固定の US + JP 人口 500 のコホートの sha256 一覧 (`TOTAL` 行付き) を `$OUT_ROOT/<label>/FINGERPRINT.txt` に書く。2 つの commit で実行して一覧を diff すれば、変更が出力を動かしていないことを示せる。手順は [`docs/CONTRIBUTING-modules.ja.md`](../docs/CONTRIBUTING-modules.ja.md) の byte-diff の実施手順を参照 |

## リポジトリの確認 (コントリビューター向け)

| スクリプト | 目的 |
| --- | --- |
| [`check_comments.py`](check_comments.py) | コメント規約を 1 コマンドで確認: YAML のヘッダ検査と Python の docstring 検査 (allow-list に項目が残る間は `--ratchet`、package ごとの件数は `--measure`)。ガードは `tests/unit/repo/test_comment_standard.py` |
| [`check_yaml_headers.py`](check_yaml_headers.py) | 上の YAML 側: すべての YAML データファイルの先頭にある 7 つのラベル付きヘッダ行 |
| [`check_yaml_comment_only.py`](check_yaml_comment_only.py) | YAML の編集がコメントだけを変えたこと (パースしたデータが git ref、既定は `origin/master` と同じこと) を確認する |
| [`consolidate_spec_rows.py`](consolidate_spec_rows.py) | `docs/design-guides/pending-rows/` の断片ファイルを、対象の仕様表に併合する (`--check` は行う内容を表示するだけ) |
| [`wait-pr-ci.sh`](wait-pr-ci.sh) | pull request の必須チェックがすべて終わるまで待ち、1 つも失敗していなければ 0 で終了する: `scripts/wait-pr-ci.sh <pr-number>` (`AGENTS.md` 参照) |

## メンテナ専用 (AWS / EC2 / Bedrock へのアクセスが必要)

メンテナの環境 (AWS 認証情報、EC2 への SSH、割り当て済みの Bedrock クォータ) を前提とします。メンテナ側のワークフローを再現できるようにコミットしてあるだけで、利用者が実行すると権限エラーになります。

| スクリプト | 目的 | 前提 |
| --- | --- | --- |
| [`full_run_us.sh`](full_run_us.sh) | US のエンドツーエンド実行: CIF、Bedrock による英語 narrative (再開可能)、FHIR、圧縮 | AWS Bedrock クォータ、EC2 |
| [`full_run_ja.sh`](full_run_ja.sh) | JP の同じ処理。JP-CLINS パッケージ (`clinosim terminology fetch --country jp`) も必要 | AWS Bedrock クォータ、EC2 |
| [`full_run_bedrock.sh`](full_run_bedrock.sh) | コホート全体 + Bedrock LLM による narrative | AWS Bedrock クォータ + `AWS_PROFILE` の設定 |
| [`generate_with_bedrock.sh`](generate_with_bedrock.sh) | 上記の薄いラッパー | 同上 |
| [`test_bedrock_connection.py`](test_bedrock_connection.py) | Bedrock への接続の smoke テスト | AWS Bedrock クォータ |
| [`validate_bedrock_single.sh`](validate_bedrock_single.sh) | 1 患者の Bedrock narrative の検証 | AWS Bedrock クォータ |
| [`validate_5types_bedrock.py`](validate_5types_bedrock.py) | 5 種類の文書型の Bedrock 検証マトリクス | AWS Bedrock クォータ |
| [`run_ab_test_narrative.py`](run_ab_test_narrative.py) / [`.sh`](run_ab_test_narrative.sh) | template と LLM の A/B 実行と比較 | AWS Bedrock クォータ |
| [`prepare_ab_test_prompts.py`](prepare_ab_test_prompts.py) | A/B テスト用のプロンプトコーパスの生成 | ローカルのみだが、上記と組で使う |
| [`validate_ja_narratives.sh`](validate_ja_narratives.sh) / [`validate_ja_compact.sh`](validate_ja_compact.sh) / [`validate_ja_compact2.sh`](validate_ja_compact2.sh) | JP narrative の検証 (golden 出力と比較) | ローカルのみだが、参照パスがメンテナのディレクトリ構成に依存 |

## データの作成・更新用

上流の権威ある出典が変わったときや、表を測り直すときに手動で実行します。定期実行はしません。

| スクリプト | 目的 |
| --- | --- |
| [`build_jp_names_from_wikidata.py`](build_jp_names_from_wikidata.py) | Wikidata (CC0 1.0) から `clinosim/locale/jp/names.yaml` (姓、名、読み、重み) を作る |
| [`refresh_rxnorm_scd.py`](refresh_rxnorm_scd.py) | RxNav から RxNorm SCD の表 (`clinosim/codes/data/rxnorm_scd.yaml`) を作る (`--dry-run` あり) |
| [`refresh_yj_strengths.py`](refresh_yj_strengths.py) | MEDIS HOT マスターから JP の YJ 規格の表 (`clinosim/codes/data/yj_strengths.yaml`) を作る |
| [`refresh_authoritative_yj_used.py`](refresh_authoritative_yj_used.py) | `yj.yaml` の全コードを、ダウンロードした MEDIS 医薬品HOTコードマスターと照合し、`clinosim/codes/authoritative/yj_medis_hot_used.json` (clinosim が使うコードと、マスターの版・取得日) を書く。マスターから取るのはコードだけで、コード体系の全体は同梱しない |
| [`measure_risk_factor_expectation.py`](measure_risk_factor_expectation.py) | `clinosim/modules/clinical_course/reference_data/` にある、滞在中のリスクに関する 3 つの参照表を、人口を走らせて測る (`run` のあと `merge ... --write`) |
| [`dataset_figures.py`](dataset_figures.py) | 各データセットのプリセットをビルドし、データセットカードとデータシートが引用する数値をすべて表示する。リリースの tag で貼り付けるために使う |
| [`convert_ja_narrative_style.py`](convert_ja_narrative_style.py) | 1 回限りの文体変換 (JP narrative コーパス) |
| [`audit_disease_narrative_en.py`](audit_disease_narrative_en.py) | 疾患 YAML の言語接尾辞付き narrative フィールド (`<key>_en` / `<key>_ja`) に、両方の variant があることを確認する |
| [`audit_realworld_stats_jp.py`](audit_realworld_stats_jp.py) | JP コホートを実世界の統計 (厚生労働省の患者調査・接種率・慢性疾患) と比べる監査。予防接種は季節ごと、年齢分布は患者調査と比べ、一般の国勢調査とは比べない。ベンチマークの根拠は `clinosim/modules/immunization/README.ja.md` と `clinosim/modules/population/README.ja.md` を参照 |
| [`diagnose_triage_severity.py`](diagnose_triage_severity.py) | トリアージの重症度分布の診断 |
| [`extract_5type_samples.sh`](extract_5type_samples.sh) | コホートから 5 種類の文書型のサンプルバンドルを取り出す |

## 廃止済み / 1 回限りの移行

[`patch_cif_procedures.py`](patch_cif_procedures.py) は、完了した procedure フィールド移行のための 1 回限りの CIF パッチです。参考として残してあり、実行はしません。

## スクリプトを足すとき

「AWS の認証情報がない利用者が、これを最後まで実行できるか」で置き場を決めます。できるなら利用者向け、できないならメンテナ専用です。同じ PR でこの README も更新してください。

## なぜ `clinosim` のサブコマンドにしないのか

利用者向けの `clinosim` CLI (`clinosim/simulator/cli*.py`) は、`clinosim simulate`、`clinosim narrate`、`clinosim regenerate-goldens` など、`clinosim --help` に出る主要な作業を担います。`scripts/` のスクリプトは、次の理由で意図的にその名前空間の外に置いています。

- **対象が違う。** `clinosim` CLI は利用者向けのパッケージの窓口です。このディレクトリのスクリプトは大半がメンテナ側のもの (AWS Bedrock へのアクセス、権威ある出典のダンプの解析、1 回限りの移行) で、利用者向けのヘルプを散らかすべきではありません。
- **ライフサイクルが違う。** CLI のコマンドは semver の対象で、削除や改名は破壊的変更です。ここのスクリプトは、リリースノートなしに、リファクタリング、アーカイブ、改名ができます。
- **品質の基準が違う。** ここのスクリプトは、メンテナのディレクトリ構成を決め打ちしたり、特定の AWS profile を前提にしたり、argparse なしで終了したりしてもかまいません。CLI では、どれも許されません。

開発者向けのユーティリティが安定して、利用者にも使われるようになれば (例: パッケージの利用者が走らせるコホート検証)、サブコマンドとして CLI に昇格できます。現時点の最有力候補は `verify_bundle.py` と `verify_medical_stats.py` です。昇格はメンテナが 1 件ずつ判断するもので、一括の整理ではありません。

英語版: [`README.md`](README.md)。
