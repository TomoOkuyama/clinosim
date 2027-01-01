# 名称 — 仕様

位置づけ: **規範**。名前(関数、フィールド、定数、モジュールとファイル、YAML のファイルとキー、条件名、列挙値、ID、カウンタ、テストファイル、エラーメッセージ)を追加する変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`naming-spec.md`](naming-spec.md)。

関連仕様(本書では繰り返さずリンクする):
- 条件の語彙が解決する名前と、名前の追加方法: [`condition-vocabulary-spec.ja.md`](condition-vocabulary-spec.ja.md)。
- 参照 YAML の読み込みと検証、共有するキー形式: [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。
- コード体系のキーと内部コード: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md)。
- `Resource.id` の作り方: [`fhir-data-generation-logic.ja.md`](fhir-data-generation-logic.ja.md) §D.1。
- フォルダ、ファイル、クラス: [`design-principles.ja.md`](../architecture/design-principles.ja.md) §9。

## 1. 原則

1. **一つの意味に一つの名前。** 同じものは、どのファイルでも同じ名前で書く。二つ目の綴りは、両方が動いていても欠陥である。
2. **読み手に必要なことは名前に書く。** 数値の単位、関数が乱数を引くかどうか、値が日付か日時かは、名前でわかる。
3. **YAML を編集する人のために書く。** 一つのファイルを覚えた医療従事者が、次のファイルも書ける。YAML の名前は小文字の単語を `_` でつなぎ、その分野で使わない略語は使わない。
4. **減る方向にしか動かない数で維持する。** 規則より前からある名前は、規則ごとに数えてコミット済みの baseline に置く。合計は増やせず、新しい名前は規則に従う。既存の名前の改名はそれだけの変更で行い、生成結果が変わる改名はそのことを明記する。

## 2. Python

