# clinosim モジュールマップ

clinosim の **41 モジュール** (数え方: `clinosim/modules/` 配下の
top-level package。`_shared.py` 等の非 package file は除く。
`nursing_assignment` は observation-layer nursing flowsheet enricher
と `clinosim/modules/nursing/` を共有) を 1 ページで俯瞰する。プロジェクト
初見はここから読む。

**モジュール別詳細**: 各モジュールは canonical 11-section 構造
(Purpose / Scope / Public API / Determinism / Dependencies /
Constants and configuration / Directory contents / Enricher wiring /
Output surfaces / Testing / Ownership) に従う `README.md` +
`README.ja.md` を持つ — モジュール索引は
[`clinosim/modules/README.ja.md`](clinosim/modules/README.ja.md)。

## このドキュメントの読み方

| Goal | Read |
| --- | --- |
| 初めて見る | top to bottom |
| 特定モジュールを探す | "Module inventory" table |
| 既存コードを変更する | "Typical change impact" |
| 新モジュールを足す | [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md) + [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md) |
| PR 検証手段を選ぶ | [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md) 「PR 検証ガイド」 |

## TL;DR

clinosim は population 駆動 / physiology ベースの合成 EHR data
simulator。`clinosim/modules/` 配下 **41 テーマ別モジュール**を
4 層に組織:

1. **Foundation** — `clinosim/codes/` + `clinosim/locale/` +
   `clinosim/types/` (domain module も simulator も import しない。基盤どうしは相互に import する: `codes`・`locale`・`types` が `countries` / `country_profile` を、`codes` と `locale` が互いを使う)。
2. **Simulation** — physiology → observation → order →
   clinical_course → encounter / patient activation。
3. **Enrichment** — `clinosim/simulator/enrichers.py` に登録された
   POST_POPULATION / POST_ENCOUNTER / POST_RECORDS pass。
4. **Output** — `clinosim/modules/output/` アダプタが CIF を消費し
   FHIR R4 Bulk Data NDJSON / CIF-JSON / CSV に emit。

データフロー: `population → patient activation → encounter loop →
enrichers → CIF (canonical intermediate format) → output adapter`。

**プロジェクト目標**: CIF データを **FHIR R4 + JP Core 準拠**に変換
しつつ、臨床リアリズム + JP localisation 品質を保つ。AD-60 audit
framework (現在 registry 登録済み 6 per-module plug-in: `antibiotic`,
`document`, `hai`, `imaging`, `order`, `triage`。加えて registry 未登録の
単独 `drug_safety` audit helper) が本目標を守る load-bearing 検証 gate。

## レイヤー構造

