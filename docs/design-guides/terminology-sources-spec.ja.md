# 外部用語体系の出典 — 仕様

状態: **規範**。外部の用語体系・標準 (JP Core、JP-CLINS、jpfhir-terminology、JP-eCheckup、MEDIS、JLAC10、ICD、LOINC、SNOMED CT、RxNorm、HL7 terminology、US Core など) を追加・更新・取得・固定する変更はすべてこの文書に従う。従えない変更は、同じ PR でこの文書を理由付きで改訂する。

英語版: [`terminology-sources-spec.md`](terminology-sources-spec.md)。関連: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) (コードの登録・解決・表示)、[`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。

## 1. 目的と原則

外部の用語体系は新しい版を公開する。同梱してよいものも、してはならないものもある。利用者が、clinosim が対応する(将来対応する)すべての国・言語について、出典のライセンスや同梱方針に反することなく、必要なものをできるだけ簡単に入手し更新できなければならない。

1. **マニフェストは 1 つ。** `clinosim/codes/sources.yaml` がすべての外部出典を列挙する。版・パッケージ URL・チェックサムはここにだけ書く。レジストリファイル (`codes/data/`)、スナップショット (`codes/authoritative/`)、Python、ワークフローはこれと照合され (§8)、マニフェストが持つ値を再掲しない。
2. **取り扱いはライセンスと同梱方針で決める。利便性では決めない。** 同梱するのは、clinosim が必要とする抜粋 (出力するコードとその display) か、所有者の条件が許す場合に限り所有者のファイルそのまま (`bundled-upstream`、[`upstream-files-spec.ja.md`](upstream-files-spec.ja.md)) のどちらか。同梱しないパッケージ (JP-CLINS、JP Core、jpfhir-terminology、JP-eCheckup) は利用者が取得し、所有者の条件の下で保持する。
3. **ライセンスは事実であって結論ではない。** マニフェストは、所有者のページまたはパッケージが述べていることを、読んだページと日付とともに記録する。利用者が何をしてよいかは書かない。
4. **国ごとの差はコードでなくデータで。** 国や言語を足すと出典とレジストリデータが増える。Python に版の定数は増えない (§7)。

## 2. 取り扱いクラス

各出典の `handling` は 1 つ。

| クラス | 意味 | 置き場所 | 更新方法 |
|---|---|---|---|
| `bundled-registry` | コードと display をキュレーション済みのレジストリファイルとして同梱 | `codes/data/<system>.yaml` | ファイルとマニフェストの版を同時に変える PR |
| `bundled-snapshot` | 検証済みの抜粋をスナップショットとして同梱し、レジストリはこれと突き合わせる。レジストリファイルにも反映される | `codes/authoritative/*.json` (+ `codes/data`) | 出典の refresh スクリプト (`refresh_script`)、または手作業の PR |
| `bundled-upstream` | 所有者のファイルをバイト単位でそのまま同梱し、実行時に読む | `codes/upstream/` | ファイルとマニフェストの pin を同時に差し替える PR ([`upstream-files-spec.ja.md`](upstream-files-spec.ja.md)) |
| `fetched-package` | 利用者が取得するパッケージ・成果物。リポジトリにも PyPI パッケージにも同梱しない。レジストリ用の抜粋は同梱することがある | 利用者のキャッシュ (§4) | `clinosim terminology fetch` (§4a) |
| `user-imported` | 利用者が自分のライセンスで入手して導入する内容 (clinosim の複製なし)。現在は SNOMED CT | 利用者のキャッシュ (§4) | `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` または `clinosim terminology import` (§4a) |
| `reference-only` | 識別子や URL だけを使う。複製しない | なし | — |

ライセンスが `not confirmed` の出典に対し、複製範囲を広げる取り扱いは与えない。広げるにはメンテナーの判断が要る (`THIRD_PARTY_TERMINOLOGIES.ja.md` を参照)。

`handling` とは別に、出典は `distribution: bundled` (既定) か `distribution: fetch-required` (同梱せず、利用者が生成の前に取得する) のどちらかである。この軸は [`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md) が定める。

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
| `distribution`、`required_for`、`licence_url`、`licence_acknowledgement_required`、`optional` | 内容を同梱するか利用者が取得するか、どの国が必須とするか、所有者のライセンスのページ、`fetch` が先に確認を記録するか、どの国も必須としない任意の上書きか: [`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md) 第 2 節 |
| `edition` | clinosim が照合している版 (文字列)。版を持たない出典は `null` |
| `registry` | 反映先のレジストリファイル: `file`、任意の `version`、`note`。`version` 省略 = 出典の `edition`、値あり = そのファイルの `metadata.version`、`null` = ファイルに無い |
| `snapshots` | 反映先のスナップショット: `file`、任意の `edition_text` (スナップショットの `metadata` に含まれるべき文字列。省略 = `edition`) |
| `upstream_files` | `bundled-upstream` の出典 (または clinosim が無変更で同梱もしている取得型の出典) の各ファイル (公開されたままの形): `file`、`sha256`、`url`、`retrieval_date`、`format`、`key`、`columns`、`members`、`encoding`、`note`。各項目は [`upstream-files-spec.ja.md`](upstream-files-spec.ja.md) が定める |
| `packages` | 取得する出典の各パッケージ・成果物: `id`、`version`、`url`、`sha256`、`role`、`note`、`required_files` (ローダーが読むファイル)、`alias_id` / `alias_version` (validator が展開する際の id と version)、`mirrors` (同じ版で内容が異なる別 URL: `url`、`sha256`、`note`)、`accepted_sha256` (所有者が `url` を再公開する前に配信していた旧ビルドの SHA256。ダウンロードはしないが、マーカーがそれを持つキャッシュは導入済みとして扱い続ける)、`env_dir_var` (ローダーがこのパッケージのファイルのディレクトリとして明示的に読む環境変数名、§4)、`validator` (`ig` = FHIR validator に `-ig` で渡す、`dependency` = IG が依存するので validator のパッケージキャッシュに置くだけ、省略 = validator は使わない。§4b)、`validator_dependencies` (IG が必要とするのに `package.json` が宣言していないパッケージの `id: version`。validator 用のコピーにだけ加える。§4b) |
| `validator_args` | 国コードごとの FHIR validator の追加フラグ。jar の出典のみ (§4b) |
| `refresh_script` | 提供元の公開サービスまたはダウンロードから同梱抜粋を作り直すリポジトリ内のスクリプト (§4d)。`refresh_args` はその固定引数 |
| `refresh_procedure` | スクリプトの無い同梱ソース、または取得パッケージから同梱する抜粋の手作業の手順 (§4d) |
| `later_editions` | `edition` 以外の版から読んだ同梱コンセプトがある場合のその版 (版が混在するスナップショット)。版が 1 つなら空 |
| `update_check` | 公開されている最新版の調べ方 (§4c): `kind` (`fhir-package-registry` / `url-regex` / `none`)、`scheme` (`semver` / `date` / `year`)、`package_id` / `registry_url`、`url` / `pattern`、`date_format`、`expected_months` (`none` の場合: 提供元がリリースする暦月。更新監視がその月に手作業確認のリマインダー Issue を立てる)、`note`。省略 = その出典は未調査 |
| `license` | `name` (所有者が名指すライセンス、なければ `not confirmed`)、`url`、`read_date`、`statements` (`where`、`text`、`url`、原文どおり)、`handled_as` (§6)、`note` |
| `attribution` | 所有者が求める表示文 (判明している場合)。NOTICE に載せる |
| `notes` | メンテナーが知るべきこと (逸脱、判断) |

フィールドを置き換えで改名しない。改名は `schema_version` を上げ、同じ PR で移行する。

## 4. 取得パッケージの解決

取得パッケージを必要とするローダー (例: JP 検体コーディング `clinosim/modules/output/fhir_r4/labs/coding_package.py`。汎用の読み手は `clinosim/codes/fetched.py`) は、`clinosim/codes/terminology_cache.py` の `locate_package` で、次の順に解決し、最初に見つかったところで止まる。

1. マニフェストがそのパッケージに対して名指す環境変数 (`env_dir_var`。現在は JP-CLINS のパッケージ用の `CLINOSIM_JP_CLINS_PKG_DIR`。パッケージのファイルを置いたディレクトリ)。
2. clinosim のキャッシュ: `$CLINOSIM_TERMINOLOGY_DIR`、なければプラットフォームのユーザーキャッシュディレクトリ (macOS `~/Library/Caches`、Linux `$XDG_CACHE_HOME` または `~/.cache`、Windows `%LOCALAPPDATA%`) 内の `clinosim` フォルダの `terminology` フォルダ。その下の `<package id>#<version>/package/`。
3. `~/.fhir/packages/<package id>#<version>/package/` (FHIR パッケージキャッシュ)。
4. どれも無ければ、そのパッケージは未導入であり、呼び出し側が取得コマンドを添えて報告する。

パッケージ id と版はマニフェストから得る。各パッケージは個別に解決するので、パッケージの結合は不要である (JP-CLINS の StructureDefinition は JP-CLINS パッケージから、JLAC の CodeSystem は jpfhir-terminology パッケージから探す)。置き場所は、そのパッケージの `required_files` が全て揃っているときに有効とする (`required_files` を持たないパッケージは、ディレクトリがあれば有効)。環境変数名は Python ではなくマニフェストが持つ。そのディレクトリには複数パッケージのファイルを置いてよく (結合ディレクトリ)、`package.json` が同じパッケージの別の版を名乗るときは警告を出してそのファイルを使う。使った場所は debug ログに出し、`clinosim terminology status` が表示する。これ以外の探索はしない (利用者に見えず設定もできない場所は解決手順ではない)。取得するパッケージのバイト列は取得時に `sha256` で検証する。`package.json` の `version` がリリースを、SHA256 がバイト列を固定する (URL のパスは再公開され得る)。

## 4a. `clinosim terminology` コマンド

`clinosim terminology` (`clinosim/simulator/cli_terminology.py`。キャッシュと取得のコードは標準ライブラリのみの `clinosim/codes/terminology_cache.py`):

- `status [--country XX] [--dir PATH] [--json]`: 出典ごとに handling、版、ライセンス名と `handled_as`、attribution、各パッケージの pin した版・解決先 (§4)・そこで見つかった版を表示する (取得必須の出典は、配布区分と確認の状態も表示する)。
- `fetch (--country XX [--with-validation] | SOURCE_ID ...) [--dir PATH] [--force] [--accept-license SOURCE_ID]`: 各パッケージの URL (次に `mirrors`) をダウンロードし、その URL の SHA256 を検証し、`.tgz` を安全に展開する (絶対パス・`..`・リンク・特殊ファイルは拒否)。`package/package.json` が pin した `version` であることと `required_files` が全て在ることを確認し、`<cache>/<package id>#<version>/` へ原子的に移す。失敗してもキャッシュには何も残らない。`.jar` 成果物はファイルのまま置く。取得済みで検証済み (既知の SHA256 を持つ `.clinosim-package.json` マーカー) のパッケージは飛ばし、`--force` で再取得する。`--country` はその国の `fetched-package` 出典のうち `required_files` を持つパッケージ (生成が読むもの) を選ぶ。持たないもの (JP Core、JP-eCheckup: validator 専用) は `--with-validation` が要る。全国共通 (`*`、例: validator の jar) の出典は id で取得する。失敗が 1 つでもあれば終了コード 1。`--accept-license` とそれが記録する確認は [`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md) 第 5 節、`--snomed-rf2`・`--tx-server`・`--tx-delay` (利用者自身の SNOMED CT の内容を導入する) は同第 7a 節が定める。
- `import SOURCE_ID PATH [--dir PATH]`: `user-imported` 出典のファイルまたはディレクトリを `<cache>/<source id>#<edition。無ければ `user`>/` へコピーする。何も検証しない。該当する出典は `snomed-ct` だけで、その表示文は通常 `fetch snomed-ct --snomed-rf2` が書く。それ以外の出典 id は、取り込み可能な出典の一覧を示して拒否する。
- `validator --country CC (--jar | --args | --home DIR)`: §4b を参照。
- `provenance [FILE [--code CODE]] [--json]`: §8a を参照。
- `update --check [--country XX] [--json] [--fail-on-newer] [--timeout 秒]`: 公開されている新しい版を報告する (§4c)。
- `refresh SOURCE_ID [--dry-run] [-- スクリプトの引数]`: その出典の `refresh_script` を実行する (§4d)。

## 4b. FHIR validator と CI

検証ワークフロー (`jp-validate.yml`、`us-validate.yml`) と `scripts/validate_jp.sh` / `scripts/validate_us.sh` は、validator の jar と IG パッケージを、独自の URL でなくキャッシュから得る。

- `clinosim terminology fetch --country CC --with-validation` が、その国のパッケージと validator の jar (`hapi-fhir-validator` 出典、countries `*`) を取得する。
- `clinosim terminology validator --country CC --jar` は jar のパスを表示する。`--home DIR` は `validator` の役割を持つ各パッケージを `DIR/.fhir/packages/<alias_id または id>#<alias_version または version>/package` (validator が探す場所。`-Duser.home=DIR` で実行する) にコピーし、コピーから LOINC の CodeSystem (fragment でも complete でも、index の有無を問わず) を除き (tx.fhir.org は完全な LOINC を持ち、tx-resource として送られた LOINC を拒否する)、パッケージの `validator_dependencies` をコピーの `package.json` に加え (validator は `package.json` が宣言するものだけを読み込む)、パッケージごとに 1 行 (`ig` または `dependency`、出典 id、`<id>#<version>`) を表示する。`--args` は、マニフェストが国ごとに持つ validator の追加フラグ (`hapi-fhir-validator` 出典の `validator_args`。US は `-locale en-US -sct us`、JP は `-locale en-US`。マシンの言語に依らず display を英語で検査し、SNOMED CT US Edition の概念を含む US Core の value set を解決する) を 1 行 1 個で表示する。スクリプトは `--args` のフラグと `ig` の行を `-ig <id>#<version>` として渡す。オンラインのパッケージ解決は残さないので、pin されていない IG に対して検証することはない。
- パッケージが必要なワークフローはすべて、コンポジットアクション `.github/actions/fetch-terminology` を呼ぶ。これは `clinosim terminology fetch` を実行し、既定のキャッシュディレクトリを `clinosim/codes/sources.yaml` のハッシュをキーに `actions/cache` でキャッシュする。ゲート・`nightly.yml` は `--country jp`、検証ワークフローは `--with-validation`。ワークフローにもスクリプトにもパッケージの URL や SHA256 は無い (§8)。CI は `CLINOSIM_JP_CLINS_PKG_DIR` を設定しない。ローダーが各パッケージをキャッシュから見つける。
- `release.yml` はパッケージを取得しない。リリースに添付するのは sdist と wheel だけで、データセットプリセットもコードカタログも付けない。JP の検査軸は別の JP-CLINS ゲートのワークフローが検査する。
- `clinosim simulate --country jp` は、まず取得内容の事前確認 (`fetched-terminology-spec.ja.md` 第 3 節) を実行する。これは回避できない。その後で JP-CLINS の検体コーディング用パッケージがなお読み込めない場合、`--allow-legacy` (または `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1`) で JP-CLINS 非準拠の旧 5 桁 JLAC10 出力を受け入れない限り、コマンドは終了コード 2 で止まる。データを出荷する処理はこの逃げ道を使わない。

## 4c. 新しい版の確認

`clinosim terminology update --check` (`clinosim/codes/update_check.py`、標準ライブラリのみ) は、各出典の `edition` を、その出典の `update_check` が指す提供元の一覧にある最新版と比べる。キャッシュへのダウンロードも、ファイルの変更も行わない。

- `kind: fhir-package-registry`: `GET <registry_url>/<package_id>` (既定のレジストリは `https://packages.fhir.org`)。JSON の `versions` に公開済みの全版が並ぶ。最新の安定版を採る (`-ballot` などの接尾辞付きは、安定版が無いときだけ対象)。
- `kind: url-regex`: `GET url` し、`pattern` (捕捉グループはちょうど 1 つ) の一致をすべて版とみなし、`scheme` で最新を採る。
- `kind: none`: 提供元が安定した機械可読の一覧を出していない。`note` に試した内容と日付を残す。`update_check` 自体が無い出典は未調査。どちらも `unknown` と表示する。
- `scheme`: `semver` (数値の `major.minor.patch`、リリースはプレリリースより新しい)、`date` (ISO の `2026-10-28`。一覧の書式が違うときは `date_format` に `strptime` 書式、例 `%d-%b-%Y`)、`year` (先頭の 4 桁: `FY2027` と `2027` は同じ)。
- 出力: `source / current / latest / status` の表、または `--json` (`{"sources": [{source_id, current, latest, status, reason}]}`)。`status` は `up-to-date`、`newer available`、`reason` 付きの `unknown`。通信失敗・JSON でない応答・版が書かれていない一覧・方式に合わない版は、その出典だけ `unknown` にし、他の出典は引き続き確認する。出典ごとに 1 リクエスト、再試行なし、既定タイムアウト 10 秒、`User-Agent: clinosim/<version>`。
- 終了コードは結果によらず 0。`--fail-on-newer` を付けると、`newer available` が 1 件でもあれば 1 (定期 CI 用)。
- `update_check` は、一覧を実際に取得して安定していると確認してから出典に加える。現在、`us-core` と `hl7-terminology` はレジストリの一覧を使い、`rxnorm` は `https://rxnav.nlm.nih.gov/REST/version.json` (RxNav が配信しているデータの日付で、マニフェストの edition が記録するものと同じ種類。RxNorm のリリース名ではない) を、`icd10cm` は CDC のディレクトリ `https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/` の年フォルダを読む。残りは `none` で、それぞれ試した内容を note に残す: LOINC (bot 確認ページ)、SNOMED CT Global Patient Set と CVX (安定した一覧なし)、内閣府の祝日ファイル、JLAC10 と JAMI の 4 パッケージ (パッケージレジストリに無く、jpfhir.jp 配下に `package-list.json` も無い)、`snomed-ct` (提供元のリリース一覧はログインの向こうにあり、利用者が自分の持つリリースを導入する)。定期的な更新監視 (`.github/workflows/terminology-update-watch.yml`、規則は [`upstream-files-spec.ja.md`](upstream-files-spec.ja.md) 第 5 節) は、新しい版、または `expected_months` の月を Issue にする。
- `newer available` は判断のきっかけであり指示ではない。出典の更新は §5 に従い、同梱する出典では §2 のライセンスと同梱の規則にも従う。

## 4d. 同梱ソースの更新

`clinosim terminology refresh SOURCE_ID [--dry-run] [-- スクリプトの引数]` (`clinosim/codes/refresh.py`) は、同梱スナップショットを作り直す唯一の入口である。リポジトリのチェックアウトが必要で、多くのスクリプトは提供元の公開サービスにアクセスする。

- `refresh_script` を持つ同梱ソース (`bundled-registry`、`bundled-snapshot`) は、そのスクリプトを `refresh_args` 付きで実行する。`--dry-run` はそのまま渡され (読み取りと報告だけで書き込まない)、`--` 以降はスクリプトに変更なく渡される (ダウンロード済みのマスターが必要なスクリプトは、そのパスをここで受け取る)。
- スクリプトの無い同梱ソース (提供元に安定した機械可読のサービスが無い、または URL が変わるダウンロードファイルである) は、`refresh_procedure` を表示して終了コード 2 で終わる。同梱ソースはすべてスクリプトか手順のどちらかを持ち、ガードテストが確認する。
- `fetched-package`、`user-imported`、`reference-only` のソースは拒否する。リポジトリには作り直さない (取得パッケージは `fetch` で入手する)。取得パッケージから同梱する抜粋の手順は、拒否のメッセージに添えて表示する。
- 現在のスクリプト: RxNorm は `scripts/refresh_rxnorm_scd.py` (RxNav)、YJ の規格表は `scripts/refresh_yj_strengths.py` (同梱の薬価基準収載品目リストのワークブックから `yj_strengths.yaml` を書き直し、`--check` で検証する)。リスト自体 (`yj-mhlw-price-list`) にスクリプトはなく、メンテナが 4 つのワークブックを省が公開したまま差し替える。
- 版が混在するスナップショットは `edition` (基準) と `later_editions` で記録する。現在これを必要とする出典は無い。

同梱のスナップショット・レジストリ出典を新しい版に移す手順: マニフェストの `edition` (と、版を含むスナップショットのファイル名) を変え、`clinosim terminology refresh SOURCE_ID` を実行し、差分を確認し、レジストリファイルの `metadata.version`、`NOTICE`、`THIRD_PARTY_TERMINOLOGIES(.ja).md` を更新して、§8 のテストを実行する。

## 5. 更新手順

出典を新しい版に移すとき:

1. 所有者から新しい版を入手する (同梱のスナップショット・レジストリ出典は refresh スクリプトがあればそれで)。
2. レジストリファイルとスナップショットを更新し、各ファイルの `metadata.version` を設定する。
3. 出典の `edition` を更新する (ファイルが正当に異なる場合のみ `version` / `edition_text` の上書きを `note` 付きで)。取得パッケージは `version`、`url`、`sha256`、`mirrors` も。
4. `pytest tests/unit/codes/test_terminology_sources_4813.py` を実行する。旧版のままのファイルや pin はすべて失敗する。
5. `NOTICE` と `THIRD_PARTY_TERMINOLOGIES(.ja).md` (件数、表示文) を更新し、所有者のライセンスページを読み直して `read_date` を記録する。

pin ファイルやワークフローの変更は要らない。validator・ゲート・リリース・nightly はマニフェストを読む (§4b)。CI アクションのキャッシュキーはマニフェストとともに変わるので、新しいパッケージが取得される。

## 6. 表示文とライセンスの事実

- `license.name` は所有者が**名指す**ライセンス。ページを読めなかった、またはライセンス名がない場合は `not confirmed`。`package.json` とリソースの copyright が食い違うパッケージは、両方を `statements` に記録し、`name` は `not confirmed` のままにする。
- `license.handled_as` は、事実が食い違う、またはライセンスが未確認のときに clinosim が適用する取り扱いを記録する。メンテナーの判断であり、法的結論ではない。JAMI の出典 (JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology) は `CC-BY-ND-4.0` で、package.json (CC0-1.0) とリソースの copyright (CC BY-ND 4.0) のうち厳しい読み方を採り、JAMI への問い合わせはしない。パッケージは同梱しない。抜き出した display は改変せず原文のまま保持する (§8a のガードテストがある)。別の表現が必要なら、改変した JAMI の display ではなく clinosim 自身の文言を使う。`NOTICE` に表示文を載せる。
- `license.read_date` はページまたはパッケージを読んだ日付。日付なしで事実を引き継がない。
- `attribution` は所有者が求める文。`NOTICE` がすべての表示文を載せる。`attribution` を持つ出典は NOTICE にも載る。
- 出典は読んだものからのみ引用する (記憶からは引かない)。

## 7. 国と言語

国や言語の追加は、コードでなく出典の追加である。`countries` を持つ新しい `sources` エントリ、その下に列挙する新しいレジストリファイルとスナップショット、取得パッケージなら `packages` の pin。Python は国で版を選ばない。出典のローダーは pin をマニフェストから読む。マニフェストは出典だけを持ち、国別のプロファイルファミリーや実装は宣言しない (§9)。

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
| 同梱ソースはすべてスクリプトか手作業の手順を持つ。スクリプトは `--dry-run` を受け付ける。`terminology refresh` は取得・取り込み・参照のみのソースを拒否し、スクリプトの無いソースは手順を表示する | `tests/unit/codes/test_terminology_refresh_4817.py` |
| 出典表示文書 (`NOTICE`、`THIRD_PARTY_TERMINOLOGIES.md`) が各同梱ソースの版と `later_editions` を名指しする。版を含むスナップショットのファイル名がマニフェストの版と一致する。混在スナップショットのメタデータが後の版を名指しする | 同じファイル |
| ライセンス名を書く場合はページと読んだ日付がある | `test_license_facts_are_dated_when_a_license_is_named` |
| JAMI パッケージの事実 (CC0-1.0 と CC BY-ND 4.0) がマニフェスト・`NOTICE`・`THIRD_PARTY_TERMINOLOGIES(.ja).md` にあり、ライセンスの結論を出していない | `test_jami_package_license_facts_are_recorded` |
| `coding_package.py` がパッケージ id・版をマニフェストから読み、ファイル名定数が `required_files` と等しい | `test_coding_package_reads_its_pins_from_the_manifest` |
| どのワークフロー・コンポジットアクション・スクリプト・`.github` 配下のファイルも、マニフェストのパッケージまたは validator jar の URL・SHA256 を書き直さず、旧 pin ファイルは無い (単一の出所) | `test_no_workflow_or_script_restates_a_manifest_pin` (`tests/unit/codes/test_terminology_sources_4815.py`) |
| validator 用パッケージは alias の名前で配置され、LOINC fragment は除かれ、jar のパスが表示される | `tests/unit/codes/test_terminology_validator_4815.py` |
| 取得が SHA256 と `package.json` の版を検証する・安全でないアーカイブメンバーを拒否する・冪等であること、解決順、status の出力、JP のエラーが取得コマンドを示すこと | `tests/unit/codes/test_terminology_cli_4814.py` |
| `update_check` の検証、方式ごとの版比較、出典単位の通信失敗・不正 JSON・ページ変更が `unknown` になること、CLI の表・`--json`・`--fail-on-newer` (HTTP はモック、通信なし) | `tests/unit/codes/test_terminology_update_check_4819.py` |
| NOTICE と一覧が sdist に入る | `tests/unit/codes/test_code_file_versions_4027.py` |
| すべてのレジストリファイルと言語に由来の主張がある。`snapshot` の主張はスナップショットと、`package` の主張はインストール済みパッケージと一致する。例外は古くも未知でもない。帰属表示の文言が NOTICE にある。生成した件数表とスナップショットの「件数」列がファイルと一致する | `tests/unit/codes/test_display_provenance_4818.py` (§8a) |

## 8a. 表示文の由来

`clinosim/codes/display_provenance.yaml` は、`codes/data/` の各ファイルと、そのファイルが文言を持つ言語ごとに、表示文がどこから来たかを記録する。`clinosim.codes.provenance` (`load_provenance()`、`origin_of(file, code, lang)`) で読み、読み込み時に検証し (Pydantic、`extra="forbid"`)、`clinosim terminology provenance [FILE [--code CODE]]` で表示し、`tests/unit/codes/test_display_provenance_4818.py` で検査する。

**表現。** コード 1 件ごとのエントリではなく、ファイル × 言語ごとの既定と、コードごとの例外にする。レジストリには数千の文言があり、ファイルの大半は 1 つの規則に従う。コードごとのエントリはレジストリと足並みを揃える数千行になり、違う少数の文言を埋もれさせる。既定は所有者の文言と照合するので黙ってずれない。例外は人間の理由が要るコードを名指しするので、所有者の display ではない旧コードが隠れず見える。レジストリファイルには何も足さないので生成データは変わらない。検査は完全一致で、割合や閾値は使わない。マップはレジストリではなくマニフェストの隣に置くので、レジストリの編集と由来の編集は 2 つの小さな差分としてテストが突き合わせる。

エントリはレジストリのファイル名をキーにする。その下の `en` と `ja` がそれぞれ主張を持つ。`{code: {lang: text}}` の `codes` テーブルを持たないファイル (対応表、カタログ、マップ) は `other` が 1 つ主張を持つ。主張のフィールド:

| フィールド | 意味 |
|---|---|
| `origin` | `snapshot`: 同梱スナップショット (`codes/authoritative/*.json`) の文言と一致する。オフラインで検査する。`package`: 取得パッケージの CodeSystem の文言と一致する。パッケージがインストールされていれば検査する (CI のジョブはパッケージを取得する。パッケージが無い環境では検査を飛ばす)。`authority`: clinosim が写しを持たない名指しの出典の文言。ファイルヘッダー自身の主張で、機械的には検査しない。`clinosim`: clinosim が書いた文言。元の作者は外部の出典を記録しておらず、clinosim が持つどの出典とも一致しない |
| `source` | マニフェストの出典 id (`clinosim` では省略)。スナップショットはこの出典のスナップショット、パッケージはこの出典のパッケージでなければならない |
| `snapshots` / `package`、`codesystem` | 比較先のファイル、またはパッケージ id と CodeSystem の URL (コードは挙げたスナップショットのどれにあってもよい) |
| `match` | `exact` (既定)、`casefold` (大文字小文字を無視して一致: RxNav の薬剤名は小文字)、`prefix` (表示が長い出典文言の先頭: 点数表の区分見出し) |
| `authority`、`note` | 文言の取得元、平易な注記 |
| `exceptions` | `{origin: authority | clinosim, why, codes, source, authority}` のリスト。既定に従わないコードを、理由ごとにまとめて挙げる |

テストは次のとき失敗する: `snapshot` または `package` の主張のコードが例外でなく出典の文言と一致しない、例外が出典と一致している (古い例外)、例外がファイルにないコードを挙げている、ファイルや言語がマップにない、マップがマニフェストにない出典 id を挙げている。スナップショットと一致する文言のコードを足してもマップの編集は要らない。一致しないコードは、表示を直すか、理由付きで例外に足す。

**帰属表示の検査。** マップが挙げる出典ごとに、マニフェストの `attribution` があれば `NOTICE` に一字一句 (空白は無視) 載っている。ライセンスの事実が帰属表示を求める (`明記`、"attribution"、"acknowledg"、"following statement"、`BY-ND`) 出典は、マニフェストに `attribution` がある。`NOTICE` または `THIRD_PARTY_TERMINOLOGIES.md` がその所有者を名指しする。一覧の件数は手書きしない。`THIRD_PARTY_TERMINOLOGIES(.ja).md` 2.1 の表はマップとファイルから生成し、テストが突き合わせる。1 章の「件数」列は各スナップショットのエントリ数と等しい。

**JAMI の display は原文のまま。** JAMI の出典 (JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology) の `package` の主張が §6 のガードである。コードの日本語 display はパッケージの display と一字一句一致する。clinosim 自身の英訳は `clinosim` の主張で、改変した JAMI の文言ではない。

## 9. 未実装

マニフェストには、国別のプロファイルファミリーや実装を宣言する項目は無い。国のプロファイルは国プロファイル ([`country-profile-spec.ja.md`](country-profile-spec.ja.md)) が宣言し、マニフェストは国が使う出典 (`countries`) を列挙するだけである。

## 10. 既知の不一致

食い違いに見えるが、意図的なもの、または判断待ちのもの。

- US Core: clinosim の US の対象は US Core 9.0.0 (USCDI v6) で、メンテナーの決定である。マニフェストは `hl7.fhir.us.core#9.0.0` をバージョン付き URL `https://hl7.org/fhir/us/core/STU9/package.tgz` で pin し (`packages.fhir.org/hl7.fhir.us.core/9.0.0` と同一バイト。現行リリース URL `https://hl7.org/fhir/us/core/package.tgz` は別のバイトを配信するので使わない)、US の検証はこれを使う。ジェネレーターは 9.0.0 にまだ完全には準拠していない。US 検証ワークフローは手動・ラベル・nightly で実行され、PR ゲートの必須チェックではない。
- `fhir-profiles-jp-core.yaml` は JP Core 1.2.0 (マニフェストの出典 `jp-core` の edition) を名指し、validator のパッケージは JP-CLINS 1.13.0 が依存する JP Core 1.1.2-clins である。
- validator は jpfhir-terminology を `jpfhir-terminology.r4#2.0.0` として展開するが URL は 2.2608.0 を配信する。意図的 (JP-CLINS の ImplementationGuide、JP Core、JP-eCheckup が宣言する 2.0.0 依存はどのレジストリにもない)。マニフェストでは `alias_version` として保持する。ピンが 2.2608.0 なのは、JP-CLINS 1.13.0 対応版として公開された版だからである。pin している JP-CLINS パッケージの検体検査 ValueSet は `JP_CLINS_ObsLabResult_CoreLabo_CS` のバージョンを指定しないので、このピンを縛らない。
- JP-CLINS 1.13.0 は 2 つのパッケージとして配信されている。決定: clinosim は、所有者の検証ガイドが案内する `jp-eCSCLINS.r4` (`https://jpfhir.jp/fhir/clins/pkghistory/jp-eCSCLINS.r4-1.13.0.tgz`) を読み取りと検証に使う。もう一方の `clinical-information-sharing` (`.../clins/igv1.13.0/package.tgz`) は、CoreLabo のすべての ValueSet を CodeSystem のバージョン 2026.08 に固定しているので、ちょうどその版を収めた jpfhir-terminology とでなければ検査コードを解決できない。内容が異なるため `mirror` にもしない。`jp-eCSCLINS.r4` の `package.json` は `hl7.fhir.r4.core` だけを宣言し、ImplementationGuide は JP Core と jpfhir-terminology を宣言している。マニフェストの `validator_dependencies` が、この 2 つを validator 用のコピーに加える (§4b)。
- `mhlw-echeckup-section-codes.yaml` は clinosim が書いたファイル (`internal_files` の項目) で、`metadata.version` は、従うパッケージを表す `jpfhir-eCheckup#1.7.0` であり、CodeSystem の版ではない。
- `yj_strengths.yaml` と `rxnorm_scd.yaml` は `metadata.version` を持たない。代わりに `metadata` が出典を記録する (`yj_strengths.yaml`: 薬価基準収載品目リスト、`rxnorm_scd.yaml`: RxNav と取得日)。
