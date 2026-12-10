# `fhir_r4/medications/` — MedicationRequest + MedicationAdministration builder

## 概要

薬剤系 FHIR R4 resource 2 種を emit: `MedicationRequest` (処方
— 入院 inflow、退院 outflow、外来) と `MedicationAdministration`
(投与 dose ごとの MAR entry)。JP path は YJ コード + JP-CLINS
Medication profile の MEDIS `NOCODED` fallback を emit、US path は
RxNorm。JP `MedicationRequest.status='completed'` /
`intent='order'` の pattern 固定 (`JP_MedicationRequest_eCS` が要求)
は builder の後で
[`../post_process/populate.py`](../post_process/populate.py) の
`_populate_condition_ai_mr_ecs_fields` が適用する。builder が設定した
status が異なる場合 (`active`、narrow / 中止された
[`antibiotic`](../../../antibiotic/README.ja.md) regimen の
`stopped` 等)、元の status は
`note[]` text に保持される (Issue #3130: 定義のない `urn:` extension は
eCS profile で許可されない)。

中止されたリクエストは中止の理由を述べる (Issue #4300): 中止マーカーが
`stops_order_id` で指すオーダーのリクエストは、マーカーの `stop_reason` の
文言 (`fhir_emit_text.medication_stop_reason_<key>`、国の言語、なければ英語)
を、`status` が `stopped` のときに限り `statusReason.text` に持つ。コードは
emit しない: HL7 `medicationrequest-status-reason` コードシステムに、出血・
方針・切り替えによる中止を表す概念がない。eCS profile が `status` を
`completed` に固定する JP では、理由は実際の状態の note の隣の note
(「理由: ...」) とし、`statusReason` は出さない (`completed` の理由は
status と矛盾するため)。オーダーを指さないマーカー (`admission_hold`、
enricher が置かなかった保留中の予防投与) は理由を与えない。

マーカーなしで中止されたオーダーは自身の理由を CIF に記録する
(`Order.stop_reason`、Issue #4353: `superseded`、`oral_intake_resumed`、
`de_escalation` など。入院後のフリップは、オーダーを終えるマーカーの理由を書く)。
リクエストはオーダー自身の理由を先に、なければオーダーを指すマーカーの理由を、
同じ箇所に述べる (`order_stop_reason`)。

体重 / 体表面積あたりの処方 ("45mg/kg"、"15-20mg/kg IV q12h") は投与する
絶対量を記載する (Issue #2991): `doseQuantity` は処方量 × 患者 profile の
体重 (または体表面積) で、記載された上限で頭打ちにし、MedicationAdministration
が記録する量と一致する。text は処方量を根拠として残す ("540mg (45mg/kg)
経口 1日2回")。速度指定・持続投与は変更しない。両 builder は患者の
`body=(height_cm, weight_kg)` を受け取り (小児は処方した encounter で記録された
体重 = その encounter の体重 Observation、Issue #3636。成人は profile の値)、共通規則は
`lib/dosage.prescribed_absolute_dose`。

## Scope

- **保留中の在宅薬** (Issue #4352、`held_statement.py`):
  `PersonRecord.held_medications` の 1 件につき `MedicationStatement` 1 件。
  薬を保留した入院の record から出す (`context` はその Encounter)。id は
  `mst-{sha256(encounter id + drug key)[:12]}`。保留中は `on-hold`、
  `effectivePeriod.start` は保留日、`statusReason.text` は出力言語の理由。
  終わった保留は薬を再び服用する日から `active` とし、保留を note で述べる。
  US は R4 基本 (US Core 9.0.0 に MedicationStatement の profile はない)。
  JP は単独の `JP_MedicationStatement` (JP Core 1.2.0): JP-CLINS 1.13.0 に
  MedicationStatement の profile はなく、eCS 退院時サマリー Composition は
  `JP_MedicationRequest_eCS` だけを取る。
- **In scope**: `_build_medication_request` (処方 root builder —
  入院 / 外来 dispatch)、`_build_discharge_medication_request`
  (退院 outflow、`rxdc-` id prefix)、`_build_medication_admin`
  (dose 別 MAR)、`_build_medication_request_meta` +
  `_build_medication_request_identifiers` (JP eCS meta +
  identifier)、`_build_category_block` + `_build_course_of_therapy_block`
  (terminology.hl7.org CodeSystem を使う category + course-of-therapy
  CodeableConcept)、ID prefix:
  `DISCHARGE_RX_ID_PREFIX = "rxdc-"`,
  `OUTPATIENT_RX_ID_PREFIX = "rxopd-"`,
  `MEDICATION_REQUEST_KEY_SYSTEM =
  structural_key_system("medication-request-key")`;国別 supply
  duration 単位 (出力言語の `fhir_emit_text.unit_day`、code
  `_SUPPLY_DURATION_CODE = "d"`);
  JP YJ + MEDIS uncoded 定数 (`_JP_YJ_CODE_URI`,
  `_JP_MEDICATION_CODE_NOCODED_CS`,
  `_JP_MEDICATION_CODE_NOCODED_CODE = "NOCODED"`,
  `_JP_MEDICATION_CODE_NOCODED_DISPLAY = "標準コードなし"`)。
- **Out of scope**: 処方 / MAR の **生成**
  ([`order`](../../../order/README.ja.md)、
  [`simulator`](../../../../simulator/)、
  [`antibiotic`](../../../antibiotic/README.ja.md));薬剤 code registry
  ([`clinosim/codes/data/{rxnorm,yj,hot7}.yaml`](../../../../codes/data/));
  退院薬理由 / narrow-target 用量 default
  ([`antibiotic/_narrow_dose_defaults.py`](../../../antibiotic/_narrow_dose_defaults.py))。

**投与されなかった用量** (Issue #4761): `on-hold` (CIF `held`) または
`not-done` (CIF `refused`) の `MedicationAdministration` は、理由を
`statusReason[0].text` に持つ (R4 の `statusReason`、0..*、CodeableConcept、
SNOMED CT の薬剤未投与理由コードへの example binding。JP Core
`JP_MedicationAdministration` も US のプロファイルも制約しない)。保留した用量は
CIF の `hold_reason` を `hold_reason_display` で出力言語にして出す
(`locale/shared/medication_hold_reasons.yaml` にある理由はすべて対象、その
言語の文が無ければ英語。`K 6.1 mmol/L` のような実測値や表に無い理由は記録
どおりに出し、キーは出さない)。拒否された用量は CIF に `refusal_reason` が
あればそれ、無ければ `medication_administration_fhir.refused_dose` (「患者が
投与を拒否」。status が記録している内容そのもの) を出す。拒否の原因はモデル化
されていないため、作り出さない。CIF に理由の無い保留には理由を出さない。

### 化学療法サイクル MR + MAR (v0.5 → v0.6.0)

各 `chemo_visit` LifeEvent について、[`order`](../../../order/README.ja.md)
が regimen `cycle_orders` の各薬剤について `MedicationRequest` +
`MedicationAdministration` を **同一 `order_id`** で 1 対 emit する。
これにより本 subpackage の `_bb_medication_requests` /
`_bb_medication_admins` builder が emit 時に自然に対を成す。JP path
は引き続き `MedicationRequest.status = "completed"` を固定 (概要
参照)。MAR
側は `effectiveDateTime` に cycle Day-1 投与 timestamp を持つ。
FOLFOX の 46 時間 5-FU 等の複日 infusion 薬の展開は follow-up slice —
現 MVP は Day-1 薬剤ごとに 1 MAR。

## Public API

各 builder は親 facade (`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)) に `_bb_medication_requests`,
`_bb_discharge_medication_requests`, `_bb_medication_admins` として
登録済み。low-level `_build_*` 関数は `medications.py`:

```python
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_medication_request,
    _build_discharge_medication_request,
    _build_medication_admin,
    _build_medication_request_meta,
    _build_medication_request_identifiers,
    _build_category_block,
    _build_course_of_therapy_block,
    # ID prefix + system URI
    DISCHARGE_RX_ID_PREFIX,               # "rxdc-"
    OUTPATIENT_RX_ID_PREFIX,              # "rxopd-"
    MEDICATION_REQUEST_KEY_SYSTEM,        # structural key system URI
    MEDICATION_ADMINISTRATION_ID_PREFIX,  # "mar-"
)
```

登録された `_bb_*` 名は [`../lib/inline_bb.py`](../lib/inline_bb.py)
に住む (`_bb_medication_requests`,
`_bb_discharge_medication_requests`, `_bb_medication_admins`) —
`medications/` subpackage への split は FA-1 phased refactor で
fragment builder のみを移し、`_bb_*` 登録は inline_bb に残した。

## 決定論

該当なし — CIF order + MAR record に対する pure builder。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`。`clinosim.countries` — `lang_for`。
- `clinosim.types.encounter` — `ACUTE_COURSE`、`ACUTE_COURSE_MAX_DAYS` (退院処方の course、`medications.py`、Issue #3998)。
- `clinosim.country_profile` — JP Core の profile URL と `rpNumber` /
  `orderInRp` identifier slice は `profile.uses("jp_core")`、eCS の
  `nocoded` 薬剤コードは `profile.uses("jp_clins")` で出し分ける。薬剤コード
  体系 (`system_key_for("drug", country)`) が、コードを剤形別カタログ (YJ)
  から引くか、RxNorm の表示・SCD 規則を適用するかを決める (Issue #3202)。
  profile URL は `lib/profile_meta.py` から。
- `clinosim.codes.ucum` — `ucum_quantity` (UCUM Quantity は全てここ)。
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `BundleContext`、
  dosage / route / status helper。
- `clinosim.modules.output.fhir_r4.lib.ids` — `derive_opaque_id` +
  `structural_key_system`。
- `clinosim.modules.output.fhir_r4.conditions.primary_ref` —
  `MedicationRequest.reasonReference` /
  `MedicationAdministration.reasonReference` 用
  `primary_condition_ref_from_codes` (lazy import)。主診断が visit-reason の Z コード
  (Condition が存在しない) の場合は両者とも `reasonReference` を省略し、コード化した理由は
  `reasonCode` に残す (Issue #3597)。
- `..demographics.patient.patient_ref`、
  `..encounters.encounter.encounter_ref`。
- `clinosim.codes` — RxNorm / YJ / HOT 表示 lookup、
  `clinosim.locale.loader.load_code_mapping`。
- order / MAR record は CIF dict として読み、`clinosim.types` の
  class は import しない。

## 定数と設定

- **ID prefix**: order 由来 MedicationRequest id は opaque な
  `mr-{sha256(order_id)[:12]}` (`_resolve_mr_id`、Issue #853。
  structural key は `identifier[]` に残る)。退院 outflow は
  `DISCHARGE_RX_ID_PREFIX = "rxdc-"`、外来は
  `OUTPATIENT_RX_ID_PREFIX = "rxopd-"`、MedicationAdministration は
  `MEDICATION_ADMINISTRATION_ID_PREFIX = "mar-"`。
  [`antibiotic`](../../../antibiotic/README.ja.md) module は regimen を
  `ABX_ORDER_REQ_PREFIX` で追加 emit する
  ([`antibiotic/engine.py`](../../../antibiotic/engine.py))。
- **Terminology system** (`MedicationRequest` metadata 用 HL7
  CodeSystem):
  - `_MR_CATEGORY_SYSTEM =
    "http://terminology.hl7.org/CodeSystem/medicationrequest-category"`。
  - `_MR_COURSE_OF_THERAPY_SYSTEM =
    "http://terminology.hl7.org/CodeSystem/medicationrequest-course-of-therapy"`。
  - 使用する 2 course: `_COURSE_CONTINUOUS =
    ("continuous", "Continuous long term therapy")` と
    `_COURSE_ACUTE = ("acute", "Short course (acute) therapy")`。
- **Supply duration 単位**: JP は `"日"` 表示、US は `"d"` 表示、
  UCUM code は共通 `"d"`。
- **JP YJ code system**: `_JP_YJ_CODE_URI =
  "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code"`。薬剤に YJ
  mapping が無い場合、builder は JP eCS Medication_Common の
  `NOCODED` fallback (`_JP_MEDICATION_CODE_NOCODED_CS`,
  `_JP_MEDICATION_CODE_NOCODED_CODE = "NOCODED"`、表示
  `"標準コードなし"`) を emit。
- **JP `MedicationRequest.status = "completed"`** — JP 出力で
  `post_process/populate.py` (`_populate_condition_ai_mr_ecs_fields`)
  が `JP_MedicationRequest_eCS` に従い固定。builder の status が
  異なる場合 (`active`、`stopped` 等) は
  日本語 `note[]` text に保持 (Issue #3130)。JP の用法は
  `JP_MedicationDosage_eCS` に従う (Issue #3130、
  `reference_data/jp-medication-dosage-ecs.yaml`): `timing.code.text`
  に用法を記し、用法未コード化の coding は固定 display
  `ダミー用法コード`、オーダーの実施期間は `PeriodOfUse` extension
  (bounds は Duration のみ)、投与速度は 1 日あたりの `rateRatio`。builder 自体は stop
  order (`MED_STOP_ORDER_ID_MARKER`) に `stopped` を設定する。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/medications/
  __init__.py                        namespace stub (builder は ../builder.py / ../lib/inline_bb.py が import)
  medications.py                     _build_medication_request + _build_discharge_medication_request + _build_medication_admin + JP eCS fragment
```

## テスト

```bash
pytest tests/unit -k "medication_request or medication_admin or discharge_rx or fhir_medications" -q
pytest tests/integration -k "antibiotic or servicerequest_chain" -q
```

`antibiotic` AD-60 audit plug-in
([`../../../antibiotic/audit.py`](../../../antibiotic/audit.py)) の
`lift_firing_proof` が `_build_medication_request` +
`_build_medication_admin` の emit invariant を cross-verify する。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
