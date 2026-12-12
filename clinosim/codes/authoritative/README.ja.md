# 権威コードシステム snapshot

各スナップショットとレジストリファイルの版は [`../sources.yaml`](../sources.yaml) に 1 か所だけ列挙している ([仕様](../../../docs/design-guides/terminology-sources-spec.ja.md))。以下の表は説明であり、版の正本ではない。

権威コードシステム display の機械可読 snapshot。
`clinosim/codes/data/*.yaml` を元の terminology ソースに対して検証
するために使用。これらは **検証リファレンス** であり、source of
truth ではない — clinosim が emit する内容の source of truth は
`clinosim/codes/data/*.yaml` に留まり、これは小さな意図的な臨床
override を許容する (下の allowlist に登録)。

同伴ドキュメント: [`docs/design-guides/code-display-authoritative-sync.ja.md`](../../../docs/design-guides/code-display-authoritative-sync.ja.md)。

どの表示文がどのスナップショットと一致し、どれが clinosim 自身の文言か、名指しの出典のものかは、レジストリファイルと言語ごとに [`../display_provenance.yaml`](../display_provenance.yaml) に記録している (仕様 §8a)。`tests/unit/codes/test_display_provenance_4818.py` がこれらのファイルと突き合わせるので、レジストリのコードを持たないスナップショットはそこで見つかる。

## ファイル

