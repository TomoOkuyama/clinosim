# clinosim

**臨床的にリアルな病院データシミュレータ** — 仮想病院から FHIR R4
の EHR データを生成。

!!! warning "個人プロジェクトに関する免責"
    これは個人プロジェクトであり、いかなる企業・組織の **公式製品
    ではありません**。

!!! warning "合成データのみ"
    出力は **全て合成データ** です。clinosim は実患者データや PHI/
    PII を取り込み・参照・再現しません。出力は **臨床用途を意図
    しておらず**、いかなる診断・治療・ケア判断にも依拠してはなり
    ません。

---

## clinosim とは

多くの合成 EHR ツールは疾患分布からのサンプリングでレコードを生成
します。**clinosim は疾患を走らせます。** 各患者は隠れた多変数の
生理学状態 (`clinosim/types/clinical.py::PhysiologicalState`) を保持
し、あらゆる検査 / vital / 薬剤はその状態から導出されます。

4 つの具体的な差別化ポイント:

- **構造による臨床整合性。** post-hoc フィルタではなく、生理学モデル
  が矛盾した検査値を不可能にします。
- **JP + US ネイティブ対応。** JP Core プロファイルがある FHIR リソース型には、
  JP 出力ですべて JP Core プロファイルを付与、JLAC10 / MHLW YJ コード、JP 氏名 / 住所
  / 保険を標準装備。
- **YAML 駆動拡張。** 36 の入院疾患 + 48 の ED / 外来症例は全て
  データファイルであり、コードではありません。
- **経年状態進展。** AR(1) HbA1c 軌道、Markov stage ladder (CKD /
  CCS / NYHA / CDR / GOLD / 癌 AJCC/BCLC)、HTN + 脂質治療 escalation、
  OSA G47.30 CPAP デバイス + ポリソムノグラフィ — 全て属性別 yaml
  宣言に対する単一エンジンで合成 (`clinosim/modules/longitudinal/`)。

---

## はじめる

```bash
pip install clinosim                                     # PyPI の最新リリース
# 未リリースの master を使う場合: pip install "git+https://github.com/TomoOkuyama/clinosim.git@master"

clinosim terminology fetch --country jp                  # 日本向けのみ、一度だけ: 日本の用語体系を取得
clinosim dataset build jp-100 --output ./jp-100          # 約 1 分
clinosim eval -d ./jp-100                                # 評価
```

米国向けは取得不要: `clinosim dataset build us-100 --output ./us-100`。詳しい手順: [Quick start](getting-started/quick-start.ja.md)。

### データセットに日数を追加する (増分生成)

`--save-state HOME` を付けて保存した実行は、`--resume HOME` で後の日付まで続けられます。再開した実行は前回からの変化分 (新規・変更されたリソースと、削除されたものの一覧) だけを書き出し、`clinosim load` がそれを FHIR サーバに反映するので、毎日のジョブでデータセットとサーバを最新に保てます。保存した状態を続けられるのは、それを書いたのと同じ clinosim のバージョンとコミットだけです。

```bash
clinosim simulate --country US -p 100 --seed 42 --start 2025-01-01 --end 2025-06-30 --format fhir-r4 --save-state ./home
clinosim simulate --resume ./home --end 2025-07-31   # 出力: ./home/deltas/2025-07-31/
```

手引き: [増分生成](reference/incremental-generation.ja.md)。

---

## 次に読むもの

<div class="grid cards" markdown>

-   :material-book-open-outline: **Concepts**

    ---

    集団 → CIF → FHIR パイプラインがエンドツーエンドで動作する仕組み。

    [→ Data generation walkthrough](design-guides/data-generation-walkthrough.ja.md)

-   :material-database-outline: **Datasets**

    ---

    4 つの名前付きプリセットデータセット (US/JP × 100/1000) + 自作方法。

    [→ Datasets reference](reference/datasets.ja.md)

-   :material-shield-check-outline: **Using the data**

    ---

    データシート、正解データと観測データ、ラベル漏れ、分割、決定性、データの較正先。

    [→ データを使うときの手引き](reference/using-the-data.ja.md) · [データシート](reference/datasheet.ja.md) · [検証と限界](reference/validation-and-limitations.ja.md)

-   :material-chart-line: **Evaluation**

    ---

    生成コホートを structural / clinical / locale の 3 軸でスコア化。

    [→ `clinosim eval`](eval.ja.md)

-   :material-code-braces: **Guides**

    ---

    モジュール追加、疾患 YAML 拡張、新しい FHIR ビルダー配線。

    [→ Adding a module](CONTRIBUTING-modules.ja.md)

-   :material-stethoscope: **臨床の方へ**

    ---

    ご自身の診療科の臨床内容 (疾患、薬剤、検査、看護) を、プログラミングなしで探し、変更し、確認します。

    [→ 臨床の方へ](clinical/README.ja.md)

</div>

---

## Synthea との比較

[Synthea](https://synthetichealth.github.io/synthea/) は state-transition
アプローチで合成 EHR を生成し、clinosim は生理学シミュレーションで
生成します。詳細な side-by-side は
[Synthea との比較](synthea-comparison.ja.md) 参照。

---

## ライセンス

MIT。リポジトリルートの
[LICENSE](https://github.com/TomoOkuyama/clinosim/blob/master/LICENSE)
参照。
