# `fhir_r4/labs/` — 検査 / vitals / microbiology / imaging + ServiceRequest builder

## 概要

検査 + 観測ファミリの FHIR R4 resource 全てを emit (fhir_r4/
subsystem 内で最も JP-locale 特化が重い): `Observation` (labs +
vitals + ABO/RhD + microbiology + 身体計測 + 慢性疾患 stage scale)、`DiagnosticReport`、
`ServiceRequest`、`ImagingStudy`、そして emit 時に JLAC10 五軸
コードを解決する JP-CLINS lab-code loader (`coding_package`) +
dispatcher (`coding_strategy`)。

培養結果 (`_bb_microbiology`、Issue #3039): 菌同定・感受性の Observation と
微生物 DiagnosticReport は検体採取時刻を effective、報告時刻を `issued` と
する。`Specimen.receivedTime` は採取時刻 +
`observation.microbiology.specimen_transport_minutes`。

ポリソムノグラフィーの無呼吸低呼吸指数 (`lib/common.py` の `PROCEDURE_RESULT_ANALYTES`: AHI、Issue #3837) は category `procedure` の Observation で、同様に `specimen`・分析器 `method`・検査用 profile を持たない。ServiceRequest は評価手技、DiagnosticReport はポリソムノグラフィーの報告書 (LOINC 28633-6) である。

質問票の総合点 (`lib/common.py` の `QUESTIONNAIRE_SCORE_ANALYTES`: PHQ-9・GAD-7・C-SSRS・EPDS、Issue #3802) は `survey` の Observation で、`specimen`・分析器 `method`・companion Specimen を持たない。ServiceRequest と DiagnosticReport も検体検査ではなく評価手技 (SNOMED 386053000) で、レポートに検査用 profile は付けない。
質問票の総合点は LOINC の評価尺度コードのみで符号化し (JP-CLINS の未標準化コード・ローカルコードや検査用 profile は付けない)、`performer` は検査技師ではなく臨床医 (オーダ医、無ければ Encounter の担当医) とする (Issue #3807)。

US のバイタルサイン Observation (バイタルと身体計測、Issue #4825) は US Core 9.0.0 のプロファイルを宣言し (`vital_sign_profile_meta`、`lib/profile_meta.py`。LOINC とプロファイルの対応は `codes/data/fhir-profiles-us-core.yaml` の `vital_sign_variant_by_loinc`。専用プロファイルのないバイタルは `us-core-vital-signs`)、それに適合する。SpO2 は LOINC 2708-6 と 59408-5 を持ち、酸素投与中で流量の記録があれば 3151-8 の流量 component を持つ (記録に吸入酸素濃度はないので 3150-0 は出さない)。頭囲は LOINC 9843-4 (全国共通)。身長・体重・BMI・頭囲は、その受診の最初のバイタルセットの `measured_by`、なければ担当医を `performer` に持つ (全国共通)。意識レベルの値は AVPU の段階に対応する SNOMED CT 概念 (`snomed-maps.yaml` の `consciousness_level`)。JP は JP Core プロファイルと SpO2 の単一コーディングのまま。
ABO 式と RhD の Observation (LOINC 883-9, 10331-7) は、オーダに基づく型判定でなく既往の血液型を報告する場合でも常に `laboratory` カテゴリを持つ (既往の型判定は `basedOn` も検査結果 profile の宣言も持たない)。画像オーダの ServiceRequest カテゴリは SNOMED 363679005 の表示 `Imaging` (旧同義語 `Imaging procedure` は validator に指摘される; Issue #4826)。

## Scope

- **In scope**: `_bb_labs` (lab Observation) + `_build_vital_observations`
  (vitals。registry wrapper `_bb_vitals` は
  [`../lib/inline_bb.py`](../lib/inline_bb.py))、`_bb_anthropometrics`
  (身長 / 体重 / BMI / 頭囲、Issue #946)、
  `_bb_stage_scale_observations` (mRS / H&Y / EDSS / CDR stage scale。全て LOINC または SNOMED CT でコード化、
  スコアは UCUM `{score}` の `valueQuantity`、EDSS の帯は `valueRange`、Issue #3598。record ごとに 1 件で id に受診を含むため、各受診が自分の日付の評価を持ち、後の評価を文書が列挙することはない、Issue #4885)、
  `_bb_checkup_questionnaire` (JP 健診の問診回答を JP-eCheckup Observation
  として、Issue #3163)、
  `_bb_diagnostic_reports`、`_bb_service_requests` (canonical 定数
  `SR_ID_PREFIX` + `PLACER_ORDER_NUMBER_SYSTEM` +
  `LAB_CATEGORY_SNOMED` + `LAB_CATEGORY_V2_0074` を保持、
  `order` AD-60 audit plug-in が cross-verify)、`_bb_microbiology`、
  `_bb_imaging_studies` + `_build_imaging_study` + `_build_series` +
  `DICOM_UID_SYSTEM = "urn:dicom:uid"` (`imaging` AD-60 audit が
  cross-verify)、`_bb_blood_type` + `_build_blood_type_obs` +
  `_LOINC_ABO_GROUP = "883-9"` + `_LOINC_RH_GROUP = "10331-7"`
  (Issue #795 RNG-neutral な ABO/RhD Observation。type-and-screen の抗体スクリーニング
  Observation (id prefix `BLOOD_ANTIBODY_SCREEN_OBS_ID_PREFIX = "blood-abs-"`) は
  LOINC + SNOMED のみを持ち、`post_process.profile._is_lab_observation` により
  JP-CLINS eCS lab profile の積み上げから除外される)、`coding_package`
  (JP-CLINS `clinical-information-sharing` package +
  `jpfhir-terminology` package loader、env `CLINOSIM_JP_CLINS_PKG_DIR`
  で override 可)、`coding_strategy` (JP-CLINS lab-code dispatch:
  standard JLAC10 / uncoded / localcode fallback、
  `JP_CLINS_ObsLabResult_*` code system 別);`_reference_ranges`
  (observation builder が消費する vital-sign + BP 成分の
  reference-range 表)。
- **Out of scope**: lab / vitals / microbiology / imaging の **生成**
  ([`observation`](../../../observation/README.ja.md)、
  [`hai`](../../../hai/README.ja.md)、
  [`imaging`](../../../imaging/README.ja.md) 等);Order 発注
  ([`order`](../../../order/README.ja.md))。

## Public API

各 builder は親 facade (`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)) に登録済み。直接 import:

```python
from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import _bb_diagnostic_reports
from clinosim.modules.output.fhir_r4.labs.service_request import (
    _bb_service_requests,
    SR_ID_PREFIX,                         # canonical、`order` AD-60 audit が cross-verify
    PLACER_ORDER_NUMBER_SYSTEM,
    LAB_CATEGORY_SNOMED,                  # "108252007"
    LAB_CATEGORY_V2_0074,                 # "LAB"
)
from clinosim.modules.output.fhir_r4.labs.microbiology import _bb_microbiology
from clinosim.modules.output.fhir_r4.labs.imaging_study import (
    _bb_imaging_studies,
    _build_imaging_study,
    _build_series,
    DICOM_UID_SYSTEM,                     # "urn:dicom:uid"
)
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import (
    RADIOLOGY_DR_ID_PREFIX,               # RADIOLOGY_REPORT_ID_PREFIX の alias
)
from clinosim.modules.output.fhir_r4.labs.blood_type import (
    _bb_blood_type,
    _build_blood_type_obs,
)
from clinosim.modules.output.fhir_r4.labs.anthropometrics import _bb_anthropometrics
from clinosim.modules.output.fhir_r4.labs.stage_scale_observations import _bb_stage_scale_observations
from clinosim.modules.output.fhir_r4.labs.checkup_questionnaire import (
    _bb_checkup_questionnaire,
    checkup_questionnaire_observations,  # (record, country) -> 健診 encounter の問診 Observation
)
from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package          # () -> LabCodingPackage
from clinosim.modules.output.fhir_r4.labs.coding_strategy import select_lab_coding_strategy     # (lab_name, country) -> LabCodingStrategy
from clinosim.modules.output.fhir_r4.labs._reference_ranges import (
    VITAL_HEART_RATE,
    VITAL_TEMPERATURE,
    VITAL_RESPIRATORY_RATE,
    BP_SYSTOLIC,
    BP_DIASTOLIC,
)
```

## 決定論

該当なし — CIF + reference-range 表に対する pure builder。

## 依存

- `clinosim.countries` — `lang_for`。
- `clinosim.country_profile` — JP Core の構造 (profile URL、検体検査・微生物・
  放射線レポートの `category:first` LOINC slice、JP 文書コード、ImagingStudy
  `procedureCode` の省略) を出すかは `profile.uses("jp_core")` で決める。
  LOINC coding が相互運用用にすぎないか、検査オーダーが LOINC 表へ fallback
  するかは `profile.code_system("lab")` で決める (Issue #3201)。profile URL
  (`Observation/LabResult`・`DiagnosticReport/*` の variant を含む) は
  `lib/profile_meta.py` から。
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `BundleContext`、
  fragment helper。
- `..demographics.patient.patient_ref`、
  `..encounters.encounter.encounter_ref` — subject / encounter
  reference。`basedOn` は `service_request.order_to_sr_id` 由来。
- `clinosim.modules.imaging.engine` (id prefix、modality)、
  `clinosim.modules.order.panel_grouping`、
  `clinosim.types.encounter.Order` / `OrderType`。
- `clinosim.codes` — LOINC / SNOMED / JLAC10 表示 lookup。
- `clinosim.locale.loader` — `code_mapping_lab.yaml`
  (国別 JLAC10 五軸コード mapping)。

## 定数と設定

- **Vital reference range** ([`_reference_ranges.py`](_reference_ranges.py))
  — `observations.py` が消費する HR / 体温 / RR / SBP / DBP の
  `VitalSignReferenceRange` + `BloodPressureComponentReferenceRange`
  instance。
- **`_LOINC_ABO_GROUP = "883-9"`** + **`_LOINC_RH_GROUP = "10331-7"`**
  — ABO group + Rh factor Observation の LOINC 定数
  (Issue #795 RNG-neutral additive-field pattern、値は
  [`population`](../../../population/README.ja.md) で
  `sha256(person_id + salt)` から派生)。
- **`SR_ID_PREFIX`, `PLACER_ORDER_NUMBER_SYSTEM`,
  `LAB_CATEGORY_SNOMED = "108252007"`, `LAB_CATEGORY_V2_0074 = "LAB"`**
  — `order` AD-60 audit plug-in の 7-check `lift_firing_proof` が
  import する canonical 定数。
- **`DICOM_UID_SYSTEM = "urn:dicom:uid"`** — `imaging` AD-60 audit
  plug-in の 15-check `lift_firing_proof` が import。
- **JP-CLINS package 定数** (`coding_package.py`):
  - `_JP_CLINS_PKG_ID = "clinical-information-sharing"` +
    `_JP_CLINS_PKG_VERSION = "1.13.0"`。
  - `_JP_CLINS_TERMINOLOGY_PKG_ID = "jpfhir-terminology"` +
    `_JP_CLINS_TERMINOLOGY_PKG_VERSION = "2.2606.0"`。
  - `_ECS_SD_FILENAME = "StructureDefinition-JP-Observation-LabResult-eCS.json"`。
  - `_SPECIMEN_MATERIAL_CS_FILENAME =
    "CodeSystem-jp-observationsamplematerialcodejlac10-cs.json"`。
  - `_SPECIMEN_MATERIAL_CS_URI =
    "http://jpfhir.jp/fhir/core/CodeSystem/JP_ObservationSampleMaterialCodeJLAC10_CS"`。
  - 環境 override: `CLINOSIM_JP_CLINS_PKG_DIR` (`_ENV_PKG_DIR`)
    が loader を local FHIR package cache に向ける。
- **JP-CLINS lab-code dispatch** (`coding_strategy.py` の
  `select_lab_coding_strategy`。下記 code-system 定数は
  `coding_package.py` で定義):
  - 標準 JLAC10 → `code_mapping_lab.yaml` の 17 桁コード。
  - 未標準化 → `_UNCODED_SYSTEM =
    "http://jpfhir.jp/fhir/clins/CodeSystem/JP_CLINS_ObsLabResult_Uncoded_CS"`
    に `_UNCODED_CODE = "99999999999999999"` +
    `_UNCODED_DISPLAY = "未標準化コード項目(JLAC)"`。
  - Local-code fallback → `_LOCALCODE_SYSTEM =
    "http://jpfhir.jp/fhir/clins/CodeSystem/JP_CLINS_ObsLabResult_LocalCode_CS"`。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/labs/
  __init__.py                    namespace stub (builder は ../builder.py / ../lib/inline_bb.py が import)
  observations.py                _bb_labs (lab Observation) + _build_vital_observations
  anthropometrics.py             _bb_anthropometrics (身長 / 体重 / BMI / 頭囲)
  stage_scale_observations.py    _bb_stage_scale_observations (慢性疾患 stage scale)
  checkup_questionnaire.py       _bb_checkup_questionnaire (健診の問診回答)
  diagnostic_report.py           _bb_diagnostic_reports + RADIOLOGY_DR_ID_PREFIX
  service_request.py             _bb_service_requests + canonical 定数 (SR_ID_PREFIX / PLACER_ORDER_NUMBER_SYSTEM / LAB_CATEGORY_*)
  microbiology.py                _bb_microbiology (culture + susceptibility)
  imaging_study.py               _bb_imaging_studies + _build_imaging_study + _build_series + DICOM_UID_SYSTEM
  blood_type.py                  _bb_blood_type + ABO/RhD LOINC 定数 (Issue #795)
  coding_package.py              JP-CLINS + jpfhir-terminology package loader
  coding_strategy.py             JP-CLINS lab-code dispatch (standard / uncoded / localcode)
  _reference_ranges.py           VitalSignReferenceRange + BloodPressureComponentReferenceRange 表
```

## テスト

```bash
pytest tests/unit -k "fhir_labs or blood_type or imaging_study or service_request or diagnostic_report or microbiology" -q
pytest tests/integration -k "servicerequest_chain or hai or imaging" -q
clinosim audit run -d <cohort_dir> --module order      # SR_ID_PREFIX / PLACER / LAB_CATEGORY_* を cross-verify
clinosim audit run -d <cohort_dir> --module imaging    # DICOM_UID_SYSTEM + emission count を cross-verify
clinosim audit run -d <cohort_dir> --module hai        # microbiology 上の HAI_EVENT_ID_SYSTEM identifier を cross-verify
```

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