| 規則 | 正準形 | 例 | ガード |
|---|---|---|---|
| モジュール・関数・変数・フィールドは snake_case、クラスは PascalCase、モジュール定数は UPPER_SNAKE_CASE。 | — | `state_engine.py`、`PatientProfile`、`MAX_STAY_DAYS` | ruff の `N` 規則(有効な範囲)、レビュー |
| YAML ファイルを読む関数は `load_<対象>`(非公開は `_load_<対象>`)。読み込み済みデータの一部を返すアクセサは、その部分の名前にし、自分ではファイルを読まず、ローダーを呼ぶ。ファイルの一覧を順に処理する関数 (レポート、監査) は、ループの中で `load_data_yaml` を使って 1 つずつ読み、作るものの名前にする。 | `load_<対象>()` | `load_dose_rounding()`。`dose_rounding_rules()` / `_table()` / `get_config()` は不可 | `loader_prefix` |
| 戻り値の注釈が `bool` の関数は、文として読める名前にする。状態や所有は `is_`、`has_`、`can_`、`should_` で始める。動詞を持つ文は、その動詞を三人称のまま先頭または主語の後に置く(`matches_<何>`、`ventilation_blocks_release`、`procedure_is_emergent`)。使える動詞は `tests/unit/naming.py` の `PREDICATE_VERBS` に列挙したものに限り、新しい動詞は同じ変更でそこに足す。処理を行ってその成否を返す関数は、動作の動詞で始める(`apply_`、`mark_`、`evaluate_`、`check_`、`sample_`。一覧は `ACTION_VERBS`)。プロパティも同じ規則に従う(`course.is_active`)。 | `is_<状態>`、`has_<もの>`、`<主語>_<動詞>s_<目的語>` | `is_nil_by_mouth()`。`nil_by_mouth()` は不可。`is_in_window()`。`in_window()` は不可。`has_home_anticoagulant()`。`home_anticoagulant()` は不可 | `predicate_prefix` |
| 動詞で、乱数を引くかどうかを示す。`sample_<対象>` は分布から引く。乱数生成器を受け取るか、自身の引数から作った seed で生成器を作る(`default_rng(seed_of(person_id))`)。`select_<対象>` は規則で選び、生成器を受け取らない。id の安定ハッシュによる選択は規則にあたる。`pick_`、`draw_`、`choose_`、`roll_` は使わない。 | `sample_` / `select_` | `sample_ward(department, hospital_ops, rng)`、`sample_marital_status(person_id, …)`、`select_external_hospital(patient_id, …)` | `draw_verb` |
| ほかの動詞も意味を一つに決める: `build_` は与えられた事実から出力の構造を組み立てる。`derive_` は乱数を引かずにほかの値から計算する。`resolve_` は名前やコードを表で引く。`apply_` は渡されたオブジェクトを変更する。`validate_` は誤りがあれば例外を出す。`render_` は文章を作る。計算する関数やファイルを読む関数に `get_` は使わない。 | — | `build_condition()`、`derive_egfr()`、`resolve_display()` | レビュー |
| 引数のない関数のキャッシュは `@cache`。引数のある関数は、引数がリポジトリの定める閉じた集合(国、言語、コード体系のキー、YAML の表の名前)から来るなら `@cache`、データ(患者、コード、値)から来るなら `@lru_cache(maxsize=N)` とし、N は 1 回の実行で使う異なる引数の数以上にする(N が小さいと毎回キャッシュを外す)。どちらも名前で import する(`from functools import cache, lru_cache`)。 | `@cache` / `@lru_cache(maxsize=N)` | `@functools.cache` は不可。引数のない関数に `@lru_cache(maxsize=1)` は不可 | `cache_spelling`(書き方と、引数のない関数を検査する。引数のある関数の選択はレビューで見る) |
| 日付は `<出来事>_date`、日時は `<出来事>_datetime`。期間の両端は `<期間>_start` / `<期間>_end`(期間の型の中では `start` / `end`)。`date_of_birth` と `date_of_death` は定着した形のままにする。 | `_date` / `_datetime` | `admission_datetime`。`admitted_on` / `admission_time` / `resulted_at` / `timestamp` は不可 | `time_field` |
| 数値は単位を接尾辞に持ち、省略しない複数形で書く: `_days`、`_hours`、`_minutes`、`_weeks`、`_months`、`_years`、`_mg`、`_ml`、`_kg`、`_cm`。率は `_per_<単位>`(`_ml_per_hour`)。長さではなく位置を表す日や時刻は単数形(`start_day`、`rounds_hour`)。 | — | `wait_minutes`。`wait_min` は不可。`rate_ml_per_hour`。`_per_h` は不可 | `unit_suffix` |
| 確率は `_probability`、0〜1 の全体に対する割合は `_share`、百分率は `_pct`、二つの量の比は `_ratio` で終える。率に掛ける倍率は `multiplier`、または `_multiplier` で終える。 | — | `admit_probability`。`admit_prob` は不可。`recorded_share`。`_fraction` は不可 | `unit_suffix` |
| 上限・下限は接頭辞 `min_` / `max_` で書き、接尾辞にしない(`_min` を「分」と読ませない)。 | `min_<対象>` / `max_<対象>` | `max_age`、`min_spo2`。`age_max` / `spo2_min` は不可 | `unit_suffix` |
| 定数は何であるかを名前にし、上の規則の単位で終える。閾値は `_THRESHOLD` で終える。モジュールの定数は `_<topic>_thresholds.py` か `_<topic>_defaults.py` に置く。 | — | `OLIGURIA_ML_PER_KG_PER_HOUR_THRESHOLD`、`STAT_LAB_BASE_MEAN_MINUTES`、`MAX_HR_CLAMP`。`STAT_LAB_BASE_MEAN_MIN` / `HR_CLAMP_MAX` は不可 | `unit_suffix`(接尾辞の部分)、レビュー |
| `Enum` のメンバーの文字列値と、`Literal` が列挙する値は、小文字の snake_case。外部標準のコードは標準の綴りのままにする(HL7 の `EM` と `other-hcf`、性別の `M` / `F`、国の `JP`)。そうしたコードの Enum は `tests/unit/naming.py` の `EXTERNAL_CODE_ENUMS` に載せる。検査や所見の判定は大文字で、どのレポートでも同じ綴りにする: `PASS`、`WARN`、`FAIL`、`INFO`、`N/A`。 | `lower_snake` | `"skilled_nursing_facility"`。`"Skilled-Nursing"` は不可 | `enum_value` |
| 受診シミュレータが書く記録の ID の接頭語は大文字(`ENC-`、`ORD-`、`PROC-`、`RX-`、`COND-`)。FHIR の `Resource.id` の接頭語と、モジュールが足す記録のうち ID がそのまま `Resource.id` になるもの(`hai-`、`dev-`、`doc-`、`abx-`)の接頭語は小文字。FHIR ビルダーの外の小文字の接頭語は、f-string のリテラルでなくモジュールの定数にし、書く側と読む側が同じものを使う。一つの記録の種類に接頭語は一つ。 | `<対象>_ID_PREFIX` | 記録では `ORD-…`、FHIR では `sr-…`。`f"{HAI_EVENT_ID_PREFIX}{…}"`、`f"hai-{…}"` は不可 | `id_prefix` |
| 発火カウンタのパスは、小文字 snake_case の区切りをドットでつなぎ、モジュールから出来事へ並べる: `<モジュール>.<対象>.<出来事>`。 | — | `order.maintenance_iv_fluid.oral_diet_not_in_force` | `counter_path`(逸脱 0) |
| エラーメッセージは小文字で始めるか、対象のファイル・キーの位置・値・コード上の名前(`EventSpec`、`RateModifier.when`)で始め、末尾にピリオドを付けない。データファイルの誤りは `<ファイル>: <キーの位置>: <何が誤りか>` と書く。 | — | `pneumonia.yaml: severity.modifiers[2].condition: unknown name 'ckd_stage'` | `error_message` |

