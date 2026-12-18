## 6.1 コードシステムモジュール (`clinosim/codes/`)

### 問題

当初 terminology ファイル (例: ICD コード → 表示名) は
`clinosim/locale/jp/` の `terminology_diagnosis.yaml`(削除済み)等に
配置されていた。これは 2 つの問題を生んだ:

1. **誤分類**: ICD-10-CM は国際標準であり文化固有データセットで
   はない。`locale/jp/` に置くと locale-scoped 所有を示唆するが、
   実際には翻訳されているだけで同一のコード値である。
2. **翻訳重複**: JP と US をサポートすると同一 ICD コードが 2 つ
   のファイルに個別エントリを持つ。片方を更新して他方を更新し忘
   れると mismatch につながる。
3. **CIF 冗長性**: `ClinicalDiagnosis` は
   `discharge_diagnosis_code` と `discharge_diagnosis_name` の両方
   を保存していた。name は code + locale の派生物だが、別々に保存
   されているため drift の余地があった。

### 決定 (AD-30、AD-33、AD-35)

**locale-independent** で臨床コードシステムの single source of
truth となる新規 `clinosim/codes/` モジュールを作成する。

```
clinosim/codes/
├── __init__.py          # public API
├── loader.py            # display() / lookup() with language fallback
├── README.md            # module documentation
└── data/                # コードシステムごとに 1 YAML (74 ファイル)
```

体系別の一覧は [`../../clinosim/codes/README.ja.md`](../../clinosim/codes/README.ja.md) を参照。

### スキーマ

```yaml
metadata:
  name: "ICD-10-CM"
  uri: "http://hl7.org/fhir/sid/icd-10-cm"   # FHIR canonical system URI
  version: "2024"
  description: "..."

codes:
  N10:
    en: "Acute tubulo-interstitial nephritis"   # REQUIRED
    ja: "急性腎盂腎炎"                          # optional
  J18.9:
    en: "Pneumonia, unspecified organism"
    ja: "肺炎，詳細不明"
```

### 原則

1. **English-first**: 全コードは `en` field を必須とする。他言語
   は任意の翻訳属性。ローダーは要求された言語が存在しなければ英語
   にフォールバックする。未登録のコードには display がなく
   (`display()` は `None`、`lookup()` は `""` を返す)、fallback は呼び出し側が
   明示的に選ぶ (code-mapping spec §6.2)。コード自身を display として使うことはない。

2. **権威ある情報源**: コード値と英語テキストは CMS (ICD-10-CM)、
   NLM (RxNorm)、Regenstrief (LOINC)、AMA (CPT)、WHO (ICD-10)、
   JCCLS (JLAC10)、MHLW (YJ コード、K コード) の公式定義に従う。

3. **Locale-independent**: `codes/` は `locale/` と同レベルであり、
   その **中には** 置かない。コードシステムは国際標準。

4. **単一 lookup API**:
   ```python
   from clinosim.codes import display, get_system_uri
   display("icd-10-cm", "N10", "en")  # → "Acute tubulo-interstitial nephritis"
   display("icd-10-cm", "N10", "ja")  # → "急性腎盂腎炎"
   get_system_uri("loinc")            # → "http://loinc.org"
   ```

### CIF への影響

`ClinicalDiagnosis` は簡素化 — `*_name` field を除去、`*_system`
を追加:

```python
# Before
@dataclass
class ClinicalDiagnosis:
    admission_diagnosis_code: str
    admission_diagnosis_name: str          # ← 除去
    discharge_diagnosis_code: str
    discharge_diagnosis_name: str          # ← 除去

# After
@dataclass
class ClinicalDiagnosis:
    admission_diagnosis_code: str
    admission_diagnosis_system: str = "icd-10-cm"   # ← 追加
    discharge_diagnosis_code: str
    discharge_diagnosis_system: str = "icd-10-cm"   # ← 追加
```

`ChronicCondition.name` も同様に除去された。表示テキストは出力
時に FHIR / CSV / narrative の adapter が `clinosim.codes.display()`
を呼んで解決するようになった。

### migration 後の locale モジュール

`clinosim/locale/` は **文化 / 国依存** データのみを含む:

- `names.yaml` — 氏名生成 (JP は漢字 + 読み、US は given/family)
- `addresses.yaml` — 47 都道府県 / 50 州 + 郵便番号パターン
- `demographics.yaml` — 人口年齢分布、疾患 incidence
- `formatting.yaml` — 日付と単位のフォーマット規則
- `reference_range_lab.yaml` — 検査基準範囲 (各行に出典を記載、出典なしはシミュレーション設定値と明記)
- `code_mapping_*.yaml` — 内部検査名 → 標準コード (内部名 "WBC"
  は clinosim 実装詳細で標準ではないため、ここに残る)

古い `terminology_*.yaml` ファイルは削除された。

---

## 6.2 FHIR Bulk Data Export NDJSON (AD-31)

### 問題

元の FHIR R4 adapter は encounter ごとに 1 つの Bundle JSON ファ
イル (`ENC-POP-XXXXXX-NNNNNN.json`) を書いていた。動作はするが
欠点があった:

1. **ファイル爆発**: 60k 医療圏病院で 153,530 ファイル
2. **wrapping オーバーヘッド**: 各 Bundle が冗長な
   `Bundle.entry[]` wrapper を持つ
3. **Resource id 重複**: vital sign ID が患者 encounter 間で衝突
4. **標準形式でない**: 実 EHR ベンダー (Epic、Cerner) は per-patient
   bundle ではなく FHIR Bulk Data Access spec (resource type ごとの
   NDJSON) 経由で export する

### 決定 (AD-31)

per-encounter Bundle 出力を HL7 FHIR Bulk Data Access 準拠の
NDJSON に置き換える:

```
output/fhir_r4/
├── manifest.json                           # Bulk Data manifest
├── Patient.ndjson                          # 1 患者 1 行
├── Encounter.ndjson                        # 1 encounter 1 行
├── Observation.ndjson                      # labs + vitals
├── Condition.ndjson
├── ...                                     # emit される resource type ごとに 1 NDJSON ファイル
└── Location.ndjson
```

facility master リソース (Organization、Location、Device) は各 resource type のファイルに 1 回だけ書かれる。

### Resource id 一意性

critical な FHIR R4 不変条件: `Resource.id` はその resource type
内で一意でなければならない。古い per-encounter Bundle 方式は各
Bundle が自己完結だったため違反を隠していた。NDJSON に集約されると
衝突が可視化された。

そのため resource id は、encounter を含む、そのリソースが指す項目の安定した事実から作る不透明なハッシュとなっている。規則とガードテストは [`../design-guides/encounter-lifecycle-and-export-spec.ja.md`](../design-guides/encounter-lifecycle-and-export-spec.ja.md) にある。患者レベル resource (Patient、Practitioner、AllergyIntolerance) は再 emit ではなく NDJSON writer 内で重複排除される。

### Manifest 形式

