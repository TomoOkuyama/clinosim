# 上流ファイル — 仕様

状態: **規範**。外部の提供元が公開するファイル (用語リリース、コード一覧、FHIR パッケージ) を同梱・取得・読み取り・更新する変更は、すべてこの文書に従う。従えない変更は、同じ PR で理由を添えてこの文書を改訂する。

英語版: [`upstream-files-spec.md`](upstream-files-spec.md)

版・パッケージの固定・チェックサム・ライセンスの事実は、マニフェスト `clinosim/codes/sources.yaml` に置き、[`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md) が管理する。提供元が自由な再配布を認めていない内容は [`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md) が扱う。この文書は、提供元のファイルそのものを使う共通の方法を定める。形式は [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) と同じ (規則・正準関数・ガードテスト)。

## 1. 規則

1. **無変更で同梱するか、取得する。** ソースの条件が再配布を認めるなら、clinosim は提供元のファイルを公開されたまま (同じ名前・同じバイト列) 同梱し、実行時に読む。認めないなら `fetch-required` とし、利用者が用語キャッシュへ取得する。第 3 の方法はない。
2. **clinosim が書き直した抜粋を置かない。** 同梱した上流ファイルの代わりに、JSON や YAML の部分集合、再エンコードしたコピー、再圧縮したアーカイブ、「整えた」表を置かない。同梱ファイルから clinosim が自分で作った派生表も同じ扱いで禁止する。ファイルは必要な場所で読み、必要な行をメモリに保持する (第 3 節)。
3. **clinosim 自身のデータは clinosim のデータ。** clinosim が作ったマッピング (UCUM の別名、内部キーからコードへの対応、各言語の言い回し) は `codes/data/` とロケールファイルにある clinosim のデータで、上流ファイルではなく、上流のハッシュも持たない。
4. **1 プロセスにつき 1 回だけ読む。** 上流ファイルは必ず `clinosim/codes/upstream.py` (第 3 節) を通して読む。ほかの場所でファイルを開く・解析する・独自にキャッシュすることはしない。
5. **使う前に検証する。** プロセス内の最初の読み取りで、ファイルの SHA-256 をマニフェストと照合し、不一致なら読まない。
6. **条件が認める範囲だけ使う。** ソースの `license` ブロックに提供元が認める内容を記録し、コードはその部分だけを読む (SNOMED CT Global Patient Set なら、識別子・有効フラグ・名称・米国の優先語まで。階層・関係・定義は使わない)。

## 2. マニフェストの項目

ソースは `clinosim/codes/sources.yaml` の `upstream_files` に上流ファイルを列挙する。

| 項目 | 意味 |
|---|---|
| `file` | 公開されたままのファイル名。変更しない |
| `sha256` | 公開されたバイト列の SHA-256 (小文字 16 進 64 桁) |
| `url` | 提供元が公開している場所 |
| `retrieved` | そこから取得した日 |
| `format` | `tsv`・`csv`・`psv` (単純な表。タブ・カンマ・`\|` 区切り)、`json` (JSON リソース 1 件。たとえば提供元が単独のファイルとして公開する FHIR の CodeSystem。`members` は空)、`document` (データと並べて置く文書。たとえば提供元のライセンス文。ハッシュを固定し、解析しない)、`zip-member` (アーカイブ)、`fhir-package` (`.tgz` の FHIR パッケージ)、`xlsx` (Excel ブック。標準ライブラリのみで読む)。`fixed-width` のテキストはメンバーとしてのみ読む |
| `key` | `tsv` / `csv` / `psv` のとき、行を識別する列の見出し (値の前後の空白はキーに含めない) |
| `columns` | 提供元が見出し行なしで公開した `tsv` / `csv` / `psv` (ファイルまたはメンバー) の列名を順に並べたもの |
| `text_column` | 呼び出し側がキーごとに 1 つの名称を読むとき、その名称が入っている列 (`icd10-mhlw-ja` の `xlsx`: 日本語名)。省略可 |
| `sheet`、`header_row` | `xlsx` のとき、読むワークシートの名前と、列名の行 (1 から数える。既定 1)。`key` はキー列の名前で、1 行は `{列名: セルの文字列}`。セルはブックが保存している文字列 (数値は保存されている文字列)。日本語のブックがセルに付けるふりがなは文字列に含めない。同じキーがもう一度現れたら、区切り文字ファイルと同じく先の行を置き換える |
| `encoding` | `tsv` / `csv` / `psv` (ファイル): 提供元が文字をどう符号化したか。`utf-8-sig` (既定) または `cp932` (Shift-JIS。日本の提供元がよく使う)。ディスク上のバイトは変換せず、読み込み時に復号する |
| `positions`、`width` | 提供元がヘッダー行なしで多数の列を持つ形で公開した `csv` / `tsv` / `psv` のメンバー用。`positions` は、読む列の名前を 0 始まりの位置に対応づけ (`key` はそのうちの 1 つ)、`width` はどの行も持つべきフィールド数。ほかの幅の行はエラー (レイアウトが変わったことに気づける)。空行は読み飛ばす。ほかの列は読まない |
| `encoding` (メンバー) | ファイルと同じ。Shift-JIS のアーカイブのメンバーは `cp932` と書く |
| `members` | `zip-member` / `fhir-package` のとき、読むメンバー。各 `name`、`format` (`tsv`・`csv`・`psv`・`fixed-width`・`json`)、表なら `key` (と `columns`。`fixed-width` は `fields`) |
| `fields` | `fixed-width` のメンバー (見出し行も区切りもない) のとき、列ごとに `name`・`start`・`end`。各行の文字位置で、1 から数え、両端を含み、提供元のレイアウト文書の書き方に合わせる。`end` を省くと行末まで。提供元が列をそろえるために足した空白は、値にもキーにも含めない |

