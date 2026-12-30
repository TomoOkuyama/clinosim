# コードマッピング・名称解決・多言語対応 仕様

位置づけ: **規範 (normative)**。コード・コード体系・多言語名称を追加、対応付け、解決、表示する変更は、すべてこの文書に従う。従えない場合は、同じ PR でこの文書を理由とともに改訂する。

英語版: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md)。

これらのコード体系の背後にある外部用語体系の版・パッケージ pin・チェックサム・ライセンスの事実は、マニフェスト `clinosim/codes/sources.yaml` に 1 か所だけ書き、[`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md) に従う。スナップショットとレジストリの `metadata.version` はマニフェストの版と等しい (§8 の手順 3 で両方を更新する)。 clinosim が無変更で同梱する、または利用者が取得する上流ファイルは、共有のキャッシュ付きローダー ([`upstream-files-spec.ja.md`](upstream-files-spec.ja.md)) だけを通して読み、そこから表示文やコードの表を書き直さない。

## 1. 原則

1. **1 つの事実は 1 つのソースに置く。** コード、コード体系 URI、表示名、対応表は、それぞれ 1 つのデータファイルにだけ置く。Python はそれを読むだけで、書き写さない。
2. **権威ソースごとにアクセサ 1 つ、語彙ごとに解決関数 1 つ。** 権威ソースのデータは権威ごとに専用のファイルに置き、専用のモジュールが読む (§2.2)。LOINC 表示、薬の日本語名、診療科名など、名前解決の種類ごとに関数を 1 つ用意する。FHIR、narrative、LLM プロンプト、CSV、eval、audit、benchmarks は、すべてその関数を呼び、再実装しない。
3. **CIF はコード、名称は出力時。** CIF にはコードと内部 id だけを保存する (AD-30)。表示名は FHIR / narrative / CSV の出力時に解決する。
4. **捏造しない。** コードは権威ソースで照合してから登録する (§8)。照合済みのコードがないものは、推測で埋めず未コードのままにする。表示名は、そのコード自身のものだけを出す。
5. **英語が基底言語。** 翻訳対象のエントリはすべて英語を持つ。他の言語は任意で、無ければ英語にフォールバックする (§6)。
6. **言語の追加はデータの変更だけで済む。** コードは言語を `"ja"` などのリテラルと比較しない。§5 の関数で文字列を選ぶので、新しい言語はデータへのキー追加と `country_language.yaml` の 1 行で足りる。
7. **すべてのルールにガードを置く。** この文書のルールはテストで強制する (§10)。ガードの無いルールは §11 に未対応として載せる。

## 2. 層と権威ソースの分離

### 2.1 層

| 層 | パッケージ | 持つもの | import してよい範囲 |
|---|---|---|---|
| 権威コード体系 | `clinosim/codes/` | 登録コード、URI、表示名、value set、薬・処置・職種カタログ、UCUM、JIS X 0401、名前付き SNOMED 概念 | `clinosim.countries` のみ (`clinosim.locale` / `clinosim.modules` 禁止) |
| 国別・表示データ | `clinosim/locale/` | 国別コード対応、コードを持たない語彙の表示表、翻訳表、フレーズカタログ | `clinosim.codes`、`clinosim.countries` |
| 言語の選択 | `clinosim/countries/__init__.py` | 国→言語、言語タグの正規化 (§5.1) | clinosim 内は import しない |
| データファイル | `clinosim/datafiles.py` | データ YAML の唯一の読み込み (`load_data_yaml`、`data_metadata`) と kind の一覧 (§3.1) | clinosim 内は import しない |
| 利用側 | `clinosim/modules/` / `simulator/` / `eval/` / `audit/` / `benchmarks/` | 判定ロジック、出力処理 | 上の層。§4 の関数経由に限る |

### 2.2 1 権威 = 1 組のファイル

**権威**とは、コード体系を定める機関 (NLM、WHO、MHLW、Regenstrief、SNOMED International、HL7、AMA、JSLM、MEDIS など) をいう。権威ごとの資料は、他の権威の資料と混ぜない。

1. **データ。** コード体系ごとに、システムキーを名前にしたレジストリファイルを 1 つ置く (§3.3)。その体系への内部キー対応表や crosswalk は、体系名を付けた別ファイルにする (`loinc-maps.yaml`、`snomed-maps.yaml`)。
2. **アクセサ。** すべてのコード体系は基底クラス `CodeSystem` (§2.3) のインスタンスとする。独自の参照 (対応付け、製品の選択、正規 URI の規則など) が要る権威は、レジストリを読む関数をまとめたモジュール `clinosim/codes/<authority>.py` を 1 つ持ち、そのモジュールは自分の権威のファイルだけを読む。基底クラスのフックが要る権威は、そこに `CodeSystem` のサブクラスを持つ。現在は `codes/icd10.py` の `Icd10CodeSystem` (`parents` フック。ICD-10 と ICD-10-CM で共用) だけである。基底クラスだけで足りる権威 (HL7 terminology、DICOM、OMB、clinosim 独自の体系) は、レジストリファイルから作る素のインスタンスで、モジュールを持たない。
3. **スナップショット。** 権威から照合済みで取り出したデータは `clinosim/codes/authoritative/` に、権威とリリースごとに 1 ファイルで置き (`rxnorm_rxnav_snapshot.json` など)、テストでレジストリと突き合わせる。
4. **カタログは権威をつなぐだけで、権威を持たない。** カタログ (薬、処置、職種) は内部 id、名称、複数の権威のコードを持つ。各コードはその権威のアクセサで解決し、権威の参照規則を再実装しない。

現在の配置:

| 権威 | レジストリファイル | アクセサ | スナップショット |
|---|---|---|---|
| ICD-10-CM (CDC / NCHS) | `icd-10-cm.yaml` | `codes/icd10.py`、`codes/icd10cm.py` | なし: 無改変で同梱した CDC のファイル (`clinosim/codes/upstream/`) が英語名を供給する |
| ICD-10 (WHO、MHLW 日本語名) | `icd-10.yaml` (コードのみ。alias `icd-10-mhlw`) | `codes/icd10.py`、`codes/icd10_text.py` | なし: 日本語名称は厚労省の表 `kihon2013.xlsx`、英語 title は WHO のパッケージ `fhir.tx.support.r4` で、どちらも利用者が取得する (取得型用語仕様 §4a) |
| MEDIS 病名管理番号 | `icd10-medis-disease-keyno.yaml` | `codes/medis.py` | — |
| LOINC | `loinc.yaml`、`loinc-maps.yaml` | `codes/loinc.py` | 無改変で同梱した LOINC 2.83 のファイル (`codes/upstream/`) |
| SNOMED CT | `snomed-ct.yaml`、`snomed-maps.yaml`、`procedure-phrase-to-snomed.yaml`、`procedure-snomed-metadata.yaml` | `codes/snomed.py`、`codes/snomed_concepts.py` | なし: 識別子のみ。表示文は利用者が取得した内容 (`codes/snomed_content.py`) |
| RxNorm | `rxnorm.yaml` | `codes/drugs.py` 経由 | `rxnorm_rxnav_snapshot.json` |
| YJ / HOT (MHLW。HOT7 はシステム URI のみ) | `yj.yaml`、`hot7.yaml` | `codes/yj.py` (形式、`is_verified_yj`)、`codes/mhlw_price_list.py` (同梱のリスト)。薬ごとの製品は `codes/drugs.py` のカタログ | `codes/upstream/` の薬価基準収載品目リストのワークブック |
| JLAC10 / JP-CLINS 検査 | (取得パッケージ: `fetched_systems.yaml`) | `codes/jlac10.py` | JP-CLINS パッケージ |
| CPT / K コード | `cpt.yaml`、`k-codes.yaml` | `codes/procedures.py`。K コードの日本語名称は `codes/ssk.py` | 利用者が取得する医科診療行為マスター (`ssk-medical-procedures`)。同梱スナップショットなし |
| UCUM | `ucum-aliases.yaml` | `codes/ucum.py` | — |
| JIS X 0401 | `jis-x-0401-prefectures.yaml` | `codes/prefectures.py` | — |
| HL7 terminology | `hl7-*.yaml` | 汎用関数、`codes/tho.py` (英語の display。同梱した THO のファイルから読む)、`codes/hl7_encounter.py` (型付きの名前。レジストリと照合) | HL7 が所有する THO のファイルを無改変で同梱 (`codes/upstream/`) |
| CVX | `cvx.yaml` | 汎用関数、`codes/cvx.py` (英語名。同梱した CDC のファイルから読む) | CDC の CVX ファイルを無改変で同梱 (`codes/upstream/`) |
| JP Core / JP-CLINS / JP eCheckup / jpfhir-terminology のコード体系 | ツリーには無い。利用者が取得するパッケージから読む (`fetched_systems.yaml`、`codes/fetched.py`)。ツリーに残るのは `jp-care-level.yaml`、`mhlw-echeckup-section-codes.yaml` とプロファイル一覧 `fhir-profiles-*.yaml` | 汎用関数 | 取得したパッケージ |
| clinosim 独自の体系 | `clinosim-*.yaml` | 汎用関数 | — |

### 2.3 基底クラス

すべてのソースに共通する処理は、基底クラスに 1 度だけ実装し、ソースごとに再実装も上書きもしない。

**`CodeSystem` (codes 層)。** システムキーごとに 1 インスタンスで、そのレジストリファイル (§3.3) から作る。

- **基底クラスが持ち、上書き不可のもの。** `own_entry`、`entry`、`text`、`display(code, lang)`、`code_exists(code, *, exact)` (`CodeSystem.FINAL_OPERATIONS`)。これらが言語の正規化 (§5.1)、解決の順序 (§4.4)、フォールバックの順序 (§6)、見つからないときの扱い (`None` を返し、コードは返さない) を担う。体系の `uri` はインスタンスのフィールドである。サブクラスは上書き不可の操作を上書きしない。テストで確認する。
- **サブクラスが実装してよいフック。** `parents(code)`: そのコードを一般化したコードを、詳細なものから順に返す (既定は無し。ICD-10 と ICD-10-CM は小数点以下を除いたコード)。参照の兄弟体系はデータとして宣言し (§3.3)、コードには書かない。
- **権威固有の参照。** サブクラスは権威固有の参照をメソッドとして足す。例: 薬と経路区分に対応する YJ 製品、内部キーの LOINC コード、処置の語句に対応する SNOMED コード。
- **レジストリ。** すべてのシステムキーはちょうど 1 つのインスタンスに対応し、テストで全体系を走査できる (スナップショット、URI、`en` の網羅)。

**`LocalizedTable` (locale 層)。** 表示表・翻訳表 (§3.7、§3.8) ごとに 1 インスタンス。

- **基底クラスが持ち、上書き不可のもの。** 読み込みと kind の検証、§6 のフォールバック順序に従う `get(key, lang, *, fallback)`、`en` の規則。
- **宣言するプロパティ。** 未知の slug を人間可読化するか (§6.4) は表のプロパティとし、slug の網羅をテストしている表に限って許す。

**入口。** 利用側はこれまでどおり §4 のモジュール関数 (`codes.display`、`loinc_display`、`vocab_display` など) を呼ぶ。これらの関数がインスタンスに委譲する。利用側はインスタンスを作ったり継承したりしない。カタログ (§3.5) は `CodeSystem` のサブクラスにしない。カタログは内部 id を持ち、コードは `CodeSystem` のインスタンスで解決する。

## 3. YAML の書き方

### 3.1 共通ルール

`clinosim/codes/data/`、`clinosim/locale/`、`clinosim/modules/*/reference_data/` の下のデータ YAML すべてに適用する。

1. **ヘッダ。** ファイルは `metadata` ブロックで始める。`kind` (§3.2 のいずれか)、`name`、`source` (権威ソース、独自データなら `clinosim`) を持ち、コード体系なら `uri`、権威と照合した内容なら `verified` (日付またはリリース) も持つ。ブロックの上にファイルを説明するコメントを置いてよい。
2. **キーは識別子。** キーは内部識別子 (snake_case の slug、カタログ id、正規の検査名、または権威が書くとおりのコード) にする。表示文字列はキーにしない。唯一の例外は翻訳表 (§3.2) で、キーは翻訳元の英語の文字列になる。
3. **コードは文字列。** コードの値は必ず引用符で囲む (`"2A010"`、`"0410"`)。先頭のゼロや数値に見えるコードを壊さないため。
4. **翻訳対象の文字列は言語マップ。** `{en: ..., ja: ...}` で、英語を先に書く。`en` は必須 (翻訳表はキーが英語なので除く。また、テンプレートの経過記述や慢性疾患 SOAP テンプレートなどの著述済み narrative 内容は、`authored_narrative_languages` に挙げた言語だけを持ち、その言語でだけ使う)。言語キーは小文字の BCP-47 タグで、通常は ISO 639-1 のコード (`en`、`ja`)。フィールド名に言語を入れない (`title_ja`、`display_en` は不可)。2 つ目の言語はマップのキーを 1 つ足す。
5. **書式。** インデントは空白 2 つ、タブ・アンカー・エイリアスは使わない。1 行に収まるエントリは flow 形式 (`office: {en: Office worker, ja: 事務職}`)、入れ子のあるエントリは block 形式にする。
6. **並び順。** 意味のある順序でない限り、キー順に並べる。順序に意味があるときは `metadata` に書く (例: `drugs.yaml` の YJ 経路区分の順序、§3.5)。
7. **編集。** 手で編集するか、テキストをその場で書き換えるスクリプトを使う。読み込んで書き戻す (load → dump) のは禁止。コメントがすべて消えるため。生成したファイルは、どのスクリプトと元データで作ったかをヘッダに書く。
8. **読み込みと検証。** データファイルはすべて `clinosim.datafiles.load_data_yaml` で読む。この関数は `metadata` ヘッダを除いた中身を返す (ヘッダはセクションではない)。ヘッダは `data_metadata` で取る。各ファイルの `kind` と置き場所はテストで確認し、ローダは未知のフィールドを無視せずエラーにする。

### 3.2 種類と置き場所

| `kind` | 中身 | 置き場所と名前 |
|---|---|---|
| `code-system` | 1 つの体系のコードと表示名 | `codes/data/<system-key>.yaml` (§3.3) |
| `map` | 内部キー → 1 つの体系のコード | `codes/data/<system-key>-maps.yaml` |
| `crosswalk` | コードや語句 → 別の体系のコード | `codes/data/<from>-to-<to>.yaml` または `<from>-<subject>-crosswalk.yaml` |
| `catalog` | コードと名称を持つ内部識別子 | `codes/data/` (§3.5) |
| `value-set` | コードの名前付きグループ | `codes/data/valuesets.yaml` (§3.6) |
| `country-mapping` | 内部名 → その国が出力するコード | `locale/<cc>/code_mapping_<domain>.yaml` (§3.4) |
| `display-table` | 内部 slug → 表示名 (コードを持たない語彙) | `locale/shared/<vocabulary>.yaml` (§3.7) |
| `translation-table` | 英語の元文字列 → 他の言語 (生成器が英語の自由文字列で書くもの) | `locale/shared/` |
| `phrase-catalog` | 文テンプレート | `locale/shared/narrative_phrases.yaml` (§3.8) |
| `protocol` | 疾患・encounter のプロトコル (§3.9) | `modules/disease/reference_data/`、`modules/encounter/reference_data/` |
| `reference` | 閾値、キーワード一覧、コードでも表示でもない内容 | 規則を持つモジュールの `<module>/reference_data/`。locale 層がローダー (`load_chronic_followup` など) で多くのモジュールに提供するものは `locale/shared/` |

`codes/data` に置くのは `code-system`、`map`、`crosswalk`、`catalog`、`value-set` だけとする。

### 3.3 コード体系レジストリ

```yaml
metadata:
  kind: code-system
  name: HL7 FHIR Discharge Disposition
  uri: http://terminology.hl7.org/CodeSystem/discharge-disposition   # 正規 URI (仕様の fixedUri)
  source: "HL7 Terminology (THO)"                                    # 照合した権威ソース
codes:
  home: {en: "Home", ja: "自宅退院"}
  exp:  {en: "Expired", ja: "死亡退院"}
```

- ファイル名が**システムキー**で、すべての解決関数がこのキーを使う (`loinc`, `snomed-ct`, `icd-10-cm`, `hl7-discharge-disposition` …)。
- `codes.<code>.en` は**必須**で、権威ソースの表示名 (SNOMED の preferred term など) と一致させる。他の言語は任意のキーとする。提供元のファイルを無改変で同梱している体系 (`codes/upstream/`。LOINC の Long Common Name、CDC や HL7 の表示名) は `en` を持たず、ローダーがそのファイルから読む。
- コードデータを持たず URI だけ使う体系は、`_BUILTIN_URIS` (`codes/loader.py`) にキーで登録する。複数のキーでデータを共有する仕組みが 2 つある。
  - **データ alias** (`_SYSTEM_DATA_ALIASES`): 同じデータを別の URI で使う。例: `icd-10-mhlw` → `icd-10`。
  - **参照の兄弟体系** (`_SYSTEM_LOOKUP_SIBLINGS`): 表示名の参照を別の体系にフォールバックさせる。例: `yj` → `hot7`、`icd-10` / `icd-10-mhlw` → `icd-10-cm` (ICD-10-CM と共有する WHO のコードは CDC の英語名を使う)。`icd-10-cm` から `icd-10` への兄弟は無く、WHO と MHLW の文言は米国の出力に届かない (Issue #4930)。
- 生成器がコードでなく slug で指す体系 (OMB の人種・民族) は、同じファイルに `slug_to_code:` ブロックを置き、`load_slug_to_code` で読む。
- `metadata.version` は、そのファイルを照合した `codes/authoritative/` のスナップショット、または読み込み元の `codes/upstream/` の同梱ファイルの版を、そのファイルの記録どおりに書く (例: `icd-10-cm.yaml` は同梱の CDC ファイルに対して `FY2027`、`loinc.yaml` は同梱の LOINC ファイルに対して `2.83`)。出力には出ない。`tests/unit/codes/test_code_file_versions_4027.py` が組み合わせを列挙し、版とスナップショットが食い違うと失敗する。スナップショットのないファイルは出典が示す版のままとする。

### 3.4 国別コード対応

```yaml
# locale/jp/code_mapping_lab.yaml
WBC: "2A010"
CRP: "5C070"
```

- **内部名**を、その国が出力するコードに対応付ける。ドメインは `lab` / `drug` / `diagnosis` / `procedure`。
- 値のコード体系は `codes.system_key_for(kind, country)` で決まる。例: `lab`/`US` は `loinc`、`lab`/`JP` は `jlac10`。
- 値はすべて、その体系のレジストリファイルに登録されている。
- 診断名を持つ合併症 (`complications_occurred` のトークン) は `clinical_course/reference_data/complication_diagnosis_codes.yaml` でコード化し、`clinical_course/complication_dx.py` が読む。コードは内部の診断コードで、この対応表が国別のコードに変換するため、表に国別のコードは置かない (Issue #3673、ガード: `tests/unit/modules/clinical_course/test_complication_conditions_3673.py`)。疾患プロトコルが起こしうる全トークンは同ファイルで「コード化」か「`non_diagnosis`」に分類する (`pending` は空で、新しい病名トークンのコードを決めるまでの置き場)。追加したコードは `codes/data/icd-10-cm.yaml` (CMS の記述) と、`locale/jp/code_mapping_diagnosis.yaml` を経由して `icd-10.yaml` (WHO の表示と厚労省の日本語名) に登録する。US のコードは内部コードそのものなので US の対応表に行は要らない (Issue #3872、ガード: `tests/unit/modules/clinical_course/test_complication_conditions_remaining_3872.py`)。入院が既に持つカテゴリ (主病名・副病名・作業病名・慢性疾患のコード、または先に入った合併症) の合併症は Condition を増やさず、`clinical_diagnosis.carried_complications` がそれを担うコードを記録する。退院時診断はそのコードを付けて合併症名を書き (担い手が慢性疾患または先の合併症の場合。主病名・副病名・作業病名が担う場合はその診断が既に載っている)、`Encounter.diagnosis` は担う Condition を参照する (Issue #3905、ガード: `tests/unit/simulator/test_carried_complication_3905.py`)。あるプロトコルで別の疾患を意味するトークンには、表の `protocol_codes` (`<disease_id>: {<token>: <code>}`) にプロトコル別のコードを置く (読み込み時に検証: プロトコルが存在しトークンを宣言していること)。糖尿病の病型で決まるコードは入院自身の診断コードから乱数なしで選び、主病名と同じカテゴリの組合せコードは `distinct_code_categories` に登録して独立した診断として追加する (Issue #3907、ガード: `tests/unit/modules/clinical_course/test_protocol_complication_codes_3907.py`)。
- ある国向けの出力は、その国の体系と国際的な体系 (SNOMED CT、LOINC など) だけでコード化し、他の国の体系は使わない。K コードの無い JP の Procedure は日本語の `code.text` を持ち、CPT と SNOMED の coding は持たない (Issue #3009, #4946)。

#### 日本向けの診療行為コード (レセプト電算コード)

日本向けの Procedure は点数表の区分番号 (`J038`) で記録されるが、日本のレセプトと JP Core の `Procedure.code` スライス `medical` (体系 `http://jpfhir.jp/fhir/core/CodeSystem/JP_ProcedureCodesMedical_CS`、レジストリキー `jp-procedure-medical`) は、医科診療行為マスターの 9 桁のレセプト電算コード (診療行為コード) を使う。`locale/jp/code_mapping_procedure_receipt.yaml` (種別 `country-mapping`、解決関数 `clinosim.locale.procedure_receipt.jp_receipt_code(country, section, procedure_type, minutes)`) が、区分番号 (記録された処置の種類と所要時間で絞れる) をそのコードに対応付ける。`_build_procedure` はそのコードを、`coding.display` にマスターの日本語名 (取得済みの jpfhir-terminology の CodeSystem から `fetched_systems.yaml` 経由で読む。対応表には書かない)、`code.text` に記録された処置の名称を入れて出力する。行のない区分は従来どおり区分番号のまま。SNOMED CT の概念しか持たない処置は、`code_mapping_snomed.yaml` の `jp_at: {Procedure.code: ...}` でレセプト電算コードを得る。ビルダーが書いたスライスの体系の coding は置き換えより優先し、スライスの coding は 1 つになる。行を置くのは、記録された処置に合うマスターの行があるときだけ。clinosim が記録しない事項 (創の面積、施設の区分) でマスターの行が分かれるときは、選択の理由を行の隣に書く (ふつうの読みが 1 行ならその行を既定にする)。既定にできない区分は、理由を付けてファイル末尾の「Left without a row」コメントに挙げ、区分番号またはテキストのままにする。区分番号を持たず CPT コードだけの検査は、表の `types` 部分で処置種別から引く。コードは完全なマスター (jpfhir-terminology 2.2608.0 の CodeSystem の全 9,569 行) の行で、行の選択は支払基金の `s_ALL<日付>.csv` (基本名称と点数表区分番号の列) で確かめる (Issue #4982、#4990、ガード: `tests/unit/output/test_fhir_procedure_jp_receipt_code_4982.py`、`tests/unit/output/test_fhir_procedure_jp_receipt_code_4990.py`)。

#### 日本向けの ICD-10 コードの形

clinosim は ICD-10 コードを WHO 形式 (`I50.9`) で保持し、US 出力 (ICD-10-CM) もその形で書く。jpfhir-terminology の MHLW ICD-10 (2013) CodeSystem (`http://jpfhir.jp/fhir/core/mhlw/CodeSystem/ICD10-2013-full`、レジストリキー `icd-10-mhlw`、2.2608.0 から `content: complete`) は小数点なし (`I509`) で収録し、一部のコードは dagger / asterisk の記号をコードに含み (`E112†`、`F00*`)、一部の損傷コードは第 5 桁で閉鎖性 0 と開放性 1 に分かれる (`S7200` / `S7201`)。`clinosim.locale.icd10_form.icd10_emit_code(system_key, code, *, open_wound=False)` が、コードをその体系の収録形に変える唯一の場所 (ほかの体系はコードをそのまま返す) で、例外は `locale/jp/code_mapping_icd10_form.yaml` (種別 `country-mapping`、`suffixed` と `injury_fifth_character`、コードのみ) に置く。損傷コードは、呼び出し側が開放創を示さない限り閉鎖性とする (記録にその項目は今のところ無いため、閉鎖性が既定)。ICD-10 の coding を作る builder はすべてこの関数を通してコードを書き (`system_coding`、`build_diagnosis_codeable_concept`、予防接種と通常の `Procedure.reasonCode`、HAI の Condition)、表示名は WHO 形式で引くため、日本語の表示名は変わらない。出力済みのコードを読む側 (MEDIS 病名管理番号の検索 `medis_disease_keyno`) は両方の形を受け付ける。ガード: `tests/unit/output/test_jp_icd10_mhlw_form_4994.py` (`icd-10.yaml` の全コードが取得済み CodeSystem のコードに解決する。閉鎖性・開放性とも) (Issue #4994)。

#### 日本向け出力の SNOMED CT

日本向け出力には `http://snomed.info/sct` の coding を入れない。米国向けは SNOMED CT を保つ (国の機能 `snomed_ct`、`locale/_root/country.yaml`。US は `true`、JP は `false`)。生成では SNOMED の識別子を内部に保持する (CIF は変わらない)。FHIR 出力の最終段 (`post_process/snomed_policy.py`、`_finalize_resource` から呼ぶ) が、`snomed_ct` が false の国の SNOMED coding をすべて `locale/<country>/code_mapping_snomed.yaml` (kind `country-mapping`、モデルは `locale/snomed_policy.py`) に従って書き換える。

- `concepts.<slug>.snomed`: 概念が覆う SNOMED 識別子。`text.<lang>`: clinosim 独自の語 (SNOMED の表示名に付けた訳ではない)。`jp` / `jp_at.<要素パス>`: SNOMED coding を置き換える日本のコード (`fetched_systems.yaml` のコード体系キーとコード。`display: false` は display を付けない)。`jp` が無い概念は text のみとし、要素に text が無いとき、または text が SNOMED の表示名と同じときに、独自の語を `CodeableConcept.text` に入れる (builder が書いた text が優先)。
- `elements.<パス>`: 要素全体の規則。`uncoded: omit` は SNOMED coding だけが残る要素を省く (`DiagnosticReport.category`、`ServiceRequest.category`)。`jp_code: false` は `jp` コードがあっても、その要素では text のみにする (`Specimen.condition`)。
- 本文 (叙述、文書、CSV) は同じ語を `clinosim.locale.snomed_policy.snomed_text(code, lang)` で読む。語が無い言語は英語の SNOMED 表示名を読む。
- 要素ごとの binding 強度は JP Core・JP-CLINS・eCheckupReport のパッケージで確認した。SNOMED 系 value set への required binding を持つ要素は無い。日本のコード体系がある所は SNOMED を置き換える (経路: JP 投与経路、診療科・職種、処置の区分と転帰、血液型: JP-CLINS の結果区分、検体: JLAC10 材料、検査の判定: v3 ObservationInterpretation)。パスと判断の全体は YAML の `jp` / `jp_at` / `elements` と、導入した pull request の表 (Issue #4946) にある。
- ガード: `tests/unit/locale/test_snomed_policy_4946.py` (規則ファイルの読込、日本のコードの実在、生成が出す SNOMED 識別子すべてに概念があること、US が不変であること、小規模な日本向けコホートに SNOMED coding が無いこと)。

#### 日本向け出力の LOINC

日本の診療では検査を JLAC10 で、文書を JP Core の文書コードセットで、バイタルサインを MEDIS の看護観察コードで、社会歴を JP Core の社会歴コードで表す。そのため FHIR 出力は、日本のプロファイルが求めない箇所の LOINC を外す。`locale/<country>/code_mapping_loinc.yaml` (kind `country-mapping`、モデルは `locale/loinc_policy.py`) を持つ国は、仕上がったリソースを `post_process/loinc_policy.py` (`_finalize_resource` から呼ぶ) が書き換える。このファイルを持たない国 (US) は LOINC coding をすべて保つ。builder は国際的な coding を出し続け、国で分岐しない。

- `rules`: リソース種別、リソースの category コード (任意)、ドット区切りの要素パス、動作。`drop_if_coded` は他の coding が残るときだけ LOINC を外す (他に coding が無い結果は LOINC を保つ)。`drop` は外す。`replace` は外して `to` のコード (`JP_DiagnosticReport_LabResult` の検体検査報告書スライス 11502-2) を足す。`map` は `table` で指す表からそのコードの項目を引いて置き換え (`tables.document_codes`: 同種の文書の `JP_DocumentCodes_CS` のコード、`tables.vital_signs`: `JP_ObservationVitalSignsCode_VS` の看護観察項目コード、`tables.social_history`: `JP_ObservationSocialHistoryCode_CS` のコード)、表に無ければ外す。`map_or_keep` は同じだが表に無いとき LOINC を残す (日本のコードが無いバイタルサイン・社会歴の項目。身長、体重、BMI、疼痛スケール、要介護度など)。最初に合う規則を使う。panel・検査・文書の名前は `CodeableConcept.text` (または section の title) に残る。
- 日本のプロファイルが固定または必須とする LOINC はどの規則にも名前が出ないので残る。報告書の category LP29693-6 と LP29684-5 (`JP_DiagnosticReportCategory_VS`)、質問票スコアの instrument コード、日本のコードセットをまだ使っていない要素 (規則を導入した pull request に一覧、Issue #4981 と #4980)。
- 単独の検査は、5 桁の分析物部分でなく、結果の coding (JP-CLINS スライスの 17 桁 JLAC10、ローカルコード) でオーダし報告する。
- ガード: `tests/unit/locale/test_loinc_policy_4981.py`。

### 3.5 カタログ

| カタログ | ファイル | エントリの形 |
|---|---|---|
| 薬 | `codes/data/drugs.yaml` | `<drug_id>: {names: {en, ja}, codes: {rxnorm, yj: {<route_class>: <YJ12>}}, classes: [...], aliases: [...]}` |
| 処置 | `codes/data/clinosim-procedure-catalog.yaml` | `bedside: [{type, cpt, k_code, name: {en, ja}, anesthesia, aftercare, emergent, duration_minutes: {mean, sd, min, max}}]` (`emergent` は性質上救急の処置種別、`procedure_is_emergent`。`duration_minutes` は所要時間の分布、`procedure_duration`。いずれも Issue #3550)、`named: [{type, name: {en, ja}}]` (bedside 以外で記録される処置種別の名称。`Procedure.code.text` に使う)、`implants: {<operation>: [<implant name>]}` (手術が体内に残す機器)、`specimens: {<type>: [<specimen_type key>]}` (切除が病理に送る組織、Issue #3284、`procedure_specimens`) |
| 職種 | `codes/data/clinosim-clinician-role.yaml` | `<role>: {title: {en, ja}, staff_prefix, suffix: {en, ja}, practitioner_role, qualification: {code, display: {en, ja}}}` |
| 診療科 | `locale/shared/department_display.yaml` | `<dept>: {en, ja, specialty_snomed}` |

カタログ id (`drug_id`、処置の `type`、職種、診療科) が安定した内部識別子で、コードや名称はそこから引く。逆向きには引かない。

**JP の薬剤コード。** YJ コードは 1 つの製品を指し、剤形と規格もそれで決まる。そのため `codes.yj` は経路区分 (`oral` / `injection` / `inhalation` / `rectal` / `topical` / `intravesical`。`drugs.yaml` 冒頭の `route_classes` 表) を 12 桁の YJ コードに対応付ける。

- **順序**: よく使う経路を先に書く。経路のない参照では、先頭の `codes["yj"]` を使う。
- **皮下注**: `drugs.yaml` の `refined_route_classes` は、薬が経路区分よりも細かくコード化してよい経路を定める (`subcutaneous`: SC / SQ / subcutaneous / 皮下注。いずれも区分は `injection`)。`codes.yj` に `subcutaneous` キーを持つ薬は、これらの経路ではその製品、他の経路では `injection` の製品でコード化する (`jp_drug_code`)。キーのない薬はどの注射経路でも同じコードになる。細分は絞り込みだけを行う: 経路が空または未知 (経路区分なし) のとき、製品がすべて注射である薬は先頭 (最もよく使う) の製品でコード化し、細分によって nocoded になることはない。`heparin` が該当し、`injection` の製品はヘパリンナトリウム注 (静脈内)、`subcutaneous` の製品はヘパリンカルシウム注である (Issue #4671)。
- **選び方**: シミュレータの標準用量に合う製品を選び、先発品を優先する。
- **照合**: すべて、省が公開したまま clinosim が無改変で同梱する厚労省の薬価基準収載品目リスト (`codes/upstream/tp*.xlsx`。source `yj-mhlw-price-list`。`codes/mhlw_price_list.py` が読み、`is_verified_yj` はそこに載っているかどうか) の行である。カタログかレジストリのコードがリストの行でないと `tests/unit/codes/test_yj_used_subset_4026.py` が失敗し、新しいコードの手順は `codes/authoritative/README.ja.md` の「新しい YJ コードの照合」にある。製品名はレジストリの文言ではない: `yj.yaml` はコードと clinosim 自身の `en` を持ち、コードの日本語の表示はその行の品名を実行時に読む (ローダーのフック `_UPSTREAM_DISPLAYS`)。リストにない製品は使わない。コードがリストから外れた (省が製品を削除した) ときは、同じ成分・剤形・規格の収載品に置き換える。先発品を優先し、次に銘柄を持たない統一名収載の行を採る。該当する製品がない薬 (価格のないワクチンが典型) はコードを持たず、YJ のコーディングなしで出力する (予防接種は `vaccineCode.text` のみ、投薬は eCS の `nocoded` slice)。コードは作らない。MEDIS 医薬品HOTコードマスターの名称は使わない (Issue #4928)。
- **製品がない場合**: その経路に収載製品のない薬はコードを持たず、eCS の `nocoded` slice で出力する。
- **使わないもの**: YJ の 7 桁接頭辞はコードとして使わない。`hot7.yaml` にはコードを登録しない。
- **用量による規格**: カタログのコードは標準用量の製品である。FHIR の医薬品は、記載された用量が質量のとき、その用量が整数個分になる製品でコード化する (`rxnorm_scd_selection` の適合規則に固有の `yj_strength_selection.tolerance` (個数の 0.05 %、丸めの許容) を用い、個数は最大 `yj_strength_selection.max_units` (10) 個まで (出典のないモデル上の選択で、何十錠もの 1 回量を製品としてコード化しないためのもの)、個数が最少のもの、つまり用量を割り切れる最大の規格を採る)。`jp_product_for_dose` が `codes/data/yj_strengths.yaml` (薬と経路区分ごとの製品コードと錠剤・カプセル 1 個あたりの規格。同梱リストの規格の列から `scripts/refresh_yj_strengths.py` で生成し、先発品の製品だけを載せる。全規格をテストがリストと照合する) から選ぶ。用量に合う収載製品がないときは製品コードを付けず (eCS の `nocoded` slice)、別の規格の製品は付けない。表にないコードと、質量でない用量 (容量・速度・体重あたり) はカタログのコードのままにする。表のコードはすべて `yj.yaml` にあり、リストの行である (Issue #4297)。

### 3.6 Value set

```yaml
groups:
  diabetes: {space: internal, match: prefix, members: [E11, E10, E13]}
```

- `space` は `internal` (CIF の慢性疾患に保存された形のコード) か `emitted` (国別対応を通した後のコード)。
- `match` は `prefix` か `exact`。
- internal のグループは、疾患 YAML から参照できる名前付き患者状態にもなる。ただし `patient_condition: false` を付けたグループ (データの選択だけに使う。`care_goals.yaml` の治療目標、Issue #4830) は除く。
- 判定ロジックがコードの該当を調べるときは value set を使う。条件にコードのリテラルを書かない。

### 3.7 表示表

```yaml
occupation:
  office: {en: Office worker, ja: 事務職}
```

- 内部 slug をキーにし、slug ごとに言語マップを 1 つ持つ。
- 語彙ごとに表は 1 つ。例:
  - `vocabulary.yaml`: 職業、喫煙、飲酒、来院方法
  - `narrative_imaging.yaml`: 画像検査
  - `lab_display.yaml`: 検査項目とパネル。小文字化した検査トークンをキーにする。言語マップは臨床での略称で、任意の `formal` マップに正式な項目名を持つ。
  - `department_display.yaml`
- FHIR、narrative、LLM プロンプトは同じ表を読む。同じ語彙の 2 つ目の表は作らない。コードを持つ語彙は、表示表ではなくそのコード体系から名称を取る (§5.3)。ただし §5.3 の内部トークンの臨床ラベルは除く。

### 3.8 翻訳表とフレーズカタログ

- **翻訳表。** 生成器が英語の自由文字列で書く名称 (オーダ文字列、薬剤用語) は、翻訳表で英語の文字列を他の言語に対応付ける: `"dvt prophylaxis": {ja: DVT予防}`。§4.3 の自由文字列用の解決関数からのみ読む。コードの表示名は訳さない (それはコード体系自身の `ja`)。データファイルが元になっている文字列も持たない (その文字列は元の場所で言語マップを持つ)。
- **語より句を先に。** 自由文字列用の解決関数は翻訳表のキーを長い順に置き換えるので、複数語の句のエントリはその語のエントリより優先される。オーダ文字列の注記 ("avoid hypotonic fluids"、"under fluoroscopy") は、自然な訳を持つ句のエントリにする。文脈なしでは訳せない英単語 ("avoid"、"under"、"may"、"not") 1 語だけのエントリは置かない: 1 語ずつ訳すと注記が無関係な語の羅列になる。エントリがなければ未訳の句は英語のまま読める (§6 規則 6) ので、句のエントリを足すまでそのままにする。`tests/unit/locale/test_phrase_translation_3266.py` は、プロトコルのオーダ文字列の日本語訳で 1 組の括弧内に空白区切りの語が 3 つ以上並ぶものを拒否する。
- **フレーズカタログ。** ドット区切りの id (`prescription.next_visit`) をキーにした文テンプレートで、`{placeholder}` の引数を取る。`t(key, lang, **kwargs)` で読む。

### 3.9 疾患・encounter プロトコル

疾患 YAML は、自分が持つコードを `icd_codes` (primary / variants / `by_chronic_prefix`)、`implied_chronic_codes`、`sequela_code` で参照する。薬は `drug_id` で、患者状態は value set 名で参照する。表示する文字列 (主訴、注記) はプロトコル自身の中で言語マップとして持つ。encounter condition の YAML も同じ規則に従う。

encounter condition の YAML は診断を、1 つの `icd10_code` か `diagnosis_variants` のどちらか一方で与える (両方・どちらも無しは `EncounterConditionProtocol` が拒否する)。`diagnosis_variants` は受診ごとにコードが変わる condition (軽症熱傷の部位と左右、Issue #3279) の重み付きリストで、各 variant の `codes` は国スロット (`country_slot`: `us`、`jp`) ごとにその国の診断コード体系のコードを持つ。コードは他のコードと同じく検証して登録し (§8)、コードの無い国があれば loader が失敗する。受診のコードは `clinosim.simulator.emergency.ed_diagnosis_code(spec, patient, country=, encounter_id=)` が解決する: 該当する `by_chronic_prefix` があればそれ、無ければ encounter id に対する `determinism.sha_weighted_choice` で選んだ variant (受診の RNG stream から引かない。同じ受診はどの国でも同じ variant を選ぶ) のその国のコード、無ければ `icd10_code`。ガード: `tests/unit/simulator/test_minor_burn_diagnosis_3279.py`、`tests/unit/codes/test_diagnosis_code_coverage.py` (各 variant コードがその国で登録済み)。

慢性疾患が予定する受診 (`condition_schedule.chronic_condition`、例: M17 の膝関節注射の受診、Issue #4693) は、その疾患のコードで診断する: `outpatient._visit_diagnosis_code` が schedule から内部の疾患コードを取り、出力が慢性疾患の再診の診断と同様に患者の国のコードへ写す (`map_diagnosis_code`、米国では M17 は M17.9)。protocol の `icd10_code` は、そのようなトリガーを持たない protocol だけの診断である。ガード: `tests/unit/simulator/test_condition_visit_diagnosis_4693.py`。

外傷の protocol は、コードを持つフィールドをさらに 3 つ持てる (Issue #3258)。いずれも `clinosim/simulator/injury_coding.py` が encounter id の SHA から解決する (入院の RNG stream から引かない)。`icd_codes.sample_variants: true` は、重み付きの `icd_codes.variants` から 1 件を入院ごとに選び、入院時・退院時のコードにする (`stay_primary_code`)。`procedure.by_diagnosis` は入院のコードが要する手術への対応で、protocol の `procedure` の上書き、`none`、またはその 2 つの `by_severity` 選択である (`surgery_for_diagnosis`)。`external_cause.<国スロット>` は副次の外因コードの重み付きリストで、`clinical_diagnosis.external_cause_code` に記録し、encounter-diagnosis Condition をもう 1 件出力する (`external_cause_code`)。リストの無い国は外因を記録しない。JP は、日本の請求実務で外因章を傷病名として記録しないため (一次情報では未確認) リストを持たない。コードは他と同じく登録し (§8)、`tests/unit/codes/test_diagnosis_code_coverage.py` が国ごとの外因コードを検証する。

lab リストの各要素 (`labs`、`add_labs`、`additional_labs`、薬剤モニタリング項目の `test`) は内部のオーダー名で、2 段階で解決する。

1. `observation/reference_data/order_routing.yaml` が、単一の検査でない名前を振り分ける。バイタルサインと問診項目はオーダーしない。画像検査は指定の検査名で画像オーダーにする。名前付きの組 (例: `DIC_panel`) は構成検査ごとのオーダーにする。
2. それ以外は 1 つの検査。`lab_aliases.yaml` が表記 (`K_stat`、`Basic_metabolic_panel`、`Blood_culture_set_1`) を canonical な検査名またはパネルに対応づけ、国のコードマッピングがコードを与える。`_stat` の名前はオーダーの緊急度をそのまま持ち、`_repeat` / `_set_N` は同じ検査の再オーダーである。

プロトコルがオーダーする検査はすべて US コードを持つかパネルである (`tests/unit/modules/observation/test_order_routing.py`)。`ServiceRequest.code.text` は検査の表示名 (`lab_display`、`style="formal"`) で、オーダー名は出さない。

JP の `Immunization` の理由文言は、そのワクチンの接種区分を表す (Issue #3660)。`locale/jp/immunization_schedule.yaml` が各ワクチンに `program` (`routine` が既定、または `voluntary`) と、`voluntary` の場合の任意の `routine_from_age` を与え、`engine.vaccine_program(country, cvx, age_years)` が解決する (他の値は loader が拒否)。FHIR builder は `immunization_fhir.vaccination_routine` (予防接種（定期接種）) または `immunization_fhir.vaccination_voluntary` (予防接種（任意接種）) を出力する。JP 以外の国は `routine` で、このキーを読まない。

| JP ワクチン | program |
|---|---|
| 季節性インフルエンザ、新型コロナ | 65 歳未満は `voluntary`、65 歳以上は `routine` (60-64 歳の障害による例外は表現しない) |
| おたふくかぜ | `voluntary` |
| BCG、四種混合 (五種混合)、MR、水痘、日本脳炎、Hib、肺炎球菌 (小児)、B 型肝炎、ロタ、PPSV23 | `routine` |

Guard: `tests/unit/output/test_immunization_program_3660.py`。

外来の `Encounter.type` は encounter 種別の既定ではなく受診理由で決まる (Issue #3657)。表は `modules/output/fhir_r4/reference_data/encounter_visit_type.yaml`、適用は `encounters/encounter.py` の `_outpatient_type_code`。最初に一致した規則が勝つ:

| 受診 | SNOMED type |
|---|---|
| 主訴 (どちらの言語も、大文字小文字を区別しない) に `vaccination`・`immunization`・`screening`・`予防接種`・`健康診断` を含む、または理由コードが Z23-Z27 | 270427003 Patient-initiated encounter |
| 小児の急性疾患 (`visit_condition_id` が小児スケジュールの `presentations` の項目、`pediatric.calendar.is_acute_illness_condition`) | 11429006 Consultation |
| 主訴が `Follow-up`・`フォローアップ`・`Post-discharge` で始まる、または診断のあるその他の受診 | 185349003 Encounter for check up |

185349003 とした受診は、US 向けでは SNOMED の coding と display を保ったまま (日本向けは §3.4 の処理で coding を外す)、`Encounter.type.text` を simulator の visit type (レコード自身の encounter の `condition_event.visit_type`、Issue #3875) で命名する。同 YAML の `type_text` 表が `by_visit_type` の下に visit type (`chronic_followup`・`chemo_visit`・`post_discharge`・`dialysis_visit`・`rehab_visit`・`wound_care_followup`・`health_screening`・`protocol_visit`・`pediatric_visit`) ごとの英語・日本語の text と、未登録 type 用の中立な `default` (「Follow-up visit」、再診外来) を持つ。言語が欠ければ英語に fallback する。定期健診は小児の健診 (well-child) の text にのみ使い、check-up 語の日本語 display (定期健診外来受診) をフォローアップの text にしない。

Guard: `tests/unit/output/test_encounter_type_3657.py`。`tests/unit/modules/pediatric/test_acute_illness_single_source_3657.py` は、受診記録の理由表の急性疾患 condition を小児 presentations と一致させる。

## 4. 解決関数

利用側は、名称をこれらの関数でのみ解決する。

### 4.1 コード体系 (`clinosim.codes`)

| 関数 | 返すもの | 見つからないとき |
|---|---|---|
| `display(system, code, lang)` | `lang` の表示名、なければ英語 (§4.4) | `None` |
| `code_exists(system, code, *, exact=False)` | 登録の有無 (レジストリだけを読み、所有者の名称ファイルは読まない) | `False`。未知の system は例外 |
| `get_system_uri(system)` / `system_key_for_uri(uri)` | URI ↔ キー (レジストリだけを読む) | `urn:clinosim:<key>` / `None` |
| `data_table(name)` | 専用アクセサのない表の `codes/data/<name>.yaml` (コピー) | `FileNotFoundError` |
| `system_key_for(kind, country)` | ドメインと国に対応するシステムキー | 未知の kind は例外 |
| `is_english_only_system(key_or_uri)` | 表示名が英語のみの体系か (§5.3) | — |
| `withholds_coding_display(key_or_uri)` | その体系の Coding に `display` を付けないか。レジストリのラベルが権威の文言ではなく clinosim 自身の名称である場合 (§5.4) | `False` |
| `load_slug_to_code(system)` | 体系の `slug_to_code:` ブロック | `{}` |
| `code_system(system)` / `system_keys()` | 体系の `CodeSystem` インスタンス (§2.3) / 全体系を走査するテスト用の全システムキー | `None` / — |
| `jp_clins_lab_system(kind)` / `jlac10_display(code, lang)` | JP 検査 CodeSystem URI / JLAC10 表示名 | 例外 / `None` |
| `codes.loinc`: `loinc_display`, `loinc_coding` | LOINC 表示名 / Coding | `None` / display なし coding |
| `codes.loinc`: `loinc_for(kind, key)`, `loinc_map(kind)` | 内部キーの LOINC コード (`codes/data/loinc-maps.yaml`: anthropometric、vital_sign、blood_group、care_level、report、section、apgar、newborn_screen) | 未知の kind / key は `KeyError` |
| `modules.document.narrative.registry.document_loinc(doc_type)` | 文書種別の LOINC コード。`document_type_specs.yaml` に 1 度だけ定義する | 未知の種別は例外 |
| `codes.valuesets`: `concept_group`, `has_condition`, `patient_condition_names`, `code_by_chronic_prefix` | value set の該当判定 | 未知のグループは `KeyError` |
| `codes.drugs`: `resolve_drug`, `get_drug`, `find_drug`, `drug_key(ref)`, `is_same_drug(a, b)` | 薬の同定。同一性キー (カタログ id、なければ正規化した名前) と、2 つの参照が同じ薬か (部分一致は使わない) | 例外 / `None` / `""` / `False` |
| `codes.yj`: `jp_drug_system_key(code)`, `is_verified_yj(code)` | JP の薬剤コードの形式 (YJ、HOT7 / HOT9 / HOT13) に対応するレジストリキー / YJ コードが国の YJ マスタにあるか | `hot9` / `False` |
| `codes.drugs`: `route_class(route)`, `jp_drug_code(drug, route)`, `jp_drug_code_table(route)` | オーダ経路の経路区分 / 薬と経路に対応する JP の YJ 製品 | `""` / `None` / エントリなし |
| `codes.drugs`: `drug_display(ref, lang)` | 薬の id・名前・別名 (なければ先頭語の最長一致) のカタログ名を `lang` で、なければ英語で返す | `None` |
| `codes.drugs`: `identify_drug(text)`, `drug_classes(ref)` | 自由文字列の薬剤名が指すカタログの薬 (id / 名前 / 別名の完全一致、先頭語、含まれる最長の名前・別名の順。ASCII は単語境界で照合) / 薬の分類 (ドット区切りの上位分類を含む) | `None` / `()` |
| `codes.drugs`: `drug_ref(name_or_id)`, `has_drug(meds, drug_id_or_class)`, `medication_matches(med, drugs, classes)` | 名前・別名・自由文字列が指すカタログの `drug_id` / 投薬記録にその薬またはその分類の薬があるか (`drug_id`、なければ名前で判定) | `""` / `False` |
| `codes.icd10`: `icd10_system(country)`, `icd10_display(code, country, lang)`, `condition_short_name(code, lang)`, `condition_label(code, country, lang)`, `medis_disease_keyno(icd)` | 国の ICD-10 体系 / 正式表示名 (JP の日本語は MHLW 2013 の名称をそのまま) / 臨床略称 (`condition-short-name.yaml` のうちコードの先頭に一致する最長のキー。細分類が分類より先、Issue #3259) / 文章と `Condition.code.text` に使う名称 (略称、なければ正式表示名。JP が出力するコードには、分類表の記法 — ＜＞、［］、†/＊、（症）、「，詳細不明」、全角数字 — を含まない日本語の略称が必ずある。MHLW の名称は `coding.display` にのみ使う) / MEDIS 病名管理番号 | キー / `None` / `None` / `None` / `None` |
| `locale.loader.resident_insurer_number(country, scheme, prefecture, city)` | 居住地を担当する保険者の JP 保険者番号 (Issue #3015): `identity.yaml` の `payers[scheme]` の各エントリが担当する `prefecture` (国民健康保険は `city` も。政令指定都市は `ward_suffix` を付け、横浜市西区のような区の住所を市の保険者に解決する) を持ち、identity provider と FHIR Coverage builder の両方がこの関数で解決する | `""` |
| `modules.document.narrative.renderers._shared_helpers`: `chronic_condition_code(code, country, sex)`, `chronic_condition_label(code, country, lang, sex)`, `diagnosis_coded(code, country, lang, sex)` | ナラティブと LLM コンテキストでの CIF 診断コード (慢性疾患と受診の診断。どちらも内部コード。Issue #2994、#3259): 出力するコード (`map_diagnosis_code`) / 文章中の名称 (`condition_label`。SOAP の問題、併存疾患、救急外来診断、入院理由) / コード付き一覧 (既往歴、入院・退院時診断、死亡診断書・死亡時サマリー) の `(出力コード, 名称)`。名称は `narrative_labels.coded_diagnosis_name` で言語ごとに選ぶ (英語: 正式表示名、日本語: 臨床名)。ナラティブは内部コード、内部キーのカテゴリ名、MHLW 分類表の名称を出さない | コード / `None` / `(code, code)` |
| `codes.procedures`: `procedure_code`, `procedure_type_display`, `procedure_code_display` | 処置コードと処置名 | `""` / 人間可読化した type / `None` |
| `modules.document.narrative.renderers._shared_helpers`: `resolve_procedure_display(proc, lang)`, `procedure_prose_name(proc, lang)`, `procedure_names(procedures, lang, admission=, day=)` | ナラティブでの CIF 処置 (コードのみ、AD-30) の名称 (Issue #3246): 手術記録が使うコード表示名 (K コード、次に CPT) / 文中の処置名 (カタログの臨床名、なければコード表示名) / 一覧の重複のない文中名 (指定時はその入院日に開始した処置のみ)。ナラティブは `procedure_name` / `name` キーを読まない | カタログ名、なければ人間可読化した type / 同左 / `[]` |
| `codes.ucum`: `ucum_code`, `ucum_quantity`, `ucum_prose` | UCUM コード / FHIR Quantity / 文章中の単位表記 (`mm[Hg]` → `mmHg`、`{INR}` → `""`、`{events}/h` → `events/h`) | 単位をそのまま返す |
| `modules.observation.engine.reported_lab_value(lab_name, value, unit, country)`, `reported_lab_results(lab_results, country)` | 国が報告する単位での検査値 (Issue #3011): `locale/<cc>/reference_range_lab.yaml` の `reporting_units` (`{unit, from, factor, decimals}`、例: JP の CRP mg/L → mg/dL) が内部値を換算し、その検査項目の `ranges` は報告単位で書く。CIF・フラグ・閾値は内部単位のまま、FHIR Observation・叙述の文脈・入院経過の要約は換算後の値を報告する | 値と単位はそのまま |
| `codes.prefectures.prefecture_code(name)` | JIS X 0401 コード | `""` |
| `codes.snomed_concepts` | ロジックで使う名前付き SNOMED 概念 | — |
| `codes.snomed`: `snomed_display(code, lang)`, `snomed_for(kind, key)`, `load_snomed_map(kind)`, `snomed_for_phrase(text)` | SNOMED 表示名 / 内部キー → コード (`route`、`severity`、`abo`、`rh`、`antibody_screen`、`cchd_site`、`encounter_type`、`oxygen_device`、`consciousness_level`、`stage`、`procedure_category`、`order_category`、`specimen_type`、`newborn_screen`、`laterality`、`coronary_vessel`、`arterial_access_site`、`central_vein`。`codes/data/snomed-maps.yaml`) / 処置・オーダの自由文字列 → コード (`codes/data/procedure-phrase-to-snomed.yaml` で最初に合う語句) | `None` / `None` / `KeyError` / `None` |

`lookup(system, code, lang)` は、見つからないときに `""` を返す `display(...)` で、コード自身は返さない。新しいコードでは `display(...) or <明示的な代替>` を使う。

### 4.2 国別対応・表示表 (`clinosim.locale.loader`)

| 関数 | 返すもの |
|---|---|
| `load_code_mapping(domain, country)` | その国の内部名 → コード |
| `lab_code(lab_name, country)` / `lab_codes(lab_name)` | `(system_key, code)` / 全ロケールのコード |
| `lab_order_targets(name)` (`clinosim.modules.observation.order_routing`) | プロトコルの lab リスト要素が出すオーダー (§3.9) |
| `map_diagnosis_code(code, country, sex, chronic_codes)` | 内部の診断基本コード → その国の ICD コード (`code_mapping_diagnosis.yaml`、性別で分かれる leaf を含む)。対応が無ければコード自身。患者の問題リストのコードを `chronic_codes` に渡すと、その国の分類が他のコードと組み合わせるコードは組み合わせコードで返る (`combined_diagnosis_code`、規則ファイル `locale/<cc>/diagnosis_combinations.yaml`、kind `reference`。US のみ: `I10` と `N18` は `I12.9`、透析または末期の項目があれば `I12.0`、心不全も伴えば `I13.0` / `I13.2` (ICD-10-CM ガイドライン I.C.9.a.2)。腎疾患なしで心不全を伴う `I10` は `I11.0` (ガイドライン I.C.9.a.1)。記録は `I10` のままで出力コードだけが変わる。JP はファイルが無く変わらない)。問題リストまたは受診の診断を変換する箇所はすべてリストを渡す (FHIR は全記録にわたる患者のリスト `problem_codes_for_coding`、ナラティブはその時点のリスト `patient_problem_codes`) (Issue #5089、#5104、ガード: `tests/unit/locale/test_hypertensive_ckd_combination_5089.py`) |
| `vocab_display(vocab, slug, lang, *, fallback)` | 語彙の表示名 (`vocabulary.yaml`) |
| `narrative_label(section, key, lang, fallback)` | narrative のラベル |
| `oxygen_device_label(device, lang)` | 酸素投与デバイスの臨床ラベル (§5.3)、なければ SNOMED CT の表示、なければ `""` |
| `imaging_exam_display(exam_id, lang)` (`clinosim.modules.imaging.display`) | 画像検査名。`body_sites.yaml` の検査手技の LOINC 英語正式名または画像検査の LOINC コードはレジストリの表示名にする (Issue #3399)。それ以外は `imaging_exam_table_display`。`body_sites.yaml` の索引は `imaging` が持つ (Issue #4139) |
| `imaging_exam_table_display(exam_id, lang)` | 画像検査名を画像検査表 (`narrative_imaging.yaml`) だけから引く (Issue #4139) |
| `lab_display(name, lang, *, style, fallback)` | 検査項目・パネル名。narrative、LLM テキスト、`DiagnosticReport.conclusion` には `style="prose"`、標準コードのない項目の FHIR `code.text` には `style="formal"`。コードのある `Observation.code.coding.display` は権威の表示名のまま |
| `order_test_display(test, lang)` | オーダー理由 (`clinical_intent_ja`、`ServiceRequest.reasonCode.text`) に書く検査名 (検体検査・パネル・画像検査): `lab_display`、なければ `imaging_exam_table_display` (Issue #3024)。オーダーが名指す検査名に画像検査の LOINC 英語正式名・コードは無いので、結果は `imaging_exam_display` と同じ (Issue #4139、ガード `tests/unit/modules/imaging/test_imaging_display_4139.py`) |
| `department_display(dept, lang)` / `department_specialty_snomed(dept)` | 診療科名 / 専門科コード |
| `role_display(role, lang, *, facet)` | 職種の名称・接尾辞・資格 |
| `chronic_followup_vitals(code)` / `visit_vitals(key)` / `chronic_followup_interval_months(codes, country)` / `load_chronic_followup_interval_overrides(country)` | フォローアップ予定のデータ (国ごとの間隔 `locale/<cc>/chronic_followup_interval.yaml` が共有の間隔に代わる、Issue #5057)、予防接種受診で測るバイタル |
| `t(key, lang, **kwargs)` (`clinosim.locale.i18n`) | フレーズ。未知のキーは `""` (キーそのものは返さない) |
| `locale.localized`: `localized(entry, lang, *, fallback)`, `localized_field(record, base, lang, *, fallback)`, `label(catalog, section, key, lang, *, fallback)` | 言語マップ、`<base>_<lang>` フィールド、語彙カタログから値を選ぶ唯一の処理 (§6)。`t`、`resolve_localized_display`、`resolve_text` はこれに委譲する |
| `locale.table`: `LocalizedTable.get(key, lang, *, fallback)`, `localized_tables()` | すべての表示表・翻訳表を読む基底クラス (§2.3)。`vocab_display`、`imaging_exam_table_display`、`prompt_label`、`narrative_label` はこれに委譲する。`localized_tables()` はテスト用に全表を列挙する |

### 4.3 自由文字列の名称 (`clinosim.locale.free_text`)

生成器に英語の自由文字列として届き、コードもカタログ id も持たない名称に使う。名称の種類ごとに、専用の表を読む解決関数を 1 つ持つ。

| 関数 | 表 | 返すもの |
|---|---|---|
| `localize_drug_name(name, lang)` | 薬カタログの名前と別名、剤形の変種 (`load_drug_display_dict`) | `lang` の名称。`lang` のエントリが無ければ入力のまま。訳語が既に文字列中にある名前はそのまま残す (一般名を併記した商品名) |
| `localize_procedure_name(name, lang)` | 処置の語句と画像検査 (`load_procedure_display_dict`)。オーダ文字列全体を先に試し (支持療法オーダの `type: detail` キー。語句が種別の名称と詳細のパラメータを持つ。Issue #3398)、次にコロン以降の詳細、種別が名称を持つオーダ分類の複合文字列では分類名のみ、それ以外は自由文字列の翻訳を使う。疾患プロトコルの `admission_orders.supportive` は全項目に `clinosim_procedure_phrase.yaml` の語句が必要 (ガード `tests/unit/locale/test_supportive_order_phrases_3398.py`) | 同上 |
| `localize_dose_text(text, lang)` | `clinosim_procedure_phrase.yaml` の `dose_phrases` (`load_dose_phrase_dict`)。用量文字列全体を先に試し (`localize_drug_name` では「薬剤 用量」オーダ文字列の末尾でも)、速度変更のスラッグ (`increase_rate_by_20%`) は指示文として、それ以外は用量・経路・頻度の用語 (`med_terms.yaml`)。疾患プロトコルの `dose` 文字列は英単語なしで描画されること (ガード `tests/unit/locale/test_dose_phrases_3428.py`、Issue #3428)。外来・救急プロトコルの用量・頻度文字列も同様 (ガード `tests/unit/locale/test_jp_sig_terms_3562.py`、Issue #3562)。用語キーは大文字小文字を区別せず照合する (3 文字以下の全大文字キー `PRN` `PO` `IV` を除く。保存値 `weekly` が `WEEKLY` に一致する) | `lang` の用量文。英語は入力のまま |
| `localize_dose_text(text, lang)`、期間サフィックス | `localize_dosage_terms`: `x` の後の空白の有無を問わず期間サフィックス `x<N> day(s)` (`x10 days`・`x 10 days`・`x1 day`) を、単語単位の用語より先に `<N>` と `med_terms.yaml` の `days` 用語 (`10日間`) へ一括で置換する。翻訳後の用量に `x<N>` は残らない。ガード `tests/unit/locale/test_dose_duration_4160.py`。`tests/unit/locale/test_dose_phrases_3428.py` の用量文走査は simulator と全モジュールの reference_data を対象とする (Issue #4160) | `lang` での用量テキスト。英語はそのまま |
| `localize_allergen_name(name, lang)` | アレルゲン・物質名 (`load_allergen_display_dict`) | 同上 |
| `localize_free_text(text, lang)` | すべての表 (`load_narrative_display_dict`) と用量・経路・頻度の用語 (`med_terms.yaml`) | 同上 |
| `localize_dose_text(text, lang)`、投与間隔トークン | reference-data の `japan` キー配下のプロトコル用量文・腎調整文に書かれるすべての間隔トークン (`q<N>h`、`q<N>-<M>h`) は `med_terms.yaml` に `ja` スロット付きの項目を持ち (`q24h` は `24時間毎`)、語ではない句 (`monitor levels`) は `dose_phrases` に文全体の項目を持つ。これにより、ローカライズ後の JP 用量に ASCII の間隔トークンが残らない。ガード `tests/unit/locale/test_jp_interval_tokens_4395.py` (Issue #4395) | `lang` での用量文。英語はテキストをそのまま保持 |

コードやカタログ id を持っている呼び出し側は §4.1 を使う。これらの関数はコードの表示名を訳さない。

### 4.4 `display` がコードを解決する順序

基底クラス `CodeSystem` (§2.3) が、すべての体系をこの順序で解決する。

1. 体系内の完全一致。
2. 体系の `parents` フックが返すコード (`E11.9` → `E11`)。コードを一般化したもので、そのコードについても正しい。
3. 体系の参照兄弟体系 (§3.3) で 1〜2 を繰り返す。
4. それでも無ければ `None`。より詳細な子コードの表示名を、粗いコードに使うことはしない。生成器が引くカテゴリは、カテゴリ自体を登録する。

エントリの言語は §6 で選ぶ。要求言語、参照兄弟体系にある同じコードの要求言語、英語、`None` の順。

### 4.5 出力の補助関数

| 関数 | 用途 |
|---|---|
| `modules.output.fhir_r4.lib.common.dual_slot_concept(system_key, code, lang, *, text, fallback_display)` | コード付き CodeableConcept すべて (§5.3) |
| `modules.output.fhir_r4.lib.common.system_coding(system_key, code, lang, *, fallback_display)` | `text` を持たない Coding 型の要素 (`Encounter.class` など、§5.3) |
| `modules._shared.practitioner_name(staff_id, roster_map)` | 医療者の表示名。見つからなければ `""` |
| `modules.validator.event_refs.event_ref_kind(value)` | `disease_id` / ground truth の値の名前空間 |

国の出力言語は `countries.lang_for(country)`、CIF の `<base>_<lang>` フィールドは `localized_field` で読む。

#### 投与薬の表示名 (叙述文書)

支持療法オーダーは `"<type>: <detail>"` で保存される (`IV_fluid` 行の輸液の薬剤オーダーは `<detail>` のみ、Issue #4398)。`<type>` は多くの場合カテゴリ名 (`antipyretic`、`IV_fluid`) だが、薬剤そのもの (`lactulose: 30mL PO TID if encephalopathy`) のこともある。叙述文書は接頭辞を自前で除去せず、投薬行 (MAR 投与・処方) から薬剤名を出す箇所はすべて `modules.document.narrative._drug_names` を通す。

| 関数 | 用途 |
|---|---|
| `administered_drug_key(row)` | 薬剤の識別子。`drug_id`、なければオーダー文の catalog id |
| `administered_drug_label(row, lang)` | `lang` での薬剤名と用量。カテゴリ接頭辞は落とし、薬剤の接頭辞は名前として残し、モニタリング目標の節は除く (`document/reference_data/administered_drug_name.yaml` の `order_detail_cuts`)。文が薬剤を示さない場合は `drug_id` の catalog 名 |
| `administered_drug_name(row, lang)` | `lang` での薬剤名のみ (用量なし) |

`tests/unit/modules/document/narrative/test_administered_drug_name_3560.py` が、`modules/document` 配下で `_drug_names.py` 以外が `strip_protocol_prefix` を呼ぶと失敗する。

## 5. 多言語対応

### 5.1 出力言語

- **国から決める。** 出力言語は国から決まる: `clinosim.countries.lang_for(country)`。元データは `locale/shared/country_language.yaml`。大文字小文字は区別せず、対応のない国は英語になる。
- **国の規則は言語の規則ではない。** `countries.is_jp` / `is_us` を調べるのは、国ごとの規則 (診療報酬コード、プロファイル、JP 専用の section) に限る。表示言語を選ぶために国を調べたり、言語をリテラルと比較したりしない。
- **言語タグ。** `lang` を受け取る関数は、すべて同じ方法 (`countries.normalize_lang`) で正規化する。小文字にする。国コードはその言語にする (`"JP"` → `ja`)。地域付きのタグは主タグに落とす (`ja-JP` → `ja`)。空なら `en`。`codes` 層と `locale` 層は、この 1 つの正規化を共有する (§11)。

### 5.2 データの形

- **YAML の翻訳対象の文字列**は言語マップにする (§3.1 の 4)。`x_ja if is_jp(...) else x_en` のような書き方はしない。
- **CIF のフィールド** (YAML ではなく Pydantic のレコードのフィールド) で言語ごとの文字列を持つものは、英語を `<base>`、他の言語を `<base>_<lang>` にし、`localized_field` で読む (`<base>_en` も受け付ける)。
- **新しい言語**は、データに `<lang>` キーを足すだけで追加できる。コードの変更は要らない。

### 5.3 英語のみのコード体系 (dual slot)

`is_english_only_system` は LOINC、SNOMED CT、HL7 terminology、`http://hl7.org/fhir/`、DICOM、UCUM、IHE の format code、CDC の Healthcare Service Location コードを対象にする。これらの体系では次のとおりにする。

- **JP 出力**: `coding.display` は英語の正規表示名にし、日本語のラベルは `CodeableConcept.text` に入れる。coding の中に日本語の display を入れると検証エラーになる。
- **それ以外の体系**: JP Core、JP-CLINS、MEDIS、YJ、clinosim 独自の体系は、出力言語の表示名をそのまま使う。
- **作る場所**: 出力する箇所で `dual_slot_concept` を使って作る。後処理の walker で後から埋めることはしない。
- **読みにくい推奨用語の言い換え**: SNOMED CT の推奨用語が人には読みにくい場合 ("Non - drinker") は、`locale/shared/snomed_text_wording.yaml` (kind `display-table`、概念の識別子をキーにした言語マップ) に clinosim の文言を置く。`CodeableConcept.text` (`dual_slot_concept` の既定) と本文 (`snomed_text`) はこの文言を使い、無ければ推奨用語を使う。`coding.display` は常に推奨用語のまま (Issue #4954。ガード: `tests/unit/locale/test_snomed_text_wording_4954.py`)。
- **Coding 型の要素**: 型が `Coding` の要素 (`Encounter.class`、`classHistory.class`) には `text` がない。`system_coding` で作り、どのロケールでも英語の表示名を入れる。
- **HL7 の語彙**: 生成器が出力する HL7 CodeSystem には、それぞれコードをキーにしたレジストリファイルがある (`hl7-v3-actcode`、`hl7-v3-actpriority`、`hl7-observation-category`、`hl7-condition-category`、`hl7-v3-participationtype`、`hl7-diagnosis-role`、`hl7-organization-type`、`hl7-observation-interpretation` …)。日本語ラベルはコードで引き、英語の表示名では引かない。
- **LOINC**: `loinc.yaml` は LOINC の文言も翻訳も持たない (英語名は同梱の LOINC ファイルから読む)。LOINC のライセンスは、LOINC の内容を翻訳する前に Regenstrief への通知を求め、翻訳を Regenstrief に帰属させるため (Issue #4932)。LOINC コードの横に出す日本語は、clinosim 自身の概念に対する clinosim 自身の表現である。`clinosim-observation-label.yaml` は clinosim の概念キーで引き、その概念に付ける LOINC コードを持つ。`codes.loader.display` は、英語以外の言語で LOINC コードを引くときにこれを読む (`clinosim.codes.concept_labels`)。使うのは `CodeableConcept.text` とナラティブの文言だけで、`coding.display` にはしない。CIF には英語の LOINC 表示名だけを保存する。第三者の `EXTERNAL_COPYRIGHT_NOTICE` を持つコード (同梱した `LoincTableCore.csv` の `EXTERNAL_COPYRIGHT_NOTICE` 列。PHQ-9 とその項目、GAD-7、Braden、Barthel など) の日本語は、clinosim が付けた尺度や合計点の短い名前か、番号つきの項目ラベル (「PHQ-9 項目1」) だけである。尺度の項目や選択肢の文言は日本語にせず、Braden の下位項目は英語の LOINC 名を表示する。質問コードと選択肢コードには、LOINC の文言の訳ではなく短い概念ラベルを付ける。実行時の引きは互換のため LOINC コードの逆引きで、保存するデータは clinosim の概念をキーにする。告知は `NOTICE` (`clinosim/codes/third_party_notices.yaml`) にある。
- **コードを持つ語彙のラベル**: コード付き概念の `text` ラベルは、その概念のコードの横にある言語マップから取る。生成器がコードに対応付けた内部の英語トークン (`PO` などのオーダ経路、`BID` などの頻度) を持つ場合は、そのトークンの翻訳表 (`locale/shared/fhir_text_translations.yaml`) から取り、英語ではトークンをそのまま使う。同様に、臨床での書き方がコード体系の表示と異なる内部トークンの語彙は、トークンをキーとし言語マップを持つラベル表を 1 つ持つ。酸素投与デバイスは `llm_prompt_labels.yaml` の `oxygen_device` (`oxygen_device_label`。SNOMED CT 336623009 "Oxygen nasal cannula" に "nasal cannula" / 鼻カニューラ)。このラベルを `text` と narrative の文言に使い、`coding.display` はコード体系の表示のまま。言語ごとの別表は使わない。

### 5.4 表示名を付けない体系 (CPT)

表示文言がライセンス対象で、そのライセンスが確認できていないコード体系は、`metadata.coding_display: false` で登録する (CPT、`cpt.yaml`)。レジストリのラベルは clinosim 自身の平易な名称であり、権威の descriptor をそのまま写してはならない。`withholds_coding_display` がこれを返し、`system_coding` と Procedure ビルダーは `coding.display` を出力しない。名称は `CodeableConcept.text` に入れる。権威の表示名と照合する検証器 (CPT を含む US Core 9.0.0) は、display のない coding を受理し、それ以外の文言を拒否する。ライセンス対象の体系を新しく足すときも同じ規則に従う。

### 5.5 US Core 用の追加 coding

clinosim が全国共通で出すコードが US Core の value set に無い場合、`codes/data/us-core-terminology.yaml` に US Core が受理するコードを書き、`fhir_r4/lib/us_core_terminology.us_core_coding` が US Core を適用する国 (`profile.uses("us_core")`) にだけそれを返す。ほかの国は従来の単一 coding のままである。現在は手術室の `Location.type` (CDC HSLOC) と `PractitionerRole.code` に足す SNOMED CT coding である。

## 6. フォールバック規則

§4 のすべての解決関数に、両方の層で共通に適用する。

1. **順序**: 要求された言語 → 英語 → 呼び出し側が**明示的に**渡した代替値。
2. **代替値にしてはいけないもの**: 英語以外の別の言語 (英語出力に日本語など)、引いたキー、生のコード、生の id、生の slug。
3. **コードや id が見つからない**ときは、解決関数は `None` / `""` を返す。何を表示するかは呼び出し側が決めて明示的に渡すか、要素ごと省く (「捏造より沈黙」)。
4. **slug の人間可読化**: slug の `_` を空白に置き換える処理は、内部 slug の表示表の最後のフォールバックに限って使える。例: `imaging_exam_display`、`procedure_type_display`、`department_display`、`lab_display`、`narrative_complications.yaml` の合併症名は未知の slug を人間可読化する。使えるのは、生成器が出力する slug がすべて表にあることを unit test で確認している場合だけ。`.title()` で語頭を大文字にした slug は使わない。
5. **英語のエントリが欠けている**のはデータのバグで、テストで検出する。英語以外のエントリが欠けている場合は英語にフォールバックする (規則 1)。
5a. **意図的に空のエントリは「欠落」ではない**: 言語スロットが `""` で存在する場合 (例: 日本語の `list_sep.sentence_gap`。句点の後に空白を入れないため) は、その言語では `""` を返す。英語にフォールバックするのはスロットが無い (または文字列でない) 場合だけ。§4 の言語マップを読む解決関数はすべて `locale.localized` (空と欠落を区別したい呼び出し側は `localized_or_none`) で値を選ぶ。要求言語のスロットを真偽値で判定してはいけない。両方の場合を `tests/unit/locale/test_empty_phrase_3339.py` が固定する。
6. **表にない自由文字列**は英語のまま残す。自由文字列用の解決関数 (§4.3) は入力をそのまま返す。
7. **FHIR 出力での測定値の保留理由と用量表記。** 測定値やしきい値だけの保留理由 ("K 5.8 mmol/L"、"SBP < 90") は表に項目がないため、FHIR アダプタが `measured_hold_reason(reason, country)` で言葉にし、用量の単位は `dose_text_notation(text, country)` でカルテ表記にする (`mcg` は `μg`、末尾の `.0` は付けない)。規則は言語ごとのデータとして `clinosim/modules/output/fhir_r4/reference_data/emitted_text_notation.yaml` に置き、規則のない言語は原文のまま。ガード: `tests/unit/output/test_adapter_low_gaps_4765.py`。

## 7. 拡張の手順

### 7.1 新しいコード体系・権威

1. コードを照合する (§8)。
2. `codes/data/<system-key>.yaml` を足す (§3.3)。ファイルに URI が無ければ `_BUILTIN_URIS` にキーを足す。
3. フックや独自の参照が要る権威なら、`codes/<authority>.py` に `CodeSystem` のサブクラスを足し (§2.3)、§2.2 と §4.1 に載せる。要らなければレジストリファイルだけで素のインスタンスになる。
4. 権威がスナップショットを公開していれば、スナップショットとそのテストを足す。
5. 表示名が英語のみの体系なら `is_english_only_system` に足す。

### 7.2 新しい言語

1. その言語を使う国を `locale/shared/country_language.yaml` に対応付ける。
2. 表示したい言語マップに `<lang>` キーを足す。対象はコード体系レジストリ、カタログ、表示表、翻訳表、フレーズカタログ。
3. 網羅テスト (§10) を流す。新しいキーの無いエントリは英語にフォールバックする。コードの変更は無い。

### 7.3 新しい国

1. 言語を対応付ける (§7.2)。
2. コード体系が異なるドメインごとに `locale/<cc>/code_mapping_<domain>.yaml` を足し、`system_key_for` にその国の行を足す。
3. 国の規則 (プロファイル、診療報酬コード) は国で判定し、言語では判定しない (§5.1)。

### 7.4 新しい語彙

1. コードを持つ語彙はコード体系として扱い (§7.1)、ラベルもそのレジストリファイルに置く。
2. コードを持たない語彙は、表示表 `locale/shared/<vocabulary>.yaml` を 1 つ (§3.7、すべての slug に `en`) 足して `LocalizedTable` (§2.3) として読み、入口の関数を 1 つ §4.2 に載せる。

## 8. コードの追加・変更手順

1. 登録の前に**権威ソースで照合する**。

   | 体系 | 照合先 |
   |---|---|
   | ICD-10-CM | NLM / CMS |
   | ICD-10 | WHO browser |
   | LOINC | loinc.org または tx.fhir.org `$lookup` |
   | SNOMED CT | tx.fhir.org `$lookup` / SNOMED browser |
   | RxNorm | RxNav |
   | YJ / HOT | MHLW 薬価基準収載品目リスト |
   | JLAC10 | JSLM マスタ |
   | CPT | AMA CPT |
   | K コード | MHLW 診療報酬点数表 |
   | HL7 | THO |
   | JP Core / JP-CLINS の URI | パッケージの fixedUri |

2. `codes/data/<system>.yaml` に**登録する**。`en` は権威ソースの表示名と一致させる。
3. その体系にスナップショットがある場合は、`codes/authoritative/` の**スナップショットを更新する**。
4. そのコードを使う**対応表やカタログのエントリを足す** (§3.4〜3.6)。
5. **網羅テストを流す**: 診断の網羅テスト、権威スナップショットのテスト、システム URI の網羅テスト。
6. **プルリクエストに出典とそのライセンスを書く。** 出典 (組織、版またはバージョン、コードと文言を取得したファイルまたはサービス) と、出典が公表しているライセンスの名称と URL を書き、ライセンスを確認できていない出典はその旨を明記する。ライセンスを確認していない出典の記述文 (表示名、同義語、定義) は貼り付けない。スナップショットの追加・変更やコード体系の追加は [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) にも記録する。

## 9. 禁止パターン

- `clinosim/codes/` の外にコード体系 URI の文字列リテラルを書く。`get_system_uri` を使う。例外は URI の系統を表す接頭辞リストだけ。
- `clinosim/codes/` の外で `codes/data/*.yaml` を直接読む、または `clinosim.codes.loader._load_system` を import する。ソースごとのアクセサか `data_table` を使う。
- ある権威の参照規則を、その権威のアクセサの外で実装する (§2.2)。
- Python の比較式にコードのリテラルを書く、またはコードや表示名を Python の dict・list・enum に持つ (CPT、LOINC、SNOMED、ICD、YJ、HL7 …)。value set、カタログ、レジストリファイル、名前付き概念を使う。唯一の例外は、登録済みのコードに型付きの名前を付けるだけで、全メンバーを読み込み時にレジストリファイルと照合する enum (`codes/hl7_encounter.py`)。
- 同じ語彙やコード対応の 2 つ目の表を作る。語彙自身の表の横に置く言語別の表も含む。
- 薬・検査・病態を自由文字列の部分一致で同定する。カタログ id、正規の検査名、value set を使う。自由文字列から薬を同定してよいのは `identify_drug` だけ。
- 表示を選ぶために言語をリテラルと比較する (`lang == "ja"`、`lang != "ja"`)、または `is_jp` で選ぶ。§4.2 を使う。
- YAML のフィールド名に言語を入れる (`title_ja`)、翻訳表以外で表示文字列を YAML のキーにする、コードの値を引用符で囲まない。
- 出力に届く slug に `.title()` や素の `replace("_", " ")` を使う (規則 6.4 の場合を除く)。
- コードの表示名を、コード体系自身の `ja` 表示ではなく自由文字列用の解決関数 (§4.3) で訳す。
- 新しいコードで `lookup(...)` を使う。代替値が見える `display(...) or <明示的な代替>` を使う。

## 10. 強制の仕組み

| ルール | テスト |
|---|---|
| ここに書いた関数とファイルが実在し、逸脱は Issue を指す | `tests/unit/docs/test_code_mapping_spec_2342.py` |
| URI とコードデータは `clinosim.codes` 経由のみ | `tests/unit/codes/test_codes_lint_guard_2266.py`、`tests/unit/codes/test_system_uri_coverage.py`、`tests/unit/codes/test_hl7_uri_registry_2349.py`、`tests/unit/codes/test_registry_uris_2265.py` |
| 正規 URI がプロファイルの fixedUri と一致 | `tests/unit/codes/test_registry_uri_pin.py` |
| レジストリの表示名が権威と一致 | `tests/unit/codes/test_display_matches_authoritative.py` |
| 出力するコードが登録済み | `tests/unit/codes/test_emitted_diagnosis_registered_2429.py`、`tests/unit/codes/test_procedure_codes_registered_2340.py` |
| 日本語の診断名 (文章) が分類表の記法を含まない、JP のコードが MHLW のコード | `tests/unit/codes/test_jp_prose_names_3259.py` |
| 見つからないときにコードをそのまま返さない | `tests/unit/codes/test_no_code_echo_2416.py` |
| 英語のみの体系の dual slot | `tests/unit/codes/test_dual_slot_2276.py` |
| 選択 API とフォールバック順序が 1 つ | `tests/unit/locale/test_localized_api_2395.py` |
| 言語を直接選ばない | `tests/unit/locale/test_no_direct_language_selection_2397.py` |
| 言語をリテラルと比較しない (ラチェット: 残っている箇所は是正する Issue に紐づけて固定) | `tests/unit/locale/test_no_language_literal_comparison_2455.py` |
| 出力層で表示名の検索に `"en"` / `"ja"` を固定で渡す箇所は理由 (英語専用・米国専用のコード体系、英語へのフォールバック、日本専用プロファイル、言語別フィールド、照合用) とともに固定する。`"ja" if ... else "en"` は使わない | `tests/unit/output/test_fhir_language_literals_3180.py` |
| 叙述文書のレンダラ (`clinosim/modules/document`) で検索に `"en"` / `"ja"` を固定で渡す箇所は理由 (英語へのフォールバック、言語別フィールド、照合用) とともに固定し、本文は文書の言語 (`ctx.target_lang`) で書く。`"ja" if ... else "en"` は使わない | `tests/unit/modules/document/test_document_language_literals_3196.py` |
| 残っている言語接尾辞付きの YAML フィールド (§11) は `<base>_ja` と `<base>_en` を対で持つ | `tests/unit/locale/test_localized_field_shape_2398.py` |
| 日本語以外の出力に日本語を出さない、Python に日本語リテラルを書かない | `tests/unit/modules/document/test_no_japanese_fallback_2273.py`、`tests/unit/repo/test_no_japanese_literals_2277.py`、`tests/unit/modules/document/test_narrative_literals_2400.py`、`tests/unit/repo/test_module_literals_2406.py`、`tests/unit/repo/test_simulator_literals_2405.py`、`tests/unit/output/test_fhir_lib_literals_2402.py`、`tests/unit/output/test_fhir_lab_condition_literals_2403.py`、`tests/unit/output/test_fhir_emitter_literals_2404.py` |
| 第三国を米国扱いしない | `tests/unit/modules/population/test_third_country_fallbacks_2203.py` |
| `CodeSystem` / `LocalizedTable` の処理を上書きしない。表示表のすべてのエントリが英語を持つ | `tests/unit/codes/test_code_system_base_2470.py`、`tests/unit/locale/test_localized_table_2471.py` |
| すべてのデータ YAML が置き場所に合った `metadata.kind` を持ち、`clinosim.datafiles` で読まれる (設定ファイルは除く) | `tests/unit/repo/test_data_yaml_conventions_2465.py` |
| プロトコルがオーダーする検査はコードを持つかパネル (§3.9) | `tests/unit/modules/observation/test_order_routing.py` |

## 11. 既知の逸脱

この仕様に沿っていない箇所は、解消する Issue とともにここに挙げる ([#2452](https://github.com/TomoOkuyama/clinosim/issues/2452) でこの改訂に準拠させた)。

なし。コードベースはこの仕様に準拠している。