[HL7 FHIR Bulk Data Access spec](https://hl7.org/fhir/uv/bulkdata/)
に従う:

```json
{
  "transactionTime": "2026-04-08T17:30:00",
  "request": "clinosim generate (country=US)",
  "requiresAccessToken": false,
  "output": [
    {"type": "Patient", "url": "Patient.ndjson"},
    {"type": "Encounter", "url": "Encounter.ndjson"},
    ...
  ],
  "error": []
}
```

この形式は Bulk Data export を期待する任意の FHIR クライアント
(Epic や Cerner の統合ツール含む) が consume 可能。

---

## 6.3 Snapshot 日付セマンティクス (AD-32)

### 問題

シミュレータはシミュレーション期間内に発生する全 encounter を完了
まで生成していた (全 encounter が `discharge_datetime` を持つ)。
これは「全患者退院済」データセットを生成し、現在入院中の患者を
含む実 EHR snapshot を反映しなかった。

現在入院中の患者向け可視化ツールや AI モデル (例: NEWS2 alert
system) にとってこれは大きなギャップだった。

### 決定 (AD-32)

**snapshot 日付** セマンティクスを導入:

- `--end YYYY-MM-DD` フラグ = snapshot 日付 (デフォルトは前日。snapshot 日を 1 日分そろえるため)
- `--start YYYY-MM-DD` デフォルトは `--end - 1 年`
- snapshot 日付以降のライフイベント生成なし
- `discharge_datetime` が snapshot 日付以降になる入院患者は切り
  詰められる:
  - `Encounter.status = "in-progress"`
  - `discharge_datetime = None`
  - `discharge_disposition = ""`
  - `discharging_physician_id = ""`
  - Lab/vital/order/MAR レコードは snapshot 日以下にフィルタ
  - 退院処方は発行されない
- Primary `Condition.clinicalStatus = "active"` (完了したものは
  `resolved` に対して) — in-progress encounter 用
- 死亡はこのルールから免除 (死亡患者は常に `dischargeDisposition = "exp"`
  で「completed」)

### 結果

平均 LOS 5 日、~3 入院/日 の典型的 50 床病院は、任意時点で ~15
in-progress encounter (~30% 稼働率) を produce する。より高い
catchment と長い LOS では現実的な 80% ベッド稼働率に近づく。

これにより以下のリアルな EHR snapshot 生成が可能になる:
- NEWS2 / 早期警戒 alert system
- ベッド管理 dashboard
- リアルタイム臨床意思決定支援訓練データ

---

## 6.4 Hospital 設定駆動レイアウト (AD-34)

### 問題

病院の物理レイアウト (どの診療科が存在するか、どの病棟がどの
専門科に属するか、病棟あたり何ベッドか) は hardcode またはランダム
割り当てだった。これは以下を生んだ:

1. **不整合な FHIR データ**: encounter が存在しない病棟にいると
   主張
2. **スタッフ不整合**: PractitionerRole の専門科が Encounter
   serviceType と一致しない
3. **ベッド容量モデルなし**: 稼働率制限を強制する方法がない

### 決定 (AD-34)

Hospital 設定 YAML が完全な物理・組織レイアウトを定義:

```yaml
# clinosim/config/hospital_operations.yaml (50 床病院)
recommended_population: 60000

available_departments:
  - internal_medicine
  - cardiology
  - gastroenterology
  - general_surgery
  - orthopedics
  - emergency_medicine
  - primary_care

department_rollup:
  pulmonology: internal_medicine    # 疾患 YAML は pulmonology、病院は IM
  neurology: internal_medicine
  neurosurgery: general_surgery
  trauma_surgery: general_surgery

wards:
  internal_medicine: ["4E", "4W"]
  cardiology: ["5E"]
  gastroenterology: ["5W"]
  general_surgery: ["3E"]
  orthopedics: ["3W"]
  emergency_medicine: ["ER"]
  primary_care: ["OPD"]

ward_capacity:
  "4E": 10
  "4W": 10
  "5E": 8
  "5W": 8
  "3E": 8
  "3W": 6
```

### 波及効果

1. **疾患 → 診療科 解決**: `disease.department` は `department_rollup`
   経由で `available_departments` の 1 つに roll-up される。
   pulmonology を持たない病院の pulmonology 疾患は
   `internal_medicine` にルーティングされる。

2. **スタッフ生成**: `generate_roster()` は `available_departments`
   に対してのみ医師を作成する。看護師は `wards` に分散配置
   (`ward_capacity` に比例して各病棟は ~6 名の看護師を持つ)。

3. **ベッド割当**: encounter が作成されると `bed_number` は
   `1..ward_capacity[ward_id]` からサンプリング。「601-3」のよう
   なランダムベッド番号はもうない。

4. **FHIR Location リソース**: facility master リソース (現在は
   `Location.ndjson` に出力、当初は `_facility.json`) は病棟ごとに 1
   `Location` (physicalType=wa) とベッドごとに 1 (physicalType=bd、
   病棟の `partOf`) を含む。Encounter はベッド Location を参照
   し、それが `partOf` 経由で病棟を参照。

5. **PractitionerRole.location**: 看護師は roster エントリで病棟に
   割り当てられ、PractitionerRole.location reference に反映される。

これにより病院テンプレート (`hospital_operations.yaml` for 50 床、
`hospital_small.yaml` for 10 床) は単なるサイズラベルではなく、
本当に異なる病院になった。

---

## 6.5 モジュール一覧の更新

v0.1-alpha 時点のモジュール snapshot は成長し、現在
**`clinosim/modules/` 配下 41 top-level package** + `codes/` +
`locale/` + `types/` foundation package を持つ。canonical な
モジュール一覧 (layer / sub-seed offset / enricher stage・order 付き)
は [`../../MODULES.ja.md`](../../MODULES.ja.md) を参照。以下は現行
モジュールを層別に配置した俯瞰スケッチ:

```
clinosim/
├── codes/                  ★ 国際コードシステム (AD-30/33/35)
├── locale/                 国別データ (jp/、us/、shared/)
├── config/                 病院 + LLM-service YAML
├── types/                  共有データ型 (Pydantic + dataclass)
├── modules/
│   ├── (Simulation)        physiology、observation、order、
│   │                       clinical_course、diagnosis、procedure、
│   │                       encounter (47 YAML)、disease (36 YAML)
│   ├── (Population)        population、patient、identity、pediatric、
│   │                       staff、facility、healthcare_system、
│   │                       family_history、sdoh
│   ├── (Enrichment)        POST_POPULATION: allergy、identity、
│   │                                        metabolic (e66_bmi、
│   │                                        e88_81_syndrome、
│   │                                        k76_0_nafld、g47_30_osa)
│   │                       POST_ENCOUNTER: device、prophylaxis、hai、
│   │                                       antibiotic、imaging、
│   │                                       discontinue_flip、newborn、
│   │                                       triage、lab_derived_dx、
│   │                                       nursing_assignment、
│   │                                       supersede_orders、document
│   │                       POST_RECORDS:  nursing、immunization、
│   │                                      family_history、code_status、
│   │                                      care_level、monitoring、
│   │                                      health_checkup
│   └── (Output)            output (FHIR R4 Bulk NDJSON、AD-31 で
│                                    per-theme builder subpackage に
│                                    split 済)、llm_service、validator
└── simulator/              トップレベル orchestration
                            (engine、inpatient、emergency、outpatient、
                             AD-56 の enrichers.py registry)
```

各モジュールは API リファレンスと設計ノート付きの独自
`README.md` (+ `README.ja.md` mirror) を持つ。v0.5.x → v0.6.0 の
enrichment: 腫瘍サービスライン (10 部位、化学療法 regimen サイクル、
放射線 Procedure、腫瘍マーカー labs) + 産科サービスライン (Z37.0 で
の分娩 Encounter、Z38.0 の新生児 Patient chain、産後 × 2、abortion
outcome) は新規 top-level module ではなく、既存 module (population +
patient + encounter + disease + order + procedure + output/fhir_r4)
の内部拡張として実装されている。詳細は
[`../reference/oncology-obstetric-service-lines.ja.md`](../reference/oncology-obstetric-service-lines.ja.md)。

---

## 6.6 現実的な vital sign 測定パターン

### 問題

初期実装は全 6 つの vital sign (T、HR、BP、RR、SpO2) を各測定時刻
に同一タイムスタンプで生成していた。これは非現実的だった:

- 外来 HTN 訪問: BP と HR のみ測定 (全 6 つではない)
- 連続モニタリング: HR と SpO2 は 1-2h 毎、フル vitals は q6h のみ
- 全 6 field が同一タイムスタンプというのは妥当性を欠く

### 決定

1. **入院**: acuity に基づく定期フル vitals (q4h–q8h) と、不安定 /
   呼吸器疾患患者向け連続モニタリング (HR + SpO2 のみ 2h 毎)、
   加えてイベント駆動再測定 (発熱後の T-only 再測定) を分離。

2. **外来**: 訪問タイプと慢性疾患による vital subset:
   - HTN/DM/IHD フォローアップ: BP + HR
   - HF: BP + HR + 体重 + SpO2
   - COPD: BP + HR + SpO2 + RR
   - 定期健診: フル

3. **field 別タイムスタンプオフセット** (FHIR adapter 内):
   - HR / BP 同時 (同じデバイスサイクル)
   - SpO2: +5s
   - 体温: +30s
   - RR: +60s

これは NEWS2 互換の vital データを臨床的に妥当な形で produce する。

---

## 6.7 NEWS2 / 早期警戒 vital データ

NEWS2 (National Early Warning Score 2) alert system をサポート
するため、vitals は以下を含むようになった:

- **AVPU 意識レベル** (Alert / Voice / Pain / Unresponsive)
  - LOINC コード 80288-4
  - SNOMED concept value (Alert は 248234008 等)
  - `state.perfusion_status` と疾患タイプから推論

- **補助酸素流量** (L/min)
  - LOINC コード 3151-8
  - 酸素供給デバイス (nasal_cannula、simple_mask、non-rebreather)
    を含む
  - SpO2 < 92 または呼吸器疾患に基づいてアクティブ化

これら 2 つの追加 Observation type は該当時に標準 vitals とともに
emit される。NEWS2 スコアは任意の in-progress encounter の最新
observation から計算可能。

---

## 6.8 更新 ADR 一覧 (Part 6 追加分)

| ADR | 日付 | タイトル |
| --- | --- | --- |
| AD-28 | 2026-04-06 | 診断 vs ground truth 分離 (ConditionEvent vs ClinicalDiagnosis) |
| AD-29 | 2026-04-06 | 尤度比 (Bayesian update) による診断精度 |
| AD-30 | 2026-04-08 | Code が唯一の真実: CIF はコードのみ保持、表示テキストを持たない |
| AD-31 | 2026-04-08 | FHIR Bulk Data Export NDJSON (encounter ごとの Bundle を置換) |
| AD-32 | 2026-04-08 | 進行中 encounter を含む snapshot 日付セマンティクス |
| AD-33 | 2026-04-08 | Code system の英語第一原則 |
| AD-34 | 2026-04-08 | Hospital 設定駆動の物理レイアウト (診療科、病棟、ベッド) |
| AD-35 | 2026-04-08 | codes モジュールを locale から分離 (国際標準) |
| AD-36 | 2026-04-09 | SNOMED CT による FHIR Procedure 構造化フィールド (category、performer.function、bodySite、outcome、complication) |
| AD-37 | 2026-04-09 | 3 段の明示的 CLI: generate → narrate → export-fhir |
| AD-38 | 2026-04-09 | 臨床文書を FHIR DocumentReference として (Tier A+B スコープ、LOINC コード) |
| AD-39 | 2026-04-09 | LLM プロバイダプラグイン registry + YAML 駆動 factory |
| AD-40 | 2026-04-09 | プロンプトテンプレートを言語別 YAML ファイルとして外部化 |
| AD-41 | 2026-04-09 | LLM 応答の SHA256 ディスク cache (再現性 + コスト制御) |
| AD-42 | 2026-04-13 | 日本 locale 用のコード側単位変換 (CRP mg/L → mg/dL を extractor/generator で、LLM プロンプトではなく) |
| AD-43 | 2026-04-13 | 日本語 narrative プロンプト品質規則 (「医師」接尾辞、【】 節見出し、markdown なし) |
| AD-44 | 2026-04-15 | Enrichment は言語中立 (英語構造化データ; LLM が出力時に翻訳) |
| AD-45 | 2026-04-15 | Patient/PersonRecord の職業フィールド (12 カテゴリ; 労災傷病発生率を駆動) |
| AD-46 | 2026-04-16 | 多言語 FHIR coding (Condition/Procedure は dual coding を emit: primary + 相互運用言語) |
| AD-47 | 2026-04-16 | FHIR Observation referenceRange + interpretation の整合性 (FHIR R5 Note 5) |
| AD-48 | 2026-04-16 | procedure_name を CIF から削除 (display は code_lookup 経由で出力時解決、AD-30 に厳密準拠) |
| AD-49 | 2026-04-18 | Condition code.text に臨床略号 (_CONDITION_SHORT_NAME: COPD、CHF、CKD、DM、AF; coding[].display は公式 ICD 名を維持) |
| AD-50 | 2026-04-18 | Medication プロトコル prefix stripping (_strip_protocol_prefix が DVT_prophylaxis:、antipyretic: を medicationCodeableConcept.text から除去) |
| AD-51 | 2026-04-10 | 疾患プロトコルの YAML 駆動 medication_holds (simulator 内の hardcoded disease_id リストを置換) |
| AD-52 | 2026-04-10 | Hospital 設定の国別 recommended_population (50 床で US: 40K、JP: 10K) |
| AD-53 | 2026-04-10 | Narrative プロンプトでのスタッフ名前解決 (hospital.json roster → display 名) |
| AD-54 | 2026-06-15 | 国プラグイン可能な住民識別子 & 保険番号モジュール (`modules/identity/`) |
| AD-55 | 2026-06-15 | **EHR データ enrichment 分割。** 現実の EHR がほぼ常に持つデータは core 型に置く (Base)。専門的なデータは `clinosim/modules/` 配下の Module に置く。Module はテーマごとに 1 つで、`extensions[<module>]` に書き込み、core 型は編集しない。Module は always-on (省けば臨床的に矛盾した状態になる場合。例: 抗菌薬治療のない院内感染。`enabled=lambda c: True` で登録し、上流の `extensions[...]` スロットが空なら何もしない) か、opt-in (国など simulator 全体の設定フラグで切り替える) のどちらか。選択規則: 上流のカスケードから常に期待されるデータは always-on Module、設定フラグに依存するデータは opt-in Module、ほぼ全件で出力される FHIR リソースを拡張するデータは Base の型付きフィールド。§6.10 参照。 |
| AD-56 | 2026-06-15 | **拡張性基盤。** FHIR resource-builder registry、3 つの stage (POST_POPULATION、POST_ENCOUNTER、POST_RECORDS) を持ち固定の `(order, name)` 順で enricher を実行する simulator enricher registry、モジュール用 CIF `extensions` スロット、config のモジュール有効化マップ。各 enricher は sub-seed オフセットを `ENRICHER_SEED_OFFSETS` (`clinosim/seeding.py`) に登録し、重複するオフセットはモジュール読み込み時の assert が拒否する。POST_ENCOUNTER の enricher (`device`、`hai` など) は出力が臨床経過全体に依存するため、日次ループの直後に encounter ごとに走る。POST_RECORDS の enricher (`nursing`、`immunization` など) は record 横断で動く。データ専用モジュール (参照データと loader のみで enricher を持たない。例: `modules/sdoh/`) はこのパターンの変種。コントリビュータ向け手順は `docs/CONTRIBUTING-modules.md`。§6.11 参照。 |
| AD-57 | 2026-06-16 | 検査 / vital の生成を venue (inpatient、ED、outpatient) 横断で 1 つの生理駆動の経路 (`derive_lab_values`) に統一し、ED と外来の固定ベースラインを置き換えた。日次ループの後で検査値を持ち上げる効果 (例: `modules/hai/lab_lift.apply_hai_lab_lift`) は、日ごとの state snapshot に対する `derive(state_snap, lift>0) - derive(state_snap, lift=0)` の差分を既存の `obs.value` に加えるので、元のノイズと日内変動が保たれる。 |
| AD-58 | 2026-06-17 | **出力形式アダプタ registry。** CIF→形式アダプタは `register_output_adapter` (`clinosim/modules/output/adapter.py`) 経由で自己登録; CLI は registry 駆動 (`available_formats()` / `get_adapter()`)。形式追加 (SS-MIX、FHIR R3、HL7 v2) = `OutputAdapter` (`format_id`/`description`/`subdir`/`convert`) を 1 つ追加 — CLI や core の編集なし。組み込み CSV/FHIR-R4 は薄いラッパー (出力不変)。アダプタは CIF + `clinosim.codes` + `clinosim.locale` (AD-17/AD-25) にのみ依存。進化パス: 外部プラグインパッケージ用の setuptools entry-point 発見。 |
| AD-59 | 2026-06-23 | **Per-order lab RNG 分離。** すべての lab order — panel の子も個別のスカラ order も — は、specimen の rejection、溶血、技師の割り当て、観測ノイズの RNG を、患者単位の master RNG ではなく order ごとの sub-stream (`clinosim/seeding.py` の `panel_specimen_seed(parent_order_id)`、`individual_lab_seed(order_id)`) から引いていた。疾患 YAML の検査行の編集や分析対象の追加が無関係な患者をずらさないためである。同じ決定で、lab のフラグ読み取りを 2 つの helper (`modules/physiology/engine.py` の `scenario_flags_from_protocol(protocol)` と `medication_flags_from_context(...)`) に集約し、新しいフラグが 1 か所の編集で全 `derive_lab_values` 呼び出し元に届くようにした。**AD-74 (2026-12-08) で置き換え:** feature ごとの RNG 分離はもう必須ではない。上記は決定当時の設計である。 |
| AD-60 | 2026-06-25 | **clinosim 監査フレームワーク。** `clinosim/audit/` パッケージと `clinosim audit run/smoke/list` コマンドとして作られた統一検証ゲート。モジュールは `clinosim/modules/<name>/audit.py` にチェックを登録し、登録された全モジュールを 4 つの axis (`structural`、`clinical`、`jp_language`、`silent_no_op`。`clinosim/audit/axes/`) で検査する。`silent_no_op` axis は canonical 定数のクロスチェックと効果の発火証明 (`lift_firing_proof`) を行う。大文字小文字の不一致のような原因で機能全体が silent no-op になっても、test・byte-diff・cohort レビューが通ってしまうためである。モジュールは `structural_obs_codes`、`clinical_acceptance`、`canonical_constants` と `yaml_keys_to_validate`、`lift_firing_proof` を宣言すれば 4 つの axis すべてを得る。refactor のみの変更の検証は引き続き byte-diff で、監査フレームワークは機能 / リアリズムの変更用。判定マトリクスは `docs/CONTRIBUTING-modules.md` 参照。 |
| AD-61 | 2026-06-29 | Lab ServiceRequest emission、panel-aware grouping |
| AD-62 | 2026-06-30 | **メタデータのみの Imaging チェーンと WADO-RS プレースホルダ。** |
| AD-63 | 2026-07-01 | **Document narrative + structured event density 基盤。** 2 つの always-on Module (allergy = POST_POPULATION order=10、document = POST_ENCOUNTER order=95) と 3 つの FHIR builder (DocumentReference、Composition、ClinicalImpression)、document モジュールの `lift_firing_proof`。 |
| AD-64 | 2026-07-01 | Nursing + Outpatient + ED + CareTeam 密度基盤 |
| AD-65 | 2026-07-02 | Structural + Narrative CIF ファイル分離 (two-pass generation) |
| AD-66 | 2026-07-03 | narrative 回帰用の canonical patient profile fixture library |
| AD-67 | 2026-07-06 | Severity single source of truth (disease YAML canonical、hybrid c2) |
| AD-68 | 2026-07-06 | archetype_modifiers 配線 (dead YAML activation、AD-67 sibling) |
| AD-69 | 2026-07-06 | DiseaseProtocol extra="forbid" (author-time silent-drop 防御) |
| AD-70 | 2026-07-26 | JP-CLINS lab coding: JLAC10 primary + LOINC secondary (国際相互運用性) |
| AD-71 | 2026-09-01 | 時限 state パターン — `TemporalStatePeriod` (時限エピソード用の state-scoped generator) |
| AD-72 | 2026-11-28 | Stay の拡張ポイント: complication action handler registry と discharge criteria list。それ以外の在院中の応答は所有モジュール内の固定順呼び出し |
| AD-73 | 2026-11-28 | Course clock は作成する day-keyed 項目ごとに宣言し、既定は calendar |
| AD-74 | 2026-12-08 | 決定性とは同じオプションなら同じデータになること。機能ごとの RNG 分離は廃止する (AD-59 を置き換える) |

*番号ギャップ AD-1、AD-2、AD-12、AD-14、AD-15、AD-27 は予約 / 撤回済 — ship された決定に一切割当てられていない。AD-61 以降の行は日付と表題だけを載せ、記録の本体は [`adr-history.ja.md`](adr-history.ja.md) の `### AD-NN` セクションにある (AD-71 は下の 9 章にもある)。記録の追加手順は [`adr-history.ja.md` — 決定の記録](adr-history.ja.md#決定の記録)。AD-67 (severity single source of truth)、AD-68 (archetype_modifiers wiring)、AD-69 (DiseaseProtocol extra="forbid") は 2026-07-06 の FHIR-completeness chain — `docs/design-notes/2026-07-06-fix-point-registry.md` 参照。AD-70 (JLAC10 primary + LOINC secondary) は 2026-07-26 JP-CLINS 検体検査 coding migration。AD-71 (`TemporalStatePeriod` 時限 state パターン) は 2026-09-01 の妊娠 lifecycle の設計。*

---

## 6.9 Resident identifier & 保険番号 (AD-54)

### 問題

Layer-1 の住民と Layer-2 の患者は内部 MRN 以外の payer identity を
持たなかった。現実的な EHR / claims データは患者の **保険加入**
(被保険者番号 / member id、保険者番号 / insurer number、記号 /
group symbol、枝番 / branch number) と、日本の場合はマイナンバー
カード / マイナ保険証状態を要求する。これらは **国固有**、
**世帯相関**、**時間変化** するため hardcode 不可能。

### 主要ドメイン事実 (設計を駆動)

- 12 桁マイナンバー (個人番号) は法律により **臨床 EHR に保存
  されない** (番号使用は社会保障 / 税 / 災害に限定)。マイナ保険証
  提示時も、プロバイダは **保険資格** を受信し、生の個人番号は
  決して受信しない。→ マイナンバーは Layer-1 シミュレーション属性
  のみで、臨床出力 (FHIR/CSV) は emit してはならない。
- EHR / claims 識別子は **被保険者番号 + 保険者番号** であり、
  FHIR では `Patient.identifier` slice ではなく **`Coverage`**
  リソース (`subscriberId`、`payor` → insurer Organization) として
  表現する (JP Core の設計と一致)。
  - **JP Core Coverage マッピング (jpfhir.jp/fhir/core に対して
    検証済):** 記号 / 番号 / 枝番 →
    `JP_Coverage_InsuredPersonSymbol` /
    `…InsuredPersonNumber` / `…InsuredPersonSubNumber` extension
    (valueString); `subscriberId` = `記号:番号`; `dependent` =
    枝番; `identifier.value` = `保険者番号:記号:番号:枝番`
    (system `JP_Insurance_memberID`); `payor` →
    `jp-insurer-number-namingsystem` identifier (= 保険者番号)
    を持つ Organization。必須: `status`、`beneficiary` (1..1)、
    `payor` (1..*)。canonical URI は
    `locale/jp/identity.yaml:fhir_coverage` に保存。
  - **FHIR 準拠詳細:** payor Organization は `type` coding
    `organization-type#pay` と `locale/jp/identity.yaml:payers`
    から解決される実 insurer **name** を持つ (number → name at
    output; AD-30 — display text は決して CIF に保存されない)。
    `Coverage.relationship` = `self` (subscriber) / `other`
    (被扶養者)。`Coverage.type` はテキストのみの CodeableConcept
    (日本語 scheme ラベル; コード捏造なし)。代表的な payer は
    有効な検証番号 / check digit を持つ。US の provider は年齢帯別の加入 (65 歳からメディケア、メディケイド、雇用主提供の民間保険など) を抽出し、同じ builder が US の payer Organization 付きの `Coverage` を出力する。JP 専用の extension は出力せず、SSN も決して出力しない。
- 記号共有粒度は scheme により異なる: 社保 (被用者) は **雇用主
  (事業所) レベル** で記号を共有; 国保は **世帯レベル** で共有;
  後期高齢者 (75+) は **個人単位**。
- 長期患者の「マイナンバー割当」は **資格検証方式** (紙 → オン
  ライン) を変えるが **被保険者番号** は変えない。時間とともに
  実際に変化するデータは **payer** (転職 / 退職、および決定的な
  **75 歳 → 後期高齢者** 移行)。したがって保険は **period-bounded
  加入履歴** としてモデル化され、各 encounter はその日付に有効な
  加入を参照する (`Coverage.period`)。

### 決定

新規リーフモジュール `clinosim/modules/identity/` が numbering を
所有:

- `base.py` — `IdentityProvider` Protocol (国プラガブル seam;
  インターフェースのみ)
- `registry.py` — `country → provider` 解決 (`healthcare_system`
  を mirror)
- `generators.py` — check-digit 番号生成器 (国共通純粋関数)
- `clinosim/countries/jp/identity_provider.py` — JP ルール (雇用主レベル 記号、社保 / 国保
  / 後期高齢者、枝番、カード / 保険証 dated flag、75 歳移行)
- `providers/us.py` — 薄い (既存 `_sample_insurance` 挙動保持)

国追加 = 新規 `providers/<cc>.py` + `locale/<cc>/identity.yaml`;
engine 変更なし (disease/encounter YAML と同じ思想)。

**決定性 (AD-16):** numbering は **population 生成後の separate
pass** として実行、**専用 sub-seed Generator** を使用するため
既存の random stream (と golden ファイル) は無傷。

**プライバシーチョークポイント:** `national_id` は将来のマイナ
ワークフロー拡張性のために CIF/`PersonRecord` に存在しうるが、
出力アダプタは **sensitive-field default-exclude** ポリシーを持つ
— FHIR/CSV は明示的に opt-in しない限り決して `national_id` を
emit しない。

### デフォルト (locale/jp/identity.yaml — 出典は同ファイルの Notes に記載)

- マイナンバーカード保有率 (年齢帯): 0–14 ≈0.71、15–29 ≈0.77、30–49 ≈0.78、
  50s ≈0.81、60s ≈0.86、70s ≈0.86、80+ ≈0.77 (総務省「マイナンバーカードの
  保有状況について (令和7年9月末時点)」、2026-12-12 閲覧)
- マイナ保険証登録率 (全人口に対する割合): 保有率 × 0.878 (厚労省、令和7年10月末で
  カード保有者の 87.8%。年齢別の登録率は見つからず全年齢に同率を適用)
- 世帯内相関は `household_icc` (marginal card rate を保存する
  Gaussian-copula)
- **被用者保険 vs 国保 は職業駆動**: 世帯で最も雇用可能性の高い
  労働年齢メンバーが `employee_probability_by_occupation` 経由で
  被保険者になる (他は被扶養者)。新出 <75 分割が ≈ 73:27 (MHLW
  医療保険基礎資料) になるよう calibrate、`insurance_category_distribution`
  を fallback として。
- **マイナ保険証 marginal**: registration は `ins_rate/card_rate`
  レートでカード保有に条件付き、population linked marginal =
  configured `ins_rate` となる。
- **`insurance_type` 統一**: JP について、`PatientProfile.insurance_type`
  は加入 `category` から設定される (single source of truth →
  一貫した CSV/Coverage; 以前は空だった)。

---

## 6.10 EHR データ enrichment 分割 — Base vs Module (AD-55)

### 原則

EHR データクラスを追加するとき:

- **Base** — 現実的な EHR が本質的に *常に* 保持し、既存の physiology / clinical-course state から安価に導出できるデータ。**既存のコア** (`types/`、`population`、`observation`、`simulator/*`、`output`) を拡張し、毎回の実行で生成する。ほぼ全件に付く小さな属性 (家族歴、code status、拡張 SDOH) は独立モジュールにせず、患者または encounter の Base フィールドにする。
- **Module** — 専門的または任意のデータ。`clinosim/modules/` 配下の差し込み式モジュールとして実装する。独自の README (Dependencies セクション付き)、`types/` の型、`output` モジュールが CIF から作る FHIR、専用 sub-seed、`extensions[<module>]` に書き込む enricher を持つ。**1 テーマ 1 モジュール** (例: 医療機器と院内感染、抗菌薬、画像)。何でも入れる「その他」モジュールは作らない。
  - **Always-on Module** — 省くと臨床的に矛盾した状態になるもの (抗菌薬治療のない院内感染)。`enabled=lambda c: True` で登録し、上流の `extensions[...]` スロットが空なら何もしない (`device`、`hai`、`antibiotic`、`document`)。
  - **Opt-in Module** — 国や CLI オプションなど simulator 全体の設定フラグに依存するもの (例: JP の `identity`。`--no-jp-insurance` で切る)。

選択規則: 上流のカスケードから常に期待されるデータは always-on Module、設定フラグに依存するデータは opt-in Module、ほぼ全件で出力される FHIR リソースタイプを拡張するデータは Base の型付きフィールド。

### スコープ

検査・ベッドサイド・管理データは physiology から導出するので対象 (微生物、血液ガス、心筋マーカー、看護フローシート)。画像はメタデータのみ (study、series、WADO-RS のプレースホルダ。AD-62)。ピクセルデータ、心電図波形、内視鏡所見、スパイロメトリ、病理画像は対象外。

### 分類

| 区分 | データ | 置き場所 |
|---|---|---|
| Base | 微生物と感受性、乳酸・血液ガス・心筋マーカー、`DiagnosticReport` のグルーピング、看護フローシート (I/O、NEWS2、疼痛、GCS、Braden)、予防接種歴、家族歴、code status と事前指示、拡張 SDOH (JP の要介護度を含む) | コア: `types`、`population`、`observation`、`simulator`、`output` |
| Module | 医療機器と院内感染 (`modules/device/`、`modules/hai/`)、抗菌薬 (`modules/antibiotic/`)、画像メタデータ (`modules/imaging/`)、文書 (`modules/document/`)、その他 [`MODULES.md`](../../MODULES.md) に載るモジュール | 1 テーマ 1 モジュール |

---

## 6.11 拡張性基盤 (AD-56)

次の仕組みにより、新しい FHIR リソースタイプや新しいモジュールを加えるときに中央の関数を編集する必要がない。

1. **FHIR resource-builder registry。** builder は `(BundleContext) -> list[resource]` の関数で、`register_bundle_builder` (`clinosim/modules/output/fhir_r4/builder.py`) で登録する。bundle のループは登録された builder を順に実行する。新しいリソースは、その領域のコードと同じ場所に置いた builder を登録するだけで、`_build_bundle` は編集しない。
2. **Simulator enricher registry。** 各 pass は `clinosim/simulator/enrichers.py` に名前・stage・`order`・`enabled(config)` 述語を付けて登録する。`run_stage` は stage ごとに、有効な enricher を `(order, name)` 順に実行する。新しいモジュールは enricher を登録するだけで、`run_beta` は編集しない。**出力が決定的であるよう、順序は明示的かつ固定である。**
3. **CIF extensions スロット。** `CIFPatientRecord.extensions: dict[str, Any]`。Base データは型付きフィールドを持ち、モジュールは `extensions[<module>]` に書き込んでコア型は編集しない。これによりモジュールの独立性が型のレベルで保たれる。
4. **Config のモジュール有効化マップ。** `SimulatorConfig.modules: dict[str, bool]` と `module_enabled(name)` helper。JP 保険番号の切り替え用に `jp_insurance_numbers` フィールドも残している。

リソースの出力順や乱数の消費順を変える変更は、golden / end-to-end テストと byte-diff で等価であることを示さなければならない。

---

## 7. FHIR DocumentReference 経由の臨床文書

### 問題

narrative 臨床文書は first-class の FHIR リソースでなければならない。`cif/narratives/<version>/patients/*.json` 配下に緩い JSON ファイルを書くだけの narrative generator は FHIR Bulk Data export に到達しないので、下流の consumer は patient、encounter、observation、procedure リソースを持つ一方で、退院サマリ、手術記録、admission H&P — 臨床医が患者の物語を read / review するのに実際に使う文書 — を持てなくなる。

これらの文書がないと次の用途が成り立たない:
- 再入院予測とアウトカム研究 (退院サマリは主要データソース)
- 死亡レビュー (死亡記録は全入院死亡の法的文書)
- 手術品質分析 (手術記録は CMS §482.51 で必須)
- DocumentReference リソースとして臨床ノートを期待する NLP/LLM
  訓練パイプライン

### 決定 (AD-36、AD-37、AD-38)

**AD-36 — FHIR Procedure が SNOMED CT 経由で構造 field を取得。**
各 `Procedure.ndjson` エントリは以下を含む:
- `category` — SNOMED 387713003 (surgical) / 103693007
  (diagnostic) / 277132007 (therapeutic)
- `performer[].function` — SNOMED 304292004 (surgeon) / 88189002
  (anesthesiologist)
- `recorder` — Practitioner 参照 (デフォルトは surgeon)
- `reasonReference` — encounter の primary Condition へリンク
- `bodySite` — SNOMED anatomy コード
- `location` — 手術室 Location 参照 (手術のみ)
- `outcome` — SNOMED 385669000 (successful) / 385670004 (partial)
  / 385671000 (unsuccessful)
- `complication` — `ProcedureRecord.intraop_complications` から
  マップされた SNOMED コード

`clinosim/codes/data/snomed-ct.yaml` はこれらの field に必要な
最小 SNOMED サブセットを含み、English-first 原則 (AD-33) に従う。

**AD-37 — 3 つの明示的 CLI ステージ: `generate` → `narrate` → `export-fhir`。**
Stage 1 (`generate`) は構造化 CIF を produce。Stage 2 (`narrate`)
は既存 CIF から臨床文書を生成し `cif/narratives/<version>/documents/`
に書き出す。Stage 3 (`export-fhir`) は CIF (と任意で narrative
version) を読み、narrative version が提供された場合は
`DocumentReference.ndjson` を含む FHIR NDJSON ファイルを emit。

理由:
- **再現性 (AD-16)** — Stage 1 は seed から決定的。Stage 2 は
  prompt cache (AD-41) 経由で再現性を持つ。Stage 3 は CIF の
  純関数。
- **コスト隔離** — Stage 2 は有料 LLM API を呼び出しうる唯一の
  stage。LLM (例: Bedrock) にネットワークアクセスできないホスト
  (例: 到達できないラップトップ) では、Stage 2 のみのために CIF
  ディレクトリを EC2 インスタンスに送り、Stage 3 のために戻す
  ことができる。
- **実験** — 同一構造化 CIF からの複数 narrative version が共存
  し比較可能 (template vs Ollama vs Bedrock、英語 vs 日本語、
  prompt version 1 vs 2)。
- **CIF は single source of truth を維持 (AD-17、AD-30)** —
  structural/ は immutable、narratives/ は置換可能層。

**AD-38 — FHIR DocumentReference としての臨床文書 (Tier A+B scope)。**
clinosim はこれらの文書を out of the box で produce:

| Tier | 文書 | LOINC | encounter あたり数 | 正当化 |
| --- | --- | --- | --- | --- |
| A | 退院サマリ | 18842-5 | 入院あたり 1 | CMS §482.24 で全退院に必須 |
| A | 死亡記録 | 69730-0 | 死亡あたり 1 | 法的文書; M&M レビュー |
| A | 手術記録 | 11504-8 | 手術手技あたり 1 | CMS §482.51 で必須 |
| B | Admission H&P | 34117-2 | 入院あたり 1 | 標準 US 入院文書 |
| B | Procedure Note | 28570-0 | 入院あたり 0..N | 臨床的に有意な侵襲的ベッドサイド手技のみ |

Procedure Note スコープは正式なノートを要求する **8 つの侵襲的
ベッドサイド手技** に制限: `central_line`、`lumbar_puncture`、
`thoracentesis`、`paracentesis`、`chest_tube`、`intubation`、
`bronchoscopy`、`cardioversion`。低複雑度ベッドサイド手技 (尿カテ
ーテル、NG チューブ、心エコー、輸血、透析、動脈ライン、創傷
debridement) は看護または補助レコードに文書化され、独立した
DocumentReference を produce しない。

Progress Note (LOINC 11506-3) は第 1 段階に含めない。実世界の progress note は構造化 vitals/labs/MAR データと ~80% 重複し、全入院日で生成すると最小限の追加研究価値のために token コストを 1 桁膨張させるためである。テンプレート経路で生成される (`clinosim/modules/document/reference_data/document_type_specs.yaml` の `progress_note`)。文書タイプの全一覧はそのファイルにある。

### 保存形式: narrative CIF

新しい型 `ClinicalDocument` (`clinosim/types/clinical.py`) が 1
臨床文書を表現する。以下の下に文書あたり 1 JSON ファイルとして
書かれる:

```
cif/narratives/<version_id>/documents/<encounter_id>/<task_type>[_suffix].json
```

各ファイルは以下を含む:
- **Identity** — document_id、task_type、LOINC コード
- **References** — patient_id、encounter_id、author_practitioner_id、
  related_procedure_id
- **Timing** — authored_datetime、period_start、period_end
- **Content** — language、content_type、text
- **Provenance** — text_source (llm/template/cache/none)、
  llm_model、llm_provider、input/output tokens、prompt_version、
  cache_hit、generated_at、fallback_reason

document_generator は各 encounter に対して決定的な事実リストを
(`hospital_course_extractor` 経由で) 抽出し、それらを `${variables}`
として LLM prompt に渡す。これは LLM を honest に保つ: それは事実
を捏造するのではなく narrate する。

### FHIR DocumentReference マッピング

```
DocumentReference.id          = <document_id>
  .status                     = "current"
  .docStatus                  = "final"
  .type.coding                = LOINC コード + display (clinosim.codes 経由で解決)
  .category                   = us-core-documentreference-category: clinical-note
  .subject                    = Patient/<patient_id>
  .date                       = authored_datetime
  .author                     = Practitioner/<author_practitioner_id>
  .content[0].attachment
      .contentType            = text/plain; charset=utf-8
      .language               = en | ja
      .data                   = base64(text)
      .size                   = バイト長
      .hash                   = base64(sha1(text))
  .context.encounter          = Encounter/<encounter_id>
  .context.period             = { start, end }
  .context.related            = Procedure/<related_procedure_id>  (operative/procedure)
```

空文書 (Stage 2 テキストなしの Stage 1 stub) は **emit されない**
— 空 attachment データ付き DocumentReference は下流 consumer に
無用で、`clinical-note` category attachment が示唆する FHIR
profile に違反する。

---

## 8. LLM サービスアーキテクチャ: プラガブルプロバイダ + YAML プロンプト

### 問題

Milestone 0 の `llm_service` はローカル Ollama のみをサポートし、
全プロンプトが `engine._build_prompt()` にハードコードされていた。
新プロバイダ追加は `engine.py` 編集を要求し、新言語追加は Python
コード編集を要求し、新文書型追加は両方を要求した。Bedrock は
一切実装されていなかった。レスポンス cache なしで、Stage 2 の
再実行は常に LLM を再呼び出しした。

### 決定 (AD-39、AD-40、AD-41)

**AD-39 — LLM プロバイダプラグイン registry。**
プロバイダは `clinosim/modules/llm_service/providers/` にサブ
パッケージとして存在する。各プロバイダは `LLMProvider` Protocol
を実装する (構造的型付け、継承なし):

```python
class LLMProvider(Protocol):
    def complete(self, prompt, model, max_tokens, system_prompt,
                 temperature=0.4, stop_sequences=None) -> ProviderResponse: ...
    def health_check(self) -> bool: ...
```

`providers/__init__.py` の registry はプロバイダキー (`ollama`、
`bedrock`、`mock`、`local`、後に追加された `vllm` / `openai_compatible`) をビルダー callable にマップする。
サードパーティコードは `register_provider(name, builder)` 経由で
clinosim ソースを触らずに registry を拡張可能。

新しい `factory.build_from_config_file(path)` は
`llm_service.yaml` を読み、`judgment:` と `narrative:` セクション
用に適切なプロバイダをビルドし、完全に配線された `LLMService` を
返す。Bedrock プロバイダは `boto3` を遅延 import するので、
Bedrock を使わないユーザは install する必要がない。

**AD-40 — 言語別 YAML ファイルとしてのプロンプトテンプレート。**
プロンプトは `clinosim/modules/llm_service/prompts/<language>/<task_type>.yaml`
配下に存在 (実装では文書別プロンプトは言語ごとに 2 ファイル —
`narrative_seed_bundle.yaml` と section 単位 fallback の `narrative_seed.yaml` —
に統合済。以下の例は当初設計):

```yaml
task_type: discharge_summary
version: 1
max_tokens: 2000
temperature: 0.4
system: |
  You are an attending physician writing a comprehensive discharge summary ...
user_template: |
  Patient: ${age}yo ${sex}
  Admission date: ${admission_date}
  ...
```

`PromptRegistry.get(task_type, language)` は spec を lazy にロード
+ cache する。レンダリングは Python 標準ライブラリの
`string.Template` を使用 (外部依存ゼロ)、user template には
`substitute()` (missing key で raise — fail loud)、system prompt
には `safe_substitute()` (自然言語コンテンツに偶発的な `${...}`
シーケンスが含まれうる)。

言語 fallback は codes モジュールの挙動を mirror: `ja/<task>.yaml`
が missing なら registry は `en/<task>.yaml` にフォールバックし、
PromptSpec の `language` field 経由でログ。

理由:
- **臨床医編集可能** — 非プログラマが Python コードに触らず
  prompt 品質を改善可能。
- **言語追加はフォルダで、PR レビューではない** — ドイツ語追加
  は `prompts/de/*.yaml` 作成のみ、engine 変更なし。
- **バージョニング + A/B テスト** — `version:` field は各生成
  文書に記録され、再現性と制御された rollout を可能にする。
- **JUDGMENT English-only 不変条件 (AD-13)** は yaml-tree レベル
  で強制: 英語プロンプトのみを judgment task 配下に配置。

**AD-41 — LLM レスポンス用 SHA256 disk cache。**
`clinosim/modules/llm_service/cache.py` の `PromptCache` は
cached レスポンスあたり 1 JSON ファイルを保存、
`SHA256(system || user || model)` でキー付け。エントリは成功した
プロバイダ呼び出し後に `LLMService._llm_generate` により書かれ、
cache が有効なとき全プロバイダ呼び出し前に read される。

理由:
- **再現性 (AD-16)** — 同一入力と同一 seed での Stage 2 再実行
  は byte-identical 出力を produce。
- **コスト制御** — Bedrock Claude Sonnet の 5,000 患者データ
  セット実行は 1 実行あたり $1–5 のオーダー; cache hit で
  再実行が無料。
- **部分再実行復旧** — Stage 2 が中断された場合、まだ cache
  されていない文書についてのみ LLM を再呼び出しして再開。

Cache 位置はデフォルトで `<cif>/narratives/<version>/cache/` また
は YAML config の明示的 `cache.directory`。Cache は template と
mock モードで無効化。

### データモデル: LLMService.complete_prompt

`LLMService.complete_prompt(system, user, *, language, task_type,
max_tokens=None, temperature=None)` が唯一の公開呼び出し経路。呼び出し側
(`clinosim narrate` の narrative パイプライン) が
`prompts/<language>/narrative_seed_bundle.yaml` / `narrative_seed.yaml`
から自前でプロンプトを組み立て、サービスはタスク区分による provider 選択、
リトライ、`PromptCache`、token 計上を担う。テンプレートへの fallback は
行わず、失敗時は `LLMCompletionError` を送出し、fallback は呼び出し側が
判断する。

返される `LLMResponse` は以下を carry:
- `text`
- `source` — `llm` | `cache`
- `model` / `provider` — provenance
- `input_tokens` / `output_tokens`
- `cache_hit` — `PromptCache` から serve されたとき True
- `finish_reason` — provider の停止理由 (切り詰め時は `length` 等)

narrative パイプラインは各文書を生成した generator を
`ClinicalDocument.narrative.generator` / `generator_metadata` に記録し、
narrative CIF manifest が実行単位の generator 設定を持つ。

---

## 9. 時限 state パターン — `TemporalStatePeriod` (AD-71)

### Problem

いくつかの臨床事実は `PersonRecord.chronic_conditions` (フラットな
`list[str]` の ICD code) には収まりが悪い。**開始と outcome を持つ
時限エピソード** であり、慢性状態ではないため:

- **妊娠** — 40 週の active state、分娩または中絶で閉じる、繰り返し
  発生しうる (多産)。
- **がん active treatment** — 数ヶ月にわたる FOLFOX / Trastuzumab
  コース、完了 / 寛解 / 中止で閉じる。
- **抗凝固コース** — DVT 予防の 3 ヶ月ワルファリンコース、明確な
  終了日を持つ。
- **encounter 後モニタリング** — 期限のある INR チェック窓。
- **寛解** — active treatment 終了後の「cancer-free follow-up」窓。

妊娠を慢性状態として扱う (Z34 がシミュレーション期間全体にわたり problem list に載る) と、3 つのバグが生じる:

1. **意味的に誤り** — Z34 problem-list-item emit は生涯にわたる慢性
   状態を示唆するが、Z34 は「正常妊娠の管理のための encounter」 —
   来院理由であり慢性診断ではない。
2. **時間的に誤り** — 女性が実際に妊娠していたかに関わらず、Day 0
   から sim cursor まで active のまま。妊娠中サプリ (葉酸、鉄剤)
   が非妊娠期間にも emit されていた。
3. **統計的に誤り** — Z34 は ~18 % (20-34 JP) で sample され、
   Z34 年毎に ~1 分娩を生成。実際の MHLW / CDC 年齢帯別出生率は同
   年齢帯で ~5-10 %。多年 sim で obstetric activity が過剰 emit。

### Decision (AD-71)

**慢性状態と区別される、人が経過する時限的な臨床 / biographical
state** を表現する汎用 `TemporalStatePeriod` dataclass を導入。
`PersonRecord.state_periods` (Layer 1) と `PatientProfile.state_periods`
(Layer 2) の両方に attach、lifecycle generator が呼ぶ query API
(`has_active_state`、`get_active_state`、`state_history`) を提供する。

```python
@dataclass
class TemporalStatePeriod:
    state_type: str                # "pregnancy" | "cancer_treatment" | "acute_med_course" | …
    start_date: date
    end_date: date | None = None   # None = まだ open
    outcome: str = ""              # "delivered" | "aborted" | "completed" | …
    metadata: dict[str, Any] = field(default_factory=dict)  # state 固有 field
    period_seq: int = 0            # (person, state_type) 毎の 0-indexed
```

**Semantic contract:**
- `start_date` inclusive、`end_date` set 時は inclusive。
- `(person, state_type)` あたり同時に高々 1 つの active period を
  仮定 (妊娠は生物学的に成立; 他の lifecycle state も arrive 時に
  成立する想定)。
- `metadata` は state 固有の structured field を carry。妊娠なら:
  `lmp`、`edd`、`planned_delivery_date`、`delivered_on` (または
  `abortion_date` + `abortion_dx`)。

**Generator contract (state_type ごと):**
- 1 つの owner モジュールが state の `state_periods` に書く。妊娠 =
  `modules/population/_pregnancy.py::_pregnancy_lifecycle_events` (`population/engine.py` façade から re-export)。
- Draw はスコープにある stream から引く (妊娠は人ごとのカレンダー
  stream から引く; がんは `chemotherapy_regimen_seed(person_id,
  cancer_code)` で、activator も同じ値を導く)。
- Owner が遷移条件で period を open し、終了条件で close、close 時に
  `outcome` と `end_date` を書き、`person.state_periods` に append。

**FHIR emit contract:**
- Downstream emit adapter が `state_history(state_type)` を読む
  (post-`asdict()` では `record["patient"]["state_periods"]`)、
  Condition / Observation / Procedure などの「これは 1 回起こって
  今は close されている」semantic のリソースを導出 — Z37 過去出産
  マーカーが典型例。

### なぜ `chronic_conditions` にそのまま残さないのか

`chronic_conditions` は fixed schema (flat `list[str]`) を持ち、その
consumer (FHIR problem-list emit、慢性 followup dispatch、慢性薬剤
activator) は「code が list にあれば患者はその慢性状態を今、永久に
持っている」と仮定している。時限エピソードはこの仮定を 3 つの site
で同時に破り、それを per-code の特殊ケースで pave over すると、
産科読者にしか意味のない unbounded な code path を生む。明確な
lifecycle contract を持つ別データ構造にすることで、新しい lifecycle
state 毎に **1 つの owner + 1 つの emit adapter** で着地でき、
「産科」や「がん」の concern を chronic list の全 consumer に散らす
ことを避けられる。

### RNG cursor 保全 (byte-diff 安全性)

demographics `chronic_prevalence` yaml は Z34 (と過去出産マーカー
Z37) を引き続き列挙し、Bernoulli 反復順が非産科 code で shift しない
ようにする。ただし sampling loop は当該 code の draw を no-op consume
する — `rng.random()` call は行い cursor は進めるが、code は
`chronic_conditions` に append しない。フィルタは
`modules/population/engine.py::_STATE_PERIOD_CHRONIC_CODES`。

### 現在の consumer

| Consumer | 読み取り元 | 目的 |
| --- | --- | --- |
| `_pregnancy_lifecycle_events` | 自らの `state_periods` 書き込み | 年 N+1 の `get_active_state` short-circuit で Bernoulli skip; 年 N の period が年境界を carry |
| `activator.py::activate_patient` | `person.state_periods` | 妊娠履歴 non-empty で med-derivation 入力に葉酸 + 鉄剤を注入 |
| `_build_conditions` (FHIR) | `record["patient"]["state_periods"]` | delivered pregnancy period 毎に Z37 problem-list-item Condition を emit |
| `tests/integration/test_pregnancy_lifecycle_e2e.py` | patient CIF record | 生物学 invariant を assert (Z34 problem-list なし; 産褥は分娩後; 男性 / 未成年 / 閉経後は妊娠 period ゼロ) |

### Reference

- Types: `clinosim/types/patient.py::TemporalStatePeriod`
- Query API: `clinosim/types/population.py::PersonRecord.has_active_state / get_active_state / state_history`
- Generator: `clinosim/modules/population/_pregnancy.py::_pregnancy_lifecycle_events` (`clinosim/modules/population/engine.py` façade から re-export)
- FHIR adapter: `clinosim/modules/output/fhir_r4/conditions/conditions.py` (past-pregnancies block)
- Config: `clinosim/locale/shared/perinatal.yaml::lifecycle`

---
