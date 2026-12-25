# `clinosim/modules/order/reference_data/` — これらのファイルの読み方

この YAML 群はオーダーモジュールのルールです。オーダーの投与量の決め方、中止や置き換えの条件、病棟ケアに属するオーダーを持ちます。各ファイルの冒頭には 7 つのラベル付きコメント (What it is, Affects, Read by, How to edit, Units, Source, Terms、英語) があるので、まずそれを読んでください。一般的な用語は [`docs/reference/glossary.ja.md`](../../../../docs/reference/glossary.ja.md) にあります。

ファイルは必ずテキストとして編集します (YAML を読み込んで書き戻すとコメントが消えます)。先頭の `metadata:` ブロック (`kind`, `name`, `source`) は読み込み時に取り除かれ、`source: clinosim` はこのシミュレータ用に書いた内容を意味します。薬のキーは薬剤カタログ (`clinosim/codes/data/drugs.yaml`) の薬 ID またはクラス、国のキーは大文字コード (`US`, `JP`) です。

## ファイル一覧

| ファイル | 内容 |
|---|---|
| `admission_order_sets.yaml` | 入院時オーダーのうち病棟ケア (初期ワークアップではないもの) の種類。 |
| `dose_range_resolution.yaml` | 範囲で書かれた用量のどちらの端をオーダーの用量にするか。 |
| `pediatric_dosing.yaml` | 小児の体重あたり用量、輸液量、新生児の規則。 |
| `label_dose_limits.yaml` | 持ち帰り薬・救急の薬の国別の添付文書用量上限。 |
| `calvert_dosing.yaml` | カルボプラチンの Calvert 式の定数。 |
| `insulin_initiation.yaml` | インスリン未使用の患者の基礎インスリン開始量。 |
| `anticoagulant_reversal.yaml` | 抗凝固薬服用中の患者が出血で入院したときの拮抗薬の選択と用量。 |
| `antibiotic_step_down.yaml` | 点滴抗菌薬を内服薬へ切り替える条件 (基準セット)。 |
| `archetype_antibiotic_course.yaml` | 経過の型 (悪化など) が開始した点滴抗菌薬 (メロペネムなど) が終わる条件 (患者の改善)。 |
| `maintenance_iv_fluid.yaml` | 維持輸液を止める条件。 |
| `crystalloid_course.yaml` | 輸液負荷 (AKI の晶質液) の長さと早期終了の条件。 |
| `volume_gated_orders.yaml` | 体液過剰の患者にだけ出すプロトコル薬 (AKI のフロセミド) の規則: オーダー時刻とコース終了の条件。 |
| `medication_supersede.yaml` | 新しいオーダーが以前のオーダーを置き換える条件。 |
| `stop_reasons.yaml` | 中止理由ごとの分類 (`replaced` または `ended`)。 |
| `permissive_hypertension_hold.yaml` | 脳卒中後の許容高血圧の間に保留する降圧薬。 |
| `prn_bronchodilator_trigger.yaml` | 頓用の吸入薬を使うバイタルの閾値。 |

## 用量の項目

`mg_per_kg` は 1 回あたり体重 1 kg あたりのミリグラム、`max_mg` は用量の上限、`min_age_months` はその薬を使う最小月齢です。書かれた成人用量を超えることはありません。

## テスト

`pytest -q -n 4 tests/unit/modules/order`
