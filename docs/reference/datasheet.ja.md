# clinosim データセットプリセットのデータシート

`us-100`、`us-1000`、`jp-100`、`jp-1000` の 4 つの名前付きプリセットのデータシートです。データシートの流れに沿って、動機、構成、収集過程、前処理、用途、既知の限界、配布、保守の順に書いています。4 つの[データセットカード](datasets.ja.md)が共有し、各カードはそのプリセット固有の事柄を足します。安全な使い方は[データを使うときの手引き](using-the-data.ja.md)、何に対して確認されているかは[検証と限界](validation-and-limitations.ja.md)を読んでください。

以下の数字はすべて、コミット `e4815954c` (開発中の clinosim 0.7.5) で `clinosim dataset build` を使って 4 つのプリセットを作ったビルドから、`scripts/dataset_figures.py` で数えました。このスクリプトは各プリセットをビルドして、このページの数字をすべて出力します。数字はリリースのたびにリリースのコミットで数え直して確かめるので、これより後のバージョンで得られる値と違うことがあります。プリセットが固定するのはオプションであって内容ではありません。内容は clinosim のバージョンで変わります。使うバージョンで数え直してください。どのビルドにも、そのための `summary/cohort-summary.json` が書き出されます。

## 動機

**なぜ作られたか。** 実患者データを使わずに、ソフトウェアやモデルを現実的なデータで動かせるようにするためです。clinosim は仮想の人口を前進シミュレーションして合成の病院記録を生成します。各患者は隠れた生理状態を持ち、検査・バイタル・投薬・診断はその状態から導かれます。プロジェクトが挙げる主な用途は、医療 AI・ML の学習・テストデータ、EHR システムのテストと QA、臨床研究の手法開発、教育用の症例データです ([README](../../README.ja.md))。プリセットは、その出力から切り出した小さく、名前が付いた、再現可能な断片です。

**誰が作ったか。** clinosim は独立した個人プロジェクトで、MIT ライセンスで公開されており、特定の企業・組織の公式製品ではありません ([ホーム](../index.ja.md)の免責を参照)。メンテナとコントリビュータはリポジトリに記載されています。

## 構成

**インスタンスは何か。** 1 つのプリセットは、CIF (clinosim の中間形式。受診エピソードごとに 1 つの JSON レコード)、FHIR R4 エクスポート (リソース種別ごとに 1 つの NDJSON)、テンプレート narrative の文書、コホートサマリ、使用コードのカタログを含むディレクトリです。`us-100` のビルドは次のディレクトリとファイルを持ちます。

```
us-100/
├── cif/                      hospital.json, metadata.json, structural/patients/*.json,
│                             narratives/{current_version.txt, template/}
├── fhir_r4/                  manifest.json、_generator_metadata.json と 31 個の NDJSON:
│                             AllergyIntolerance, CarePlan, CareTeam, ClinicalImpression, Composition,
│                             Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport,
│                             DocumentReference, Encounter, Endpoint, FamilyMemberHistory, Goal,
│                             ImagingStudy, Immunization, Location, MedicationAdministration,
│                             MedicationDispense, MedicationRequest, Observation, Organization,
│                             Patient, Practitioner, PractitionerRole, Procedure, Provenance,
│                             RelatedPerson, ServiceRequest, Specimen
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── THIRD_PARTY_NOTICES.txt   出力が使う用語体系の帰属表示
├── _cache_manifest.json
└── simulator.log
```

`jp-100`、`jp-1000`、`us-1000` も同じ構成です。ただし JP のプリセットには `CarePlan`、`Goal`、`MedicationDispense`、`Provenance` のファイルがありません (US のビルドは書き出します)。`MedicationStatement.ndjson` は、コホートにそのリソースがあるときだけ現れます (2 つの 1000 人ビルドにはあります)。`QuestionnaireResponse.ndjson` は `us-1000` のビルドに現れます。ビルドが持つ NDJSON は `us-100` が 31 個、`us-1000` が 33 個、`jp-100` が 27 個、`jp-1000` が 28 個です。NDJSON の組はコホートが生んだものなので、決め打ちせずディレクトリを一覧してください。

**インスタンスはいくつか。** プリセット名は人口 (サンプルされる診療圏の大きさ) を表します。出力に入るのは期間内に 1 件でもレコードがある人だけなので、患者数はそれより少なくなります。

