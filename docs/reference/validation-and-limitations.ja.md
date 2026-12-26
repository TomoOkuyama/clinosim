# 検証と限界

clinosim の出力が何に対して較正されているか、同梱のチェックが何を確認するか、まだ誰も確認していないことは何か、を説明するページです。clinosim のデータから出した数字を論文、報告書、製品の意思決定に使う前に読んでください。

**出力は合成データで、臨床用途ではありません。** いかなる診断・治療・ケアの判断にも使わないでください。疫学データでもありません。データ中の件数・率・相関が表すのは生成器であって、集団ではありません。

## パラメータの出どころ

シミュレータのパラメータは YAML ファイルで、各ファイルが値の出どころを (`metadata` ブロックまたは値の横のコメントとして) 記録しています。下の表は、コホートの姿を決めるグループです。挙げた出典はファイルに書かれているもので、パラメータを合わせる際の入力です。出力がその出典と一致するという意味ではありません。

| パラメータのグループ | ファイル | ファイルに書かれた出典 |
|---|---|---|
| US の年齢・性別・人種・血液型・世帯人数 | `clinosim/locale/us/demographics.yaml` | US Census Bureau 2020、CDC NHANES、AHA 統計、American Red Cross (血液型) |
| JP の年齢・性別・世帯人数・血液型 | `clinosim/locale/jp/demographics.yaml` | 総務省統計局 (2020 年国勢調査、人口推計)、厚生労働省 国民健康・栄養調査、日本赤十字社 |
| 年齢帯ごとの慢性疾患の有病率 (サンプルされる人口の目標周辺有病率。値は診断された有病率です。記録には患者が診断された病名だけが載るためです) | 2 つの demographics ファイルの `chronic_prevalence` ブロック | コードごと。US: NCHS Data Brief 511 (高血圧)、NCHS Data Brief 516 (2 型糖尿病)、CDC の腎臓病のページと NCHS FastStats「Kidney Disease」(慢性腎臓病)、BRFSS (脂質異常症、COPD)。JP: 厚生労働省 患者調査 2023 の全国表 159、継続的に治療を受けている総患者数 (高血圧、糖尿病、脂質異常症、COPD、慢性腎臓病、うつ病)。ここに挙げないコードは、出典がファイルに書かれています |
| 安定した慢性疾患の患者の定期受診の間隔 | `clinosim/locale/shared/chronic_followup.yaml` と各国の `chronic_followup_interval.yaml` | JP: 高血圧・糖尿病・脂質異常症・COPD はおよそ月 1 回。調査日の外来患者数と継続治療中の総患者数の比から (厚生労働省 患者調査 2023、表 5 と表 159)、年 12 回まで。US: 2 型糖尿病は 6 か月 (ADA Standards of Care in Diabetes 2025、第 6 章)、他の疾患は共通の間隔 (高血圧は 4 か月) |
| 急性疾患の罹患率 | 2 つの demographics ファイルの `disease_incidence` ブロック | 疾患ごと。例: AHA Heart Disease and Stroke Statistics、CDC FluView、NHTSA (US)、厚生労働省 患者調査 (JP) |
| 施設への退院の割合 | `clinosim/locale/<cc>/care_practice.yaml` | HCUP Statistical Brief #205 (US、退院の 9.0 % が skilled nursing facility へ)、厚生労働省 患者調査 2020 年 9 月 (JP、4.9 % が医療・社会福祉施設へ) |
| 年齢別の妊娠率、帝王切開の割合 | `clinosim/locale/shared/perinatal.yaml` | CDC NVSR 出生率 2022 (US)、厚生労働省 人口動態統計 2022 (JP)。帝王切開は US 32.1 % (CDC NVSS 2022)、JP 20.4 % (厚生労働省 医療施設調査 2020) |
| 検査の基準範囲、レジメン、薬剤の用量、閾値 | 各モジュールの `reference_data/` と `locale/` の YAML | ファイルごとに記載されたガイドラインと添付文書 (例: KDIGO 2012、Surviving Sepsis Campaign 2021) |

