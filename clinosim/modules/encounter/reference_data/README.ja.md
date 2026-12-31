# 受診 (encounter) 条件ファイルの読み方

このフォルダの各 `*.yaml` は、短い受診 1 種類を表します。足首の捻挫のような救急外来 (ED) の症状、外来の症状、年 1 回の健康診断のような予定受診などです。シミュレータはこれらのファイルから受診を引き、診断・検査・治療・記録文を作ります。構造は共通で、[`../protocol.py`](../protocol.py) の `EncounterConditionProtocol` が定義します。モデルが宣言していないキーがあるとファイルは読み込めません。医学用語は[用語集](../../../../docs/reference/glossary.ja.md)を参照してください。各ファイル冒頭の 7 行 (`What it is` から `Terms`) に、そのファイル固有の説明があります。

## 項目

| キー | 意味 | 単位・取りうる値 |
|---|---|---|
| `metadata` | ファイルの種別 (`protocol`)、名前、出典。 | 文字列 |
| `condition_id` | 条件の識別子 (ファイル名と同じ)。 | 文字列 |
| `icd_code` または `diagnosis_variants` | 受診の診断コード。受診ごとにコードが変わる場合は重み付きの一覧。どちらか一方のみ。 | ICD-10 コード |
| `chief_complaint` | 来院理由 (`en` と `ja`)。 | 文字列 |
| `encounter_type` | 受診の種類 (`emergency`、`outpatient` など)。 | 文字列 |
| `department` | 担当診療科。 | 文字列 |
| `disposition`, `disposition_by_severity` | 受診後の行き先 (`discharge_home` 帰宅、`transfer_psychiatric`、`transfer_pediatric` など)。 | 文字列 |
| `requires_chronic_prefix`, `by_chronic_prefix` | ICD-10 コードがこの接頭辞で始まる慢性疾患のある人にだけ引く。後者は慢性疾患に応じて診断コードを変える。 | ICD-10 接頭辞 |
| `admitted_with_inpatient_unit` | その診療科の入院病棟がある病院が、ED で診ずに入院させる重症度。 | `mild` / `moderate` / `severe` |
| `min_triage_level`, `max_triage_level` | この条件で許される最も緊急 / 最も緊急でないトリアージレベル。 | 1 (最も緊急) から 5 |
| `probability` | 受診全体の中でのこの条件の相対的な重み (百分率ではない)。 | 0 以上の数 |
| `min_age`, `max_age` | 受診する人の年齢の下限・上限。 | 歳 |
| `min_age_days`, `max_age_days`, `incidence_per_1000_births`, `procedures_by_age_days` | 新生児の条件。出生ごとに、日齢の範囲内で、指定の率で引く。 | 日齢、出生 1,000 あたりの件数 |
| `age_distribution` | 受診する人の分布 (`all` または年齢別の分布)。 | `protocol.py` を参照 |
| `triage_temperature_c` | 発熱を主訴とする受診で、重症度別にトリアージ時の体温を引く範囲。 | 摂氏、[下限, 上限] |
| `seasonal` | 月 (1〜12) から、抽選の重みにかける倍率。 | 倍率 (1.0 = 平均的な月) |
| `severity_distribution` | 重症度ごとの受診の割合。 | 合計 1 の割合 |
| `ed_stay_hours` | 重症度ごとの ED 滞在時間。`mean` (平均) と `sd` (標準偏差)。 | 時間 |
| `initial_state_impact` | 重症度ごとの来院時の身体状態の変化 (例 `pain_level`、0〜1)。 | 0〜1 |
| `acid_base_type` | その条件の酸塩基平衡の型 (血液ガス値に影響)。 | 文字列 |
| `workup` | 出す検査。`labs` と `imaging`。それぞれ `probability` (0〜1)。検査は繰り返し (`serial`, `interval_hours`) や重症度別の値を持てる。画像は `required_if` (危険な徴候の規則) と `abnormal_rate_by_severity` (異常率) を持てる。 | 項目ごと |
| `treatment` | ED で行う治療。`name`, `probability`, `route`, `intent`、任意で `drug_id`, `dose`。 | `route`: PO 経口、IV 静脈内、IM 筋肉内、topical 外用 |
| `discharge_prescriptions` | 退院時の処方。`drug_name`, `route`, `frequency`, `duration_days`, `probability`。 | 処方日数 |
| `discharge_instructions`, `follow_up` | 退院時の説明・フォローアップ (`en` と `ja`)。 | 文字列 |
| `prescriptions_renewed` | 外来の継続処方の受診で、現在の薬を再発行する。 | true / false |
| `screening_schedule`, `screening_labs`, `procedures` | 健診系の受診。対象 (`eligible_age`, `sex`)、頻度 (`interval_years`)、受診率 (`annual_uptake`、割合)、年齢・性別・BMI による追加検査、毎回行う処置。 | 年、割合 |
| `recurring_schedule`, `condition_schedule`, `preadmission_schedule`, `scheduled_after` | 暦に沿う受診。継続治療の週次受診、固定属性を持つ人の年次受診、予定入院前の受診、救急受診後の再来。 | `protocol.py` を参照 |
| `narrative` | 生成される記録の文言。`onset` (受診の何時間 / 何日前に症状が始まったか: `unit` と `range`)、`ed_note_template` (主訴・現病歴・身体所見・検査まとめ・行き先。`en` と `ja`。`{placeholder}` は `variants` から埋める)、`outpatient_soap_template`、`ed_triage_template`。 | 文字列 |
| `locale_name`, `locale_exclude` | 治療や処方の項目で使う。`locale_name` は、通常の薬がその国で使われない場合に、国 (`us` / `jp`) ごとの別の薬名・用量を与える。`locale_exclude` はその薬を全く出さない国の一覧。 | 国; 文字列 |
| `locale_unavailable` | 退院時処方で使う。国 (`us` / `jp`) ごとに、その国で薬を供給できない期間 (`from` と、再び使えるようになる最初の日 `until`、出典 `source`)。期間中の受診ではその薬を書かず、`choose_one` のグループでは別の薬を書く。 | 国; 日付 |
| `choose_one` | 退院時処方で使う。同じグループ名の項目は代替薬で、そのうち 1 つだけが書かれる。`probability` は流通している代替薬の間の相対的な重み。 | グループ名 |
| `at_least_one` | 治療項目で使う。同じグループ名の項目 (痛みを伴う受診の鎮痛薬) はこれまでどおり `probability` で 1 つずつ抽選し、どれも処方されなかったときは `probability` を相対的な重みとして 1 つを追加する (安全ゲートで除外された薬は次の薬に譲る)。この選択は受診 ID を種とする専用の乱数列を使うので、他の抽選はずれない。 | グループ名 |
| `drug_id`, `locale_drug_id`, `given_as`, `given_when`, `purpose` | 予定受診の薬で使う。`drug_id` は受診が薬を指示・投与することを表す。`locale_drug_id` は、国 (`us` / `jp`) ごとに代わりに投与する薬を指定する。`given_as` は `sedation` (鎮静) か `treatment` (治療)。`purpose` は理由を各言語で述べる。`given_when` は、確率ではなく検査値 (`lab`) が限界値 (`below`) を下回る間だけ投与する。 | 文字列 |
| `diagnosis_variants` の各項目 (`weight`, `codes`, `site`, `body_site_snomed`) | 受診の診断候補 1 つ。相対的な重み、国ごとのコード (`us`, `jp`)、創傷では検査の条件となる部位グループと身体部位の SNOMED CT コード。記録文テンプレートの `group__name` 形式のリスト (例 `wound__site`) は、候補と同じ順序で対応する。 | 重み; コード |
| `external_cause` | 外傷の受診で、国ごと (`us`, `jp`) に、傷病コードの横に副診断として記録する外因コード (`code`) と重み (`weight`) の一覧。外因コード (第 XX 章: V, W, X, Y) は主診断にならないため、`icd_code` や `diagnosis_variants` には置けない (置くと読み込みに失敗する)。 | コード; 重み |
| `follow_up_by_closure` | 創の閉鎖方法 (縫合・ステープラー・接着剤) ごとの退院時の指示。`return_days` は再診の目安を `[最初, 最後]` の日数で表す。 | 日 |
| `follow_up_return_days` | `follow_up` が勧める再診の目安を `[最初, 最後]` の日数で表す。閉鎖方法によらない助言に使う (`minor_burn`: 2〜3日)。 | 日 |
| `condition_schedule`, `preadmission_schedule`, `scheduled_after` の項目 | `annual_probability`: 疾患のある人が 1 年にこの受診をする確率。`min_interval_days`: 2 回の受診の最短間隔。`attendance`: 予定受診に来院する確率。`source`: 数値の出典。`condition_schedule` には `locale_annual_probability` と `locale_source` (国ごとの年間確率とその出典)、`locale_probability_min_age` (国ごとの確率を適用する下限年齢。それ未満は `annual_probability`)、`follow_up` (`min_days`、`max_days`、`attendance`、`source`: 実施した受診の後の再診 1 回。新しい処方は書かない) も書ける。この種類の受診はファイルの `discharge_prescriptions` を処方する。 | 年あたりの割合; 日; 割合 |
| `planned` | 書き留めたがまだモデル化していない案。どのコードも読まない。 | 任意 |

`variants` の各リストは順序に意味があります。1 人の抽選は、同じ条件の各リストの同じ位置を選ぶためです。

## 編集

テキストとして編集します。`en` と `ja` の文を揃えてください。割合として書いたブロックの確率は合計 1 にします。編集後は `python scripts/check_comments.py --ratchet` と `tests/unit/modules/encounter/` の単体テストを実行してください。
