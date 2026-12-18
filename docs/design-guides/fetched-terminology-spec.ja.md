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

`fetch-required` のソースは `handling` が `fetched-package` (URL とチェックサムを固定したパッケージ) または `user-imported` (利用者が導入する内容) で、`required_for` (または `optional`) と `licence_url` を持ち、登録ファイルもスナップショットも供給しない。これ以外の組み合わせはローダが拒否する。したがって、ソースを取得必須にするのは、マニフェスト 1 か所の編集と、読み手をリゾルバに切り替えること (第 4 節) だけで済む。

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

## 5. 確認 (acknowledgement)

`clinosim terminology fetch` は、`licence_acknowledgement_required` のソースで確認の記録が無いものを、何かをダウンロードする前に拒否する。例外は次のいずれか: `--accept-license SOURCE_ID` (複数指定可)、`$CLINOSIM_ACCEPT_LICENSE` (カンマ区切りの id。スクリプト用)、標準入力が端末のときのプロンプトでの yes。記録は用語キャッシュの `acknowledgements.json` に、ソースごとに時刻・方法 (`flag`、`env`、`interactive`)・版・ライセンスのページとして書く。ダウンロード済みでも記録が無いソースは、事前確認が未取得と報告する。`clinosim terminology status` で状態を確認できる。

## 6. CI

ジョブは `.github/actions/fetch-terminology` で取得する。このアクションは用語ディレクトリ (確認ファイルを含む) をマニフェストのハッシュをキーにキャッシュする。確認が必要な取得必須ソースは、アクションの `accept-license` に渡す。ある国で生成するジョブは、先にその国の必須ソースを取得する。キャッシュにすべてのパッケージがそろっていないときは、アクションはまずメンテナーの非公開の CI 用ミラー (`CI_TERMINOLOGY_DEPLOY_KEY` シークレットの読み取り専用デプロイキーで読む非公開リポジトリ。アクションには `CLINOSIM_CI_MIRROR_KEY` として渡す) から足りないパッケージを写す。ミラーには取得キャッシュを改変せずに写したものを置き、fetch は他のキャッシュと同じく固定した SHA256 と照合する。ミラーは配布の手段ではない。ソースを加えるのは、メンテナーがこの内部利用のために写しを持つことを規約が認めると確認した後に限る。キーがないとき (フォーク) はこの手順を飛ばし、fetch は本来の取得先から取得する。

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

## 9. 既知の逸脱

JAMI のパッケージ (JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology) と JLAC10 は日本向けで取得必須で、ライセンスの確認は不要。取得したパッケージから読むコードシステムは `clinosim/codes/fetched_systems.yaml` に列挙し、ローダーが取得した CodeSystem ファイルからそれらを組み立てる。削除したファイルや抜粋がツリーとパッケージに残らないことは `tests/unit/codes/test_fetched_content_4927.py` が保つ。これらの display の英訳は clinosim は持たない。該当コードシステムで英語を求めても文言は返らず、出力側が自前の代替を選ぶ。JLAC10 の名称はパッケージが載せる分析物にしかない。日本のそれ以外のソース (MEDIS のマスター、SSK 医科診療行為マスターの名称、WHO・厚生労働省の ICD-10 テキスト) は、スナップショットまたは登録ファイルとして同梱し、規約はマニフェストに記録している。この仕組みは使わない。

日本のデータを生成するテストで必要なソースが無い場合、開発機ではスキップし、`$CI` が設定されていれば失敗する (`tests/conftest.py`)。