```
┌─ Foundation (modules / simulator を import しない) ──────┐
│  clinosim/codes/       国際コード体系                    │
│  clinosim/locale/      国別データ                        │
│  clinosim/types/       共有データ型                      │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Simulation (physiology 駆動) ───────────────────────────┐
│  physiology   patient state + lab/vital 導出             │
│  observation  result 生成 (panel / microbiology / 看護)  │
│  order        lab/medication/imaging 発注                │
│  clinical_course  日次進行 + 合併症                      │
│  diagnosis    Bayesian 鑑別診断                          │
│  procedure    手術 + bedside 処置 + rehab                │
│  encounter    入院 / ED / 外来 YAML protocol             │
│  disease      36 疾患 YAML protocol                      │
│  renal        抗菌薬の腎用量帯 + AKI 対応 + 腎代替療法    │
│  critical_care  酸素投与 + ICU 昇降 + ショック判定        │
│  drug_safety  禁忌ゲート + 代替薬置換 (ライブラリ)       │
│  longitudinal 年単位の慢性疾患 trajectory                │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Population & activation ────────────────────────────────┐
│  population   demographics + life event + 死亡           │
│  patient      Layer 1 → Layer 2 activation               │
│  identity     保険 + national ID (既定 on)               │
│  pediatric    小児 encounter 発生                        │
│  staff        roster + practitioner assignment           │
│  facility     病院運用 state + queueing                  │
│  healthcare_system  国 config loader                     │
│  family_history  第 1 度近親 疾患歴                      │
│  sdoh         smoking + alcohol 参照 (data-only)         │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Enrichment ─────────────────────────────────────────────┐
│  POST_POPULATION stage (患者単位、demographics 後):      │
│  allergy(10)      15% 全体 gate + category-weighted allergen│
│  identity(10)     保険 + national ID (JP は opt-out 可)  │
│  metabolic(15-18) BMI 由来 E66 / E88.81 / K76.0 / G47.30 │
│                                                          │
│  POST_ENCOUNTER stage (encounter 単位、loop 後):         │
│  device(70)       CVC / catheter / ventilator 配置       │
│  prophylaxis(75)  DVT/VTE 化学的予防 (48h 以上の入院)    │
│  hai(80)          CLABSI / CAUTI / VAP + WBC/CRP lift    │
│  antibiotic(85)   HAI empirical + narrow de-escalation   │
│  imaging(90)      ImagingStudy metadata chain (AD-62)    │
│  discontinue_flip(91)  DISCONTINUE marker → STOPPED      │
│  supersede_orders(91)  superseded order → STOPPED        │
│  newborn(90)      出生入院ワークアップ (Vit K / screen)  │
│  triage(93)       JTAS/ESI level + arrival_mode (ED-only)│
│  lab_derived_dx(94)  KDIGO-3 Cr → N17.9 working dx       │
│  nursing_assignment(94)   主担当看護師                   │
│  document(95)     ClinicalDocument stub + ClinicalImpression│
│                                                          │
│  POST_RECORDS stage (cross-record、全 record 後):        │
│  nursing(20)      NEWS2 / GCS / Braden / Morse           │
│                   (observation-layer の nursing_flowsheets、│
│                   nursing_assignment とは別)             │
│  immunization(30) CVX ワクチン接種歴                     │
│  family_history(40) 第 1 度近親歴                        │
│  code_status(50)  DNR / Full Code 蘇生方針               │
│  resuscitation(55) 蘇生処置を行う院内死亡の CPR・投与    │
│  care_level(60)   JP 要介護度 (JP 限定)                  │
│  medication_monitoring(65) 慢性薬 → labs                 │
│  health_checkup(70) JP 事業者健診 (JP 限定、opt-in)      │
│  stage_refresh(900) 慢性疾患 stage を最新検査値で再記述  │
└──────────────────────────────────────────────────────────┘
            ↓                ↓               ↓
┌─ Output ─────────────────────────────────────────────────┐
│  output       CIF → FHIR R4 NDJSON / CSV アダプタ        │
│  llm_service  optional narrative 生成 (Stage 2)          │
│  validator    realism benchmark + consistency check      │
└──────────────────────────────────────────────────────────┘
```

## モジュール索引

計 41 モジュール (`clinosim/modules/` 配下 top-level package;
下表は追加で foundation の `codes` / `locale` も列挙)。各エントリは
canonical 11-section 構造に従う per-module README にリンクする。

