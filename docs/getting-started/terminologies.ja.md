# 用語体系の取得と更新

clinosim は、公開されているコード表 (ここでは**用語体系**と呼びます) から、コード (検査、診断、薬) とその名前を出力します ([用語集](../reference/glossary.ja.md)に LOINC、JLAC10、ICD-10、FHIR、JP-CLINS など、このページに出てくる名前の説明があります)。ほとんどは clinosim に同梱されています。いくつかは、公開元の条件のために clinosim が配布できないため、コマンド 1 つで一度だけダウンロードします。このページは、どれがどちらか、国ごとに何を実行するか、どう更新するかを説明します。

コード表の知識は要りません。US データだけ生成するなら、以下はすべて読み飛ばせます。ダウンロードは不要です。

## 想定用途と生成データ

clinosim は、医療ソフトウェアの評価・テスト、教育、研究のための合成患者記録を生成します。製品への組み込みを想定した設計ではありません。clinosim は MIT ライセンスで、生成したデータに clinosim 独自の条件は付けません。

生成データには、ほかの組織が権利を持つコードと名称が含まれます。各出力ディレクトリの `THIRD_PARTY_NOTICES.txt` に、それらと、提供元が求める表示を一覧しています。データを利用または再配布する方が、それらの条件に責任を負います。生成したデータセットの再配布には、自組織内での利用より多くの条件が付くことがあります。

一部の名称は clinosim に同梱されず、`clinosim terminology fetch` でお手元に導入します。日本向けでは ICD-10 の名称と医科診療行為マスターの名称がこれにあたり、`clinosim terminology fetch --country jp` を一度実行してください。このページの以降は、どの用語体系がどれにあたるかを説明します。

## 要点

| やりたいこと | 一度だけ実行 |
|---|---|
| US データ (`--country US`) | 不要 |
| JP データ (`--country JP`、`jp-100`、`jp-1000`) | `clinosim terminology fetch --country jp` |
| 生成した US ファイルを FHIR validator で検証 | `clinosim terminology fetch --country us --with-validation` |
| 生成した JP ファイルを FHIR validator で検証 | `clinosim terminology fetch --country jp --with-validation` |
| 何が入っているか、どの版かを見る | `clinosim terminology status` (`--country jp` で絞り込み) |

取得にはネットワーク接続と、ドキュメントのパッケージ数個分のディスク容量が要ります。Java などの追加ツールは要りません。すでに生成したデータは変わりません。

## clinosim に同梱されるものと、取得するもの

clinosim が使う用語体系の一覧は 1 つのファイル `clinosim/codes/sources.yaml` (manifest) です。manifest には、各用語体系について、clinosim が照合した版、公開元、公開元のページから読み取ったライセンス上の事実、clinosim の扱い方が書かれています。

| 扱い (`handling`) | 意味 | 利用者がすること |
|---|---|---|
| `bundled-upstream` | 提供元が公開したファイルを無改変で (`clinosim/codes/upstream/` に) 同梱し、名前はそこから読む | 不要。`pip install clinosim` に含まれる |
| `bundled-registry`、`bundled-snapshot` | 必要な抜粋 (clinosim が出力しうるコードと名前) だけを同梱。一覧全体ではない | 不要。`pip install clinosim` に含まれる |
| `fetched-package` | ダウンロードできるパッケージで、リポジトリにも PyPI パッケージにも**入れない** | 取得する (下記) |
| `fetched-file` | 提供元が公開する単独のファイル (たとえば Excel ブック) で、リポジトリにも PyPI パッケージにも**入れない**。fetch が提供元のサイトからダウンロードし、SHA256 を確認する | 取得する (下記) |
| `user-imported` | 利用者が自分のライセンスで持つ内容。該当するのは SNOMED CT だけで、任意。US の名前は同梱の SNOMED CT Global Patient Set から取る | SNOMED CT のライセンスを持つ場合だけ: `clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct` (ダウンロードしたリリース) または `--tx-server URL` (利用許諾を持つターミノロジーサーバー) |
| `reference-only` | 識別子や URL だけを使う | 不要 |

