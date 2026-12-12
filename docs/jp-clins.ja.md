# JP-CLINS プロファイル対応

clinosim は `country=JP` コホートに対し **JP-CLINS (電子カルテ情報
共有サービス) プロファイル URL** 付きの FHIR R4 リソースを emit
します。本ドキュメントは PR1 で有効化された 6 情報項目を対象とし
ます; 3 種類の Composition (退院時サマリー / 診療情報提供書 / opt-in
健康診断結果報告書) は PR2 と PR3 で追加されます。

jpfhir.jp JP-CLINS **v1.13.0** (2026-08-31、現時点の CI pin —
`clinosim/codes/sources.yaml`) に対して検証済。
<https://jpfhir.jp/fhir/clins/igv1/artifacts.html> 参照。
StructureDefinition canonical URL は v1.12.0 (2026-02-16) baseline
から未変更。v1.13.0 の追加は **9 新規 ValueSet** (hepatitis serology
+ labo split) に限定された terminology-only の additive 追加であり、
本ドキュメントの emit path 記述はすべて維持されます。

## JP-CLINS パッケージの導入 (JP 生成に必須)

`--country JP` と JP データセットプリセット (`jp-100` / `jp-1000`) は、
JP-CLINS の検体検査コーディング (eCS StructureDefinition と JLAC10 17 桁
の CoreLabo / InfectionLabo CodeSystem) を、公式 FHIR パッケージから実行時
に読み込みます。パッケージは jpfhir.jp が CC0-1.0 で公開しています。
リポジトリにも PyPI パッケージにも **同梱されていない** ので、利用者自身で
一度導入してください。

```bash
clinosim terminology fetch --country jp
```

このコマンドは下の 2 つのパッケージをダウンロードし、各ダウンロードの SHA256 と
`package.json` のバージョンを検証して、clinosim のキャッシュ
(`$CLINOSIM_TERMINOLOGY_DIR`、無ければユーザーのキャッシュディレクトリ。
`clinosim terminology status --country jp` で確認できます) に導入します。
これだけで十分で、JP 実行はそこから見つけます。Java も `fhir` CLI も使いません。

| パッケージ | バージョン | ダウンロード | SHA256 |
|---|---|---|---|
| `clinical-information-sharing` (JP-CLINS) | 1.13.0 | <https://jpfhir.jp/fhir/clins/igv1.13.0/package.tgz> | `37ac6859086a16d276fabfb43616d127d40e326d78ceaf03a977705cc9c9a1cc` |
| `jpfhir-terminology` | 2.2606.0 | <https://jpfhir.jp/fhir/core/terminology/igv-2.2606.0/package.tgz> | `831b1f6ce5c3d7712ea5d167cb371c87dbf3ea08e70f29267d80acd508becaff` |

pin しているのはチャンネル URL (`igv1`) ではなくバージョン付き URL
(`igv1.13.0`) です。2026-12-12 時点で両者は 1.13.0 の異なる tarball を配信して
おり、チャンネルは動き得ます。チャンネル URL の tarball はフォールバックとして
受け付けます (その SHA256 も manifest にあります)。URL・バージョン・SHA256 の
pin は `clinosim/codes/sources.yaml` にだけあり、CI とリリース済み JP データセット
が使うものです。同じバージョンならリリース済み JP プリセットと同じバイト列が
得られます。

ネットワークが無い場合は、パッケージファイルのディレクトリ
(`CLINOSIM_JP_CLINS_PKG_DIR`) か `fhir` CLI キャッシュ
(`~/.fhir/packages/<id>#<version>/package/`) も使えます。探索順は
`docs/design-guides/terminology-sources-spec.md` の第 4 節にあります。

パッケージが無いと JP 実行はエラー終了します。`--allow-legacy` /
`CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1` はテストハーネス用の逃げ道に限られ
(JP-CLINS 非準拠の旧 5 桁 JLAC10 コードを出力します)、データ生成には使わ
ないでください。

## スコープ

急性期病院 EHR/EMR データ生成、`country=JP`。

### 6 情報項目 / 5 プロファイル (PR1)