| Module | 役割 | Layer | Sub-seed | Enricher stage / order |
| --- | --- | --- | --- | --- |
| [codes](clinosim/codes/) | 国際コード lookup (LOINC/SNOMED/ICD/RxNorm/JLAC10/CVX/JJ1017 K-code) | foundation | — | — |
| [locale](clinosim/locale/) | 国別データ (names / addresses / reference range / code_mapping) | foundation | — | — |
| [physiology](clinosim/modules/physiology/README.ja.md) | 多変数の physiology state + lab/vital 導出 | simulation | — (caller RNG) | — |
| [observation](clinosim/modules/observation/README.ja.md) | lab / vital / microbiology + nursing flowsheet | simulation | nursing `0x4E55` (共有) | POST_RECORDS 20 (`nursing`) |
| [order](clinosim/modules/order/README.ja.md) | lab / medication / imaging 発注 + AD-60 audit | simulation | — | POST_ENCOUNTER 91 (`discontinue_flip` + `supersede_orders`) + audit 登録 |
| [renal](clinosim/modules/renal/README.ja.md) | 抗菌薬の腎機能別用量区分 + AKI 対応 + 腎代替療法 | simulation | — (RNG 不使用) | — |
| [critical_care](clinosim/modules/critical_care/README.ja.md) | 酸素経過 + ICU 退室 + 気道・ショック・ICU 判定の述語 | simulation | — (RNG 不使用) | — |
| [clinical_course](clinosim/modules/clinical_course/README.ja.md) | trajectory archetype + 日次 `StateChangeDirective` | simulation | — (caller RNG) | — |
| [diagnosis](clinosim/modules/diagnosis/README.ja.md) | Bayesian 鑑別 + 非特異コード | simulation | — | POST_ENCOUNTER 94 (`lab_derived_dx`、RNG なし) |
| [procedure](clinosim/modules/procedure/README.ja.md) | 手術 + bedside + rehab 生成 | simulation | — (caller RNG) | — |
| [encounter](clinosim/modules/encounter/README.ja.md) | encounter registry (48 YAML) + 入院日次 cycle timeline | simulation | — | — |
| [disease](clinosim/modules/disease/README.ja.md) | 疾患 registry (36 YAML) + 重症度 + acuity + 薬剤 vocabulary | simulation | — | — |
| [longitudinal](clinosim/modules/longitudinal/README.ja.md) | 年次 trajectory engine (AR(1) HbA1c / Markov stage ladder / event firing による慢性疾患の進展) | simulation | — (`advance_one_year` に caller RNG) | POST_RECORDS 900 (`stage_refresh`: 慢性疾患 stage を最新検査値で再記述、乱数なし) |
| [population](clinosim/modules/population/README.ja.md) | demographics + life event (Layer 1) + 年次 aging / 院外死亡 (`aging.advance_population` + `mortality.py`。旧 `natural_death` モジュールは `population` に含まれる) | population | — (pipeline 頭) | — |
| [patient](clinosim/modules/patient/README.ja.md) | Layer 1 → Layer 2 activation + 常用薬 | population | — (caller cache) | — |
| [identity](clinosim/modules/identity/README.ja.md) | 保険 + national ID (既定 on。JP は `--no-jp-insurance` で無効化可) | population | `540054` (decimal、grandfathered) | POST_POPULATION 10 (JP は opt-out) |
| [pediatric](clinosim/modules/pediatric/README.ja.md) | 小児 encounter 発生 | population | — (population calendar hook) | — |
| [staff](clinosim/modules/staff/README.ja.md) | roster + per-event `assign_staff` dispatch | population | — (caller RNG) | — |
| [facility](clinosim/modules/facility/README.ja.md) | 病院運用 state + M/M/1 風 queueing | population | — | — |
| [healthcare_system](clinosim/modules/healthcare_system/README.ja.md) | 国 config loader (leaf) | population | — | — |
| [metabolic](clinosim/modules/metabolic/README.ja.md) | BMI 由来慢性疾患 (E66 肥満 / E88.81 メタボリック症候群 / K76.0 NAFLD / G47.30 OSA) | enrichment | `0x4D45` ("ME") | POST_POPULATION 15-18 (4 axes) |
| [family_history](clinosim/modules/family_history/README.ja.md) | 第 1 度近親歴 | enrichment | `0x4648` ("FH") | POST_RECORDS 40 |
| [sdoh](clinosim/modules/sdoh/README.ja.md) | smoking + alcohol SNOMED reference (data-only) | enrichment | — | — |
| [allergy](clinosim/modules/allergy/README.ja.md) | SNOMED-coded アレルギーサンプリング (15% gate) | enrichment | `0x414C` ("AL") | POST_POPULATION 10 |
| [device](clinosim/modules/device/README.ja.md) | ICU デバイス配置 | enrichment | `0x4445` ("DE") | POST_ENCOUNTER 70 |
| [hai](clinosim/modules/hai/README.ja.md) | CLABSI / CAUTI / VAP + WBC/CRP lift + AD-60 audit | enrichment | `0x4841` ("HA") | POST_ENCOUNTER 80 |
| [antibiotic](clinosim/modules/antibiotic/README.ja.md) | HAI empirical + narrow ladder + AD-60 audit | enrichment | `0x4142` ("AB") | POST_ENCOUNTER 85 |
| [imaging](clinosim/modules/imaging/README.ja.md) | ImagingStudy metadata chain + AD-60 audit (AD-62) | enrichment | `0x4947` ("IG") | POST_ENCOUNTER 90 |
| [triage](clinosim/modules/triage/README.ja.md) | JTAS / ESI triage サンプリング + AD-60 audit (ED-only、AD-64) | enrichment | `0x5452` ("TR") | POST_ENCOUNTER 93 |
| [newborn](clinosim/modules/newborn/README.ja.md) | 出生入院時の臨床ワークアップ (ビタミン K / 新生児スクリーニング) | enrichment | `0x4E42` ("NB") | POST_ENCOUNTER 90 |
| [nursing](clinosim/modules/nursing/README.ja.md) (`nursing_assignment`) | 主担当看護師割当 (inpatient/ICU/rehab、AD-64) | enrichment | `0x4E55` ("NU") | POST_ENCOUNTER 94 |
| [document](clinosim/modules/document/README.ja.md) | stub emission + AD-60 audit + Stage 2 narrative subpackage | enrichment | `0x444F` ("DO") | POST_ENCOUNTER 95 |
| [immunization](clinosim/modules/immunization/README.ja.md) | CVX 成人ワクチン接種歴 | enrichment | `0x494D` ("IM") | POST_RECORDS 30 |
| [code_status](clinosim/modules/code_status/README.ja.md) | DNR / Full Code SNOMED 蘇生方針 | enrichment | `0x4353` ("CS") | POST_RECORDS 50 |
| [resuscitation](clinosim/modules/resuscitation/README.ja.md) | 蘇生処置を行う方針の院内死亡に付く CPR 処置とエピネフリン投与 | enrichment | `0x5253` ("RS") | POST_RECORDS 55 |
| [care_level](clinosim/modules/care_level/README.ja.md) | JP 要介護度 (JP 限定) | enrichment | `0x434C` ("CL") | POST_RECORDS 60 (JP gate) |
| [monitoring](clinosim/modules/monitoring/README.ja.md) | 慢性薬 → monitoring labs | enrichment | `0x4D4D` ("MM") | POST_RECORDS 65 |
| [health_checkup](clinosim/modules/health_checkup/README.ja.md) | JP 事業者健診 (JP 限定 opt-in) | enrichment | `0x4843` ("HC") | POST_RECORDS 70 |
| [drug_safety](clinosim/modules/drug_safety/README.ja.md) | class ベース禁忌併用 gate + 代替薬 substitution | simulation (library) | — (deterministic lookup) | — (library, enricher ではない) |
| [prophylaxis](clinosim/modules/prophylaxis/README.ja.md) | DVT/VTE 化学的予防 (48h 以上 IMP) | enrichment | `0x5052` ("PR") | POST_ENCOUNTER 75 |
| [output](clinosim/modules/output/README.ja.md) | CIF → FHIR R4 NDJSON / CSV アダプタ registry | output | — | — |
| [llm_service](clinosim/modules/llm_service/README.ja.md) | narrative Stage 2 用の単一 LLM gateway (AD-11) | output | — | — |
| [validator](clinosim/modules/validator/README.ja.md) | realism benchmark + consistency check | output | — | — |

