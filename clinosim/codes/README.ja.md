# `clinosim.codes` — 臨床コードシステム

## 目的

clinosim における **臨床コードシステムの単一情報源** を提供します。

CIF (Clinosim Intermediate Format) はコードのみを保持し、表示テキス
トは出力時に本モジュールで解決します。これにより:

- 1 コード = 1 エントリ + 多言語表示属性 (英語 / 日本語 / …)
- FHIR / HL7 v2 / CDA / CSV 出力形式が同一の terminology 源を参照
- 翻訳ドリフトを構造的に防止
- 国際標準 (locale 非依存) と culture 依存データ (`clinosim/locale/`)
  の分離を担保

## スコープ

- **In scope**: clinosim が出力する全臨床コードシステムの統一 lookup、
  多言語表示解決、canonical FHIR system-URI マッピング
  (`_BUILTIN_URIS` に 110 URI 登録)、curated コードデータ YAML、
  Encounter リソース向け HL7 v2/v3 語彙 StrEnum、再現性のために
  キャプチャした authoritative-source JSON 断片 (`authoritative/`)。
- **Out of scope**: locale-scoped データ (氏名 / 住所 / フォーマット
  規則 — `clinosim/locale/`)、疾患 / 観察 / 薬剤コンテンツ
  (`clinosim/modules/*/`)、CIF データスキーマ自体 (`clinosim/types/`)。

## 公開 API

`clinosim.codes.__all__` は 18 名:

```python
from clinosim.codes import (
    # loader.py — レジストリ lookup
    lookup,                        # (system, code, lang="en") -> str  (None を返さずコード自身へフォールバック)
    display,                       # (system, code, lang="en") -> str | None  (未登録なら None)
    code_exists,                   # (system, code, *, exact=False) -> bool
    code_system,                   # (system_key) -> CodeSystem | None
    system_keys,                   # () -> tuple[str, ...]
    get_system_uri,                # (system) -> str
    system_key_for_uri,            # (uri) -> str | None  (get_system_uri の逆引き)
    system_key_for,                # (kind, country) -> str  (例: ("diagnosis","JP")→"icd-10-mhlw")
    load_slug_to_code,                # (system_key) -> dict[str, str]  (yaml の `slug_to_code:` ブロック)
    slug_sex_to_code,              # (system_key) -> dict[str, dict[str, str]]  (yaml の `slug_sex_to_code:` ブロック: slug -> 性別 -> コード)
    withholds_coding_display,      # (system_key_or_uri) -> bool  (そのシステムの Coding に `display` を付けないとき True。例: CPT)
    data_table,                    # (name) -> dict  (codes/data/<name>.yaml のコピー)
    is_english_only_system,        # (system_key_or_uri) -> bool
    ENGLISH_ONLY_SYSTEM_PREFIXES,  # 英語のみの CodeSystem の URI プレフィックス tuple
    CodeSystem,                    # dataclass: key / name / uri / version / codes / siblings
    # jlac10.py — JP 検査コード
    jlac10_display,                # (code, lang) -> str | None
    jp_clins_lab_system,           # (kind) -> str  (JP 検査 CodeSystem URI)
    # valuesets.py
    has_icd_prefix,                # (chronic_items, prefixes) -> bool
)
```

システム別アクセサモジュール (`bcp47` / `drugs` / `icd10` / `loinc` /
`medis` / `prefectures` / `procedures` / `snomed` / `snomed_concepts` /
`ucum` / `yj` / `valuesets` の残り) はモジュールパスで import する
(例: `from clinosim.codes.drugs import resolve_drug`)。