## 3. YAML

| 規則 | 正準形 | 例 | ガード |
|---|---|---|---|
| YAML のファイル名は snake_case。一つのファイルの変種は `<名前>.<変種>.yaml`。`clinosim/codes/data/` でコード体系のキーを名前にしたファイルは、キーのハイフンを残す。 | `snake_case.yaml` | `dose_rounding.yaml`、`icd-10-cm.yaml`(コード体系のキー) | `yaml_file_name` |
| キーは小文字の snake_case。キー自体がデータであるもの(コード、定着した綴りの検査名 `pH`・`eGFR`、薬剤 ID)は、データの綴りのままにする。 | `snake_case` | `risk_factors`、`J44`、`pH` | レビュー |
| 数値のキーは §2 の単位・確率・上限下限の規則に従う。 | — | `duration_minutes`、`order_probability`、`min_age_days` | `yaml_unit_suffix` |
| `kind` の値 (`metadata.kind` のデータファイルの種類、出典の種類、更新確認の種類) は、キーと同じ小文字の snake_case。ハイフンはコード体系のキー (`icd-10-cm`) のもので、そちらは別の語彙の識別子。 | `snake_case` | `kind: code_system`、`kind: url_regex`。`code-system` は不可 | `yaml_kind_value` |
| 年齢帯は `min_age` / `max_age`(キーが別の単位で終わらない限り年: `min_age_days`)。 | `min_age` / `max_age` | `age_lo` / `age_hi` / `age_min` / `age_max` は不可 | `yaml_key_synonym` |
| ICD-10 のコード 1 つは `icd_code`。複数を持つ対応表 (疾患の `primary` とその細分) は `icd_codes`。コードの用途を言うキーは用途を前に付ける (`emits_icd`、`sequela_code`)。 | `icd_code` / `icd_codes` | `{disease: "sepsis", icd_code: "A41.9", prior: 0.5}`。`icd:` / `icd10_code:` は不可 | `yaml_key_synonym` |
| ファイルを編集する人への注記は `note`。文が一つでも複数でも文字列一つ。 | `note` | `note: "Hold pre-surgery"`。`notes:` は不可 | `yaml_key_synonym` |
| 薬剤は `drug_id` にカタログの ID で書く。文字で名指す項目 (規格つきの製品名、カタログに無い薬) のキーは `drug_name`。`drug` だけの語はコード体系の種類の名前 (`code_systems.drug`) であり、項目の薬剤には使わない。 | `drug_id`、`drug_name` | `{drug_id: amoxicillin, dose: "500mg"}`、`{drug_name: "Acetaminophen 500mg", route: "PO"}`。`drug:` は不可 | `yaml_key_synonym` |
| 頻度のラベルは、周期の語を `codes/data/frequency-tokens.yaml` の綴り (小文字: `daily`、`bid`、`q6h`、間隔の幅 `q4-6h`) で書き、頓用は大文字の `PRN` と書く。記録は書かれたラベルをそのまま持ち、コードがオーダーに直接書くラベル (用量文字列から読んだもの、既定値、腎機能による間隔) も同じ綴りにするので、記録の中で一つの周期の綴りは一つになる。表に無い語 (条件、`(max 2/day)` のような上限) は自由。 | `<周期> [PRN]` | `frequency: "q6h PRN"`、`frequency: bid`。`BID`、`Q6H PRN`、`prn` は不可 | 読み込み時の検査 (`validate_yaml_frequency_label`)、`test_frequency_labels_5360.py` |
| 処置は処置カタログ (`codes/data/clinosim-procedure-catalog.yaml`) の ID で名指す。ID は他の ID と同じ snake_case で、各言語の名前はカタログの `name` が持つ。疾患プロトコルの手術 (`procedure.type`) も、フォローアップや定期受診の処置 (`procedures[].type`) も同じ。記録に残るのはこの ID (`procedure_type`)。説明文や表示名は ID ではない。処置をキーにする表 (アプローチ、インプラント、検体、部位、カテゴリ、JP のレセプトコード) も同じ ID を使う。 | `type: <カタログの ID>` | `type: total_knee_arthroplasty`、`approach: {orif: "…"}`、`type: cpap_therapy`。`type: "ORIF or hemiarthroplasty"`、`name: {en: "CPAP therapy"}` は不可 | 読み込み時の検査 (`ProcedureBlock`、`VisitProcedure`、`_check_followup_procedure_types`)、`test_procedure_type_ids_5360.py`、`test_visit_procedure_type_ids_5360.py` |
| 支持療法オーダーの `type` は、小文字の語を `_` でつなぐ。`supportive_type_abbreviations` (`modules/order/reference_data/admission_order_sets.yaml`) に挙げた略語は大文字のまま書く (type は記録されるオーダー名の先頭になるため: `NPO: Nothing by mouth`)。一つの type の綴りは一つ。type を名指す一覧 (`care_supportive_types`、`always_skipped_supportive_types`、分類のヒント) も同じ綴りで書く。 | — | `type: "IV_fluid"`、`type: "fall_precautions"`。`iv_fluid`、`Fall_precautions` は不可 | 読み込み時の検査 (`validate_supportive_type`)、`test_supportive_type_spelling_5360.py` |
| キー `frequency` はコードが読む値で、語彙はブロックごとに決まる。薬剤のラベル (上の行)。ワクチンのスケジュールの種類 (`annual`、`every_n_years`、`once`、`pediatric_series`) とフォローアップ処置の周期 (`every_visit`、`baseline_only`、`annual`、`semi_annual`) は読み込み時に検査する。日々のモニタリング検査の周期は、`daily` (省略時も同じ) なら国ごとの検査頻度の係数で間引かれ、`every_3_days` は 3 日ごと、それ以外の文は毎日オーダーされる。新しいブロックで、別のブロックの語を別の意味に使わない。 | — | ワクチンの `frequency: annual`、フォローアップ処置の `frequency: semi_annual` | 読み込み時の検査 (`_check_schedule_kinds`、`_check_followup_procedure_cadences`)、`test_frequency_key_per_use_5360.py` |
| 抽選する数・受け付ける数の範囲は `min` / `max`。`low` / `high` は目盛りの両側の名前で、基準範囲・正常範囲の限界 (検査報告書の語)、水準 (`low` / `moderate` / `high`)、所見が限界のどちら側かに使う。 | `min` / `max`、`low` / `high` | `draw_minutes: {min: 10, max: 30}`、`ranges.K: {low: 3.5, high: 5.0}`、`limits.heart_rate: {low: bradycardia, high: tachycardia}` | review |
| 性別ごとの表のキーは行政上の性別コード `M` / `F` (人の `sex` が持つ値) にし、読む側は変換せずに引く。`sex:` の値も同じコードで、記録でも同じ (患者の `sex`、家族の `sex`)。`male` / `female` は語であり、ラベル語彙 (`narrative_labels.yaml`) と性自認の回答 (`sogi_demographics.yaml`) のキー、および FHIR の `gender` に使う。 | `M` / `F` | `sex_ratio: {M: 0.49}`、`bmi: {M: {…}, F: {…}}`、`sex: M`。`male:` / `female:` は不可 | `yaml_key_synonym` |
| 値を一つ持つキーは単数形、リストを持つキーは複数形。 | — | `source: "…"`、`sources: [ … ]`、`icd_code`、`icd_codes` | レビュー |
| 根拠は `source`(引用一つ)か `sources`(リスト)。`reference` / `references` / `citation` は使わない。出典が値を示していないものは、設定の仕様が定めるとおりモデリング上の選択と明記する。 | `source` / `sources` | — | `yaml_key_synonym` |
| 値と比べる限界は `threshold`(`cutoff` は不可)。切り替えは `enabled`(`active` は不可)。項目の平易な説明は `description`、保守者向けの注記は `note`。 | — | — | `yaml_key_synonym`(`cutoff`)、レビュー |
| 率や重みを変える条件のリストは `risk_factors`、項目は `{condition, multiplier, source}`、または水準ごとに倍率を持つ属性のための `{by, multipliers, otherwise, source}` (`multipliers` の代わりの `multipliers_from` は、数が書かれている国の表を指す)。どちらも `keeps_overall_rate: true` を足せる ([`decision-points-spec.ja.md`](decision-points-spec.ja.md) §3)。 | `risk_factors[].multiplier` | `rate_modifiers` は不可、`factor` は不可 | 判定点が一覧を読む箇所では読み込み時の検査 (`RiskFactor`)。他のリストの移行(Issue #5361)まではレビュー |
| 薬剤・疾患・検査・処置への参照は、内部 ID を `<対象>_id` に書く。一つの表のキーは一種類の ID にする。 | `drug_id` | ID を `drug` に書かない。ICD コードと疾患 ID を一つの表のキーに混ぜない | レビュー |
| 列挙値は小文字の snake_case(標準のコードは §2 の例外)。読み手向けの文は列挙値ではなく、`description` に書く。 | — | `category: social_history`。`social-history` は不可(§8 の系統は Issue #5360 で確定) | レビュー |
| 数量として出力される単位は、`clinosim.codes.ucum.ucum_code` が解決できる綴りで書く。UCUM コードそのものか、単位の表 `codes/data/ucum-aliases.yaml` のトークン (`mmHg` → `mm[Hg]`)。別の綴りはこの表で一度だけ宣言する。検査の較正目標 (`expected_lab_distributions`) は、その検査の基準範囲の行と同じ単位で書く (生成値と換算なしで比べられるようにする)。バイタルサインの較正目標 (`expected_vital_distributions`) は出力されないので、ベッドサイドの書き方 (`mmHg`、`bpm`、`/min`、`C`) で書く。一つの名前の単位は疾患ファイル全体で一つ。 | — | `unit: "mm[Hg]"`、D-dimer はどこでも `unit: "ug/mL"` | `test_calibration_target_units_5360.py`、レビュー |

## 4. 条件名

| 規則 | 正準形 | 例 | ガード |
|---|---|---|---|
| 評価される条件名は、略語も含めて小文字の snake_case。 | — | `ckd`、`prior_mi`、`nsaid_use`。`CKD` / `prior_MI` は不可 | `condition_name` |
| 一つの意味に名前は一つ。同じ判定の二つ目の名前は削除し、読み込み時に正準名を示して拒否する。 | — | `ckd`。`N18` / `CKD_baseline` / `pre_existing_CKD` を併存させない | Issue #5359 の値集合ガード |
| 数値の閾値は比較式 `<変数> <演算子> <数値>`(演算子は `<`、`<=`、`>`、`>=`)で書く。限界を含むかどうかが読め、小数と負の数も書ける。演算子・数字・空白は半角 (ASCII) で書く。`>=` は `>` と `=` の 2 つのキーである。全角や 1 文字の形 (`＞＝`、`≥`、`≧`、`７５`) と逆順の演算子 (`=>`) は、書くべき文字列を示して読み込みを止める。限界を名前に埋め込んだ名前は使わない。変数は語彙が宣言したものに限る: `age`、生理状態変数、`stay_risk_factors.yaml` の入院中の検査値 (`bun`、`inr`)、入院中の日数 (`icu_days`)、過去の入院の回数、まだ読まれていないと宣言した変数 (`ejection_fraction`。この比較式は受け付けられ、planned として報告される)。二つの限界を同時に持つ条件 (ある値未満、または別の値超) は、限界を表に持つ名前にする (`potassium_derangement`)。 | `age >= 75`、`bun > 80`、`icu_days > 7` | `age_over_75` / `bun_above_80` / `icu_stay_over_7_days` は不可 | `condition_name` (基準値 0) |
| 属性の水準は `<属性>_<水準>` (属性 id 末尾の `_status` は省く) で、属性とともに宣言する ([`person-attributes-spec.ja.md`](person-attributes-spec.ja.md))。入院前の出来事は `prior_<出来事>`、現在の慢性疾患は疾患名、薬効群の服用は `<薬効群>_use`。 | — | `alcohol_use_heavy`、`smoking_current`、`prior_stroke`、`heart_failure`、`anticoagulant_use` | 宣言の読み込み時検査 (`load_person_attributes`)、条件語彙の仕様のレジストリテスト |
| キー `condition` には評価される名前だけを書く。読み手向けの文(監視トリガー)は `description` に書く。 | — | — | 移行(Issue #5361)まではレビュー |

## 5. テストと文書

| 規則 | 正準形 | ガード |
|---|---|---|
| テストファイルは `test_<対象>.py`、Issue の挙動を固定するものは `test_<対象>_<issue>.py`。Issue 番号は最後に置く。 | `test_naming_5358.py` | `test_file_name` |
| 仕様書は `docs/design-guides/<topic>-spec.md`、日本語版は `<topic>-spec.ja.md`。 | — | 文書のテスト |

## 6. ラチェット

`tests/unit/naming.py` が規則ごとの逸脱を数え、`tests/unit/repo/test_naming_5358.py` は、合計が `tests/unit/naming_baseline.json` に保存した合計を超えると失敗する。減少は baseline を編集せずに通り、定義の移動は増加にならない(項目のキーはパスではなく内容)。`python -m tests.unit.naming` は合計を表示し、`python -m tests.unit.naming --write` は保存した合計を下げる(上げることは拒否する)。

規則を書いた時点の合計(コミット `c8a6684a6`): `predicate_prefix` 370、`loader_prefix` 177、`draw_verb` 51、`cache_spelling` 280、`time_field` 86、`unit_suffix` 272、`enum_value` 12、`id_prefix` 14、`counter_path` 0、`error_message` 68、`yaml_file_name` 26、`yaml_key_synonym` 211、`yaml_unit_suffix` 360、`condition_name` 205、`test_file_name` 2。

計数器が読むもの(限界を知るために): 戻り値の注釈 `bool`、関数内でループや内包表記の外にある `load_data_yaml` / `load_validated_yaml` / `safe_load` の呼び出し、`rng` / `generator` / `gen` または `_rng` で終わる名前の引数、`date` / `datetime` の注釈、`_min`・`_max`・`_mins`・`_h`・`_hr`・`_hrs`・`_prob`・`_percent`・`_percentage`・`_fraction`・`_frac`・`_proportion` で終わる名前、英字・ハイフン・値の順で始まる f-string、`count(...)` のリテラル、リテラルのメッセージを持つ `raise`、疾患プロトコルの `modifiers`・`risk_factors`・`archetype_modifiers` リストの `condition` の値。

## 7. 既存の名前の改名

- 生成結果を変えない改名(関数、非公開の名前、YAML のキーとその読み手、条件名)はリファクタリングであり、リファクタリング差分は空になる。
- 出力する記録のフィールド(CIF のフィールド、CSV の列)、出力するフィールドの値(列挙値、記録の ID、単位)、利用者が編集するファイルを変える改名は互換性の変更である。PR に新旧の名前をすべて列挙し、リリースノートにその一覧を載せる。
- 規則の移行は一つの系統につき一つの PR で行い、その PR で保存した合計を下げる。

## 8. 未対応

本書が定める規則のうち、ガードがレビューだけのものと、ガードまたは移行を加える Issue:

| 未対応 | Issue |
|---|---|
| 疾患プロトコルの `triggers` のリストとオーダー規則の `condition` キーは、どのコードも評価しない文を持つ (178 件)。判定点のレジストリの導入時に、判定点の評価される名前にするか `description` に移す | #5361 |
| 日々のモニタリング検査の `frequency` は `daily`、`every_3_days`、それ以外の文 (`q6h_first_24h_then_daily`、`POD1`) のいずれかで、オーダーを変えるのは前の二つだけ (§3)。残りの文に、オーダーエンジンが従う語彙を与えると生成データが変わる | #5394 |
| すべての判定点でのリストのキー `risk_factors` と数値 `multiplier` | #5361 |
| `sample_` / `select_` 以外の動詞(`build_`、`derive_`、`resolve_`、`generate_`、`compose_`)は数えていない | — |