Sub-seed offset は [`clinosim/seeding.py`](clinosim/seeding.py) の
`ENRICHER_SEED_OFFSETS` に定義された値。

## 依存関係ツリー

以下の木は import グラフから `python -m tests.unit.module_edges --tree` で生成したもの。module の import をすべて数える (モジュールレベルは `modules:`、関数内の遅延 import は `lazy:`、基盤パッケージは `L0:`、それ以外の `clinosim` パッケージは `also:`)。`simulator` を import する module は現在ない (戻ってくる場合は境界 ratchet `tests/unit/module_boundaries.py` が数える)。`also:` の `audit` は AD-60 の監査 plug-in 登録で、README の `## Dependencies` に宣言する依存ではない。末尾の基盤パッケージは同じ走査 (境界 ratchet の L0 ファイル) で数えた。各 module の README の `## Dependencies` は `tests/unit/docs/test_module_dependencies_declared.py` がこのグラフと突き合わせる。

<!-- BEGIN GENERATED: python -m tests.unit.module_edges --tree -->
```
allergy/           └── lazy: population
                       L0: age_bands, codes, countries, datafiles, determinism, seeding, types
antibiotic/        └── modules: hai, observation, order, renal
                       L0: datafiles, determinism, types; also: audit, fired_counters
care_level/        └── (no other module)
                       L0: age_bands, country_profile, datafiles, determinism, seeding
clinical_course/   └── modules: critical_care, disease, drug_safety, observation, order, physiology, renal; lazy: prophylaxis
                       L0: age_bands, codes, countries, datafiles, locale, types; also: decision_log, fired_counters
code_status/       └── (no other module)
                       L0: age_bands, codes, countries, datafiles, determinism, seeding
critical_care/     └── modules: disease, observation, physiology
                       L0: datafiles, types; also: fired_counters
device/            └── modules: clinical_course, physiology; lazy: critical_care
                       L0: codes, datafiles, timeutil, types; also: fired_counters
diagnosis/         └── lazy: observation
                       L0: codes, datafiles, types; also: fired_counters
disease/           └── modules: clinical_course, order; lazy: physiology, renal
                       L0: codes, countries, country_profile, datafiles, locale, types; also: fired_counters
document/          └── modules: clinical_course, disease, drug_safety, encounter, llm_service, metabolic, observation, order, output, population, triage; lazy: health_checkup, imaging, immunization, longitudinal, newborn, nursing, pediatric, renal
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, reference_data, timeutil, types; also: audit, fired_counters
drug_safety/       └── modules: observation, order; lazy: allergy, disease, renal
                       L0: codes, countries, country_profile, datafiles, locale, types; also: fired_counters
encounter/         └── lazy: observation, population
                       L0: age_bands, codes, countries, country_profile, datafiles, locale, types; also: fired_counters
facility/          └── (no other module)
                       L0: datafiles
family_history/    └── (no other module)
                       L0: age_bands, countries, datafiles, determinism, seeding, types
hai/               └── modules: antibiotic, observation, physiology; lazy: clinical_course, device
                       L0: codes, datafiles, determinism, locale, seeding, types; also: audit, fired_counters, next_change
health_checkup/    └── modules: document, immunization, observation, physiology; lazy: order, patient, population
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, types; also: next_change
healthcare_system/ └── (no other module)
                       L0: country_profile, types
identity/          └── (no other module)
                       L0: age_bands, countries, country_profile, determinism, locale, seeding, types; also: fired_counters
imaging/           └── modules: output; lazy: clinical_course, disease, document
                       L0: codes, datafiles, determinism, locale, reference_data, seeding, types; also: audit
immunization/      └── modules: pediatric; lazy: document, encounter, observation, physiology, population, staff
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, seeding, types; also: next_change
llm_service/       └── lazy: document
                       L0: codes, datafiles, types
longitudinal/      └── modules: clinical_course; lazy: drug_safety, observation, patient, physiology, population, renal
                       L0: age_bands, codes, datafiles, determinism, locale, seeding, timeutil, types
metabolic/         └── modules: longitudinal, order, population; lazy: drug_safety
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, types; also: fired_counters
monitoring/        └── modules: immunization, observation, patient; lazy: physiology
                       L0: codes, datafiles, determinism, locale, seeding, types
newborn/           └── lazy: order, output
                       L0: codes, countries, datafiles, determinism, locale, seeding, timeutil, types
nursing/           └── lazy: staff
                       L0: datafiles, determinism, seeding, types
observation/       └── modules: disease, order, physiology; lazy: clinical_course
                       L0: age_bands, codes, countries, datafiles, determinism, locale, seeding, timeutil, types; also: fired_counters
order/             └── modules: disease, drug_safety, facility, imaging, observation, output, renal, staff; lazy: population
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, timeutil, types; also: audit, fired_counters, next_change
output/            └── modules: allergy, clinical_course, code_status, diagnosis, disease, document, identity, imaging, immunization, newborn, observation, order, patient, pediatric, population, sdoh, staff, triage; lazy: encounter, family_history
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, reference_data, timeutil, types; also: fired_counters, next_change
patient/           └── modules: population; lazy: disease, drug_safety, longitudinal, observation
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, seeding, timeutil, types; also: fired_counters
pediatric/         └── lazy: immunization, physiology, population
                       L0: age_bands, codes, datafiles, determinism
physiology/        └── modules: observation, order; lazy: longitudinal
                       L0: codes, countries, country_profile, datafiles, determinism, types; also: fired_counters
population/        └── modules: allergy, clinical_course, disease, encounter, immunization; lazy: identity, longitudinal, pediatric
                       L0: age_bands, codes, countries, country_profile, datafiles, determinism, locale, log, seeding, types; also: fired_counters, next_change
procedure/         └── modules: disease, encounter; lazy: document, imaging
                       L0: codes, countries, datafiles, determinism, locale, types; also: fired_counters
prophylaxis/       └── modules: order; lazy: drug_safety, population, renal
                       L0: age_bands, codes, datafiles, locale, types; also: fired_counters
renal/             └── modules: observation, order, procedure; lazy: drug_safety, physiology, population
                       L0: age_bands, codes, countries, datafiles, locale, types; also: fired_counters
resuscitation/     └── lazy: code_status, order
                       L0: codes, datafiles, determinism, locale, seeding, types
sdoh/              └── (no other module)
                       L0: codes, datafiles
staff/             └── (no other module)
                       L0: country_profile, locale, seeding, types
triage/            └── modules: observation, physiology; lazy: disease, drug_safety, encounter, staff
                       L0: country_profile, datafiles, determinism, seeding, types; also: audit, fired_counters
validator/         └── modules: clinical_course, observation; lazy: disease, encounter, pediatric
                       L0: codes, countries, datafiles, types; also: fired_counters

foundation packages (the L0 files of the boundary ratchet):
age_bands/         └── datafiles, timeutil
codes/             └── , countries, country_profile, datafiles, locale
countries/__init__/└── country_profile, datafiles
country_profile/   └── codes, datafiles
locale/            └── codes, countries, country_profile, datafiles
log/               └── fired_counters
modules/_shared/   └── countries
reference_data/    └── datafiles
seeding/           └── determinism
types/             └── codes, country_profile
```
<!-- END GENERATED: python -m tests.unit.module_edges --tree -->

