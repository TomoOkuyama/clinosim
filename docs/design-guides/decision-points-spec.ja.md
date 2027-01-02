# 判定点 — 仕様

状態: **規範**。人の属性が、その人に起きること (発症、重症度、経過、退院先) を変える箇所を足す変更、またはその箇所が危険因子を読む方法を変える変更は、すべてこの文書に従う。従えない変更は、同じ PR でこの文書を理由とともに改訂する。

英語版: [`decision-points-spec.md`](decision-points-spec.md)。

関連する仕様 (内容は繰り返さず、リンクする):
- 条件に使える名前と、名前の足し方: [`condition-vocabulary-spec.ja.md`](condition-vocabulary-spec.ja.md)。
- キーと名前の綴り (`risk_factors`、`multiplier`、snake_case、比較式): [`naming-spec.ja.md`](naming-spec.ja.md) §3、§4。
- 参照 YAML の読み込みと検査: [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md) §2。
- fired counter (乱数を引かない): [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md)。

## 1. 原則

1. **一覧は一つ。** 判定点とは、シミュレーションが人に起きることを決める箇所のうち、その人の属性が確率を変えうるもの。すべての判定点は一つの一覧 (`clinosim/modules/clinical_course/decision_points.py` の `DECISION_POINTS`) の項目で、名前、決めること、決めるコード、条件を評価する対象、編集するファイルとキー、読むもの、補正の有無を持つ。
2. **知見は YAML に書く。** `risk_factors` または条件の一覧を読む判定点では、新しい危険因子は YAML の 1 行で、コードは要らない。自前の表を読む判定点では、新しい種類の因子にコードが要る。それらは移行するまで §6 に載せる。
3. **語彙は一つ。** 条件は条件語彙の名前である。判定点は自前の名前を定義しない。
4. **誤った行は実行を止める。** 未知の条件、まだ評価されない条件、未知の属性、未知の水準は、何も引く前に、ファイルとキーの位置を示して実行を止める。
5. **全体の率への影響を明示する。** 各判定点は、因子が人のあいだでリスクを移すだけか (因子の積の期待値で割る)、全体の率も上げるかを述べる。
6. **どの規則にも検査がある。** 各規則は、それを守らせるテストを挙げる。無い規則は §6 に載せる。

## 2. 判定点

人が出会う順。「読むもの」の `risk_factors` は §3 の一覧、`conditions` は疾患プロトコルが既に使っているキーの下の条件語彙の一覧、`own_tables` はその判定点だけの表や重み。

