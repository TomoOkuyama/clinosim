# clinosim に同梱している第三者の用語体系

[English](THIRD_PARTY_TERMINOLOGIES.md)

clinosim は MIT ライセンスである ([`LICENSE`](LICENSE) 参照)。リポジトリには第三者の用語体系から取ったコードとコード体系の文言も含まれる。このファイルは、それぞれについて何を同梱しているか、どこから取ったか、所有者がどのライセンスページを公開しているかを列挙する。記載は事実のみであり、法的な結論は含まず、利用者がデータで何をしてよいか・いけないかも述べない。項目のライセンスの状態が未確認の場合は 5 章に記す ([ライセンスの状態が未確認の項目](#5-ライセンスの状態が未確認の項目))。

- **時点:** 2026-12-18。事実は各ファイル自身の `metadata` ブロックとヘッダーコメント、[`clinosim/codes/authoritative/README.ja.md`](clinosim/codes/authoritative/README.ja.md)、[`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml)、およびその日にファイルを数えた結果による。4 章のライセンスページは、行に別の日付がない限り 2026-11-28 に開いた。
- **「ライセンス未確認」** は、所有者のライセンスページを読めなかったか、読んだページにこの内容のライセンスが書かれていなかったことを意味する。ライセンスが存在しないという意味ではない。
- **配布されるもの:** sdist は `clinosim/**/*.yaml` と `clinosim/**/*.json` を含む ([`pyproject.toml`](pyproject.toml) の `[tool.hatch.build.targets.sdist]`) ほか `clinosim/codes/upstream/**` (無改変で同梱したファイル) も含むので、以下のファイルはすべて sdist に入る。wheel のターゲットは `clinosim` をパッケージし (`packages = ["clinosim"]`)、同じファイルを含む。今回の改訂では wheel をビルドして中身を確認していない。sdist は `NOTICE` とこのファイル (英語版・日本語版) も含む。`NOTICE` と `LICENSE` は、最初に確認したときにビルドした wheel の `clinosim-<version>.dist-info/licenses/` にあった。
- **入手経路の区分** ([`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) の `handling` と `distribution`。`clinosim terminology status` が表示する): (1) *無改変で同梱*: 所有者が公開したままのファイルを `clinosim/codes/upstream/` に置いたもの。CDC の ICD-10-CM の記述文、LOINC のファイル、SNOMED International の Global Patient Set、CDC の CVX ファイル、HL7 Terminology の CodeSystem、US Core のパッケージ、内閣府の祝日ファイル (チェックサムは 4 章)。(2) *日本向けでは取得必須 (同梱しない)*: JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology の FHIR パッケージ (JAMI) と、その中の JLAC10 名称、厚労省の ICD-10 基本分類表、医科診療行為マスター。`clinosim terminology fetch --country jp` で入れるまで、日本の生成 (`simulate`、`narrate` などコードを書くコマンド) は案内を出して止まる ([仕様](docs/design-guides/fetched-terminology-spec.ja.md))。(3) *利用者が取り込む任意のもの*: 利用者自身のライセンスによる SNOMED CT の内容 (`clinosim terminology fetch snomed-ct`。どの国でも必須ではない)。(4) *検証用にだけ取得するもの*: HL7 FHIR バリデーター `validator_cli.jar` (`clinosim terminology validator`)。そのライセンスは読んでいない。

## clinosim とその出力を使う方へ

生成データ (CIF、FHIR、ナラティブ文書、`clinosim dataset build` で作るデータセットプリセット。リリースにデータセットのファイルは添付しない) とパッケージには、以下に列挙する第三者のコードとコード体系の文言が含まれる。たとえば US の出力には LOINC、RxNorm、ICD-10-CM、CPT が、JP の出力には WHO ICD-10、JLAC10、YJ / MEDIS マスターの名称、診療行為コードが含まれる。SNOMED CT は US の出力だけにあり (日本の出力に SNOMED CT コーディングはない)、各コードの表示文は、clinosim が無改変で同梱している SNOMED International の Global Patient Set の米国優先語である。利用者が自身のライセンスで SNOMED CT の内容を導入した場合は、それが優先される (2 章、`snomed-ct.yaml` の行)。clinosim 自身が書いた SNOMED CT の文言は一切同梱しない。MIT ライセンスが対象とするのは clinosim 自身のコードとデータだけであり、用語体系の内容はそれぞれの所有者に帰属する (所有者ごとのページは [`NOTICE`](NOTICE) と 4 章を参照)。clinosim やその出力を利用・再配布し、またはそれを使って製品を作る場合、その利用に所有者が求めるライセンスを確認し取得するのは利用者の責任である (たとえば CPT の場合や、利用者自身が取り込む SNOMED CT の内容の場合)。この節は法的な結論を述べるものではない。

## 1. `clinosim/codes/authoritative/` のスナップショット

これらの JSON は照合用の参照データである。単体テストが `clinosim/codes/data/` の表示名をこれらと比較し、`yj_medis_hot_used.json` は `clinosim/codes/yj.py` が実行時にも読む。「件数」はファイル内の概念数 (`len(concept)`、または `codes` のキー数)。

| ファイル | ファイルに記録された出典 | 記録された版・バージョン | 取得 (日付、取得元) | 複製している内容 | 件数 |
|---|---|---|---|---|---|
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 記録なし | 2026-12-12 (RxNav データ 2026-12-07 に対して)、RxNav REST API | RxCUI、status、name、term type | 1,507 |
| `yj_medis_hot_used.json` | MEDIS-DC 医薬品HOTコードマスター (`MEDIS20261031.TXT`)。`scripts/refresh_authoritative_yj_used.py` が `yj.yaml` のコードをこれと照合する (以前の版のこのサブセットは、リポジトリがもう同梱していない完全版 YJ CodeSystem から抽出した。5 章参照) | 2026.10.31 | 2026-12-18 (初回 2026-12-02)、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | コードと、`yj.yaml` にあるそのコードの `ja` 名 (マスターの他の文字列は含まない) | 413 |
| `yj_medis_hot_20261031.json` | MEDIS-DC 医薬品HOTコードマスター (2026-10-31) と jpfhir-terminology 2.2606.0 の YJ CodeSystem (fragment) (ファイルの記録のとおり) | マスター 2026-10-31、パッケージ 2.2606.0 | 2026-11-10 (2026-12-02 に 1 コード、2026-12-18 にワクチンの 31 コードを追加。いずれも同じアーカイブを再取得したもの)、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | コード、販売名、その他の販売名 (4) | 410 |
| `yj_mhlw_snapshot.json` | 厚生労働省 薬価基準収載品目リスト及び後発医薬品に関する情報 (令和8年6月12日適用) | 2026-06-12 適用 | 2026-10-31 (2026-12-02 に同じリストを再取得して 1 コード追加)、`https://www.mhlw.go.jp/topics/2026/04/xls/tp20260612-01_05.xlsx` | YJ コードごとの成分名と品名 (5 件はリスト側のコード付き) | 233 |

## 2. 出典の文言を複製している `clinosim/codes/data/` のファイル

下表は、`clinosim/codes/data/` のうち、第三者の体系のコードとその体系の文言 (表示名、名称) を一緒に持つファイルを挙げる。「記録された版」はファイルの `metadata.version` のまま (スナップショットのあるファイルでは、スナップショットが記録する版と一致し、`tests/unit/codes/test_code_file_versions_4027.py` が確認する。`cpt.yaml` にはスナップショットがなく、`icd-10.yaml` は `WHO 2019` で、そのパッケージのスナップショット `fhir.tx.support.r4 0.37.0` はこれを版として示していない)。1 章のスナップショットの版と異なる場合は両方を示す。各ファイルの文言のうち、所有者の文言がいくつで clinosim が自分で書いたものがいくつかは手書きせず、2.1 に `clinosim/codes/display_provenance.yaml` から生成して示す。

| ファイル | 記録された体系と所有者 | 記録された版 | 複製している内容 |
| --- | --- | --- | --- |
| `icd-10-cm.yaml` | ICD-10-CM、CDC / NCHS | `FY2027` | CDC の文章は持たない。clinosim が使うコードと、CM のみのコードの clinosim 自身の日本語表記。ほかのコードの英語名は CDC の公開ファイル `icd10cm-code-descriptions-2027.zip` (無改変で同梱、`clinosim/codes/upstream/`) から読む |
| `icd-10.yaml` | WHO ICD-10 | `WHO 2019` | 文章は持たない。clinosim が使う ICD-10 のコードのみ。各コードの日本語名称は厚労省の基本分類表 (`kihon2013.xlsx`)、英語の title は WHO のパッケージ `fhir.tx.support.r4 0.37.0` から読む。どちらも利用者が取得し (`clinosim terminology fetch --country jp`)、同梱しない |
| `loinc.yaml` | LOINC、Regenstrief Institute | `2.83` | LOINC の文言なし: clinosim が使うコードと、PartDisplayName を表示する部品コードを指す印 (`part_display_name_codes`) だけ。各コードの英語名は、無改変で同梱した LOINC 2.83 のリリースファイル `LoincTableCore.csv` (LONG_COMMON_NAME)、`AnswerList.csv` (DisplayText)、`Part.csv` (PartName) (`clinosim/codes/upstream/`) から読む。`ja` を持たない。3 ファイルは 427 コードだけでなく、LOINC の Table Core (112,405 行)、Answer File (34,249 行)、Part File (74,937 行) の全体を含む。LOINC コードの横に出す日本語は、clinosim 自身の概念に対する clinosim 自身の表現 (`clinosim-observation-label.yaml`、clinosim の概念キーで引く) であり、LOINC の名称の翻訳ではない。第三者の著作権告知を持つ 22 コード (Braden、Barthel、PHQ-9 とその項目、GAD-7 ほか) の日本語は、clinosim が付けた尺度や合計点の短い名前か、「PHQ-9 項目1」のような番号つきの項目ラベルだけで、項目や選択肢の文言は日本語にしない。Braden の下位項目は英語の LOINC 名を表示する。LOINC の内容を翻訳していないため、Regenstrief への翻訳の通知はしていない |
| `snomed-ct.yaml` | SNOMED CT、SNOMED International | なし (識別子のみ) | 文言なし: clinosim が使う 329 件の概念識別子の一覧のみ。US の出力では、各概念の表示文は SNOMED International の Global Patient Set (リリース 20260101、無改変で同梱、`clinosim/codes/upstream/`、CC BY-ND 4.0、作成者 SNOMED International。著作権表示とライセンスは [`NOTICE`](NOTICE) とパッケージ内の `Readme.txt`) の米国優先語である。clinosim が読むのは識別子・有効フラグ・名称・米国優先語だけで、階層・関係・定義は使わない。Global Patient Set に載っていない概念 (US Edition の拡張概念、旧概念 303408005) や、無効とされている概念は、コードだけで出力する。SNOMED CT のライセンスを持つ利用者が `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` (または `--tx-server URL`) で導入した内容は Global Patient Set より優先する。clinosim が自分で書いた SNOMED CT の記述は、どの言語でも同梱しない。日本の出力は SNOMED CT コーディングを持たない |
| `rxnorm.yaml` | RxNorm、NLM | `RxNav 2026-12-07` (スナップショットが読んだ RxNav のデータ日付。RxNorm のリリースは記録なし) | `en` = 薬剤名 |
| `rxnorm_scd.yaml` | NLM RxNav 経由の RxNorm SCD | 取得 2026-12-12 (RxNav データ 2026-12-07) | RxCUI、規格量、単位 (名称なし) |
| `yj_strengths.yaml` | MEDIS-DC 医薬品HOTコードマスター: `MEDIS20260831.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20260831.zip`)。各製品を `MEDIS20261031.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip`) で確認 | 2026.8.31 と 2026.10.31 | 各製品の 12 桁 YJ コード (個別医薬品コード) と、規格単位から読んだ錠剤・カプセル 1 個あたりの規格。`yj.yaml` に新たに加えた 102 コードの販売名は `yj.yaml`、`yj_medis_hot_used.json`、`yj_medis_hot_20261031.json` に複製している。マスターの他の文言は複製しない; 各製品の販売名と規格が両方の版で一致 |
| `yj.yaml` | YJ コード (厚労省 薬価基準 YJ / MEDIS HOT-YJ マスター / JP Core) | `2026-10-31` (名称のスナップショットと照合用サブセットの版) | `ja` = 販売名、`en` = 英語の成分名 |
| `k-codes.yaml` | 診療報酬点数表 (厚労省)。診療行為マスターで照合 | `2026-10-13` | マスターの文字列は持たない。診療報酬のコード、clinosim が書いた英訳 `en`、コードごとにその名称を与えるマスターの行。日本語名称は利用者が取得する医科診療行為マスターのファイルから読む (`clinosim terminology fetch --country jp`)。4 コードだけは clinosim 自身の日本語表現を持つ (ファイルヘッダー、Issue #4929) |
| `cpt.yaml` | CPT、American Medical Association | `2024` | 95 個のコード番号と英語・日本語のラベル。ラベルは clinosim 独自の平易な名前で、AMA の記述文ではない。FHIR の CPT の Coding はコードだけで `display` を持たない。95 個すべてが CMS の 2027 年 医師報酬表 Relative Value File (RVU27A、2026-12-18 確認) にある。スナップショットなし |
| `cvx.yaml` | CVX、CDC IIS | `2026-09-10` (同梱した CDC ファイルの "Last Updated" の最新値) | CDC の文章は持たない: clinosim が使うコードと clinosim 自身の日本語表記。各コードの英語名は、無変更で同梱した CDC のファイル `cvx.txt` (`clinosim/codes/upstream/`) から読む |
| `fhir-profiles-us-core.yaml`、`us-core-category.yaml`、`us-core-documentreference-category.yaml` | US Core Implementation Guide、HL7 International | `9.0.0` | US Core の文章は持たない: clinosim が使うプロファイル ID とカテゴリコード。プロファイルのアドレスとカテゴリコードの表示は、無変更で同梱したパッケージ `hl7.fhir.us.core-9.0.0.tgz` (`clinosim/codes/upstream/`) から読む |
| `icd10-medis-disease-keyno.yaml` | clinosim が作成した ICD-10 と MEDIS 病名管理番号の対応。番号は jpfhir-terminology 2.2606.0 の CodeSystem `medis-codesystem-diseasekanricodes` で照合した (ファイルは 2.2606.0 と記録している。マニフェストの固定は 2.2608.0) | `5.18-fragment-seed` | コードの対応のみ。病名は取得したパッケージから読む |
| `hl7-*.yaml` | HL7 Terminology (THO)、HL7 International | `7.5.0` | HL7 の文言は持たない: clinosim が使うコードと、多くのファイルでは clinosim 独自の日本語表記。各コードの英語 display は、HL7 の CodeSystem ファイルを無改変で同梱したもの (`clinosim/codes/upstream/CodeSystem-<id>.json`、SHA-256 は `clinosim/codes/sources.yaml`) から読み取る |
| (なし) | JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology の CodeSystem (JAMI) と JLAC10 (JSLM) | 該当なし | **同梱しない。** コードと display は、データ生成時に利用者が取得したパッケージから読む (`clinosim/codes/fetched_systems.yaml`)。`jpfhir-*.yaml`、`jp-*.yaml` (`jp-care-level.yaml` を除く)、`mhlw-checkup-*.yaml`、`medication-nocoded.yaml`、`jlac10.yaml` とスナップショット `jfagy_jpfhir_terminology.json`、`yj_tx_fragment.json`、`jlac10_jslm_137.json` は削除済みで、ガードテストがツリーとパッケージに残らないことを確認する |
| `dicom-modality.yaml` | DICOM PS3.3 Table C.7-1 (NEMA) | 記録なし | コードと英語名。`ja` は "the common JIS / JRS (Japan Radiological Society) katakana forms" (ファイルヘッダー) |
| `omb-race.yaml`、`omb-ethnicity.yaml` | CDC race and ethnicity CodeSystem (OID 2.16.840.1.113883.6.238)、OMB の区分 | `2024` | コードと英語名 |
| `bcp-47-language.yaml` | IETF BCP 47 | 記録なし | 言語タグと英語の display |
| `cdc-hsloc.yaml` | CDC NHSN Healthcare Service Location (HSLOC) code system | 記録なし | 1 コードとその display (2026-12-12 に tx.fhir.org の `$lookup` で読んだ) |
| `ihe-formatcode.yaml` | IHE format code CodeSystem | 記録なし | 1 コードとその display (2026-12-12 に tx.fhir.org の `$lookup` で読んだ) |
| `jis-x-0401-prefectures.yaml` | 全国地方公共団体コード (総務省) の都道府県番号 (JIS X 0401 の番号付け) | `2010` | 都道府県名から 2 桁コード |
| `ucum-aliases.yaml` | UCUM | `2.1` | clinosim の単位表記から UCUM コード |
| `hot7.yaml` | MEDIS HOT7 | `2024` | システム URI のみ、コードなし |

`clinosim/codes/data/` のその他のファイルは clinosim のために書かれたもの (例: `condition-short-name.yaml`、`clinosim-*.yaml`、`jp-care-level.yaml`、`drugs.yaml`、`valuesets.yaml`) か、出典の文言なしに clinosim のキーをコードに対応づけるもの (`loinc-maps.yaml`、`snomed-maps.yaml`、`procedure-phrase-to-snomed.yaml`、`procedure-snomed-metadata.yaml`、`icd10-condition-bodysite-crosswalk.yaml`、`frequency-tokens.yaml`) である。`drugs.yaml` (282 薬剤) は RxNorm と YJ のコードを英語・日本語の薬剤名と別名とともに持ち、別名の一部は商品名である。

### 2.1 由来別の表示文 (生成)

`clinosim/codes/display_provenance.yaml` は、レジストリファイルと言語ごとに、表示文が (1) 同梱スナップショットと一致する (テストで確認)、(2) 取得パッケージと一致する (パッケージがインストールされていれば同じテストで確認)、(3) 写しを持たない名指しの出典のものである (オフラインでは確認できない)、(4) clinosim が自分で書いたもの、のどれかを記録する。ファイルの既定と異なるコードは例外として名指しする。下表は `codes` テーブルの表示文を出典と由来ごとに数えたものである。表は生成物で、ファイルと食い違うと `tests/unit/codes/test_display_provenance_4818.py` が失敗し、`clinosim terminology provenance` が同じ表を出力するので、件数はずれない。`clinosim terminology provenance FILE --code CODE` で個々の文言の由来がわかる。

<!-- BEGIN GENERATED: display-provenance-counts -->
| 出典 | 表示文の由来 | 英語の表示数 | 日本語の表示数 |
|---|---|---:|---:|
| `bcp47` | 名指しの出典 (写しは持たない) | 11 | 0 |
| `cdc-hsloc` | 名指しの出典 (写しは持たない) | 1 | 0 |
| `clinosim` | clinosim が作成 | 950 | 1,083 |
| `dicom` | 名指しの出典 (写しは持たない) | 8 | 0 |
| `ihe-formatcode` | 名指しの出典 (写しは持たない) | 1 | 0 |
| `medis-hot` | 同梱スナップショットと一致 | 0 | 413 |
| `mhlw-care-level` | 名指しの出典 (写しは持たない) | 0 | 8 |
| `omb-race-ethnicity` | 名指しの出典 (写しは持たない) | 8 | 0 |
| `rxnorm` | 同梱スナップショットと一致 | 1,464 | 0 |
<!-- END GENERATED: display-provenance-counts -->

## 3. その他の場所で参照しているコード

- `clinosim/locale/<country>/code_mapping_*.yaml` は clinosim 内部の名前を ICD-10 / ICD-10-CM、LOINC、JLAC10、RxNorm、K コード、退院時転帰コードに対応づける。持つのはコードだけで、表示名は `clinosim/codes/data/` から解決する。`clinosim/locale/jp/checkup_report_items.yaml` のコメントは厚労省の健診項目名を 5 件引用している。
- モジュールの `reference_data/` は SNOMED CT、LOINC、ICD-10、RxNorm、CVX、K コードを値で参照し、ラベルは clinosim が書いたもの。コードの隣に LOINC の表示文を持つファイルが 1 つある: `clinosim/modules/observation/reference_data/lab_panels.yaml` (英語の `display` を持つパネルコード 8 件。うち 6 件は `LoincTableCore.csv` の LOINC 2.83 の LONG_COMMON_NAME と一致)。
- `clinosim/` 配下にこれ以外の JSON ファイルはなく、`tests/` に FHIR CodeSystem リソースは git 管理されていない。

## 4. 所有者が公開しているライセンスページ

各行は開いたページ (行に別の日付がない限り 2026-11-28) とその内容である。引用はそのまま。ページを読めなかった場合、またはこの内容のライセンスが書かれていなかった場合は「ライセンス未確認」とする。

| 用語体系 | 所有者 | 読んだページ (タイトル — URL) | 公表されているライセンス |
|---|---|---|---|
| ICD-10-CM | CDC / NCHS | "Use of Agency Materials" — https://www.cdc.gov/other/agencymaterials.html 、"ICD-10-CM Preface" — https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2023/Preface.pdf 、"ICD-10 \| CMS" — https://www.cms.gov/medicare/coding-billing/icd-10-codes 、CDC の FTP ディレクトリ https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/ (2026-12-16 に確認) | 機関資料のページは、資料が「著作権の対象ではなく、パブリックドメインであり、自由に使用・複製できる」と述べ、4 つの要件 (機関の表示、推奨を意味しないという免責、実質的内容を変更しないこと、その資料が機関のサイトで無料で入手できると明記すること) を挙げる。契約業者が作成した資料や第三者のライセンスを受けた資料は例外で、「他国の著作権法ではなお保護されうる」とも書かれている。序文は ICD-10-CM を「米国政府が公表する」もので、WHO の ICD-10 の「米国の臨床修正」だとし、CDC が承認した拡張だけが公式だと述べる。CMS のページには著作権・ライセンス・利用条件の記載がない。公開 zip `icd10cm-code-descriptions-2027.zip` を無改変で同梱 (SHA-256 `93e3ad6004badf470c55bfe679b748ae88fd9b2b421851e409eec382c7713b9a`、2026-12-16 に https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/ から取得)。出典行・免責・明記は [`NOTICE`](NOTICE) にある。米国政府の刊行物として、CDC の機関資料の条件の下で同梱する。ICD-10-CM は WHO の ICD-10 の米国の臨床修正であり、ICD-10-CM の本文に対する WHO の権利について公式の記述は見つからなかった (2026-12-16 に確認、読んだページは上記)。CDC NCHS のページ (`/nchs/icd/icd-10-cm/index.html`、`.../files.html`) は自動アクセスに "Access Denied" を返し、読めていない。**未解決事項: ICD-10-CM の本文に WHO が権利を持つかどうか。** |
| ICD-10 (WHO) | World Health Organization | "International Statistical Classification of Diseases and Related Health Problems (ICD)" — https://www.who.int/standards/classifications/classification-of-diseases 、"Copyright, Licensing and Permissions" — https://www.who.int/about/policies/publishing/copyright 、"User Guide" — https://icd.who.int/browse10/Help/en | ICD のページがライセンスを示すのは ICD-11 のみ ("ICD-11 is distributed under Creative Commons Attribution-NoDerivs 3.0 IGO license.")。著作権ページ (2026-12-23 に再確認) には "Licensing of WHO Classifications" の節があり、ICD-11 のプラットフォームについて述べ、"Permission is required for commercial uses and licensing of WHO materials" とも記す。HL7 Terminology (https://terminology.hl7.org/6.4.0/ICD.html、2026-12-23 に確認) は "ICD-10 is (c)Copyright World Health Organization (WHO)" と記す。ICD-10 の title を収めるパッケージ `fhir.tx.support.r4 0.37.0` の `package.json` はライセンス CC0-1.0、作成者 FHIR Project とするが、ICD-10 の内容は WHO のものである。ICD-10 のライセンスの記載は見つからなかった。**ライセンス未確認。同梱しない** (title は利用者が取得する。任意)。 |
| ICD-10 の日本語名称、薬価基準収載品目リスト | 厚生労働省 | 「利用規約・リンク・著作権等｜厚生労働省」 — https://www.mhlw.go.jp/chosakuken/index.html | 「公共データ利用規約（第1.0版）」（PDL1.0）。「権利表記の記載がない限り」適用される。薬価基準リストの Excel ファイル (`tp20260612-01_05.xlsx`) のドキュメントのプロパティに権利表記はなく (2026-12-16 に確認)、この版のリストのページは見つけられなかった。ICD-10 の表 `kihon2013.xlsx` は**同梱しない**。省のページ (https://www.mhlw.go.jp/toukei/sippei/、2026-12-23 に確認) はこれを「世界保健機関（WHO）が作成した分類である」とし、ファイルに権利表記はなく、利用規約は WHO の権利が及ぶかどうかを述べていない。`clinosim terminology fetch --country jp` が省のサイトからファイルをダウンロードする (SHA-256 `b12a7a4c1560b1f6804d4c0d818d7b9c07a54c91352bb61f489c416912e9087f`、2026-12-23 取得)。同ページは、この表が令和8年12月31日廃止予定で、ICD-11 準拠の分類が令和9年1月1日に施行されると記す。 |
| 国民の祝日 | 内閣府 | 「内閣府ホームページ利用規約」 — https://www.cao.go.jp/notice/rule.html (令和7年3月25日現在)、「「国民の祝日」について」 — https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html (2026-12-16 に確認) | 規約は、コンテンツに「権利表記の記載がない限り」「公共データ利用規約（第1.0版）」が適用されるとする。祝日のページには独自の権利表記がなく、別の利用ルールを適用するコンテンツの一覧にも載っていない。ファイル `syukujitsu.csv` は無変更で同梱 (SHA-256 `cec37a743c96995cdb9cb52b685c9003634682a9b0e1a640a6b9b96881fe964a`、2026-12-16 に https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv から取得)。[`NOTICE`](NOTICE) に出典表示がある。 |
| LOINC | Regenstrief Institute | https://loinc.org/license/ と https://loinc.org/kb/license/、およびファイルと一緒に同梱したリリースのライセンス文 `LoincLicense_5.8.txt` | 「LOINC Copyright Notice and License」(2026-12-15 に確認し、2026-12-16 にリリース内のファイルでも確認)。あらゆる目的での利用・複製・配布が無償で認められる。条件は、定型の告知、コードごとに LOINC の表示名を添えること、第三者の内容を持つコードの EXTERNAL_COPYRIGHT_NOTICE、翻訳前の Regenstrief への通知。告知と第三者の告知 22 件は [`NOTICE`](NOTICE) にある。**一部を無改変で同梱:** リリース `Loinc_2.83.zip` (SHA-256 `077a0718e87d8309ffe3a673f75b836a8e783dc36a646413ef97c71c12eab27e`、2026-12-16 に https://loinc.org/downloads/ から、無料のサインイン後にダウンロード) の 3 ファイルを `clinosim/codes/upstream/` にバイト単位でそのまま置いている。`LoincTableCore.csv` (「LOINC Table Core」、Group 1 Artifact)、`AnswerList.csv` (「LOINC Answer File」)、`Part.csv` (「LOINC Part File」。後の 2 つは Group 3 Artifact) で、ライセンス文 `LoincLicense_5.8.txt` を並べて置く。同梱するのはこれらだけで、リリース全体の zip は同梱しない。zip は 92.8 MB あり、パッケージが PyPI の 1 ファイル 100 MB 上限を超え、リリースごとにリポジトリの履歴がその分増えるためである。ライセンスの第 2 節はこれらのファイルの各フィールドの内容を変更してはならないと定め、第 9 節は各コピーにライセンスと版番号を含めるよう定めているので、ファイルは編集も展開も文字コード変換もしない。Answer File と Part File には、ライセンスが「Required Attributions for Third-Party Content」に挙げる第三者の内容 (SNOMED CT、SNOMED CT 米国版、RadLex ほか) が含まれる。clinosim はそこから登録コードの表示名だけを読む。 |
| SNOMED CT | SNOMED International | "Get SNOMED CT \| SNOMED International" — https://www.snomed.org/get-snomed と "SNOMED CT Affiliate License Agreement" (2023 年 4 月更新版、2026-12-15 に読んだ) | ページは "Affiliate License Agreement" を挙げ、"SNOMED International does not charge for Affiliate Licensing or for use of SNOMED CT in Member countries." と記載。契約書の表示文 (8.3.1) と版の条項 (8.3.2) は [`NOTICE`](NOTICE) に引用。利用者自身の SNOMED CT 内容 (任意) に適用される。 |
| SNOMED CT Global Patient Set | SNOMED International | GPS パッケージの Readme.txt (著作権表示とライセンス)、https://www.snomed.org/gps、https://creativecommons.org/licenses/by-nd/4.0/ | 作成者: SNOMED International。リリース 20260101 を無変更で同梱 (`SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip`、SHA-256 `f49909beb10ce0c9897863237730cfc5362d1a8a519d3f69e59121305facec75`)。ライセンス: CC BY-ND 4.0。各ページは、識別子と語を交換・保存し語を表示する用途に Membership も Affiliate License も要らないと述べる。同梱。clinosim が読むのは識別子・有効フラグ・名称・米国優先語のみ。 |
| RxNorm、RxNav | U.S. National Library of Medicine | "RxNorm Terms of Service" — https://www.nlm.nih.gov/research/umls/rxnorm/docs/termsofservice.html 、"RxNav Terms of Service" — https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html (2026-12-15 に確認) | NLM は所定の表示を求め、再配布者にはデータを最新に保つか、最新でないことを明示するよう求めている。RxNav のページは表示文 "This product uses publicly available data from the U.S. National Library of Medicine (NLM)," を示す。文言は [`NOTICE`](NOTICE) にある。 |
| CPT | American Medical Association | https://www.ama-assn.org/practice-management/cpt/cpt-licensing | HTTP 403。**ライセンス未確認。** CMS の RVU27A ファイルは "CPT codes and descriptions only are copyright ... American Medical Association" と記載し、再配布の条件は書いていない。 |
| CVX | CDC | "IIS: Current HL7 Standard Code Set" — https://www2a.cdc.gov/vaccines/IIS/IISStandards/vaccines.asp?rpt=cvx 、"Use of Agency Materials" — https://www.cdc.gov/other/agencymaterials.html (2026-12-16 に確認) | CVX のページに利用条件の文言はない。機関のページは、資料は "is not subject to copyright, is in the public domain, and may be freely used or reproduced" とし、要件を 4 つ挙げる (機関の明示 ("Source: CDC")、CDC・ATSDR・HHS・米国政府が利用者を推奨するものではない旨の免責、実質的な内容を変えないこと、機関のウェブサイトで無料で入手できる旨の記載)。ファイル `cvx.txt` は無変更で同梱 (SHA-256 `efd2a6770f0f648ce76e10ac2889602b2ea8fa8ca4b63deb33ca883e7d0d7413`、2026-12-16 に https://www2.cdc.gov/vaccines/iis/iisstandards/downloads/cvx.txt から取得)。[`NOTICE`](NOTICE) に出典表示、免責、その記載がある。 |
| YJ コードと名称 (医薬品HOTコードマスター)、標準病名マスター | MEDIS-DC (一般財団法人医療情報システム開発センター) | 「医薬品HOTコードマスター」 — https://www2.medis.or.jp/hcode/ 、「MEDIS 標準マスター総合サイト」 — https://www.medis.or.jp/4_hyojyun/medis-master/riyou/index.html 、「ICD10対応標準病名マスター　トップページ」 — https://www2.medis.or.jp/stdcd/byomei/ | HOT のページには条件の記載がない。標準マスターのページは【標準マスターの使用について】の下に「どなたでも自由にダウンロードして使用できます。」「ただし、医療機関以外での使用若しくは配布目的で利用する場合は、「使用許諾申請書（pdf; 97KB）」を提出し、許可を得る必要があります。」「使用許諾を必要とするマスター種は次の通りです。」(続く一覧は「医薬品HOTコードマスター、病名マスター」で始まる)、「ダウンロードしたマスターを改変し配布する場合は、MEDIS-DCの標準マスターを利用したことを必ず明記してください。」と記載。ライセンス名の記載はない。2026-12-18 にもう一度読んだ ([`NOTICE`](NOTICE) に引用)。 |
| 医科診療行為マスター | 社会保険診療報酬支払基金 (現 医療情報基盤・診療報酬審査支払機構) | https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html は「医科診療行為マスター｜医療情報基盤・診療報酬審査支払機構」 — https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html にリダイレクトされる | ページにマスターファイルの条件の記載はない。サイト全体の利用条件ページ (`/riyo.html`、2026-12-23 に読了) は「本ホームページ上の文書・画像等の無断使用・転載を禁止します。」と述べ、診療報酬情報提供サービスの FAQ (https://shinryohoshu.mhlw.go.jp/shinryohoshu/faq) は「当ホームページの内容の全部、又は一部について無断で改変を行う事は出来ません。」と述べる。再配布を許すライセンスは見つからなかった。**ライセンス未確認。同梱しない。** 提供元は最新の全件ファイル (`s_ALL<YYYYMMDD>.zip`) だけをそのページに置き、毎月差し替えるので、`clinosim terminology fetch --country jp` はページのリンクを読み、固定のハッシュではなくファイルの構造で検証する (読んだ版は日本向け出力の `THIRD_PARTY_NOTICES.txt` に書く)。2026-12-23 に確認した版は `s_ALL20261201.zip` (SHA-256 `e08de0274e63c6b22b145bcd09219f6ed0e1924bc930ed6ac5c4edd640aad3d0`)。 |
| JLAC10 | 日本臨床検査医学会 (JSLM) | 「検査項目コード委員会」 — https://www.jslm.org/committees/code/ | 「JLAC10コードについては、従来どおりJLAC10コード表およびJLAC10適用細則に基づき、各利用主体における運用に応じてご利用ください。」ライセンス名の記載はない。**ライセンス未確認。** |
| JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology (JFAGY を含む) | 日本医療情報学会 (JAMI) FHIR 日本実装検討 WG | "HL7 FHIR Jp Core Implementation Guide(Jp Core実装ガイド)" — https://jpfhir.jp/fhir/core/ | "IG © 2022+ FHIR Japanese implementation research working group in Japan Association of Medical Informatics (JAMI)." そのページにライセンス名の記載はない。**ライセンス未確認。** 2026-12-12 に読んだパッケージの事実は [4.1 節](#41-2026-12-12-に読んだ-jami-の-fhir-パッケージ) に記す。 |
| US Core Implementation Guide 9.0.0 | HL7 International | パッケージの `package.json` ("license" : "CC0-1.0")、https://hl7.org/fhir/us/core/STU9/ (フッター: "IG © 2026+ HL7 International / Cross-Group Projects" と、FHIR のライセンスページへ向かう CC0 バッジ)、https://hl7.org/fhir/R4/license.html ("This document is licensed under Creative Commons "No Rights Reserved" ( CC0 ).")、2026-12-16 に確認 | CC0 1.0。パッケージ `hl7.fhir.us.core-9.0.0.tgz` は無変更で同梱 (SHA-256 `d7b54d2ec2a48cea94ffea5d939ad67a681f80b94d69594a08cebac36da9e059`、https://packages.fhir.org/hl7.fhir.us.core/9.0.0 から 2026-12-16 に取得)。ライセンスページは、派生物を HL7 やその会員が推奨しているかのように主張しないこと、HL7 と FHIR の商標を守ることを求める。[`NOTICE`](NOTICE) に表示がある。 |
| HL7 Terminology (THO) 7.5.0 | HL7 International | https://terminology.hl7.org/7.5.0/en/license.html 、https://hl7.org/fhir/R4/license.html (2026-12-16 に確認)、`hl7.terminology.r4` の `package.json` ("license" : "CC0-1.0") | "Copyright © 1989+ HL7. This content is made widely and freely available for unrestricted use, and at no cost, in accordance with the Creative Commons Zero ( CC0 ) designation." "You can redistribute the HL7 Terminology." このページが対象とするのは HL7 が作成した部分のみで、"Acceptance of these License Terms does not grant any rights with respect to Third Party IP" とある。パッケージには他の所有者のリソース (NUCC、ADA、DICOM、ISO の抜粋) も含まれるため同梱しない。自身の copyright 要素が HL7 と THO を示す 42 の CodeSystem を、THO の Web サイトの個別ファイルとして無改変で同梱する (SHA-256 は `clinosim/codes/sources.yaml`、2026-12-16 取得)。[`NOTICE`](NOTICE) に表示を載せている。 |
| UCUM | Regenstrief Institute (UCUM Organization) | "UCUM / License" — https://ucum.org/license (2026-12-15 に確認) | "UCUM Copyright Notice and License" "Version 1.2, December 2026"。成果物の全体を複製・配布する場合は、通知とライセンス本文または URL を付ける。通知と URL は [`NOTICE`](NOTICE) にある。 |
| DICOM | NEMA | "Current Edition" — https://www.dicomstandard.org/current | 規格は "copyright owned by the National Electrical Manufacturers Association" と記載。ライセンス名の記載はない。**ライセンス未確認。** |
| 都道府県コード (全国地方公共団体コード) | 総務省 | https://www.soumu.go.jp/denshijiti/code.html 、https://www.soumu.go.jp/menu_kyotsuu/policy/tyosaku.html (2026-12-16 に確認) | サイトの内容は公共データ利用規約（第1.0版）に基づく。コード一覧のページ自体には all rights reserved のフッターがあるだけで、条件の記載はない。**コードファイルのライセンスは未確認。** 出典と加工の表示は [`NOTICE`](NOTICE) にある。 |

tx.fhir.org、RxNav、`fhir.tx.support.r4` パッケージは入手経路として使ったが、それ自体の条件は読んでいない。

### 4.1 2026-12-12 に読んだ JAMI の FHIR パッケージ

JP-CLINS、jpfhir-terminology、JP Core、JP-eCheckup のパッケージは同梱しない。利用者が取得する。パッケージの URL とチェックサムは [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) にあり、そこで固定している版は JP-CLINS 1.13.0、jpfhir-terminology 2.2608.0、JP Core 1.1.2-clins (レジストリファイルが挙げるのは JP Core 1.2.0)、JP-eCheckup 1.7.0 である。以下は 2026-12-12 にパッケージをダウンロードし、IG ページを開いて読んだ事実である。

| 項目 | 読んだ内容 |
|---|---|
| JP-CLINS 1.13.0、jpfhir-terminology 2.2608.0、JP Core 1.1.2-clins、JP-eCheckup 1.7.0 の `package.json` | `license: CC0-1.0` |
| JP-CLINS IG ページ <https://jpfhir.jp/fhir/clins/igv1.13.0/> とその ValueSet / StructureDefinition リソースの copyright | 「（一社）日本医療情報学会. CC BY-ND 4.0」 |
| JP-eCheckup リソースの copyright | 「（一社）日本HL7協会、（一社）日本医療情報学会. CC(Creative Commons) BY-ND 4.0」 |
| jpfhir-terminology リソースの copyright | 第三者の著作権が混在 (MEDIS-DC、JLAC10 / JSLM、LOINC、UCUM、JAHIS、HL7 Japan ほか) |
| JP Core 1.2.0 | `package.json` に license フィールドなし。IG ページ <https://jpfhir.jp/fhir/core/1.2.0/> にライセンス名の記載なし |

`package.json` の値 (CC0-1.0) とリソースの copyright (CC BY-ND 4.0) は食い違う。どちらも読んだとおりに記録しており、この文書は法的な結論を出さない。

**適用している取り扱い** (メンテナーの判断。JAMI への問い合わせはしていない): より厳しい読み方である CC BY-ND 4.0 として扱う。パッケージは同梱しない。そこから抜き出した文言はリポジトリにもパッケージにも残さない (ガードテスト `tests/unit/codes/test_fetched_content_4927.py` が確認する)。clinosim が別の表現を必要とする場合は clinosim 自身の文言を使う。[`NOTICE`](NOTICE) に「（一社）日本医療情報学会. CC BY-ND 4.0」、JP-eCheckup には「（一社）日本HL7協会、（一社）日本医療情報学会. CC BY-ND 4.0」の表示を載せる。マニフェストでは `license.handled_as` に記録する。

この文書に出るすべての出典の版は [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) に 1 か所だけ記し、これを版の正本とする ([仕様](docs/design-guides/terminology-sources-spec.ja.md))。`tests/unit/codes/test_terminology_sources_4813.py` が全レジストリファイルとスナップショットをこれと照合する。

### 4.2 統計・氏名・その他の同梱ソース (2026-12-15 に確認)

これらは `sources.yaml` にないか、条件なしで載っているソースである。[`NOTICE`](NOTICE) の各項目に、所有者、読んだページ、所有者が求める表示を記す。文面は [`clinosim/codes/third_party_notices.yaml`](clinosim/codes/third_party_notices.yaml) に 1 か所だけ書き、`tests/unit/codes/test_third_party_notices_4933.py` が `NOTICE` と一字一句同じであること、`sources.yaml` の全ソースに項目があることを検査する。

| ソース | 所有者 | 所有者の記載 (読んだページ) |
|---|---|---|
| CDC / NCHS の統計、CDC の人種・民族コード、HSLOC | CDC、NCHS、NHSN | 機関資料の一般規定: 機関の明示、実質的な内容を変えないこと、機関のウェブサイトで無料で入手できる旨の記載。コードセットのページに利用条件の文言はない。 |
| 厚生労働省・e-Stat の統計、薬価基準収載品目リスト、標準的な質問票、介護保険の区分、PMDA 添付文書の用量 | 厚生労働省、総務省、総務省統計局、PMDA | 政府標準利用規約 / 公共データ利用規約 (PDL1.0): 出典と、加工したこととその主体の記載。`NOTICE` の記載は、加工の主体を clinosim contributors とする。 |
| NCI (SEER とがん統計) | National Cancer Institute | "Credit the National Cancer Institute as the source." |
| openFDA、DailyMed | FDA、NLM | openFDA は CC0 1.0 で、クレジットを求める。NLM は "Source: National Library of Medicine" を求める。 |
| HCUP Statistical Brief | AHRQ | 読んだページに再利用の記載はない。推奨引用が示されている。 |
| Census の 2010 年姓、ACS の値 | U.S. Census Bureau | ライセンスの記載はない。引用を求める。 |
| SSA の乳児名 | SSA | data.gov の記録に CC0 1.0。ssa.gov のページは 403 で読めなかった。 |
| IHE format code | IHE International | IHE が所有する著作権について、使用料なし・再許諾不可の許諾。 |
| IETF BCP 47 | IETF / IANA | レジストリは自由に使える (CC0 1.0 の dedication)。RFC の著作権は IETF Trust。 |
| 日本郵便の郵便番号 | 日本郵便 | 「郵便番号データに限っては日本郵便株式会社は著作権を主張しません。自由に配布していただいて結構です。」 |

読んだページに記載がなかった条件は、`NOTICE` に「見つからなかった」と書く (CDC の人種・民族コードセット、HSLOC、Census の姓ファイル、HCUP など)。

### 4.3 生成物に入る表示ファイル

`clinosim simulate`、`test-encounter`、`test-disease`、`enumerate`、`export-fhir` の出力ディレクトリには、`cif/` や各形式のフォルダと並べて、直下に `THIRD_PARTY_NOTICES.txt` が入る。その国 (US または JP) の項目を `third_party_notices.yaml` から写したもので、各ファイルが使うソースより多くなることがある。書くのは `clinosim/codes/notices.py::write_output_notice` で、ほかの出力ファイルは変わらない。

## 5. ライセンスの状態が未確認の項目

各項目は、リポジトリが何を持っているかと、4 章に記録した所有者のページが何を述べているか (または述べていないか) を記す。利用者がどこで状態が未確定なのかを確認できるように挙げるもので、どれも法的な結論ではない。マニフェストの全ソースについて、`clinosim terminology status` がマニフェストに記録されたライセンスを (「not confirmed」を含めて) 表示する。

1. **MEDIS-DC のマスター (YJ コードと名称)。** `yj_medis_hot_used.json` は 413 コード、`yj_medis_hot_20261031.json` は販売名つきの 410 コードを持ち、`yj.yaml` の `ja` は販売名 413 件を持つ。いずれも医薬品HOTコードマスターの複製である。`yj_strengths.yaml` は同じマスターから 218 製品の YJ コードと錠剤・カプセル 1 個あたりの規格を複製しており、そのうち 102 製品の販売名はこのファイルと一緒に `yj.yaml` に加えた (出典と版は 2 章)。MEDIS の標準マスターのページ (4 章) は、医療機関以外での使用または配布を目的とする利用には「使用許諾申請書」の提出と許可が必要とし、許諾が必要なマスターに医薬品HOTコードマスターを挙げ、マスターを改変して配布するときは標準マスターを利用したことの明記を求めている。ライセンス名の記載はない。リポジトリには申請や許諾の記録がない。[`NOTICE`](NOTICE) には clinosim のために書いた MEDIS-DC 標準マスターの利用の明記を載せている。開発の途中までは、同じマスターから作った完全な YJ CodeSystem `JP_MedicationCodeYJ_CS_full.json` (23,923 概念、`content` `complete`) も同梱していた。その `copyright` フィールドは "MEDIS-DC retains ownership; clinosim redistributes for FHIR terminology resolution alongside the upstream tx-server fragment. Contact hot@medis.or.jp for licensing questions." と書いていた。このファイルは現在、ソースツリーにも、そこから作るパッケージにもないが、git の履歴と、以前に作ったパッケージには残っている。
2. **CPT。** `cpt.yaml` は CPT コード番号 95 件を持つ。英語と日本語のラベルは clinosim 独自の言葉で、AMA の記述文ではなく、FHIR の CPT の Coding は `display` を持たない (名称は `CodeableConcept.text` にある)。コードそのものは AMA のものである。AMA のライセンスページは HTTP 403 で読めておらず、95 件すべてを含む CMS のファイル (RVU27A) にも再配布の条件は書かれていない。
3. **WHO ICD-10 と ICD-10-CM。** clinosim は WHO ICD-10 の title、definition、inclusion term も、厚労省の ICD-10 日本語名称も同梱しない (Issue #4930)。`icd-10.yaml` は 497 コードのみを持ち、title は利用者が任意で取得できるパッケージから、日本語名称は利用者が取得する省の表から読む。読んだ WHO のページがライセンスを示すのは ICD-11 のみである。コード自体を同梱し続けるのは、取得ファイルなしでコードの存在を確認する処理 (生成器と検証) があるためで、識別子のみの配布が許されるかは WHO に問い合わせていない。CDC の ICD-10-CM の記述文については CDC が機関資料の条件を示しているが、ICD-10-CM の本文に WHO が権利を持つかどうかについて公式の記述は見つからなかった (4 章)。
4. **ライセンス名が示されていない日本のマスター。** 医科診療行為マスターの名称は同梱しない (Issue #4929)。`k-codes.yaml` は 49 の診療報酬コードと clinosim の英訳だけを持ち、各コードの日本語名称は利用者が取得するマスターのファイルから読む (`clinosim terminology fetch --country jp`)。読んだページに、再配布を許すライセンスの記載はない (4 章)。都道府県コードのファイル `jis-x-0401-prefectures.yaml` も同梱している。サイトの内容は公共データ利用規約（第1.0版）に基づくが、コード一覧のページ自体には条件の記載がない。JLAC10 の名称と JAMI の CodeSystem の display は同梱しない。これらのページにもライセンス名はない (JLAC10: 日本臨床検査医学会。JAMI のパッケージ: `package.json` は CC0-1.0、リソースは CC BY-ND 4.0、JP Core 1.2.0 は記載なし。4.1 節)。
5. **読んだページにライセンス名のないその他のコードセット。** DICOM のモダリティ名 (8 コード)、CDC の人種・民族コードと HSLOC、OMB の区分、IHE format code は、マニフェストで「not confirmed」とされている。所有者の記載は 4.2 節と [`NOTICE`](NOTICE) にある。HL7 FHIR バリデーター `validator_cli.jar` は取得して使うだけで同梱しないが、これも「not confirmed」である (ライセンスを読んでいない)。
6. **帰属表示の文言。** [`NOTICE`](NOTICE) は、用語体系ごとに所有者、同梱している版、所有者のページを挙げ、そのページで読んだ記述を引用し、読めなかったページは未確認と示す。MEDIS-DC 標準マスターの利用の明記と、RxNorm Terms of Service のページが求める文も載せている。この文言が各所有者にとって十分かどうかは、所有者には確認していない。

## 6. コントリビューター向けの規則

コードやコード体系の文言を追加・変更するプルリクエストでは ([`docs/design-guides/code-mapping-and-localization-spec.ja.md`](docs/design-guides/code-mapping-and-localization-spec.ja.md) §8 にも記載):

- 出典 (組織、版またはバージョン、コードと文言を取得したファイルまたはサービス) と、出典が公表しているライセンスの名称と URL を書き、ライセンスを確認できていない出典はその旨を明記する。
- ライセンスを確認していない出典の記述文 (表示名、同義語、定義) は貼り付けない。
- 新しいスナップショット、コード体系、出典はこのファイル (英語版と日本語版) に件数とともに記録する。
- 新しい出典には、版と更新手順を、版の正本である [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) に書く ([仕様](docs/design-guides/terminology-sources-spec.ja.md))。
