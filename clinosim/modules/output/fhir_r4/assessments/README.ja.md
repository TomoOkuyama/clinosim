# `fhir_r4/assessments/` — US Core 健康状態評価

## 目的

US 出力に USCDI v6 の *Health Status/Assessments* データクラスを加えます。年 1 回のウェルネス受診で
行うスクリーニング票 (社会的ニーズ・うつ・運動・障害) と、そこで記録する妊娠状態・妊娠意図です。
リソースは US Core 9.0.0 に従います。`us-core-questionnaireresponse` (記入済みの票。新しいリソース型
`QuestionnaireResponse.ndjson` はこれだけ) と、回答の `us-core-observation-screening-assessment`・
`-pregnancystatus`・`-pregnancyintent` です。CIF は変えず、JP 出力も変わりません。

## 範囲

- **範囲内**: `screening.py` (`_bb_screening_assessments`)、`pregnancy.py`
  (`_bb_pregnancy_assessments`, `is_pregnant_on`)、`common.py` (受診と Observation の骨格)、
  `data.py` (型付きローダ)、`../reference_data/health-assessments.yaml` (率・コード・出典)。
- **範囲外**: 喫煙・飲酒 (`../demographics/smoking_alcohol.py`)、妊娠期間と分娩そのもの
  (population / perinatal モジュール)、JP の健診問診票 (`../labs/checkup_questionnaire.py`)。

## 出力するもの

| 票 (受診条件) | リソース | コード |
|---|---|---|
| 社会的ニーズ (AHC HRSN の中核: 住居・食 2 問・交通・光熱水)、成人 | QuestionnaireResponse 1 + Observation 5 (`sdoh`, `survey`) | LOINC 71802-3, 88122-7, 88123-5, 93030-5, 96779-4 と LOINC 回答コード |
| PHQ-9、12 歳以上 | QuestionnaireResponse 1 (9 回答 + 合計) + 合計点 Observation 1 | LOINC 44261-6 と 9 項目のコード |
| Exercise Vital Sign、成人 | QuestionnaireResponse 1 + パネル Observation 89574-8 とメンバー Observation 2 (`survey`, `activity`) | LOINC 89555-7 (週の日数)、68516-4 (1 日の分数) |
| 障害 (ACS の 6 問)、成人 | Observation 6 (`survey`, `disability-status`) | LOINC 69856-3, 69857-1, 69858-9, 69859-7, 69860-5, 69861-3 |
| 妊娠状態、15-49 歳の女性 | Observation 1 (`social-history`) | LOINC 82810-3、SNOMED CT 77386006 / 60001007 |
| 妊娠意図、15-44 歳の非妊娠女性のウェルネス受診 | Observation 1 (`social-history`) | LOINC 86645-9、SNOMED CT 454411000124108 / 454401000124105 / 454381000124105 |

## どの受診で、記録とどう整合するか

- 票を行うのはウェルネス受診です。CIF の `condition_event.visit_condition_id` が
  `visits.wellness_visit_condition_ids` (年 1 回の健診、学齢期の乳幼児健診) にあり、受診 ID のハッシュが
  票ごとの `uptake` を下回るときです。急性・慢性フォロー・救急の受診には票はありません。
- **妊娠状態は引くのでなく読み取ります**。受診日が患者の `state_periods` の妊娠期間内
  (受胎から分娩・中絶の受診まで、両端を含む。終了日のない期間は継続中) なら `pregnant`、それ以外は
  `not pregnant` です。妊婦のすべての受診、ウェルネス受診、非妊娠女性の救急・入院の受診で記録します。
- **社会的ニーズ**は `insurance_type` の支払者区分に、**PHQ-9** は問題リストのうつ (F32 / F33) の重症度
  (なければ性別・年齢別の公表陽性率) に、**運動**は年齢帯と歩行を制限する疾患に、**障害**はその困難を
  もたらす慢性疾患 (着衣・入浴は記録の Barthel 評価) に従います。
- すべての選択は患者 ID または受診 ID の SHA-256 ハッシュ (`determinism.sha_*`) です。乱数列は動かず、
  同じ患者は毎回同じ答えで、同じオプションなら同じデータです。

## 定数

[`../reference_data/health-assessments.yaml`](../reference_data/health-assessments.yaml)。各数値は
`basis: <出典 id>` (CMS Accountable Health Communities ファクトシート、PHQ-9 は NCHS Data Brief 527、
CDC Disability and Health Data System、身体活動は NCHS Data Brief 443) か `basis: modelling-choice`
(受診での実施率、支払者別のニーズ割合、回答の重み、`valuesets.yaml` の `disability_*` グループによる
診断から障害への対応、妊娠意図の割合) を持ちます。

## テスト

`pytest tests/unit/output/test_health_assessments_4831.py`。

英語版: [`README.md`](README.md)。
