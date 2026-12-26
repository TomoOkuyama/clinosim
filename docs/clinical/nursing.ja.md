# 看護の内容

英語版: [`nursing.md`](nursing.md)。目次: [`README.ja.md`](README.ja.md)。

このページは、clinosim が看護アセスメント、スコア、看護計画、看護記録として出力する内容を更新したい看護師向けです。一般的な進め方 (探す、理解する、変更する、確認する、提出する) は [`README.ja.md`](README.ja.md)、出典の書き方と確認方法は [編集と確認](editing-and-checking.ja.md) にあります。

## 看護アセスメントとスコア

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 入院時アセスメントの区分 | `clinosim/modules/nursing/reference_data/nursing_assessment.yaml` | ADL (食事、入浴、更衣、排泄、移動) と自立度の段階。リスク評価 (転倒、褥瘡、誤嚥) とそのレベル |
| 疾患別の看護の重点 | `clinosim/modules/nursing/reference_data/nursing_assessment.yaml` (`disease_specific_nursing_focus`) | 疾患ごとの看護の重点と介入 (例: 誤嚥性肺炎では 30 度ヘッドアップ、口腔ケア 1 日 3 回)。疾患に定義がないときは `baseline` を使う |
| 各勤務帯の看護記録を誰が書くか | `clinosim/modules/nursing/reference_data/nursing_shift_rotation.yaml` | 受け持ち看護師が日勤を担当する割合 |
| スコアの区切り | `clinosim/modules/observation/reference_data/nursing_scores.yaml` | NEWS2 (早期警告スコア)、GCS (意識)、Braden (褥瘡)、Morse (転倒)、Barthel (ADL)。公表されている配点区分と点数の範囲、NEWS2 の対象年齢、Braden と Morse の項目の区切り値。公表された出典がない値は冒頭に明記 |
| スコアのコードと表示名 | `clinosim/codes/data/clinosim-nursing-scores.yaml` | 出力記録で使うスコアの識別子と名称 |
| 「発熱」「頻脈」「SpO2 低下」の基準 | `clinosim/modules/observation/reference_data/clinical_findings.yaml` | バイタルサインを異常とみなす値の一覧表 |

5 つの ADL 区分と 3 つのリスク評価は固定の一覧で、キーは `clinosim/modules/nursing/engine.py` の一覧と一致する必要があります。区分ごとの段階を変えるのはデータの変更ですが、新しい区分の追加は開発者が必要です。

## 看護記録と文書

米国と日本のどちらでも、3 種類の看護文書が作られます。入院時看護アセスメント、看護勤務帯記録 (日勤・準夜・深夜の 3 回で、入院 1 日あたり 3 件)、看護退院サマリです。一覧とコードは [`docs/clinical_documents.ja.md`](../clinical_documents.ja.md) を参照してください。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 看護診断、看護計画、患者教育 | `clinosim/modules/document/reference_data/clinosim-nursing-content.yaml` | 疾患別 (`acute_disease`)、慢性疾患別、新生児の看護診断・計画・教育。急性の項目が先、慢性の項目が後に並ぶ。慢性の項目が急性疾患に加わるのは、併存症として印が付いている場合のみ |
| 勤務帯記録の項目 | `clinosim/modules/document/reference_data/nursing_shift_items.yaml` | 勤務帯記録が付け加える観察項目 (発熱、SpO2 低下、疼痛など) と、書かれる条件。各項目は、その勤務帯の記録に該当がある場合にだけ書かれる |
| 勤務帯記録の項目の文言 | `clinosim/locale/shared/narrative_phrases.yaml` (`nursing_shift_items` ブロック) | 英語と日本語の文 |
| 栄養ケア計画 | `clinosim/modules/document/reference_data/nutrition_care_plan.yaml` | 食事・栄養ケアの内容 |
| 食事の名称 | `clinosim/locale/shared/diet_type_display.yaml` | 食事種別の表示名 |
| 退院時の教育 | `clinosim/modules/document/reference_data/clinosim-discharge-instruction.yaml` | 退院時に患者へ伝える内容 (医師と共通) |

