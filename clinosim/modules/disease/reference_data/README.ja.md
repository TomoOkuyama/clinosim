# 疾患プロトコルファイルの読み方

このフォルダの各 `*.yaml` は、入院 1 種類 (例: 心不全、大腿骨骨折、糖尿病ケトアシドーシス) の規則書です。重症度、日ごとの病状の変化、出す検査と薬、入院日数、退院時の説明を定めます。構造は [`../protocol.py`](../protocol.py) の `DiseaseProtocol` と [`../protocol_blocks.py`](../protocol_blocks.py) のブロックモデルが定義し、宣言されていないキーがあるとファイルは読み込めません。医学用語は[用語集](../../../../docs/reference/glossary.ja.md)を参照してください。各ファイル冒頭の 7 行 (`What it is` から `Terms`) に、そのファイル固有の説明があります。

## 最上位の項目

| キー | 意味 | 単位・取りうる値 |
|---|---|---|
| `metadata` | ファイルの種別 (`protocol`)、名前、出典。 | 文字列 |
| `disease_id` | 識別子 (ファイル名と同じ)。 | 文字列 |
| `chief_complaint` | 入院理由 (`en` と `ja`)。 | 文字列 |
| `department`, `encounter_type` | 入院させる診療科。`medical` / `surgical` / `trauma`。 | 文字列 |
| `requires_surgery`, `procedure` | 手術が入院に含まれるか、その詳細 (手術なしは `none`)。 | true / false |
| `minimum_severity` | 抽選される最も軽い重症度。 | `mild` / `moderate` / `severe` |
| `state_based_discharge` | `false` なら身体状態が正常になっても退院させず、抽選した入院日数どおりにする (回復が身体の測定値で表せない病気向け)。 | true / false |
| `readmission_eligible` | 骨折のように再入院が起きない条件は `false`。 | true / false |
| `admission_route` | `emergency` (ED 経由) または `elective` (予定入院)。 | 文字列 |
| `max_triage_level` | この疾患で ED 経由の入院をするときの、最も緊急度の低いトリアージレベル (2 つの脳卒中は 2)。 | レベル 1 から 5 |
| `preoperative_result_reuse` | 術前外来で結果が出ているため予定入院時に再オーダーしない検査。`valid_days` (入院日時点で結果が有効な日数)、`tests` (入院時の検査名 → 外来の検査名)、`source`。 | マッピング |
| `icd_codes` | 診断コード。`primary`、`by_chronic_prefix` (慢性疾患のある人の別コード)、`variants` (重み付きの別コード)。 | ICD-10 コード |
| `implied_chronic_codes`, `sequela_code` | この入院が含意する慢性疾患、後遺症のコード。 | ICD-10 コード |
| `severity` | `distribution` (軽症・中等症・重症の割合、合計 1) と `modifiers` (割合をずらす患者要因)。 | 割合 |
| `initial_state_impact` | 重症度ごとの来院時の身体状態の変化 (例 `sympathetic_activation`, `volume_status`)。 | おおよそ -1〜1 |
| `course_archetypes` | 典型的な経過の型。`probability` (合計 1)、`description`、`trajectory` (状態変数 → {日: 変化量})、`day_N` を鍵とする検査・治療の変更。 | 日、1 日あたりの変化 |
| `archetype_modifiers` | 経過の型の選ばれやすさを変える患者要因 (`condition`, `effect`)。 | 倍率 |
| `complications` | 入院中に起こりうる合併症。名前、確率、発生する日の範囲、影響。 | 日、割合 |
| `order_protocols` | オーダー。`admission_orders` (`labs`, `imaging`, `supportive`) と `daily_monitoring` (`labs`)。 | 検査・画像名 |
| `drugs` | 国スロット (`japan`, `us`) 別の薬。`first_line`, `discharge_oral` など。`drug_id`, `dose` (自由記述), `route`, `duration_days`。 | mg、日 |
| `medication_holds` | 入院中に休止する常用薬。 | 一覧 |
| `target_los` | 国・重症度別の入院日数。`mean`, `sd`, `min`, `max`。予定の在院日数は Normal(`mean`, `sd`) から抽選し、`min` と `max` の範囲に収めて、最も近い日数に丸める。 | 日 |
| `outcome_benchmarks` | 国別の `in_hospital_mortality` (入院 1 回全体の院内死亡率。予定在院日数に配分し、それを超えた日には加算しない) と `thirty_day_readmission` (30 日再入院率)。 | 0〜1 の割合 |
| `diagnostic`, `likelihood_ratios` | 診断に至る過程。難易度 (0〜1)、鑑別診断と事前確率、確定の閾値、検査結果ごとの陽性 / 陰性尤度比。 | 確率、比 > 0 |
| `expected_lab_distributions` | `admission`: 入院時の主要検査の名前。 | 検査名 |
| `external_cause`, `secondary_diagnosis` | 外傷の原因コードと、重み付きで引く副診断コード。 | ICD-10 コード、重み |
| `ventricular_rate`, `antithrombotic_plan`, `acs_antithrombotic_plan`, `causes_myocardial_injury`, `causes_vte`, `acid_base_type`, `chronic_glycemic_control`, `imaging_orders` | 疾患固有で、各 1 つの生成処理が読む設定 (心拍数、抗血栓療法、心筋障害・血栓のフラグ、酸塩基の型、HbA1c、画像オーダー)。 | `protocol.py` を参照 |
| `narrative` | 生成される記録の文言。現病歴、経過・日ごとの身体所見、退院時の説明 (`en` と `ja`)。 | 文字列 |
| `planned` | 書き留めたがまだモデル化していない案。どのコードも読まない。 | 任意 |

`diagnosis_progression` の一覧や、経過の日キー (`day_0`, `day_5`) は順に読むため、順序に意味があります。

## 編集

テキストとして編集します。`en` と `ja` を揃え、割合として書いた確率は合計 1 にし、新しい診断コードは必ず登録します (`AGENTS.md` の "Diagnosis code coverage")。編集後は `python scripts/check_comments.py --ratchet` と `tests/unit/modules/disease/` のテストを実行してください。