日本では、`clinosim terminology fetch --country jp` が下のパッケージ、2 つの ICD-10 名称リスト、医科診療行為マスターを取得します。パッケージは日本医療情報学会 (JAMI) が公開しています。

| パッケージ | clinosim が読むもの | 取得するオプション |
|---|---|---|
| JP-CLINS (`clinical-information-sharing`) | 日本の検査結果レコードの構造 | `--country jp` |
| jpfhir-terminology | 17 桁 JLAC10 検査コードの一覧 | `--country jp` |
| JP Core、JP-eCheckup | FHIR validator だけが使う | `--country jp --with-validation` |

2 つの ICD-10 名称リストも同梱しません。世界保健機関の分類 (日本語のものは厚生労働省による日本語版) だからです。

| ファイル | clinosim が読むもの | 取得するオプション |
|---|---|---|
| 厚生労働省の ICD-10 基本分類表 (`kihon2013.xlsx`、mhlw.go.jp からダウンロード) | 日本語出力での ICD-10 診断コードの日本語名称。JP では必須 | `--country jp` |
| WHO ICD-10 の英語 title (パッケージ `fhir.tx.support.r4`、約 6 MB) | 日本語出力での ICD-10 コードの英語 title。任意で、無いと、そのコードの英語を求めてもコードだけが返り、WHO の文言は出ない | `--country jp` (または `clinosim terminology fetch icd10-who`) |

厚生労働省のページは、この ICD-10 準拠の表が令和8年12月31日に廃止予定で、ICD-11 準拠の分類が令和9年1月1日に施行されると記しています。ファイルは同じ場所に残り、clinosim は後の版を選ぶまでこれに従います。US のデータは ICD-10-CM を使い、その英語名は clinosim に同梱されているので、どちらのリストも要りません。

診療報酬のコード (K・D・G・J コード) の日本語名称は、医療情報基盤・診療報酬審査支払機構の医科診療行為マスターで、これも clinosim は同梱しません。`clinosim terminology fetch --country jp` は、提供元の[基本マスターのページ](https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html)のリンクから現在の全件ファイル (`s_ALL<YYYYMMDD>.zip`、約 0.6 MB) をダウンロードし、そのまま保存します。提供元はそのページに最新のファイルだけを置いて毎月差し替えるので、clinosim はハッシュで固定せず、ファイルが期待する構造であること、clinosim が使う診療報酬コードすべてに行があることを確認し、お手元にある最新の版を使います。版を導入済みの間、`fetch` は提供元のページを読みません。新しい版は `clinosim terminology fetch --country jp --update` でダウンロードします。日本向け出力の `THIRD_PARTY_NOTICES.txt` に、名称を読んだ版 (日付と SHA-256) を書きます。ページを読めないときは、`fetch` がそう伝え、手動の方法を示します。そのページからファイルをご自身でダウンロードし、`clinosim terminology import ssk-medical-procedures PATH` を実行してください。ファイルが無いまま日本向けに実行すると、同じ案内を出して何も生成せずに止まります。US の実行には要りません。

US では、US Core 実装ガイドと FHIR validator プログラム (Java のファイル) を `--country us --with-validation` で取得します。US の生成そのものにはどちらも要りません。

### JP のパッケージを同梱せず取得する理由

manifest は、これらのパッケージについて 2 つの記述を、2026-12-12 に読んだとおりに記録しています。パッケージのファイルには `license: CC0-1.0` とあり、ガイドのページとリソースの著作権表示は「（一社）日本医療情報学会. CC BY-ND 4.0」です。両者が異なるため、clinosim は厳しい方の読み方を適用します (manifest の `handled_as` は `CC-BY-ND-4.0`)。パッケージを再配布せず、そこから写した名前は一字一句そのまま保ち、`NOTICE` で公開元を明記します。これは clinosim の振る舞いについてのメンテナの判断で、法的助言でも、利用者に何が許されるかの説明でもありません。ご自身の利用については公開元の条件を確認してください。文言、ページ、日付は manifest と [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) にあります。

## ファイルの置き場所

`clinosim terminology fetch` は、各パッケージをダウンロードし、SHA256 チェックサム (ファイルの指紋。manifest に記録されています) とパッケージ内に書かれた版を確認してから、**キャッシュディレクトリ**へ移します。ダウンロードに失敗しても何も残りません。導入済みで検証済みのパッケージはスキップされ、`--force` で再ダウンロードします。