診断された有病率への調整のあとに残る較正の残差は [#5076](https://github.com/TomoOkuyama/clinosim/issues/5076) にまとめてあります。利用者に関わる、この較正の性質が 2 つあります。

- **サンプルされる人口は国勢調査に従いますが、出力されるコホートは従いません。** 年齢分布は人口サンプルへの入力です。受診した人だけが受診記録を持つため、出力される患者は国勢調査より高齢で病気がちになります。ロケールファイルはこれが意図したものであり、補正で消してはならないと書いています。JP のファイルは、出力患者のうち 65 歳以上が約 48〜56 % で、入力人口では 30 % だと記し、引用している厚生労働省 患者調査 2020 の割合に沿うとしています。
- **一部の目標は、一般人口ではなく病院の診療圏の目標です。** US の COPD と脂質異常症、外来の割合、(JP の) 年齢の中央値と肺炎入院について、検証スクリプトは、一般人口の範囲か病院コホートの範囲のどちらかに入れば合格とします。これらの目標が、Medicare 利用者または病院診療圏の値だからです。US の糖尿病と JP の慢性疾患 (糖尿病、脂質異常症、COPD) は、YAML の値が診断された有病率なので、一般人口の範囲だけで判定します。基準値が人口あたりの率である行 (急性イベント、死亡率、US ではうつと外来受診も) は、患者数ではなくシミュレーションした住民数で割ります。

## チェックが確認すること

### `clinosim eval`

[`clinosim eval`](../eval.ja.md) は、ビルド済みのコホートを、**structural** (FHIR の整合: ID の一意性、参照の解決、必須フィールド)、**clinical** (臨床整合)、**locale** (言語とコードシステム)、および国別の **JP Core**・**JP-CLINS 検査**・**US Core** 準拠の軸で採点します。[評価ルール](../eval-rules.ja.md)に、全チェックと重大度、期待範囲の出典があります。clinical のチェックには次のものがあります。

- 検査値が生理的な範囲内にあること。
- 小児に成人のみの病態がないこと、生年より前の日付の投薬がないこと、受診の開始が終了より後でないこと。
- 病態と検査値の組: 例えば、敗血症で乳酸 2.0 mmol/L 以上 (Surviving Sepsis 2021)、慢性腎臓病 G3a〜G5 でクレアチニン 1.3 mg/dL 超 (KDIGO 2012)、ほかに規則のページにある 6 組。
- ワルファリン投与中の患者の INR が、その適応の治療域にあること。

良いスコアの意味は限られます。スコアは合格したチェックの重み付き割合です。チェックの重みは critical が 3、major が 2、minor が 1 です。軸のスコアは、そのチェックの重み付き合格割合です (PASS は 1、WARN は 0.5、FAIL と N/A は 0)。全体のスコアは、該当する軸の平均です。試す対象が無いチェックは N/A で、0 点のまま重みが残ります。US の 2 つのビルドの structural 軸が 81.8 なのは、JP のみのチェック `meta_profile_declared` が N/A だからです。JP の 2 つのビルドと `us-100` の clinical 軸が 69.2 なのは、対象となる病態と検査値の組もワルファリン投与中の PT-INR の測定値も無かったからです。国やプリセットをまたいでスコアを比べる前に、チェック一覧を読んでください。チェックは、生成器が満たすように作られている不変条件を試すので、合格は、生成器が自分の規則を守り FHIR が整っていることを示すだけで、データが実データに似ていることは示しません。4 つのプリセットの全体スコアの例 (コミット `8bd762ed9`): `us-100` は 87.8 (PASS)、`us-1000` は 95.5 (PASS)、`jp-100` は 93.8 (PASS)、`jp-1000` は 93.8 (PASS)。`us-1000` の病態と検査値のチェックは、対象となった `sepsis_lactate` の 8 組のうち基準を外れた組が 0 組です (残り 7 つの組は、このビルドで対象となる組がありません)。1 件のレコードが外れればその率は 12.5 ポイント動き、チェックは WARN になります。JP プリセットは JP-CLINS パッケージを使ってビルドされ、JP-CLINS 検査の軸はすべての検査 Observation で通ります (`jp-100` は 356 件中 356 件、`jp-1000` は 6,999 件中 6,999 件)。この関門 (`clinosim eval --strict --only-axes jp_clins_lab_compliance`) は、CI で 300 人の JP コホートに対して走り (`.github/workflows/jp-clins-lab-compliance-gate.yml`)、`scripts/dataset_figures.py` が各 JP プリセットに対して走らせます (この集計では終了ステータス 0)。[データシート](datasheet.ja.md#前処理クリーニングラベル付け)を参照してください。数字はリリースのコミットで数え直します。

### 疫学スクリプト

`scripts/verify_medical_stats.py` は、ビルド済みのコホートを実世界の範囲と比べます。慢性疾患の有病率 (高血圧、糖尿病、COPD、喘息、CKD、冠動脈疾患、心不全、脂質異常症、肥満、喫煙、飲酒、うつ、不安、がん)、罹患率 (心筋梗塞、脳卒中、肺炎、敗血症、外傷)、死亡率、受診の内訳、年齢の中央値です。これは開発者用ツールで、`clinosim eval` の一部ではありません。範囲と出典はスクリプトに書かれています。例: US は NHANES、NHIS 2022、NSDUH、JP は厚生労働省 国民健康・栄養調査 (BMI は 2019 年、喫煙は 2024 年) と Osaki ら (Alcohol Alcohol 2016;51:465-73)。範囲の出典が記録されていない行には `[no recorded source]` と表示します。JP の外傷罹患率のように、ゼロや桁違いの値を検出するための健全性チェックとして書かれた範囲もあります (基準値ではありません)。人口あたりの率は、シミュレーションした住民数 (コホートに記録された人口 × 期間) で割ります。患者は受診のあった住民だけで高齢に偏るため、スクリプトは両方の値を表示します。全死亡率 (US と JP) は、住民の年齢構成に本プロジェクトの生命表を当てた値と比べ、US の外来受診は住民の成人の年齢構成に NAMCS 2019 の率を当てた値と比べます。死亡率の行は、実行ログ `simulator.log` にある全住民の死亡を数え、レコードに残る死亡を横に表示します。一度も受診しなかった住民はレコードを持たないため、その死亡はどの出力リソースにもありません。シード 42-46 (住民 1,000 人、2025-07-01 〜 2026-06-30) では、全死亡は US で生命表の 0.98 倍 (57 件、うち 3 件はレコードなし)、JP はシード 42-56 で 0.93 倍 (195 件、うち 27 件はレコードなし。シード 42-46 だけでは 0.76 倍) でした。レコードのない住民を含めずに、出力リソースから死亡率を求めないでください。外来受診の比較には、NAMCS が調査しない病院の外来部門が含まれていません。生成される外来受診はすべて、シミュレートする 1 病院の診療科に属し、診療所と病院外来の区別を持たないため、両方を表します。年齢別の外来部門の受診率は読める形で見つかりませんでした。2007 年の全年齢の率 1 人あたり年 0.30 回 ([NCHS Dataline](https://pmc.ncbi.nlm.nih.gov/articles/PMC3056046/)) を足すと、期待値は成人 1 人あたり年 3.58 回ではなく 3.88 回になり、生成値は 3.59 回 (0.93 倍、シード 42-46) です。`--multi` は複数シードを実行し、各行の平均と範囲を表示して、シード間の幅が基準の幅より広い行に `NOISE` を付けます。1,000 人のコホートでは心筋梗塞・脳卒中・死亡はシードあたり数件なので、これらの行は 1 シードでは読み取れません。

データ品質に関わるほかのチェックは、プロジェクトのテストで走ります。レコードの不変条件 (`tests/invariants`: 時間順序、参照)、決定性の確認 (`scripts/reproduce.sh`)、コード表のガードテストです。[テスト](../development/testing.ja.md)を参照してください。

## 確認されていないこと

- **疫学データではありません。** コホートは、シミュレートされた 1 つの病院の、受診する人の診療圏のコホートです。どのプリセットも実在の病院の記録と比較されておらず、上の公表統計を超える実データで生成器を学習・調整してもいません。
- **小さなプリセットは揺れが大きい。** 100 人プリセットは患者 38 人と 50 人、入院は `us-100` が 0 件、`jp-100` が 2 件です。1000 人プリセットは患者 521 人と 671 人、入院 23 件と 26 件、死亡 5 件と 3 件です (コミット `8bd762ed9`)。同じプリセットでもバージョンが違えば件数が違います。ここから率を推定しないでください。sepsis ベンチマークの陽性は、`us-1000` のビルドで 5 件、`jp-1000` のビルドで 1 件です。
- **疾患の範囲は「プロトコルの一覧」であって、裾野まで網羅していません。** 生成器には入院の疾患プロトコルが 36、救急・外来の病態が 47 あります。1000 人プリセットが届く入院プロトコルは、どちらも 12 です。
- **臨床的な現実性は、不変条件と出典を示したパラメータで確認しているのであって、全出力の臨床レビューではありません。** [臨床の方へ](../clinical/README.ja.md)は、臨床家が臨床内容をレビュー・修正する方法を説明しています。臨床家がレコードを読めば、不自然な点を見つけることがあります。そうした指摘は Issue として管理されています (下記)。
- **診断の誤りがほぼありません。** そのため、誤診への対処をモデルに学習させることはできません (2 つの 1000 人ビルドの 3,747 レコードに 1 件もありません)。
- **自由記述はすべてのプリセットでテンプレート文です。** 文法的に正しく構造化データと整合しますが、実際のノートより幅が狭く規則的です。
- **用語体系は部分集合です。** ビルドが出力するのは、生成器の疾患・オーダー・受診の定義が使うコードだけで、各コードシステムのごく一部です。ビルドの `catalog/codes-used.ndjson` に、そのビルドが使ったコードが並びます。
- **識別子と氏名は生成値です。** もっともらしい形をしていますが、現実世界の意味はありません。

## 既知の限界

既知のギャップは GitHub の Issue として、重大度 ([Issue の重大度](../development/issue-severity.ja.md)に尺度) と領域のラベル付きで管理されています。すぐ古くなる一覧のコピーではなく、次のフィルタをたどってください。

- [未解決の `data-quality` Issue](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Adata-quality)、[未解決の `bug` Issue](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Abug)、[`clinical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aclinical-coherence)、[`statistical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Astatistical-coherence)
- 重大度別の未解決 Issue: [`low`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Alow) (2026-12-21 時点で 25 件)、[`medium`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Amedium)、[`high`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Ahigh)、[`critical`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Acritical) (2026-12-21 時点でいずれも 0 件)

2026-12-21 時点の未解決の `data-quality`、`bug`、較正の Issue です (重大度はすべて `low`。重大度を持たない META の #4977 を除く)。データ利用者が気づく内容ごとに分けました。

- 出力の内容: [#4764](https://github.com/TomoOkuyama/clinosim/issues/4764) と [#4765](https://github.com/TomoOkuyama/clinosim/issues/4765) は、US と JP の出力にある網羅性・表示上のギャップをまとめたものです。[#4977](https://github.com/TomoOkuyama/clinosim/issues/4977) は、日本の電子カルテが記録しないコードシステムを持つ JP 出力の要素を扱います。[#4693](https://github.com/TomoOkuyama/clinosim/issues/4693) は、膝の注射の受診を `M17` ではなく `Z51.89` でコード化します。- 較正: [#5076](https://github.com/TomoOkuyama/clinosim/issues/5076) は、残っている残差 (JP の心筋梗塞罹患率が範囲を下回ること、出典のない範囲で判定している行) をまとめています。
- 抗菌薬のコース: [#4716](https://github.com/TomoOkuyama/clinosim/issues/4716) (COPD 増悪の静注セフトリアキソンが経口薬に切り替わらない)、[#4717](https://github.com/TomoOkuyama/clinosim/issues/4717) (経口への切り替えの数時間後に置かれたコースの増強が、切り替えと矛盾する)、[#4721](https://github.com/TomoOkuyama/clinosim/issues/4721) (悪化アーキタイプで始まった抗菌薬が退院まで続く)。
- 化学療法: [#4704](https://github.com/TomoOkuyama/clinosim/issues/4704) (サイクル数がサイクルだけをキーにしていて、疾患や年で分かれない)。
- コマンドラインとツール: [#4726](https://github.com/TomoOkuyama/clinosim/issues/4726) (`--seed` の範囲を検証しないので、派生する乱数列が重なりうる)、[#4767](https://github.com/TomoOkuyama/clinosim/issues/4767) と [#4709](https://github.com/TomoOkuyama/clinosim/issues/4709) (上の疫学スクリプトを参照)。

各リリースが何を直したかは[変更履歴](../development/changelog.ja.md)にあります。

## 関連ページ

- [データシート](datasheet.ja.md)、[データを使うときの手引き](using-the-data.ja.md)
- [評価](../eval.ja.md)、[評価ルール](../eval-rules.ja.md)、[予測ベンチマーク](../benchmarks.ja.md)
