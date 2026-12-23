# 取得型用語 — 仕様

状態: **規範**。提供元の条件が自由な再配布を認めていない内容を追加・移動・読み取る変更は、すべてこの文書に従う。従えない変更は、同じ PR で理由を添えてこの文書を改訂する。

英語版: [`fetched-terminology-spec.md`](fetched-terminology-spec.md)

版・パッケージの固定・チェックサム・ライセンスの事実は、マニフェスト `clinosim/codes/sources.yaml` に置き、[`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md) が管理する。この文書は各ソースに 1 つの判断を足す。同梱するか、利用者が生成の前に取得するか。形式は [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) と同じ (規則・正準関数・ガードテスト)。

## 1. 原則

1. **同梱しないなら同梱しない。** `fetch-required` のソースは、リポジトリ・パッケージ・リリース資産のどこにもコピーを持たない。登録ファイルとスナップショットは隠すのではなく削除する。
2. **劣化させず、止める。** 要求された国の取得必須ソースが無いときは、案内を出して止まる。同梱や組み込みのテキストへ黙って切り替えない。
3. **リゾルバは 1 つ。** 取得必須ソースの内容はエミッタが `clinosim/codes/fetched.py` (第 4 節) だけを通して読む。そのソース用の同梱ファイルを開かない。
4. **ライセンスは利用者が持つ。** 提供元がライセンスを求める場合、取得時に利用者の確認を先に記録する。clinosim はライセンスを付与も検証もしない。
5. **メッセージは 2 言語。** 利用者に見せる文言は `clinosim/codes/fetched_messages.yaml` に英語と日本語を持つ。英語がフォールバック。

## 2. マニフェストの項目

`clinosim/codes/sources.yaml` の各エントリに次を置ける。

| 項目 | 意味 |
|---|---|
| `distribution` | `bundled` (既定) または `fetch-required` |
| `required_for` | そのソースを生成に必要とする国 (小文字の ISO 3166-1 alpha-2、または `"*"`)。`fetch-required` のみ |
| `optional` | どの国も必須としない `fetch-required` ソースに `true` を付ける。利用者が出力を良くするために導入する。`required_for` と `optional` のどちらか一方だけを指定する |
| `licence_url` | 提供元のライセンス・利用許諾のページ。案内に表示する。`fetch-required` では必須 |
| `licence_acknowledgement_required` | `true` なら `terminology fetch` がダウンロード前に利用者の確認を記録する。`fetch-required` のみ |

`fetch-required` のソースは `handling` が `fetched-package` (URL とチェックサムを固定したパッケージ)、`fetched-file` (Excel ブック等の単独ファイルを URL とチェックサムで固定したもの。第 4a 節)、または `user-imported` (利用者が導入する内容) で、`required_for` (または `optional`) と `licence_url` を持ち、登録ファイルもスナップショットも供給しない。これ以外の組み合わせはローダが拒否する。したがって、ソースを取得必須にするのは、マニフェスト 1 か所の編集と、読み手をリゾルバに切り替えること (第 4 節) だけで済む。

## 3. 事前確認

国のコードを書き出すすべてのコマンドは冒頭で `enforce_fetched_content(country)` を実行する。対象は `simulate` (別名 `generate`)、`narrate` (ナラティブはソースから読んだ display を印字する)、`validate`、`test-disease`、`test-encounter`、`export-fhir`、`catalog-codes`、`enumerate`。その国の取得必須ソースのうち、入っていないもの、または必要な確認の記録が無いものをすべて列挙し、標準エラー出力に出して終了ステータス 2 で終わる。ソースごとに、どのソースか、正確なコマンド (`clinosim terminology fetch --country jp`。確認が必要なら `--accept-license SOURCE_ID` 付き。SNOMED CT 以外の利用者が取り込むソースは `clinosim terminology import SOURCE_ID PATH`、SNOMED CT は `clinosim terminology fetch snomed-ct --snomed-rf2 PATH`)、提供元のライセンスのページを示す。

メッセージの言語は `$CLINOSIM_LANG`、なければ国の言語、なければ英語。ライブラリから呼ぶ場合は `check_fetched_content(country)` が同じ文面で `FetchedContentMissingError` を送出する。

## 4. リゾルバ

| 関数 | 返すもの |
|---|---|
| `required_sources(country)` | 国が必要とする取得必須ソース |
| `missing_sources(country)` | そのうち未取得または未確認のもの |
| `content_dir(source_id, package_id=None)` | 取得した内容のディレクトリ。無ければ `FetchedContentMissingError` |
| `load_table(source_id, relpath)` | 内容の JSON または YAML ファイルを解析したもの |
| `codesystem_entries(source_id, relpath, package_id=None, kind="codesystem")` | 取得したパッケージの FHIR CodeSystem ファイルの `{code: {"ja": 文字列, "en": 文字列}}`。文言の無い言語は含めない。`analyte5` を指定すると JLAC10 を 5 桁の分析物コードとして読む。ローダーが `clinosim/codes/fetched_systems.yaml` に列挙したコードシステムに使う |
| `display(source_id, relpath, code, lang)` | `コード -> 文字列` または `コード -> {言語: 文字列}` の表からの表示。その言語が無ければ英語、コードが無ければ `None` |

内容は用語キャッシュ (`$CLINOSIM_TERMINOLOGY_DIR`、なければプラットフォームのユーザーキャッシュ) から、取得済みパッケージと同じ場所規則 (用語ソース仕様の第 4 節) で読む。無ければ例外で、既定のテキストは無い。

## 4a. 取得するファイル

`handling: fetched-file` のソースは、ファイルを `upstream_files` に列挙する ([`upstream-files-spec.ja.md`](upstream-files-spec.ja.md) 第 2 節: ファイル名・SHA-256・提供元の URL・取得日・形式)。`clinosim terminology fetch` (`--country` またはソース id 指定) は各ファイルを `url` からダウンロードし、固定した SHA-256 と一致しなければ拒否し、無改変のまま `<キャッシュ>/<ソース id>#<版>/<ファイル名>` に書く (`terminology_cache.fetch_file`。固定した SHA-256 と一致するファイルが既にあれば何もしないので、コマンドは冪等)。列挙したファイルがすべてそのディレクトリにあれば、そのソースは導入済みとみなす。読み手は `clinosim/codes/upstream.py` (`table`、`row`、`value`) で解析済みの表を得る。これはキャッシュからファイルを探し、プロセスで最初に読むときに SHA-256 を確認し、無ければ `FetchedContentMissingError` を送出する。ほかの写しは開かない。同じ項目で、単独の CSV や Shift-JIS のメンバーを含むアーカイブ (`format: zip-member`) も記述できるので、後続のソースにマニフェストの新しい形は要らない。`xlsx` ファイルはワークシート名 (`sheet`)、列名の行 (`header_row`、既定 1)、キー列 (`key`) を指定し、`upstream.py` が標準ライブラリだけで読む。

コードは同梱するが名称は提供元のファイルであるコードシステムでは、名称をローダー (`clinosim/codes/loader.py` の `_UPSTREAM_DISPLAYS`) が付け足す。したがって、名称が要らない問い (コードが存在するか) は取得ファイルなしで動く。

ICD-10 (Issue #4930): `codes/data/icd-10.yaml` は 497 コードのみを持つ。日本語出力でのコードの日本語名称は、省の基本分類表 `kihon2013.xlsx` の `コード名` である (ソース `icd10-mhlw-ja`、`fetched-file`、`jp` で必須、確認は不要)。WHO ICD-10 の英語 title は、導入済みならパッケージ `fhir.tx.support.r4` 0.37.0 (ソース `icd10-who`、`fetched-package`、任意。`clinosim terminology fetch --country jp` が一緒に導入する) から読み、無ければ無い。このとき日本語出力の ICD-10 コードに英語を求めると、WHO の文言なしでコードだけが返る (clinosim が CDC から同梱する、2 つの分類が共有するコードの ICD-10-CM の文言が代わりになることはある)。日本語の文言も、コードそのものを表示として返すこともしない。WHO の文言は米国の出力には届かない。`icd-10-cm` に検索の sibling は無い。パッケージが持つ WHO の definition と inclusion term は、どの機能も読まない。読み手は `clinosim/codes/icd10_text.py` の 1 か所。

提供元がファイルを更新のたびに差し替えるソース (*ローリング*ファイル) は、マニフェストに `rolling` を持ち、取得の仕方が異なる ([`upstream-files-spec.ja.md`](upstream-files-spec.ja.md) 第 13 節)。固定したハッシュは使わず、提供元のページを読んで条件に合うリンクを 1 つ取り、ソースの検証関数が構造を確認できればファイルを受け入れる。ファイルは `<キャッシュ>/<ソース id>#<YYYYMMDD>/` に置き、キャッシュにある最新の版を読む。キャッシュに版が既にあるときは提供元のページを読まずにそれを使い、`clinosim terminology fetch --update` が新しい版を探す。医科診療行為マスター (Issue #4929、ソース `ssk-medical-procedures`、`jp` で必須、確認は不要) がこの種のファイルである。`codes/data/k-codes.yaml` は診療報酬のコード、clinosim の英訳、コードごとにその名称を与えるマスターの行 (`master_names`) を持ち、コードの日本語名称はその行の名称を `clinosim/codes/ssk.py` が読む。米国の実行は一切要らない (登録簿はファイルなしで構築でき、`us` の事前確認はこのソースを挙げない)。キャッシュの版に clinosim が読む行が無くなっていれば、日本向けの実行は、その行を名指しして失敗し、別の文言は使わない。ページを読めないとき、`fetch` はそのページと、利用者がダウンロードしたファイル用の `clinosim terminology import ssk-medical-procedures PATH` を示す案内 (英語と日本語) を出して止まる。

## 5. 確認 (acknowledgement)

`clinosim terminology fetch` は、`licence_acknowledgement_required` のソースで確認の記録が無いものを、何かをダウンロードする前に拒否する。例外は次のいずれか: `--accept-license SOURCE_ID` (複数指定可)、`$CLINOSIM_ACCEPT_LICENSE` (カンマ区切りの id。スクリプト用)、標準入力が端末のときのプロンプトでの yes。記録は用語キャッシュの `acknowledgements.json` に、ソースごとに時刻・方法 (`flag`、`env`、`interactive`)・版・ライセンスのページとして書く。ダウンロード済みでも記録が無いソースは、事前確認が未取得と報告する。`clinosim terminology status` で状態を確認できる。

## 6. CI

ジョブは `.github/actions/fetch-terminology` で取得する。このアクションは用語ディレクトリ (確認ファイルを含む) をマニフェストのハッシュをキーにキャッシュする。確認が必要な取得必須ソースは、アクションの `accept-license` に渡す。ある国で生成するジョブは、先にその国の必須ソースを取得する。キャッシュにすべてのパッケージがそろっていないときは、アクションはまずメンテナーの非公開の CI 用ミラー (`CI_TERMINOLOGY_DEPLOY_KEY` シークレットの読み取り専用デプロイキーで読む非公開リポジトリ。アクションには `CLINOSIM_CI_MIRROR_KEY` として渡す) から足りないパッケージを写す。ミラーには取得キャッシュを改変せずに写したもの (パッケージのディレクトリ、または `fetched-file` のソースでは、ファイルを入れた `<ソース id>#<版>/` ディレクトリ) を置き、fetch は他のキャッシュと同じく固定した SHA256 と照合する。ローリングファイル (第 4a 節) も同じようにミラーへ置き、提供元のファイルを無改変で入れた `<ソース id>#<YYYYMMDD>/` ディレクトリとする (医科診療行為マスターでは `ssk-medical-procedures#20261201/s_ALL20261201.zip`)。これはハッシュではなく構造で検証し、キャッシュに版があれば `fetch` は提供元のページを読まないので、提供元がその後に新しい版へ移っていても CI は失敗しない。ミラーは配布の手段ではない。ソースを加えるのは、メンテナーがこの内部利用のために写しを持つことを規約が認めると確認した後に限る。キーがないとき (フォーク) はこの手順を飛ばし、fetch は本来の取得先から取得する。

## 7. 取得内容を必要とするテスト

`@pytest.mark.needs_fetched("<source id>")` を付けたテストは、そのソースが入っていないとき、理由と取得コマンドを添えてスキップされる (`tests/conftest.py`)。

## 7a. SNOMED CT (米国)

米国向けの表示文は、clinosim が無変更で同梱する SNOMED CT Global Patient Set (GPS。ソース `snomed-gps`、CC BY-ND 4.0。[`upstream-files-spec.ja.md`](upstream-files-spec.ja.md) 第 7 節) から読むため、米国の生成に取得手順は要りません。GPS は有効な概念ごとに米国の優先語を持ちます。GPS に載っていない概念、または GPS が無効とする概念は、コードだけで出力します。固定したリリースでは、妊娠の意向を表す US Edition の拡張概念 3 件 (454381000124105、454401000124105、454411000124108) と、古い概念 4 件 (103693007、227037002、256349002、303408005) が該当します。

SNOMED CT のライセンスを持つ利用者は自分の内容を導入できます。それは GPS より優先され、GPS に無い表示文を得る方法でもあります。`clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct` は、利用者がダウンロードした SNOMED CT リリース (米国国立医学図書館の US Edition、または International Edition。Description スナップショットと Language refset) から、clinosim が使う概念の米国英語の優先語 (と完全特定名) を読みます。`--tx-server URL` は、利用者が利用資格を持つ用語サーバーから `CodeSystem/$lookup` で読みます。既定のサーバーはなく、推奨するサーバーもありません。どちらもキャッシュの `snomed-ct#user/displays.json` に版 (edition) とともに書きます。ソース `snomed-ct` は `handling: user-imported`・`distribution: fetch-required`・`optional: true` (どの国も必須としない) で、ライセンス確認は必須です。米国の出力の `THIRD_PARTY_NOTICES.txt` は表示文の出どころの版を明記します。導入済みなら利用者の内容、なければ GPS のリリースです。

clinosim は SNOMED CT のそれ以外を使いません。階層も関係も定義も使いません。`tests/unit/codes/test_snomed_not_bundled_4926.py` は、clinosim が書いた記述がツリーに残らないことを保証し、許すのは無変更の GPS zip だけです。`tests/unit/codes/test_upstream_files_4952.py` がそのバイト列を固定します。利用者自身の内容にしかない表示文 (GPS に無い概念) を必要とするテストは `@pytest.mark.needs_snomed` を付け、開発者がその内容を導入した環境でのみ実行します。それ以外のテストは CI で GPS の表示文を使って実行します。日本は SNOMED CT のコーディングを出力せず、これらは不要です。

## 8. ガードテスト

`tests/unit/codes/test_fetched_content_4925.py`:

- 第 2 節のマニフェスト規則 (登録ファイル・スナップショットを持つ、国が無い、ライセンスのページが無い取得必須ソースは拒否);
- 取得必須ソースが同梱の登録ファイルやスナップショットを供給せず、その名前のファイルが `clinosim/codes/data`・`clinosim/codes/authoritative` に無いこと;
- すべてのメッセージが英語と日本語を同じプレースホルダで持ち、未知の言語は英語になること;
- 模擬ソースによるエンドツーエンド: `simulate` がメッセージと終了ステータス 2 で止まり、`terminology fetch` の後に動き、そのソースが不要な国では影響を受けないこと;
- 確認が拒否され、記録され (フラグ・環境変数・端末)、記録が無ければ再び要求されること;
- リゾルバがキャッシュを読み、無ければ例外を出すこと。

`tests/unit/codes/test_fetched_content_4930.py`:

- 厚生労働省の表と WHO のパッケージがツリーにもパッケージにも無いこと (削除したファイルが無く、どちらの提供元のファイルにある名称もパッケージのデータに現れない。名称は取得したファイルから作り、無ければ理由を添えてスキップ);
- `fetched-file` のマニフェスト規則、ファイルの取得 (チェックサム・冪等・原子的な書き込み)、`xlsx` リーダー (合成したブック)、`jp` での事前確認メッセージと `us` で事前確認が無いこと;
- `icd-10.yaml` のすべてのコードに、表の日本語名称とパッケージの英語 title があり、`icd-10-cm` が WHO の文言を読まないこと。

`tests/unit/codes/test_fetched_content_4929.py`:

- 医科診療行為マスターがツリーにもパッケージにも無いこと (削除したスナップショットが無く、パッケージのデータにマスターの名称が現れない。名称は取得したファイルから作り、無ければ理由を添えてスキップ。clinosim 自身が書いたために一致するファイルはテスト内に列挙する);
- ローリングファイルの規則: マニフェスト、保存したページでのリンクの検出、構造の検証 (誤った形ごとの合成アーカイブ)、fetch、`--update`、import、最新の版を読むこと、版が無いときの案内 (両言語);
- 米国の実行と米国の登録簿がマスターを要らないこと。

`tests/unit/codes/test_owner_text_4935.py` (Issue #4935) は、公開されるそれ以外のものから提供元の名称を出さないことを保つ:

- 何を提供元の名称とみなすか: 厚生労働省の ICD-10 表、WHO の ICD-10 パッケージ、診療行為マスターの名称のうち、十分に長いもの (`clinosim/simulator/reference_data/owner_text_policy.yaml`。日本語 8 文字、英語 16 文字。これより短い名称は普通の語とする)。ただし、一般用語として列挙したものと、再配布を認められた同梱ファイル (CDC の ICD-10-CM 説明、clinosim の概念についての SNOMED CT Global Patient Set の優先語、厚生労働省の薬価基準リスト) にも現れる文言は除く。同梱の長い文言の内側での一致は、その文言とみなす。集合は実行時に取得したファイルから作るので、リポジトリには置かない。導入済みのファイルがもう持たない MEDIS の製品名は、SHA-256 のダイジェスト (`medis_removed_hashes.txt`) で確認する;
- 走査: `tests/`、`docs/`、すべての Markdown ファイルは 1 件も含まない。パッケージのデータとコードのファイルは 40 件未満 (clinosim 自身のラベルが一般的な病名・処置名で提供元の名称と重なる。表の複製なら数百件になる)。`CLINOSIM_DIST_DIR` が指す、ビルドした wheel とソースアーカイブも同じ規則で走査する (CI の static-checks ジョブ)。`CHANGELOG.md` はリリース時に編集するので除く;
- 名称を確かめるテストは、提供元の導入済みファイルから読み (`tests/owner_names.py`、`needs_fetched` を付ける)、名称を書かない;
- 参照ナラティブ (`tests/fixtures/patient_profiles`) は提供元の名称の代わりに `{system:code}` を保存する (`clinosim/simulator/golden_tokens.py`)。`clinosim regenerate-goldens` がトークンを書き、`tests/regression` は生成結果に同じ処理をしてから比較するので、コードの変化や名称の位置の変化は検出される。この処理には 3 つの提供元のファイルが要る。

## 9. 既知の逸脱

JAMI のパッケージ (JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology) と JLAC10 は日本向けで取得必須で、ライセンスの確認は不要。取得したパッケージから読むコードシステムは `clinosim/codes/fetched_systems.yaml` に列挙し、ローダーが取得した CodeSystem ファイルからそれらを組み立てる。削除したファイルや抜粋がツリーとパッケージに残らないことは `tests/unit/codes/test_fetched_content_4927.py` が保つ。これらの display の英訳は clinosim は持たない。該当コードシステムで英語を求めても文言は返らず、出力側が自前の代替を選ぶ。JLAC10 の名称はパッケージが載せる分析物にしかない。WHO の ICD-10 title と厚生労働省の ICD-10 日本語名称もこの仕組みを使う (第 4a 節)。医科診療行為マスターの名称もローリングファイルとしてこの仕組みを使う (第 4a 節)。YJ の製品名は厚生労働省の薬価基準収載品目リストの品名で、無改変で同梱している ([upstream files 仕様](upstream-files-spec.ja.md))。MEDIS のマスターの文言は同梱も使用もしない (Issue #4928)。

日本のデータを生成するテストで必要なソースが無い場合、開発機ではスキップし、`$CI` が設定されていれば失敗する (`tests/conftest.py`)。