キャッシュディレクトリは次の順に決まります。

1. `--dir PATH` で渡したフォルダ (`fetch`、`status`、`validator`)
2. 環境変数 `CLINOSIM_TERMINOLOGY_DIR` のフォルダ
3. どちらも無ければ、ユーザーのキャッシュフォルダの中の `clinosim` フォルダにある `terminology` フォルダ。macOS は `~/Library/Caches`、Linux は `$XDG_CACHE_HOME` (無ければ `~/.cache`)、Windows は `%LOCALAPPDATA%`

実行がパッケージを必要とするとき、次の順に探して最初に見つかったものを使います。

1. パッケージ固有の環境変数が指すフォルダ (設定している場合)。JP のパッケージでは `CLINOSIM_JP_CLINS_PKG_DIR` (パッケージのファイルを置いたフォルダ。1 つのフォルダに両方の JP パッケージのファイルを置けます)。変数名は `clinosim terminology status` がパッケージごとに表示します
2. 上のキャッシュディレクトリの `<パッケージ id>#<版>/package/`
3. `~/.fhir/packages/<パッケージ id>#<版>/package/`。標準の FHIR ツール (`fhir` コマンド、HL7 validator) が使うフォルダです
4. どれにも無ければ、パッケージ名、版、実行するコマンドを示すエラー

`clinosim terminology status` は、パッケージごとに manifest が固定する版、見つかった場所、そこにある版を表示します。

## パッケージが無いとき

JP の実行は、何も生成する前に止まります。

```text
ERROR: JP-CLINS package not detected. `clinosim simulate --country JP`
requires either:
  - `clinosim terminology fetch --country jp` (downloads the JP-CLINS and
    jpfhir-terminology packages, checks their checksums, one time), OR
  - set $CLINOSIM_JP_CLINS_PKG_DIR to a directory holding the package files.
`clinosim terminology status --country jp` shows what is installed.
```

厚生労働省の表が無い JP の実行も同じように止まります。ソース `icd10-mhlw-ja`、コマンド `clinosim terminology fetch --country jp`、ファイルのダウンロード元のアドレス、提供元のライセンスのページを示し、何も生成せず、ほかの文言で代用もしません。コマンドを実行してから、もう一度始めてください。

1 つ目のコマンドを実行してから、もう一度始めてください。`--allow-legacy` は自動テストをパッケージ無しで走らせるためだけにあります。JP の検査コードが JP-CLINS の受け付けない旧 5 桁の形になるので、データ生成には使わないでください。

## 更新

版の更新を、利用者が 1 ファイルずつ行うことはありません。clinosim が照合する版は manifest に書かれ、manifest は clinosim のリリースに付いてきます。

- **新しい clinosim が、より新しい版を名指ししている。** clinosim を更新したあと、同じコマンド `clinosim terminology fetch --country jp` をもう一度実行します。固定された版がキャッシュに無いので、ダウンロードされます。古い版はフォルダ名に版が入っているため、削除するまでキャッシュに残ります。違いを先に見るには `clinosim terminology status --country jp` を実行します。
- **公開元が clinosim の名指しより新しい版を出した。** clinosim はデータの再現性を保つため、固定された版を使い続けます。固定を動かすのは manifest の変更です (clinosim へのプルリクエスト、またはクローンで作業する場合はご自身の編集)。パッケージの `version`、`url`、`sha256` を変えてから `fetch` を実行します。古い版を名指ししたままのファイルがあれば、`tests/unit/codes/` のユニットテストが失敗します。メンテナ向けの手順は[用語体系ソース仕様](../design-guides/terminology-sources-spec.ja.md)にあります。
- **ご自身のライセンスで入手した内容** (`user-imported` のソースである SNOMED CT) は `clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct` で導入します。リリースから clinosim が使う各概念の優先語を読み、それだけをキャッシュに書きます。`--tx-server URL` でも導入できます。`clinosim terminology import SOURCE_ID PATH` は、渡したファイルを `user-imported` ソースのキャッシュフォルダへコピーするだけで、ほかのソースは拒否します。この方法で入れたファイルを読む生成処理はありません。

