# `clinosim/modules/observation/reference_data/` — これらのファイルの読み方

この YAML 群は観察 (observation) モジュールのデータです。検査項目の定数とパネル、バイタルサインの所見、看護スコア、水分バランス、微生物検査、薬が検査値に与える影響の経時変化を持ちます。各ファイルの冒頭には 7 つのラベル付きコメント (What it is, Affects, Read by, How to edit, Units, Source, Terms、英語) があるので、まずそれを読んでください。一般的な用語は [`docs/reference/glossary.ja.md`](../../../../docs/reference/glossary.ja.md) にあります。

ファイルは必ずテキストとして編集します (YAML を読み込んで書き戻すとコメントが消えます)。先頭の `metadata:` ブロック (`kind`, `name`, `source`) は読み込み時に取り除かれ、`source: clinosim` はこのシミュレータ用に書いた内容を意味します。検査項目は正規名 (`K` カリウム、`Hb` ヘモグロビン、`T_Bil` 総ビリルビンなど) をキーにし、別の綴りは `lab_aliases.yaml` で正規名に対応づけます。

## ファイル一覧

| ファイル | 内容 |
|---|---|
| `lab_constants.yaml` | 項目ごとの定数。セクション: `biological_cv`、`serial_biological_cv`、`analytical_cv` (ばらつき、割合)、`log_scale_variation` (ばらつきを対数スケールで引く項目)、`precision` (小数桁数)、`units` (UCUM 単位)、`physiologic_limits` ([下限, 上限] の範囲制限)、`baseline_normals` (基準値)、`panic_thresholds` ([下限, 上限] の緊急値、`null` は上限・下限なし)。 |
| `lab_panels.yaml` | パネル (検査セット) の定義: コード、表示名、構成項目、最小構成数。 |
| `lab_aliases.yaml` | 別名のオーダー名 -> 正規の検査名。 |
| `order_routing.yaml` | プロトコルの検査リストにあるが単一の検査ではないもの (バイタル、問診、画像、検査グループ)。 |
| `pediatric_reference_ranges.yaml` | 小児のバイタル基準帯 (月齢) と検査基準範囲 (年齢)。 |
| `clinical_findings.yaml` | バイタル値を「発熱」「頻脈」「SpO2 低下」などの所見とみなすカットオフ。 |
| `nursing_scores.yaml` | NEWS2、GCS、Braden、Morse、Barthel Index の採点表。 |
| `fluid_balance.yaml` | 1 日の水分出納モデル。 |
| `iv_intake.yaml` | 量を書いていない IV 用量が 1 日の IV 摂取量に加える量。 |
| `hemolysis_redraw.yaml` | 溶血検体のときの再採血。 |
| `microbiology.yaml` | 検体、菌、感受性、疾患ごとの培養の挙動。 |
| `anticoagulation_indications.yaml` | INR 目標範囲を選ぶ抗凝固療法の適応。 |
| `medication_effect_onset.yaml`、`medication_effect_washout.yaml`、`medication_effect_reversal.yaml` | 薬が検査値に与える影響の経時変化を決める 3 ファイル (下記)。 |

## `medication_effect_*` の 3 ファイル

ワルファリンのような薬が、検査値 (凝固能 INR) に与える影響が入院中の日数でどう動くかを表します。キーは薬剤カタログ (`clinosim/codes/data/drugs.yaml`) の薬 ID、単位は日です。

- Onset (効果発現): オーダー日から `onset_days` 日後の最大効果まで、効果が直線的に増えます。
- Washout (消失): 中止後、`washout_days` 日後に効果がなくなるまで直線的に減ります。
- Reversal (拮抗): 拮抗薬 (ビタミン K、凝固因子製剤) のオーダーの翌日から効果が消えます。

入院前から飲んでいる薬は入院日に最大効果です。washout に載っていない薬は、中止後も入院中ずっと効果が続きます。

## 数値の組

`[low, high]` は下限が先の範囲です。`panic_thresholds` では `null` がその側に限界がないことを表します。`nursing_scores.yaml` の `[null, 8, 3]` は `[下限(含む), 上限(含む), 点数]` で、下限なしを表します。

## テスト

`pytest -q -n 4 tests/unit/modules/observation`