<!-- BEGIN DECISION POINTS -->
| 名前 | 決めること | 決めるコード | 評価する対象 | 書く場所 | 読むもの | 補正 |
|---|---|---|---|---|---|---|
| `chronic_prevalence` | 人口を作るとき、その人がどの慢性疾患を持つか | `clinosim.modules.population.engine:_sample_chronic_conditions` | 年齢、性別、BMI 区分、喫煙状態、既に引いた疾患 | `clinosim/locale/<country>/demographics.yaml: chronic_prevalence, comorbidity_correlations, lifestyle_risk_multipliers` | `own_tables` | 年齢と性別ごとの倍率の積の期待値で割る |
| `chronic_onset` | ある年に、慢性疾患、その合併症、または治療の段階が始まるか | `clinosim.modules.longitudinal.patterns.event:step` | 抽選の年のその人: 記録、年齢、潜在値 (HbA1c、血圧など) | `clinosim/locale/shared/longitudinal/<kind>/<event>.yaml: risk_factors` | `risk_factors` | 無し: 因子は全体の率を上げる |
| `acute_incidence` | ある月に、急性疾患または外傷が始まるか | `clinosim.modules.population.engine:_disease_event` | 人の記録一つ | `clinosim/locale/<country>/demographics.yaml: disease_incidence.<disease>.risk_factors` | `risk_factors` | keeps_overall_rate の行は、同じ年齢帯・性別の人での平均で割る。他の行は全体の率を上げる |
| `care_seeking` | 発症した人が病院に来るか | `clinosim.modules.population.engine:_disease_event` | 発症時に引いた重症度、その人の受診閾値、年齢 | `clinosim/locale/<country>/demographics.yaml: care_seeking, disease_incidence.<disease>.hospitalization_threshold_modifier` | `own_tables` | 無し: 因子は全体の率を上げる |
| `severity` | 発症の重症度 | `clinosim.modules.disease.severity:sample_severity` | 人の記録一つ | `clinosim/modules/disease/reference_data/<disease>.yaml: severity.modifiers[].condition` | `conditions` | その人の履歴から読む条件は、測定した割合を中心に補正する |
| `course_archetype` | 入院の経過の型 (順調な回復、反応が遅い、悪化など) | `clinosim.modules.clinical_course.engine:sample_archetype` | 生理プロファイル、患者、入院日 | `clinosim/modules/disease/reference_data/<disease>.yaml: archetype_modifiers[].condition` | `conditions` | 入院時の記録で決まる条件は、期待される割合を中心に補正する |
| `complication` | 入院のある日に、合併症が始まるか | `clinosim.modules.clinical_course.engine:_evaluate_risk_condition` | その日の状態、患者、入院日数、重症度、それまでの入院の経過 | `clinosim/modules/disease/reference_data/<disease>.yaml: complications[].risk_factors[].condition` | `conditions` | その人の履歴から読む条件は、測定した割合を中心に補正する |
| `in_hospital_mortality` | 入院のある日に、患者が死亡するか | `clinosim.simulator.discharge_gate:_evaluate_mortality` | 年齢、入院中の最悪の意識と酸素化、疾患の死亡率 | `clinosim/simulator/reference_data/discharge_gate.yaml: mortality` | `own_tables` | 状態の倍率を、疾患の重症度の構成での平均で割る |
| `discharge_destination` | 患者が自宅でなく施設へ退院するか | `clinosim.simulator.discharge_gate:facility_discharge_probability` | 年齢、退院時の Barthel 指数、婚姻状態 | `clinosim/locale/<country>/care_practice.yaml: discharge_facility` | `own_tables` | 年齢帯の重みの積の期待値で割る |
| `readmission` | 退院した患者が 30 日以内に再入院するか | `clinosim.simulator.discharge_gate:_evaluate_readmission` | 年齢、退院時の炎症、見逃された診断の有無 | `clinosim/simulator/reference_data/discharge_gate.yaml: readmission` | `own_tables` | 無し: 因子は全体の率を上げる |
| `community_mortality` | ある年に、人が病院の外で死亡するか | `clinosim.modules.population.mortality:annual_death_probability` | 年齢、性別、問題リスト (疾患ごとの死亡比) | `clinosim/locale/shared/condition_mortality_smr.yaml` | `own_tables` | 同じ年齢帯・性別の人の死亡比の平均で割る |
| `ed_visit_condition` | 入院に至らない救急受診が、どの病態によるものか | `clinosim.simulator.phases._ed_slot:_ed_condition_weight` | 年齢、月、問題リスト、職業 | `clinosim/locale/<country>/demographics.yaml: occupation_risk_multipliers; clinosim/modules/encounter/reference_data/<condition>.yaml` | `own_tables` | 一回の受診の重みは互いの比。慢性疾患を要する病態は、それを持つ住民の割合で割る |
| `adl_ceiling` | 入院中に Barthel 指数の各項目が達しうる最高点 | `clinosim.simulator.adl_ceiling:barthel_item_caps` | 患者の慢性疾患の病期 | `clinosim/simulator/reference_data/adl_functional_ceilings.yaml` | `own_tables` | 抽選ではない |
<!-- END DECISION POINTS -->

## 3. `risk_factors` の一覧