```
simulator/  (top-level orchestration)
  ├── population/       (Layer 1)
  ├── patient/          (Layer 2 activation)
  ├── encounter/        (ED/外来 YAML)
  ├── disease/          (入院 YAML)
  ├── physiology/       (state + directive 適用)
  ├── observation/      (labs / vitals)
  ├── order/            (orders / MAR + panel_grouping)
  ├── clinical_course/  (日次進行)
  ├── diagnosis/        (working dx)
  ├── procedure/        (手術 / bedside / rehab)
  ├── staff/            (assignment)
  ├── facility/         (beds / wards / queueing)
  ├── enrichers.py      (POST_POPULATION + POST_ENCOUNTER + POST_RECORDS 登録)
  └── modules/output/   (CIF → FHIR / CSV)
```

## Typical call chain

### Chain 1: Population + patient activation

```
simulator/engine.py: run_beta()
  ↓ generate_population()      ─ population/engine.py
  ↓ run_stage(POST_POPULATION) ─ allergy_enricher() (order=10)、assign_identities() (order=10、JP gate)、metabolic (15-18)
  ↓ run_forward_loop()         ─ simulator/phases/_forward_loop.py (1 か月ずつ前進)
      ├── advance_population()        ─ population/aging.py (毎年 1 月: aging + population/mortality.py による院外死亡)
      ├── calendar_events_for_year()  ─ phases/_healthcare_calendar.py → population/engine.py generate_healthcare_calendar()
      ├── generate_monthly_events()   ─ population/engine.py (月ごと)
      ├── EDSlotSampler               ─ phases/_ed_slot.py (月ごとの ED slot)
      └── EventQueue dispatch → activate_patient()  ─ patient/activator.py (per person、cache で exactly-once)
            ├── derive_home_medications()  ─ locale/shared/chronic_medications.yaml
            └── PatientProfile 完成 (chronic_conditions、smoking_status、alcohol_use 等)
```

