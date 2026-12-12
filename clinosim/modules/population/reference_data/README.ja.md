# 人口 (population) ファイルの読み方

このフォルダのファイルは、人を作るとき、および記録に載せるときに使う参照表を持ちます。医学用語は[用語集](../../../../docs/reference/glossary.ja.md)を参照してください。各ファイル冒頭のヘッダに、そのファイル固有の説明があります。

| ファイル | 定めるもの |
|---|---|
| `anthropometric_reference.yaml` | 年齢・性別ごとの小児成長曲線の中央値 (米国と日本)、その周りのばらつき、身長・体重・BMI・頭囲の妥当範囲と受診ごとの揺らぎ。身長と頭囲は cm、体重は kg。 |
| `condition_mutex.yaml` | 同時に存在できない診断コードと、特異的なコードがあるときに隠す曖昧な糖尿病コード。コードは ICD-10 の接頭辞です。 |

テキストとして編集します。成長表を変えたら `metadata.sources` も数値に合わせます。編集後は `python scripts/check_comments.py --ratchet` と `tests/unit/modules/population/` の単体テストを実行します。

英語版: [`README.md`](README.md)。
