# 生理 (physiology) ファイルの読み方

生理モジュールは、患者ごとに身体の状態を表す少数の数値 (身体状態) を持ちます。炎症、腎機能、貧血、血清ナトリウムなどです。このフォルダのファイルは、その状態が検査値にどう変わるかを調整します。医学用語は[用語集](../../../../docs/reference/glossary.ja.md)を参照してください。各ファイル冒頭のヘッダに、そのファイル固有の説明があります。

## 共通の約束

| 項目 | 意味 |
|---|---|
| 状態変数・軸 | 身体状態の数値 1 つ (例 `inflammation_level`, `renal_function`, `anemia_level`)。片側の軸は 0 (健康) から 1 (最悪)。両側の軸 (`volume_status`, `ph_status`, `glucose_status`, `sodium_status`) は -1 から 1 で、両端が逆の問題を表します。範囲は `state_variable_ranges.yaml` にあります。 |
| `half_life_days` | 値が半分になる日数。 |
| `mu`, `sigma` | 対数正規分布 (右に裾の長い分布) の対数尺度での中心と広がり。単位はありません。 |
| `[low, high]` の組 | 割合の範囲。患者ごとに範囲内の固定位置を取ります。 |

## ファイル

| ファイル | 定めるもの |
|---|---|
| `state_variable_ranges.yaml` | 各状態変数の許容範囲。 |
| `chronic_glycemic_thresholds.yaml` | HbA1c・空腹時血糖・酸塩基の数値。 |
| `ckd_anemia.yaml` | 腎臓病の病期と透析によるヘモグロビン。 |
| `chronic_heart_failure_bnp.yaml` | 慢性心不全の安定時の BNP (NYHA 分類別)。 |
| `discharge_carry.yaml` | 急性疾患のどれだけが次の受診に持ち越されるか。 |
| `chemo_myelosuppression.yaml` | 化学療法中の血球数の低下。 |
| `neutrophil_fraction.yaml` | 白血球中の好中球の割合。 |
| `statin_ldl_response.yaml` | スタチンとエゼチミブによる LDL の低下。 |

## 編集

テキストとして編集します。ファイルヘッダに出典がある値は出典を保ち、出典が必要と記された値はモデル上の選択です。編集後は `python scripts/check_comments.py --ratchet` と `tests/unit/modules/physiology/` の単体テストを実行します。

英語版: [`README.md`](README.md)。
