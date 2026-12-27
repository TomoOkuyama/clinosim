# clinosim

> **臨床的にリアルな病院データシミュレータ** — 仮想病院から FHIR R4 EHR データを生成する。

[![CI](https://github.com/TomoOkuyama/clinosim/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/TomoOkuyama/clinosim/actions/workflows/ci.yml)
[![Docs](https://github.com/TomoOkuyama/clinosim/actions/workflows/docs.yml/badge.svg?branch=master)](https://tomookuyama.github.io/clinosim/)
[![PyPI](https://img.shields.io/pypi/v/clinosim.svg?label=PyPI&color=blue)](https://pypi.org/project/clinosim/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![FHIR](https://img.shields.io/badge/output-HL7%20FHIR%20R4%20Bulk-orange)](https://hl7.org/fhir/uv/bulkdata/)

**[InterSystems](https://www.intersystems.com/) の社員が開発 · InterSystems の公式製品ではありません ([詳細](#所属について))**

🚀 **[クイックスタート: 3 つのコマンドでデータ生成](#クイックスタート)**  |  🩺 **[臨床の方へ: 医療内容の訂正・追加 (プログラミング不要)](docs/clinical/README.ja.md)**  |  📚 **[ドキュメントサイト (英語)](https://tomookuyama.github.io/clinosim/)**  |  🇺🇸 **[README.md](README.md)**

> ⚠️ **合成データのみ** — 出力はすべて完全合成。臨床用途不可。clinosim は実患者データ / PHI / PII を取り込み・参照・再現しません。

## clinosim とは

clinosim は **集団からの forward シミュレーション** により合成 EHR データを生成します。各患者は隠れた **多変数の生理学的状態** (`clinosim/types/clinical.py::PhysiologicalState`) を持ち、全ての観察 (検査、バイタル、投薬、診断) はその状態から導出されます — したがってデータは **構造的に臨床整合** しています。

主な用途:

- 医療 AI / ML モデルの学習データ
- EHR システムのテスト / QA
- 臨床研究の手法開発
- 教育用症例データセット

## クイックスタート

インストールから FHIR ファイルの生成まで。**Python 3.11 以上が必要です。**

```bash
pip install clinosim

# 米国: 追加のインストールは不要
clinosim simulate --country US --population 100 --seed 42 --output ./out-us --format fhir-r4

# 日本: 日本の用語体系を一度だけ取得してから生成
clinosim terminology fetch --country jp
clinosim simulate --country JP --population 100 --seed 42 --output ./out-jp --format fhir-r4

ls ./out-jp/fhir_r4/     # Patient.ndjson, Encounter.ndjson, Observation.ndjson, ...
```

100 人の生成は 1 回 1 分もかかりません。日本向けの取得は、ICD-10 の名称、医科診療行為マスター、JP Core / JP-CLINS のパッケージを提供元のサイトからお手元のキャッシュフォルダにダウンロードします ([用語体系の取得と更新](docs/getting-started/terminologies.ja.md))。必要なのは最初の一度だけで、毎回の実行前には要りません。取得せずに日本向けを実行すると、何も生成せずにこのコマンドを表示して止まります。出力フォルダには、データが使う用語体系を一覧にした `THIRD_PARTY_NOTICES.txt` が入ります。

次に: 用意済みのプリセット (`clinosim dataset build jp-100`)、期間の指定などは **[クイックスタートガイド](docs/getting-started/quick-start.ja.md)**、全オプションは[設定](docs/getting-started/configuration.ja.md)を参照。

> **0.6.4〜0.7.5 は取り下げました。** 提供元が許可なく再配布することを認めていない第三者のコード表の文言を同梱していたためです。0.8.0 はこれを同梱せず、日本向けの名称は `clinosim terminology fetch --country jp` で導入します。0.8.0 以降をお使いください。それより前の版の git タグは残しています。

clone からの開発用インストール:

```bash
git clone https://github.com/TomoOkuyama/clinosim.git
cd clinosim
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## データセットに日数を追加する (増分生成)

`--save-state HOME` を付けて保存した実行は、`--resume HOME` で後の日付まで続けられます。再開した実行は前回からの変化分 (新規・変更されたリソースと、削除されたものの一覧) だけを書き出し、`clinosim load` がそれを FHIR サーバに反映するので、毎日のジョブでデータセットとサーバを最新に保てます。保存した状態を続けられるのは、それを書いたのと同じ clinosim のバージョンとコミットだけです。

```bash
clinosim simulate --country US -p 100 --seed 42 --start 2025-01-01 --end 2025-06-30 --format fhir-r4 --save-state ./home
clinosim simulate --resume ./home --end 2025-07-31   # 出力: ./home/deltas/2025-07-31/
```

手引き: [増分生成](docs/reference/incremental-generation.ja.md)。

## 実際の動き

JP のワーファリン服用患者では、clinosim の生理学エンジンが患者を治療域 PT-INR に配置し、その範囲内の lab 値 (例: `2.7`) を発行します — "PT-INR 正常域からサンプリング" ではなく、隠れ状態がその値を選んだ結果です。ワーファリンを外せば、次回実行の INR は ~1.0 に戻ります。

**[完全な JSON walkthrough → docs/getting-started/first-cohort.md](docs/getting-started/first-cohort.ja.md)**

## なぜ clinosim か

多くの合成 EHR ツールは疾患分布からサンプリングしてレコードを作ります。**clinosim は疾患そのものを走らせます** — CKD 患者は無関係の主訴でも ED で Cre 上昇、敗血症患者は WBC / CRP / lactate カスケードを示します。

- **構造的な臨床整合性** — 生理学モデルにより非整合な lab は不可能。
- **JP + US ネイティブ** — JP Core プロファイルがある FHIR resource type には、JP 出力ですべて JP Core プロファイルを付与、JLAC10 / MHLW YJ コード、JP の氏名 / 住所 / 保険を最初から。
- **YAML 駆動の拡張** — 36 の入院疾患 + 48 の ED / 外来病態はすべてデータファイル、コードではない。
- **縦断サービスライン** — 腫瘍 (がん 10 部位 (男性乳がん含む)、化学療法 regimen サイクル、放射線治療 Procedure、腫瘍マーカー labs) + 産科 (妊娠を時限 `TemporalStatePeriod` lifecycle としてモデル化 — 年次 conception、妊娠週 12/24/36 の妊婦健診、母親側分娩 Encounter with Z37.0 discharge dx + 分娩 Procedure + 新生児 Patient chain、7 d / 28 d の産褥フォロー) を平坦な注釈ではなく正しい時間的頻度で出力する。詳細は [`docs/reference/oncology-obstetric-service-lines.ja.md`](docs/reference/oncology-obstetric-service-lines.ja.md)。

先行事例 (Synthea) との比較: [docs/synthea-comparison.md](docs/synthea-comparison.ja.md)。

## データを使うときは

clinosim の出力 (プリセット `us-100`、`us-1000`、`jp-100`、`jp-1000`、または自分で作ったコホート) で学習・評価・テストをする方は、まず[データを使うときの手引き](docs/reference/using-the-data.ja.md)を読んでください。どのフィールドが生成器の隠れた真値でどれが観測側か、ラベルがどこで漏れるか、患者単位でどう分割するか、「同じデータ」とは何か、時刻と識別子の扱い、を説明しています。[データシート](docs/reference/datasheet.ja.md)はプリセットを、[検証と限界](docs/reference/validation-and-limitations.ja.md)はデータが何に較正され何が確認されていないかを説明します。出力には第三者の用語体系のコードと文言が含まれます。[`NOTICE`](NOTICE) と [`THIRD_PARTY_TERMINOLOGIES.ja.md`](THIRD_PARTY_TERMINOLOGIES.ja.md) を参照してください。

## 想定用途と生成データ

clinosim は、医療ソフトウェアの評価・テスト、教育、研究のための合成患者記録を生成します。製品への組み込みを想定した設計ではありません。clinosim は MIT ライセンスで、生成したデータに clinosim 独自の条件は付けません。

生成データには、ほかの組織が権利を持つコードと名称が含まれます。各出力ディレクトリの `THIRD_PARTY_NOTICES.txt` に、それらと、提供元が求める表示を一覧しています。データを利用または再配布する方が、それらの条件に責任を負います。生成したデータセットの再配布には、自組織内での利用より多くの条件が付くことがあります。

一部の名称は clinosim に同梱されず、`clinosim terminology fetch` でお手元に導入します。日本向けでは ICD-10 の名称と医科診療行為マスターの名称がこれにあたり、`clinosim terminology fetch --country jp` を一度実行してください。[用語体系の取得と更新](docs/getting-started/terminologies.ja.md)を参照してください。

## 詳しくは

| トピック | 場所 |
| --- | --- |
| ドキュメントサイト (英語) | <https://tomookuyama.github.io/clinosim/> |
| アーキテクチャリファレンス | [`docs/architecture/`](docs/architecture/README.ja.md) |
| モジュール索引 (41 モジュール) | [`clinosim/modules/`](clinosim/modules/README.ja.md) |
| データを使うときの手引き (データシート、正解と観測、ラベル漏れ、分割、限界) | [`docs/reference/using-the-data.md`](docs/reference/using-the-data.ja.md)、[`docs/reference/datasheet.md`](docs/reference/datasheet.ja.md)、[`docs/reference/validation-and-limitations.md`](docs/reference/validation-and-limitations.ja.md) |
| データ品質・評価 | [`docs/eval.md`](docs/eval.ja.md) |
| JP-CLINS プロファイル対応 | [`docs/jp-clins.md`](docs/jp-clins.ja.md) |
| コントリビュート | [`CONTRIBUTING.md`](CONTRIBUTING.ja.md) |
| 臨床の方へ (ご自身の領域の臨床内容を更新する) | [`docs/clinical/README.ja.md`](docs/clinical/README.ja.md) |
| AI エージェント規約 (英語) | [`AGENTS.md`](AGENTS.md) |
| 変更履歴 | [`CHANGELOG.md`](CHANGELOG.ja.md) |

## コミュニティ

- Code of Conduct — [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.ja.md) (Contributor Covenant 2.1)
- セキュリティポリシー — [`SECURITY.md`](SECURITY.ja.md) (GitHub Security Advisories 経由の非公開報告)
- スターター課題 — [`good first issue`](https://github.com/TomoOkuyama/clinosim/labels/good%20first%20issue) ラベル
- Issue テンプレート — [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) (構造化されたバグ / 機能フォーム)
- 引用 — GitHub "Cite this repository" ボタン ([`CITATION.cff`](CITATION.cff) が背後)

## 所属について

clinosim は **InterSystems** の社員が開発し、医療 AI 開発者
コミュニティへのオープンソースでの貢献として MIT ライセンスで
公開しているものです。

**InterSystems の公式製品ではありません。** InterSystems IRIS for
Health をはじめとする製品の一部ではなく、InterSystems によるサポート・
保証・ロードマップ上の約束はありません。Issue と Pull Request は
GitHub 上で扱われ、InterSystems のサポート窓口では受け付けていません。

## ライセンス

MIT — [`LICENSE`](LICENSE) 参照。リポジトリには第三者の用語体系 (ICD-10、LOINC、SNOMED CT、RxNorm、YJ / MEDIS、JLAC10 など) のコードとコード体系の文言も同梱している。[`THIRD_PARTY_TERMINOLOGIES.ja.md`](THIRD_PARTY_TERMINOLOGIES.ja.md) に、それぞれのファイル、出典、所有者が公開しているライセンスページを列挙している。[`NOTICE`](NOTICE) は所有者と、所有者が公開している記述を挙げる。

---

*注: トップレベル `clinosim/` Python パッケージには意図的に専用 README を置いていません。モジュール単位ドキュメントは [`clinosim/modules/`](clinosim/modules/README.ja.md) 配下、フレームワークドキュメントは各サブシステムと同居 — [`audit/`](clinosim/audit/README.ja.md), [`eval/`](clinosim/eval/README.ja.md), [`codes/`](clinosim/codes/README.ja.md), [`benchmarks/`](clinosim/benchmarks/README.ja.md)。*
