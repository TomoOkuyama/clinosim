# 個人の属性 — 仕様

状態: **規範**。個人の属性 (喫煙、飲酒、フレイル、居住形態など) を追加する変更、および属性の抽選・命名・参照のしかたを変える変更は、すべてこの文書に従う。従えない変更は、理由を添えて同じ PR でこの文書を更新する。

英語版: [`person-attributes-spec.md`](person-attributes-spec.md)。テンプレート付きの手順ガイド: [`docs/clinical/person-attributes.ja.md`](../clinical/person-attributes.ja.md)。

関連する仕様 (再掲せずリンクする):
- 属性が作用できる場所と `risk_factors` リスト: [`decision-points-spec.ja.md`](decision-points-spec.ja.md)。
- 条件に使える名前: [`condition-vocabulary-spec.ja.md`](condition-vocabulary-spec.ja.md)、その綴り: [`naming-spec.ja.md`](naming-spec.ja.md) §4。
- 参照 YAML の読み込みと検査、出典のない値の印の付け方: [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。
- 抽選の順序とシード: [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md)。

## 1. 原則

1. **属性ごとに宣言は 1 つ。** 個人の属性は 1 つの YAML ファイル `clinosim/modules/clinical_course/reference_data/person_attributes/<id>.yaml` で宣言する。内容は、何であるか、水準または単位、数値の置き場所、時間による変化、水準が持ち込む慢性疾患コード、疾患ファイルに与える条件名、作用する判定点、出力先、効果を示す数値。
2. **宣言はコードが読む。** コードの横に置く説明文ではない。条件名は宣言から登録され、水準を持つと宣言された属性だけを `by` 表が名指しでき、性別ごとの表は宣言に従って抽選され、水準の慢性疾患コードも宣言から取る。同じ事実を宣言とコードの両方に書くのは欠陥である。
3. **効果のない属性を作らない。** 属性は `acts_on` に判定点を 1 つ以上挙げ、各行はファイルで裏付けられる。すなわち、その判定点のリストに属性の条件が書かれているか、`by` 表が属性を名指ししているか、独自の表を読むコードがそのフィールドを読んでいる。これを満たさない宣言は検査を通らない。
4. **担当はそれぞれの持ち場に残る。** 国ごとの数値は国のファイル (`clinosim/locale/<country>/`) に置く。抽選は `population` (または宣言が名指しするモジュール)、年ごとの変化は `longitudinal`、出力は `output`、条件名の評価は `clinical_course` が持つ。宣言はこれらを名指しするだけで、移動はしない。
5. **効果は仮定せず測る。** 宣言は指標を挙げ、`clinosim check-attributes --cohort` が生成済みコホートから水準ごとに表示する。属性や `acts_on` の行を追加する PR はこの数値を示す。
6. **どの規則にも guard がある。** 以下の各規則は、それを守らせるテストまたは読み込み時検査を挙げる。

## 2. 宣言済みの属性

<!-- BEGIN PERSON ATTRIBUTES -->
| 属性 | 内容 | 型 | 条件名 | 作用する判定点 (経路) |
|---|---|---|---|---|
| `alcohol_use` | 飲酒の程度 | category | `alcohol_dependence` | `chronic_prevalence` (own_table), `chronic_onset` (by), `acute_incidence` (condition), `severity` (condition), `course_archetype` (condition), `complication` (condition) |
| `bmi` | 体格指数 (BMI) | number | `malnutrition`, `obesity` | `chronic_prevalence` (own_table), `acute_incidence` (condition), `severity` (condition), `course_archetype` (condition), `complication` (condition), `community_mortality` (own_table) |
| `marital_status` | 婚姻状況 | category | — | `discharge_destination` (own_table) |
| `occupation` | 職業、または子ども・退職者の生活段階 | category | — | `acute_incidence` (by), `ed_visit_condition` (own_table) |
| `smoking_status` | 喫煙しているか、やめたか、吸ったことがないか | category | `smoking_current` | `chronic_prevalence` (own_table), `chronic_onset` (by), `acute_incidence` (by), `severity` (condition) |
<!-- END PERSON ATTRIBUTES -->

「経路」: `condition` は判定点のリストに書かれた条件名、`by` は `risk_factors` リストの `by` 表、`own_table` は判定点独自の表をコードが読む形。属性自身が宣言していない条件名 (`alcohol_dependence`) は、水準が持ち込む慢性疾患コードをその名前のコード群が含むために成り立つ。

## 3. 規則

| 項目 | 規則 | 正準の関数・ファイル | Guard |
|---|---|---|---|
| ファイル | 属性ごとに 1 ファイル、名前は `<id>.yaml`。`id` は小文字 snake_case でファイル名と同じ。先頭にデータ YAML 共通のヘッダコメントと `metadata` ブロックを置く。 | `person_attributes.load_person_attributes()` | 読み込み時検査、`test_a_level_condition_is_named_by_the_rule` |
| キー | `id`、`description`、`field` (値を持つ `PersonRecord` と `PatientProfile` のフィールド)、`value_type` (`category` または `number`)、`levels` (category: 水準 → 平易な説明) または `unit` (number)、`distribution`、`change_over_time`、`derived_conditions`、`conditions`、`acts_on`、`exported_as`、`effect_indicators`。未知のキーは読み込みを止める。 | `person_attributes.PersonAttribute` | 読み込み時検査 (`extra="forbid"`)、`test_every_attribute_is_a_field_of_the_person_and_of_the_patient` |
| 数値 | 抽選に使う数値は国のファイル `distribution.file` の `distribution.key` に、出典とともに置く。`form: by_sex` は `{M: {水準: 重み}, F: {...}}` の表で、抽選コードは不要。`form: own_code` は抽選する関数を `sampled_by` (`<module>:<function>`) に書き、命名仕様の抽選動詞の規則に従う。`min_age` と `level_below_min_age`: それより若い人はその水準になり、抽選しない。`fallback` は国のファイルに表がないときに抽選する。 | `population.attributes.sample_category()`、`category_probabilities()` | `check_person_attributes` (関数が存在する、国の表は宣言済みの水準だけを抽選する)、`test_a_by_sex_attribute_is_drawn_as_its_declaration_says` |
| 時間による変化 | `change_over_time.kind` は `fixed`、`yearly` (longitudinal モジュールのパターン、そのファイルを `written_at` に書く)、`on_event` のいずれか。説明には、記録を読む人に何が見えるかを書く。 | — | 読み込み時検査 |
| 水準の慢性疾患コード | 問題リストに慢性疾患コードを載せる水準は、`derived_conditions` (`{level, icd_code}`) に書く。population モジュールはそこからコードを読む。 | `person_attributes.derived_icd_code()` | `test_a_level_brings_its_chronic_code_and_the_names_that_test_it` |
| 条件名 | 水準の条件は `{name, level}` で、名前は `<id>_<level>` (id 末尾の `_status` は省く: `smoking_current`)。数値の条件は `{name, threshold, holds_when}` で、`threshold` は `clinical_course/reference_data/condition_thresholds.yaml` のキー、`holds_when` は `at_or_above` か `below` (値 0 は不明であり、未満とは扱わない)。1 つの名前を宣言できる属性は 1 つ。名前は個人の記録の上で評価され、個人の語彙に入るので、重症度の修飾、経過型の修飾、合併症のリスク因子、すべての `risk_factors` リストに書ける。レジストリ上の種別は属性の id。 | `person_attributes.attribute_condition_evaluators()` (`modifier_conditions.build_severity_modifier_registry()` が読む) | 読み込み時検査、`test_the_condition_names_are_registered_from_the_declarations` |
| `by` 表 | 水準を持つ属性は `risk_factors` リストの `by` で名指しできる。ほかに登録するものはない。 | `person_attributes.attribute_level_readers()` → `risk_factors.PERSON_CATEGORIES` | `test_a_by_table_may_name_every_attribute_with_levels` |
| 作用 | `acts_on` は空にできない。1 行は `{decision_point, through, description}`、`own_table` のときは `read_in` (コードのファイル) を添える。判定点は `DECISION_POINTS` の名前。 | `simulator.attribute_check.check_person_attributes()` | 読み込み時検査、`test_an_attribute_without_a_decision_point_does_not_load`、`test_an_acts_on_line_no_file_backs_is_a_fault`、`test_the_shipped_declarations_hold` |
| 出力 | `exported_as` に `<ファイル>: <書き出す内容>` を並べる。ファイルが存在し、フィールド名を含む。 | `check_person_attributes()` | `test_the_shipped_declarations_hold` |
| 効果 | `effect_indicators` に `{measure, icd_code, description, expected}` を並べる。指標は閉じた一覧: `chronic_condition_share` (その接頭コードの慢性疾患を持つ患者の割合)、`encounters_per_1000_patients` (診断がそのコードで始まる受診・入院の件数)、`severe_share` (重症度の付いた受診・入院のうち重症の割合)、`facility_discharge_share` (生存退院した入院のうち自宅以外に退院した割合)。コホートに含まれるのは病院に来た人なので、割合は住民ではなく患者の中での値である。 | `simulator.attribute_check.cohort_indicators()`、`clinosim check-attributes --cohort <dir> [--attribute <id>] [--min-age N] [--max-age N]` | `test_the_cohort_indicators_count_per_level`、`test_the_command_checks_and_prints` |
| planned の名前 | 受け付けるが決して成り立たない条件名 (`planned`) は負債である。疾患ファイルが、裏付けとなる属性や所見のないものを名指ししている。個人の語彙の planned (28) と入院中の語彙の planned (104) の数は減る方向にしか変えられない。 | `modifier_conditions.RESERVED_INTRINSIC_CONDITIONS` | `test_the_number_of_planned_condition_names_only_falls` |
| この文書 | §2 の表は宣言から生成する。 | — | `test_the_specification_lists_every_declared_attribute` |

## 4. 手順

テンプレートはガイド [`docs/clinical/person-attributes.ja.md`](../clinical/person-attributes.ja.md) にある。要点:

- **宣言済みの属性を疾患に作用させる。** 判定点のリストに、属性の条件名または `by` 表を出典とともに書く ([`decision-points-spec.ja.md`](decision-points-spec.ja.md) §4)。その判定点で初めて作用するなら `acts_on` に行を足す。`clinosim check-attributes` を実行する。
- **宣言済みの属性に条件名を足す。** `conditions` に足す。コードは不要。
- **属性を追加する。** (1) 属性の Issue に影響表を書いてレビューを受ける。判定点ごとに、どのファイルにどの行を書くか、出典、指標、そして意図して作用させない場所。(2) `PersonRecord` と `PatientProfile` にフィールドを足す (出力レコードの変更なので、設定仕様が定めるスキーマ版と承認が要る)。(3) 宣言と国ごとの表を書く。性別ごとの表なら抽選コードは不要。それ以外の形は `sample_<what>` 関数と、`population.engine._generate_member` の抽選順序の中の位置が要る (新しい抽選は後続の人の乱数列をずらすので、PR に明記する)。(4) 判定点に行を書く。(5) 出力する。(6) `clinosim check-attributes --cohort` を実行し、数値を PR に載せる。

## 5. 禁止パターン

- 抽選され出力されるが、どの判定点にも挙がっていない属性。
- 宣言ではなくコードで登録した属性の条件名。
- 水準、水準の慢性疾患コード、最低年齢を、宣言に加えてコードにも書くこと。
- 国ごとの数値を国のファイルではなく宣言に書くこと。
- 裏付けとなる YAML の行より先に `acts_on` の行を書くこと。

## 6. 未対応

| 未対応 | 追跡 |
|---|---|
| `bmi`、`occupation`、`marital_status` は独自のコードで抽選する (`form: own_code`)。年齢帯ごとの分布や、他の属性・慢性疾患に条件付けた分布は、まだ宣言できる形になっていない。 | #5357 |
| 条件 `obesity` と `malnutrition` は成人の限界値を小児にも当てはめる。年齢相応の BMI の小児の大半が 18.5 未満になる。 | #5402 |
| 条件が読む `bmi` は生成時に抽選した値である。年ごとの値は各年のスナップショットにあり、年次発症だけが読む。 | #5404 |
| 日本の `demographics.yaml` には `physiology.bmi` の表がない。日本の成人の平均とばらつきは `population/_population_thresholds.py` の既定値である。 | #5403 |
| `alcohol_use` は自前の条件名を持たず、`heavy` 水準のアルコール依存コードを通じて作用する。`health_literacy`、家族歴、日本の要介護度は宣言していない (判定点から読まれていない)。 | #5357 (段階 1) |
| 慢性疾患の病期の進行は `smoking_status` を読む (`population/aging.py` の `requires_smoking_in`) が、判定点として登録されていない。 | #5357 |
| `own_table` の行は、コードのファイルにフィールド名があるかで検査しており、どの表を読むかまでは見ていない。 | #5357 |
