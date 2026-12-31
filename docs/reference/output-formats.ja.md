# 出力形式

### CIF (Clinosim Intermediate Format)

```
output/cif/
├── metadata.json                             # 生成情報、snapshot_date、total_patients、total_records、summary/ と catalog/ へのポインタ
├── hospital.json                             # スタッフ roster + 病院設定
├── structural/                               # Stage 1 出力 (immutable)
│   └── patients/
│       └── ENC-POP-<person-6d>-<enc-12d>.json # encounter ごとに 1 ファイル (6 桁 person + 12 桁 encounter)
└── narratives/                               # Stage 2 出力 (再実行可能)
    ├── current_version.txt                   # 最新 version id へのポインタ
    ├── <version_id>/
    │   ├── manifest.json                     # LLM config、model、コストレポート、count
    │   └── documents/
    │       └── ENC-POP-<person-6d>-<enc-12d>/
    │           ├── doc-<encounter_id>-01.json        # 文書ごとに 1 ファイル、順に連番
    │           ├── doc-<encounter_id>-02-day.json    # 看護勤務帯記録は -day / -evening / -night 付き
    │           └── doc-<encounter_id>-03-pn.json     # 処置記録は -pn 付き
    └── <another_version_id>/                 # 複数 version が共存可能
        └── ...
```