「6 情報項目」ドメイン概念は **5 つの JP-CLINS eCS
StructureDefinition プロファイル** に対応します — 傷病名と
感染症は同じ `JP_Condition_eCS` プロファイルを共有 (別個の感染症
プロファイルなし)、DiagnosticReport は JP-CLINS スコープに **含まれ
ない** (検査結果は Observation.LabResult としてのみ emit)。

country=JP コホートの各リソース型は、既存の JP Core プロファイルと
ともに `meta.profile[]` に JP-CLINS eCS プロファイル URL を保持:

| 情報 | Resource | JP-CLINS プロファイル URL |
| --- | --- | --- |
| 傷病名 + 感染症 | Condition | `.../JP_Condition_eCS` |
| アレルギー | AllergyIntolerance | `.../JP_AllergyIntolerance_eCS` |
| 検査 | Observation (category=laboratory) | `.../JP_Observation_LabResult_eCS` |
| 処方 | MedicationRequest | `.../JP_MedicationRequest_eCS` |
| 処置 | Procedure | `.../JP_Procedure_eCS` |

6 情報項目以外にも以下の eCS プロファイルを付与 (Issue #745 と
Patient / Organization の emitter):

| Resource | JP-CLINS プロファイル URL |
| --- | --- |
| Patient | `.../JP_Patient_eCS` |
| Organization (ルートの `hospital-main` と紹介先の外部病院のみ。診療科 Organization は対象外) | `.../JP_Organization_eCS` |
| DocumentReference | `.../JP_DocumentReference_eCS` |
| Immunization | `.../JP_Immunization_eCS` |
| Device | `.../JP_Device_eCS` |
| DeviceUseStatement | `.../JP_DeviceUseStatement_eCS` |
| Encounter (適合するもののみ。下のフィルタ参照、Issue #3148) | `.../JP_Encounter_eCS` |
| Practitioner (`meta.lastUpdated` 付き、Issue #3148) | `.../JP_Practitioner_eCS` |

リソース型 → URL の表は `clinosim/codes/data/fhir-profiles-jp-clins.yaml`
にあり、`clinosim/modules/output/fhir_r4/post_process/profile.py` の
`_apply_jp_clins_profile` が付与 (Patient と上記 Organization は
emitter 内で直接 eCS URL を付与)。

URL ルート: `http://jpfhir.jp/fhir/eCS/StructureDefinition/`

**フィルタ:**

- Observation: `category.coding[].code == "laboratory"` の場合のみ —
  vital sign は JP Core プロファイルのみ保持。
- MedicationRequest: eCS 制約 (`dosageInstruction` min=1) を満たせる
  場合のみ — 用量・経路を持たない退院時 / 外来継続処方は JP Core
  プロファイルのみ保持。
- Encounter: 終了済みで `length` が日単位 (または無し)、`class` /
  `reasonCode` / `location` がプロファイルの必須要素を持つ場合のみ
  (`_encounter_satisfies_ecs`)。eCS は `hospitalization` があれば
  `dischargeDisposition` に JP discharge-disposition 値セット (DPC の
  退院時転帰。CodeSystem は `element_rules` の
  `discharge_disposition_system`) の coding をちょうど 1 つ、
  `admitSource` を記載するならその coding を必須とする。終了した JP の
  入院は DPC の退院時転帰を持つ (Issue #3150) ので eCS を宣言する
  (Issue #3174)。入院中の Encounter と、退院先が HL7 の退院先コードの
  救急などの Encounter は JP Core のまま。eCS は
  `length` を日単位 (code `d`、unit `日`) に固定する (`fhir-profiles-jp-clins.yaml` の
  `element_rules`、Issue #3158): eCS を宣言する Encounter は 1 日以上の
  滞在を日単位で示し、1 日未満の受診は `length` を省く (`period` が
  所要時間を持つ)。

**JP-CLINS v1.13.0 対象外** (JP Core プロファイルのみで emit、
JP-CLINS URL 非追加):

- DiagnosticReport (全 category)
- Observation vital-signs / social-history / survey / imaging
- Encounter / Practitioner / PractitionerRole / Coverage /
  FamilyMemberHistory / MedicationAdministration 等 (JP Core が適用基底)

## JP-CLINS パッケージの入手

JP-CLINS と jpfhir-terminology のパッケージは同梱しない。`clinosim simulate --country JP` はこれらを必要とする (無いと終了コード 2 で止まる)。最初に一度だけ取得する。

```bash
clinosim terminology fetch --country jp     # ダウンロード、SHA256 と版の検証、キャッシュへ配置
clinosim terminology status --country jp    # 何がどこに入っているか
```

保存先は `$CLINOSIM_TERMINOLOGY_DIR`、なければプラットフォームのユーザーキャッシュ (macOS は `~/Library/Caches/clinosim/terminology`)。解決順は `$CLINOSIM_JP_CLINS_PKG_DIR` (パッケージのファイルを置いたディレクトリ)、clinosim のキャッシュ、`~/.fhir/packages`。版は `clinosim/codes/sources.yaml` に固定している ([仕様](design-guides/terminology-sources-spec.ja.md))。`--with-validation` を付けると validator だけが使う JP Core と JP-eCheckup も取得する。

## 例

```json
{
  "resourceType": "MedicationRequest",
  "meta": {
    "profile": [
      "http://jpfhir.jp/fhir/core/StructureDefinition/JP_MedicationRequest",
      "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_MedicationRequest_eCS"
    ]
  },
  "medicationCodeableConcept": {
    "coding": [{
      "system": "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code",
      "code": "6113005F1023",
      "display": "セフトリアキソンナトリウム注1g"
    }]
  }
}
```

## JP-CLINS 退院時サマリー Composition (PR2a)

`country=JP` の inpatient / icu / rehab_inpatient 退院エンカウンター
全てに対し、clinosim は `JP_Composition_eDischargeSummary` (v1.13.0)
準拠の Composition リソースを emit:

- `Composition.meta.profile` に
  `http://jpfhir.jp/fhir/eDischargeSummary/StructureDefinition/JP_Composition_eDischargeSummary`
  を含める
- `Composition.type.coding[0].system` =
  `http://jpfhir.jp/fhir/Common/CodeSystem/doc-typecodes`、
  code = `18842-5`、display = `退院時サマリー` (coding は 1 件のみ、
  別個の LOINC coding はなし)。
- `Composition.section` は 1 つの nested tree:
  - **300** 構造情報セクション
    - **312** 入院理由セクション
    - **322** 入院時詳細セクション
    - **342** 入院時診断セクション
    - **352** 主訴セクション
    - **360** 現病歴セクション
    - **333** 入院中経過セクション
    - **324** 退院時詳細セクション
    - **344** 退院時診断セクション
    - **444** 退院時投薬指示セクション
    - **424** 退院時方針指示セクション
- `section.code.system` =
  `http://jpfhir.jp/fhir/clins/CodeSystem/document-section`
- `section.text.div` はテンプレート narrative パスにより日本語で
  生成。β-JP-1 で任意に LLM 生成コンテンツに置換可能 (drop-in seam)。

**US パスは不変。** 英語 6 セクション退院サマリー Composition
(`admission_summary` / `hospital_course` / `discharge_diagnoses` /
`discharge_medications` / `discharge_instructions` / `follow_up`、
LOINC-only type coding、JP-CLINS URL なし) は `country=US` で不変
emit。

**多 locale 分離。** US NDJSON 出力には JP CodeSystem URI、
`http://jpfhir.jp/fhir/*` URL prefix、日本語テキストは一切含まれない。
統合テスト
`tests/integration/test_jp_clins_composition_ds_end_to_end.py::test_us_p50_has_no_japanese_language_leakage`
が全 US NDJSON ファイルを byte-by-byte で JP シグナルをスキャン — この
check が本 PR で修正された既存の `build_reference_range` JP Core
extension leak を浮上させた。

## JP-CLINS 診療情報提供書 Composition (PR2b)

`country=JP` の inpatient / icu / rehab_inpatient 退院エンカウンター
の決定的 20% サブセットに対し、clinosim は
`JP_Composition_eReferral` (v1.13.0) 準拠の **診療情報提供書
(referral note)** Composition を emit:

- Emission 率: 20% (実務急性期病院ベンチマーク)。
  `(encounter_id, patient_id)` の安定 hash で制御 (同 seed → 同一
  referral-note 発行サブセット、新規 RNG allocation なし)。
- `Composition.meta.profile` に
  `http://jpfhir.jp/fhir/eReferral/StructureDefinition/JP_Composition_eReferral`
  を含める
- `Composition.type.coding[0]` = `{system: doc-typecodes, code: 57133-1,
  display: 診療情報提供書}` (coding は 1 件のみ、別個の LOINC coding はなし)。
- `Composition.section` は 2 レベル tree:
  - Top-level: **920** 紹介元 / **910** 紹介先 / **300** 構造情報
  - 300 の下: **950** 紹介目的 / **340** 傷病名・主訴 /
    **360** 現病歴。続けて、文書に内容があれば任意の **370** 既往歴 / **550** 家族歴 /
    **330** 臨床経過 / **620** 検査結果 (異常検査・画像所見・培養) /
    **430** 投薬指示。300 の後に最上位の **220** 備考・連絡情報
    (アレルギー・コードステータス) (JP-CLINS document-section
    CodeSystem の REF 系コード; profile の `clinicalCourseSection` /
    `examsStudySection` / `medicationSection`)

シミュレーション近似:
- **紹介元** = 当院 (clinosim は単一施設をシミュレート)。
- **紹介先** = `clinosim/locale/jp/external_organizations.yaml` から
  `(patient_id, encounter_id)` の sha256 で決定的に選んだ外部病院。
  参照された病院はそれぞれ `Organization` リソースとして emit
  (`clinosim/modules/output/fhir_r4/documents/referral_orgs.py`)。
- **紹介目的** = 継続加療、入院中にリハビリテーションを実施した場合は
  リハビリテーション継続 (紹介先は常に他院なので、院内の他科紹介は
  書かない)。院内死亡の入院では診療情報提供書を出さない。
- **臨床経過 / 検査結果 / 投薬指示** = 退院時サマリーの入院経過 (検査結果
  の文を除く)・主な異常検査結果の文・退院処方を再利用。現病歴は入院時
  ROS を含めない。
- **傷病名・主訴** = エンカウンター診断リスト (code + 日本語 display)
  と疾患 YAML の chief complaint を結合。
- **現病歴** = `disease_protocol.narrative.hpi_template` 由来の HPI
  (退院時サマリーの present_illness セクションと同ソース)。

**US パス**: 診療情報提供書は `country=US` で emit しない
(`countries_supported: [jp]`)。US 臨床実践では通常の紹介状を使用し、
JP-CLINS eReferral プロファイルは使わない。

## JP-eCheckup 健診結果報告書 Composition (PR3、opt-in)

`country=JP` かつ `SimulatorConfig.modules["health_checkup"]=True` の
場合、健診エンカウンターに対し **健診結果報告書 (health checkup
report)** Composition を `JP_Composition_eCheckupGeneral`
(JP-eCheckup General v1.7.0) 準拠で emit。急性期病院想定を維持する
ため **default off**。

Note: 健診 IG は JP-CLINS と別に発行 (JP-eCheckup General v1.7.0、
2026-02-16)。canonical URL は `/fhir/eCheckup/` 配下で、CodeSystem
も別 (section-code は 5 桁数値、JP-CLINS の 3 桁とは異なる)。

- `Composition.meta.profile` =
  `http://jpfhir.jp/fhir/eCheckup/StructureDefinition/JP_Composition_eCheckupGeneral`
- `Composition.type.coding[0]` = `{system: doc-typecodes, code: 53576-5,
  display: 検診・健診報告書}`。LOINC coding も secondary で併存。
- `Composition.section` は flat 2 個 (nesting なし):
  - **01031** 事業者健診検査結果セクション
  - **01032** 事業者健診問診結果セクション
- `section.code.system` =
  `http://jpfhir.jp/fhir/eCheckup/CodeSystem/section-code`
- 参照先 (Issue #3155): `Composition.author` は報告医と病院 Organization
  `hospital-main` の 2 件で、`hospital-main` は `custodian` も兼ねる (住所に
  `locale/jp/facility_identity.yaml` の `postal_code` を持つ)。`event.detail` は
  健診 Encounter を参照する。健診 Encounter は
  `locale/jp/encounter_type_profiles.yaml` のとおり `JP_Encounter_eCheckupGeneral`
  に従う: `class` = `encounter-category#checkup` 健診、`meta.lastUpdated` =
  受診終了時刻、`serviceProvider` = `hospital-main` (同プロファイルの
  Organization は `partOf` を禁じるため健診センター部門ではない)。
  `JP_Encounter_eCS` は `class.system` を v3 ActCode に固定するので健診
  Encounter は eCS を宣言せず、その結果 (`JP_Observation_eCheckupGeneral` を
  宣言) も、`encounter` に eCS の Encounter を求める
  `JP_Observation_LabResult_eCS` を宣言しない。subject の Patient の適合は
  Issue #3182 で扱う。

**対象範囲 (scope)**:
- 3 健診種別すべて対応 (sub-PR-D、2026-07-13):
  - **事業者健診** (occupational、40-64 歳): section 01031 + 01032
  - **特定健診** (specific、65-74 歳): section 01011 + 01012
  - **広域連合健診** (regional_union、75 歳以上): section 01021 + 01022

  種別選定は `_pick_checkup_type(age)` による age-based 決定的マッピ
  ング。MVP は年齢帯単一 dispatch (実務では 40-64 歳の保険加入者は
  特定健診対象になる場合もあるが、simulation では単純化)。将来:
  保険種別 / 就業状態を参照した精緻化余地あり。ClinicalDocument に
  `checkup_type: str` field を追加 (sub-PR-D)、Composition builder
  が dispatch。
- section content は個別化済 (sub-PR-B、2026-07-13):
  - **01031 検査結果**: record.lab_results から 5 項目 (BMI /
    収縮期 BP / 拡張期 BP / HbA1c / LDL) の実測値を拾い、法定健診
    基準で A/B/C/D 判定を組み立てる。総合判定は各項目の最悪 grade。
  - **01032 問診結果**: PatientProfile 参照で個別化
    (chronic_conditions → 既往歴、current_medications → 服薬、
    smoking_status/alcohol_use → 生活習慣)。慢性疾患保有時は
    「継続経過観察を要す」判定。
    同 section は、記録から答えられる問診項目ごとに `JP_Observation_eCheckupGeneral` を 1 件参照する (Issue #3163、`locale/jp/checkup_questionnaire.yaml`): 服薬1-3 (血圧・血糖・脂質の薬、現在の服薬から)、既往歴1-3 (脳血管・心血管・腎疾患、健診日までに発症した慢性疾患から)、喫煙 (喫煙状況から)。健診項目コード (urn:oid:1.2.392.200119.6.1005) と付属２ XML用特定健診項目情報 Ver.4 の結果コード (はい・いいえ 1.2.392.200119.6.2003、喫煙習慣 1.2.392.200119.6.24060) で符号化し、広域連合の報告 (後期質問票) は「あなたはたばこを吸いますか(後期)」(1.2.392.200119.6.19120) を持つ。乱数は使わず、記録から答えられない項目は出力しない。
- **健診 encounter 生成 module** (sub-PR-A、2026-07-13 で追加):
  `clinosim/modules/health_checkup/` の POST_RECORDS enricher が
  `SimulatorConfig.modules["health_checkup"]=True` + country=JP 時に
  発火。40 歳以上の成人患者から SHA-256 hash-based 決定的 30% サブ
  セットを選び、各患者に 1 CHECKUP encounter (1 日完結) + 法定健診
  5 項目 ObservationRecord + HEALTH_CHECKUP_REPORT stub を追加する。
  narrative content は Stage 2 の TemplateNarrativePass が populate、
  FHIR emit は `_build_jp_echeckup_general_composition` が担う。
- **法定健診 5 項目の実測値個別化 (sub-PR-B 高度化、2026-07-13)**:
  かつては固定値 (BMI 22.5 / SBP 118 / DBP 76 / HbA1c 5.4 /
  LDL 118) だったが、`_derive_checkup_values(patient, rng)` が
  PatientProfile と chronic_conditions を反映するよう改修:
  - **BMI** = `patient.bmi` + 測定日変動 (sd 0.3 kg/m²)
  - **SBP/DBP** = `patient.baseline_vitals` を base に日間変動
    (sd 5.0/3.5 mmHg)。高血圧 (I10) は FP-I10 (2026-07-06) で
    baseline_vitals に反映済み
  - **HbA1c** = 糖尿病 (E10/E11) 保有時は年次の longitudinal HbA1c
    潜在値 (`hba1c_latent_at`) + noise。longitudinal 履歴が無い患者に
    限り `hba1c_from_glycemic_control` にフォールバック。非 DM は
    `HBA1C_NONDM_BASE` + 年齢係数 0.003 + noise
  - **LDL** = `patient_lipid_panel` による患者の真の LDL (入院・外来の
    検査値と同じ脂質状態、スタチン効果込み) + 測定ノイズ
  - RNG は `ENRICHER_SEED_OFFSETS["health_checkup"] = 0x4843` から
    `derive_sub_seed(master, offset, patient_id)` で per-patient に
    確定。同 seed + 同 patient で byte-identical (AD-16 準拠)
  - `OrderResult.interpretation` ("N"/"H") と `reference_range` も
    LOINC 別に `_interp_for` で付与、"H" フラグは renderer の
    A/B/C/D 判定と整合

**US path**: 健診 opt-in flag は US では発火しない
(`countries_supported: [jp]` により spec 側で JP に限定)。

### DocumentReference wrapper (sub-PR-E、2026-07-13)

HEALTH_CHECKUP_REPORT の Composition と併存する DocumentReference
を追加発行:

- **対象**: `ClinicalDocument.task_type == "health_checkup_report"`
  かつ `format_type == "composition"` (discharge_summary /
  referral_note は emit しない)
- **id 命名**: `drf-<document_id>` (Composition の id と衝突しない
  prefix)
- **参照**: `relatesTo=[{code:"transforms", target: Composition/<id>}]`
- **content**: narrative.text (空なら sections 値 join) を base64
  で添付
- **category**: JP-eCheckup doc-typecodes `eCheckupGeneral` (健診
  結果報告書)
- **encounter context**: `Encounter/CHK-<pid>-<seq>` に紐付け
- **custodian**: `Organization/hospital-main`
- **byte-diff invariant**: JP かつ opt-in 有効時のみ emit、
  reproduce.sh の default runs は影響なし (既に確認済み)

実 EHR 交換シナリオ: Composition = 構造化 (section で保持)、
DocumentReference = portable な wrapper。事業所 ⇄ 保険者 ⇄ 実施機関
間の交換で DocumentReference を使うことが多いため、両者併存が
JP-eCheckup interchange の標準形。

## JP FHIR Validator Bridge (PR3 sub-PR-C、2026-07-13 高度化)

2026-07-13 で `scripts/validate_jp.sh` と
`.github/workflows/jp-validate.yml` を追加、2026-07-13 で **SHA256
pin + auto-fail gate 化** に高度化しました。**JP 出力を HL7 公式
FHIR Validator で JP Core / JP-CLINS / JP-eCheckup に適合検証** し、
pin mismatch や validation failure で CI が自動 fail します。

### パッケージと pin

validator の jar と IG パッケージ (JP Core、jpfhir-terminology、JP-CLINS、JP-eCheckup) は `clinosim terminology fetch --country jp --with-validation` で取得する。バージョン・URL・SHA256 の pin は `clinosim/codes/sources.yaml` にだけあり (Issue #4815)、SHA256 か `package.json` のバージョンが異なるダウンロードは fetch が失敗させる。

- `clinosim terminology validator --country jp --home DIR` はパッケージを validator の package cache (`<user.home>/.fhir/packages`、`CLINOSIM_JP_VAL_HOME` で変更可) に、IG が依存として宣言する id#version で配置する (`jpfhir-terminology.r4#2.0.0` と `jp-core.r4#1.1.2-clins` はどのレジストリにもない。manifest の `alias_id` / `alias_version`)。`-ig` で渡すものも表示する。
- pin を動かすには manifest を変更する (`docs/design-guides/terminology-sources-spec.ja.md` 第 5 節)。pin ファイルはもう無い。

### 文書 Composition

退院時サマリー・診療情報提供書・健診結果報告書の Composition は、Composition と、それが直接または参照先を介して参照するすべてのリソースを入れた `type: document` の Bundle として検証する (`scripts/fhir_document_bundle.py`、Issue #3147)。entry の slice は参照先リソースの profile を解決して判定されるため、Composition 単体では検証できない。Composition は `meta.profile` に自身の profile を宣言していなければならない。その他のサンプルは単体で各 profile に対して検証する。

### Local 実行

```bash
# サンプル抽出のみ (validator jar 未指定なら skip)
./scripts/validate_jp.sh

# 実際の validator 実行 (要 Java 11+)
clinosim terminology fetch --country jp --with-validation
VALIDATOR_JAR=$(clinosim terminology validator --country jp --jar) \
CLINOSIM_JP_VAL_STRICT=1 \
./scripts/validate_jp.sh
```

環境変数:
- `VALIDATOR_JAR` (必須): HL7 公式 validator jar のパス。
- `CLINOSIM_JP_VAL_STRICT`: `1` で sample 0 抽出
  → exit 1。
- `CLINOSIM_JP_VAL_POPULATION`: default 10
- `CLINOSIM_JP_VAL_SEED`: default 42
- `CLINOSIM_JP_VAL_END`: default 2026-06-30
- `CLINOSIM_JP_VAL_HEALTH`: default "1" (health_checkup opt-in)

### 検証対象 (MVP)

小規模 JP コホート生成後、以下 profile 対応 resource から代表 1 件
を抽出して検証:

- `JP_Condition_eCS`
- `JP_AllergyIntolerance_eCS`
- `JP_Observation_LabResult_eCS` (laboratory category)
- `JP_MedicationRequest_eCS`
- `JP_Procedure_eCS`
- `JP_Composition_eDischargeSummary`
- `JP_Composition_eReferral`
- `JP_Composition_eCheckupGeneral` (health_checkup opt-in 時)

### CI 実行 (auto-fail gate、2026-07-13 高度化)

`.github/workflows/jp-validate.yml`:

- **workflow_dispatch**: `run_validator=true` (default) +
  `strict=true` (default) → fetch 失敗 (SHA256 mismatch) / validator FAIL /
  sample 0 抽出のいずれかで **job が自動 fail**
- **PR label**: `jp-validate` ラベルを付けた PR で自動実行 (default
  STRICT)

CI 時間の浪費を防ぐため、通常の PR CI パイプラインには組み込まず、
必要時のみ手動 or label で回す設計です。

### 将来の高度化余地

- 全 resource 検証 (現状 profile あたり 1 サンプルのみ)
- packages.fhir.org 登録前の JP-CLINS / JP-eCheckup の direct .tgz
  URL 確定と `_PACKAGE_URL` フィールドへの反映
- JP profile violation の granular reporting (現状は tail 5 行のみ)

## 再現性

本レイヤは決定的 — `scripts/reproduce.sh` は country=JP 出力が
独立実行間でバイト同一のまま継続 pass。

## PR1 対象外

spec §1.3 (`docs/history/specs-archive/2026-07-12-p2-13-jp-clins-design.md`)
参照:

- 3 種類の Composition (退院時サマリー / 診療情報提供書 / 健康診断
  結果報告書) — PR2 + PR3
- 健診 encounter 生成 — PR3 opt-in
- 機関間連携 workflow simulation — non-goal

## Deferred improvement candidates

2026-07-13 preflight review で浮上した将来 PR で再訪する価値のある
3 項目。2026-08-10 時点の状況:

- ✅ CLI 動詞 `generate` → `simulate` リネーム + deprecation alias —
  landed; `clinosim/simulator/cli.py` で `generate` は alias として
  残存。
- ✅ `_JP_CORE_PROFILES` shape 統一 (`dict[str, str]` →
  `dict[str, list[str]]`) — landed。表はその後
  `clinosim/codes/data/fhir-profiles-jp-core.yaml` に移り、
  `clinosim/modules/output/fhir_r4/post_process/profile.py` の
  `_apply_jp_core_profile` が付与。
- ⏳ CIF `orders` リスト分割 `medication_orders` / `lab_orders`
  (FHIR resource-type 分離との整合) — 格納リストは依然 `orders`。
  `CIFPatientRecord` には読み取り専用の `medication_orders` /
  `lab_orders` property view のみ存在。

各々は小規模独立リファクタ — P2-13 に折り込むより自身の PR として
届ける方が適切。
