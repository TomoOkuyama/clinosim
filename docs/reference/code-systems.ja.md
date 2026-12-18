# コードシステムと権威ソース

`clinosim/codes/` は clinosim が出力するコードシステムを集約します。各 registry ファイルは clinosim が使うコードの一覧を持ちます。コードの英語 display は、原典の公開ファイルを同梱している体系 (LOINC、ICD-10-CM、CVX など) ではそのファイルから、それ以外は clinosim 独自の短い名称から取ります (日本語は任意)。SNOMED CT は識別子のみで、名称は利用者自身のライセンス版から読み込みます。CPT は `Coding.display` に名称を書かず、`CodeableConcept.text` に置きます。同梱ファイルのライセンスは [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../../THIRD_PARTY_TERMINOLOGIES.ja.md) にあります。

| Key | Name | 用途 | 権威ソース |
| --- | --- | --- | --- |
| `icd-10-cm` | ICD-10-CM | US 診断 | [CMS](https://www.cms.gov/medicare/coding-billing/icd-10-codes) |
| `icd-10` | WHO ICD-10 (JP の診断は同じデータを共有する `icd-10-mhlw` キーを使う) | JP 診断 | [WHO](https://icd.who.int/browse10/) |
| `loinc` | LOINC | 検査、vital、臨床文書型 | [Regenstrief](https://loinc.org/) |
| `snomed-ct` | SNOMED CT (識別子のみ) | 手技カテゴリ、検体種別、左右、重症度、投与経路など、コード化する各項目の概念識別子 | [SNOMED International](https://www.snomed.org/) |
| `jlac10` | JLAC10 | JP 検査コード | [JSLM (日本臨床検査医学会)](https://www.jslm.org/committees/code/) |
| `rxnorm` | RxNorm | US 薬剤 | [NLM](https://www.nlm.nih.gov/research/umls/rxnorm/) |
| `yj` | YJ codes | JP 薬剤 | MHLW 薬価基準 |
| `hot7` | MEDIS HOT7 | JP 薬剤 (HOT 形式コード。JP の薬剤 emit はコード形式ごとに HOT7 / HOT9 / HOT13 / YJ の URI を選択) | [MEDIS](https://www.medis.or.jp/) |
| `medis-disease-keyno` | MEDIS 病名管理番号 | JP Condition の `medisRecordNo` slice (JP-CLINS) | [MEDIS](https://www.medis.or.jp/) |
| `cvx` | CVX | 予防接種 | [CDC IIS](https://www2.cdc.gov/vaccines/iis/iisstandards/vaccines.asp?rpt=cvx) |
| `cpt` | CPT | US 手技 | [AMA](https://www.ama-assn.org/practice-management/cpt) |
| `k-codes` | K codes | JP 診療報酬手技 | MHLW 診療報酬点数表 |

臨床文書型は以下の LOINC コードを使用 (入院医師文書のみ掲載。看護・外来 /
ED・JP 専用文書を含む国別の全一覧は
[`../clinical_documents.md`](../clinical_documents.md#document-scope) を参照):

| 文書 | LOINC | 備考 |
| --- | --- | --- |
| History and physical note | `34117-2` | 入院時生成 |
| Progress note | `11506-3` | 入院中に毎日生成 |
| Discharge summary note | `18842-5` | 退院時生成 (死亡 encounter では同コードの死亡退院サマリーが置き換え) |
| Death certificate | `64297-5` | 死亡で終了した encounter で生成 |
| Surgical operation note | `11504-8` | 外科手技ごとに生成 |
| Procedure note | `28570-0` | 侵襲的ベッドサイド手技ごとに生成 |

### コードシステム使用 (FHIR Observation 例)

```python
from clinosim.codes import display, get_system_uri

# CIF データはコードのみ
crp_code = "1988-5"  # LOINC

# FHIR Observation を構築
obs = {
    "resourceType": "Observation",
    "code": {
        "coding": [{
            "system": get_system_uri("loinc"),
            "code": crp_code,
            "display": display("loinc", crp_code, "en"),  # 未登録なら None
        }],
    },
    "valueQuantity": {"value": 38.2, "unit": "mg/L"},
}
```

詳細は `clinosim/codes/README.ja.md` 参照。

---
