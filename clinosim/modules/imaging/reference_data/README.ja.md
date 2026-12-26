# `clinosim/modules/imaging/reference_data/` — これらのファイルの読み方

この YAML 群は画像検査モジュールのデータです。撮影できる部位と装置の種類、検査名を表すコード、読影レポートの文言、入院中の画像検査の整合性ルールを持ちます。各ファイルの冒頭には 7 つのラベル付きコメント (What it is, Affects, Read by, How to edit, Units, Source, Terms、英語) があるので、まずそれを読んでください。一般的な用語は [`docs/reference/glossary.ja.md`](../../../../docs/reference/glossary.ja.md) にあります。

ファイルは必ずテキストとして編集します (YAML を読み込んで書き戻すとコメントが消えます)。各ファイル先頭の `metadata:` ブロック (`kind`, `name`, `source`) は読み込み時に取り除かれます。`source: clinosim` は、文献の引用ではなくこのシミュレータ用に書いた内容を意味します。キーの綴り間違い、未対応の部位や装置を書くと読み込みが止まります。

## ファイル間で共通の用語

| 用語 | 意味 |
|---|---|
| Modality (装置の種類) | `CR` 単純 X 線、`CT`、`MR` (MRI)、`US` 超音波、`XA` 血管造影、`RF` X 線透視、`ECG` 心電図、`MG` マンモグラフィ。種類の集合はプログラムで固定です。 |
| Body site (部位) | 撮影部位 (`chest`, `head`, `knee` など)。集合はプログラムで固定で、`paired: true` は左右がある部位を表します。 |
| View (撮影方向・断面) | `PA`, `Lateral`, `axial` など。すべての view は `view_labels.yaml` に表示名が必要です。 |
| Study key | `<modality>_<body_site>` (例 `CR_chest` = 胸部 X 線、`CT_head`)。`impression_templates.yaml` で使います。 |
| Procedure code key | `body_sites.yaml` の部位の下にある `<modality>_<variant>` (例 `CT_non_contrast`、`CTA` = CT 血管造影)。その検査の LOINC、CPT、日本の K コードを持ちます。 |

## ファイル一覧

| ファイル | 内容 |
|---|---|
| `report_diseases.yaml` | 画像検査と読影レポートを持つ疾患・病態。`impression_templates.yaml` は同じものを挙げる。 |
| `modalities.yaml` | 装置の種類ごとの画像枚数、部位ごとの標準 view、レポート確定までの分数、2 件のオーダーを 1 回の撮影とみなす時間の幅 (分)。 |
| `body_sites.yaml` | 部位の SNOMED CT コードと、検査の種類ごとの手技コード。 |
| `view_labels.yaml` | 各 view の英語・日本語の表示名。 |
| `exam_region_patterns.yaml` | 部位や目的を含むオーダー名のパターン (例: CT 肺動脈造影)。 |
| `bedside_examinations.yaml` | 画像オーダー欄にあるが画像検査ではなく診察室での診察であるもの (画像検査を作らない)。 |
| `impression_templates.yaml` | 疾患と検査ごとの読影レポート (所見と診断) の文言 (英語・日本語)。 |
| `imaging-impression-keywords.yaml` | レポート文から正常か異常かを判定する語のリスト。 |
| `follow_up_consistency.yaml` | ある部位の異常所見を後続の検査にどのくらい引き継ぐか。 |
| `cardiac_reports.yaml` | 心電図・冠動脈造影・心エコーのレポート内容のルール。 |

## 新しい種類の検査を追加するとき

1. `body_sites.yaml` に部位があることを確認し、手技コードのキーを追加します (LOINC コードは tx.fhir.org で確認し、文字列として引用符で囲みます)。
2. `modalities.yaml` にその部位の標準 view と画像枚数を、新しい view は `view_labels.yaml` に追加します。
3. `impression_templates.yaml` にレポート文言 (正常・異常、英語・日本語) を追加します。
4. `pytest -q -n 4 tests/unit/modules/imaging` を実行します。