| | `us-100` | `jp-100` | `us-1000` | `jp-1000` |
|---|---:|---:|---:|---:|
| 期間 | 2026-01-01〜2026-03-31 | 2026-01-01〜2026-03-31 | 2026-01-01〜2026-06-30 | 2026-01-01〜2026-06-30 |
| 出力の患者数 | 58 (女 32、男 26) | 47 (女 24、男 23) | 680 (女 351、男 329) | 593 (女 331、男 262) |
| CIF レコード (受診エピソード) | 119 | 88 | 2,519 | 2,268 |
| 受診: 外来 / 救急 / 入院 | 108 / 9 / 2 | 86 / 3 / 2 | 2,336 / 189 / 28 | 2,173 / 74 / 38 |
| 退院済みの入院、平均在院日数 | 2 件中 1 件、3.71 日 | 2 件中 2 件、11.81 日 | 28 件中 28 件、5.66 日 | 38 件中 36 件、16.43 日 |
| 死亡 (全体、院内) | 0、0 | 0、0 | 4、3 | 5、0 |
| FHIR `Patient` | 58 | 47 | 680 | 593 |
| FHIR `Encounter` | 121 | 93 | 2,580 | 2,323 |
| FHIR `Condition` | 191 | 158 | 2,085 | 2,098 |
| FHIR `Observation` | 1,946 | 2,466 | 43,505 | 62,018 |
| FHIR `MedicationRequest` | 323 | 256 | 5,924 | 5,911 |
| FHIR `DiagnosticReport` | 234 | 321 | 6,677 | 8,505 |
| narrative 文書 (テンプレート) | 158 (英語) | 203 (日本語) | 3,473 (英語) | 5,008 (日本語) |
| FHIR ファイル (展開後) | 12.8 MB | 10.6 MB | 256 MB | 248 MB |

同じプリセットの件数もバージョンで動きます。修正や新しいモデルによって、同じシードでも生まれる人や出来事が変わるためです。100 人のプリセットはスモークテスト用の素材であり、率を推定する標本ではありません。FHIR の `Encounter` 数は CIF のレコード数を上回ることがあります (例: 救急外来経由の入院では、救急の部分が独立した `Encounter` になります。`us-100` は救急の CIF レコードが 9 件で、`EMER` の受診が 11 件です)。

**インスタンスは何を含むか。** 人口統計、受診 (外来・救急・入院)、診断、検査結果とバイタル、投薬オーダーと投与、処置、画像検査、予防接種、アレルギー、家族歴、保険、病院のスタッフと場所、臨床文書 (入院時記録、経過記録、退院サマリ、外来記録、看護記録) です。生成器には入院用の疾患プロトコルが 36、救急・外来の病態が 47 あります (`clinosim list-diseases`)。慢性疾患とがんは患者の状態としてモデル化されます。`us-1000` のビルドの入院 (28 件) は 36 の入院プロトコルのうち 16 を、`jp-1000` のビルドの入院 (38 件) は 16 をカバーします。プリセットは疾患一覧の希少な側までは届きません。