投与経路の語彙と YAML の route 値を load 時に検証する関数 (Issue #4008) は
`clinosim.codes.route` から import できる:

```python
from clinosim.codes.route import (
    ROUTE_SNOMED,                  # 正準 route トークン -> {code, display} (data/snomed-maps.yaml の `route` から構築)
    ROUTE_ALIASES,                 # 作者略称 -> 正準 ROUTE_SNOMED キー (INH, INHALATION, NEB)
    ROUTE_TEXT_ONLY_BY_DESIGN,     # 既知だが text のみで出す route の frozenset
    KNOWN_ROUTE_VOCABULARY,        # frozenset: 上の 3 つの和集合
    iter_route_values,             # (data) -> Iterator[str]  入れ子 YAML の全 `route:` 文字列
    validate_yaml_route_value,     # (raw_route, source) -> None  未知の route で ValueError
)
```

Encounter リソース向け HL7 語彙 StrEnum (Issue #562) —
`clinosim.codes.hl7_encounter` から import:

```python
from clinosim.codes.hl7_encounter import (
    AdmitSource,          # http://terminology.hl7.org/CodeSystem/admit-source
    DischargeDisposition, # http://terminology.hl7.org/CodeSystem/discharge-disposition
    ActPriority,          # http://terminology.hl7.org/CodeSystem/v3-ActPriority
)
```

`StrEnum` は `str` を継承するので、
`encounter.admit_source = AdmitSource.EMD` はリファクタ前の `str`
型と wire 互換 (`== "emd"` 比較も継続動作)。周産期の新生児 Patient
チェーン向けに `AdmitSource.BORN` (= `"born"`) を追加済 — 新生児の
Encounter が本値と `admit_source_encounter_id` (母親の分娩 Encounter を
指す) を保持し、FHIR 側では `Encounter.partOf` に emit されます。

## 決定性

該当なし — 本パッケージは純粋な lookup。`_load_system` は
`@functools.cache` 装飾済で、あるシステムキーは呼び出し毎に同一
`CodeSystem` インスタンスに解決。同一の YAML on-disk が与えられれば、
同じ `(system, code, lang)` 3 つ組は常に同じ文字列に解決します。

## 依存

- `clinosim.datafiles` (`load_data_yaml` / `data_metadata`) — YAML
  ロード用 (内部で `pyyaml`)。
- `clinosim.countries` (`normalize_lang` / `lang_for`) — 言語キー正規化。
- `clinosim.locale.localized` (`localized`) — `drugs.py` /
  `procedures.py` の多言語名フォールバック (関数内で遅延 import)。
- 標準ライブラリ `pathlib` / `functools` / `dataclasses` / `enum` /
  `json` / `re` / `copy`。

## 定数と設定

- **`_DATA_DIR`** = `Path(__file__).parent / "data"` — per-system
  YAML ファイル配置場所。
- **`_BUILTIN_URIS`** — clinosim が出力する全コードシステムの
  short-key → canonical URI マッピング (110: ICD variants / LOINC /
  SNOMED CT / RxNorm / JLAC10 / YJ / HOT7/9/13 / K-codes / JP-Core
  NamingSystem / HL7 v2/v3/FHIR terminology CodeSystem / JP-CLINS eCS
  Nocoded / gap-fill 用の clinosim-owned CodeSystem — URI ごとの
  根拠は `loader.py` のブロックレベルコメント参照)。
- **`_SYSTEM_DATA_ALIASES`** — Issue #350 メカニズム。同一コードデータ
  を共有するが distinct な canonical URI を必要とする 2 キー用
  (具体例: `icd-10-mhlw` は `icd-10` コードデータへ alias + JP
  MHLW-2013 registry URI)。
- **言語フォールバックチェーン** — 要求 lang → `en` → 最初に利用
  可能な言語 → コード自身。
- **コード lookup フォールバックチェーン** — 完全一致 → 基底コード
  (末尾サブコード除去) → サブコードプレフィックススキャン → コード
  自身。

## ディレクトリ構成

```
clinosim/codes/
  __init__.py                     公開 API (18 export)
  loader.py                       CodeSystem dataclass、lookup / display /
                                  code_exists / code_system / system_keys /
                                  get_system_uri / system_key_for(_uri) /
                                  load_slug_to_code / data_table、
                                  _BUILTIN_URIS、_SYSTEM_DATA_ALIASES
  valuesets.py                    判断ロジック用の共有 value set
                                  (コード群)、has_icd_prefix
  hl7_encounter.py                AdmitSource / DischargeDisposition /
                                  ActPriority StrEnum
  drugs.py                        薬剤 identity カタログローダー
                                  (data/drugs.yaml。resolve_drug /
                                  all_drug_ids)
  bcp47.py                        BCP 47 言語タグ表示
  icd10.py                        ICD-10 表示、病名短縮名、MEDIS
                                  クロスウォーク
  jlac10.py                       JLAC10 / JP-CLINS 検査アクセサ
  loinc.py                        LOINC 表示と coding。英語名と第三者の告知は、同梱した LOINC リリースファイルから読む
  medis.py                        MEDIS 標準病名マスター 病名管理番号
  icd10_text.py                   利用者が取得した権利者のファイルから ICD-10 の名称を解決する
  mhlw_price_list.py              同梱の薬価基準収載品目リストから YJ 医薬品の日本語名と規格を読む
  ssk.py                          利用者が取得した医科診療行為マスターから診療報酬コードの名称を読む
  prefectures.py                  JIS X 0401 都道府県コード
  route.py                        投与経路の語彙と YAML route 値の検証
  procedures.py                   処置コードと名称
  snomed.py                       SNOMED CT 表示と内部キー map
  snomed_concepts.py              名前付き SNOMED CT 概念定数
  snomed_gps.py                   SNOMED CT の米国向け表示文: 同梱の Global Patient Set、利用者の内容を優先
  cvx.py                          CVX の英語名: 同梱した CDC ファイルの Short Description
  icd10cm.py                      ICD-10-CM の英語名: 同梱した CDC リリース zip の long description
  us_core_package.py              US Core のプロファイルのアドレスとカテゴリの表示: 同梱パッケージから読む
  upstream.py                     上流ファイルを公開されたまま読む共有のキャッシュ付きローダー (docs/design-guides/upstream-files-spec.ja.md)
  upstream/                       無変更で同梱する上流ファイル (SNOMED CT Global Patient Set の zip、CDC の CVX ファイル、CDC の ICD-10-CM リリース zip、US Core パッケージ、LOINC のリリースファイル 3 つとライセンス文)
  tho.py                          HL7 が所有する CodeSystem の英語表示。同梱した HL7 のファイルから読む
  concept_labels.py               検査・測定・文書・スクリーニング項目に対する clinosim 独自の日本語表記
  snomed_content.py               利用者が使ってよい内容から SNOMED CT の preferred term を取り込む (`clinosim terminology fetch snomed-ct`)
  sources.py / sources.yaml       外部の用語集の一覧: 提供元、対象国、版、ライセンス、帰属表示
  fetched.py / fetched_*.yaml     取得が必要なソース: 導入済みか、ライセンス承諾、ローカルキャッシュのテキスト
  terminology_cache.py            外部の用語パッケージの検索とダウンロード
  refresh.py                      同梱ソースの更新方法 (`clinosim terminology refresh`)
  update_check.py / update_watch.py  提供元が新しい版を公開したかの確認と、週次の監視が起票する Issue
  notices.py / third_party_notices.yaml  生成した各出力ディレクトリに書く第三者表示
  provenance.py / display_provenance.yaml  各レジストリの表示文の出どころと、その主張の検査
  ucum.py                         FHIR Quantity 用 UCUM 単位
  yj.py                           YJ / HOT の JP 薬剤コード形式と
                                  MEDIS マスターで照合済みの YJ コード
                                  (clinosim が使うコードだけを同梱、
                                  Issue #4026)
  data/                           YAML 74 件: コードシステム (下の
                                  「対応コードシステム」参照) と curated
                                  カタログ (drugs / frequency tokens /
                                  FHIR profile map / value set /
                                  クロスウォーク等)
  authoritative/                  curated 表示の検証に使う
                                  authoritative-source スナップショット
                                  (ファイル別一覧は
                                  authoritative/README.ja.md 参照)
```

## テスト

```bash
pytest tests/unit -k codes -q
```

`clinosim.codes` を参照するテストファイルは 300 超。フォールバック
チェーン、システム URI 解決、`system_key_for` 国別 dispatch、
JP-only-display 検出、システム別データ形状不変条件を網羅。

## オーナー

`maintainers@` — [`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md) 参照。

英語版: [`README.md`](README.md)。

---

## 設計原則

| # | 原則 | 説明 |
| --- | --- | --- |
| 1 | **英語がプライマリデータ** | 各コードは `en` フィールド必須。他言語は翻訳オプション。 |
| 2 | **権威ある情報源との整合** | コード値と英語表示は公式団体 (CMS / NLM / AMA / WHO / MHLW / MEDIS / JSLM …) の最新リリースに追従。 |
| 3 | **locale 非依存** | コードシステムは国際標準。`clinosim/locale/` には culture 依存データのみ (氏名 / 住所 …)。 |
| 4 | **コードが真実** | CIF は `code` + `system` のみ保持。表示は導出 (出力時に検索)。 |
| 5 | **フォールバックチェーン** | 要求言語 → 英語 → コード自身 (必ず何かを返す)。 |
| 6 | **alias、duplicate しない** | 同一コードデータを共有し distinct canonical URI が必要な 2 システムは `_SYSTEM_DATA_ALIASES` で処理し YAML を duplicate しない。 |

## 対応コードシステム

### コア臨床レジストリ (curated data 付き)

| キー | 名称 | FHIR system URI | 情報源 |
| --- | --- | --- | --- |
| `icd-10-cm` | ICD-10-CM | `http://hl7.org/fhir/sid/icd-10-cm` | CMS / NCHS |
| `icd-10` | WHO ICD-10 | `http://hl7.org/fhir/sid/icd-10` | WHO ICD-10 |
| `icd-10-mhlw` | JP MHLW ICD-10 (2013 registry) | `http://jpfhir.jp/fhir/core/mhlw/CodeSystem/ICD10-2013-full` | MHLW / JP-Core — コードデータは `icd-10` に alias |
| `loinc` | LOINC | `http://loinc.org` | Regenstrief LOINC |
| `snomed-ct` | SNOMED CT | `http://snomed.info/sct` | IHTSDO |
| `jlac10` | JLAC10 | `urn:oid:1.2.392.200119.4.1005` | JSLM |
| `rxnorm` | RxNorm | `http://www.nlm.nih.gov/research/umls/rxnorm` | NLM RxNorm |
| `yj` | YJ code | `http://capstandard.jp/iyaku.info/CodeSystem/YJ-code` | JP Core / capstandard; MHLW YJ master |
| `hot7` | HOT7 (JP MEDIS) | `http://medis.or.jp/CodeSystem/master-HOT7` | MEDIS — URI のみ、コードデータなし (Issue #2347) |
| `cpt` | CPT | `http://www.ama-assn.org/go/cpt` | AMA CPT — コードのみ。`en` / `ja` の名称は clinosim 独自で、Coding に `display` を付けない (`metadata.coding_display: false`) |
| `cdc-hsloc` | CDC Healthcare Service Location | `https://www.cdc.gov/nhsn/cdaportal/terminology/codesystem/hsloc.html` | CDC NHSN — 手術室の Location type (US) |
| `ihe-formatcode` | IHE format code | `http://ihe.net/fhir/ihe.formatcode.fhir/CodeSystem/formatcode` | IHE — DocumentReference.content.format |
| `k-codes` | K codes | `urn:oid:1.2.392.200119.4.401` | MHLW 診療報酬 |
| `cvx` | CVX (ワクチンコード) | `http://hl7.org/fhir/sid/cvx` | CDC |

コード数はシナリオ追加のたびに増えるためここには記載しません。
システムごとの件数は
`python -c "from clinosim.codes import code_system; print(len(code_system('loinc').codes))"`
(システムキーを置き換えて) で数えてください。

### HL7 terminology CodeSystem (データ付き)

`data/` には、clinosim が出力する HL7 所有の CodeSystem ごとに 1 つのレジストリがあります: `hl7-admit-source`, `hl7-allergyintolerance-clinical`, `hl7-allergyintolerance-verification`, `hl7-condition-category`, `hl7-condition-clinical`, `hl7-condition-ver-status`, `hl7-data-absent-reason`, `hl7-diagnosis-role`, `hl7-discharge-disposition`, `hl7-endpoint-connection-type`, `hl7-endpoint-payload-type`, `hl7-immunization-origin`, `hl7-observation-category`, `hl7-observation-interpretation`, `hl7-organization-type`, `hl7-practitioner-role`, `hl7-provenance-participant-type`, `hl7-referencerange-meaning`, `hl7-subscriber-relationship`, `hl7-v2-0131`, `hl7-v3-actcode`, `hl7-v3-actpriority`, `hl7-v3-actreason`, `hl7-v3-administrativegender`, `hl7-v3-maritalstatus`, `hl7-v3-nullflavor`, `hl7-v3-participationtype`, `hl7-v3-rolecode`, `hl7-v3-tribalentityus`。各レジストリは clinosim が使うコードを列挙し、英語表示は `upstream/` に無変更で同梱した HL7 自身のファイルから読みます (`tho.py`)。

### JP 固有 gap-fill および構造 CodeSystem

| キー | 内容 |
| --- | --- |
| `jp-care-level` | 要介護度 |
| `condition-short-name` | 病名の短縮名 |
| `clinosim-nursing-scores` | 看護評価スコア |
| `bcp-47-language` | 言語タグ |

JP-CLINS、JP-eCheckup、JP Core の CodeSystem (`jpfhir-doc-section`、`jpfhir-doc-typecodes`、`jpfhir-eCheckup-*` など) にはレジストリファイルがありません。コードと表示は取得した JAMI のパッケージから読みます (`fetched_systems.yaml`、`clinosim terminology fetch --country jp`)。

### URI のみ登録 (YAML データなし)

`_BUILTIN_URIS` には、レジストリファイルを持たないシステムの URI も登録されています — HOT9、HOT13、medication-nocoded、UCUM、clinosim が名前だけ参照する HL7 v2 / v3 / terminology 系 (v2-0092、v2-0203、v2-0360、service-type、location-physical-type、coverage-class、DiagnosticServiceSection など)、`jlac10` (コードと名称は取得した jpfhir-terminology パッケージから読む)、`fetched_systems.yaml` に挙げた JP のシステム。解決は `get_system_uri()`、`lookup()` はコード自身にフォールバック。

## YAML スキーマ

```yaml
metadata:
  name: "ICD-10-CM"                              # 人間可読名
  uri: "http://hl7.org/fhir/sid/icd-10-cm"       # FHIR canonical URI
  version: "FY2027"                              # 照合したスナップショットの版
  description: "International Classification..." # 説明

codes:
  N10:                                            # コード値 (文字列キー)
    en: "Acute pyelonephritis"                  # 英語表示 (必須)
    ja: "急性腎盂腎炎"                          # 日本語表示 (オプション)
  J18.9:
    en: "Pneumonia, unspecified organism"
    ja: "肺炎"
```

### スキーマ規則

- `metadata.uri` を設定すること。YAML があり `metadata.uri` が無い
  場合 URI は `urn:clinosim:<key>` になる。`_BUILTIN_URIS[key]` は
  YAML の無いキーと `_SYSTEM_DATA_ALIASES` のエントリにのみ使われる。
- `codes` 配下の各エントリは最低 `en` を含める必要あり (JP-only
  display system (`icd-10-mhlw` など) の場合は `ja`)。
- 追加言語は ISO 639-1 の 2 文字コード (`ja` / `de` / `fr` / `zh` …)。
- コード値は文字列で情報源のフォーマットを維持: ICD は `J18.9`、
  LOINC は `1988-5`、RxNorm は `309090`。

## 例: FHIR Observation 出力

```python
from clinosim.codes import get_system_uri, lookup

lab_result = {"code": "1988-5", "value": 38.2, "unit": "mg/L"}

obs = {
    "resourceType": "Observation",
    "code": {
        "coding": [{
            "system": get_system_uri("loinc"),
            "code": lab_result["code"],
            "display": lookup("loinc", lab_result["code"], "en"),
        }],
        "text": lookup("loinc", lab_result["code"], "en"),
    },
    "valueQuantity": {"value": lab_result["value"], "unit": lab_result["unit"]},
}
```

## Extending

### コード追加

該当 `data/<system>.yaml` を編集 (ローダーは dict key で検索するので
順序は自由。可読性のためアルファベット順推奨):

```yaml
codes:
  J45.901:
    en: "Unspecified asthma with (acute) exacerbation"
    ja: "喘息急性増悪"
```

code の行は連鎖の最後の一歩です。権威 snapshot、それを指す mapping、両者を検査するテストは recipe [`docs/recipes/drug.ja.md`](../../docs/recipes/drug.ja.md) (RxNorm、YJ) と [`docs/recipes/lab.ja.md`](../../docs/recipes/lab.ja.md) (LOINC、JLAC10) にあります。

### 新規コードシステム追加

1. `data/<new-system>.yaml` を作成 (上記スキーマ)。
2. 任意で short key → URI マッピングを `loader.py::_BUILTIN_URIS`
   に登録。
3. ファイルを配置するだけでよい — ローダーは初回使用時に
   `data/<key>.yaml` を名前で解決しキャッシュする
   (`@functools.cache`)。

### 新規言語追加

各エントリに新言語キーを追加:

```yaml
codes:
  N10:
    en: "Acute pyelonephritis"
    ja: "急性腎盂腎炎"
    de: "Akute Pyelonephritis"
```

要求言語を持たないコードは「定数と設定」記載の lookup フォール
バックチェーン経由で英語にフォールバック。

## `locale` モジュールとの境界

| | `clinosim.codes` | `clinosim.locale` |
| --- | --- | --- |
| **責務** | 国際コードシステム + 多言語表示 | culture / 国依存データ |
| **locale scoped?** | いいえ (全言語 1 ファイル) | はい (`jp/` / `us/` …) |
| **典型データ** | ICD / LOINC / RxNorm / SNOMED CT / HL7 語彙 … | 氏名、住所、電話フォーマット、reference range |
| **CIF が保持** | コード値 + system key | 具体的フィールド (Address / PersonName …) |

`locale/<country>/code_mapping_*.yaml` も引き続き存在します — シミュ
レータ内部のテスト名 (例: `"WBC"`) を標準コード (例: `"6690-2"`) に
マップ。表示テキスト解決は `clinosim.codes` に委譲。

## ライセンスと出典

同梱している用語体系 — ファイル、版、複製している内容、出典、所有者が公開しているライセンスページ — は、ライセンスの未決事項とコードやコード体系の文言を追加するコントリビューター向けの規則とともに [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) に一覧がある。

`codes/data/` は clinosim の合成データ生成を駆動するのに必要な subset
のみを抽出。`authoritative/` も同様で、たとえば YJ の照合には
厚生労働省の薬価基準収載品目リスト (無改変で同梱、Issue #4928) を読み、
`data/yj.yaml` は clinosim が出力する YJ コードだけを持ち、コード体系全体は持たない。商用 EHR 統合には、上流当局から最新版フルセットを取得
してください。

**subset は「出力に現れうるコード」を網羅する必要があります。**
診断コードについては
`tests/unit/codes/test_diagnosis_code_coverage.py` が「全疾患 / エンカウン
ターの `icd_codes` エントリと診断マップの全ターゲットがコードデータ
に対して完全一致で解決すること」の不変条件を守ります。新規外来 /
疾患シナリオ追加時は、参照される ICD コードをここに追加することが
必須 (AGENTS.md「Diagnosis code coverage」参照)。さもなくば FHIR
Condition display が近似 prefix マッチにフォールバック。

`authoritative/` は tx.fhir.org と MHLW registry から特定時点で取得
した raw JSON 断片 — curated subset のバイト完全な出典であり、
回帰テストの diff 対象。

## 更新ポリシー

- **ICD-10-CM**: CDC / NCHS が毎年 10 月 1 日に新版リリース → clinosim
  追従 (同梱のリリース zip を置き換える。`upstream-files-spec.ja.md` 第 5 節)。
- **LOINC**: 半年ごと (6 月 / 12 月) → 大幅変更を取り込み。
- **SNOMED CT**: 国際リリース月次 → 年 1 回安定版を追従。
- **RxNorm**: 週次更新 (毎週月曜) → 年 1 回安定版を追従。
- **WHO ICD-10**: 更新まれ (現行 2019)。
- **JP Core / JP-CLINS eCS**: clinosim が読む版は、マニフェスト `sources.yaml` の `jp-core` と `jp-clins` に書かれた版 (このリリースでは JP-CLINS `1.13.0`、JP Core `1.2.0`)。週次の更新監視 (`.github/workflows/terminology-update-watch.yml`) が新しい版を報告する。
- 内部 short key は安定。YAML 構造変更は major version bump。
