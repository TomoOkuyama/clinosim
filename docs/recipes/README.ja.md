# コントリビュータ向け recipe

英語版: [`README.md`](README.md)。

変更の種類ごとに 1 ページ。追加するもの、触るファイル、1 つ飛ばしたときに落ちるテスト (各表は使い捨てコピーに実際の例を追加してテストを回して導いたもので、例は recipe に明記)、手順、確認方法、記載すべき出典を載せています。

新しいモジュール・hook・拡張点の recipe (A、B、C) は [`docs/CONTRIBUTING-modules.ja.md`](../CONTRIBUTING-modules.ja.md) にあり、ここでは繰り返しません。

| Recipe | 追加するもの |
|---|---|
| [薬剤の追加](drug.ja.md) | RxNorm と YJ の行と snapshot を伴うカタログ項目 |
| [検査の追加](lab.ja.md) | LOINC と JLAC10 コード、定数、基準範囲、表示名を持つ分析物 |
| [相互作用 rule の追加](interaction-rule.ja.md) | 種類ごとの drug_safety ファイルの rule と、その出典・テスト |