| 規則 | 正準コード | 検査 |
|---|---|---|
| 項目の形は二つ。`{condition: <名前>, multiplier: <数>}` は、条件が成り立つ人に倍率を掛ける。`{by: <属性>, multipliers: {<水準>: <数>}, otherwise: <数>}` は、一人に水準がちょうど一つある属性の、水準ごとの倍率。表に無い水準は `otherwise` (無ければ 1.0) を取る。`by` の項目は、`multipliers` の代わりに `multipliers_from: <キー>` を書ける。これは、その国の `demographics.yaml` にある表 `{<水準>: {<コード>: <数>}}` を指す、点で区切ったキーである (`lifestyle_risk_multipliers.alcohol`): 判定点は、実行中の国の表から、自分のコードについての水準ごとの数を取る。国は数を 1 か所に書けばよく、それを読むすべての箇所が一致する。そのコードを載せていない水準は `otherwise` を取る。そのコードの数を一つも載せていない国では、その行は効かない。`multipliers_from` を読むのは、下の自分の行でそう述べている判定点だけで、ほかの判定点では読み込みを止める。両方の形を持つ項目、どちらも持たない項目、二つの表を両方持つ項目、他方の形のキーを持つ項目は読み込みを止める。 | `clinosim/modules/clinical_course/risk_factors.py` (`RiskFactor`、`country_multipliers`、`compile_risk_factors(multipliers_of=...)`) | `tests/unit/modules/clinical_course/test_risk_factors_5361.py`、`tests/unit/modules/longitudinal/test_event_country_multipliers_5409.py` |
| `condition` は、人の記録一つで評価される人の語彙の名前 (`copd`、`obesity`、`age >= 75`、`prior_stroke`)。未知の名前、廃止した綴り、`planned` の名前 (決して成り立たない) は読み込みを止める。はい/いいえで決まる事実は `condition`、一つの属性の水準ごとに倍率がある場合は一つの `by` 項目にする。人の記録より多くの事実を持つ判定点は、自前の形を足せる (下のその判定点の行に述べる)。 | `risk_factors.py` (`resolve_person_risk_condition`、`compile_risk_factors(resolve=...)`)、`modifier_conditions.py` (`SEVERITY_MODIFIER_PREDICATES`) | `test_risk_factors_5361.py` |
| `by` に書ける属性は、水準を持つ宣言済みの人の属性 (`occupation`、`smoking_status`、`alcohol_use`、`marital_status`。`PERSON_CATEGORIES`、[`person-attributes-spec.ja.md`](person-attributes-spec.ja.md))。その国が宣言する水準 (`occupation_distribution` の就労年齢の職業と年齢で決まる職業、`lifestyle_distribution` の喫煙状態) に無い水準は読み込みを止める。 | `risk_factors.py` (`PERSON_CATEGORIES`、`compile_risk_factors(levels=...)`)、`clinosim/modules/population/engine.py` (`_risk_factor_levels`) | `tests/unit/modules/population/test_incidence_risk_factors_5361.py` |
| 当てはまる項目の倍率を、書かれた順に掛ける。条件は、それを挙げる一覧がいくつあっても、人と時点ごとに一度だけ評価する。 | `risk_factors.py` (`RiskFactors.apply`) | `test_risk_factors_5361.py` |
| 項目は `source` (その数を読んだ出版物) を持てる。空の source は「述べられていない」を意味し、推測で埋めない。 | `RiskFactor.source` | レビュー |
| 項目は `keeps_overall_rate: true` を持てる。その行は、当てはまる人へイベントを寄せるだけで、較正された率を動かさない: 判定点は、各人の率を、その率が較正された人たちでのそうした行の積の平均で割る。月次の発症では、同じ `age_rates` の年齢帯・性別で、その月にそのイベントが起こりうる人たちがそれに当たる。平均では各人を「その行を除いた本人の率 (月次の率 × リストの他の行)」で重み付けするので、どの年齢帯・性別でも率の合計はその行が無いときと同じになる。行が当てはまる人が他の行も多く持つ場合 (喫煙者は冠動脈疾患が多く、冠動脈疾患は心筋梗塞の率を掛ける) でも同じである (単純平均ではこの場合、合計が 1.7% 高くなっていた。日本 40 万人での計測)。平均は毎月、生成された人口から取り、そのために乱数は引かない。人数のごく少ない年齢帯では平均がその少数の人に従うので、この行の効果が見えるのは現実的な規模のコホートである。すべての積が 0 の年齢帯はそのままにする。年次の発症は一人ずつ進めるので、そうした平均が手元に無い。そこでは `by` の行だけが全体の率を保てて、率は、その国の属性の表から期待される倍率 (その人の性別・年齢。`level_probabilities`: 人口を引くときの割合) で割る。これは、その性別・年齢の人を引いた時点では正確で、まだその疾患を持たない人については近似である (リスクの高い水準の人から先に発症するので、水準の構成が少しずつずれる)。年次の発症で `condition` の行が `keeps_overall_rate` を書くと、読み込みを止める (その条件が成り立つ人の割合が分からないため)。 | `risk_factors.py` (`RiskFactor.keeps_overall_rate`、`RiskFactors.rescaled_product`、`RiskFactors.unrescaled_product`、`RiskFactors.expected_rescaled_product`)、`clinosim/modules/population/engine.py` (`_rescaling_means`、`_calibrated_monthly_rate`)、`clinosim/modules/longitudinal/patterns/event.py` (`EventSpec.expected_multiplier`)、`clinosim/modules/clinical_course/person_attributes.py` (`level_probabilities`) | `test_risk_factors_5361.py`、`tests/unit/modules/population/test_incidence_rescaling_5361.py`、`tests/unit/modules/longitudinal/test_event_keeps_overall_rate_5406.py` |
| 一覧は `compile_risk_factors(<判定点>, ...)` で組み立て、挙げる判定点は §2 のうち「読むもの」が `risk_factors` のもの。§2 で `risk_factors` を読む判定点は、その決めるコードのモジュールにこの呼び出しを持つ。 | `risk_factors.py` (`compile_risk_factors`)、`decision_points.py` | `tests/unit/modules/clinical_course/test_decision_points_5361.py` |
| §2 の表と `DECISION_POINTS` は一致し、挙げたコードはすべて存在する。 | `decision_points.py` | `test_decision_points_5361.py` |
| 評価のたびに fired counter を数える (何も引かず、出力にも出ない)。`<判定点>.risk_factor.<kind>` を人・時点・条件ごとに一度 (成り立てば `.holds` も)、その人の水準が表にあれば `<判定点>.risk_factor.by_<属性>.listed`。 | `RiskFactors.apply` の中の `clinosim/fired_counters.py::count` | `scripts/refactor-diff.sh` (counter の表) |
| **月次の発症** (`acute_incidence`)。一覧は `clinosim/locale/<country>/demographics.yaml` の `disease_incidence.<disease>.risk_factors`。月間の率 (年齢帯、性比、月) に一覧を掛け、同じ疾患で過去に入院した人にはさらに 1.5 を掛ける。行は、`keeps_overall_rate: true` と書かない限り (上の行)、その疾患の全体の率を上げる。そう書かない、該当者の多い因子の行は、`age_rates` の引き下げと合わせて足すか、較正を測り直す。`risk_factors: []` は「検討したが無い」を意味する。disease モジュールの疾患でこのキーが無いものは、allow-list が理由を述べない限り完全性の検査に落ちる。誤った行は、人口を作る時点で実行を止める。 | `clinosim/modules/population/engine.py` (`incidence_risk_factors`、`_disease_event`) | `test_incidence_risk_factors_5361.py`、`tests/unit/modules/disease/test_disease_entry_completeness.py` |
| **年次の発症** (`chronic_onset`)。一覧は `clinosim/locale/shared/longitudinal/` の下のイベントファイルの `risk_factors` (`event/`: 診断が始まる、`med/`: 治療の段階が始まる)。抽選の年のその人について評価する: `age` はその年の年齢、問題リストはその時点のもの (同じ年の先のイベントがコードを足しうるので、イベントのあいだで結果を持ち越さない)、他の属性は人の記録から読む。人の語彙の名前に加えて、同じ年の潜在値との比較を条件に書ける: `"<潜在値> <演算子> <数>"`、演算子は `<=`、`>=`、`<`、`>` (`"hba1c > 9.0"`)。その人が持たない潜在値との比較は成り立たない。どの属性も作らない潜在値との比較は読み込みを止める。年間の率 (国が年齢別の率を持てばそれ) に、成り立つ行をすべて掛け、0〜1 に収める。倍率 0.0 は、その人たちでイベントを止める。`by` の項目には、水準をその国の性別の表から引く人の属性 (`smoking_status`、`alcohol_use`) を書ける。`keeps_overall_rate: true` を付けると、率を、その人の国・性別・年齢で期待される倍率で割る (上の行)。他の行は全体の率を上げる。こうした `by` の項目は、数を国から取れる (`multipliers_from: lifestyle_risk_multipliers.<属性>`、最初の行): イベントファイルは各国共通で、指す表は、人口を作るときに慢性疾患の有病率が読む表なので、開始時の人口と年次の発症が、国ごとに一つの数を使う。引くコードはそのイベントの `emits_icd` で、それを持たないイベントは `multipliers_from` を書けない。エンジンはイベントを国ごとに 1 回だけ組み立てる (`EventSpec.of_country`)。国の表に、属性が宣言していない水準があれば、そこで実行を止める。どの国も数を載せていない行は `clinosim check-attributes` が落とす。 | `clinosim/modules/longitudinal/patterns/event.py` (`EventSpec`、`EventSpec.of_country`、`OnsetFacts`、`resolve_onset_condition`)、`clinosim/modules/longitudinal/engine.py` (`_country_event_body`)、`clinosim/modules/longitudinal/loader.py` (`_check_latents_read`)、`clinosim/simulator/attribute_check.py` (`_country_table_faults`) | `tests/unit/modules/longitudinal/test_event_risk_factor_validation.py`、`tests/unit/longitudinal/test_risk_factor_named_condition.py`、`test_event_country_multipliers_5409.py` |
| 国の表のキーは一種類の ID にする。`lifestyle_risk_multipliers` は慢性疾患コード (慢性疾患を引くときに読む)、`occupation_risk_multipliers` は救急受診の病態 (救急受診の抽選が読む)。どちらかに疾患 ID があるとテストが落ちる。 | `clinosim/locale/<country>/demographics.yaml` | `test_incidence_risk_factors_5361.py` |