同じ版と同じオプションなら同じデータになります。データセットを比べるときは、clinosim のバージョンと `clinosim terminology status --json` の出力を記録してください。

## 新しい版の確認

`clinosim terminology update --check` は、機械可読な版一覧を公開している各ソースについて、clinosim が使う版より新しい版が出ているかを確認します。何も変更せず、何もダウンロードしません。

```bash
clinosim terminology update --check            # すべてのソース
clinosim terminology update --check --country jp
clinosim terminology update --check --json     # 機械可読
```

各ソースの状態は次の 3 つのどれかです。

- `up-to-date`: 公開されている最新版が、clinosim の使っている版です。
- `newer available`: より新しい版が公開されています。エラーではなく、新しい版に移るかを判断するきっかけです。
- `unknown (理由)`: 提供元が機械可読な一覧を公開していないか、問い合わせに失敗しました (ネットワーク無し、ページの変更など)。インストールに問題があるという意味ではありません。

CI では `--fail-on-newer` を付けると、新しい版があるソースが 1 つでもあれば終了コードが 0 以外になります。

## 同梱している抜粋の更新 (メンテナ向け)

一部のソースは、検証済みの小さな抜粋または提供元のファイルとして同梱されています (LOINC、RxNorm、ICD-10-CM、厚労省の薬価基準収載品目リスト など。`clinosim terminology status` で確認できます)。リポジトリのクローンから、1 つのコマンドで提供元のサービスから作り直せます。

```bash
clinosim terminology refresh rxnorm --dry-run      # 提供元のサービスを読み、変わる内容を報告 (書き込まない)
clinosim terminology refresh rxnorm                # スナップショットを書き換える
clinosim terminology refresh yj-mhlw-price-list   # スクリプトの無いソースは手作業の手順を表示する
```

先に `clinosim/codes/sources.yaml` の版を変え、コマンドを実行し、差分を確認してから `pytest tests/unit/codes -k terminology` を実行します。機械可読な公開サービスが無いソース (CPT、日本のマスター Excel など) は、手作業の手順を表示して終了コード 2 で終わります。取得パッケージ (JP-CLINS、JP Core など) は同梱しないため拒否されます。詳細は[用語体系ソース仕様 §4d](../design-guides/terminology-sources-spec.ja.md#4d-同梱ソースの更新)にあります。

## オフライン・エアギャップ環境

ネットワークのあるマシンで `clinosim terminology fetch --country jp` を実行し、キャッシュディレクトリ全体 (「ファイルの置き場所」参照) をオフラインのマシンの同じ相対位置へコピーするか、コピーしたフォルダを `CLINOSIM_TERMINOLOGY_DIR` に設定します。あるいは、パッケージのファイルを置いたフォルダを `CLINOSIM_JP_CLINS_PKG_DIR` で指すか、`~/.fhir/packages/<パッケージ id>#<版>/package/` に置きます。`clinosim terminology status --country jp` で、見つかった場所とそこにある版を確認できます。探すパッケージ id と版は status の出力にあります (例: `clinical-information-sharing#1.13.0`)。

## FHIR validator で出力を検証する

`clinosim terminology fetch --country CC --with-validation` は、validator プログラムと、それが必要とするガイドもダウンロードします。`clinosim terminology validator --country CC --jar` は validator プログラムのパスを表示し、`--home DIR` は validator が探す場所へガイドを導入します (`-Duser.home=DIR` を付けて実行します)。リポジトリのスクリプト `scripts/validate_jp.sh` と `scripts/validate_us.sh` がこれを行います。validator には Java が必要です。

## リリース済みデータセットのビルドに使った版

データセットプリセット (`us-100`、`us-1000`、`jp-100`、`jp-1000`) は、導入したバージョンの manifest が名指しする版でビルドされます。執筆時点の版は[データシート](../reference/datasheet.ja.md#用語体系の版)に一覧があり、導入したバージョンについては `clinosim terminology status` が表示します。JP の検査コーディングの中身は [JP-CLINS](../jp-clins.ja.md) を参照してください。
