# clinosim に同梱している第三者の用語体系

[English](THIRD_PARTY_TERMINOLOGIES.md)

clinosim は MIT ライセンスである ([`LICENSE`](LICENSE) 参照)。リポジトリには第三者の用語体系から取ったコードとコード体系の文言も含まれる。このファイルは、それぞれについて何を同梱しているか、どこから取ったか、所有者がどのライセンスページを公開しているかを列挙する。記載は事実のみであり、法的な結論は含まず、利用者がデータで何をしてよいか・いけないかも述べない。ライセンスの判断はメンテナーが行う ([メンテナーへの未決事項](#5-メンテナーへの未決事項) 参照)。

- **時点:** 2026-11-28。事実は各ファイル自身の `metadata` ブロックとヘッダーコメント、[`clinosim/codes/authoritative/README.ja.md`](clinosim/codes/authoritative/README.ja.md)、およびファイルを数えた結果による。4 章のライセンスページは 2026-11-28 に開いた。
- **「ライセンス未確認」** は、所有者のライセンスページを読めなかったか、読んだページにこの内容のライセンスが書かれていなかったことを意味する。ライセンスが存在しないという意味ではない。
- **配布されるもの:** sdist は `clinosim/**/*.yaml` と `clinosim/**/*.json` を含む ([`pyproject.toml`](pyproject.toml) の `[tool.hatch.build.targets.sdist]`) ので、以下のファイルはすべて sdist に入る。wheel のターゲットは `clinosim` をパッケージし (`packages = ["clinosim"]`)、sdist の節のコメントは wheel がヒントなしで YAML データを含めると述べている。このファイルのために wheel をビルドして中身を確認してはいない。Issue #4027 以降、sdist は `NOTICE` とこのファイル (英語版・日本語版) も含み、ビルドした wheel は `clinosim-<version>.dist-info/licenses/` に `NOTICE` と `LICENSE` を含む (ビルドして確認)。
- **同梱していないもの:** JP-CLINS の `clinical-information-sharing` と `jpfhir-terminology` の FHIR パッケージ。検体検査コーディングのローダーは実行時に `$CLINOSIM_JP_CLINS_PKG_DIR`、`~/.fhir/packages/` のキャッシュ、または隣接する `../fhir-jp-validator` チェックアウトから読む (`clinosim/modules/output/fhir_r4/labs/coding_package.py::_find_pkg_files`)。

## clinosim とその出力を使う方へ

生成データ (CIF、FHIR、ナラティブ文書、リリースに添付するデータセットプリセット) とパッケージには、以下に列挙する第三者のコードとコード体系の文言が含まれる。たとえば US の出力には SNOMED CT、LOINC、RxNorm、ICD-10-CM、CPT が、JP の出力には WHO ICD-10、JLAC10、YJ / MEDIS マスターの名称、診療行為コードが含まれる。MIT ライセンスが対象とするのは clinosim 自身のコードとデータだけであり、用語体系の内容はそれぞれの所有者に帰属する (所有者ごとのページは [`NOTICE`](NOTICE) と 4 章を参照)。clinosim やその出力を利用・再配布し、またはそれを使って製品を作る場合、その利用に所有者が求めるライセンスを確認し取得するのは利用者の責任である (たとえば SNOMED CT を加盟国以外で使う場合や、CPT を商用で使う場合)。この節は法的な結論を述べるものではない。

## 1. `clinosim/codes/authoritative/` のスナップショット

これらの JSON は照合用の参照データである。単体テストが `clinosim/codes/data/` の表示名をこれらと比較し、`yj_medis_hot_used.json` は `clinosim/codes/yj.py` が実行時にも読む。「件数」はファイル内の概念数 (`len(concept)`、または `codes` のキー数)。

| ファイル | ファイルに記録された出典 | 記録された版・バージョン | 取得 (日付、取得元) | 複製している内容 | 件数 |
|---|---|---|---|---|---|
| `icd10cm_2027_cms.json` | CMS ICD-10-CM code descriptions in tabular order | FY2027 (`icd10cm_order_2027.txt`) | 2026-11-10、`https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip`。後の追加も同じファイルから | コード、CMS の long description、billable フラグ | 617 |
| `icd10_who_tx.json` | `fhir.tx.support.r4 0.37.0` に収録の WHO ICD-10 (`CodeSystem-icd-10.json`、content `complete`) | パッケージ 0.37.0。後の追加は tx.fhir.org の "ICD-10-EN 2019-covid-expanded" | 2026-07-19、`https://github.com/iryohjoho/fhir-jp-validator` の `tx-server-build/`。2026-11-16 以降の追加は tx.fhir.org `$lookup` | コード、display、definition (409)、kind / parent / inclusion などの property (421)、designation (4) | 492 |
| `icd10_mhlw_2013_ja.json` | 厚生労働省 疾病、傷害及び死因の統計分類 基本分類表 (ICD-10 2013年版準拠) | 2013 | 2026-11-01、`https://www.mhlw.go.jp/toukei/sippei/xls/kihon2013.xlsx`。2026-12-12 まで同じファイルから追加 | コード、日本語の正式名称 | 492 (metadata によれば元の表は 15,296 コード) |
| `loinc_2_83_tx.json` | tx.fhir.org が提供する LOINC | LOINC 2.83 | 2026-11-10、`https://tx.fhir.org/r4/CodeSystem/$lookup` | コード、LONG_COMMON_NAME、SHORTNAME (300)、その他の英語 designation、status | 427 |
| `snomed_ct_tx.json` | tx.fhir.org 経由の SNOMED CT International Edition | `http://snomed.info/sct/900000000000207008/version/20250201`。あとから追加した概念は edition 20260701 で参照した (スナップショットのメタデータが Issue #3680、#3837、#4424、#4825、#4830 についてこれを記録し、#4829 は日付 2026-12-12 のみで、当時のサーバー既定は 20260701) | 2026-11-10 (追加は 2026-11-24 から 2026-12-12)、tx.fhir.org `$lookup` | コード、preferred term、synonym、fully specified name | 328 |
| `snomed_allergy_tx.json` | tx.fhir.org 経由の SNOMED CT International Edition | 2025-02-01 | 2026-11-10、tx.fhir.org R4 `CodeSystem/$lookup` | コード、display、fully specified name、inactive フラグ | 12 |
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 記録なし | 2026-12-12 (RxNav データ 2026-12-07 に対して)、RxNav REST API | RxCUI、status、name、term type | 1,507 |
| `yj_medis_hot_used.json` | MEDIS-DC 医薬品HOTコードマスター (`MEDIS20261031.TXT`)。`scripts/refresh_authoritative_yj_used.py` が `yj.yaml` のコードをこれと照合する (Issue #4426 までは版 2026.8.31 を記録しており、当初は Issue #4026 までリポジトリが同梱していた完全版 YJ CodeSystem `JP_MedicationCodeYJ_CS_full.json` から抽出した) | 2026.10.31 | 2026-12-02、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | コードと、`yj.yaml` にあるそのコードの `ja` 名 (マスターの他の文字列は含まない) | 383 |
| `yj_medis_hot_20261031.json` | MEDIS-DC 医薬品HOTコードマスター (2026-10-31) と jpfhir-terminology 2.2606.0 の YJ CodeSystem (fragment) | マスター 2026-10-31、パッケージ 2.2606.0 | 2026-11-10 (2026-12-02 に同じアーカイブを再取得して 1 コード追加、Issue #4426)、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | コード、販売名、その他の販売名 (2) | 379 |
| `yj_tx_fragment.json` | jpfhir-terminology 2.2606.0 `CodeSystem-jp-medicationcodeyj-cs.json` (content `fragment`) | 2.2606.0 | 2026-07-19、`https://github.com/iryohjoho/fhir-jp-validator` の `tx-server-build/` | コード、display | 9 |
| `yj_mhlw_snapshot.json` | 厚生労働省 薬価基準収載品目リスト及び後発医薬品に関する情報 (令和8年6月12日適用) | 2026-06-12 適用 | 2026-10-31 (2026-12-02 に同じリストを再取得して 1 コード追加、Issue #4426)、`https://www.mhlw.go.jp/topics/2026/04/xls/tp20260612-01_05.xlsx` | YJ コードごとの成分名と品名 (4 件はリスト側のコード付き) | 233 |
| `shinryo_koui_ssk_20261013_ja.json` | 社会保険診療報酬支払基金 基本マスター 医科診療行為マスター (`s_ALL20261013.csv`。一部の行は `s_ALL20261102.csv`) | 2026-10-13 と 2026-11-02 のマスター | 2026-11-01 (行の追加 2026-11-06、2026-11-21、2026-11-23)、`https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html` | コードごとに最大 8 件のマスター名称 | 49 コード、149 名称 |
| `jlac10_jslm_137.json` | 日本臨床検査医学会 (JSLM) 検査項目コード委員会「JLAC10コード表_臨床検査」 | version 137 (2026-06)、元ファイルの sha256 を記録 | 2026-11-10、`https://www.jslm.org/committees/code/137jlac10_1.xlsx` (シート 分析物コード) | 分析物コード、日本語名、略称 (37)、英名 | 54 |
| `jfagy_jpfhir_terminology.json` | jpfhir-terminology 2.2606.0 (JFAGY アレルゲンの CodeSystem) | パッケージ 2.2606.0。CodeSystem の版 2026.5.31、2026.6.15、2024.7.9 | 2026-11-10、`https://jpfhir.jp/fhir/core/terminology/igv-2.2606.0/package.tgz` (sha256 を記録) | system、CodeSystem の版、content、コード、display | 6 |

## 2. 出典の文言を複製している `clinosim/codes/data/` のファイル

下表は、`clinosim/codes/data/` のうち、第三者の体系のコードとその体系の文言 (表示名、名称) を一緒に持つファイルを挙げる。「記録された版」はファイルの `metadata.version` のまま。1 章のスナップショットの版と異なる場合は両方を示す。各ファイルの文言のうち、所有者の文言がいくつで clinosim が自分で書いたものがいくつかは手書きせず、2.1 に `clinosim/codes/display_provenance.yaml` から生成して示す。

| ファイル | 記録された体系と所有者 | 記録された版 | 複製している内容 |
| --- | --- | --- | --- |
| `icd-10-cm.yaml` | ICD-10-CM、CMS / NCHS | `FY2027` | `en` = CMS の long description。CM のみのコードの `ja` は clinosim の翻訳 (ファイルヘッダー) |
| `icd-10.yaml` | WHO ICD-10。`ja` は厚労省の基本分類表 | `WHO 2019` | `en` = WHO の display、`ja` = 厚労省の正式名称 (そのまま) |
| `loinc.yaml` | LOINC、Regenstrief Institute | `2.83` | `en` = LOINC の表示名 (注記がなければ LONG_COMMON_NAME。スナップショットとの一致をテストで確認)。英語のみで、Issue #4932 以降は `ja` を持たない |
| `snomed-ct.yaml` | SNOMED CT、SNOMED International | `2025-02-01` (スナップショット: 2025-02-01 / 20260701) | `en` = preferred term、synonym または FSN。`ja` の出典は記録なし |
| `rxnorm.yaml` | RxNorm、NLM | `RxNav 2026-12-07` (スナップショットが読んだ RxNav のデータ日付。RxNorm のリリースは記録なし) | `en` = 薬剤名 |
| `rxnorm_scd.yaml` | NLM RxNav 経由の RxNorm SCD | 取得 2026-12-12 (RxNav データ 2026-12-07) | RxCUI、規格量、単位 (名称なし) |
| `yj_strengths.yaml` | MEDIS-DC 医薬品HOTコードマスター: `MEDIS20260831.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20260831.zip`)。各製品を `MEDIS20261031.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip`) で確認 | 2026.8.31 と 2026.10.31 | 各製品の 12 桁 YJ コード (個別医薬品コード) と、規格単位から読んだ錠剤・カプセル 1 個あたりの規格。`yj.yaml` に新たに加えた 102 コードの販売名は `yj.yaml`、`yj_medis_hot_used.json`、`yj_medis_hot_20261031.json` に複製している。マスターの他の文言は複製しない; 各製品の販売名と規格が両方の版で一致 |
| `yj.yaml` | YJ コード (厚労省 薬価基準 YJ / MEDIS HOT-YJ マスター / JP Core) | `2026-10-31` (名称のスナップショットと照合用サブセットの版) | `ja` = 販売名、`en` = 英語の成分名 |
| `jlac10.yaml` | JLAC10、JSLM | `137` | `ja` = マスターの名称または略称、`en` 英名 |
| `k-codes.yaml` | 診療報酬点数表 (厚労省)。診療行為マスターで照合 | `2026-10-13` | `ja` = マスター名称、またはそれが始まる区分名 (ファイルヘッダー)。`en` = 英訳 (ファイルヘッダー) |
| `cpt.yaml` | CPT、American Medical Association | `2024` | 英語と日本語のラベル。ヘッダーには "CPT is proprietary (AMA license)" と "not yet machine-verified" とある。`en` ラベルが AMA の descriptor の文言かどうかは記録なし; スナップショットなし |
| `cvx.yaml` | CVX、CDC IIS | `2026-06` | `en` は CDC の CVX 一覧で照合 (ファイルヘッダー); スナップショットなし |
| `medis-disease-keyno.yaml` | MEDIS 標準病名マスター 病名管理番号。jpfhir-terminology 2.2606.0 の CodeSystem `medis-codesystem-diseasekanricodes` (MEDIS 5.18 の fragment) から | `5.18-fragment-seed` | コードと MEDIS の名称 |
| `mhlw-medication-usage-code.yaml` | 厚労省 MedicationUsage_ePrescription CodeSystem (jpfhir-terminology 2.2606.0) | `2.2606.0` | コードと日本語の用法文 |
| `hl7-*.yaml` | HL7 Terminology (THO) | 記録なし | コードと `en` の display。多くのファイルは `ja` の display も持つ |
| `jpfhir-*.yaml`、`jp-*.yaml` (`jp-care-level.yaml` を除く)、`mhlw-checkup-*.yaml`、`medication-nocoded.yaml` | JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology の CodeSystem (JAMI)、厚労省の健診コード | ファイルごと。例: JP-CLINS 1.13.0、JP-eCheckup 1.7.0、jpfhir-terminology 2.2606.0 | コードと `en`・`ja` の display |
| `dicom-modality.yaml` | DICOM PS3.3 Table C.7-1 (NEMA) | 記録なし | コードと英語名。`ja` は "the common JIS / JRS (Japan Radiological Society) katakana forms" (ファイルヘッダー) |
| `omb-race.yaml`、`omb-ethnicity.yaml` | CDC race and ethnicity CodeSystem (OID 2.16.840.1.113883.6.238)、OMB の区分 | `2024` | コードと英語名 |
| `bcp-47-language.yaml` | IETF BCP 47 | 記録なし | 言語タグと英語の display |
| `cdc-hsloc.yaml` | CDC NHSN Healthcare Service Location (HSLOC) code system | 記録なし | 1 コードとその display (2026-12-12 に tx.fhir.org の `$lookup` で読んだ) |
| `ihe-formatcode.yaml` | IHE format code CodeSystem | 記録なし | 1 コードとその display (2026-12-12 に tx.fhir.org の `$lookup` で読んだ) |
| `jis-x-0401-prefectures.yaml` | JIS X 0401:2010 都道府県コード | `2010` | 都道府県名から 2 桁コード |
| `ucum-aliases.yaml` | UCUM | `2.1` | clinosim の単位表記から UCUM コード |
| `hot7.yaml` | MEDIS HOT7 | `2024` | システム URI のみ、コードなし (Issue #2347) |

`clinosim/codes/data/` のその他のファイルは clinosim のために書かれたもの (例: `condition-short-name.yaml`、`clinosim-*.yaml`、`jp-care-level.yaml`、`drugs.yaml`、`valuesets.yaml`) か、出典の文言なしに clinosim のキーをコードに対応づけるもの (`loinc-maps.yaml`、`snomed-maps.yaml`、`procedure-phrase-to-snomed.yaml`、`procedure-snomed-metadata.yaml`、`icd10-condition-bodysite-crosswalk.yaml`、`frequency-tokens.yaml`) である。`drugs.yaml` (275 薬剤) は RxNorm と YJ のコードを英語・日本語の薬剤名と別名とともに持ち、別名の一部は商品名である。

### 2.1 由来別の表示文 (生成)

`clinosim/codes/display_provenance.yaml` は、レジストリファイルと言語ごとに、表示文が (1) 同梱スナップショットと一致する (テストで確認)、(2) 取得パッケージと一致する (パッケージがインストールされていれば同じテストで確認)、(3) 写しを持たない名指しの出典のものである (オフラインでは確認できない)、(4) clinosim が自分で書いたもの、のどれかを記録する。ファイルの既定と異なるコードは例外として名指しする。下表は `codes` テーブルの表示文を出典と由来ごとに数えたものである。表は生成物で、ファイルと食い違うと `tests/unit/codes/test_display_provenance_4818.py` が失敗し、`clinosim terminology provenance` が同じ表を出力するので、件数はずれない。`clinosim terminology provenance FILE --code CODE` で個々の文言の由来がわかる。

<!-- BEGIN GENERATED: display-provenance-counts -->
| 出典 | 表示文の由来 | 英語の表示数 | 日本語の表示数 |
|---|---|---:|---:|
| `bcp47` | 名指しの出典 (写しは持たない) | 11 | 0 |
| `cdc-hsloc` | 名指しの出典 (写しは持たない) | 1 | 0 |
| `clinosim` | clinosim が作成 | 1,043 | 1,381 |
| `cvx` | 名指しの出典 (写しは持たない) | 39 | 0 |
| `dicom` | 名指しの出典 (写しは持たない) | 8 | 0 |
| `hl7-terminology` | 名指しの出典 (写しは持たない) | 154 | 0 |
| `icd10-mhlw-ja` | 同梱スナップショットと一致 | 0 | 492 |
| `icd10-who` | 同梱スナップショットと一致 | 492 | 0 |
| `icd10cm-cms` | 同梱スナップショットと一致 | 617 | 0 |
| `ihe-formatcode` | 名指しの出典 (写しは持たない) | 1 | 0 |
| `jlac10` | 同梱スナップショットと一致 | 47 | 49 |
| `jp-clins` | 取得パッケージと一致 | 0 | 55 |
| `jp-core` | 取得パッケージと一致 | 0 | 1 |
| `jp-echeckup` | 名指しの出典 (写しは持たない) | 0 | 1 |
| `jp-echeckup` | 取得パッケージと一致 | 0 | 48 |
| `jpfhir-terminology` | 取得パッケージと一致 | 0 | 4 |
| `jpfhir-terminology` | 同梱スナップショットと一致 | 0 | 6 |
| `loinc` | 同梱スナップショットと一致 | 427 | 0 |
| `medis-hot` | 同梱スナップショットと一致 | 0 | 383 |
| `mhlw-care-level` | 名指しの出典 (写しは持たない) | 0 | 8 |
| `omb-race-ethnicity` | 名指しの出典 (写しは持たない) | 8 | 0 |
| `rxnorm` | 同梱スナップショットと一致 | 1,464 | 0 |
| `snomed-ct` | 同梱スナップショットと一致 | 326 | 0 |
| `ssk-medical-procedures` | 名指しの出典 (写しは持たない) | 0 | 3 |
| `ssk-medical-procedures` | 同梱スナップショットと一致 | 0 | 46 |
| `us-core` | 取得パッケージと一致 | 4 | 0 |
<!-- END GENERATED: display-provenance-counts -->

## 3. その他の場所で参照しているコード

- `clinosim/locale/<country>/code_mapping_*.yaml` は clinosim 内部の名前を ICD-10 / ICD-10-CM、LOINC、JLAC10、RxNorm、K コード、退院時転帰コードに対応づける。持つのはコードだけで、表示名は `clinosim/codes/data/` から解決する。`clinosim/locale/jp/checkup_report_items.yaml` のコメントは厚労省の健診項目名を 5 件引用している。
- モジュールの `reference_data/` は SNOMED CT、LOINC、ICD-10、RxNorm、CVX、K コードを値で参照し、ラベルは clinosim が書いたもの。コードの隣に LOINC の表示文を持つファイルが 1 つある: `clinosim/modules/observation/reference_data/lab_panels.yaml` (英語の `display` を持つパネルコード 8 件。うち 6 件は `loinc_2_83_tx.json` の LOINC 2.83 の designation と一致)。
- `clinosim/` 配下にこれ以外の JSON ファイルはなく、`tests/` に FHIR CodeSystem リソースは git 管理されていない。

## 4. 所有者が公開しているライセンスページ

各行は 2026-11-28 に開いたページとその内容である。引用はそのまま。ページを読めなかった場合、またはこの内容のライセンスが書かれていなかった場合は「ライセンス未確認」とする。

| 用語体系 | 所有者 | 読んだページ (タイトル — URL) | 公表されているライセンス |
|---|---|---|---|
| ICD-10-CM | CMS / NCHS | "ICD-10 \| CMS" — https://www.cms.gov/medicare/coding-billing/icd-10-codes 、https://www.cdc.gov/nchs/icd/icd-10-cm/index.html (2026-12-15 に確認) | どちらのページにも、ファイルの著作権・ライセンス・利用条件の記載はない。読んだのは CDC の機関資料に関する記載 (CVX の行) のみ。**ライセンス未確認。** |
| ICD-10 (WHO) | World Health Organization | "International Statistical Classification of Diseases and Related Health Problems (ICD)" — https://www.who.int/standards/classifications/classification-of-diseases 、"Copyright, Licensing and Permissions" — https://www.who.int/about/policies/publishing/copyright 、"User Guide" — https://icd.who.int/browse10/Help/en | ICD のページがライセンスを示すのは ICD-11 のみ ("ICD-11 is distributed under Creative Commons Attribution-NoDerivs 3.0 IGO license.")。著作権ページには "Licensing of WHO Classifications" の節があり、ICD-11 について述べている。ICD-10 のライセンスの記載は見つからなかった。**ライセンス未確認。** |
| ICD-10 の日本語名称、薬価基準収載品目リスト | 厚生労働省 | 「利用規約・リンク・著作権等｜厚生労働省」 — https://www.mhlw.go.jp/chosakuken/index.html | 「公共データ利用規約（第1.0版）」（PDL1.0）。「権利表記の記載がない限り」適用される。2 つの Excel ファイルに独自の権利表記があるかは確認していない。 |
| LOINC | Regenstrief Institute | https://loinc.org/license/ と https://loinc.org/kb/license/ | 「LOINC Copyright Notice and License」(2026-12-15 に確認)。あらゆる目的での利用・複製・配布が無償で認められる。条件は、定型の告知、コードごとに LOINC の表示名を添えること、第三者の内容を持つコードの EXTERNAL_COPYRIGHT_NOTICE、翻訳前の Regenstrief への通知。告知と第三者の告知 22 件は [`NOTICE`](NOTICE) にある。 |
| SNOMED CT | SNOMED International | "Get SNOMED CT \| SNOMED International" — https://www.snomed.org/get-snomed | "Affiliate License Agreement" を挙げ、"SNOMED International does not charge for Affiliate Licensing or for use of SNOMED CT in Member countries." と記載。 |
| RxNorm、RxNav | U.S. National Library of Medicine | "RxNorm Terms of Service" — https://www.nlm.nih.gov/research/umls/rxnorm/docs/termsofservice.html 、"RxNav Terms of Service" — https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html (2026-12-15 に確認) | NLM は所定の表示を求め、再配布者にはデータを最新に保つか、最新でないことを明示するよう求めている。RxNav のページは表示文 "This product uses publicly available data from the U.S. National Library of Medicine (NLM)," を示す。文言は [`NOTICE`](NOTICE) にある。 |
| CPT | American Medical Association | https://www.ama-assn.org/practice-management/cpt/cpt-licensing | HTTP 403。**ライセンス未確認。** |
| CVX | CDC | "IIS: Current HL7 Standard Code Set" — https://www2a.cdc.gov/vaccines/IIS/IISStandards/vaccines.asp?rpt=cvx 、"Use of Agency Materials" — https://www.cdc.gov/other/agencymaterials.html (2026-12-15 に確認) | CVX のページに利用条件の文言はない。機関のページは、資料は "is not subject to copyright, is in the public domain, and may be freely used or reproduced" とし、条件を 3 つ挙げる (機関の明示、実質的な内容を変えないこと、機関のウェブサイトで無料で入手できる旨の記載)。[`NOTICE`](NOTICE) に出典表示とその記載がある。 |
| YJ コードと名称 (医薬品HOTコードマスター)、標準病名マスター | MEDIS-DC (一般財団法人医療情報システム開発センター) | 「医薬品HOTコードマスター」 — https://www2.medis.or.jp/hcode/ 、「MEDIS 標準マスター総合サイト」 — https://www.medis.or.jp/4_hyojyun/medis-master/riyou/index.html 、「ICD10対応標準病名マスター　トップページ」 — https://www2.medis.or.jp/stdcd/byomei/ | HOT のページには条件の記載がない。標準マスターのページは【標準マスターの使用について】の下に「どなたでも自由にダウンロードして使用できます。」「ただし、医療機関以外での使用若しくは配布目的で利用する場合は、「使用許諾申請書（pdf; 97KB）」を提出し、許可を得る必要があります。」「使用許諾を必要とするマスター種は次の通りです。」(続く一覧は「医薬品HOTコードマスター、病名マスター」で始まる)、「ダウンロードしたマスターを改変し配布する場合は、MEDIS-DCの標準マスターを利用したことを必ず明記してください。」と記載。ライセンス名の記載はない。 |
| 医科診療行為マスター | 社会保険診療報酬支払基金 (現 医療情報基盤・診療報酬審査支払機構) | https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html は「医科診療行為マスター｜医療情報基盤・診療報酬審査支払機構」 — https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html にリダイレクトされる | ページにマスターファイルの条件の記載はない。サイト全体の利用条件ページ (`/riyo.html`) は読んでいない。**ライセンス未確認。** |
| JLAC10 | 日本臨床検査医学会 (JSLM) | 「検査項目コード委員会」 — https://www.jslm.org/committees/code/ | 「JLAC10コードについては、従来どおりJLAC10コード表およびJLAC10適用細則に基づき、各利用主体における運用に応じてご利用ください。」ライセンス名の記載はない。**ライセンス未確認。** |
| JP Core、JP-CLINS、JP-eCheckup、jpfhir-terminology (JFAGY を含む) | 日本医療情報学会 (JAMI) FHIR 日本実装検討 WG | "HL7 FHIR Jp Core Implementation Guide(Jp Core実装ガイド)" — https://jpfhir.jp/fhir/core/ | "IG © 2022+ FHIR Japanese implementation research working group in Japan Association of Medical Informatics (JAMI)." そのページにライセンス名の記載はない。**ライセンス未確認。** 2026-12-12 に読んだパッケージの事実は [4.1 節](#41-2026-12-12-に読んだ-jami-の-fhir-パッケージ) に記す。 |
| HL7 Terminology (THO)、US Core | HL7 International | https://terminology.hl7.org/7.1.0/en/license.html 、https://hl7.org/fhir/R4/license.html 、https://hl7.org/fhir/us/core/STU9/ (2026-12-15 に確認) | "This content is made widely and freely available for unrestricted use, and at no cost"。FHIR 仕様は Creative Commons "No Rights Reserved"。第三者の知的財産は対象外。 |
| UCUM | Regenstrief Institute (UCUM Organization) | "UCUM / License" — https://ucum.org/license (2026-12-15 に確認) | "UCUM Copyright Notice and License" "Version 1.2, December 2026"。成果物の全体を複製・配布する場合は、通知とライセンス本文または URL を付ける。通知と URL は [`NOTICE`](NOTICE) にある。 |
| DICOM | NEMA | "Current Edition" — https://www.dicomstandard.org/current | 規格は "copyright owned by the National Electrical Manufacturers Association" と記載。ライセンス名の記載はない。**ライセンス未確認。** |
| JIS X 0401 | JISC | 読んでいない (JISC のページは 404 と 502) | **ライセンス未確認。** |

tx.fhir.org、RxNav、`fhir.tx.support.r4` パッケージは入手経路として使ったが、それ自体の条件は読んでいない。

### 4.1 2026-12-12 に読んだ JAMI の FHIR パッケージ

JP-CLINS、jpfhir-terminology、JP Core、JP-eCheckup のパッケージは同梱しない。利用者が取得する。パッケージの URL とチェックサムは [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) にある。以下は 2026-12-12 にパッケージをダウンロードし、IG ページを開いて読んだ事実である。

| 項目 | 読んだ内容 |
|---|---|
| JP-CLINS 1.13.0、jpfhir-terminology 2.2606.0、JP Core 1.1.2-clins、JP-eCheckup 1.7.0 の `package.json` | `license: CC0-1.0` |
| JP-CLINS IG ページ <https://jpfhir.jp/fhir/clins/igv1.13.0/> とその ValueSet / StructureDefinition リソースの copyright | 「（一社）日本医療情報学会. CC BY-ND 4.0」 |
| JP-eCheckup リソースの copyright | 「（一社）日本HL7協会、（一社）日本医療情報学会. CC(Creative Commons) BY-ND 4.0」 |
| jpfhir-terminology リソースの copyright | 第三者の著作権が混在 (MEDIS-DC、JLAC10 / JSLM、LOINC、UCUM、JAHIS、HL7 Japan ほか) |
| JP Core 1.2.0 | `package.json` に license フィールドなし。IG ページ <https://jpfhir.jp/fhir/core/1.2.0/> にライセンス名の記載なし |

`package.json` の値 (CC0-1.0) とリソースの copyright (CC BY-ND 4.0) は食い違う。どちらも読んだとおりに記録しており、この文書は法的な結論を出さない。

**適用している取り扱い** (メンテナーの判断。JAMI への問い合わせはしていない): より厳しい読み方である CC BY-ND 4.0 として扱う。パッケージは同梱しない。そこから抜き出した display は改変せず原文のまま保持する (ガードテスト `tests/unit/codes/test_display_provenance_4818.py` が、JAMI の display をインストール済みのパッケージと比較する)。clinosim が別の表現を必要とする場合は、改変した JAMI の display ではなく clinosim 自身の文言を使う。[`NOTICE`](NOTICE) に「（一社）日本医療情報学会. CC BY-ND 4.0」、JP-eCheckup には「（一社）日本HL7協会、（一社）日本医療情報学会. CC BY-ND 4.0」の表示を載せる。マニフェストでは `license.handled_as` に記録する。

この文書に出るすべての出典の版は [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml) に 1 か所だけ記し、これを版の正本とする ([仕様](docs/design-guides/terminology-sources-spec.ja.md))。`tests/unit/codes/test_terminology_sources_4813.py` が全レジストリファイルとスナップショットをこれと照合する。

### 4.2 統計・氏名・その他の同梱ソース (2026-12-15 に確認)

これらは `sources.yaml` にないか、条件なしで載っているソースである。[`NOTICE`](NOTICE) の各項目に、所有者、読んだページ、所有者が求める表示を記す。文面は [`clinosim/codes/third_party_notices.yaml`](clinosim/codes/third_party_notices.yaml) に 1 か所だけ書き、`tests/unit/codes/test_third_party_notices_4933.py` が `NOTICE` と一字一句同じであること、`sources.yaml` の全ソースに項目があることを検査する。

| ソース | 所有者 | 所有者の記載 (読んだページ) |
|---|---|---|
| CDC / NCHS の統計、CDC の人種・民族コード、HSLOC | CDC、NCHS、NHSN | 機関資料の一般規定: 機関の明示、実質的な内容を変えないこと、機関のウェブサイトで無料で入手できる旨の記載。コードセットのページに利用条件の文言はない。 |
| 厚生労働省・e-Stat の統計、薬価基準収載品目リスト、標準的な質問票、介護保険の区分、PMDA 添付文書の用量 | 厚生労働省、総務省統計局、PMDA | 政府標準利用規約 / 公共データ利用規約 (PDL1.0): 出典と、加工したこととその主体の記載。`NOTICE` の記載は、加工の主体を clinosim contributors とする。 |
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

## 5. メンテナーへの未決事項

各項目は、それを提起する事実を挙げる。判断のための一覧であり、ここでは答えない。

1. **完全版の YJ CodeSystem。** Issue #4026 まで、リポジトリは MEDIS 医薬品HOTコードマスターから作った完全なコード体系 `JP_MedicationCodeYJ_CS_full.json` (23,923 概念、`content` `complete`) を同梱し、実行時に読んでいた。その `copyright` フィールドは "MEDIS-DC retains ownership; clinosim redistributes for FHIR terminology resolution alongside the upstream tx-server fragment. Contact hot@medis.or.jp for licensing questions." と書いていた。このファイルはソースツリーにも、そこから作るパッケージにもない。`yj_medis_hot_used.json` が `yj.yaml` の 272 コード (いずれも完全版に載っていた) を、`yj.yaml` がすでに持っていた名称とともに収める。完全版のファイルは git の履歴と、その変更より前に作られたパッケージには残っている。MEDIS 標準マスターのページには 4 章に引用した使用許諾申請書と、それが必要なマスター種についての文がある。リポジトリには申請や許諾の記録がない。残る問いは、同梱している YJ コードと名称、および履歴と以前のパッケージにあるファイルについて、何らかの対応が要るかどうかである。
2. **その他の MEDIS 由来の名称。** `yj_medis_hot_20261031.json` (販売名 373 件)、`yj.yaml` の `ja` (販売名 377 件。`yj_medis_hot_used.json` にも同じ名称がある)、`medis-disease-keyno.yaml` (病名 2 件) は MEDIS マスターの文言を複製している。MEDIS のページには「ダウンロードしたマスターを改変し配布する場合は、MEDIS-DCの標準マスターを利用したことを必ず明記してください。」(4 章) という文がある。[`NOTICE`](NOTICE) に MEDIS-DC 標準マスターの利用の明記を載せた (Issue #4027。問い 8 を参照)。 `yj_strengths.yaml` (Issue #4297) は同じマスターから 218 製品の YJ コードと錠剤・カプセル 1 個あたりの規格を複製し、うち 102 製品の販売名は上記のファイルにある。出典と版は 2 章の表にある。ここに引用した MEDIS の文は MEDIS-DC 標準マスターを利用したことの明記を求めている。この文書は事実を記録するもので、ライセンスの状態は主張しない。
3. **CPT の descriptor。** `cpt.yaml` は英語ラベル付きの CPT コード 95 件を同梱する。ヘッダーは CPT を "proprietary (AMA license)" と書く。AMA のライセンスページは読めなかった。ラベルが AMA の descriptor の文言かどうかは記録がない。
4. **SNOMED CT の文言。** 328 + 12 概念 (`snomed_ct_tx.json` と `snomed_allergy_tx.json`) を preferred term、synonym、fully specified name とともに同梱し、`snomed-ct.yaml` は 329 件の英語の語を持つ (うち 303408005 は International Edition に存在しない)。版ごとの内訳は概念単位では記録されていない: スナップショットの注記は 5 件の Issue の追加分に 20260701 を記しているが、#4829 の 13 概念には版の記載が無いため、基準版 20250201 と後の版 20260701 のみを述べ、件数は述べない。SNOMED のページは Affiliate License を挙げ、Member countries に言及している。パッケージは国の制限なく PyPI と GitHub で配布されている。
5. **LOINC の文言。** LONG_COMMON_NAME、SHORTNAME、その他の designation 付きの 427 コードを同梱している (レジストリ `loinc.yaml` とスナップショットは同じ 427 コード)。ライセンスページは 2026-12-15 に読み、その告知を [`NOTICE`](NOTICE) に載せた。レジストリは英語のみである。LOINC コードの横に出す日本語は、clinosim 自身の概念に対する clinosim 自身の表現 (`clinosim-observation-label.yaml`、clinosim の概念キーで引く) であり、LOINC の名称の翻訳ではない。第三者の著作権告知を持つ 22 コード (Braden、Barthel、PHQ-9 とその項目、GAD-7 ほか) の日本語は、clinosim が付けた尺度や合計点の短い名前か、「PHQ-9 項目1」のような番号つきの項目ラベルだけである。項目や選択肢の文言は日本語にせず、Braden の下位項目は英語の LOINC 名を表示する。社会的ニーズや障害の質問票の質問コードと選択肢コードには、LOINC の文言の訳ではなく短い概念ラベルを付けた。LOINC の内容を翻訳していないため、Regenstrief への通知はしていない。
6. **WHO ICD-10 の内容。** `icd10_who_tx.json` は、出典が `complete` とされたパッケージから 427 コードの display、definition、inclusion の文言を複製している。読んだ WHO のページに ICD-10 のライセンスの記載は見つからなかった。
7. **ライセンス名が示されていない日本のマスター。** 医科診療行為マスターの名称 (149)、JLAC10 マスターの名称 (53)、JAMI の CodeSystem の display (2 章) を同梱している。読んだページにライセンス名はない。
8. **帰属表示の文言。** [`NOTICE`](NOTICE) (Issue #4027) が用語体系ごとに所有者、同梱している版、所有者のページを挙げ、2026-11-28 にそのページで読んだ記述を引用し、読めなかったページは未確認と示す。4 章に引用した MEDIS の文に応えて clinosim のために書いた MEDIS-DC 標準マスターの利用の明記と、RxNorm Terms of Service のページが求める文を載せている。sdist は `NOTICE` とこのファイルを含む。この文言が各所有者にとって十分かどうかは未決。
9. **版のメタデータ。** Issue #4027 以降、スナップショットのあるコードファイルの `metadata.version` は、そのスナップショットが記録する版と一致する: `loinc.yaml` 2.83、`snomed-ct.yaml` 2025-02-01、`icd-10-cm.yaml` FY2027、`rxnorm.yaml` RxNav 2026-12-07 (読んだ日。RxNav のスナップショットには RxNorm のリリースの記録がない)、`yj.yaml` 2026-10-31、`k-codes.yaml` 2026-10-13、`jlac10.yaml` 137 (`tests/unit/codes/test_code_file_versions_4027.py`)。スナップショットのない `cpt.yaml` は `2024` のまま、`icd-10.yaml` は `WHO 2019` で、そのパッケージのスナップショット (`fhir.tx.support.r4 0.37.0`) はこれを版として示していない。

## 6. コントリビューター向けの規則

コードやコード体系の文言を追加・変更するプルリクエストでは ([`docs/design-guides/code-mapping-and-localization-spec.ja.md`](docs/design-guides/code-mapping-and-localization-spec.ja.md) §8 にも記載):

- 出典 (組織、版またはバージョン、コードと文言を取得したファイルまたはサービス) と、出典が公表しているライセンスの名称と URL を書き、ライセンスを確認できていない出典はその旨を明記する。
- ライセンスを確認していない出典の記述文 (表示名、同義語、定義) は貼り付けない。
- 新しいスナップショット、コード体系、出典はこのファイル (英語版と日本語版) に件数とともに記録する。

## 7. 既存の文書がコントリビューターに伝えていることと、足りないこと

記載されていること:

- [`AGENTS.md`](AGENTS.md) (英語) の "Adding a new code": `clinosim/codes/data/<system>.yaml` を編集する、公式の英語記述の `en` フィールドが必須、出典は権威あるもの "(CMS, NLM, AMA, WHO, JCCLS, MHLW)"。"Diagnosis code coverage" は NLM ICD-10-CM API と WHO ICD-10 ブラウザーを挙げる。
- [`docs/design-guides/code-mapping-and-localization-spec.ja.md`](docs/design-guides/code-mapping-and-localization-spec.ja.md) §8: 体系ごとの照合先の表、コードの登録、スナップショットの更新、対応表の追加、網羅テストの実行。
- [`clinosim/codes/authoritative/README.ja.md`](clinosim/codes/authoritative/README.ja.md): スナップショットごとの出典と取得日、照合の意味、更新手順。
- [`docs/design-guides/code-display-authoritative-sync.ja.md`](docs/design-guides/code-display-authoritative-sync.ja.md): 表示名照合の仕組み。

足りないこと:

- この変更までは、出典のライセンスを求める文書も、何を複製してよいか (コード、表示名、完全なコード体系) を述べる文書もなかった。
- 照合先の一覧が食い違う: `clinosim/codes/README.ja.md` は JLAC10 の出典を JCCLS とし、`AGENTS.md` も照合先に JCCLS を挙げるが、JLAC10 のデータファイルと仕様は JSLM としている。`AGENTS.md` の "Adding a new code" の一覧には、データファイルが挙げる Regenstrief、SNOMED International、MEDIS、CDC、JSLM がない (同ファイルの "Code systems and locale data" の項目は Regenstrief を加えている)。
- `clinosim/codes/authoritative/README.ja.md` の更新手順はリポジトリ外のチェックアウト `../fhir-jp-validator/tx-server-build/` から始まり、抽出スクリプトを「TBD」としている。実際には 3 本 (LOINC 用、`scripts/refresh_authoritative_yj.py`、`scripts/refresh_authoritative_yj_used.py`) があり、他のスナップショットにはなかった。Issue #4817 で LOINC 用スクリプトを `scripts/refresh_authoritative_tx.py` (tx.fhir.org から SNOMED CT と LOINC) に置き換え、更新スクリプトまたは手作業の手順をすべてマニフェストに記録した。
- スナップショットの `metadata` は同じ事実に別のキーを使う (`source` / `source_package`、`fetched` / `fetched_at` / `extracted_at` / `retrieved`)。新しいスナップショットの来歴フィールドを定める文書はない。
- `clinosim/codes/README.ja.md` の「ライセンスと出典」の一覧は、根拠のページを示さずにライセンス条件を書いていた。現在はこのファイルを指している。
