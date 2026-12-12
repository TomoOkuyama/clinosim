# 外部用語体系の出典 — 仕様

状態: **規範**。外部の用語体系・標準 (JP Core、JP-CLINS、jpfhir-terminology、JP-eCheckup、MEDIS、JLAC10、ICD、LOINC、SNOMED CT、RxNorm、HL7 terminology、US Core など) を追加・更新・取得・固定する変更はすべてこの文書に従う。従えない変更は、同じ PR でこの文書を理由付きで改訂する。

英語版: [`terminology-sources-spec.md`](terminology-sources-spec.md)。関連: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) (コードの登録・解決・表示)、[`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。

## 1. 目的と原則

外部の用語体系は新しい版を公開する。同梱してよいものも、してはならないものもある。利用者が、clinosim が対応する(将来対応する)すべての国・言語について、出典のライセンスや同梱方針に反することなく、必要なものをできるだけ簡単に入手し更新できなければならない。

1. **マニフェストは 1 つ。** `clinosim/codes/sources.yaml` がすべての外部出典を列挙する。版・パッケージ URL・チェックサムはここにだけ書く。レジストリファイル (`codes/data/`)、スナップショット (`codes/authoritative/`)、Python、`.github/` の pin ファイル、ワークフローはこれと照合され (§8)、マニフェストが持つ値を再掲しない。
2. **取り扱いはライセンスと同梱方針で決める。利便性では決めない。** 同梱するのは clinosim が必要とする抜粋 (出力するコードとその display) だけ。同梱しないパッケージ (JP-CLINS、JP Core、jpfhir-terminology、JP-eCheckup) は利用者が取得し、所有者の条件の下で保持する。
3. **ライセンスは事実であって結論ではない。** マニフェストは、所有者のページまたはパッケージが述べていることを、読んだページと日付とともに記録する。利用者が何をしてよいかは書かない。
4. **国ごとの差はコードでなくデータで。** 国や言語を足すと出典とレジストリデータが増える。Python に版の定数は増えない (§7)。

## 2. 取り扱いクラス

各出典の `handling` は 1 つ。

| クラス | 意味 | 置き場所 | 更新方法 |
|---|---|---|---|
| `bundled-registry` | コードと display をキュレーション済みのレジストリファイルとして同梱 | `codes/data/<system>.yaml` | ファイルとマニフェストの版を同時に変える PR |
| `bundled-snapshot` | 検証済みの抜粋をスナップショットとして同梱し、レジストリはこれと突き合わせる。レジストリファイルにも反映される | `codes/authoritative/*.json` (+ `codes/data`) | 出典の refresh スクリプト (`refresh_script`)、または手作業の PR |
| `fetched-package` | 利用者が取得するパッケージ・成果物。リポジトリにも PyPI パッケージにも同梱しない。レジストリ用の抜粋は同梱することがある | 利用者のキャッシュ (§4) | `clinosim terminology fetch` (§4a) |
| `user-imported` | 利用者が自分のライセンスで入手して取り込むマスター (clinosim の複製なし) | 利用者のキャッシュ (§4) | `clinosim terminology import` (§4a) |
| `reference-only` | 識別子や URL だけを使う。複製しない | なし | — |

ライセンスが `not confirmed` の出典に対し、複製範囲を広げる取り扱いは与えない。広げるにはメンテナーの判断が要る (`THIRD_PARTY_TERMINOLOGIES.ja.md` 5 章)。

## 3. マニフェスト

`clinosim/codes/sources.yaml`。`clinosim.codes.sources` (`load_sources()`、`source(id)`、`package(source_id, package_id)`) 経由で読み、`extra="forbid"` の Pydantic モデルで読み込み時に検証する。キーの綴り間違いや未知のキーは最初の読み込みで失敗する。

トップレベル: `metadata` (`schema_version`)、`sources` (リスト)、`internal_files` (clinosim 自身が書いたレジストリファイル。`codes/data/` に新規ファイルを足してもチェックを逃れないよう列挙する)。

**出典** のフィールド:

| フィールド | 意味 |
|---|---|
| `id` | 安定したスラッグ (`jp-clins`、`loinc`) |
| `name`、`owner` | 何か、誰が公開しているか |
| `countries` | 小文字の ISO 3166-1 alpha-2、またはすべての国を表す `"*"` |
| `handling` | §2 のクラス |
| `edition` | clinosim が照合している版 (文字列)。版を持たない出典は `null` |
| `registry` | 反映先のレジストリファイル: `file`、任意の `version`、`note`。`version` 省略 = 出典の `edition`、値あり = そのファイルの `metadata.version`、`null` = ファイルに無い |
| `snapshots` | 反映先のスナップショット: `file`、任意の `edition_text` (スナップショットの `metadata` に含まれるべき文字列。省略 = `edition`) |
| `packages` | 取得する出典の各パッケージ・成果物: `id`、`version`、`url`、`sha256`、`role`、`required_files` (ローダーが読むファイル)、`alias_id` / `alias_version` (validator が展開する際の id と version)、`mirrors` (同じ版で内容が異なる別 URL: `url`、`sha256`、`note`)、`env_dir_var` (ローダーがこのパッケージのファイルのディレクトリとして明示的に読む環境変数名、§4) |
| `refresh_script` | 同梱抜粋を更新するスクリプト (ある場合) |
| `license` | `name` (所有者が名指すライセンス、なければ `not confirmed`)、`url`、`read_on`、`statements` (`where`、`text`、`url`、原文どおり)、`handled_as` (§6)、`note` |
| `attribution` | 所有者が求める表示文 (判明している場合)。NOTICE に載せる |
| `notes` | メンテナーが知るべきこと (逸脱、判断) |

後続フェーズはこのスキーマに任意フィールドを足す (§9)。フィールドを置き換えで改名しない。改名は `schema_version` を上げ、同じ PR で移行する。

## 4. 取得パッケージの解決

取得パッケージを必要とするローダー (現在は JP 検体コーディング `labs/coding_package.py`) は、次の順で解決し、最初に見つかったところで止まる。

1. ローダーが文書化した環境変数 (現在は `CLINOSIM_JP_CLINS_PKG_DIR`。パッケージのファイルを置いたディレクトリ)。
2. clinosim のキャッシュ: `$CLINOSIM_TERMINOLOGY_DIR`、なければプラットフォームのユーザーキャッシュディレクトリ (macOS `~/Library/Caches`、Linux `$XDG_CACHE_HOME` または `~/.cache`、Windows `%LOCALAPPDATA%`) 内の `clinosim` フォルダの `terminology` フォルダ。その下の `<package id>#<version>/package/`。
3. `~/.fhir/packages/<package id>#<version>/package/` (FHIR パッケージキャッシュ)。
4. どれも無ければ、パッケージ・版・取得コマンドを名指すエラー。

パッケージ id と版はマニフェストから得る。各パッケージは個別に解決するので、パッケージの結合は不要である (JP-CLINS の StructureDefinition は JP-CLINS パッケージから、JLAC の CodeSystem は jpfhir-terminology パッケージから探す)。置き場所は、そのパッケージの `required_files` が全て揃っているときに有効とする。環境変数名は Python ではなくマニフェスト (`env_dir_var`) が持つ。そのディレクトリには複数パッケージのファイルを置いてよく (結合ディレクトリ)、`package.json` が同じパッケージの別の版を名乗るときは警告を出してそのファイルを使う。使った場所は debug ログに出し、`clinosim terminology status` が表示する。隣の `../fhir-jp-validator` チェックアウトへの開発用フォールバックは廃止した (利用者に見えず設定もできない場所は解決手順ではない)。取得するパッケージのバイト列は取得時に `sha256` で検証する。`package.json` の `version` がリリースを、SHA256 がバイト列を固定する (URL のパスは再公開され得る)。

## 4a. `clinosim terminology` コマンド

`clinosim terminology` (`clinosim/simulator/cli_terminology.py`。キャッシュと取得のコードは標準ライブラリのみの `clinosim/codes/terminology_cache.py`):

- `status [--country XX] [--dir PATH] [--json]`: 出典ごとに handling、版、ライセンス名と `handled_as`、attribution、各パッケージの pin した版・解決先 (§4)・そこで見つかった版を表示する。
- `fetch (--country XX [--with-validation] | SOURCE_ID ...) [--dir PATH] [--force]`: 各パッケージの URL (次に `mirrors`) をダウンロードし、その URL の SHA256 を検証し、`.tgz` を安全に展開する (絶対パス・`..`・リンク・特殊ファイルは拒否)。`package/package.json` が pin した `version` であることと `required_files` が全て在ることを確認し、`<cache>/<package id>#<version>/` へ原子的に移す。失敗してもキャッシュには何も残らない。`.jar` 成果物はファイルのまま置く。取得済みで検証済み (既知の SHA256 を持つ `.clinosim-package.json` マーカー) のパッケージは飛ばし、`--force` で再取得する。`--country` はその国の `fetched-package` 出典のうち `required_files` を持つパッケージ (生成が読むもの) を選ぶ。持たないもの (JP Core、JP-eCheckup: validator 専用) は `--with-validation` が要る。全国共通 (`*`、例: validator の jar) の出典は id で取得する。失敗が 1 つでもあれば終了コード 1。
- `import SOURCE_ID PATH`: `user-imported` 出典のファイルまたはディレクトリを `<cache>/<source id>#<edition>/` へコピーする。マニフェストに `user-imported` 出典はまだ無く、読む実行も無いので、それ以外の出典は取り込み可能な出典の一覧 (現在は無し) を示して拒否する。取り込み時に何を検証するかは最初の該当出典と一緒に定める。

## 5. 更新手順

出典を新しい版に移すとき:

1. 所有者から新しい版を入手する (同梱出典は refresh スクリプトがあればそれで)。
2. レジストリファイルとスナップショットを更新し、各ファイルの `metadata.version` を設定する。
3. 出典の `edition` を更新する (ファイルが正当に異なる場合のみ `version` / `edition_text` の上書きを `note` 付きで)。取得パッケージは `version`、`url`、`sha256`、`mirrors` も。
4. `pytest tests/unit/codes/test_terminology_sources_4813.py` を実行する。旧版のままのファイルや pin はすべて失敗する。
5. `NOTICE` と `THIRD_PARTY_TERMINOLOGIES(.ja).md` (件数、表示文) を更新し、所有者のライセンスページを読み直して `read_on` を記録する。

CI フェーズ (§9) が pin ファイルとワークフローをマニフェスト参照にするまでは、同じ PR でそれらも更新する。

## 6. 表示文とライセンスの事実

- `license.name` は所有者が**名指す**ライセンス。ページを読めなかった、またはライセンス名がない場合は `not confirmed`。`package.json` とリソースの copyright が食い違うパッケージは、両方を `statements` に記録し、`name` は `not confirmed` のままにする。
- `license.handled_as` は、事実が食い違う、またはライセンスが未確認のときに clinosim が適用する取り扱いを記録する。メンテナーの判断であり、法的結論ではない。JAMI の出典 (JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology) は `CC-BY-ND-4.0` で、package.json (CC0-1.0) とリソースの copyright (CC BY-ND 4.0) のうち厳しい読み方を採り、JAMI への問い合わせはしない。パッケージは同梱しない。抜き出した display は改変せず原文のまま保持する (ガードテストは #4818 で追加予定)。別の表現が必要なら、改変した JAMI の display ではなく clinosim 自身の文言を使う。`NOTICE` に表示文を載せる。
- `license.read_on` はページまたはパッケージを読んだ日付。日付なしで事実を引き継がない。
- `attribution` は所有者が求める文。`NOTICE` がすべての表示文を載せる。`attribution` を持つ出典は NOTICE にも載る。
- 出典は読んだものからのみ引用する (記憶からは引かない)。

## 7. 国と言語

国や言語の追加は、コードでなく出典の追加である。`countries` を持つ新しい `sources` エントリ、その下に列挙する新しいレジストリファイルとスナップショット、取得パッケージなら `packages` の pin。Python は国で版を選ばない。出典のローダーは pin をマニフェストから読む。データとして宣言する国別プロファイルファミリーと実装は予定 (§9)。

## 8. ガードテスト

特記なき限りすべて `tests/unit/codes/test_terminology_sources_4813.py`。

| 規則 | テスト |
|---|---|
| マニフェストが検証を通る (未知・綴り違いのキーは失敗)、id は一意、アクセサは未登録で `KeyError` | `test_manifest_loads_and_ids_are_unique` |
| `codes/data/` のすべてのファイルがちょうど 1 回列挙されている (出典の `registry` か `internal_files`) | `test_every_registry_file_is_listed_exactly_once` |
| `codes/authoritative/` のすべてのスナップショットがちょうど 1 回列挙されている | `test_every_snapshot_is_listed_exactly_once` |
| 各レジストリファイルの `metadata.version` がマニフェストの値と等しい | `test_registry_version_is_the_manifest_edition` |
| 各スナップショットの `metadata` がマニフェストの版を記録している | `test_snapshot_metadata_records_the_manifest_edition` |
| `refresh_script` が存在する | `test_refresh_scripts_exist` |
| ライセンス名を書く場合はページと読んだ日付がある | `test_license_facts_are_dated_when_a_license_is_named` |
| JAMI パッケージの事実 (CC0-1.0 と CC BY-ND 4.0) がマニフェスト・`NOTICE`・`THIRD_PARTY_TERMINOLOGIES(.ja).md` にあり、ライセンスの結論を出していない | `test_jami_package_license_facts_are_recorded` |
| `coding_package.py` がパッケージ id・版をマニフェストから読み、ファイル名定数が `required_files` と等しい | `test_coding_package_reads_its_pins_from_the_manifest` |
| `.github/jp-validator-pins.env`、`.github/us-validator-pins.env`、JP-CLINS ゲートのワークフローがマニフェスト (URL、SHA256、id、版) と等しい | `test_jp_validator_pins_equal_the_manifest`、`test_us_validator_pins_equal_the_manifest`、`test_jp_clins_gate_workflow_pins_equal_the_manifest` |
| 取得が SHA256 と `package.json` の版を検証する・安全でないアーカイブメンバーを拒否する・冪等であること、解決順、status の出力、JP のエラーが取得コマンドを示すこと | `tests/unit/codes/test_terminology_cli_4814.py` |
| NOTICE と一覧が sdist に入る | `tests/unit/codes/test_code_file_versions_4027.py` |

## 9. 予定のフェーズ (META #4812)

各フェーズはマニフェストに任意フィールドを足す。既存フィールドの意味は変えない。

| フェーズ | Issue | 追加するもの |
|---|---|---|
| CLI (完了) | #4814 | `clinosim terminology status / fetch / import` (§4a)、§4 のキャッシュディレクトリ、マニフェストからのローダー解決 (Python に版の定数を置かない) |
| CI | #4815 | ワークフロー・リリース・nightly 監査がコマンド経由で取得。pin ファイルとゲートの inline pin を廃止してマニフェストを参照 |
| 利用者向け文書 | #4816 | 国別の「用語体系の入手と更新」、データセットカード |
| Refresh | #4817 | すべての同梱出典についてマニフェスト駆動の refresh スクリプト |
| 由来 | #4818 | display ごとの由来マップと表示文チェック |
| 更新確認 | #4819 | `clinosim terminology update --check` (新しい公開版の報告) |
| 国別データ | #4820 | プロファイルファミリーと実装をデータとして宣言 |

## 10. 既知の不一致

マニフェスト作成時 (2026-12-12) に見つけたもの。正しい値が判断事項のため、記録のみで変更していない。

- `fhir-profiles-us-core.yaml` は US Core 9.0.0、`.github/us-validator-pins.env` は 8.0.0 (チェックサムなし)。マニフェストは両方を持つ (`edition` 9.0.0、パッケージ `8.0.0`)。
- `fhir-profiles-jp-core.yaml` は JP Core 1.2.0、validator は JP-CLINS 1.13.0 が依存する JP Core 1.1.2-clins を固定している。
- `jp-validator-pins.env` は jpfhir-terminology を `jpfhir-terminology.r4#2.0.0` として固定するが URL は 2.2606.0 を配信する。意図的 (JP-CLINS パッケージが宣言する 2.0.0 依存はどのレジストリにもない)。マニフェストでは `alias_version` として保持する。
- JP-CLINS 1.13.0 は 2 つの異なる tarball として配信されている。`.../clins/igv1.13.0/package.tgz` (SHA256 `37ac6859...`、package.json の date 20260831230235) と `.../clins/igv1/package.tgz` (SHA256 `1a3a77f9...`、date 20260831023035)。validator の pin は前者、JP-CLINS ゲートは後者を使う。各 SHA256 は各 URL に対して正しい。マニフェストはバージョン付き URL を本体、もう一方を mirror として持つ。どちらにそろえるかは CI フェーズ (#4815) で決める。
- JP-eCheckup のレジストリファイルは、パッケージ版 1.7.0 でなく CodeSystem の版 `1.0.0` を持つか版を持たない。`mhlw-echeckup-section-codes.yaml` は `jpfhir-eCheckup#1.7.0`。マニフェストは各ファイルをそのまま記録する (`version` 上書き)。
- `yj_strengths.yaml` と `rxnorm_scd.yaml` は `metadata.version` を持たない。読んだ版は `metadata.source` にある。