### Chain 2: Lab 導出 (最多 touch 経路)

```
simulator/daily_loop.py: _run_daily_loop()   (ED・外来・原因不明受診とモニタリング enricher も同じ helper を呼ぶ)
  ↓ scenario_flags_from_protocol(protocol)             ─ physiology/engine.py
  ↓ medication_flags_from_context(patient, all_orders, admission_date, day)
                                                        ─ physiology/engine.py
  ↓ flags = {**scenario_flags, **medication_flags}
  ↓ patient_true_labs(state, patient, at, flags)        ─ observation/true_labs.py
      ↓ derive_lab_values(state, sex, age, **flags)     ─ physiology/engine.py
  ↓ noise / specimen draws from the stay's RNG          ─ simulator/lab_pipeline.py
  ↓ OrderResult populated → patient_record.lab_results
```

### Chain 3: FHIR export

```
CLI: clinosim export-fhir --cif-dir <cif-dir>   (または `simulate --format fhir-r4`)
  ↓ output/fhir_r4/builder.py: convert_cif_to_fhir()
  ↓ 各 CIF 患者について:
    ↓ BundleContext を組み立て (record + country + roster + narrative merge)
    ↓ _BUNDLE_BUILDERS の各 builder:
        builder(ctx) → list[dict]  (FHIR resource)
    ↓ post_process pipeline (datetime → specimen → profile → populate → strip)
    ↓ 各 resource を <ResourceType>.ndjson に write、id で sort
  ↓ manifest.json + _generator_metadata.json を emit
```