- `metadata.json` は `total_patients` (患者の異なり数) と `total_records` (`structural/patients/` のファイル数。患者は encounter episode ごとに 1 ファイルを持つため `total_patients <= total_records`) を持つ。ポインタ `cohort_summary` ([コホートサマリー](#コホートサマリー)) と、FHIR export 後は `used_codes_catalog` も持つ。レコード数を数えていた旧フィールド `total_patients_generated` は削除した。
- `structural/` はシミュレーションの **immutable な中間形式**。全
  structural FHIR/CSV リソースはこれから派生。
- `narratives/<version>/documents/` は **narrative レイヤ** — 臨床
  文書ごとに 1 JSON (文書型はファイル名にもファイル内にも無く、structural レコード内の同じ
  `document_id` の文書 stub (`clinosim/types/clinical.py` の `ClinicalDocument`) の `task_type`)。
  各ファイルは `document_id`、`encounter_id` と `narrative` オブジェクトを持つ: セクション本文 (`sections`) または
  プレーンテキスト (`text`)、それを書いた `generator` (`template`、`llm`、`template_fallback`)、`generator_metadata`、
  `generated_at`、`facts_used` ([臨床文書](../clinical_documents.ja.md#provenance) 参照)。文書の LOINC code など FHIR の
  項目は、エクスポート時にその stub から取る。
- 複数 narrative version が共存可能: 例 `template_v1`、
  `ollama_en_v1`、`bedrock_sonnet_en_v1` — 全て同じ structural CIF
  から生成。

#### CIF メタデータ

`cif/metadata.json` には `clinosim_version`、`cif_schema_version`、`generation_datetime`、`random_seed`、`country`、`hospital_scale`、`simulation_period_start`、`simulation_period_end`、`snapshot_date`、`total_patients`、`total_records`、`llm_mode` と、ポインタの `cohort_summary`、`used_codes_catalog` が入ります (データクラスは `clinosim/types/output.py` の `CIFMetadata`)。

`cif_schema_version` は整数 (現行ツリーでは `4`) で、CIF ファイルがどの形のレコードを持つかを表します。`clinosim_version` とは独立で、前の形を想定して書かれた読み手がファイルを読み違える変更 (フィールドの削除・改名・意味の変更) のときだけ変わります。任意フィールドの追加では変わりません。このキーが導入される前に書かれたデータセットには `cif_schema_version` がありません。キーが無いときは「不明」として読んでください (v0.7.5 のデータセット tarball にはありません)。規則とガードテストは `clinosim/modules/output/SPEC.md` の「CIF schema version」にあります。

#### CIF レコードのフィールド

`structural/patients/` の各ファイルは 1 つの `CIFPatientRecord` (1 人の患者の 1 つの受診エピソード) です。現行ツリーが書くトップレベルのフィールドは次のとおりです。

| フィールド | 内容 | 層 |
|---|---|---|
| `patient` | 人口統計、住所、連絡先、本人確認と保険加入、慢性疾患、アレルギー、現在・ベースラインの薬、喫煙・飲酒、`household_id`、`longitudinal_history`。ほかに `physiological_profile` と `baseline_vitals` | 観測側。ただし `physiological_profile` と各慢性疾患の `severity_score` は隠れた値 |
| `encounters` | 受診 ID、エピソード ID、種別 (`outpatient`、`emergency`、`inpatient`)、状態、診療科、スタッフ ID、入退院時刻、病棟・ベッド、トリアージ情報、退院先、重症度、臨床経過のアーキタイプ | 観測側 |
| `orders`、`lab_results`、`vital_signs`、`microbiology` | オーダーとその結果、バイタルサインの組、培養結果 | 観測側 |
| `medication_administrations`、`intake_output_records`、`adl_assessments`、`nursing_risk_assessments`、`procedures`、`rehab_sessions` | 入院中のケア記録 | 観測側 |
| `documents` | 臨床文書のスタブ。本文は `narratives/` にある | 観測側 |
| `immunizations`、`family_history`、`home_medications_at_admission`、`discharge_prescription`、`code_status`、`care_level` | 既往・履歴と退院時のデータ | 観測側 |
| `clinical_diagnosis` | `admission_diagnosis_code`、`discharge_diagnosis_code`、`working_diagnoses`、副傷病名・外因コード | 観測側 |
| `clinical_diagnosis.diagnosis_correct`、`missed_diagnoses`、`overcalled_diagnoses` | 記録された診断が真の疾患と一致するか | 隠れた値 |
| `condition_event` | `condition_type`、`ground_truth_diseases`、`symptom_pattern`、`state_impacts`、`presenting_symptoms`、受診種別 | 隠れた真値 |
| `physiological_states` | 隠れた生理状態の時系列 (入院レコード) | 隠れた真値 |
| `icu_transferred`、`icu_transferred_day`、`icu_discharge_day`、`airway_declined`、`deceased`、`death_day`、`is_readmission`、`prior_encounter_id`、`readmission_number` | 入院の経過 | 観測側 |
| `complications_occurred`、`extensions` | 入院中の合併症。オプトインのモジュールデータ (`device`、`clinical_impressions`) | 観測側 |

「隠れた値」は検証とデバッグ用で、FHIR には出力されません。使い方とリーク (ラベル漏れ) の注意点は [データを使うときの手引き](using-the-data.ja.md#正解データ-ground-truth-と観測データ) を参照してください。

### FHIR R4 — Bulk Data Export NDJSON 形式

[HL7 FHIR Bulk Data Access](https://hl7.org/fhir/uv/bulkdata/) 準拠:

```
output/fhir_r4/
├── manifest.json                    # Bulk Data manifest (transactionTime、output[])
├── Patient.ndjson                   # 1 患者 1 行
├── Encounter.ndjson                 # 1 encounter 1 行
├── Observation.ndjson               # labs + vitals + AVPU + O2 + microbiology + nursing scores
│                                    #   (NEWS2/GCS/Braden/Morse) + social history (occupation、
│                                    #   smoking、alcohol、JP 要介護度) + code status (LOINC/SNOMED)
├── ServiceRequest.ndjson            # Lab オーダー (panel-aware: CBC/BMP/LFT 等ごとに 1 SR; stand-alone オーダーは各 1 SR)
│                                    # + 画像オーダー (imaging Order ごとに 1 SR、SNOMED 363679005 + v2-0074 RAD)
├── ImagingStudy.ndjson              # 放射線検査 (urn:dicom:uid、DCM modality、multi-series)
├── Endpoint.ndjson                  # ImagingStudy ごとに WADO-RS URL プレースホルダ (将来 PACS / 画像生成 AI 統合)
├── DiagnosticReport.ndjson          # Lab panel レポート (CBC/BMP/LFT/Lipid/Coag/UA/ABG、LOINC) + microbiology culture レポート (+ Specimen)
│                                    # + 放射線レポート (findings + impression を text.div に、conclusion)
├── Specimen.ndjson                  # Culture 検体 (blood/urine/sputum/wound)
├── Condition.ndjson                 # Encounter dx + chronic conditions + HAI (CLABSI/CAUTI/VAP) (ICD-10-CM / ICD-10 / SNOMED dual)
├── FamilyMemberHistory.ndjson       # 一親等家族疾患歴 (v3-RoleCode + ICD)
├── Immunization.ndjson              # 成人ワクチン歴 (CVX; US/JP スケジュール)
├── Device.ndjson                    # ICU デバイスレコード (CVC / indwelling catheter / ventilator; SNOMED CT)
├── DeviceUseStatement.ndjson        # デバイス使用期間 (配置 → 抜去; ICU 入院 encounter ごと)
├── MedicationRequest.ndjson         # 処方 (RxNorm / YJ)
├── MedicationAdministration.ndjson  # MAR 記録
├── Procedure.ndjson                 # 手術 + ベッドサイド手技 (CPT / K-code + SNOMED CT メタデータ)
├── DocumentReference.ndjson         # 臨床文書 (narrative version 指定時のみ)
├── Composition.ndjson               # セクション付き臨床文書 (format が `composition` の文書。H&P、退院・看護サマリー、外来 SOAP、ED note 等)
├── ClinicalImpression.ndjson        # 医師の臨床評価 (CIF の `clinical_impressions` record ごとに 1 件)
├── CareTeam.ndjson                  # encounter ごとに 1 件 (主治医 + 担当看護師)
├── Goal.ndjson                      # US のみ: 慢性疾患の治療目標 (HbA1c・血圧・LDL。US Core Goal)。患者と目標ごとに 1 件
├── CarePlan.ndjson                  # US のみ: 慢性疾患の受診・退院ごとの評価と計画 (US Core CarePlan)
├── QuestionnaireResponse.ndjson     # US のみ: 健診・ウェルネス受診で記入するスクリーニング票 (社会的ニーズ・PHQ-9・運動。US Core QuestionnaireResponse)。回答の Observation は `derivedFrom` で戻る
├── AllergyIntolerance.ndjson        # 患者レベル (重複排除済み)
├── Coverage.ndjson                  # 保険加入 (US は payor; JP は JP Core 被保険者番号/記号/番号/枝番)
├── MedicationDispense.ndjson        # US のみ (US Core 9.0.0 us-core-medicationdispense): 持ち帰り処方の薬局での調剤 (初回調剤と再調剤、または未受取)。更新された MedicationRequest には患者申告の服薬状況 extension が付く
├── Provenance.ndjson                # US のみ (US Core 9.0.0 us-core-provenance): 臨床記録の作成者・作成者の役割・作成時刻・作成者の組織。記録行為 1 回につき 1 件、対象は参照で指す
├── Practitioner.ndjson              # 医師、看護師、技師
├── PractitionerRole.ndjson          # 専門科 + organization + 病棟位置
├── Organization.ndjson              # 病院 + 診療科 + 保険者 (保険者、JP)
└── Location.ndjson                  # 病棟 + ベッド + 手術室
```

各行 = 1 FHIR リソース。`Resource.id` は全 resource type 横断で一意。
Reference integrity を維持。

全ての export は `fhir_r4/` の隣 (内側ではない) に `output/catalog/codes-used.ndjson` も書き ([使用コードカタログ](#使用コードカタログ) 参照)、全てのシミュレーションは `output/summary/cohort-summary.json` を書く ([コホートサマリー](#コホートサマリー) 参照)。

`DocumentReference.ndjson` は `--narrative-version` が version
ディレクトリに解決される時 (default: `current`、Stage 1 の
`TemplateNarrativePass` が維持する `current_version.txt` ポインタ
経由) に emit される。narrative version が存在しないときは残りの
リソース型は通常通り生成。`Coverage.ndjson` (+ 保険者
`Organization`) は US では常に、JP では保険有効時に emit
(`--jp-insurance`、デフォルト on)。

### 使用コードカタログ

エクスポートは `fhir_r4/` の隣 (内側ではない) に `catalog/codes-used.ndjson` も書き、そのパスを `cif/metadata.json` の `used_codes_catalog` に記録する。データセットの FHIR リソースが使うコードの一覧で、取り込み側は NDJSON を読む前にマスタを確認できる。FHIR writer が各リソースを出力するたびに蓄積し、最後に 1 回書くため、常にデータと一致する。

```
output/
├── cif/metadata.json     # "used_codes_catalog": "catalog/codes-used.ndjson"
├── fhir_r4/              # 変更なし
└── catalog/
    └── codes-used.ndjson # (kind, system, code[, route]) ごとに 1 行
```

各行は `kind`、`resource`、`element`、`system`、`code`、`display` (出力された `coding.display`、無ければ `null`)、`text` (concept の text、display と異なる場合)、`count` (その element でコードを持つリソース数)、`patients` (患者の異なり数) を持つ。kind と出所:

| kind | resource.element |
|---|---|
| `medication` | `MedicationRequest.medicationCodeableConcept`、`MedicationDispense.medicationCodeableConcept`、`MedicationAdministration.medicationCodeableConcept`。投与経路 text (依頼・払出は `dosageInstruction[0].route.text`、投与は `dosage.route.text`、無ければ `null`) ごとに 1 行 |
| `lab` / `vital-sign` / `nursing-score` / `observation` | `Observation.code`。category で区別: laboratory / vital-signs / 整数値の survey / それ以外 (社会歴・血液型など) |
| `imaging` | `ImagingStudy.procedureCode` |
| `diagnosis` | `Condition.code`、および理由として書かれる診断コード: `Encounter.reasonCode`、`Procedure.reasonCode`、`MedicationAdministration.reasonCode` (他の kind と同じくコードと element ごとに 1 行。他の `reasonCode` は `coded-element` の行になる) |
| `procedure` | `Procedure.code` |
| `document-type` | `DocumentReference.type` |
| `organism` | 培養分離菌 `Observation` の `valueCodeableConcept` (「発育なし」は organism ではない) |
| `vaccine` | `Immunization.vaccineCode` |
| `allergen` | `AllergyIntolerance.code` |
| `order` | `ServiceRequest.code`。依頼の `category` コードは属性 `categories` に入り、検体検査・画像・その他の依頼を区別できる |
| `report` | `DiagnosticReport.code` |
| `encounter-class` / `encounter-type` / `admit-source` / `discharge-disposition` | `Encounter.class`、`Encounter.type`、`Encounter.hospitalization.admitSource`、`Encounter.hospitalization.dischargeDisposition` |
| `relationship` | `RelatedPerson.relationship` と `FamilyMemberHistory.relationship` (`resource` で区別) |
| `family-history-condition` | `FamilyMemberHistory.condition.code` |
| `observation-value` | 全 Observation の `valueCodeableConcept` (血液型・社会歴・スクリーニングの回答・感受性の判定・分離菌など)。属性 `answers` はその値が答えている Observation のコード |
| `flag` | `Flag.code` (生成器はまだ Flag リソースを書かないため、現時点ではこの kind は空) |
| `coverage-type` | `Coverage.type` (生成器は保険の区分を text のみで書くため、現時点ではこの kind は空) |
| `composition-type` | `Composition.type` |
| `body-site` | `Procedure.bodySite`、`Immunization.site`、`MedicationAdministration.dosage.site` |
| `route` | `Immunization.route`、`MedicationAdministration.dosage.route` (`MedicationRequest` の経路は従来どおり `medication` の行に残る) |
| `reaction` | `AllergyIntolerance.reaction.manifestation` |
| `unit` | UCUM の `code` を持つ全ての Quantity。現れる element ごとに 1 行 (`Observation.valueQuantity`、`Observation.referenceRange.low`、`MedicationRequest.dosageInstruction.doseAndRate.doseQuantity`、`MedicationDispense.daysSupply`、`Encounter.length` など)。`display` は出力された `unit` の文字列 |
| `coded-element` | 包括 kind。上のどの kind にも属さない element に writer が出力した全ての Coding (リソースを問わず、extension の中の coding を含む)。`element` はリストの添字を除いた FHIR パスで、extension は `extension[<url の最後の区切り>]` と書く。例: `Condition.stage.summary`、`Observation.component.code`、`Patient.extension[us-core-race].extension[ombCategory].valueCoding` |

concept のコードを持つ coding はそれぞれ 1 行になる。kind 固有の属性は出力リソースが述べている場合のみ付く: 医薬品は `route_coding` (SNOMED 経路)、`dose_units` (UCUM)、`co_coded` (同じ concept の他の coding。例: RxNorm の製品と成分)、検査系 Observation は `value_types`、`units` (UCUM)、`reference_ranges`、`specimens` (紐づく Specimen の種別)、`components`、画像は `modalities` (DICOM) と `body_sites`、依頼は `categories`、観察値は `answers` (いずれも `system`・`code`・`display` のリスト)。text のみでコードの無い concept は載せないため、国が text のみで書く element の行は無い。ディレクトリ系リソース (`Organization`・`Practitioner`・`PractitionerRole`・`Location`) と `Specimen` には専用の kind が無く、そのコードは `coded-element` の行になる。

包括 kind により、リリースが新しいコード付き element を加えても、カタログを変更せずにそのコードが載る。固定の FHIR 値セットに束縛された状態系の element は載せない。そのコードは FHIR 仕様が定め、データでは変わらないためで、対象はパスの最後の区切りが `status`、`clinicalStatus`、`verificationStatus`、`intent`、`priority`、`use`、`gender` の element (一覧は `lib/used_codes.py` の `FIXED_VALUE_SET_ELEMENTS`)。`code` を持つがコード体系を持たないノード (`DocumentReference.relatesTo.code` など) は Coding ではなく単なるコードなので載せない。`coded-element` の行には kind 固有の属性は付かない。

同じ形式 (`count` と `patients` なし) を [`clinosim catalog-codes`](cli.ja.md#clinosim-catalog-codes--リリースが出力しうる全コード) がリリースの出力しうる全コードについて書く。リリースにファイルは添付されないので、(`clinosim terminology fetch` のあとで) 自分でコマンドを実行する。データセットのコードは、`coded-element` を除く全ての kind でその部分集合になる。リリースは、Coding が現れうる全ての element (extension、単独の coding) を列挙できないため、この kind ではリリースのリソースが持つ分だけを載せ、データセットにはリリース側に無い行が含まれうる。リリースの `unit` の行は固定の参照データ (検査項目の単位、バイタルサインの定義、用量テキスト、点滴速度、処方日数、診療目標) から作られるので、ローダはそこから単位マスタを準備できる。

### コホートサマリー

全てのシミュレーションは `cif/` の隣 (`fhir_r4/`、`catalog/` と同じ階層) に `summary/cohort-summary.json` も書き、そのパスを `cif/metadata.json` の `cohort_summary` に記録する。CIF レコードだけから計算するため、CIF のみの出力にも FHIR 出力にも存在し、CIF の一部ではない。決定的で、タイムスタンプは無く、キーはソート済み、リストの順序は明示されているため、同じ CIF からは同一バイトのファイルができる。

```
output/
├── cif/metadata.json     # "cohort_summary": "summary/cohort-summary.json"
└── summary/
    └── cohort-summary.json
```

| フィールド | 内容 |
|---|---|
| `schema_version` | `1` |
| `country`、`language`、`period` (`start`、`end`)、`snapshot_date` | ファイルを読むのに必要な入力 |
| `patients.total` | 患者の異なり数 (レコード数によらず 1 人 1 回) |
| `patients.by_sex` | `sex` の値ごとの患者数 |
| `patients.by_age_band` | `[{band, patients}]`。年齢順で、該当者のいない年齢帯も含む。年齢帯は国ごとの `locale/<country>/demographics.yaml` の `age_distribution` の年齢帯で、スナップショット日の年齢に適用する (最後の年齢帯より上は最後の年齢帯に入れる) |
| `patients.deaths` | `total` (死亡日がシミュレーション期間内の患者) と `in_hospital` (死亡で終わった入院のある患者) |
| `conditions.chronic` | 各患者の最新レコードの慢性疾患。`[{code, system, display, patients}]` で、`patients` 降順、次に `code` 順 |
| `conditions.inpatient_principal_diagnosis` | 入院の主病名 (退院時、無ければ入院時診断) について同じ形。同一診断の入院が複数ある患者は 1 回数える |
| `encounters.total`、`encounters.by_type` | `encounter_type` (`inpatient`、`emergency`、`outpatient` など) ごとの encounter 数 |
| `encounters.inpatient` | `stays`、`finished_stays` (退院日のあるもの)、`length_of_stay_days` (`mean`、`median`、小数 2 桁、終了した入院のみ、無ければ `null`)、`in_hospital_deaths` |

コードは FHIR `Condition` の出力と同じ、国の診断コード体系 (US は `icd-10-cm`、JP は MHLW ICD-10)。`display` はレジストリの表示名で、コホートの言語 (JP は日本語)、次に英語の順に解決し、表示名が未登録のコードは `null`。FHIR リソース数は数えない。

抜粋 (ファイルではキーがソート順で、リストは省略せず全件を書く):

```json
{
  "schema_version": 1,
  "country": "US",
  "language": "en",
  "period": {"start": "2026-01-01", "end": "2026-03-31"},
  "snapshot_date": "2026-03-31",
  "patients": {
    "total": 11,
    "by_sex": {"F": 6, "M": 5},
    "by_age_band": [{"band": "0-14", "patients": 1}, "..."],
    "deaths": {"total": 0, "in_hospital": 0}
  },
  "conditions": {
    "chronic": [{"code": "E66.9", "display": "Obesity, unspecified", "patients": 5, "system": "http://hl7.org/fhir/sid/icd-10-cm"}, "..."],
    "inpatient_principal_diagnosis": []
  },
  "encounters": {
    "total": 23,
    "by_type": {"emergency": 1, "outpatient": 22},
    "inpatient": {"stays": 0, "finished_stays": 0, "length_of_stay_days": {"mean": null, "median": null}, "in_hospital_deaths": 0}
  }
}
```

### 縦断サービスライン emit

いずれのサービスラインも上記標準リソースファイルを通じて emit —
新規リソース型は追加していない。サービスラインのスキーマ詳細は
[`oncology-obstetric-service-lines.ja.md`](oncology-obstetric-service-lines.ja.md)
参照。

- **腫瘍** (10 部位: C15 / C16 / C18 / C22 / C25 / C34 / C50 /
  C61 / C67 / C71、C50 の ~1 % 男性乳がん含む):
  - がん慢性マーカー → `Condition` (ICD-10)。
  - `chemo_visit` LifeEvent (config: `locale/shared/chemo_regimens.yaml`
    — FOLFOX q14d、CarboPem q21d、Trastuzumab q3w、LHRH q28d、GemNabP q28d、
    BCG 膀胱内注入 q7d、Temozolomide Stupp q28d) →
    外来 `Encounter` + regimen の各薬剤について per-cycle
    `MedicationRequest` + `MedicationAdministration`。
  - 放射線治療 → `Procedure`。
  - 腫瘍マーカー labs (CEA / CA19-9 / AFP / PIVKA-II / CA15-3 /
    PSA) → `Observation` (LOINC laboratory)。
- **産科** (config: `locale/shared/perinatal.yaml`):
  - 妊娠は時限 `TemporalStatePeriod` (`state_type="pregnancy"`)
    として `PersonRecord.state_periods` にモデル化 —
    `perinatal.yaml::lifecycle.annual_conception_rate` (MHLW 2022 /
    CDC NVSR 2022) に対する年齢帯別 conception Bernoulli で open、
    planned delivery date (LMP + 280 d ± 7 d jitter) を含む年で
    `outcome="delivered"` として close、中絶時は abortion date で
    `outcome="aborted"` として close。cross-year 妊娠は
    `state_periods` 経由で carry — 詳細は
    [architecture-notes §9](../architecture/architecture-notes.ja.md)。
  - 妊婦健診 `Encounter` (AMB、obstetrics_gynecology) は妊娠週 12 / 24 / 36 で
    encounter reason Z34。Z34 は problem-list-item Condition を
    emit しない (妊娠は state、慢性状態ではない)。
  - 母親側分娩 `Encounter` (IMP 入院、admit / discharge dx O80、secondary dx
    Z37.0、分娩 `Procedure` — JP K894 / US CPT 59400)。帝王切開
    (US 32.1 % / JP 20.4 %、`perinatal.yaml::cesarean`) では admit dx
    O82、JP K898 / US CPT 59510 を代わりに使用。
  - 産褥 `Encounter` × 2 (分娩後 7 d と 28 d、encounter reason
    `Z39`、obstetrics_gynecology)。
  - 中絶 outcome (age-gate 15-19 → 35-44) — 外来日帰り手術
    `Encounter` with O03.9 (自然) or O04.5 (人工)。発火時は
    delivery + newborn chain を skip、period は `outcome="aborted"`
    で close。
  - 新生児 `Patient` を delivery ごとに生成。患者 id は他の患者と同じ
    `POP-NNNNNN` 形式 (母親の id は CIF の `patient.mother_patient_id`)、
    世帯 + 出生日を母親から継承、性別は per-mother sub-RNG から
    サンプリング。新生児の出生 `Encounter` は
    `admit_source = born` (`AdmitSource.BORN`) と
    `Encounter.partOf → Encounter/<母親側 delivery encounter>` で
    link back、discharge dx は `Z38.0` (US は母の分娩様式で `Z38.00` 経腟 / `Z38.01` 帝王切開、JP の WHO ICD-10 は区別なし)。新生児は出生入院の退院翌日に
    シミュレーション人口へ加入し (`PersonRecord.enrollment_start`)、
    以降は他の人と同様にシミュレーションされる。
  - 過去出産 `Condition` — delivered pregnancy period ごとに Z37
    `problem-list-item` 1 件、`onsetDateTime = delivery_date`
    (emit 時に `state_history("pregnancy")` から導出;
    生物学的整合、多産で複数 Z37)。
  - 新生児 perinatal `Condition`: P59.9 黄疸 ~20 %、P07.3 早産
    ~7 % (→ 条件付き P22.0 RDS ~35 %)、L22 おむつかぶれ ~30 %、
    L20.9 アトピー ~15 %。

### 含まれる FHIR R4 フィールド (主要リソース)

| Resource | Fields |
| --- | --- |
| Patient | identifier (MRN、type=MR)、name (JP 用漢字+カナ拡張)、gender、birthDate、address、telecom、maritalStatus、communication (BCP-47)、contact (緊急) |
| Encounter | class、type (SNOMED)、serviceType、priority、period、length、participant (ATND/ADM/DIS)、diagnosis ref、hospitalization (admitSource、dischargeDisposition)、location (bed → ward via partOf)、serviceProvider (診療科 Org) |
| Observation | code (LOINC)、valueQuantity (UCUM 単位 + system + code)、referenceRange (low/high/text/source extension for JP Core)、interpretation (N/H/L/HH/LL)、encounter、performer |
| Condition | code (ICD-10-CM with display)、category (encounter-diagnosis / problem-list-item)、severity (SNOMED)、stage (NYHA、CKD G、GOLD 等)、clinicalStatus (active/resolved)、onsetDateTime、recordedDate、encounter |
| MedicationRequest | medicationCodeableConcept (RxNorm)、dosageInstruction (text + doseAndRate + timing repeat + route SNOMED)、encounter、requester、reasonReference |
| MedicationDispense (US のみ) | status (completed / 未受取は cancelled)、medicationCodeableConcept、subject、context (初回調剤)、performer (薬局 Organization)、authorizingPrescription、type (初回 / 再調剤)、quantity、daysSupply、whenPrepared、whenHandedOver、dosageInstruction |
| MedicationAdministration | dosage (dose SimpleQuantity + route + rateQuantity for continuous)、context、performer、reasonReference |
| Procedure | code (CPT / K-code)、category (SNOMED: surgical/diagnostic/therapeutic)、encounter、performedPeriod、performer[] with function (surgeon/anaesthetist)、recorder、reasonReference、bodySite (SNOMED)、location (手術室)、outcome (SNOMED)、complication (SNOMED) |
| DocumentReference | type (LOINC; 文書ごとのコードは [`../clinical_documents.ja.md`](../clinical_documents.ja.md#document-scope) を参照)、category (clinical-note。US のみ)、subject、date、author、content.attachment (base64 text/plain、size、sha1 hash)、context (encounter period、related Procedure) |
| Practitioner | name (with prefix)、gender、telecom、qualification |
| PractitionerRole | practitioner、organization (dept)、location (ward)、specialty (SNOMED) |
| Location | physicalType (wa=ward、bd=bed、area、ro=operating room)、partOf (bed→ward)、managingOrganization |
| Organization | hospital-main + dept-{specialty} (partOf 階層。診療科は病院の telecom と address を持つ)、US 出力の地域の薬局 (架空の telecom と address)、保険者と新生児スクリーニング検査機関 (名称と識別子のみ。実在の機関を表すため) |

### CSV

```
output/csv/
├── patients.csv
├── encounters.csv
├── diagnoses.csv
├── orders.csv
├── lab_results.csv
├── microbiology.csv
├── vital_signs.csv
├── medication_administrations.csv
├── prescriptions.csv
├── procedures.csv
├── intake_output.csv
├── adl_assessments.csv
├── nursing_risk.csv
├── code_status.csv
├── immunizations.csv
├── family_history.csv
├── rehab_sessions.csv
└── care_level.csv
```

どの表にも `patient_id` の直後 (`patient_id` が無い表では先頭) に `record_id` 列があります。行の元になった CIF レコードのキーで、`cif/structural/patients/` のファイル名です。各ファイルの 1 行目が列名で、下の表がその説明です。コホートに行が 1 つも無い表は書き出しません (リハビリの記録が無いときの `rehab_sessions.csv`、US コホートの `care_level.csv` など)。

#### CSV の列

各表の列を、ファイルに並ぶ順に示します。`record_id` (上記) はどの表にもあるので、以下では省きます。日付と日時は現地時刻の ISO 8601 です。空のセルは、その行に値が無いことを表します。「隠れた真値」と書いた列は生成器自身のラベルで、病院が記録する情報ではありません ([データの使い方](using-the-data.ja.md))。

**`patients.csv`** — CIF レコードごとに 1 行。その受診時点の患者です。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。どの表でも同じです。 |
| `family_name` | 姓。 |
| `given_name` | 名。 |
| `display_name` | 国の並び順で表示する氏名。 |
| `age` | レコードの開始時点の年齢 (歳)。 |
| `sex` | `M` または `F`。 |
| `blood_type` | ABO・Rh の血液型。 |
| `height_cm` | 身長 (cm)。 |
| `weight_kg` | 体重 (kg)。 |
| `bmi` | BMI (kg/m²)。 |
| `insurance_type` | 国ごとの保険の区分。 |
| `smoking_status` | 喫煙の状況。 |
| `alcohol_use` | 飲酒の状況。 |
| `chronic_conditions` | 受診時点で分かっている慢性疾患のコード。縦棒 (\|) で区切ります。 |

**`encounters.csv`** — 受診ごとに 1 行。

| 列 | 意味 |
|---|---|
| `encounter_id` | 受診の識別子。 |
| `patient_id` | 患者の識別子。 |
| `encounter_type` | 受診の種類。`outpatient`、`emergency`、`inpatient`、`icu`、`delivery` など。 |
| `status` | `planned`、`in_progress`、`completed`、`cancelled` のいずれか。期間の終わりに続いている入院は `in_progress`。 |
| `department_id` | 受診の診療科。 |
| `admission_datetime` | 受診の開始日時 (現地時刻、ISO 8601)。 |
| `discharge_datetime` | 受診の終了日時。続いている間は空。 |
| `chief_complaint` | 主訴。 |
| `ward_id` | 入院の病棟。それ以外は空。 |
| `bed_number` | 入院の病床。それ以外は空。 |
| `is_readmission` | レコードが再入院のとき `True`。 |
| `prior_encounter_id` | 再入院の元になった受診。それ以外は空。 |
| `readmission_number` | 何回目の再入院か (初回入院は 0)。 |

**`diagnoses.csv`** — CIF レコードごとに 1 行。受診の診断と、生成器の隠れた真値です。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `encounter_id` | レコードの最初の受診。 |
| `admission_diagnosis_code` | 入院時 (受診時) の診断。国の病名コード体系で表します。 |
| `admission_diagnosis_system` | そのコード体系の URI。コードが無ければ空。 |
| `admission_diagnosis_name` | コードの名称 (国の言語)。 |
| `discharge_diagnosis_code` | 退院時の診断。 |
| `discharge_diagnosis_system` | そのコード体系の URI。コードが無ければ空。 |
| `discharge_diagnosis_name` | コードの名称 (国の言語)。 |
| `diagnosis_correct` | 隠れた真値: 記録された診断が真の疾患と一致するか。 |
| `ground_truth_diseases` | 隠れた真値: 真の疾患 ID。縦棒 (\|) で区切ります。病院が記録する情報ではありません。 |
| `condition_type` | 隠れた真値: 受診の原因になった出来事の種類。`known_disease`、`health_checkup`、`vaccination_visit` など。 |
| `complications` | 起きた合併症の名称。縦棒 (\|) で区切ります。 |
| `deceased` | このレコードで患者が死亡したとき `True`。 |

**`orders.csv`** — オーダーごとに 1 行。

| 列 | 意味 |
|---|---|
| `order_id` | オーダーの識別子。 |
| `patient_id` | 患者の識別子。 |
| `encounter_id` | オーダーの受診。 |
| `order_type` | `lab`、`imaging`、`medication`、`procedure`、`consultation`、`diet`、`therapy`、`infection_control` のいずれか。 |
| `display_name` | オーダーの内容 (オーダーに書かれた表記)。 |
| `order_code` | オーダー内容のコード。薬は医薬品コード、検査は検査コード、それ以外はオーダー自身のコード。 |
| `order_code_system` | 薬・検査のコード体系の URI。それ以外の種類では空。 |
| `urgency` | オーダーの緊急度。 |
| `ordered_datetime` | オーダーを出した日時。 |
| `status` | `placed`、`accepted`、`in_progress`、`resulted`、`reviewed`、`cancelled`、`stopped` のいずれか。 |
| `clinical_intent` | オーダーの目的 (生成器が付けたラベル)。 |

**`lab_results.csv`** — 検査結果ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `lab_name` | 検査の名称。 |
| `lab_code` | 検査のコード。FHIR の Observation の最初のコードと同じです (US は LOINC、JP は日本の検査コード)。 |
| `lab_code_system` | そのコード体系の URI。 |
| `result_datetime` | 結果が報告された日時。 |
| `value` | 結果の値。 |
| `unit` | 値の単位。 |
| `flag` | `H` (高値)、`L` (低値)、`critical` (パニック値)。基準範囲内なら空。 |

**`microbiology.csv`** — 培養と、調べた抗菌薬ごとに 1 行。感受性の結果が無い培養は 1 行です。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `encounter_id` | 培養の受診。 |
| `specimen` | 検体の種類。 |
| `specimen_snomed` | 検体の SNOMED CT コード。 |
| `test_code` | 培養検査のコード。 |
| `test_code_system` | そのコード体系の URI。 |
| `collected_datetime` | 検体を採取した日時。 |
| `reported_datetime` | 結果が報告された日時。 |
| `growth` | 菌が発育したとき `True`。 |
| `organism_snomed` | 菌の SNOMED CT コード。発育が無ければ空。 |
| `quantitation` | 報告された菌量。 |
| `antibiotic_code` | 調べた抗菌薬のコード。感受性の結果が無い行では空。 |
| `antibiotic_code_system` | そのコード体系の URI。 |
| `interpretation` | `S` (感性)、`I` (中間)、`R` (耐性)。 |

**`vital_signs.csv`** — バイタルサインの測定ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `recorded_datetime` | 測定した日時。 |
| `temperature` | 体温 (°C)。 |
| `heart_rate` | 心拍数 (回/分)。 |
| `systolic_bp` | 収縮期血圧 (mmHg)。 |
| `diastolic_bp` | 拡張期血圧 (mmHg)。 |
| `respiratory_rate` | 呼吸数 (回/分)。 |
| `spo2` | 酸素飽和度 (%)。 |
| `pain_score` | 痛みのスコア (0〜10)。 |
| `consciousness_level` | AVPU。`A` 清明、`V` 声に反応、`P` 痛みに反応、`U` 反応なし。 |
| `on_supplemental_oxygen` | 酸素投与中なら `True`。 |
| `oxygen_flow_rate_lpm` | 酸素流量 (L/分)。室内気なら空。 |
| `nursing_note` | その回の短い看護記録。多くは空。 |
| `data_source` | 値の記録方法。`manual` など。 |
| `news2_score` | その測定の NEWS2 スコア。採点しないときは空。 |
| `gcs_score` | Glasgow Coma Scale の合計。評価しないときは空。 |

**`medication_administrations.csv`** — 入院・救急の薬のオーダーで予定された投与ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `order_id` | 薬のオーダー (`orders.order_id`)。 |
| `drug_name` | 薬の名称。 |
| `drug_code` | 医薬品コード。FHIR の薬の最初のコードと同じです (US は RxNorm、JP は日本の医薬品コード)。 |
| `drug_code_system` | そのコード体系の URI。 |
| `scheduled_datetime` | 投与の予定日時。 |
| `actual_datetime` | 実際に投与した日時。投与しなかったときは空。 |
| `status` | `given`、`held`、`refused`、`not_available` のいずれか。 |
| `dose` | 用量 (文字列)。 |
| `route` | 投与経路。 |
| `administered_by` | 投与した職員の識別子。 |
| `hold_reason` | 保留した理由。それ以外は空。 |

**`prescriptions.csv`** — 持ち帰り処方の品目ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `prescription_id` | 処方の識別子。同じ処方の品目で共通です。 |
| `prescriber_id` | 処方した医師の識別子。 |
| `drug_name` | 薬の名称。 |
| `drug_code` | 医薬品コード (`medication_administrations` と同じ)。 |
| `drug_code_system` | そのコード体系の URI。 |
| `dose` | 用量と回数 (文字列)。 |
| `route` | 投与経路。 |
| `duration_days` | 処方日数。 |

**`procedures.csv`** — 処置・手術ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `procedure_id` | 処置の識別子。 |
| `procedure_name` | 処置の名称 (国の言語)。 |
| `procedure_code` | 処置のコード (US は CPT、JP は診療報酬の区分コード、一部の検診は SNOMED CT)。 |
| `procedure_code_system` | そのコード体系の URI。コードが無ければ空。 |
| `start_datetime` | 開始日時。 |
| `end_datetime` | 終了日時。 |
| `duration_minutes` | 所要時間 (分)。 |
| `anesthesia_type` | 麻酔の種類。麻酔が無ければ空。 |
| `asa_class` | ASA 分類。評価しないときは空。 |
| `estimated_blood_loss_ml` | 推定出血量 (mL)。 |
| `primary_surgeon_id` | 術者の識別子。 |

**`rehab_sessions.csv`** — リハビリテーションの実施ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `session_id` | 実施の識別子。 |
| `therapy_type` | `PT` (理学療法)、`OT` (作業療法)、`ST` (言語聴覚療法)。 |
| `therapist_id` | 療法士の識別子。 |
| `session_datetime` | 実施日。 |
| `duration_minutes` | 実施時間 (分)。 |
| `day_post_op` | 術後日数。手術が無ければ空。 |
| `activities` | 実施内容。縦棒 (\|) で区切ります。 |
| `patient_participation` | 患者の参加の様子。`good` など。 |
| `pain_score` | 実施中の痛みのスコア (0〜10)。 |
| `functional_progress` | 機能の変化。`stable` など。 |

**`intake_output.csv`** — 入院の 1 日ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `date` | 日付。 |
| `intake_iv_ml` | 点滴による摂取量 (mL)。 |
| `intake_oral_ml` | 経口の摂取量 (mL)。 |
| `output_urine_ml` | 尿量 (mL)。 |
| `output_drain_ml` | ドレーンの排液量 (mL)。 |
| `net_balance_ml` | 摂取量から排出量を引いた値 (mL)。 |

**`adl_assessments.csv`** — 日常生活動作の評価ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `date` | 評価日。 |
| `barthel_score` | Barthel Index の合計 (0〜100)。 |
| `feeding` | Barthel の項目: 食事。 |
| `bathing` | Barthel の項目: 入浴。 |
| `transfers` | Barthel の項目: 移乗。 |
| `mobility` | Barthel の項目: 移動。 |
| `stairs` | Barthel の項目: 階段。 |

**`nursing_risk.csv`** — 看護のリスク評価ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `date` | 評価日。 |
| `braden_total` | Braden Scale の合計 (褥瘡のリスク。低いほど高リスク)。 |
| `morse_total` | Morse Fall Scale の合計。 |
| `fall_risk_level` | `low`、`moderate`、`high` のいずれか。 |

**`code_status.csv`** — コードステータスを持つ CIF レコードごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `encounter_id` | レコードの最初の受診。 |
| `code` | コードステータスの SNOMED CT コード。 |
| `display` | コードの表記 (国の言語)。 |

**`immunizations.csv`** — 予防接種ごとに 1 行。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `vaccine_cvx` | ワクチンの CVX コード。 |
| `occurrence_date` | 接種日。 |
| `status` | 接種の状態。`completed` など。 |
| `dose_number` | 何回目の接種か。 |

**`family_history.csv`** — 家族と病名の組ごとに 1 行。患者ごとに 1 回だけ書き出します。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `relationship` | 患者から見た続柄。 |
| `sex` | 家族の性別。`M` または `F`。 |
| `deceased` | 家族が死亡しているとき `True`。 |
| `condition_code` | 家族の病名のコード。 |

**`care_level.csv`** — 要介護度を持つ CIF レコードごとに 1 行 (JP コホート)。

| 列 | 意味 |
|---|---|
| `patient_id` | 患者の識別子。 |
| `code` | 認定された要介護度のコード。 |
| `display` | 要介護度の名称 (国の言語)。 |

### 再開した実行の出力

`clinosim simulate --resume HOME` は期間全体を書き直さず、前回の実行との差分を上の形式で `HOME/deltas/<終了日>/` に書きます。あわせて `fhir_r4/_deleted.ndjson`、`cif/structural/_deleted_records.txt`、`csv/_replaced_records.csv` を書きます。[増分生成](incremental-generation.ja.md#再開が書き出すもの)を参照してください。

---
