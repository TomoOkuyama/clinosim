# 国プロファイル仕様 — 国ごとの違いの表し方

**Status:** Active (2026-11-10 に設計を採用。移行は Issue で追跡)。
**対象:** 国を追加する人、国ごとの挙動を変える人、国で分岐するコードに触れる人。
**位置付け:** [`implementation-rules.ja.md`](implementation-rules.ja.md#グランドデザイン-コードとデータの分離)
のグランドデザインを国について具体化する仕様。コード体系・表示文言・多言語化は
[`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md)、
YAML の読み込みと検証は
[`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)
に従う。

## 1. 原則

国ごとの違いは**データ**であり、**国プロファイル**で選ぶ。コードは汎用のロジック
を持ち、ある国だけのアルゴリズムが要るときは、プロファイルが選ぶ名前付きの実装
として持つ。共通の流れは「日本か?」を問わず、プロファイルに値・機能・実装を問う。

| 国で何が違うか | 置き場所 | 例 |
|---|---|---|
| 値: コード・表示文言・閾値・率・年齢の区切り・単位・書式・一覧 | YAML (`clinosim/locale/<cc>/`、モジュールの `reference_data/`、`clinosim/codes/data/`) | 退院基準、手術までの時間、氏名の順序、電話の書式、保険者表 |
| 一部の国だけが使うアルゴリズム | コード (名前付きの実装) | JSN の eGFR 式、保険者番号の検証番号 (`identity_provider`)、JTAS と ESI のトリアージ |
| 国がどのアルゴリズム・プロファイル・機能・コード体系を使うか | 国プロファイル (YAML) | `implementations.egfr_equation: jsn`、`fhir_profiles: [jp_core, jp_clins]` |

国の追加はデータの変更 (プロファイルとその locale YAML) で済み、コードを足すのは
どの国もまだ持たないアルゴリズムが要るときだけである。

## 2. 依拠する定番手法

- **継承とフォールバックを持つロケールデータ** (Unicode CLDR、Babel): ルートが既定
  値を持ち、各ロケールは差分だけを持つ。無い値は親、最後はルートから解決する。
- **国ごとの既定値の上書き** (Synthea の国際版): 国のリソースと設定が既定値を書き
  換えずに差し替える。
- **書式をメタデータで持つ** (Google libaddressinput / libphonenumber): 書式を処理
  するコードは 1 つで、国ごとのテンプレートとパターンをデータに持つ。
- **国コードごとのパッケージ** (django-localflavor の `localflavor.jp`、Odoo の
  `l10n_jp`、Faker のロケール別プロバイダ): 国固有のアルゴリズムを国コード名の
  パッケージに置く。
- **名前付きの実装を明示的な設定で選ぶ** (ストラテジーのレジストリ): 実装を名前で
  登録し、設定が使う実装を名指しする。暗黙の自動検出はしない。

## 3. 国プロファイル

### 3.1 ファイル

- `clinosim/locale/_root/country.yaml` — すべての国が継承する既定値。
- `clinosim/locale/<cc>/country.yaml` — その国の差分だけ。ルートに深くマージする
  (マップはキーごとにマージ、リストとスカラーは置き換え)。
- 対応国は `country.yaml` を持つディレクトリ。`_root` と `_template` は国ではない。

### 3.2 内容

| キー | 意味 |
|---|---|
| `code` | ISO 3166-1 alpha-2 の国コード (`US`、`JP`)。 |
| `language`、`timezone` | 出力言語 (ISO 639-1) と、FHIR のタイムスタンプに使う UTC オフセットまたはゾーン。 |
| `code_systems` | 種類 (`lab`、`diagnosis`、`drug`、`procedure`、`microbiology`) ごとのコード体系キー。`clinosim.codes` が解決する。 |
| `fhir_profiles` | 出力に適用する FHIR プロファイルのファミリー。`clinosim/locale/_root/fhir_profile_families.yaml` が宣言するファミリー (§3.4。現在は `us_core`、`jp_core`、`jp_clins`、`jp_echeckup`) から選ぶ。 |
| `features` | 国ごとに有効・無効を切り替える機能 (`health_checkup`、`care_level`、`maternal_tdap`、`insurance_numbers_optional` = 実行オプションで保険番号の付与を止められるか、JP のみ、`snomed_ct` = 出力に SNOMED CT の coding を入れるか、US のみ)。 |
| `formats` | 氏名の順序 (`given_family` / `family_given`、`formats.name_parts(family, given)` で適用)、日付・時刻・日時の書式、医師名の敬称 (`physician_name_prefix`)。 |
| `healthcare_system` | `clinosim/config/` にある国の医療制度 YAML のファイル名 (拡張子なし、`us`・`japan`)。root の既定値は無い。 |
| `implementations` | アルゴリズムの種類ごとに使う実装の名前 (`egfr_equation`、`pediatric_egfr_equation`、`identity_provider`、`triage_scale`、`lab_coding`、`drug_system`、`drug_order_code`、`copay_rule`。`clinosim/locale/_root/country.yaml` が宣言する種類)。 |

住所と電話の書式は `clinosim/locale/<cc>/addresses.yaml` のパターン
(`street_line`、`apartment_line`、`phone.{mobile,landline,staff_work,ward}`、
`fhir_address`) で、汎用の整形器 `clinosim/locale/patterns.py` が抽選・整形する
(libaddressinput / libphonenumber 方式)。Patient の MRN の system と国の識別子は
`clinosim/locale/<cc>/identity.yaml` (`fhir_patient`) に置く。

JP の住所表では、政令指定都市は市単独でなく区ごとのエントリ (`横浜市西区`) で並べる。政令指定都市の郵便住所は必ず区を含むため。各区の `zips` は日本郵便 `ken_all` データでその区に属する 7 桁コードとし、区の重みの合計は市の重みに一致させる。`identity.yaml` の市の国民健康保険エントリは `ward_suffix` を持ち、区の住所でもその保険者に解決される。ガード: `tests/unit/locale/test_jp_designated_city_ward_3696.py`。

モジュールの**国別パラメータ** (退院基準、手術までの時間など) は、そのモジュール
の `reference_data/` または `clinosim/locale/<cc>/<topic>.yaml` に国をキーとして
置き、モジュールのローダーで読む。プロファイルには重複して持たない。

### 3.3 API

すべて `clinosim/country_profile.py` にある。

- `country_profile(country) -> CountryProfile` — 検証済みでキャッシュされる
  Pydantic モデル (`extra="forbid"`、frozen)。国コードは大文字小文字を
  区別しない。旧来の表記 (`"japan"`) はローダー内のデータ表で変換し、
  `is_jp` / `is_us` は使わない。未知の国は `KeyError` にし、黙って US に
  戻さない。
- `profile.code`、`profile.language`、`profile.language_tag` (BCP 47 の
  `<language>-<code>`、例 `ja-JP`)、`profile.timezone` (`"Z"` または
  `+HH:MM` / `-HH:MM` の UTC オフセット)、`profile.formats`。
- `profile.uses(profile_name) -> bool`、`profile.profile_family(profile_name) -> ProfileFamily`、`profile.feature(name) -> bool`、
  `profile.code_system(kind) -> str`、`profile.implementation(kind) -> str`。
  未知の名前 (既知の集合にない FHIR プロファイル、プロファイルが持たない
  feature や種類) はどれも `KeyError` にし、綴り間違いを「無効」として
  読まない。
- `implementation(kind, country)` — プロファイルが選んだ名前で登録された実装
  (§4)。
- `fhir_profile_families() -> dict[str, ProfileFamily]` — 宣言された FHIR プロファイルファミリー (§3.4)。
- `clinosim.countries.optional_country_yaml(country, filename)` — 国ごとの任意の locale ファイル。その国にプロファイルまたはファイルが無ければ `{}`。任意モジュールの入口はこれ 1 つで、`is_us(...) or is_jp(...)` は使わない。
- `supported_countries()` — `country.yaml` を持つ locale ディレクトリの
  国コード (大文字。`_root` と `_template` を除く)。
- `load_profile_data(country)` — 検証前のマージ結果 (ルートに国のファイルを
  深くマージしたもの)。`deep_merge(base, override)` がマージ本体。
- `validate_implementations(profile)` — 登録するモジュール (§4) を import し、
  プロファイルが未登録の実装を名指ししていれば `ValueError` にする。
  `country_profile` は返す前にこれを呼ぶ。

読み込み時の検証: コード体系はすべて `clinosim.codes` のキーで、5 種類を
過不足なく持つ。FHIR プロファイル名は宣言済みのファミリーで、そのファミリーのパッケージがその国向けに公開されている (§3.4)。feature と実装の種類は
`_root/country.yaml` で宣言されていなければならない。
`locale/<cc>/country.yaml` の `code` は `<cc>` と一致しなければならない。

`is_jp` / `is_us` はプロファイルのローダーでは使わない。新しいコードは
プロファイルを呼ぶ。

### 3.4 FHIR プロファイルのファミリー

ファミリーとは、clinosim が適用できる 1 つの国別実装ガイドのプロファイル群
(`us_core`、`jp_core`、`jp_clins`、`jp_echeckup`)。ファミリーは
`clinosim/locale/_root/fhir_profile_families.yaml` のデータで、`ProfileFamily`
(`extra="forbid"`) が検証する。

| キー | 意味 |
|---|---|
| `source` | 用語マニフェスト `clinosim/codes/sources.yaml` におけるそのガイドの id (提供元、版、公開対象の国、取得するパッケージ。[`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md))。 |
| `registry` | リソース種別ごとにファミリーのプロファイル URL を並べた `clinosim/codes/data/` の表のファイル名 (拡張子なし)。clinosim が URL を宣言しない場合は `null`。 |

国は使うファミリーを `fhir_profiles` に書く。どの国がどのファミリーを使うかは
つまり国のデータで、ソースの `countries` にその国が含まれないファミリーは
ローダーが拒否する。コードはプロファイルに尋ねる: 構造の判定は
`profile.uses("jp_clins")`、宣言の参照は `profile.profile_family("jp_clins")`、
プロファイル URL は `lib/profile_meta.py` がファミリーの指す表から読む。
ファミリーの追加、または既存ファミリーを使う国の追加に Python の編集は要らない。
新しい振る舞いになるのは、そのファミリーの構造を書く組み立てコードだけである。

## 4. 名前付きの実装

- アルゴリズムの種類は、それを呼ぶ汎用コードの隣でシグネチャを 1 回宣言する
  (`Protocol`)。
- 実装は `@register_implementation(kind, name)` で明示的に登録する。同じ種類と
  名前を 2 回登録すると `ValueError` になる。複数の国が使いうるアルゴリズムは
  汎用コードの隣に置く (例: `clinosim/modules/physiology/egfr.py` の eGFR 式)。
- ある国だけのアルゴリズムは国パッケージ `clinosim/countries/<cc>/` に置く
  (django-localflavor と同じ形)。国の補助関数 (`is_jp`、`lang_for`、
  `country_code` など) はパッケージの `clinosim/countries/__init__.py`
  (以前は単一モジュール、API は同じ)。`clinosim/countries/jp/` には
  JP の identity provider、JP-CLINS の検査コード化、JP の薬剤コード体系の
  判定、YJ の薬剤オーダーコード、JP の自己負担割合、JTAS を置く
  (Issue #3194)。
- 登録は明示的に行う: 実装を登録するモジュールはすべて
  `clinosim/country_profile.py` の `IMPLEMENTATION_MODULES` に列挙し、
  プロファイルを検証する前に import する。エントリーポイントやパッケージ走査
  による自動検出はしない。登録されていない実装を名指しするプロファイルは
  読み込み時に失敗する。
- 実装の係数は定数の規則に従う: 式の係数はその `_<topic>_thresholds.py`
  または参照 YAML、国で異なる値は YAML。

## 5. 残してよい分岐

プロファイルによる分岐は、FHIR プロファイルや仕様が要求する構造を出すかどうかを
決めるときだけ許す (`if profile.uses("jp_core"):` で JP Core のスライスを足す)。
その構造の中の値は YAML から取る。値を選ぶ分岐は、表をコードで書いたものなので
YAML に移す (ポリシー §5.1)。

国や言語のリテラルによる分岐 (`is_jp(...)`、`== "JP"`、`== "ja"`) は
`clinosim/countries/` の外では許さない。残る 4 件は、それぞれの理由とともに
`tests/unit/countries/test_country_branches_are_data_4820.py` の `KEPT_BRANCHES`
に列挙する: locale 評価軸 (日本と米国の慣行向けに書いたチェック群)、
`localized_field` の英語フォールバック、Encounter レコードの日本語主訴スロット、
JP-CLINS CodeSystem 内の designation の言語 `ja`。それ以外はプロファイルに尋ねる。

## 6. 守らせ方

- 改名・移動に強いラチェット: 国・言語の分岐と比較中の数値リテラルを数え、
  規則ごとの合計が記録した合計を超えたら失敗する。ファイルの移動は増加ではない
  (Issue #3137、#3977)。
- プロファイルのモデルは未知のキーを拒否し、参照するコード体系・プロファイル・
  機能・実装の名前をすべて検証する。

## 7. 移行

移行は 1 ステップ 1 PR で行い、各 PR は不具合の修正を伴わない限り出力をバイト
単位で変えない:

1. プロファイルのファイル、モデル、ローダー、API、ラチェット。
2. 言語、タイムゾーン、氏名・住所・電話の書式、識別子をプロファイルと locale
   YAML から読む。
3. Python に直書きされた国別パラメータを YAML に移す。
4. コード体系の選び方と対応国の一覧をプロファイルから読む。
5. 国の機能を `profile.feature(...)` から読む。
6. 国のアルゴリズムを登録し、プロファイルで選ぶ。
7. FHIR 出力に残る `is_jp` の分岐を `profile.uses(...)` による構造の判定に
   置き換える。リソースの種類ごとに 1 PR。
8. FHIR プロファイルのファミリーをデータとして宣言する (§3.4)。プロファイル外の
   国・言語の比較を見直す (開始時 23 件: 19 件をプロファイルの参照に置き換え、
   4 件は理由を付けて残す、§5)。新しい比較は閉じた一覧で失敗させる。

FHIR の組み立てをプロファイルごとのプラグインに分割することは、この移行に含めない。
ステップ 7 の後、プロファイル固有のコードがなお大きいリソースの種類があれば、その
時点で改めて判断する。