ファイルを同梱するソースは `handling: bundled-upstream`・`distribution: bundled` で、ファイルは `clinosim/codes/upstream/` に置く。FHIR 検証器が用語キャッシュにパッケージを必要とするソース (`us-core`) は `handling: fetched-package` と `packages` の固定を保ち、同じバイト列を `upstream_files` にも載せる。両者の SHA-256 は同じで、テストが確かめる。取得必須ソースも同じ項目を持ち、ファイルは `<用語キャッシュ>/<ソース ID>#<版>/` から読む。`handling: fetched-file` の取得必須ソース (第 11 節の厚生労働省の表) では、これが `clinosim terminology fetch` のダウンロード対象の一覧でもある。各ファイルを `url` から取得し、固定した SHA-256 と一致したときだけ残す ([`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md) 第 4a 節)。ソースの `license`・`attribution`・`edition` は [`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md) の置き場所のままで、通知 (`NOTICE`、`THIRD_PARTY_TERMINOLOGIES.md`、`clinosim/codes/third_party_notices.yaml`) に提供元の著作権表示とライセンスを載せる。

`clinosim/codes/upstream/` は `.gitattributes` で `-text -diff` とし、git がバイト列を書き換えないようにする。sdist と wheel にもそのまま含まれる。

## 3. 正準関数

すべて `clinosim/codes/upstream.py` にある。

| 関数 | 役割 |
|---|---|
| `table(source_id, member=None, *, file=None, keys=None, cache=None)` | 解析済みのファイルまたはメンバー。1 プロセスで 1 回だけ読む。表は `{キー: {列: 文字列}}`、`json` は解析したオブジェクト。`keys` を渡すとその行だけを保持する (数十万行のうち数百行しか要らない呼び出し側向け)。 |
| `row(source_id, key, member=None, ...)` | 1 行、無ければ `None`。 |
| `value(source_id, key, column, member=None, ...)` | 1 行のうち 1 列、無ければ `None`。 |
| `file_path(source_id, file=None, *, cache=None)` | ファイルの場所。同梱ソースはパッケージ内、取得必須ソースは用語キャッシュ (無ければ `FetchedContentMissingError`。ほかの取得ソースと同じ案内)。 |
| `manifest_entry(source_id, file=None)` | そのファイルのマニフェスト項目。 |
| `read_file(source_id, path, edition=None, *, member=None)` | `path` のファイルを、キャッシュもハッシュ確認も通さずに、マニフェストの記述どおりに解析する。`fetch` と `import` がローリングファイル (第 13 節) を保存する前に検査するための関数。 |
| `release(source_id, member=None, *, file=None)` | 呼び出し側が必要な分だけに絞り終えたファイルまたはメンバーの解析結果を捨てる (HL7 の CodeSystem は、コードと表示文を読んだあとで解放する)。 |
| `clear_cache()` | 解析済みの表・検証済みのハッシュ・回数を忘れる。ファイルやマニフェストを差し替えるテストは前後で呼ぶ。pytest-xdist のワーカーごとに別のキャッシュを持つ。 |
| `parse_count(source_id=None, member=None)` | そのプロセスがファイルを解析した回数。テストが 1 回であることを確かめる。 |

アーカイブは `zipfile` / `tarfile` でそのまま読み、ディスクには何も書かない。呼び出し側は自分の領域のそばに補助関数 (例: `clinosim/codes/snomed_gps.py`) を足し、2 つ目のリーダーは作らない。

## 4. ソースの追加

1. 提供元の条件を読み、マニフェストに記録する (`license`、読んだ日付つき)。変更なしの再配布を認めるなら同梱し、そうでなければ `fetch-required` にする ([`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md))。
2. ファイルを `clinosim/codes/upstream/` にバイト単位でコピーする (同梱の場合)。開く・展開する・再圧縮する・整形することはしない。
3. `upstream_files` (ファイル名、SHA-256、URL、取得日、形式、キー列またはメンバー) を持つソースを追加する。
4. 1 つの補助関数から `upstream.table` で読む。同じ内容から clinosim が作った表は削除する。
5. 提供元の著作権表示、ライセンス名と URL、リリース、「無変更で含む」旨を通知に書く。
6. ガードテスト (第 6 節) を実行する。

## 5. ソースの更新 (新しいリリース)

メンテナが新しいリリースを知る方法: 週次のワークフロー `.github/workflows/terminology-update-watch.yml` が `clinosim terminology update --check --json` を実行し、ソースと新しい版ごとに Issue を 1 件立てる (ラベル `terminology-update`、タイトル `chore(terminology): <source id> <edition> is available`)。提供元が機械可読の一覧を出していないソース (`update_check.kind: none`) はマニフェストに `update_check.expected_months` を書き、ワークフローはその月ごとにソース 1 件につき「手作業で確認」のリマインダーを 1 件立てる (SNOMED CT GPS は 1 月と 7 月、内閣府の祝日は 2 月、CDC CVX は公開スケジュールが無いため四半期ごと、LOINC はダウンロードに LOINC アカウントが必要なため 6 月と 12 月)。確認に失敗した結果 (`unknown`) はジョブサマリーに書くだけである。ワークフローは自分が作っていない Issue を閉じも編集もしない。メンテナが判断 (移行するか据え置くか) を書いて Issue を閉じる。ワークフローの判断は `clinosim/codes/update_watch.py` にある (`tests/unit/codes/test_update_watch_4961.py`)。

1. `clinosim/codes/upstream/` のファイルを新しいリリースにバイト単位で置き換える (提供元がファイル名を変えたら名前も変え、古いファイルは削除する)。
2. マニフェストの `file`・`sha256`・`retrieved` とソースの `edition` を更新する。通知と `THIRD_PARTY_TERMINOLOGIES.md` / `.ja.md` のリリースも更新する。
3. 表示文の比較をやり直す。clinosim が使うコードのうち前のリリースから文言が変わったものを一覧にし、1 件ずつ判断する (表示の変化は出力の変化なので、それが現れるゴールデンを再生成し、PR に書く)。
4. ガードテストを実行する。ハッシュがマニフェストと違うファイルや、マニフェストに無い上流ファイルは失敗する。

更新のリリースバージョン上の扱い (方針は [バージョニングとリリース](../getting-started/versioning.ja.md)): 表示文や通知だけが変わる更新 (FHIR 出力のみ) は PATCH、CIF の値が変わる更新 (たとえば提供元が廃止したコードを clinosim が付け替える必要があり、生成されるレコードが変わる場合) は MINOR である。PR の Changelog に旧版と新版を書き、リリースノートに版が変わったソースを列挙する。

SNOMED CT Global Patient Set の比較は、`clinosim/codes/data/snomed-ct.yaml` の各概念について、新旧リリースの米国優先語と有効フラグを比べる。無効になった概念や消えた概念は、先にマッピング表で置き換える。

## 6. ガードテスト

`tests/unit/codes/test_upstream_files_4952.py`:

- 同梱の上流ファイルはすべてマニフェストの SHA-256 と一致し、`clinosim/codes/upstream/` に未登録のファイルはない。
- Global Patient Set の zip は公開された SHA-256 を持つ。
- 最初の読み取りは改変されたファイルを拒否する。表は 1 回だけ解析され共有される (カウンタ)。
- キャッシュに無い取得必須ファイルは案内のエラーになる。
- マニフェストは、キー列・メンバー・正しいハッシュのいずれかが欠けた項目を拒否する。
- `clinosim/` のどこにも SNOMED CT の階層・関係を使っていない。

`tests/unit/codes/test_snomed_not_bundled_4926.py` は、clinosim が書いた SNOMED CT の記述がツリー (YAML・JSON・Python・Markdown) に残らないことを保証し、SNOMED CT のテキストファイルとしてはマニフェストが固定する無変更の zip 1 つだけを許す。

- `tests/unit/codes/test_cvx_us_core_unmodified_4951.py` は、CDC の CVX の文章と US Core の文章を clinosim 自身のファイルに入れさせない (第 8 節)。
- `tests/unit/codes/test_hl7_terminology_unmodified_4951.py` は、HL7 の display の文章を clinosim 自身のファイルに入れさせず、同梱するファイルを HL7 が所有する CodeSystem に限る (第 9 節)。
- `tests/unit/codes/test_icd10cm_unmodified_4951.py` は、CDC の ICD-10-CM の文章を clinosim 自身のファイルに入れさせず、登録した全コードを同梱ファイルと照合する (第 10 節)。
- `tests/unit/codes/test_loinc_unmodified_4951.py` は、LOINC のリリースファイル 3 つとライセンス文の SHA-256 を固定し、登録した全 LOINC コードをファイルと照合し、LOINC の名称を clinosim 自身のレジストリに入れさせず、`clinosim/codes/upstream/` に置く LOINC のファイルをそれらだけに限る (12 章)。
- `tests/unit/codes/test_cao_holidays_unmodified_4951.py` は、内閣府の祝日ファイルが公開されたまま (Shift-JIS) 読まれること、日本のクリニックカレンダーが祝日の日付を持たずファイルに従うこと、ファイルの解析が 1 回であることを確認する (第 11 節)。

## 7. SNOMED CT Global Patient Set

ソース `snomed-gps`: `SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip` (CC BY-ND 4.0)。`clinosim/codes/snomed_gps.py` が読む。SNOMED CT コードの米国向け表示文は、次の順で決まる。利用者が `clinosim terminology fetch snomed-ct` で導入した自分の内容 (ソース `snomed-ct`、任意)、有効な概念の GPS 米国優先語、どちらも無ければ無し (コーディングはコードだけを持つ)。GPS に載っていない概念 (たとえば US Edition の拡張概念) や GPS が無効とする概念には GPS からの表示文を付けず、廃止された概念の語が現行のように表示されることはない。メモリに保持するのは `clinosim/codes/data/snomed-ct.yaml` にある概念だけである。

## 8. CDC CVX と US Core パッケージ

**CVX** (ソース `cvx`。CDC のページ "Use of Agency Materials" の条件つきで CDC の公有資料。条件は、出典の明示、推奨ではない旨の免責、実質的な内容を変えないこと、CDC から無料で入手できる旨の記載で、4 つとも `NOTICE` にある)。ファイルは CDC が公開した `cvx.txt` そのままである (1 行 7 項目を `|` で区切り、見出し行なし。そのためマニフェストが列名を持つ。バイトオーダーマーク、CRLF、空白で埋めたコードはそのまま)。`clinosim/codes/cvx.py` が読み、CVX コードの英語名はその Short Description とする。`clinosim/codes/data/cvx.yaml` は clinosim が使うコードと clinosim 自身の日本語表記だけを持ち、英語の文章は持たない。英語名はコード体系を組み立てるときにローダーが加える。CDC のファイルに無いコードはテストが失敗させる。

**US Core** (ソース `us-core`。パッケージの `package.json` と IG ページにより CC0)。パッケージは FHIR パッケージレジストリが配布する `hl7.fhir.us.core-9.0.0.tgz` そのままである。`clinosim/codes/us_core_package.py` が、(a) パッケージ自身の `.index.json` から StructureDefinition の正規 URL を、(b) CodeSystem `us-core-category` と `us-core-documentreference-category` の概念の表示を読む。`fhir-profiles-us-core.yaml` は各プロファイルを ID (例 `us-core-patient`) で指し、`codes.data_table("fhir-profiles-us-core")` はアドレスを埋めた表を返すので、呼び出し側は変わらない。2 つのカテゴリ登録簿は空の項目でコードだけを並べる。clinosim 自身の対応づけ (リソース型からプロファイル ID、LOINC コードからバイタルサインの種類) は clinosim のデータのままである。ビルダーがコードに書く FHIR 拡張のアドレス (例 `us-core-race`) は文字列のまま残し、`clinosim/` のどこかに書かれた US Core のアドレスがすべてパッケージに定義されていることをテストが確かめる。

どちらのファイルの更新も第 5 節に従う。CVX の比較では、前回のリリース以降に Short Description が変わった `cvx.yaml` のコード、およびファイルが `Inactive` とするコードを列挙する。

## 9. HL7 Terminology (THO)

ソース `hl7-terminology` (HL7 International。HL7 が作成した内容は CC0。THO のライセンスページは第三者の知的財産を対象外としている)。パッケージ `hl7.terminology.r4` は同梱**しない**。NUCC の医療提供者分類、ADA のコード、DICOM や ISO の抜粋など、ライセンスの及ばない他の所有者のリソースも含むためである。代わりに、clinosim が使う CodeSystem を 1 つずつ、THO の Web サイトが配布するとおりのファイル (`https://terminology.hl7.org/<version>/CodeSystem-<id>.json`、`format: json`) として同梱する。これらは Web サイトのファイルであり、パッケージのメンバーではない (両者は書式が異なる)。マニフェストにその旨と、各ファイルのアドレスと SHA-256 を記す。

CodeSystem を追加するのは、その `copyright` 要素を読み、HL7 と THO を CC0 で示していると確かめてからに限る (同梱する全ファイルをテストが調べる)。`clinosim/codes/tho.py` がファイルを読む。`tho.display(codesystem_id, code)` はコードの英語 display を返し (HL7 が載せないコードは `KeyError`。綴り違いのコードに作り物の display が付かない)、`tho.displays(codesystem_id)` は全コードを返す。レジストリ `clinosim/codes/data/hl7-*.yaml` は clinosim が使うコードと clinosim 独自の日本語表記だけを持ち、`en` の文章は持たない。ローダーがコードシステムを組み立てるときに HL7 の display を加えるので、呼び出し側は変わらない。HL7 のシステムの Coding を書く builder は `tho.display` で display を読み、自分では書かない。HL7 の文章が以前の clinosim の写しと異なる場合 (たとえば `v3-ActReason` の `PATOBJ` は小文字の "patient objection")、HL7 の文章を使う。clinosim 独自の日本語表記と、clinosim 独自のキーからコードへの対応表は、clinosim のデータのままである。

対象外: FHIR 本体の仕様だけが定義する CodeSystem (`http://hl7.org/fhir/...`、および `medication-admin-category` のように `terminology.hl7.org` 配下でも THO パッケージに含まれないもの) は読まない。更新は第 5 節に従い、各ファイルに上記の copyright の確認を行う。

## 10. CDC ICD-10-CM

ソース `icd10cm` (CDC / NCHS、米国政府の刊行物。CDC のページ "Use of Agency Materials" の条件の下で同梱する。条件は、機関の表示、推奨を意味しないという免責、実質的内容を変更しないこと、その資料が CDC から無料で入手できるという明記の 4 つで、すべて `NOTICE` にある)。ファイルは、CDC が FTP サイトで公開するリリース zip `icd10cm-code-descriptions-2027.zip` そのままで、展開せずに読む。読むメンバーは `icd10cm-code-descriptions-2027/icd10cm-order-2027.txt` で、`fixed-width` のテキストである (順序番号 1-5、コード 7-13、請求に有効かのフラグ 15、短い名称 17-76、長い名称 78 から行末まで。zip 内のレイアウト文書 `icd10OrderFiles.pdf` による)。codes メンバーでなく order メンバーを読むのは、clinosim が登録して出力するヘッダーコード (`E11`、`A41`。請求に有効でない分類) を載せているのが order メンバーだけだからである。CDC はコードをドットなし (`E119`) で書く。`clinosim/codes/icd10cm.py` が clinosim の書く形 (`E11.9`) を変換し、長い名称を英語名として返す。`icd10cm.is_valid_code` はフラグを返す。`clinosim/codes/data/icd-10-cm.yaml` は clinosim が使うコードと、ICD-10-CM にしかないコードの clinosim 自身の日本語表記を持ち、CDC の文章は持たない。ローダーがコード体系を組み立てるときに英語名を足し、メモリに持つのは登録したコードの行だけである。登録したコードがファイルに載っていなければテストが落ちる。レジストリは英語の文章を持たない。

権利: zip は米国政府の刊行物として CDC の条件の下で同梱する。ICD-10-CM は WHO の ICD-10 の米国の臨床修正であり、ICD-10-CM の本文に対する WHO の権利について公式の記述は見つからなかった (2026-12-16 に確認: CDC のページ、ICD-10-CM の序文、CMS のページ、CDC の FTP ディレクトリ。NCHS のページは "Access Denied" を返した)。これは未解決事項で、`NOTICE`、`THIRD_PARTY_TERMINOLOGIES.md`、マニフェストに記録する。更新は第 5 節に従い、比較では、登録したコードのうち長い名称が変わったもの、新しいファイルが載せなくなったものを挙げる。更新確認は CDC の FTP ディレクトリの年フォルダを読む。

## 11. 内閣府の国民の祝日と、日本の政府ファイルの無変更同梱ルール

ソース `cao-national-holidays` (内閣府)。ファイルは、内閣府が `https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv` で公開する `syukujitsu.csv` そのまま (見出し行、続けて日付と祝日名。Shift-JIS のためマニフェストは `encoding: cp932` と書く。行末は CRLF。1955 年から 2027 年)。内閣府のサイトの規約 (`https://www.cao.go.jp/notice/rule.html`) は、権利表記がない限りコンテンツに公共データ利用規約（第1.0版）(PDL1.0) を適用するとしており、祝日のページには権利表記がなく、別の利用ルールを適用するコンテンツの一覧にも載っていない。PDL1.0 は出典の記載を求め、編集・加工した場合はその旨と主体の記載を求める。ファイルは無変更で同梱するため、`NOTICE` には出典の行だけを書く。`clinosim/locale/clinic_calendar.py` はファイルを `clinosim/codes/upstream.py` 経由で読む (プロセスごとに 1 回の解析、`_published_holidays`)。`clinosim/locale/jp/clinic_calendar.yaml` は `holidays_source` でソースを名指しし、clinosim 自身の規則 (休診の曜日、年末年始) だけを持つ。ファイルに載っていない年は、日曜と年末年始だけが休診になる。更新は第 5 節に従い、比較では、すでに使った年で日付が変わったものを挙げる。

日本の政府資料の扱い (公共データ利用規約 1.0 と、それと互換の政府標準利用規約 2.0):

1. 機械可読のファイル (CSV、TXT、XLSX) として公開され、clinosim がその行を写すことになるものは、公開するページが PDL1.0 を適用し、その内容について第三者を挙げていない場合に、無変更で同梱して読む。同梱したファイルには出典の行だけが要る。
2. 報告書や PDF から clinosim が転記または計算した値 (率、割合、qx の表、用量) は clinosim のデータのままにする。PDL1.0 では出典の行と、clinosim が編集したことの記載が要る。その記載は `NOTICE` (「厚生労働省・e-Stat の統計」で始まる項) と `THIRD_PARTY_TERMINOLOGIES.md` / `.ja.md` にあり、ファイルの冒頭は調査名を挙げる。
3. 厚生労働省の ICD-10 日本語名称 (ソース `icd10-mhlw-ja`、Excel ファイル `kihon2013.xlsx`) は同梱せず、clinosim は抜粋も持たない (Issue #4930)。この表は WHO の分類の日本語版で、読んだページは、省の利用規約が WHO の権利に及ぶかどうかを述べていない。ソースは `fetched-file` で、`jp` で取得必須である。`clinosim terminology fetch --country jp` が省のサイトからファイルをダウンロードし (提供元はダウンロードに許可を求めていないので、確認は要らない)、`clinosim/codes/upstream.py` が用語キャッシュからシート `基本分類表データ` (見出し行 1、キー列 `コード`、名称列 `コード名`) を読み、`clinosim/codes/data/icd-10.yaml` はコードのみを持つ。省のページは、この ICD-10 準拠の表が令和8年12月31日に廃止予定で、ICD-11 準拠の分類が令和9年1月1日に施行されると記す。後の版を選ぶまでファイルは同じ場所に残る。
4. ページは PDL1.0 を適用するが製造販売業者名を含むファイル、またはその一覧ページを読んでいないファイルは、ページを読むまで所有者のファイルとしては同梱しない。薬価基準収載品目リスト `tp20260612-01_05.xlsx` (ソース `yj-mhlw-price-list`) がこれに当たる。この版の一覧ページは見つからず、XLSX を読むには clinosim の依存に含まれない読み取り手段が要る。clinosim は抜粋スナップショット (`bundled-snapshot`) を持つ。XLSX を読む手段は `upstream.py` の `format: xlsx` として用意できたので、残る理由は一覧ページである。
5. 医科診療行為マスター (ソース `ssk-medical-procedures`、医療情報基盤・診療報酬審査支払機構の `s_ALL<YYYYMMDD>.zip`) は同梱せず、clinosim はその抜粋も持たない (Issue #4929)。提供元のサイトは「本ホームページ上の文書・画像等の無断使用・転載を禁止します。」と述べ、再配布を許すライセンスは見つからなかった。`fetched-file` で `jp` に必須であり、提供元が最新の版しか置かないのでローリングファイル (第 13 節) である。`clinosim/codes/data/k-codes.yaml` は診療報酬のコード、clinosim の英訳、`master_names` に各コードの名称を与えるマスターの行 (その診療行為コード) を持ち、名称は `clinosim/codes/ssk.py` がその行から読む。

## 12. LOINC (Regenstrief Institute)

ソース `loinc`。LOINC 2.83 リリースのうち 3 ファイルを、Regenstrief が公開したまま同梱し、リリースのライセンス文を並べて置く。`LoincTableCore.csv` (`Loinc_2.83.zip` のメンバー `LoincTableCore/LoincTableCore.csv`。ライセンスの Group 1 Artifact である「LOINC Table Core」)、`AnswerList.csv` (メンバー `AccessoryFiles/AnswerFile/AnswerList.csv`。Group 3 Artifact の「LOINC Answer File」)、`Part.csv` (メンバー `AccessoryFiles/PartFile/Part.csv`。Group 3 Artifact の「LOINC Part File」)、`LoincLicense_5.8.txt` (zip のルートのメンバー。形式は `document`、ハッシュを固定し、解析しない)。3 つの表はヘッダー行つきで全フィールドを引用符で囲んだ `csv` である (RFC 4180。`csv` 形式は引用符つきのフィールドを読む。`tsv` と `psv` は従来どおりそのまま読む)。

同梱するのはこれらのファイルだけで、リリース全体の zip は同梱しない。zip は 92.8 MB あり、wheel が PyPI の 1 ファイル 100 MB 上限を超え、リリースごとにリポジトリの履歴がその分増えるためである。ライセンスは Table Core、Answer File、Part File を別々の成果物と定義し、各フィールドの内容を変更してはならないこと (第 2 節)、各コピーにライセンスと版番号を含めること (第 9 節) を定めている。そのため各ファイルはリリースのメンバーとバイト単位で同一で、編集も、別ファイルへの展開も、文字コード変換もしない。マニフェストは各ファイルについて、リリース zip の名前とその SHA-256、メンバーのパス、ファイル自身の SHA-256、取得日を記録する。リリースは無料の LOINC アカウントでサインインしてから https://loinc.org/downloads/ でダウンロードするので、更新チェックは一覧を読めない。`update_check.kind: none` と `expected_months` (LOINC が年 2 回リリースする 6 月と 12 月) により、更新監視が「手作業で確認」のリマインダーを立てる。

読むもの: コードの英語名は、検査・観察コードでは Table Core の `LONG_COMMON_NAME`、回答コード (`LA...`) では Answer File の `DisplayText`、部品コード (`LP...`) では Part File の `PartName` である。`loinc_external_copyright()` は、登録コードについての Table Core の `EXTERNAL_COPYRIGHT_NOTICE` 列である (告知は `NOTICE` に載せる)。1 つの `AnswerStringId` は所属する回答リストごとに 1 行ずつ現れるが、どの行も同じ `DisplayText` を持つ。これはガードテストが確認する。出力する名称が昔から `PartDisplayName` である部品コード 1 件 (`PartName` が `RAD` のところを「Radiology」とする) は、`loinc.yaml` の `part_display_name_codes` に挙げる。`clinosim/codes/data/loinc.yaml` は clinosim が使うコードを持ち、LOINC の文言は英語も他の言語も持たない。`clinosim/codes/loinc.py` (`english_names`) がローダーに登録コードの名称を渡し、メモリに持つのはその行だけである (Table Core は 112,405 行)。更新は 5 章に従う: 新しいリリース zip から 3 ファイルとライセンス文をそのまま取り出し、古いものを削除し、マニフェストを更新して `tests/unit/codes/test_loinc_unmodified_4951.py` を実行する。新リリースにないコードや名称が変わったコードは判断事項で、PR に記録する。

ライセンス: 「LOINC Copyright Notice and License」(ファイル `LoincLicense_5.8.txt`) は、条件の下で、無償であらゆる目的の利用・複製・配布を認める。第 10 節の告知と、第三者の告知を持つコードの告知は `NOTICE` にある。Answer File と Part File には、ライセンスが「Required Attributions for Third-Party Content」に挙げる第三者の内容 (SNOMED CT、SNOMED CT 米国版、RadLex ほか) が含まれる。clinosim はそこから登録コードの表示名だけを読み、写しを作らない。

## 13. ローリングする提供元ファイル (Issue #4929)

提供元によっては、最新の版だけを固定のページに置き、更新のたびにファイルを新しい名前・新しいバイト列に差し替える (医科診療行為マスター `s_ALL<YYYYMMDD>.zip` は毎月差し替えられ、その前の全件ファイルは 404 になる)。マニフェストに固定した SHA-256 は 1 か月で壊れるので、そのようなソースには `rolling` を付け、信頼の根拠をハッシュには置かない。

- **適用する場合。** 提供元が古い版を取り下げ、かつ規約上 clinosim が固定用の写しを持てない場合に限る (取得必須のソースで `handling: fetched-file`)。アドレスが変わらないファイルや古い版が残るファイルは、従来どおりハッシュで固定する。
- **マニフェスト。** `rolling` は `page_url` (提供元のページ)、`link_pattern` (グループを 1 つ持つ正規表現。版 `YYYYMMDD`)、`known_edition`、`verifier` (`module:function`) を持つ。ソースの 1 つの `upstream_files` は `known_edition` を記述する。ファイル名とメンバー名にその日付が入り、他の版はその日付を置き換えた名前になる。`sha256` は参考情報 (clinosim が最後に確認した版) で、要件ではない。
- **ハッシュの代わりに検証すること。** `fetch` はページを読み、`link_pattern` に合うリンクを 1 つだけ取り (無い、またはアドレスの異なるリンクが複数あればエラー)、ダウンロードして検証関数 (医科診療行為マスターでは `clinosim.codes.ssk.check_master`) を実行する。検証内容は、zip アーカイブであること、メンバーがちょうど 1 つの `s_ALL<版>.csv` で日付がファイル名と一致すること、Shift-JIS として読めること、どの行もマニフェストのレイアウトの 150 フィールドを持つこと、clinosim が使う全コード (`k-codes.yaml` の `master_names`) が、そのコードの行と名称に解決できること。通らないファイルは保存しない。
- **保存場所と読む版。** `<キャッシュ>/<ソース id>#<YYYYMMDD>/<ファイル>` に無改変で置き、マーカー `.clinosim-file.json` (ページ・アドレス・SHA-256・日付) を添える。複数の版を置いてよく、読むのは最新の版。キャッシュに版があればページを読まずにそれを使うので、実行や CI は提供元のサイトに依存しない。`fetch --update` はページを読み、キャッシュに無い版をダウンロードする。ページを読めない、または条件に合うリンクが 1 つでないときは、ページと、手動の方法 `clinosim terminology import <ソース id> PATH` (利用者がダウンロードしたファイルを、同じ検査のあとで取り込む。ファイル名に版が入っている) を示す案内 (英語と日本語) を出して `fetch` が失敗する。
- **版の記録。** 出力の `THIRD_PARTY_NOTICES.txt` に、読んだ版 (日付・SHA-256・入手先) を書く。実行がどのマスターの名称を使ったかが分かる。
- **読み方。** `upstream.table` はキャッシュの最新の版を見つけ、固定したハッシュは確認しない (確認は取得または取り込みのときに済んでいる)。`upstream.read_file` は、その検査のために、マニフェストの記述どおりにファイルを解析する。
