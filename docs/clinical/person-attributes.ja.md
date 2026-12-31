# 個人の属性: 追加する、作用させる

English: [`person-attributes.md`](person-attributes.md)。目次: [`README.ja.md`](README.ja.md)。このページの背後にある規則: [`docs/design-guides/person-attributes-spec.ja.md`](../design-guides/person-attributes-spec.ja.md)。

個人の属性とは、病気になる前からシミュレータがその住民について知っている事柄です。喫煙状況、飲酒、BMI、職業、婚姻状況がこれに当たります。属性は、シミュレーションの判定がそれを読む場所でだけ意味を持ちます。このページでは、コードが不要な作業から開発者が必要な作業まで、貢献者が行う 3 つの作業を示します。

属性ごとにファイルが 1 つあります: `clinosim/modules/clinical_course/reference_data/person_attributes/<id>.yaml`。`smoking_status.yaml` を開いて、このページと並べて読んでください。これが実例です。

## 始める前に: コマンド 1 つ

```bash
clinosim check-attributes
```

宣言済みの属性ごとに、作用する判定点と使える条件名を一覧表示し、成り立たない点があればファイルとキーを添えて `FAIL` と表示します。以下の編集のたびに実行してください。

## 1. 属性を疾患に作用させる (コード不要)

ある属性が、疾患の起こりやすさ、重症度、合併症を変えることを出典から知っている場合、その判定が行われる場所に 1 行書きます。

1. 書く名前を調べます。`clinosim check-attributes` が属性ごとの条件名を表示します (`smoking_current`、`obesity`、`malnutrition`、`alcohol_dependence`)。水準を持つ属性は、`by` 表で属性全体を使うこともできます (水準ごとに倍率 1 つ)。
2. 判定点のリストに行を書きます。判定点とそのファイルは [`decision-points-spec.ja.md`](../design-guides/decision-points-spec.ja.md) §2 にあります。

   疾患の起こりやすさは `clinosim/locale/<country>/demographics.yaml` に書きます:

   ```yaml
   disease_incidence:
     bacterial_pneumonia:
       risk_factors:
         - {condition: obesity, multiplier: 1.3, source: "<読んだ出典と数値>"}
         - by: smoking_status
           multipliers: {current: 2.0, former: 1.3}
           source: "<読んだ出典と数値>"
   ```

   重症度は疾患ファイル `clinosim/modules/disease/reference_data/<disease>.yaml` に書きます:

   ```yaml
   severity:
     modifiers:
       - {condition: smoking_current, severe_multiplier: 1.5}
   ```

3. その判定点で初めて作用する属性なら、宣言の `acts_on` に行を足します:

   ```yaml
   acts_on:
     - decision_point: severity
       through: condition      # または: by
       description: "smoking_current in severity.modifiers of a disease file."
   ```

4. `clinosim check-attributes` を実行し、続けて効果を確認します (4 節)。

行は、特に指定しなければ全体の件数も増やします。全体の件数を保ったまま、その行が当てはまる人に症例を寄せたいときは、`disease_incidence` の行に `keeps_overall_rate: true` を足します ([`decision-points-spec.ja.md`](../design-guides/decision-points-spec.ja.md) §3)。

## 2. 属性に新しい条件名を与える (コード不要)

必要な名前がまだない場合です。たとえば多量飲酒を独立した条件にしたいとき。

水準を持つ属性の水準: 名前は属性の id と水準をつなげたものです (id 末尾の `_status` は省きます)。

```yaml
conditions:
  - {name: alcohol_use_heavy, level: heavy}
```

数値の限界: 限界値を `clinosim/modules/clinical_course/reference_data/condition_thresholds.yaml` に置き、そのキーを書きます。

```yaml
conditions:
  - {name: obesity, threshold: obesity_bmi_from, holds_when: at_or_above}   # または: below
```

これで、その名前を 1 節のどのリストにも書けます。どのリストにも使われていない名前は許されますが、どのリストにも裏付けのない `acts_on` の行は許されません。

## 3. 属性を追加する (2 つの手順で開発者が必要)