## 要介護度 (日本)

介護保険の区分 (自立、要支援 1・2、要介護 1〜5) は日本のみです。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 区分と対象条件 | `clinosim/modules/care_level/reference_data/care_level.yaml` | 区分の一覧、年齢階級、対象となる条件のルール (65 歳以上、40〜64 歳は特定疾病がある場合のみ) |
| 年齢別の各区分の割合 | `clinosim/locale/jp/care_level_rates.yaml` | 疫学データ |
| コード表 | `clinosim/codes/data/jp-care-level.yaml` | 区分のコードと名称 |

## モニタリング、水分出納、バイタルサインの記録

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| バイタルサインの測定スケジュール | `clinosim/simulator/reference_data/vitals_schedule.yaml` | 測定を密にする日数、各スケジュールの測定時刻、モニタリングの時刻、看護記録を書く 2 つの条件 |
| 水分出納 | `clinosim/modules/observation/reference_data/fluid_balance.yaml` | 1 日の水分バランスのモデル |
| 経口摂取 | `clinosim/simulator/reference_data/oral_intake.yaml` | 食事・水分の摂取量 |
| 小児の基準範囲 | `clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml` | 年齢別の小児のバイタルサイン・検査の基準範囲 |
| 酸素の離脱 | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | |
| カテーテル・ライン | `clinosim/modules/device/reference_data/devices.yaml`、`device_removal.yaml` | 入院中のデバイスと抜去の時期 |
| 機能の回復 | `clinosim/simulator/reference_data/adl_functional_ceilings.yaml`、`post_discharge_rehab.yaml` | |

どの患者を不安定・重症とするかと、値の生成は、Python に書かれています。コードにあるものと場所を次の表に示します。

## コードにある看護の閾値

これらを変えたいときは、ルール、提案する値、出典を書いて [臨床データ訂正 issue](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml) を起こしてください。

| 看護のルール | ファイル | 決めていること |
|---|---|---|
| バイタルサインの重症度判定と疼痛 | `clinosim/simulator/_vitals_schedule_thresholds.py` | 患者を不安定・重症とする状態 (灌流、炎症、意識、酸素化) の区切り値、時刻のばらつき、疼痛スコアの計算式。測定スケジュール自体は `vitals_schedule.yaml` のデータ |
| スコアの計算式 | `clinosim/modules/observation/_nursing_score_thresholds.py` | GCS と Braden を患者の状態 (循環、体液量) から導く係数、そのばらつき、Barthel の既定値。スコアの区切り値と範囲は `nursing_scores.yaml` のデータです |
| バイタルサインの限界値 | `clinosim/modules/observation/vitals_thresholds.py` | 生成するバイタルサインの上下限 |
| 意識レベル | `clinosim/modules/observation/avpu.py`、`_loc_thresholds.py` | 状態と AVPU・GCS の変換 |
| 酸素化 | `clinosim/modules/observation/oxygenation.py` | SpO2 と酸素の必要量 |
| 看護記録の時刻 | `clinosim/modules/staff/_staff_thresholds.py` | 人員配置と看護記録が書かれる時刻 |
| 1 日の水分出納 | `clinosim/simulator/_daily_io_thresholds.py` | |
| ADL | `clinosim/simulator/_adl_thresholds.py` | |

## 日本と米国

- 看護診断、介入、看護計画の項目は主に日本語で書かれています (日本の看護用語。`nursing_assessment.yaml` の重点の行は日本語)。ファイルに `en:` と `ja:` のキーがある箇所では、英語側があることを確認し、両方を揃えてください。
- 介護保険 (要介護度) は日本にのみ存在します。
- 看護文書は両国で作られます。日本向けの出力は国の文書コード・セクションコードを使い、[`docs/jp-clins.ja.md`](../jp-clins.ja.md) に一覧があります。
- スコアの尺度は国際的なもの (NEWS2、GCS、Braden、Morse、Barthel) で、両国で共通です。