## 4. 手順

**疾患の発症に危険因子を足す** (コードは不要)。

1. `clinosim/locale/<country>/demographics.yaml` を開き、`disease_incidence` の下の疾患を探す。
2. その `risk_factors` に 1 行足す: `- {condition: ckd, multiplier: 1.8, source: "<出版物>"}`。水準のある属性なら `- {by: smoking_status, multipliers: {current: 2.0, former: 1.3}}`。`condition` に使える名前は、[`condition-vocabulary-spec.ja.md`](condition-vocabulary-spec.ja.md) §2 (重症度の修飾因子) のうち `planned` でないもの。
3. その行が全体の率に何をするかを決める (§3)。出版された数が人のあいだの相対リスクで、`age_rates` が既に全人口に較正されているなら、`keeps_overall_rate: true` を足す: 各年齢帯・性別の率はそのまま残る。足さなければその行は全体の率を上げるので、その疾患の `age_rates` をそれに合わせて下げるか、1,000 人あたりの入院数を測り直し、両方を PR に書く。
4. `pytest tests/unit/modules/population tests/unit/modules/clinical_course -q` を実行する。誤った名前は、ファイルとキーの位置を示して落ちる。

**慢性疾患の年次の発症に危険因子を足す** (コードは不要)。`clinosim/locale/shared/longitudinal/event/` の下のイベントファイルを開き、`risk_factors` に 1 行足す: `- {condition: ckd, multiplier: 1.5}` または `- {condition: "hba1c > 9.0", multiplier: 4.0}`。この行はその発症の全体の率を上げる (§3)。前後の年間の発症数を PR に書く。属性の水準のあいだの相対リスク (大量飲酒者とそれ以外) には、全体の率を保ち、数を国から取る `by` の行を書く: `- {by: alcohol_use, multipliers_from: lifestyle_risk_multipliers.alcohol, keeps_overall_rate: true}`。そのうえで、数を各国の `demographics.yaml` の `lifestyle_risk_multipliers.<属性>.<水準>.<イベントのコード>` に 1 回だけ書き、出典を表の上のコメントに書く。開始時の人口も同じ数を読むので両者は一致し、数値が異なる国は自国の数を書く。`clinosim check-attributes` と `pytest tests/unit/modules/longitudinal tests/unit/longitudinal -q` を実行する。

