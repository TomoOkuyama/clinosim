# 共通ヘルパー カタログ — 「X にはどのヘルパーを使うか」を引く唯一の場所

**対象読者:** clinosim のコードを書く人・レビューする人すべて。
**位置づけ:** [`implementation-rules.ja.md`](implementation-rules.ja.md) は規則 (「正準ヘルパーを再利用し、再実装しない」) を定め、このカタログはその規則が指すヘルパーを一覧にする。挙動は各節に記した binding spec が定義し、このページは入口の場所だけを示す。

使い方:

1. 小さな処理 (ハッシュ抽選、国判定、dict か属性かの読み取り、FHIR coding、日付整形) を書く前に、このページで該当する関心事を探す。
2. ヘルパーがあれば、示されたパスから import する。本体を自モジュールに写すことはレビューで差し戻す。
3. ヘルパーが無く、2 つ目のモジュールが同じ処理を必要とするなら、所有モジュール (モジュール横断の小道具なら `clinosim/modules/_shared.py`) に置いて両方から import し、同じ PR でこの表に行を足す。

パスはリポジトリ直下からの相対パス。*(モジュール内部)* と付けたシンボルは `_` で始まるがパッケージ内の別ファイルから import されている。パッケージの外では使わない。

---

## 1. 決定性と乱数