1. **まず計画。** 属性の Issue に、判定点ごと (慢性疾患の有病、年次発症、月次発症、受診行動、重症度、経過、合併症、院内死亡、退院先、再入院、地域での死亡、救急受診、ADL の上限) に、どのファイルにどの行を書くか、読んだ出典、効果を示す数値を書きます。意図して作用させない場所も書きます。計画は、何かを書く前にレビューを受けます。
2. **フィールド** (開発者)。値には個人の記録と患者のフィールドが必要で、出力されるレコードが変わります。
3. **宣言。** 下のテンプレートを `<id>.yaml` にコピーして埋めます。国ごとの数値は、その国の `demographics.yaml` に出典とともに置きます。性別ごとの表ならコードは不要です。
4. **別の形の抽選** (開発者)。年齢帯ごとの分布や、他の属性・疾患に依存する分布は、抽選する関数が必要で、`sampled_by` にその名前を書きます。
5. **判定点の行**を 1 節のとおり書きます。
6. **効果**を 4 節のとおり測り、PR に載せます。

```yaml
# What it is: <臨床の人に通じる 1 文>
# Affects: <生成される記録の何が変わるか>
# Read by: clinosim/modules/clinical_course/person_attributes.py (load_person_attributes); checked by
#   `clinosim check-attributes`.
# How to edit: Text edit only. Keep every key.
# Units: <このファイルの数値の単位、なければ none>
# Source: <このファイルのために読んだもの。国ごとの数値の出典は国のファイルに書く>
# Terms: <読者が知らないかもしれない略語>

metadata:
  kind: reference
  name: person_attribute_<id>
  source: clinosim

id: <id>                       # 小文字の語を _ でつなぐ。ファイル名と同じ
description: <何であるか>
field: <id>                    # 個人の記録のフィールド
value_type: category           # または number (その場合は levels: の代わりに unit: を書く)
levels:
  <水準>: <平易な説明>
  <水準>: <平易な説明>

distribution:
  form: by_sex                 # 国のファイルにある {M: {水準: 割合}, F: {...}} の表
  file: demographics.yaml
  key: <表のキー>
  varies_by: [sex]
  min_age: 20                  # 任意: これより若い人は下の水準になり、抽選しない
  level_below_min_age: <水準>

change_over_time:
  kind: fixed                  # または yearly (written_at に longitudinal のファイル)、on_event
  description: <記録を読む人に、年を追って何が見えるか>

derived_conditions: []         # 任意: {level: <水準>, icd_code: <コード>} でそのコードを問題リストに載せる
conditions:
  - {name: <id>_<水準>, level: <水準>}

acts_on:                       # 1 行以上。各行はファイルの行で裏付ける
  - decision_point: <判定点の一覧にある名前>
    through: condition         # condition | by | own_table (own_table は read_in: <コードのファイル> も必要)
    description: <行がどこにあり、何を述べているか>

exported_as:
  - "<ファイル>: <書き出す内容>"

effect_indicators:             # `clinosim check-attributes --cohort` が水準ごとに表示するもの
  - measure: chronic_condition_share      # または encounters_per_1000_patients、severe_share、facility_discharge_share
    icd_code: <コードの接頭>
    description: <何の数値か>
    expected: <読者に何が見えるはずか>
```

## 4. 効果を見る

コホートを生成し、宣言した指標を水準ごとに表示します:

```bash
clinosim simulate --country US -p 20000 -s 42 --start 2025-01-01 --end 2025-12-31 --format cif -o ./out
clinosim check-attributes --cohort ./out --attribute smoking_status
```

```text
smoking_status in out
  chronic_condition_share[J44]: Share of patients with COPD on the problem list. Expected: current above former above never.
  never: patients=...  chronic_condition_share[J44]=...  encounters_per_1000_patients[J44]=...
  former: ...
  current: ...
```

数値を読むときの注意が 2 つあります。コホートに含まれるのは期間中に病院に来た人なので、割合は全住民ではなく患者の中での値です。また、水準によって年齢が違います (退職者、配偶者と死別した人)。`--min-age` と `--max-age` で同じ年齢層の中で比べてください。

## 5. 判定点を提案する

合う判定点がない場合 (たとえば、患者が再診の予約を守るかどうか) は、何を判定するのか、どの事実に基づくのか、どの属性で変えられるべきかを書いた Issue を出してください。判定点は開発者が `clinosim/modules/clinical_course/decision_points.py` の一覧と [`decision-points-spec.ja.md`](../design-guides/decision-points-spec.ja.md) に追加します。それ以降、そのリスク因子は YAML で書けます。