| File | Source | Fetched | Notes |
| --- | --- | --- | --- |
| `yj_tx_fragment.json` | `jpfhir-terminology 2.2606.0` / `CodeSystem-jp-medicationcodeyj-cs.json` (`http://capstandard.jp/iyaku.info/CodeSystem/YJ-code`) | 2026-07-19 | Fragment (tx-server 上 2000 concept)、clinosim が現在 emit する 9 コードにフィルタ。 |
| `loinc_2_83_tx.json` | tx.fhir.org が提供する LOINC 2.83 (`$lookup`: display と designation) | 2026-11-10 | `loinc.yaml` のコードと `display` (LONG_COMMON_NAME)、`short_display` (SHORTNAME)、その他の英語 designation、`status`。`en` はこのいずれかと一致しなければならない。FHIR validator は臨床略記を拒否する (Issue #3127、2.82 抽出を置換)。 |
| `icd10cm_2027_cms.json` | CMS ICD-10-CM FY2027 code descriptions (tabular order、`https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip` の `icd10cm_order_2027.txt`) | 2026-11-10 | `icd-10-cm.yaml` のコードと CMS の long description。`en` はこれと一致しなければならない (Issue #3127)。 |
| `snomed_ct_tx.json` | tx.fhir.org の SNOMED CT International Edition 2025-02-01 (`$lookup`) | 2026-11-10 | `snomed-ct.yaml` のコードと preferred term・synonym・FSN。`en` はこのいずれかと一致しなければならない (Issue #3127)。 |
| `icd10_who_tx.json` | `fhir.tx.support.r4 0.37.0` / `CodeSystem-icd-10.json` (`http://hl7.org/fhir/sid/icd-10`、content `complete`) | 2026-07-19 | clinosim が emit する WHO ICD-10 コード (`metadata.clinosim_codes_missing_from_source` に upstream 不在の参照コード数を記録)。 |
| `icd10_mhlw_2013_ja.json` | 厚労省 基本分類表 (ICD-10 2013年版準拠)、`https://www.mhlw.go.jp/toukei/sippei/xls/kihon2013.xlsx` (シート 基本分類表データ) | 2026-11-01 | `icd-10.yaml` の ICD-10 コードの公式日本語名。`ja` はこれと完全一致する (Issue #2360)。 |
| `shinryo_koui_ssk_20261013_ja.json` | 社会保険診療報酬支払基金 基本マスター 医科診療行為マスター (`s_ALL20261013.csv`)、`https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html` | 2026-11-01 | `k-codes.yaml` 登録コードのマスター名称 (点数表区分番号または区分番号-枝番で引く)。`ja` はそのいずれか、または名称が始まる区分名と一致する (Issue #2340)。 |
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 2026-12-12 (RxNav データ 2026-12-07) | clinosim 同梱の全 RxCUI (`rxnorm.yaml` / `drugs.yaml` / US 薬剤マッピング) の status / name / term type。`tests/unit/codes/test_rxnorm_codes_name_their_drug.py` がオフラインで読む。 |
| `yj_mhlw_snapshot.json` | 厚労省 薬価基準収載品目リスト及び後発医薬品に関する情報 (令和8年6月12日適用)、`https://www.mhlw.go.jp/topics/2026/04/xls/tp20260612-01_05.xlsx` | 2026-10-31 (2026-12-02 に同じリストを再取得して 1 コード追加、Issue #4426) | 薬剤カタログ (`drugs.yaml` の `codes.yj`) の YJ コードに対する厚労省の成分名・品名。JP 薬剤コードテスト (例: `tests/unit/codes/test_jp_yj_class_codes_name_their_drug.py`) がオフラインで読む (Issue #2347)。統一名収載の品目は MEDIS の製品コードをキーにし、リスト上のコードを `mhlw_code` に記録 (Issue #3013)。 |
| `yj_medis_hot_used.json` | MEDIS-DC 医薬品HOTコードマスター `MEDIS20261031.TXT` (版 `2026.10.31`)、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip`。`scripts/refresh_authoritative_yj_used.py` が書き出す (Issue #4426。以前は版 2026.8.31 を記録し、当初は同梱していた YJ CodeSystem 全体 `JP_MedicationCodeYJ_CS_full.json` (Issue #4026 で削除) から抽出) | 2026-12-02 | clinosim が使う YJ コード: `yj.yaml` の 377 コードと、`yj.yaml` が収める `ja` 名 (マスターの他の文字列は含まない)。実行時に `clinosim.codes.yj.is_verified_yj` が読む (YJ スライスか eCS `nocoded` か)。カタログまたはレジストリのコードが欠けると `tests/unit/codes/test_yj_used_subset_4026.py` が失敗する。下の「新しい YJ コードの照合」を参照。 |
| `yj_medis_hot_20261031.json` | MEDIS-DC 医薬品HOTコードマスター (2026-10-31)、`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` (`MEDIS20261031.TXT`)、および jpfhir-terminology 2.2606.0 の YJ CodeSystem fragment | 2026-11-10 (2026-12-02 に同じアーカイブを再取得して 1 コード追加、Issue #4426) | `yj.yaml` の YJ コードと販売名。`yj.yaml` の各コードの `ja` はこのいずれかと一致しなければならない (`tests/unit/codes/test_display_matches_authoritative.py`、Issue #3127)。 |
| `snomed_allergy_tx.json` | tx.fhir.org R4 `CodeSystem/$lookup`、SNOMED CT International Edition 2025-02-01 | 2026-11-10 | `allergens.yaml` のアレルゲン物質・アレルギー歴なし・反応 manifestation コード (display、FSN、`inactive`)。`tests/unit/modules/allergy/test_allergen_codes_3128.py` がオフラインで参照 (Issue #3128)。 |
| `jfagy_jpfhir_terminology.json` | `jpfhir-terminology 2.2606.0` (`JP_AllergyIntolerance_VS` の JFAGY アレルゲン CodeSystem。医薬品 CodeSystem は fragment) | 2026-11-10 | JP AllergyIntolerance が emit する JFAGY コード (`allergens.yaml` `country_codes.JP`) と、各 `ja` が一致すべき CodeSystem display (Issue #3128)。 |
| `jlac10_jslm_137.json` | 日本臨床検査医学会 検査項目コード委員会「JLAC10コード表_臨床検査」v137 (2026-06)、`https://www.jslm.org/committees/code/137jlac10_1.xlsx` (シート 分析物コード) | 2026-11-10 | `jlac10.yaml` に登録した分析物コードと、マスターの分析物名・略称・英名。`tests/unit/codes/test_jlac10_master_3164.py` がオフラインで参照 (Issue #3164)。 |

snapshot の件数は clinosim の emit 範囲に合わせて増えるため上表には
記載しません。件数は `len(json.load(open(path))["concept"])` で数えて
ください。

後続 snapshot (SNOMED / MEDIS / BCP-47 etc.) は
design guide で追跡され、各 Chain がフレームワークに移行するたびに
後続 PR で landing する。

## 新しい YJ コードの照合

clinosim が emit する YJ コードは MEDIS 医薬品HOTコードマスターに載っていな
ければならない。載っていないコードは JP-CLINS eCS の `nocoded` スライスで
出力される。マスターは同梱しない。コードを追加する手順:

1. MEDIS のダウンロードページ (`https://www2.medis.or.jp/hcode/`、アーカイブ
   `h<YYYYMMDD>.zip`) から最新のマスターを取得し、`MEDIS<YYYYMMDD>.TXT` を
   取り出す。
2. `個別医薬品コード` 列でコードを探し、同じ行で薬剤カタログが意図する製品
   (剤形と規格) であることを確かめる。
3. コードを `clinosim/codes/data/yj.yaml` に (薬が使う場合は `drugs.yaml` の
   `codes.yj` にも) 追加し、
   `python scripts/refresh_authoritative_yj_used.py --source h<YYYYMMDD>/MEDIS<YYYYMMDD>.TXT --fetched <YYYY-MM-DD>`
   を実行する。マスターの版と取得日を記録した `yj_medis_hot_used.json` を書き
   出し、`yj.yaml` のコードが 1 つでもマスターになければ書き出さずに止まる。
4. 版と取得日を上の表と
   [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../../THIRD_PARTY_TERMINOLOGIES.ja.md)
   に記録する。

カタログの薬の錠剤・カプセルの他の規格 (`codes/data/yj_strengths.yaml`、Issue #4297) は手で足さない。
`scripts/refresh_yj_strengths.py` が 2026.8.31 と 2026.10.31 のマスターを読み、両方に同じ名前で載っている製品を採り、
そのコードを `yj.yaml`、`yj_medis_hot_used.json`、`yj_medis_hot_20261031.json` に追加する。

## Content mode: `fragment`

各 snapshot はソース CodeSystem の `content` セマンティクスを継承。
`content == "fragment"` の場合、snapshot に無いコードでもソース
terminology 上では **valid でありうる** — tx-server の partial リス
ティングが単にそれを持たないだけ。cross-check テストは欠落コードを
*検証不能* (SKIP) として扱い、*invalid* (FAIL) とはしない。
`metadata.clinosim_codes_missing_from_fragment` フィールドが fragment
の外にある clinosim コードを正確に記録し、将来の snapshot refresh で
fetch を広げるかを判断できるようにする。

## Cross-check セマンティクス

権威 snapshot にエントリを持つ全 `(system, code)` ペアについて、
cross-check テストは clinosim-curated display が以下のいずれかに一致
することを assert:

- 権威 `display` (preferred term)、または
- 権威 `designation[].value` エントリのいずれか (synonym)、または
- ドキュメント化された臨床根拠を持つ override allowlist のエントリ。

Drift (curated display ≠ 権威 かつ allowlist に無し) は CI fail。
これは silent-no-op 防御の 5 層目。

## Refresh workflow

1. `../sources.yaml` の該当ソースの版 (edition) を変更。
2. `clinosim terminology refresh <source id>` を実行 (先に `--dry-run`)。SNOMED CT と
   LOINC は `scripts/refresh_authoritative_tx.py` が tx.fhir.org から、RxNorm は
   `scripts/refresh_rxnorm_scd.py` が、MEDIS の YJ サブセットは
   `scripts/refresh_authoritative_yj_used.py` が作り直す (「新しい YJ コードの照合」を参照)。
   スクリプトの無いソースは手作業の手順 (マニフェストの `refresh_procedure`) を表示する。
3. snapshot ファイルの diff を検査。
4. 変更エントリごと:
   - Now 一致 → curated データが既に正しく、clinosim 変更不要。
   - Now 一致、curated が古い → `clinosim/codes/data/*.yaml` を更新。
   - 意図的な divergence (臨床略記 override) → 臨床根拠付きで
     allowlist に追加。
5. PR: snapshot diff + allowlist / YAML 編集 + cross-check テスト
   refresh。

## ここに **属さない** もの

- 完全な CodeSystem 定義 (structure、filter、hierarchy) — これらは
  clinosim ではなく tx-server に存在。
- 権威ソースが持たない locale 翻訳 — これらは
  `clinosim/codes/data/*.yaml` の `ja` / 他言語キー下に存在し、
  clinosim-curated と見なされる (上流に対する検証不可)。
- clinosim が決して emit しないコード — fragment は shipped snapshot
  を小さく保つため clinosim の emit surface に意図的にスコープ限定。