新 FHIR resource 追加: `register_bundle_builder()` (AD-56) で新
builder を登録 — `_BUNDLE_BUILDERS` を直接編集しないこと。詳細は
[`clinosim/modules/output/fhir_r4/README.ja.md`](clinosim/modules/output/fhir_r4/README.ja.md)。

## Typical change impact

| 変更 | 影響 | Notes |
| --- | --- | --- |
| Scenario flag 追加 (`causes_X`) | `physiology.engine` + `patient_true_labs` の呼び出し 5 site | `scenario_flags_from_protocol` helper 経由; [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.ja.md) 参照 |
| 薬剤駆動 lab effect 追加 | `physiology.engine` + `patient_true_labs` の呼び出し 5 site | `medication_flags_from_context` helper 経由; [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.ja.md) 参照 |
| 新 code 追加 (LOINC/SNOMED/ICD/…) | `codes/data/<system>.yaml` (`en` + optional `ja`) | [`clinosim/codes/README.md`](clinosim/codes/README.ja.md) 参照 |
| 新 FHIR resource 型 追加 | `output/fhir_r4/<domain>/` 配下に新 builder file + `register_bundle_builder()` | [`clinosim/modules/output/fhir_r4/README.ja.md`](clinosim/modules/output/fhir_r4/README.ja.md) |
| 新疾患追加 | 新 disease YAML + `locale/<country>/demographics.yaml` に登録 | [`clinosim/modules/disease/README.ja.md`](clinosim/modules/disease/README.ja.md) |
| 新モジュール追加 | [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md) を複製、[`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md) 手順で登録 | canonical 11-section README 構造に従う |

> **プロジェクト目標: FHIR R4 / JP Core 準拠 + 臨床整合 + JP 言語品質**。
> PR 検証手段 (byte-diff vs 3-axis DQR vs `clinosim audit run`) は
> [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md)
> 「PR 検証ガイド」参照。

## 新モジュール追加 (5-step quick start)

1. **Base か opt-in Module か判断** →
   [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md)
   「判断: Base か Module か」。
2. **テンプレートを複製** →
   [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md)
   を `clinosim/modules/<name>/README.md` に複製、`README.ja.md`
   mirror も作成。
3. **canonical layout でファイル作成** → `__init__.py` +
   `engine.py` + `reference_data/*.yaml` + module に数値 scalar が
   あるなら `_<name>_thresholds.py` (文書化ポリシーの lift ルール) +
   AD-60 audit plug-in を出すなら `audit.py`。
4. **enricher なら**: sub-seed offset を
   [`clinosim/seeding.py`](clinosim/seeding.py)
   `ENRICHER_SEED_OFFSETS` に登録 (16-bit hex-ASCII、例
   `0x4142 = "AB"`)、`clinosim/simulator/enrichers.py` に
   `register_enricher(...)` 呼び出しを追加。
5. **本 `MODULES.md` 索引表**に新行を追加。

## Where to read next

| Doc | Purpose |
| --- | --- |
| [`README.md`](README.ja.md) / [`README.ja.md`](README.ja.md) | ユーザー向け概要 |
| [`AGENTS.md`](AGENTS.md) | AI エージェント規則 + プロジェクト規約 (`CLAUDE.md` は本 file への pointer) |
| [`DESIGN.md`](DESIGN.ja.md) | landing pointer → `docs/architecture/` (設計原則 / architecture notes / ADR history) |
| [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md) | Module 作成 playbook + PR 検証ガイド |
| [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md) | 新 module README ボイラープレート |
| [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.ja.md) | Scenario / 薬剤 flag 中央 reference |
| [`docs/roadmap.md`](docs/roadmap.ja.md) | Roadmap (GitHub Issues board) |
| [`clinosim/modules/README.ja.md`](clinosim/modules/README.ja.md) | モジュール索引 (本 file の per-module 対応) |

英語版: [`MODULES.md`](MODULES.ja.md)。
