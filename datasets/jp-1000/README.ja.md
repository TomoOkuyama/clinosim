# clinosim JP-1000

合成の日本病院 EHR データ: 診療圏人口 **1000** 人、**6 か月** (2026-01-01 〜 2026-06-30)。[clinosim](https://github.com/TomoOkuyama/clinosim) を seed 42 で実行して生成。パイプラインとモデルの開発向けの大きさ (患者数百〜千人、ビルドは約 2〜3 分) です。希少疾患や稀なイベントを扱うには足りません。

最初に読むもの: 共通の[データシート](../../docs/reference/datasheet.ja.md)、[データを使うときの手引き](../../docs/reference/using-the-data.ja.md) (正解データと観測データ、ラベル漏れ、分割、時刻、識別子、読み込みレシピ)、[検証と限界](../../docs/reference/validation-and-limitations.ja.md)。

日本向けの特徴:

- JP Core プロファイルがあるリソース種別 (Patient / Condition / Encounter / Observation / MedicationRequest / DiagnosticReport / Procedure / Practitioner など) に **JP Core FHIR プロファイル**を宣言。
- **JLAC10** 検査コードと **LOINC** の二重コーディング。プリセットは JP-CLINS パッケージを使ってビルドされ、検査 Observation は JP-CLINS CoreLabo コード体系の 17 桁 JLAC10 コード (JLAC10 が当てはまらない場合は JP-CLINS の未コード化コード)、JP-CLINS のローカルコード、LOINC を持ちます。パッケージを入れた環境のビルドに `clinosim eval -d` を実行すると、JP-CLINS 検査の軸はすべての検査 Observation で通ります (執筆時点で `jp-1000` は 11,642 件中 11,642 件)。[データシートの用語体系の版](../../docs/reference/datasheet.ja.md#用語体系の版)を参照してください。
- **YJ** 薬価基準コードと、厚生労働省の薬価基準収載品目リスト (無改変で同梱) の品名。リストに載らないワクチンの多くは、コードなしで名称のみを持ちます。
- 日本語の氏名・住所。漢字 (IDE) とカナ (SYL) の氏名を、姓 + 名の順で持ちます。
- FHIR `Coverage` に保険者番号 / 被保険者番号 (`--jp-insurance`。JP では既定でオン)。

## 想定する用途と対象外の用途

想定する用途: FHIR R4 や CIF を読むソフトウェアのスモークテスト、結合テスト、デモ。パイプラインとモデルコードの開発。教育。手法の試作 ([データを使うときの手引き](../../docs/reference/using-the-data.ja.md#ラベル漏れと循環)の循環に注意)。

対象外: 臨床・診断・治療・ケアのいかなる判断。実在の集団での疾患や転帰の頻度の推定。モデルの性能を臨床的価値の根拠として報告すること。モデルや医療システムの公平性の監査。出力は**臨床用途を意図していません**。

## 内容

ビルドが書き出すディレクトリです (フォルダ `jp-1000/` が書き出されます)。

```
jp-1000/
├── cif/                       hospital.json, metadata.json, structural/patients/*.json,
│                              narratives/{current_version.txt, template/}
├── fhir_r4/                   manifest.json, _generator_metadata.json, 28 個の *.ndjson
├── summary/cohort-summary.json
├── catalog/codes-used.ndjson
├── THIRD_PARTY_NOTICES.txt    出力が使う用語体系の帰属表示
├── _cache_manifest.json
└── simulator.log
```

`fhir_r4/` は FHIR R4 Bulk Data Access に沿います (リソース種別ごとに 1 つの NDJSON): AllergyIntolerance, CareTeam, ClinicalImpression, Composition, Condition, Coverage, Device, DeviceUseStatement, DiagnosticReport, DocumentReference, Encounter, Endpoint, FamilyMemberHistory, ImagingStudy, Immunization, Location, MedicationAdministration, MedicationRequest, MedicationStatement, Observation, Organization, Patient, Practitioner, PractitionerRole, Procedure, RelatedPerson, ServiceRequest, Specimen。ファイルの組はコホートが生んだものなので、決め打ちせずディレクトリを一覧してください。`summary/cohort-summary.json` に、このビルドの患者数・病態・受診の集計があります。

## 構成

コミット `8bd762ed9` (v0.8.0 のリリース候補) で `clinosim dataset build jp-1000` が作ったビルドの値です。数字はリリースのコミットで数え直して確かめます。件数はバージョンで変わるので、使うバージョンで数え直してください。

| | |
|---|---:|
| 出力の患者数 (診療圏人口 1000) | 521 (女 276, 男 245) |
| CIF レコード (受診エピソード) | 2,050 |
| 受診: 外来 / 救急 / 入院 | 1,967 / 74 / 26 |
| 入院 | 26 件 (退院済み 24 件、平均在院 14.89 日) |
| `clinosim eval -d` の総合スコア | 93.8 (PASS) |
| 死亡 (全体 / 院内) | 3 / 1 |
| FHIR `Patient` / `Encounter` / `Condition` | 521 / 2,093 / 1,566 |
| FHIR `Observation` / `MedicationRequest` / `DiagnosticReport` | 42,564 / 4,404 / 5,658 |
| narrative 文書 | 3,801 |
| 展開後の FHIR ファイル | 171 MB |

**narrative。** テンプレート narrative のみ (日本語) で、LLM が書いた文章は含みません。`cif/narratives/current_version.txt` は `template` で、narrative の `manifest.json` は `"generator": "template"` です。

## 既知の限界

- 期間内に 1 件でもレコードがある人だけが書き出されるため、患者数は人口より少なく、受診する人に偏ります。
- 入院と死亡が少ない (上の表) ため、稀な転帰は調べられません。
- **疾患の範囲。** このビルドの入院 26 件がカバーするのは、36 の入院疾患プロトコルのうち 12 です。疾患一覧の希少な側までは届きません。
- 記録された診断はほぼすべてのレコードで生成器の真値と一致し、診断の誤りはモデル化されていません。
- 2026-06-30 時点でまだ入院中の患者に退院はありません (FHIR では `period.end` がありません)。
- 疫学データではありません。[検証と限界](../../docs/reference/validation-and-limitations.ja.md)を参照してください。

## ビルドのパラメータ

| 項目 | 値 |
|---|---|
| 国 | JP |
| 人口 | 1000 |
| Seed | 42 |
| 開始日 | 2026-01-01 |
| 終了日 | 2026-06-30 |
| 形式 | FHIR R4 Bulk NDJSON(JP Core プロファイル付き) |

## ビルド方法

```bash
pip install clinosim
clinosim dataset build jp-1000 --output ./jp-1000      # 開発機で約 2〜3 分。ディレクトリが既にあれば上書き
```

同じバージョンと同じオプションなら、時刻まわりのメタデータファイル (`fhir_r4/manifest.json`、`fhir_r4/_generator_metadata.json`、`cif/metadata.json`、narrative の `manifest.json`) を除いて同じデータになります。[再現性](../../docs/development/reproducibility.ja.md)を参照してください。リリースにデータセットのファイルは添付されません。`clinosim terminology fetch --country jp` で用語を取得してから `clinosim dataset build jp-1000` で作ってください。

JP プリセットには、同梱されていない日本の用語体系 (JP-CLINS・JP Core・JP-eCheckup・jpfhir-terminology の各パッケージ、厚生労働省の ICD-10 日本語名、医科診療行為マスター) が必要です。一度だけ取得してください ([用語体系の取得と更新](../../docs/getting-started/terminologies.ja.md))。

```bash
clinosim terminology fetch --country jp
```

パッケージが無いと、ビルドはこのコマンドを示すエラーで止まります。

## データに含まれる用語体系

出力には、第三者の用語体系のコードと表示名が含まれます: 厚生労働省の日本語名を持つ ICD-10、JLAC10 (日本臨床検査医学会)、YJ コードと品名 (厚生労働省の薬価基準収載品目リスト)、MEDIS-DC 標準病名マスターの病名管理番号、医科診療行為マスターの診療行為コード、JP Core・JP-CLINS・jpfhir-terminology のコードシステム、LOINC、SNOMED CT、CVX、HL7 の用語コードシステム、DICOM、JIS X 0401 都道府県コード。MIT ライセンスが覆うのは clinosim 自身のコードとデータで、用語体系の内容は各所有者に帰属します。所有者、版、利用条件を示す各所有者のページは [`NOTICE`](../../NOTICE) と [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) にあります。このデータセットを利用・保存・再配布する人は、それらのコードと文言について必要なライセンスを自分で確認する責任を負います。この注記はデータについての事実を述べるもので、法的助言ではありません。

## ライセンス

MIT ライセンスが覆うのは clinosim 自身のコードとデータです (第三者の用語体系の内容については[データに含まれる用語体系](#データに含まれる用語体系)を参照)。このデータセットは完全に**合成**で、実患者データ、PHI、PII は含みません。**臨床用途ではありません。**

## 引用

作成した clinosim のリリースを、リポジトリ直下の [`CITATION.cff`](../../CITATION.cff) に従って引用し、プリセット名と clinosim のバージョンを併記してください。