Governing spec: [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/determinism.py` `default_rng(seed)` | 乱数生成器を作る唯一の方法 (プラットフォーム間でビット再現)。`numpy.random.default_rng` と `random` は禁止。 |
| `clinosim/determinism.py` `normal` / `beta` / `exponential` | 生成器からのビット再現な連続分布の値。 |
| `clinosim/determinism.py` `sha_quantile(salt, byte_offset, byte_count)` | salt から得るストリーム非消費の一様 [0, 1) 値。複数の層 (FHIR 出力・ナラティブ) が ID から同じ値を再計算しなければならない値に使う。 |
| `clinosim/determinism.py` `select_sha_bernoulli(salt, probability)` / `sha_normal(salt, mean, sd)` / `sha_lognormal(salt, median, sigma)` / `sha_weighted_choice(salt, choices, weights)` | `sha_quantile` 上に作ったストリーム非消費の 2 値・正規・重み付き選択。 |
| `clinosim/determinism.py` `sha_index(salt, n, byte_count)` | ストリーム非消費の `[0, n)` の添字。固定リストから 1 件を選ぶ (文言の変種、カタログの行)。 |
| `clinosim/seeding.py` `derive_sub_seed(master_seed, module_offset, key)` + `ENRICHER_SEED_OFFSETS` | enricher ごと・キーごとのサブシード。新しい offset を登録し、シードをその場でハッシュしない。 |
| `clinosim/seeding.py` `derive_phase_rng(master_seed, phase_salt, key)` + フェーズソルト (例 `PHASE_DEATH_DEFERRAL`) | シミュレーションのフェーズとキーごとに独立した生成器。呼び出し側に定数を直書きせず、フェーズソルトを足す。 |
| `clinosim/seeding.py` `baseline_vitals_seed`, `chronic_medication_seed`, `chemotherapy_regimen_seed`, `enumeration_case_seed`, `longitudinal_stage_seed`, `identity_person_seed`, `emergency_contact_seed`, `emergency_contact_phone_seed`, `guardian_contact_seed`, `guardian_contact_phone_seed`, `marital_status_seed` | 必要な全箇所に同じ値を与える実体ごとの名前付きシード (人物・入院の整合用)。隔離だけのものは削除済み (determinism-and-rng-spec §3、AD-74)。新しく足さない。 |
| `clinosim/seeding.py` `rendezvous_pick(key, ids, hashes)` / `id_hashes(ids)` | プール (職員・病室) から 1 人を一様かつ安定に選ぶ。プールが増えても選択が動かない。 |
| `clinosim/seeding.py` `morse_fall_history_unit(patient_id, encounter_id)` | Morse 転倒歴項目が使う、入院ごとに安定な単位値。 |
| `clinosim/modules/_shared.py` `normalize_probabilities(probs, fallback="uniform")` | `rng.choice(p=...)` に渡す前の確率ベクトルすべて。YAML から読んだベクトルは `fallback="raise"` を渡す (合計 0 のベクトルは黙らず失敗する)。`"uniform"` (既定) は直書きの重みリスト用。 |
| `clinosim/modules/_shared.py` `random_day_of_month(rng, year, month)` | 月内の一様な日付 (閏年対応)。 |
| `clinosim/modules/_shared.py` `sample_with_exclusive_classes(drug_specs, exclusive_classes, rng)` | 排他クラスごとに最大 1 剤を選ぶ薬剤選択。 |
| `clinosim/modules/order/placed_order_mar.py` `stable_nurse(roster, key, ward=, department=)` | 投与記録の実施看護師を安定ハッシュで選ぶ (乱数を消費しない)。 |
| `clinosim/fired_counters.py` `count(path, n, when=)` / `count_each(prefix, names)` | 名前を付けたコード経路が実行されたことを数える (Issue #3976)。乱数を消費せず、CIF にも FHIR にも書かれない。`scripts/refactor-diff.sh` が回数を表示する。リファクタリングで移す経路ごとに 1 呼び出しを置く。 |
| `clinosim/log.py` `info(module, event, **fields)` / `debug(module, event, **fields)` / `phase(module, event)` | 構造化 JSONL イベントを `simulator.log` に 1 行書く (Issue #3993)。基盤モジュールなので、出力アダプタ・ナラティブパス・各モジュールはシミュレータを import せずに呼べる。 |
| `clinosim/decision_log.py` `decision(rule, *, patient_id, encounter_id, fired, reason, day, **fields)` / `configure(path, rules=)` | 患者単位の判断ログ (Issue #4594): ある患者・受診でルールが発火した/しなかった理由。既定は無効 (呼び出しはすぐ戻る)。`clinosim simulate --decision-log` が `<output-dir>/decisions.log` に 1 判断 1 行の JSON を書き、ルール名は fired counter と同じ名前空間。乱数を消費せず、シミュレーションのコードは読まず、`.log` という名前によりコーパス比較と再現性ハッシュの対象外になる。 |
| `clinosim/modules/_shared.py` `select_allied_staff_id(pool, role, encounter_id)` | 入院の職種ごとのコメディカルスタッフ id を、id だけから (文字コード和、乱数を引かず) 選ぶ。FHIR のケアチーム・ケアプランのナラティブ・ロスターが一致する。規約: determinism-and-rng-spec §2。 |

## 2. 参照データ・設定・年齢帯

Governing spec: [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/datafiles.py` `load_data_yaml(path)` | 唯一の YAML 読み込み。`metadata` ヘッダを除いた内容を返す。 |
| `clinosim/datafiles.py` `load_validated_yaml(path, model)` | YAML を読み Pydantic モデルで検証する。モジュール参照データの標準。 |
| `clinosim/datafiles.py` `data_metadata(path)` | データ YAML の `metadata` ヘッダ (出典・版・ライセンス)。 |
| `clinosim/modules/document/reference_data_loaders.py` `load_document_data_yaml(filename)` | document の小さな登録表 2 つ(`chronic_soap_templates.yaml` と `hedging_phrases.yaml`)を、モデルで検証してキャッシュ付きで読む (他のファイル名は `KeyError`。他の document の YAML は同じモジュールに専用のローダーがある)。 |
| `clinosim/reference_data.py` `load_reference_yaml(path)` | コピーを返すキャッシュ付き読み込み。データを組み替える呼び出し側向け。 |
| `clinosim/modules/disease/reference_ids.py` `known_disease_ids()` / `disease_yaml_path(disease_id)` | reference YAML を持つ疾患 id (ファイル名のみ・何も load しない・ファイル名順) と 1 件のパス。import 時 validator や enumerate コマンドなど他モジュールが疾患 id を検査・列挙する方法。`disease/reference_data` を glob しない。 |
| `clinosim/modules/encounter/reference_ids.py` `known_condition_ids()` / `encounter_yaml_path(condition_id)` | ED / 外来の condition id について同じもの。 |
| `clinosim/modules/observation/lab_panels.py` `lab_panels_yaml_path()` / `LabPanels` / `load_lab_panels()` | 検査パネルの唯一の定義ファイルとそのスキーマ。結果生成 (observation)・order のグルーピング・FHIR DiagnosticReport が読む。 |
| `clinosim/modules/imaging/engine.py` `imaging_impression_keywords()` | 放射線読影所見の正常・異常の語句 (`imaging_impression_keywords.yaml`)。検証済み。FHIR の DiagnosticReport がここから読む。 |
| `clinosim/modules/pediatric/calendar.py` `load_pediatric_schedule_labels()` | `pediatric_schedule.yaml` に現れる全 `disease_id`。event 参照 validator が小児受診のラベルをここから読む。 |
| `clinosim/age_bands.py` `parse_age_band` / `parse_closed_age_band` / `age_band_covers` | `"18-49"`、`"85+"` などの年齢帯キーの解析と判定。 |
| `clinosim/age_bands.py` `find_age_band(keys, age)` / `lookup_age_band(table, age, default)` | 年齢から年齢帯キーまたは値を引く。`if age < 18` のような境界のハードコードは禁止。 |
| `clinosim/age_bands.py` `find_age_band_or_last(keys, age)` | `age` を含む年齢帯、無ければ最後の帯 (最後の帯が受け皿の表向け)。 |
| `clinosim/codes/valuesets.py` `has_condition(person_or_patient, group)` / `concept_group(name)` / `group_names()` / `patient_condition_names()` | 手書きの ICD 接頭辞リストではなく、名前付きの疾患グループ (value set) を使う。 |
| `clinosim/codes/valuesets.py` `has_icd_prefix(chronic_items, prefixes)` / `code_by_chronic_prefix(mapping, person_or_patient)` / `iter_chronic_codes(items)` | どの形の慢性疾患項目でも ICD 接頭辞で照合する。 |
| `clinosim/codes/valuesets.py` `normalize_icd(code)` / `icd_base(code)` | ICD の正準表記と、ドット前のカテゴリ部分。 |
| `clinosim/modules/clinical_course/complication_entry.py` `validate_complication_entries(disease_id, entries)` / `ComplicationEntry` | disease プロトコルの合併症ブロックの形の検査 (未知のキー・型の誤り・`null` 値はファイルとキーのパスを示して失敗)。entries は読むだけなので、キーの順序と無いキーは保たれる。 |
| `clinosim/datafiles.py` `planned_keys(data)`, `planned_keys_report(paths)` | プロトコルの `planned:` ブロック (意図しているが未モデル化のデータ) の葉のドット区切りパス。読み込んだ 1 ファイル分、またはファイルの一覧についてファイルごと。 |
| `clinosim/datafiles.py` `without_planned(data)` | プロトコルの生の内容を生成コードに渡すローダーは、これで `planned:` ブロックを除き、生成コードがそのブロックを読まないようにする。 |
| `clinosim/modules/clinical_course/predicates.py` `PredicateRegistry` / `Predicate(name, kind, evaluate)` / `parse_comparison(text, *, allowed_vars, allowed_ops)` / `PLANNED`; `clinosim/modules/clinical_course/engine.py` `RISK_FACTOR_PREDICATES` / `planned_risk_factor_report()` | disease プロトコルの条件語彙を、名前付き述語の順序付きレジストリ 1 つとして扱う (完全一致の名前と `age_over_<N>` のような名前の族。名前を知っている最初の段が勝つ)。`<変数> <演算子> <数値>` 形式のパーサは 1 つで、語彙が受け付ける変数パターンと演算子を渡す。受け付けるが常に False の名前は `planned` として登録し、レポートに列挙する。最初に載せた語彙は合併症の risk factor で、未知の名前はファイルと `complications[i].risk_factors[j].condition` を示してロード時に失敗する (Issue #4488)。 |
| `clinosim/modules/clinical_course/modifier_conditions.py` `SEVERITY_MODIFIER_PREDICATES` / `ARCHETYPE_MODIFIER_PREDICATES` / `PERSON_CONDITIONS` / `evaluate_person_condition(condition, person)` | disease プロトコルの severity modifier と archetype modifier の条件語彙を名前付き述語レジストリに載せたもの。患者レベルの名前 (年齢閾値・BMI・喫煙・併存疾患数・患者 value set) は severity modifier・archetype modifier・合併症 risk factor が共有する 1 つの表。まだ評価できないシナリオ名と未モデル化変数の比較式は `planned`。未知の名前はファイルと `severity.modifiers[i].condition` または `archetype_modifiers[i].condition` を示してロード時に失敗する。`disease.severity.evaluate_condition` はここに委譲する (Issue #4489)。 |
| `clinosim/modules/clinical_course/predicates.py` `NAMED_CONDITIONS` / `NamedCondition(name, owner, kind, used_in)` / `named_conditions(used_in)` / `DEVICE_PLACEMENT` / `ROS_CONTRADICTION` | 入力を持つモジュールが評価する語彙 (`devices.yaml` のデバイス留置条件、`hpi_pertinent_negatives.yaml` の `contradicted_by` 規則) の条件名を、所有者・種類・その名前を書けるファイルとキーとともに名前付き述語レジストリに載せたもの。`device` (`INDICATION_TOKENS`) と `document` の読み込み時の検査は、許可する名前をここから読む。すべての条件語彙の規則は `docs/design-guides/condition-vocabulary-spec.ja.md` (Issue #4490)。 |
| `clinosim/modules/disease/protocol_blocks.py` `validate_blocks(disease_id, data, source=...)` / `block_problems(block, adapter, value)` | disease プロトコルの入れ子ブロックの形の検査 (どの深さでも未知のキー・型の誤りはファイルとキーのパスを示して失敗)。ブロックは読むだけなので、キーの順序と無いキーは保たれる。 |
| `clinosim/age_bands.py` `age_in_years(dob, at)` | ある日の満年齢 (`date`、`datetime`、ISO 文字列)。どちらかの日付が不明なら `None`、誕生前は負。「ある日の年齢」の唯一の入口で、代替値と切り上げは呼び出し側が持つ (Issue #4504)。 |
| `clinosim/age_bands.py` `age_on_or_stored(dob, at, stored_age)` | `age_in_years` に、どちらかの日付が不明、または事象が誕生前のときは患者に保存された年齢を返す代替を付けたもの。事象日の年齢を出力するもの (CSV の `age` 列、ナラティブの事実タグ) はすべてこれを使い、年をまたぐ事象に同じ年齢が付かないようにする (Issue #5040)。 |
| `clinosim/age_bands.py` `pediatric_upper_age_years()` / `pediatric_upper_age_months()` | 小児の上限年齢の唯一の値で、`clinosim/config/pediatric_cutoff.yaml` (18 歳) から読む。小児はこの値より厳密に下。臨床上の「小児か」の判断はすべてこれを読み、法的な成人年齢や 18 前後のほかの年齢は別概念 (Issue #4505)。 |

## 3. 国と言語の判定

Governing spec: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) §5。

| ヘルパー | 用途 |
|---|---|
| `clinosim/countries/__init__.py` `is_jp(country)` / `is_us(country)` | 国固有の規則 (保険・プロファイル・コード体系)。国文字列を手で比較しない。表示言語の選択には使わない。 |
| `clinosim/countries/__init__.py` `lang_for(country)` / `normalize_lang(lang)` | 国の出力言語と、言語引数の唯一の正規化。 |
| `clinosim/countries/__init__.py` `country_code(country)` | どの表記 (`"jp"`、旧来の locale キー `"japan"` など) からも `"JP"` / `"US"` を返す。大文字コードを取るヘルパー向け。`is_jp` も同じ表記を受け付ける。 |
| `clinosim/countries/__init__.py` `country_slot(country, scheme=...)` | 国別 YAML ブロックのセクションキー。 |
| `clinosim/countries/__init__.py` `load_optional_country_yaml(country, filename)` | 国ごとの任意の locale ファイル (`locale/<cc>/<filename>`)。その国にプロファイルまたはファイルが無ければ `{}`。任意モジュールの入口。`is_us(...) or is_jp(...)` は使わない。 |
| `clinosim/countries/__init__.py` `lang_name(lang, in_lang=)` / `output_language_instruction(lang)` / `has_authored_narrative(lang)` | 言語名、LLM への「この言語で書け」指示、その言語に記述済みの narrative があるか。 |
| `clinosim/country_profile.py` `country_profile(country).uses(fhir_profile)` | 国の FHIR 出力が FHIR profile (`jp_core`、`jp_clins`、`jp_echeckup`、`us_core`) を適用するか。builder は country を受け取り、profile 構造を出力言語から決めない (Issue #3216)。 |

## 4. コードと表示名

Governing spec: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/codes` `display(system, code, lang)` | コードの表示名。未登録なら `None` を返すので `display(...) or <明示的な fallback>` と書く。`lookup(...)` は旧 API で新規コードでは禁止。 |
| `clinosim/codes` `code_exists(system, code)` / `code_system(key)` / `system_keys()` / `data_table(name)` | レジストリの存在確認と生のコード表へのアクセス。 |
| `clinosim/codes` `system_key_for(kind, country)` / `get_system_uri(key)` / `system_key_for_uri(uri)` | 国がデータ種別に使うコード体系と、その正準 URI。URI のハードコードは禁止。 |
| `clinosim/codes` `is_english_only_system(key_or_uri)` | 英語表示のみを公開する体系 (LOINC、SNOMED) か。該当する coding は英語の display を保ち、自国語のラベルは `.text` に入れる。 |
| `clinosim/codes` `jlac10_display` / `jp_clins_lab_system` | JLAC10 の表示名と JP-CLINS の検査コード体系。 |
| `clinosim/codes/drugs.py` `identify_drug(text)` / `find_drug(ref)` / `get_drug(drug_id)` / `resolve_drug(drug_id)` / `drug_key(name_or_id)` | id・名称・別名・オーダー文字列からカタログの薬剤を特定する。 |
| `clinosim/codes/drugs.py` `is_same_drug(a, b)` / `has_drug(meds, drug)` / `medication_matches(med, drugs, classes)` / `drug_classes(ref)` | 薬剤の比較と、薬剤・薬効分類での投薬リスト判定。文字列一致では判定しない。 |
| `clinosim/codes/drugs.py` `drug_display(ref, lang)` / `protocol_drug_name(spec)` | 出力用とプロトコル項目用の薬剤名。 |
| `clinosim/codes/drugs.py` `drug_system_key(code, country)` / `drug_system_uri(code, country)` | 出力する薬剤コードの体系 (米国は RxNorm、日本は YJ)。 |
| `clinosim/codes/drugs.py` `jp_drug_code(drug_ref, route)` / `jp_drug_code_for_name(name, route)` / `rxnorm_scd_code(drug, route, dose_quantity, dose_unit)` / `rxnorm_scd_codes(drug_id)` | 製品レベルのコード (YJ、RxNorm SCD)。 |
| `clinosim/codes/drugs.py` `jp_product_for_dose(yj_code, dose_quantity, dose_unit)` | 用量に対応する JP の YJ 製品 (錠剤・カプセルの整数個分)。合う規格がなければ None。 |
| `clinosim/codes/drugs.py` `route_class(route)` | 投与経路文字列の経路クラス (経口・注射・吸入 …)。 |
| `clinosim/codes/bcp47.py` `bcp47_display(tag, profile=)` | BCP 47 言語タグの表示名。 |
| `clinosim/codes/hl7_encounter.py` `AdmitSource` / `DischargeDisposition` / `ActPriority` | HL7 の encounter 列挙。文字列リテラルではなく列挙メンバーを使う。 |
| `clinosim/modules/disease/protocol.py` `working_diagnosis_code(value)` | `working_diagnoses[].disease_id` の ICD-10 コード (ICD コードはそのまま、疾患 ID はプロトコルの primary コード、それ以外は `""`)。 |
| `clinosim/codes/drugs.py` `drugs_named(text)` | 自由記述の文字列が名指すカタログ上のすべての薬剤 (重複なし。`identify_drug` は 1 つだけ返す)。プロトコルの支持療法の行が薬剤をちょうど 1 つ名指すことの確認に使う。 |
| `clinosim/codes/drugs.py` `drug_ref(name_or_id)` / `all_drug_ids()` | 名称・別名・id からカタログの薬剤 id を得る (不明なら `""`)。カタログの全薬剤 id の一覧。規約: code-mapping-and-localization-spec。 |
| `clinosim/codes/snomed.py` `snomed_for(kind, key)` / `snomed_for_phrase(text)` | 語彙の種別と内部キー、または自由記述の手技・オーダー名から SNOMED CT コードを得る (該当なしは `None`)。規約: code-mapping-and-localization-spec。 |

## 5. ラベルと自由記述のローカライズ

Governing spec: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) §3–§5。

| ヘルパー | 用途 |
|---|---|
| `clinosim/locale/localized.py` `localized(entry, lang, fallback=)` / `localized_field(record, base, lang)` / `label(catalog, section, key, lang)` | 言語マップの `lang` の値、無ければ英語、それも無ければ明示的な fallback。 |
| `clinosim/locale/localized.py` `language_slot(entry, lang)` | 言語マップのちょうど 1 言語だけ (fallback なし。検査と dual-slot 出力用)。 |
| `clinosim/locale/table.py` `localized_table(name)` / `LocalizedTable` | 内部 slug をキーとする名前付きの表示表・翻訳表。 |
| `clinosim/modules/clinical_course/complication_labels.py` `complication_label(name, lang)` | 合併症トークンの表示ラベル (指定言語、次に英語、最後に整形したトークン)。文書とシミュレータのオーダー文が使う唯一の参照。 |
| `clinosim/locale/i18n.py` `t(key, lang, **params)` | キーで引く対象言語のフレーズ (パラメータ埋め込み付き)。 |
| `clinosim/locale/text.py` `resolve_text(value, language)` | YAML のテキスト項目 (文字列または言語マップ) を適切な言語で返す。 |
| `clinosim/locale/ordinal.py` `ordinal_suffix(n, lang)` | 数値の英語序数接尾辞 (st/nd/rd/th、11-13 は th)。英語以外は空文字列。 |
| `clinosim/locale/loaders/narrative.py` `vocab_display(...)` / `load_narrative_display_dict(...)` | narrative 語彙の表示名。 |
| `clinosim/locale/loaders/medical_display.py` `hold_reason_display(reason, lang)` | 投薬保留理由(疾患プロトコルの `reason`、MAR の `hold_reason`)の各言語表示。測定値("SBP < 90")はそのまま。 |
| `clinosim/locale/loaders/medical_display.py` `load_med_terms_ja()` | 日本語の医学用語辞書。 |
| `clinosim/locale/free_text.py` `localize_drug_name` / `localize_drug_name_for_country` / `localize_procedure_name` / `localize_allergen_name` / `localize_free_text` | コード化されていない名称やオーダー文字列の翻訳。 |
| `clinosim/modules/output/fhir_r4/lib/localization.py` `localize_fixed_label(en_label, country)` | FHIR の固定ラベルを国の言語で。 |
| `clinosim/locale/loaders/narrative.py` `narrative_label(section, key, lang, fallback)` | ナラティブラベルの項目を言語で引く (次に英語、次に `fallback`)。ナラティブと新生児の出力が通る唯一のラベル参照。規約: code-mapping-and-localization-spec §3–§5。 |
| `clinosim/locale/loaders/narrative.py` `resolve_localized_display(entry, lang, fallback)` | ナラティブ・プロンプト YAML の `{lang: text}` 項目を言語で引く。`localized` に委譲しており、新しいコードでは `localized` を使う。 |
| `clinosim/locale/loaders/demographics.py` `load_code_mapping(domain, country)` | 国ごとのドメインの内部名からコードへの対応表 (`load_code_mapping("lab", "JP")`)。規約: code-mapping-and-localization-spec。 |

## 6. CIF オブジェクトの読み書き

Governing spec: [`implementation-rules.ja.md`](implementation-rules.ja.md) §4。

| ヘルパー | 用途 |
|---|---|
| `clinosim/modules/_shared.py` `get_attr_or_key(obj, name, default)` | dict (任意の `Mapping`) でも dataclass でもフィールドを読む。新たな `isinstance(x, dict)` 分岐やローカルの `_get` を作らない (`tests/unit/repo/test_field_and_timestamp_readers_canonical.py` が検出する)。 |
| `clinosim/modules/_shared.py` `set_attr_or_key(obj, name, value)` / `get_or_create_container(obj, name, factory)` | どちらの形でもフィールドを書く、または入れ子の list/dict を取得・作成する。 |
| `clinosim/timeutil.py` `parse_iso_datetime(value, lenient=False)` | `datetime`・`date`・ISO 8601 文字列 (末尾 `Z`、オフセット、日付のみ) のいずれかで届く CIF タイムスタンプの読み取り。欠落・解析不能なら `None` を返し、タイムゾーンは変更しない。`lenient=True` は前後の空白除去と先頭日付へのフォールバックも行う。ローカルな `_parse_dt` を書かないこと。 意図的に異なるもの: `modules/population/encounter_anthropometry.py` `parse_encounter_datetime` (タイムゾーン接尾辞を落とすので結果は常に naive)、`modules/output/fhir_r4/conditions/conditions.py` `_parse_naive` (タイムゾーンを落とす)、`modules/output/fhir_r4/lib/ed_reattribution.py` `_naive_local` (時刻部を持つ文字列だけを受け、ゾーン接尾辞を除く。同ファイルの `_naive_datetime` は `parse_iso_datetime` の結果からゾーンを落とすラッパー)。 |
| `clinosim/timeutil.py` `parse_iso_date(value)` | CIF タイムスタンプの暦日の読み取り (`parse_iso_datetime(value, lenient=True)` の後 `.date()`、タイムゾーン変換なし)。欠落・解析不能なら `None`。ローカルな `_parse_iso_date` / `_parse_date` を書かないこと (`tests/unit/repo/test_field_and_timestamp_readers_canonical.py` がローカルコピーを検出する)。 |
| `clinosim/modules/_shared.py` `strip_protocol_prefix(name)` | 薬剤オーダー文字列からプロトコル・分類の接頭辞を外す。 |
| `clinosim/modules/_shared.py` `sanitize_id_token(token, max_len)` | 自由記述を id に使える文字列にする。 |
| `clinosim/modules/_shared.py` `practitioner_name(staff_id, roster_map)` | 職員の名簿上の氏名。 |
| `clinosim/modules/_shared.py` `is_admitted_via_ed(encounter)` | 入院が ED 経由か (`admit_source` が `emd`、enum でも直列化文字列でも)。`admit_source` 文字列をその場で比較しない。 |

## 7. 臨床ドメインのヘルパー

Governing specs: [`medication-lifecycle-spec.ja.md`](medication-lifecycle-spec.ja.md)、[`lab-orders-and-results-spec.ja.md`](lab-orders-and-results-spec.ja.md)、[`encounter-lifecycle-and-export-spec.ja.md`](encounter-lifecycle-and-export-spec.ja.md)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/modules/disease/severity.py` `sample_severity` / `sample_severity_category` / `category_from_score` | 重症度の抽選と、スコア ↔ カテゴリの境界 (`SEVERITY_SCORE_RANGES`)。 |
| `clinosim/modules/physiology/engine.py` `scenario_flags_from_protocol` + `medication_flags_from_context` | 検査値導出に `**flags` として渡すフラグ。 |
| `clinosim/modules/observation/engine.py` `canonical_lab_name(name)` / `get_lab_unit(lab_name)` | 検査の正準名と標準単位。 |
| `clinosim/modules/observation/engine.py` `format_lab_value(lab_name, value, unit)` | 検査値を項目の報告桁数で文字列化する (末尾の `.0` を付けない)。 |
| `clinosim/modules/document/narrative/lab_timeseries.py` `select_notable_labs(...)`, `clinosim/modules/document/narrative/_notable_labs.py` `notable_lab_entries(...)` | 記録が挙げる異常検査値 (作成時刻までに既知、項目ごとに一つ、優先順、所見付き) とその言い表し。 |
| `clinosim/modules/document/narrative/_medication_plan.py` `note_medications(ctx)` / `drug_stop_status(ctx)` / `ranked_medication_names(ctx, day)` / `cap_names(names, lang)` | 日々の記録の計画が挙げる薬剤 (開始・継続・単回投与・休薬・再開・中止) の臨床的優先順の並びと、上限付きの一覧。`drug_stop_status` は記録の作成時刻における中止指示の唯一の読み方で、一覧と中止の行が共用する。 |
| `clinosim/modules/observation/engine.py` `medications_in_effect(home_medications, medication_orders, admission_date, current_day)` | 入院中のある日に検査値へ作用している薬剤。 |
| `clinosim/modules/patient/medication_timeline.py` `medications_on(patient, when)` / `medications_at_encounter(patient, start)` | ある日に服用中の常用薬 (健診)、および ED・外来の record が `home_medications_at_admission` に記録する受診開始時の常用薬 (HPI・常用薬セクションはこれを読む。`patient.current_medications` はシミュレーション終了時の薬)。 |
| `clinosim/modules/physiology/statin_response.py` `statin_intensity(med)` / `statin_ldl_reduction(patient_id, medications)` / `ldl_reduction(patient_id, medications)` / `statin_treated_ldl(untreated_ldl, reduction)` | 薬剤と用量から決まるスタチンの強度、患者のスタチンが未治療 LDL から除く患者ごとの割合、その後に非スタチン追加薬 (エゼチミブ) を掛けた割合、その低下後の LDL。脂質低下薬で下がる LDL (検査値導出、健診) はすべてこれを通す。 |
| `clinosim/modules/physiology/engine.py` `lipid_panel(sex, has_diabetes, has_dyslipidemia, ldl_reduction)` / `patient_lipid_panel(patient)` | 脂質状態の TC / HDL / TG / LDL 真値、および患者の疾患と常用薬から得るその値。入院・外来の検査値と健診の両方が読み、患者ごとの未治療 LDL は一つになる。 |
| `clinosim/modules/order/panel_grouping.py` `classify_lab_specs(...)` | 検査オーダーをパネルと単項目に分ける。 |
| `clinosim/modules/order/engine.py` `place_imaging_orders(...)` | 画像検査オーダー。 |
| `clinosim/modules/order/absolute_dose.py` `is_continuous_infusion(frequency, name="")` | オーダーが持続投与(用量が速度)かを、頻度と名前から判定する。 |
| `clinosim/modules/order/absolute_dose.py` `is_one_time_infusion(name)` | 頻度のないオーダーが 1 回の時間指定投与(「Alteplase 100mg IV over 2h」)かを判定する。`enrich_medication_order` はこれを毎日投与でなく単回投与にする (Issue #3043)。 |
| `clinosim/modules/order/stop_marker.py` `is_stop_marker(order_or_name)` / `is_stop_marker_lenient(order_or_name)` / `stopped_drug(order_or_name)` / `make_stop_marker(drug_name)` / `is_stop_order_id(order_or_id)` / `is_stop_order_id_lenient(order_or_id)` / `is_complication_hold(order)` / `make_stop_order_id(encounter_id, day, label, drug, *, complication_hold=False)` | 投薬の中止: `DISCONTINUE:` の文言と `-STOP-` / `-COMPHOLD-` の order id 標識を知る唯一のコード (Issue #3989)。strict 形は型付き order・名前・dict を従来の `(o.display_name or "").startswith(...)` と同じに読み、lenient 形は duck-typed な record order (`str(getattr(o, "display_name", "") or "")`) を読む。 |
| `clinosim/modules/drug_safety/engine.py` `allergy_entries(allergies)` | 患者のアレルギー記録から有効なアレルゲンコードを取り出す (非活動・否定・「アレルギーなし」は除外)。`check_candidate_against_allergies` の入力。 |
| `clinosim/modules/drug_safety/engine.py` `check_candidate_against_allergies(candidate, allergen_codes)` | 候補薬を患者のアレルゲンコードと照合した、許可されない判定。処方経路はアレルギー照合を自作せず、これ (または `allergy_skip_verdict`) を呼ぶ。 |
| `clinosim/modules/drug_safety/engine.py` `allergy_skip_verdict(candidate, allergies)` | 患者のアレルギー記録で候補薬を除外する最も重い判定。投与可能なら None。 |
| `clinosim/modules/drug_safety/engine.py` `conflict_display(verdict)` | 判定が何と競合したかの (英語, 日本語) 表示。`SafetySkipEntry` 用で、記録されたアレルギー、薬剤-疾患の規則の疾患名、または有効薬を返す。 |
| `clinosim/simulator/medication_pipeline.py` `is_allergy_blocked(patient, drug_name, ...)` | 代替薬を出せない処方 (継続処方・固定バンドル項目) で、アレルギーにより除外なら True (スキップを記録)。 |
| `clinosim/simulator/medication_pipeline.py` `log_allergy_skip(patient, drug_name, verdict, ...)` | アレルギーで除外した処方項目を、代替薬があればそれも添えて `patient.safety_skip_log` に記録する。 |
| `clinosim/modules/order/pediatric_dose.py` `pediatric_order_name(name, age_months, weight_kg)` | 成人固定用量のオーダーを小児の体重から再計算する。最小月齢未満なら None。 |
| `clinosim/modules/order/pediatric_dose.py` `child_dosing(patient, encounter_id, admission_datetime, country)` / `dose_orders_for_child(orders, child)` | 未成年の入院・ED・退院処方・抗菌薬の用量の基準になる年齢と入院時に記録した体重 (成人は None) と、それに基づく投薬オーダーのその場での再計算。 |
| `clinosim/modules/order/route.py` `determine_route(drug_name, clinical_intent, drug_id="")` | オーダーの投与経路。オーダーに書かれた経路語、なければ薬剤カタログの既定経路、なければ PO。オーダーエンジン・MAR・JP 薬剤オーダーコードが共有する。 |
| `clinosim/modules/order/maintenance_iv_fluid.py` `is_maintenance_iv_fluid(order)` / `stop_maintenance_iv_fluid(orders, day, oral_diet_since_day, day_start)` | 維持輸液か (オーダーの `fluid_regimen` で判定。ボーラスや用量調整の輸液は除く) の判定と、食事が経口になった後または最大日数で入院時の維持輸液オーダーを中止する処理。 |
| `clinosim/modules/order/crystalloid_course.py` `end_crystalloid_courses(orders, day_start=, io_records=, potassium=, dialysis_starts=)` | 輸液負荷 (`regimen: challenge` のプロトコル輸液) を、コース時間・無尿の日・治療閾値のカリウム・透析開始のうち最も早い時点で終了する (`administration_end`)。 |
| `clinosim/modules/order/volume_gated_orders.py` `volume_gated_orders(drugs, *, state=, ..., ordered_at=, existing=)`、`end_resolved_overload_courses(orders, state, at, gated_ids)`、`is_fluid_overloaded(state)` | `only_if: fluid_overload` のプロトコル薬 (AKI のフロセミド) を、患者の volume status が過剰の水準に達した最初の日に 1 度だけオーダーし、正常量を超えなくなればコースを終える (Issue #4887)。 |
| `clinosim/modules/observation/iv_intake.py` `iv_intake_ml(administrations, orders, on_date, *, weight_kg)`、`reconcile_iv_intake(io_records, administrations, orders, *, weight_kg)` | その日の IV 投与記録から 1 日の IV 摂取量を導き (持続投与は速度 × 時間、量を書いた用量はその量、他は薬の袋の量)、完成した記録の I/O 各日をそれに合わせる (Issue #4888)。 |
| `clinosim/modules/order/permissive_hypertension.py` `permissive_windows(orders)` / `permissive_hold_reason(drug, at, systolic_bp, windows)` | 発注済みオーダーの許容性高血圧の期間と、期間内で収縮期血圧が上限未満のときの降圧薬の保留理由。 |
| `clinosim/simulator/encounter_setup.py` `extend_visit_to_procedures(encounter, procedures)` | 受診が最後の処置の終了まで続くよう延長する。 |
| `clinosim/simulator/encounter_setup.py` `fit_procedures_in_stay(procedures, start, end)` | 各処置を在院期間内に収める (`end` が None なら在院中)。 |
| `clinosim/simulator/encounter_setup.py` `fit_rehab_sessions_in_stay(sessions, start, end)` | 在院期間内にあるリハビリテーションセッションだけを残す。収まらないセッションは移動せず除外する (`end` が None なら在院中)。 |
| `clinosim/modules/observation/pediatric_ranges.py` `age_in_completed_months(birth, when)` | 小児の満月齢 (日付不明なら None)。 |
| `clinosim/modules/observation/pediatric_ranges.py` `pediatric_vital_range(vital, age_months)` / `pediatric_vital_range_text` / `age_independent_vital_range_text` | 月齢に応じた小児バイタル基準範囲と `referenceRange.text`。None は成人範囲を使う。 |
| `clinosim/modules/observation/pediatric_ranges.py` `pediatric_lab_range(lab_name, age_years, sex)` / `pediatric_lab_center` / `pediatric_lab_band` / `pediatric_lab_range_text` | 小児の検査基準範囲 (中点・年齢帯・表示文を含む)。None は成人範囲を使う。 |
| `clinosim/modules/staff/engine.py` `scoped_nurses(roster, ward=, department=)` | 病棟の看護師、無ければ診療科、それも無ければ全看護師。 |
| `clinosim/modules/population/condition_mutex.py` `redundant_uncomplicated_diabetes_indices(chronic)` / `without_redundant_uncomplicated_diabetes(chronic)` / `principal_code_for_problem_list(code, chronic)` | 糖尿病の合併症 code と並ぶ E11.9 を全 emit 箇所 (Condition・`Encounter.diagnosis`・受診の主病名・問題リスト) で扱う単一の規則。CIF は E11.9 を保持する。 |
| `clinosim/modules/population/person_identity.py` `load_name_data(country)` / `sample_given_name(name_data, sex, rng)` / `generate_phone(addr_data, phone_type, rng)` | locale の氏名プール、名 (given name) の 1 回の抽選、その国の形式の電話番号 1 件。集団生成・新生児の名・緊急連絡先が共有する唯一のサンプラ (Issue #4005)。 |
| `clinosim/modules/staff/engine.py` `assign_ed_physician(roster, stay_id)` | ED 経由入院の ED 相を担当する救急医 (安定・乱数を引かない)。入院の attending を ED 相へ写さない。 |
| `clinosim/modules/diagnosis/nonspecific_codes.py` `is_visit_reason_zcode(code)` | Z コードが診断ではなく受診理由か。 |
| `clinosim/modules/document/engine.py` `compute_los_days` | 在院日数 (入院中の代替値を含む)。 |
| `clinosim/modules/observation/hemolysis_redraw.py` `is_hemolyzed(flag)` / `HEMOLYZED_FLAGS` | 溶血した検体の flag の唯一の定義。`H*` / `L*` をその場で比較しない。 |
| `clinosim/modules/longitudinal/stage_refresh.py` `creatinine_egfr(patient, creatinine, at, unit=None)` | クレアチニン結果の eGFR を国ごとの式で求める。病期更新 enricher と H&P の既往歴で共有する。 |
| `clinosim/modules/order/dose_range.py` `resolve_dose_ranges(text)` | プロトコルの用量の範囲を一つの用量にする。 |
| `clinosim/modules/order/insulin_initiation.py` `basal_insulin_start_dose(weight_kg)` | 体重に基づく基礎インスリンの開始用量。 |
| `clinosim/modules/clinical_course/terminal_course.py` `drop_results_after_death(orders, lab_results, death_time)` | 死亡後の日付の検査オーダーと結果を除く。 |
| `clinosim/modules/order/engine.py` `repeats_order(candidate, order)` | 新しい薬剤オーダーが実施中のオーダーを完全に繰り返すか(薬剤・用量・用量単位・経路・頻度が同じ)。そのオーダーは書かない (Issue #4083)。 |
| `clinosim/modules/order/engine.py` `lab_result_time(order, delay_minutes, cap_minutes, *, after_run_minutes=0.0, ed_collected=False)` / `lab_turnaround_cap_minutes(urgency, hospital_ops)` / `morning_run_start(order)`、`clinosim/modules/facility/hospital_state.py` `delay_cap_minutes(resource, urgency, hospital_ops)` | 検体検査オーダーの結果時刻。単独モデルと病院状態モデルに共通の唯一の規則: 所要時間を設定の `delay_limits` の上限で抑え、次に routine の夜間オーダーを朝の測定まで待たせる (Issue #4082)。ED 経由入院の ED の間に採取した検体は待たせない (Issue #4099)。 |
| `clinosim/modules/triage/engine.py` `ed_phase_window(admission)` / `ed_arrival(admission)` | ED 経由入院の ED 期間 `(admission - admitted_ed_stay(), admission)` とその開始。端を含むかは呼び出し側の比較に従う (Issue #4137)。 |
| `clinosim/modules/triage/engine.py` `ed_bridge_encounter_id(inpatient_encounter_id)` | ED 経由入院の合成 ED Encounter の id `{入院 id}-ED`。接尾辞を書く唯一の箇所 (Issue #4196)。 |
| `clinosim/simulator/daily_loop.py` `running_medication_names(run)` | 入院中の薬剤オーダーのうち、その薬剤がまだ続いている(後の中止マーカーがない)ものの名前を発注順に並べたもの。入院日の途中で始める投与(抗血栓療法計画の手順、合併症の抗菌薬・治療)の薬剤安全ゲートが新しいオーダーと照らし合わせる実施中の薬剤 (Issue #4133)。 |
| `clinosim/simulator/daily_loop.py` `chart_new_orders(stay, run, orders, day)` | 入院日の途中で始めたオーダー(昇圧薬の開始、合併症の抗菌薬・治療)のその日の投与を、入院の引数で記録する。職員の抽選は入院の乱数列から引く (Issue #4133)。 |
| `clinosim/modules/drug_safety/mar_holds.py` `mar_hold_reason(drug, scheduled, holds, flags=None)` / `mar_hold_flags(drug, holds)` / `MarHolds` | 入院中の予定投与を保留するか (昇圧薬の持続静注、ナトリウム、カリウム、AKI、乳酸。最後に当てはまったチェックが理由)。MAR はこれに問い合わせ、チェックをその場に書かない (Issue #4135)。 |
| `clinosim/modules/drug_safety/vasoactive_hold.py` `vasoactive_infusions(orders)` / `vasoactive_hold_reason(drug, at, infusions)` / `is_vasoactive_infusion(order)` | 昇圧薬・強心薬の投与保留。入院中の持続静注の `(開始, 終了)`、その間に予定された投与を保留する理由、オーダーがそのような持続静注か。`MarHolds` には前二者を渡し、シミュレータの昇圧薬離脱が後者を読む (Issue #4209)。 |
| `clinosim/modules/renal/clearance.py` `cockcroft_gault(age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard)` | 一つの Cockcroft-Gault のクレアチニンクリアランス (mL/min)。係数と端の方針は呼び出し側が渡す (`guard=True`: 体重かクレアチニンが正でない、または年齢が `age_base` 以上なら None)。式を書き直さない (Issue #4136)。 |
| `clinosim/modules/renal/dose_tiers.py` `creatinine_series(record, unit)` / `dose_periods(series, *, start, end, crcl_of, crcl_below)` | 記録のクレアチニン結果と、入院中の VTE 予防の用量の区間 (減量は一度だけ、以後は減量のまま)。クリアランス関数と閾値は呼び出し側が渡す。区間を書き直さない (Issue #4200)。 |
| `clinosim/modules/drug_safety/hyperkalemia.py` `respond_to_hyperkalemia(results, day_results, *, hold, last_day, day, ...)` / `clinosim/modules/renal/renal_replacement.py` `renal_replacement_step(aki, day_results, state, *, day, first_indication_day, last_session_day, ...)` | 入院日の結果が出た後の対応。この順に呼び、間と後に AKI と乳酸の経過 (`aki_course`, `lactate_course`) を挟む。どちらも当日前の入院の値を受け取り、新しい値 (`HyperkalemiaResponse`, `RenalReplacementStep`) を返して呼び出し側が反映する。乱数は引かない (Issue #4140)。 |
| `clinosim/modules/clinical_course/discharge_criteria.py` `DISCHARGE_CRITERIA` / `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` / `DischargeInputs` | 入院患者の早期退院を妨げる、または入院期間の上限で引き留める名前付きの理由。日次ループはリストに対して `any(blocks_release)` と `any(keeps_at_ceiling)` を評価する。新しい理由は、関数を担当モジュールに置いた新しい項目として加える (Issue #4142)。 |
| `clinosim/modules/clinical_course/complication_handlers/__init__.py` `COMPLICATION_ACTION_HANDLERS` / `run_complication_handlers(event, ctx)`; `clinosim/modules/clinical_course/complication_handlers/context.py` `ComplicationActionHandler(kind, order, applies, run)` / `ComplicationActionEvent` / `ComplicationActionContext` | 発生した合併症が抗菌薬と治療の段階の後に実行するアクションの種類 (非侵襲的陽圧換気、気道確保、ICU 転棟、AKI 時の薬剤キャンセル)。simulator が実装する context の上で `order` の順に実行する。新しい種類は handler のファイル 1 つと項目 1 つで加え、乱数が要るときは context のメソッド経由で入院の RNG から引く (Issue #4183)。 |
| `clinosim/modules/clinical_course/complication_handlers/antibiotic.py` `ANTIBIOTIC`; `clinosim/modules/clinical_course/complication_handlers/context.py` `TREATMENT_ORDER` | 感染性合併症の経験的抗菌薬で、registry の handler 10。`complication_actions.yaml` が指定する protocol の第一選択抗菌薬を入院の薬剤安全 gate (`ComplicationActionContext.gate_medication_orders`) に通し、gate が第一選択を除外したときは protocol の `alternative_penicillin_allergy` の薬を指示し、`ComplicationActionContext.chart` で投与を記録する (スタッフの抽選は入院の RNG)。日次ループは `TREATMENT_ORDER` より前の handler (`run_complication_handlers(..., before=TREATMENT_ORDER)`)、治療 / 中止の段階、残りの handler の順に実行する (Issue #4182)。 |
| `clinosim/modules/clinical_course/complication_handlers/stop_orders.py` `complication_stop_orders(ctx, day, complication_name, action, onset)` / `log_anticoagulation_withhold(ctx, regimen_action, onset, reason_key, complication_name, blocker, stopped_on_day)` / `localize_complication_name(complication_name, lang)` | 合併症の中止 action の中止マーカー (そのクラスの投与中の薬と予定の VTE 予防薬。`order.stop_marker` で作り、呼び出し側に返す) と、見送った治療量の抗凝固薬の safety-skip の記録。`ComplicationActionContext` (`is_still_running`、`dvt_prophylaxis_planned`、`protocol_drugs`、`log_safety_skip`) の上で動き、乱数は引かない (Issue #4184)。 |
| `clinosim/modules/clinical_course/complication_handlers/treatment.py` `TREATMENT` | 合併症アクション registry の handler 20: 合併症の中止 action の中止マーカー、治療の指示 (経口薬への導入期を伴う治療量の抗凝固、経口への切り替えを伴う PPI の静注、C. difficile の経口レジメン。出す時点で `ComplicationActionContext.gate_medication_orders_against` でゲートにかけ、`complication_treatment_seed` で投与を記録する)、頭蓋内出血による見送り。入院の乱数列からは引かない (Issue #4185)。 |
| `clinosim/modules/drug_safety/active_medications.py` `active_medications(patient, running=(), *, exclude=None)` | 薬剤安全ゲートが候補薬を照合する名前の一覧: 患者の持参薬(空の名前は除き、`exclude` が除く名前も除く)に、実行中の名前を続ける。ゲートを通る経路は「持参薬 + 実行中オーダー」をその場で組み立てず、これを呼ぶ(Issue #4191)。 |
| `clinosim/modules/order/medication_course.py` `medication_courses(orders)` / `running_order(orders, drug)` / `has_placed_order(orders, drug)` | 1 入院のオーダーから見た薬剤の投与経過 (`clinosim/types/medication_course.py` `MedicationCourse`: `drug_id`、`orders` / `order_ids`、`start`、`stop`)。発注済みの薬剤オーダーと中止マーカー (`order.stop_marker` で読む。薬剤の同一性は `is_same_drug`) からリストの順に作る。ある薬剤をまだ投与している最新のオーダー (後の中止マーカーがそれを止める) と、その薬剤の発注済みオーダーがあるか (中止マーカーは考慮しない) を返す。`stop_marker.running_order.marker_seen` を数える。乱数は引かない (Issue #4187)。 |
| `clinosim/modules/critical_care/oxygen_therapy.py` `o2_target(disease_id)` / `o2_for(spo2, disease_id, rng)` / `spo2_on_oxygen(room_air_spo2, flow, state, disease_id)` | 室内気 SpO2 の 1 測定に対する酸素療法: 酸素を始める目標値、それを下回る測定の流量とデバイス (呼び出し側の generator から 1 回引く)、その流量で記録する SpO2。バイタルのループと終末期経過は結果を `OxygenCourse.resolve` に渡す (Issue #4188)。 |
| `clinosim/modules/encounter/timing.py` `EncounterWindow(start, end=None)` / `place_in_window(when, window, policy="clamp")` | 基準時刻に乱数オフセットを足した時刻を、抽選の後でエンカウンターの期間内に置く。オーダーがエンカウンター開始より前の日時にならない: `clamp` は始点 (閉じた終点があればその終点) に留め、動かした回数を `encounter.window.clamped` として数える (`end` が None なら上限なし)。 |
| `clinosim/modules/drug_safety/engine.py` `rule_keeps()` / `drugs_yielding_to(candidate, active_meds)` / `yield_stop_intent(rule_id)` / `yield_stop_entry(verdict, *, encounter_id, stopped, kept, at, hospital_day)` | 二剤 rule がどの経路でも残す側 (`keeps`)、その側の薬を入院中に開始したときに外れる投与中の薬、その中止のマーカーの intent phrase と `switch` の安全スキップ記録。日次ループのゲートは薬の組み合わせを個別に扱わずこれを呼ぶ。乱数は引かない (Issue #4249)。 |
| `clinosim/modules/order/entry_dose.py` `resolve_entry_dose(spec, home_meds, weight_kg)` | プロトコルの薬剤項目の用量・投与経路・頻度。同じ薬の在宅処方を引き継ぎ (`home_dose: resume`)、なければ項目の `start_dose` (体重に基づく基礎インスリンの規則のときだけ `weight_kg()` を読む)、どちらもなければ項目自身の値。退院処方とケトアシドーシスの皮下インスリン移行が共有する (Issue #4186)。 |
| `clinosim/modules/metabolic/ketoacidosis_transition.py` `ketoacidosis_subcutaneous_orders(protocol_drugs, *, country_key, encounter_id, patient_id, attending_id, day, day_start, home_meds, weight_kg)` | 改善した糖尿病ケトアシドーシスの病日開始時点の皮下基礎インスリンのオーダー (プロトコルに基礎インスリンの項目がなければ None)。オーダーの配置と点滴の終了は呼び出し側が行う (Issue #4186)。 |
| `clinosim/modules/order/stop_marker.py` `stop_marker_order(drug_name, *, stops_order_id, stop_reason, ...)` / `STOP_REASONS` | 中止マーカーを書く: `DISCONTINUE: <drug>` オーダーを作る唯一の関数。id (合併症の理由なら合併症保留の id) と型付きの中止イベント `Order.stops_order_id` (止める投与中のオーダー) と `Order.stop_reason` (`STOP_REASONS` のキー) を書く。両方とも必須で、未知の理由は例外になる (Issue #4180)。 |
| `clinosim/modules/clinical_course/complication_handlers/__init__.py` `complication_discharge_effects(orders, patient, country, *, discharge_datetime, weight_kg, active_drugs)`、`clinosim/types/complication_discharge.py` `ComplicationDischargeEffects` | 入院中の合併症が退院処方について決めることを 1 つの値として求める (Issue #4201)。処方に加える項目、除外するクラスと除外しないクラス、出血で保留した在宅の抗凝固薬。`discharge_effects` を持つ合併症アクション handler が registry の順に寄与する。`build_discharge_rx(complication_effects=)` がこれを読む。simulator でその部分を計算し直さない。 |
| `clinosim/modules/observation/engine.py` `medication_effect_share(drug_id, home_medications, medication_orders, admission_date, current_day)` / `load_medication_effect_washout_days()` / `load_medication_effect_onset_days()` | 入院中のある日の、薬の検査値への作用の割合。コース開始後は作用発現期間で直線的に上がり、中止マーカーでコースが終わった後は washout で直線的に下がる (いずれもその時点の水準から)。常用薬は全量の作用から始まる (Issue #4178、#4274)。 |
| `clinosim/modules/drug_safety/admission_holds.py` `load_renal_medication_rules()` / `renal_admission_hold_reason()`、`clinosim/modules/drug_safety/vital_holds.py` `apply_vital_holds(mars, vitals, baseline, orders=())` / `mar_vital_hold_reason(drug_name, vitals)` / `latest_vitals_at(vitals, at, baseline)` | 在宅薬の入院時の腎機能による保留 (一覧の薬剤キー、記録する理由。退院時の腎機能による保留一覧も同じ薬剤一覧を読む) と、MAR のバイタルによる投与保留 (各投与の前の最新のバイタルで判定する SBP / HR の保留条件と、許容高血圧による保留)。(Issue #4207)。 |
| `clinosim/modules/renal/renal_antibiotic_dose.py` `apply_renal_dose_at_placement(order, patient, admission_datetime, first_dose_at, context)` / `has_renal_dose_rule(order, country)`; `clinosim/modules/order/mar.py` `earliest_dose_time(order, admission_datetime, dose_floor=None)` | 静注抗菌薬の腎機能による用量を、オーダーを出した時点で初回投与 (そのオーダーの最も早い投与時刻) について決める。オーダーが実際に投与する用量を記すようにするため (Issue #4179)。その時点までに結果の出たクレアチニン、無ければ普段のクレアチニンから決める (次の行)。 |
| `clinosim/modules/observation/engine.py` `medications_being_given(medications)` | 作用中の一覧のうち、その日にまだ投与している薬の項目 (中止後の washout 中の薬を除く): 検査の治療域を決める薬 (Issue #4280)。 |
| `clinosim/modules/order/renal_placement.py` `decide_renal_dose_at_placement(order, patient, admission_datetime, context, *, dose_floor=None)`; `clinosim/modules/physiology/engine.py` `baseline_creatinine(patient)` | 抗菌薬を腎機能による用量を決めた状態で出す (Issue #4179)。どのオーダー発行箇所 (日次ループの入院時オーダーと開始、合併症の抗菌薬、原因不明の病態の入院) もこれを呼ぶ。初回投与までに結果の出たクレアチニン、無ければ患者の普段のクレアチニン (`baseline_creatinine`: 慢性期の基礎状態のクレアチニン。`RenalDoseContext.home_creatinine` として渡す) から決め、添付文書が初回量を固定するときは指示どおりの初回量を記録する (`Order.renal_first_dose`)。MAR 生成は用量を決めない。 |
| `clinosim/modules/disease/discharge_holds.py` `discharge_hold_drug_keys(protocol)` / `held_home_medications(protocol, home_medications, prescribed)` | 疾患プロトコルが退院時に保留する薬のキー(`applies_at_discharge` の `medication_holds`)と、その保留で退院処方から外れた在宅薬。保留中の薬の記録(`types/patient.py` の `HeldMedication`)と退院時の文書はこの 1 つのリストを読む(Issue #4243)。 |
| `clinosim/modules/order/absolute_dose.py` `target_auc(text)` / `calvert_dose(auc, gfr_ml_per_minute)` | 用量として書かれた目標 AUC(「AUC5」→ 5.0)と、添付文書の Calvert の式 `auc x (GFR + 25)` によるカルボプラチンの mg 量。推算 GFR の上限は 125 mL/min(`calvert_dosing.yaml`)。乱数を使わない (Issue #4292)。 |
| `clinosim/modules/disease/discharge_holds.py` `is_resumption_due(hold, visit_day, chronic_conditions, *, creatinine)` / `hold_resume_rule(protocol, drug_name)` / `held_drug_keys(hold)` | 保留した在宅薬を受診で再開するか(保留したプロトコルの `resume` 規則: 入院初日からの日数、適応グループ。急性腎障害の保留では腎機能の回復、Issue #4350)、その規則、保留が覆う薬のキー(プロトコル項目のすべての薬、ともに保留するクラス) (Issue #4288)。 |
| `clinosim/modules/clinical_course/complication_actions.py` `held_antithrombotics(orders)` | 入院中に出血が保留し (止めた経口オーダーまたは合併症の治療オーダーを指す `complication_hold` の中止マーカー)、その後どのオーダーも再び投与していない抗凝固薬・抗血小板薬。入院後の状態書き換えの前に退院時に読む (Issue #4294)。退院処方はこれがあると脳卒中計画の薬を処方せず、各薬を `DISCHARGE_BLEED_WITHHOLD_RULE` で記録する。 |
| `clinosim/modules/order/renal_placement.py` `renal_dose_changes(orders, patient, admission_datetime, context, *, day, not_before, encounter_id, patient_id, ordered_by, dose_floor=None)`; `clinosim/modules/renal/renal_antibiotic_dose.py` `review_renal_dose(order, patient, admission_datetime, context, *, decided_at)` | 後のクレアチニンの結果が出たときに実行中の薬剤の腎機能による用量を見直す (Issue #4316): 最新の結果で用法が変わる実行中オーダーごとの中止マーカー (理由 `renal_dose_change`) と置き換えオーダー。書かれた用法 (`Order.renal_written_regimen`) から決め、次の投与から適用する。オーダーをその場で再調整したり、用量変更のオーダーを手で書いたりしない。 |
| `clinosim/modules/order/step_down.py` `step_down_entry` / `link_step_down` / `step_down_days_left` | プロトコルの注射の `first_line` の項目が指定する院内の経口への切り替え (`step_down`、Issue #4113): 指定された `discharge_oral` の項目、切り替え (投与期間は最終日の翌日の経口薬の最初の定時投与まで続き、経口のオーダーはそのときに開始してそれを置き換える)、退院時に残る経口の投与期間の日数。 |
| `clinosim/modules/renal/renal_antibiotic_dose.py` `treats_venous_thromboembolism(patient, disease_id="")` | 患者の抗凝固薬が静脈血栓塞栓症を対象とするかどうか (Issue #4285): 入院の疾患が静脈血栓塞栓症の疾患であるか、患者が静脈血栓塞栓症のコードの慢性疾患を持つ場合 (`renal_antibiotic_dosing.yaml` の `venous_thromboembolism`)。経口の腎機能規則 (`oral_band_decision(..., vte=...)`、`oral_renal_dose_at_placement(..., disease_id)`) はそのとき、その適応のより厳しい制限 (`vte_withhold_max_crcl`) を適用する。 |
| `clinosim/modules/order/anticoagulant_reversal.py` `anticoagulant_reversal_orders(reversal_block, home_medications, results, *, country, weight_kg, admission_datetime, encounter_id, patient_id, ordered_by)`、`prothrombin_complex_units_per_kg(inr)`、`factor_xa_reversal_regimen(drug, home_dose, country)` | プロトコルの `anticoagulant_reversal` から保留した在宅抗凝固薬の単回の中和オーダー、投与前 PT-INR に対するプロトロンビン複合体製剤の単位/kg、第Xa因子阻害薬とその用量に対するアンデキサネット アルファの用法 (`low` / `high`) (Issue #4306)。 |
| `clinosim/modules/order/renal_placement.py` `decide_home_medication_renal_dose(drug_id, dose, frequency, patient, encounter_id, admission_datetime, ordered_at, context)`、`clinosim/modules/renal/renal_antibiotic_dose.py` `oral_renal_dose_at_placement(drug_id, dose, per_day, patient, encounter_id, admission_datetime, first_dose_at, context)` | 継続する持参薬の入院時オーダーを、その退院処方の項目が読む経口の腎機能区分で決める (Issue #4319、`discharge_oral`)。初回投与までに結果が出たクレアチニン、無ければ普段のクレアチニンから決め、区分の判断 (投与見合わせ、または用量の文と下げたかどうか) とクリアランスを返す。区分かクリアランスが無ければ `None`。退院処方の項目の `oral_band_decision` も同じ区分の関数を使う。 |
| `clinosim/modules/clinical_course/complication_actions.py` `stop_action_of_marker(order)` / `discharge_held_antithrombotics(orders)` | オーダーがどの中止アクションのマーカーかを、マーカーを書くときに設定する `Order.stop_action` から読む (出血による保留は中止理由が共通。このフィールドは CIF に書かない内部値)。また `held_antithrombotics` の薬のうち退院時にも保留を続けるものを、アクションの `discharge_hold` の理由の句とともに挙げる (頭蓋内出血の `hold_antithrombotics`)。退院処方はそのような在宅薬を再開せず外す (Issue #4337)。 |
| `clinosim/modules/disease/discharge_holds.py` `resume_rule(hold)`、`clinosim/modules/renal/aki_response.py` `aki_hold_resume_when(drug)` / `stay_baseline_creatinine(results)` / `is_renal_recovered(creatinine, baseline)` | 保留中の薬の再開規則(プロトコル項目の `resume`、AKI 経過の保留では `aki_response.yaml` の `resume` ブロック)、入院中のクレアチニンの最低値(AKI 定義の基準値)、後のクレアチニンがそれに対して AKI 定義を満たさなくなったか(基準値の `ratio` 倍未満) (Issue #4350)。 |
| `clinosim/modules/order/stop_marker.py` `stop_order(order, *, stop_reason)` | 中止マーカーなしでオーダーを中止する: `status` を stopped にし、`Order.stop_reason` (`STOP_REASONS` のキー。未知のキーは例外) を設定し、`order.stop_reason.recorded.<key>` を数える。オーダーを自ら中止するすべての箇所がこれを呼び、入院後の中止フリップはオーダーを終える中止マーカーの理由でこれを呼ぶ。終了時刻は呼び出し側が決める。乱数は引かない (Issue #4353)。 |
| `clinosim/modules/observation/engine.py` `anticoagulation_indication(diseases, chronic_conditions)` | 抗凝固薬を服用している患者の適応 (入院の疾患プロトコル、無ければ患者の慢性疾患)。`determine_flag` / `therapeutic_range` に `indication` として渡し、治療域の行を選ぶ (Issue #4372)。 |
| `clinosim/modules/observation/engine.py` `anticoagulation_indications_of(chronic_conditions)` | 患者の病名が持つ抗凝固の適応をすべて返す。入院ごとのプロトコルを持たない FHIR 出力の読み手向けで、`clinosim eval` はワルファリンの INR をそのすべての目標範囲で判定する (Issue #4768)。 |
| `clinosim/modules/observation/engine.py` `record_anticoagulation_indication(record)` | 同じ適応を CIF レコード (最初の ground-truth 疾患と患者の慢性疾患) から読む。シミュレーション後に動くコード (FHIR の基準範囲、enricher) が使う (Issue #4372)。 |
| `clinosim/modules/prophylaxis/engine.py` `is_prophylaxis_ended_by_anticoagulation(orders, at)`、`bleed_hold_time(orders, drug)` | `at` までにオーダーされた合併症の治療的抗凝固薬が入院の予定の VTE 予防投与をすでに終わらせたか (その場合、出血は予防投与の保留を書かない)、および予防投与薬の最初の `complication_hold` 中止マーカーの時刻 (これ以降に予防投与オーダーは開始しない) (Issue #4384)。 |
| `clinosim/modules/clinical_course/complication_actions.py` `complication_held_classes(marker)` / `has_complication_hold_on(orders, order, bleed_hold=None)` | 合併症の保留・中止マーカーが入院の残りの期間保留する薬効分類 (止めた薬の分類のうち中止アクションが挙げるもの。アクションの除外分類とともに返す) と、入院のオーダーのうち薬剤オーダーより前の時刻でその分類を保留するマーカーがあるか、または入院の頭蓋内出血による保留がその時刻にその分類を除外するか (Issue #4457)。日次ループはそのようなオーダーを置かない (Issue #4385)。 |
| `clinosim/simulator/daily_loop.py` `loop_day_order_time(admission_datetime, day)` | ループ日のオーダーを置く時刻 (脳卒中計画の手順、アーキタイプの追加検査・中止・開始、治療強化)。ループ日 0 は入院の 2 時間後、ループ日 N (N >= 1) はその暦日の 10 時から正午までで、その日の合併症の発症時刻である正午より前 (Issues #4336、#4385)。 |
| `clinosim/modules/drug_safety/admission_holds.py` `has_renal_list_hold(drug, country, value_of)` / `renal_hold_limit(drug, country)`、`clinosim/modules/renal/renal_antibiotic_dose.py` `clearance_of_creatinine(patient, encounter_id, admission_datetime, creatinine, country)` | 腎機能の薬剤一覧の薬を入院時・退院時・腎機能による保留を見直す外来受診で腎機能を理由に保留するかを、その国の添付文書 (`renal_medication_rules.yaml`: 添付文書が示す指標 (eGFR またはクリアランス) での上限を、判断時点の患者の値で読む。値も上限もなければ保留しない。Issue #4548) で決める関数と、呼び出し側が選んだクレアチニン (入院時は普段のクレアチニン) の Cockcroft-Gault クリアランスを `creatinine_clearance` と同じ式と入力で求める関数 (Issue #4394)。 |
| `clinosim/modules/renal/renal_antibiotic_dose.py` `has_renal_review_rule(order, country)`、`written_renal_regimen(order)` | 毎日の腎機能による見直しがオーダーを読むかどうか (抗菌薬の規則、または経口の区分を持つ薬剤の経口オーダー、Issue #4422) と、区分が書き換える前の書かれたとおりのオーダーの用法の項目 (`Order.renal_written_regimen`)。規則の表を直接調べたり、用法の項目を手で写したりしない。 |
| `clinosim/modules/clinical_course/complication_actions.py` `is_hold_marker(order)` | 中止マーカーが出血のために薬を保留するか: 型付きの理由が `complication_hold` であるか、`stop_reason` が `complication_hold` の中止アクションを持つ (`Order.stop_action`。`hold_antithrombotics` を名指す病態経過の中止、Issue #4429)。`held_antithrombotics` と `discharge_held_antithrombotics` が使う唯一の判定。 |
| `clinosim/simulator/daily_loop.py` `_discharge_day_doses(stay, run, day)`、`clinosim/simulator/medication_pipeline.py` `doses_before_discharge(administrations, discharge)` | 退院日の投与 (Issue #4430)。日ごとのループのあとにその病日を始め、暦日全体を入院の保留とともに記録する。記録の組み立てで退院時刻以前の投与を残す。 |
| `clinosim/modules/clinical_course/terminal_course.py` `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter)` | enricher が作った報告のうち死亡より後のもの (院内感染の培養、画像検査のレポート) を除き、それが答えるオーダーを取り消す。死亡時刻ちょうどの報告と時刻のない報告は残す。`counter` を数える。乱数は引かない (Issue #4448)。 |
| `clinosim/modules/clinical_course/terminal_course.py` `record_death_time(record)` | 入院の後に動く enricher のための、記録の入院が終わった死亡の時刻: `deceased` の記録の `patient.death_datetime`、それ以外は None (Issue #4448)。 |
| `clinosim/modules/clinical_course/complication_actions.py` `record_stay_bleed_hold(current, stop_action, at)` / `classes_held_for_stay(hold, at=None)` | 入院の頭蓋内出血による抗血栓薬の保留 (`StayBleedHold`)。退院時にも保留を続ける (`discharge_hold`) 中止アクションの最初の中止が、合併症か病態経過の中止かを問わず、保留するオーダーの有無にかかわらず一度だけ記録する。もうひとつはそれを読む唯一の関数で、ある時刻 (`at` を省くと退院時) に除外する薬効分類を返す。後の合併症の抗凝固薬、脳卒中の計画のステップ、日次ループの配置ゲート (`has_complication_hold_on`)、退院処方が読む (Issue #4457)。 |
| `clinosim/modules/order/step_down.py` `continue_parenteral_while_nil_by_mouth` | その日の MAR の前に、経口薬の投与時刻に患者が絶飲食であれば経口への切り替えの注射薬を投与する (Issue #4466): 切り替えを翌日に移すか、次の経口投与まで注射薬を再び投与する (`RESUMED_ORDER_ID_INFIX`)。 |
| `clinosim/modules/observation/findings.py` `has_finding(name, value, *, age_months=None)` / `finding_threshold(name, *, age_months=None)` / `exit_threshold(name)` / `clinical_finding(name)` / `child_low_bound(child, edge)` | バイタルの測定値が `observation/reference_data/clinical_findings.yaml` の名前つきの臨床所見 (発熱、頻脈、SpO2 低下など) に当たるか、その年齢に適用する閾値、経過の記述が所見を解除する値 (Issue #4502)。バイタルを独自の数値と比較しない。 |
| `clinosim/modules/order/dose_text.py` `parse_strength(text, *, variant)` / `rewrite_dose(text, replacement, *, variant)` / `StrengthVariant` | 用量テキストの最初の強度 ("600mg"、"4.5g"、"875/125mg"、"80-125 mL/h") を名前付き変種で読み取る、またはそれを置き換えたテキストを返す。強度パターンを書く唯一の場所 (Issue #4507)。 |
| `clinosim/modules/order/frequency.py` `is_as_needed_frequency`, `frequency_in_text`, `resolve_timing_repeat` | 頻度ラベルが頓用か、用量文が述べる頻度、ラベルの頻度 (simulator・narrative・FHIR アダプターが共通に読む。FHIR アダプターは Timing を組み立てるだけ)。 |
| `clinosim/modules/order/dose_text.py` `parse_route(text, *, variant)` / `RouteVariant` / `split_loading_dose(dose_str)` / `first_phase(text)` / `stated_course_days(text)` | 用量テキストの投与経路を名前付き語彙で読む (大文字化)、「X loading, then Y」の負荷量と維持レジメン、「x<N> days, then ...」の第 1 相、テキストが示す投与期間 (Issue #4509)。 |
| `clinosim/modules/physiology/engine.py` `perfusion_acute_reading(state)` / `lactate_perfusion_deficit(state)` / `perfusion_healthy_reference(profile)` | 急性の判断が読む灌流 (値に、基準値が年齢の健常参照値を下回る慢性の不足分を加えたもの)、乳酸と pH の乳酸項が読む低下、およびその健常参照値。`perfusion_status` の新しい読み手はこれらか値そのものを使い、physiology SPEC の「Readers of `perfusion_status`」に区分とともに載せる (Issues #4539, #4540)。 |
| `clinosim/modules/physiology/discharge_carry.py` `carry_discharge_state(state, patient, at)` / `discharge_state(final, carried_in, discharge_date)` / `carried_offsets(discharges, on)` | 退院時の状態を後の受診へ持ち越す (Issue #4544)。生存退院では慢性基準値をもつ軸の急性オフセットを記録し (`discharge_state`、入院の書き戻しが `HospitalizationSummary.discharge_state` と `visit_ledger.discharge_states` に書く)、慢性状態から始まるすべての受診 (入院、原因不明入院、救急、外来、モニタリング検査、予防接種時のバイタル) は `initialize_state` の直後に `carry_discharge_state` で直近の退院のオフセットを減衰・上限処理して加える。規則は physiology SPEC の「Discharge state carried into later encounters」。 |
| `clinosim/modules/renal/renal_antibiotic_dose.py` `estimated_gfr_of_creatinine(patient, at, creatinine, country)` / `estimated_gfr_at(patient, at, context)` | 呼び出し側が選んだクレアチニン、またはある時点で `creatinine_clearance` が読むクレアチニンの eGFR (mL/min/1.73 m2) を、国の推算式 (`physiology/egfr.py` の `estimated_gfr`) と満年齢で求める。添付文書が eGFR で示す薬に使う腎機能の提供関数 (Issue #4548)。 |
| `clinosim/modules/longitudinal/engine.py` `latent_at(person, when, name)` | `when` の年の経年 latent (`"bmi"`、`"sbp"`、`"ldl"`) を返す (Issue #4550)。その年の受診が読む値 (activator の BMI と基準 SBP、`physiology.ldl_latent_at` の LDL)。最初のスナップショットより前の年は最初のスナップショットを読み、無ければ `None`。 |
| `clinosim/modules/patient/medication_timeline.py` `medications_of_record(record)` / `with_medications(patient, medications)` | 記録の encounter 開始時の常用薬(記録の `home_medications_at_admission`、無ければ最初の encounter 開始時点の `medications_on`)。CIF writer が記録の `patient.current_medications` として書き、モニタリング enricher が読む。および指定の薬リストを持つ患者(現在のリストと同じなら同じオブジェクト、違えばコピー)。患者を受け取る処理のため(Issue #4577)。 |
| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages(history, *, person_id, sex, date_of_birth, age, codes, year)` | 実行中に問題リストへ加わり、まだスナップショットに項目のないステージ付き慢性 code (入院で暗示される併存症、退院時診断) のステージ階段を始める。ステージは code 自身の `initial_distribution` から人物単位のシード `seeding.longitudinal_stage_seed(person_id, code)` (共有ストリームなし) で引き、`year` 以降の最初のスナップショットへ書くので、その年の記録はステージを述べる (Issue #4669)。記録が述べるステージは、すべてのステージ付き code に共通の唯一の参照 `patient/activator.py::_stage_at_year` が読む。最初のスナップショットより前の年は、その code を持つ人については最初のスナップショットのステージを取る (Issue #4668)。ガード: `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py`。 |
| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages` (拡張) と `clinosim/modules/patient/activator.py` `chronic_stage_at_year` | Markov 階段ではない 2 つのステージ付き問題を同じ呼び出しで、人物と code のために既に作る生成器から (新しいシードなしで) 引く。実行中に加わった糖尿病問題の HbA1c 潜在変数 (`hba1c_trajectory.yaml` の `ar1` `initial`、問題リストに加わった年のスナップショットへ書く) と、暗示された `I10` のステージ (`sample_chronic_stage`、活性化が引く分布と同じ、`chronic_stages["I10"]` へ書く)。`chronic_stage_at_year` は付与段階が使う唯一の参照で、糖尿病 code はスナップショットから `"HbA1c x.x%"` を (活性化と共通の `_diabetes_stage_at_year` で)、他の code は階段のステージを述べる (Issue #4686)。HbA1c 検査は `hba1c_latent_at` (= `longitudinal.latent_at`、最初のスナップショットより前の年は最初のスナップショットを取る) で潜在変数を読み、糖尿病を持つ記録にだけ使うので、一人の全記録が 1 つの系列で述べられる。ガード: `tests/unit/modules/longitudinal/test_implied_stage_seed_4686.py`。 |
| `clinosim/modules/_shared.py` `is_drug_spec_in_age_band(spec, patient_age)` | 薬剤 spec の年齢帯が患者の年齢を含むか。患者に薬剤を選ぶ箇所で適用する。規約: medication-lifecycle-spec。 |
| `clinosim/modules/order/engine.py` `parse_dose_string(dose_str)` | 用量テキスト (`500mg PO BID`) を数量・単位・頻度・投与経路・投与日数に分解する。別の用量パーサーを書かない。規約: medication-lifecycle-spec。 |
| `clinosim/modules/population/encounter_anthropometry.py` `encounter_weight_kg(patient, encounter_id, encounter_datetime, country)` / `encounter_anthropometrics(patient, encounter_id, encounter_datetime, country)` | 受診時に記録する身長・体重・BMI。id のハッシュで、FHIR 出力・ナラティブ・健診が同じ値を再計算する。別に導出しない。規約: determinism-and-rng-spec §3。 |
| `clinosim/modules/staff/engine.py` `assign_staff(event_type, department, roster, rng)` | 臨床イベントの担当スタッフ (`{イベント内の役割: staff_id}`)。診療科の専門に合う者を先に、次に同職種の誰か。規約: encounter-lifecycle-and-export-spec。 |
| `clinosim/modules/physiology/engine.py` `derive_observed_vitals(state, baseline, timestamp, rng, ...)` | 隠れた生理状態と測定ノイズから観測バイタルを導く唯一の経路。入院・ED・外来で共通 (AD-57)。 |
| `clinosim/modules/observation/avpu.py` `avpu_from_state(state, disease_id, day, rng)` | 生理状態から推定する AVPU 意識レベル。他の場所で推定しない。 |
| `clinosim/modules/clinical_course/complications.py` `complication_names(entries)` | 合併症エントリの `name` を順に取り出す (空の名前は除く)。検証・出力・文書の読み取り経路。 |

## 8. FHIR の組み立て (Layer 4)

Governing guide: [`fhir-data-generation-logic.ja.md`](fhir-data-generation-logic.ja.md) (表示の規則は code-mapping spec が優先)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/modules/output/fhir_r4/lib/context.py` `BundleContext` | 全ビルダー共通の入力 (record、国、名簿、病院設定)。 |
| `clinosim/modules/output/fhir_r4/lib/common.py` `system_coding(system_key, code, lang)` / `dual_slot_concept(system_key, code, lang, text=)` | すべての Coding と CodeableConcept。英語のみの体系の dual-slot 規則を内蔵。 |
| `clinosim/modules/output/fhir_r4/lib/us_core_terminology.py` `us_core_coding(section, key, country, lang)` | 全国共通のコードが US Core の value set に無いときに足す Coding (手術室の `Location.type`、`PractitionerRole.code` の機能)。US Core を適用しない国では `None`。 |
| `clinosim/modules/output/fhir_r4/lib/common.py` `display_entry(text)` | `{"display": text}` または `{}`。Coding に空の display を入れない。 |
| `clinosim/modules/output/fhir_r4/lib/common.py` `build_diagnosis_codeable_concept`, `severity_coding`, `survey_category`, `make_participant`, `build_reference_range`, `build_address`, `build_telecom`, `build_presented_form`, `map_encounter_status`, `entry` | Condition・Observation・Encounter・Patient・DiagnosticReport の定型部品。 |
| `clinosim/modules/output/fhir_r4/lib/dosage.py` `build_dosage_instruction`, `build_route_concept`, `canonicalize_route`, `is_rate_unit`, `augment_iv_dosage_with_rate`, `map_mar_status` | 用法・経路・タイミング・投与ステータス。 |
| `clinosim/codes/route.py` `iter_route_values(data)` / `validate_yaml_route_value(...)` | プロトコル YAML の投与経路値をすべてたどり検証する。 |
| `clinosim/modules/output/fhir_r4/lib/fhir_time.py` `to_fhir_datetime` / `to_fhir_instant` / `to_fhir_date` / `to_fhir_deceased_datetime` / `tz_suffix_for_country` / `derive_meta_last_updated` | すべての FHIR の date・dateTime・instant (国のタイムゾーン付き)。 |
| `clinosim/modules/output/fhir_r4/lib/ids.py` `derive_opaque_id` / `structural_key_system` / `wrap_as_identifier` / `vital_sign_structural_key` / `vital_set_occurrences` | リソース id と、構造キーを往復できる identifier。バイタルサインのセットから作る Observation のキー (受診・測定時刻・項目。リスト位置は使わない、Issue #4347)。 |
| `clinosim/modules/output/fhir_r4/lib/ecs_extensions.py` `attach_ecs_institutional_extensions` / `build_ecs_institution_extension` / `build_ecs_department_extension` | JP eCS の医療機関・診療科 extension。 |
| `clinosim/modules/output/fhir_r4/demographics/patient.py` `patient_ref` / `clinosim/modules/output/fhir_r4/encounters/encounter.py` `encounter_ref` / `clinosim/modules/output/fhir_r4/conditions/primary_ref.py` `primary_condition_ref` | 患者・encounter・主病名への参照。`"Patient/" + id` を手で組まない。 |
| `clinosim/modules/output/fhir_r4/labs/coding_package.py` `load_lab_coding_package(...)` | 国ごとの検査コード (LOINC / JLAC10)。 |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `EncounterAttribution` / `encounter_attribution(ctx)` | ED 経由入院のリソースが最終的に付く encounter (入院または ED bridge)。`BundleContext.encounter_attribution` にレコードごとに 1 回決め (`EncounterAttribution.of_record(record)`)、`EncounterAttribution.encounter_for(resource_type, clinical_time, doc_type)` で問い合わせる。IMP id・bridge id・ED 窓をリソースごとに導出し直さない (Issue #4192)。 |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `attributed_encounter_id(attribution, encounter_id, resource_type, clinical_time, doc_type)` | FHIR builder が `encounter_id` に付けるはずのリソースに参照させる encounter。ED 経由入院で ED に振り分けるリソース (自身の臨床時刻、または ED の文書種別による) は ED bridge、それ以外は `encounter_id`。builder の中で ED 窓の判定を書き直さない (Issue #4193)。 |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `attributed_order(attribution, encounter_id, resource_type, clinical_time, requester_id)` | FHIR のオーダー (MedicationRequest、ServiceRequest) の encounter と requester。encounter は `attributed_encounter_id` のもの、ED bridge に載せるオーダーの requester はその入院の ED 医師。オーダーの builder は `_finalize_resource` の前にこれを呼び、requester を写す要素にも同じ値を書く (Issue #4234)。 |
| `clinosim/modules/output/fhir_r4/lib/dosage.py` `apply_timed_infusion(dosage, order)` | オーダーが時間を定める単回の持続静注(`administration_start` と `administration_end` を持つ `single_dose`、FOLFOX の 46 時間フルオロウラシル)の投与時間: MedicationRequest と MedicationAdministration の dosage に `timing.repeat.duration` を時間で記し、後者では `effectivePeriod` になる。それ以外のオーダーには何もしない (Issue #4348)。 |
| `clinosim/modules/output/fhir_r4/lib/ids.py` `dated_record_structural_key` / `dated_record_occurrences` | Braden、Morse、Barthel、摂取量、尿量、排出量の Observation のキー (受診、記録日、測定項目。同日の記録は順位で区別し、リスト上の位置は使わない。Issue #4389)。 |
| `clinosim/modules/output/fhir_r4/lib/ids.py` `medication_administration_structural_key` / `medication_administration_occurrences` | MedicationAdministration のキー (受診・order id・予定時刻、同じオーダーと時刻の双子の中での順位。リスト位置は使わない、Issue #4390)。 |
| `clinosim/modules/output/fhir_r4/lib/ids.py` `immunization_structural_key` / `immunization_occurrences`, `culture_structural_key` / `culture_occurrences`, `susceptibility_structural_key` / `susceptibility_occurrences` | Immunization (患者・ワクチンコード・日付)、微生物検査の培養 (受診・検体・採取時刻。Specimen・菌・感受性・レポートの id はこれから導く)、感受性結果 (培養キー・抗菌薬) のキー。双子の中での順位を使い、リスト位置は使わない (Issue #4391)。 |
| `clinosim/modules/output/fhir_r4/lib/dosage.py` `iv_administration_minutes(display_name, *, route, drug_id, frequency, dose_text)` | 1 回の静注の投与時間(分)を `augment_iv_dosage_with_rate` と同じ判断で返す: オーダーが決める投与方式で時間を定める(`bolus`)静注ならカタログの `duration_minutes`。静注以外の経路、速度を書いた用量テキスト、ワンショット(push)、持続静注では `None`。化学療法の受診は薬の順序と Procedure の長さをこれで決める (Issue #4397)。 |

## 9. Narrative の文言 (Stage 2 テンプレート)

Governing spec: [`narrative-and-document-generation-spec.ja.md`](narrative-and-document-generation-spec.ja.md)。

| ヘルパー | 用途 |
|---|---|
| `clinosim/modules/document/narrative/_vitals_line.py` `format_vitals_line` | 全文書が使う唯一のバイタル行。 |
| `clinosim/modules/document/narrative/_vitals_line.py` `vitals_in_window` / `latest_vitals_set` | ある時間枠 (看護の勤務帯) の測定と、その中の各バイタルの最新値。 |
| `clinosim/modules/document/narrative/_as_of.py` `in_force_at(records, as_of, key=)` | 文書の作成時刻に有効な日付つき記録 (ADL、看護リスク評価)。在院中最後の記録を位置で取らない。 |
| `clinosim/modules/document/narrative/_as_of.py` `recorded_by` / `results_known_at` / `results_after` / `procedures_started_by` / `procedures_after` | 日付つき記録・検査結果・処置を文書の作成時刻までに絞る。ノートは時刻の比較をその場で書かない。 |
| `clinosim/modules/document/narrative/_prescription_line.py` `prescription_bits(med, lang, drug_name=, show_route=)` | 処方行の用量・投与経路・頻度・日数 (ED の持ち帰り処方、退院サマリー、外来 SOAP)。生の `frequency` / `days_supply` は読まない。 |
| `clinosim/modules/document/narrative/_visit_reason.py` `join_sentences(sentences, lang)` | すでに文末記号で終わる文を、記号を重ねずに一つの段落にする (文末記号に安全な連結)。 |
| `clinosim/modules/document/narrative/renderers/section_builders/chief_complaint.py` `encounter_chief_complaint(ctx)` / `chief_complaint_texts(ctx)` | 受診の主訴は一つ。提示された症状かどうかを照らす、表示される主訴と記録された主訴の文。 |
| `clinosim/modules/document/narrative/_outpatient_results.py` `known_labs(ctx)` / `note_time(ctx)` / `latest_lab_stage(code, stored, labs)` | 外来ノートの時刻に判明している検査結果と、それが示す慢性疾患の病期。 |
| `clinosim/modules/document/narrative/_progress_exam.py` `agreeing_clauses(text, states, lang)` | その期間の測定値と矛盾する身体所見の句を落とす (日々の経過記録)。 |
| `clinosim/modules/document/narrative/renderers/_exam_agreement.py` `agreeing_clauses(text, states, lang)` | 疾患の身体所見を来院時の測定値に照らして同様に落とす (ED ノートと入院時記録)。 |
| `clinosim/modules/document/referral_recipient.py` `is_transfer_disposition` / `select_external_hospital` | 紹介状の宛先。転院・転送を伴う退院区分のときだけ、その国の外部病院から決定的に選ぶ。 |
| `clinosim/modules/document/narrative/_narrative_interpretation_thresholds.py` `bmi_band` / `bp_band` | BMI と血圧の文言の区分。 |
| `clinosim/modules/document/narrative/_safety_skips.py` `safety_skip_line` | 保留・スキップされた投与 (安全イベント) の文。 |
| `clinosim/modules/document/narrative/_template_helpers.py` `allergen_display` | 文書中のアレルゲン名。 |
| `clinosim/modules/document/narrative/_hedging.py` `hedged_phrase` | 決定的に選ぶ留保付きの臨床表現。 |
| `clinosim/modules/document/narrative/_chronic_soap.py` `resolve_chronic_soap` | 外来記録の慢性疾患 SOAP 文。 |
| `clinosim/modules/document/narrative/_replacement_localization.py` `localize_token` | replacement strategy のセクション内のトークンのローカライズ。 |
| `clinosim/modules/document/narrative/renderers/_shared_helpers.py` `ordered_chronic_conditions(ctx)` | 記録に書く慢性疾患の問題リスト。全疾患を、その受診・入院自体の疾患を先頭にして返す。 |
| `clinosim/modules/order/mar_schedule.py` `admin_hours_from_frequency(freq_per_day)` / `first_dose_time(order, day, admission_datetime, *, given_from, order_day, admin_hours, patient_id)` / `first_dose_delay_min(patient_id, order_id, kind)` / `first_dose_spacing_sec(interval_hours)` / `start_day(order, admission_datetime)` / `given_dose_text(order, patient, weight_kg=None)` / `prn_category(drug_name)` / `is_triggered_prn(order)` | MAR の投与時刻枠: 処方の頻度の投与時刻の枠、定時から外れた初回投与 (オーダーのハッシュで、乱数は引かない)、その後の間隔、投与記録に書く用量、定時オーダーを最初に投与する入院日、PRN の発動の区分 (Issue #4208)。 |
| `clinosim/modules/order/mar.py` `generate_mar(patient, orders, day, admission_datetime, *, roster, rng, ...)` | 発注済み薬剤オーダーの日々の MAR。どちらの入院ループも、その日に開始したオーダーも、投与はこれで記録する (定時枠、定時から外れた初回投与、`drug_safety.mar_holds` の投与保留、腎機能による初回投与の調整)。`rng` から引くのは担当者の割り当てだけ (Issue #4206)。 |
| `clinosim/modules/order/mar_schedule.py` `no_amount_dose_text(order)` | 量も速度も示さないオーダーの投与記録に書く用量。オーダーに記載された用量指示 (`dose_text_en`)、無ければ空。薬剤名にはしない (Issue #4291)。構造化した用量の無い MAR の書き手はこれを使う。 |
| `clinosim/modules/order/mar_schedule.py` `anchored_dose_times(order, day, admission_datetime, interval_hours, *, first_dose_at=None)` | オーダーの開始時の初回投与 (`first_dose_at_start`) (Issue #4440) または腎機能調整の抗菌薬の指示どおりの初回投与 (`renal_first_dose`、`first_dose_at` に投与、Issue #4115) に続く投与の、ある入院日の予定時刻: 初回投与に投与間隔の倍数を足した時刻で、初回投与の時刻を保つ。それ以外のオーダーは `None`。 |
| `clinosim/modules/document/narrative/_state_change.py` `Transition` / `classify_transition(prev, cur, rule)` | 2 時点の間の経過の語 (新規、持続、改善、増悪、消失、不変など) を名前つきの規則 (`FindingCourseRule`、`LabFlagTrendRule`、`LabMeaningfulChangeRule`、`RespiratoryDirectionRule`) で選ぶ (Issue #4503)。語を文字列リテラルで書いたり、独自に判定したりしない。 |

English counterpart: [`shared-helpers-catalog.md`](shared-helpers-catalog.md).