**ラベルや目的変数はあるか。** ラベルは付いていません。CIF には生成器の隠れた真値 (`condition_event.ground_truth_diseases` と生理状態) があり、ラベルに使えますが、FHIR エクスポートにはありません。[正解データと観測データ](using-the-data.ja.md#正解データ-ground-truth-と観測データ)を参照してください。

**欠けている情報はあるか。** あります。設計上のものです。終了日に退院していない入院には退院がなく、終了日より後になる結果は出力されず、期間内にレコードが無い人は含まれません。[時刻の扱い](using-the-data.ja.md#時刻の扱い)を参照してください。

**実在の人物を含むか。** 含みません。すべてのレコードは生成されたものです。clinosim は実患者データ、PHI、PII を取り込まず、参照も再現もしません。識別子の形をした値 (診療録番号、US の地域番号 900〜999 の SSN 形式の番号、氏名、住所、電話番号) も生成されたものです。[識別子 (ID)](using-the-data.ja.md#識別子-id)を参照してください。

**narrative の種類と言語。** 4 つのプリセットはすべて**テンプレート** narrative (Python のテンプレートが作る決定的な文章。narrative の `manifest.json` は `"generator": "template"`) です。`us-100` と `us-1000` は英語、`jp-100` と `jp-1000` は日本語です。LLM が書いた文章を含むプリセットはありません。[narrative の出どころ](using-the-data.ja.md#narrative-の出どころ)を参照してください。

## 収集過程

**どう生成したか。** `clinosim dataset build <name>` で、これは `clinosim simulate --country <US|JP> --population <N> --seed 42 --start <日付> --end <日付> --format fhir` を `datasets/<name>/spec.yaml` のオプションで呼ぶ薄いラッパーです。パイプラインは、国の人口統計ファイルから人口をサンプルし、慢性疾患と急性イベントのモデルで各人の年月をシミュレートし、受診 (救急・外来、または日次ループを持つ入院) があればその受診を実行し、隠れた状態からオーダー・結果・文書を導き、CIF を FHIR に出力します。解説は[データ生成のウォークスルー](../design-guides/data-generation-walkthrough.ja.md)にあります。パラメータ (有病率、罹患率、基準範囲、レジメン、コード表) は出典付きの YAML です。[検証と限界](validation-and-limitations.ja.md#パラメータの出どころ)を参照してください。

**ビルドは決定的か。** 同じバージョンと同じオプション (seed 42 と spec の日付) なら同じデータです。[決定性](using-the-data.ja.md#決定性-同じデータとは何か)を参照してください。

**対象期間は。** シミュレートされる期間は、`-100` プリセットが 3 か月、`-1000` プリセットが 6 か月で、2026-01-01 に始まります。日付はシミュレート上の日付であり、収集日ではありません。生成器は実在のどの期間も観測していません。

**倫理審査や同意は。** 該当しません。人を対象とする情報も実記録も使っていません。

## 前処理、クリーニング、ラベル付け

整える元の生データがないので、クリーニングはありません。FHIR エクスポートは出力モジュールが CIF から導いたもので、JP の出力は JP Core プロファイルに従います。JP プリセットは **JP-CLINS パッケージを使って**ビルドされます (`clinosim terminology fetch --country jp` で取得します)。そのため JP の検査 Observation は、JP-CLINS CoreLabo コード体系の 17 桁 JLAC10 コード (JLAC10 が当てはまらない場合は JP-CLINS の未コード化コード) と、JP-CLINS のローカルコード、LOINC を持ちます。パッケージを使って作った `jp-100` に `clinosim eval -d` を実行すると、JP-CLINS 検査の軸は検査 Observation 425 件中 425 件で通ります (`jp-1000` のビルドは 11,642 件中 11,642 件。コミット `e4815954c` で確認)。[評価](../eval.ja.md)と [JP-CLINS](../jp-clins.ja.md)を参照してください。

## 用途

**想定する用途。**

- FHIR R4 や CIF を読むソフトウェア (ローダー、FHIR サーバー、ETL、分析パイプライン) のスモークテスト、結合テスト、デモ。
- 実データが手に入る前の、データパイプラインとモデルコードの開発とデバッグ。
- EHR の構造と FHIR の教育・チュートリアル。
- 研究手法の試作。ただし[ラベル漏れと循環](using-the-data.ja.md#ラベル漏れと循環)の警告に従うこと。

**対象外の用途。**

- 臨床・診断・治療・ケアのいかなる判断。出力は臨床用途を意図していません。
- 実在の集団における疾患・転帰・治療の頻度の推定。プリセットは疫学データではありません。
- モデルの性能を臨床的価値の根拠として報告すること。検査値は診断と同じ状態から生成されるため、データ上の性能は生成器の規則に対する性能です。
- モデルや医療システムの公平性の監査。人口統計の属性はロケールの表に従います。実際の医療における格差についてデータは何も主張しません。
- プリセットで希少疾患や稀なイベントを調べること。上の件数を参照してください。

## 既知の限界とバイアス

較正の出典を含む全体は[検証と限界](validation-and-limitations.ja.md)にあります。要点は次のとおりです。

- **受診による偏り。** サンプルされる人口は国勢調査に従いますが、出力される患者は受診した人です。そのためコホートは設計上、国勢調査より高齢で病気がちです (ロケールファイルは、目標を病院の診療圏としています)。
- **1 プリセットにつきシミュレートされた病院は 1 つ** (病院規模 `medium`)。固有のスタッフ名簿と場所を持ちます。
- **件数が少ない。** 1000 人プリセットでも入院は 28〜38 件、死亡は 4〜5 件です。100 人プリセットはどちらも入院 2 件です (コミット `e4815954c` の件数)。
- **診断の誤りがほぼ無い。** 2 つの 1000 人ビルドの 4,787 レコードのうち、記録された診断が生成器の真値と異なるのは 1 件だけです。
- **テンプレート文。** narrative はテンプレートで生成され、構造化データと構造上一致するため、テキストモデルの学習で実際の臨床文章の代わりにはなりません。
- **未解決の既知の問題。** データ品質の既知のギャップは GitHub の Issue で管理しています。リンクは[検証と限界](validation-and-limitations.ja.md#既知の限界)にあります。

## 配布

**どう配布するか。** データはファイルとして配布しません。リリースに添付されるのは Python パッケージ (sdist と wheel) だけです。プリセットには、他の組織が権利を持ち clinosim が同梱しないコードと表示名が入るため、利用者が `clinosim terminology fetch --country us|jp` のあとに `clinosim dataset build <name> --output <dir>` で自分で生成します。内容の所有者がライセンスを求める場合は、その下で使ってください (`--output` が既にあれば上書きされます)。ビルドはプリセット名のディレクトリを 1 つ書き出します。

**ライセンス。** MIT ライセンスが覆うのは clinosim 自身のコードとデータです (`LICENSE` を参照)。

**第三者の用語体系。** 出力には、所有者に帰属する第三者の用語体系のコードと表示名が含まれます。MIT ライセンスはそれらには及びません。出力に現れる用語体系は次のとおりです。

- US プリセット: ICD-10-CM (CDC / NCHS)、LOINC (Regenstrief Institute)、SNOMED CT (SNOMED International。表示名は Global Patient Set から)、RxNorm (米国国立医学図書館)、CPT (米国医師会)、CVX (CDC)、HL7 の用語コードシステム、DICOM (NEMA)、CDC の人種・民族コード (OMB 区分)。
- JP プリセット: 厚生労働省の日本語名を持つ ICD-10 (WHO ICD-10)、JLAC10 (日本臨床検査医学会)、YJ 薬価基準コードと販売名 (MEDIS-DC 医薬品HOTコードマスター、厚生労働省の薬価基準収載品目リスト)、MEDIS-DC 標準病名マスターの病名管理番号、医科診療行為マスターの診療行為コード (社会保険診療報酬支払基金)、JP Core・JP-CLINS・jpfhir-terminology のコードシステム、LOINC、SNOMED CT、CVX、HL7 の用語コードシステム、DICOM、JIS X 0401 都道府県コード。

各用語体系の所有者、版、clinosim でそれを収めているファイルは [`NOTICE`](../../NOTICE) と [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) にあります。各所有者のページが、その内容の利用条件を示します。データセットを利用・保存・再配布する人は、それらのコードと文言について必要なライセンスを自分で確認する責任を負います。この注記はデータについての事実を述べるもので、法的助言ではありません。

**引用。** 作成した clinosim のリリースを引用してください。引用文はリポジトリ直下の `CITATION.cff` にあります。

## 用語体系の版

プリセットは、`clinosim/codes/sources.yaml` (manifest) が名指しする版でビルドされます。インストールしたバージョンについて同じ一覧を `clinosim terminology status` が表示します。この表とインストールした版が食い違うときは、そちらが基準です。この表はコミット `e4815954c` の manifest から読みました。

| プリセット | 用語体系 | 版 |
|---|---|---|
| US | ICD-10-CM (CDC / NCHS) | FY2027 |
| US | RxNorm | 2026-12-07 |
| US | CPT | 2024 |
| US | CVX | 2026-09-10 |
| US | OMB 人種・民族区分 | 2024 |
| US | SNOMED CT Global Patient Set | 20260101 |
| JP | 厚生労働省の日本語名を持つ ICD-10 | 2013 |
| JP | YJ 薬価基準収載品目リスト (厚生労働省) | 2026-06-12 |
| JP | MEDIS-DC 医薬品HOTコードマスター | 2026-10-31 |
| JP | MEDIS-DC 標準病名マスター | 5.18 の一部 (clinosim が出力する病名) |
| JP | 医科診療行為マスター (社会保険診療報酬支払基金) | 2026-10-13 |
| JP | JP-CLINS (取得して使用) | 1.13.0 |
| JP | jpfhir-terminology (取得して使用。17 桁 JLAC10 のコード体系を含む) | 2.2608.0 |
| JP | JP Core (取得して使用) | 1.2.0 |
| JP | JP-eCheckup (取得して使用) | 1.7.0 |
| JP | JIS X 0401 都道府県コード | 2010 |
| US と JP | LOINC | 2.83 |
| US と JP | HL7 Terminology (THO) | 7.5.0 |
| US と JP | WHO ICD-10 | 2019 |
| US と JP | UCUM | 2.1 |

US の SNOMED CT の表示名は Global Patient Set から取ります。SNOMED CT のライセンスを持つ利用者は自分のリリースを導入でき、ビルドは使った版を `THIRD_PARTY_NOTICES.txt` に記録します。

取得して使うパッケージの入手方法と新しい版への移り方は[用語体系の取得と更新](../getting-started/terminologies.ja.md)にあります。JP の 4 つのパッケージ (JP-CLINS、jpfhir-terminology、JP Core、JP-eCheckup) は、clinosim にもデータセットにも再配布していません。

## 保守

**誰が保守するか。** GitHub リポジトリを通じて clinosim のメンテナです。問題は Issue で報告してください。重大度の尺度は [Issue の重大度](../development/issue-severity.ja.md)にあります。

**更新されるか。** プリセットはファイルとして配布しません。リリース間で上のオプションが作るデータが変わることがあるため ([リリース番号がデータに意味すること](../getting-started/versioning.ja.md#リリース番号がデータに意味すること)参照)、タグを固定してください。

**どのバージョンか確かめるには。** `cif/metadata.json` (`clinosim_version`、あれば `cif_schema_version`) と `fhir_r4/_generator_metadata.json` (バージョン、git コミット) を見ます。`_generator_metadata.json` はコミットを `git.commit` と `git.dirty` に記録します。`"dirty": true` は、ビルド時の作業ツリーにコミットされていない変更があったことを意味するので、バージョンだけではコードを特定できません。