**判定点を `risk_factors` に移す。** `DECISION_POINTS` と §2 の「読むもの」を変え、決めるコードのモジュールで `compile_risk_factors` により一覧を組み立て、出力を変えずに表を一覧へ移し (`scripts/refactor-diff.sh` とコホートの比較)、§6 からその行を消す。

**判定点を足す。** コードを足す PR で、`DECISION_POINTS` と §2 (英語と日本語) に足す。人の属性が変えうる判定で一覧に無いものは、レビューの指摘事項である。

## 5. 禁止パターン

- `risk_factors` の一覧の隣に、コード・職業・生活習慣をキーにした倍率の表を新しく作ること。
- 人の属性の倍率を、コードの定数として書くこと。
- 二種類の ID (慢性疾患コードと疾患 ID) をキーにした表。
- 条件語彙の外で、名前への `if` によって条件を評価すること。
- 読んでいない `source`。

## 6. 未解決

| 未解決 | 場所 |
|---|---|
| 八つの判定点が自前の表を読む (§2 の「読むもの」が `own_tables`)。そこでは新しい種類の因子にコードが要る。 | #5357 |
| 年次の発症で全体の率を保てるのは、性別の表を持つ属性の `by` の行だけである。`condition` の行 (慢性疾患、潜在値との比較) は必ず全体の率を上げる。 | #5357 |
| 各国の行で `source` を述べるのは飲酒の行だけである (#5406)。他の一覧は、表全体に対して組織名を挙げるコメントを持つ表から移した。 | `clinosim/locale/<country>/demographics.yaml` |
| 同じ疾患での過去の入院に掛ける 1.5 は、一覧の行ではなくコードの定数。 | `PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER` |
| 予防医療、フォローアップ受診、処方の受け取りの判定は未精査で、§2 に無い。 | #5357 |
| `by` の属性の水準は、それを引く国の表から来る。属性そのものの宣言は無い。 | #5362 |
