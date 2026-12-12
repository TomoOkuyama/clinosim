# はじめてのコホート — FHIR 出力を読む

このウォークスルーは、clinosim の FHIR R4 出力で 1 つの生理駆動
検査値がどう見えるかを示します。
[`quick-start.ja.md`](quick-start.ja.md) の続き。

## JP warfarin コホートを生成

```bash
clinosim simulate --country JP --population 100 --seed 42 \
  --start 2026-01-01 --end 2026-03-31 \
  --output ./out-jp --format fhir-r4
```

`--country JP` には JP-CLINS FHIR パッケージが必要です。`clinosim terminology fetch --country jp` を一度実行してください ([用語体系の取得と更新](terminologies.ja.md))。無い場合は、このコマンドを示すエラーで終了します。

心房細動で慢性 warfarin 治療中の患者を選ぶ。`fhir_r4/Observation.ndjson`
は以下のような PT-INR エントリを含む (抜粋。`identifier` / `category` /
`encounter` / `performer` / `specimen` 等は省略)。この抜粋は JP-CLINS パッケージを導入した JP 実行 (同じ期間、人口 400、seed 42) のもので、検査コードは JP-CLINS CoreLabo コード体系の 17 桁 JLAC10 コード:

```json
{
  "resourceType": "Observation",
  "id": "lab-eb7e12ecc27c",
  "meta": { "profile": [
    "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_LabResult",
    "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_Common",
    "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Observation_LabResult_eCS"
  ]},
  "status": "final",
  "code": {"coding": [
    { "system": "http://jpfhir.jp/fhir/clins/CodeSystem/JLAC10/JP_CLINS_ObsLabResult_CoreLabo_CS",
      "code": "2B030000002299857", "display": "PT-INR" },
    { "system": "http://loinc.org", "code": "6301-6",
      "display": "INR in Platelet poor plasma by Coagulation assay" },
    { "system": "http://jpfhir.jp/fhir/clins/CodeSystem/JP_CLINS_ObsLabResult_LocalCode_CS",
      "code": "PT_INR", "display": "プロトロンビン時間(PT-INR)" }
  ], "text": "プロトロンビン時間(PT-INR)"},
  "subject": {"reference": "Patient/pt-d8b0f7995853"},
  "effectiveDateTime": "2026-02-16T10:39:36+09:00",
  "valueQuantity": {"value": 2.2, "unit": "{INR}",
    "system": "http://unitsofmeasure.org", "code": "{INR}"},
  "referenceRange": [{
    "low": {"value": 1.6, "unit": "{INR}"}, "high": {"value": 2.6, "unit": "{INR}"},
    "text": "治療域（ワルファリン、70歳以上）"
  }],
  "interpretation": [{"coding": [{
    "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
    "code": "N"
  }]}]
}
```

## なぜ意味があるか

注目: INR 値 `2.2` は「PT-INR 正常範囲」からサンプリングされたのではない。生理エンジンが慢性薬リストから warfarin を検出し、この患者を 2.0 – 3.0 治療域に置いた。reference range は年齢層に応じた warfarin の治療域なので、値は `N` と判定される。

- seed を変える → 別の、依然として治療域内の値。
- warfarin を除去 → 次回実行で正常 (~1.0) INR。

これが実践における「構造による臨床整合性」の意味。

## 出力のどこを見るか

| ファイル | 内容 |
| --- | --- |
| `Patient.ndjson` | Demographics、識別子 |
| `Coverage.ndjson` | 保険 (JP: 被保険者番号。既定で出力、`--no-jp-insurance` で省略) |
| `Encounter.ndjson` | 入院、退院、encounter 期間 |
| `Observation.ndjson` | 検査、vital — 上の PT-INR 含む |
| `MedicationRequest.ndjson` | INR band を駆動した warfarin オーダー |
| `Condition.ndjson` | 心房細動 (warfarin の適応) |

## 次に読むもの

- 完全な CLI リファレンス: [`configuration.ja.md`](configuration.ja.md)。
- 生理モデルの背後にあるアーキテクチャ:
  [`../architecture/README.ja.md`](../architecture/README.ja.md)。
- 公開コホートスコアリング gate:
  [`../eval.ja.md`](../eval.ja.md)。
