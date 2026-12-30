# Data Generation Walkthrough — 「データはどう生まれるか」

**Status:** Active(2026-07-06 から)
**Audience:** clinosim に初めて触れる開発者/実装 AI。**このプロジェクトが 1 件の患者データを
どう組み立てるか**を、実際のファイル名・関数名・データ構造つきで end-to-end に追う。
**読む順:** `README.md`(索引)→ `project-concept-and-design.md`(コンセプト)→ **本書**
→ `implementation-rules.md`(不変則)。詳細な HOW-TO は `../CONTRIBUTING-modules.md`。

> ひとことで言うと: **人口を作り → その人口から病院受診イベントを発火させ → 受診ごとに生理・
> 検査・処置・文書を日次シミュレーションして中間表現 CIF に書き → CIF から FHIR を組む。**
> 乱数は全て seed 由来で決定的(同 seed = 同一出力)。

---

## 0. 3 段 CLI = 3 つの成果物

データ生成は 3 つの独立した CLI ステージに分かれる(AD-37)。各ステージは前段の成果物だけを読む。

```
clinosim simulate      →  CIF(構造化)      cif/structural/patients/<enc>.json
        ↓                                    + cif/hospital.json / metadata.json
clinosim narrate       →  CIF(ナラティブ)  cif/narratives/<version>/documents/<enc>/<doc>.json
        ↓
clinosim export-fhir   →  FHIR R4 NDJSON     fhir_r4/<ResourceType>.ndjson + manifest.json
```

- **なぜ 3 段か**: ナラティブ(問診・経過記録の自然文)を **後から差し替え可能**にするため。
  最初は template でナラティブを作り、後で `narrate --provider bedrock` で LLM 再生成 →
  `export-fhir --narrative-version <id>` で FHIR を作り直す、が独立に回る(コンセプト要求 6)。
- **CIF がシミュレーションの唯一の出力**(AD-17)。FHIR/CSV adapter は CIF だけを読み、
  シミュレーション内部には触れない。
- 他の subcommand: `test-disease <id>`(1 疾患を単体生成してデバッグ表示)/ `test-encounter`
  / `audit run`(4 軸検証)/ `validate` / `regenerate-goldens` / `check-narratives` /
  `list-diseases` / `enumerate` / `diff` / `eval`。
- `clinosim generate` は `clinosim simulate` の deprecated alias として残っている。

---

## 1. Stage 1 = `simulate`:人口 → イベント → 受診シミュレーション → CIF

エントリは `clinosim/simulator/engine.py:run_beta()`。以下の順に進む。

### 1a. 人口生成(Layer 1)— `modules/population`

`generate_population(size, country, rng, start_date)`(`population/engine.py`)が **医療圏の住民集団**を
世帯単位で作る。人口は期間の初日 (`time_range` の開始日) に合わせて作り、保存される年齢はその日の年齢で、
生年月日 (`birthDate`) もそれに合わせて置く (Issue #5044)。各 `PersonRecord`(`types/population.py`)は軽量:年齢・性別・住所・
**慢性疾患(ICD コードのリスト)**・BMI・喫煙/飲酒・受診閾値など。疫学データ(年齢分布・
慢性疾患有病率・疾患発生率)は全て `locale/<country>/demographics.yaml` から読む(コードに疫学値を
ハードコードしない)。

### 1b. 前進型の月次ループとライフイベント — `run_forward_loop` / `generate_monthly_events`

`run_beta` は `time_range`(既定 1 年)の月の列を `run_forward_loop`
(`simulator/phases/_forward_loop.py`)に渡す。**1 本のループが全 phase を月単位で前進させ**、
各月は次の順に進む:

1. **年境界**(1 月、および期間の最初の月): `advance_population`(`population/aging.py`)が
   aging pass(脳卒中後遺症の昇格・アレルギー drift)を回し、その年の **地域死亡**を前向きに
   抽選し(`population/mortality.py`: 生命表 `qx` × 本人の慢性疾患 SMR を年齢帯 × 性別内で
   正規化)、縦断状態(成人の慢性疾患発症)を進める。続いてその年のヘルスケアカレンダー
   (§1b.2)を生成してキューに積む。
2. **月次ライフイベント**: `generate_monthly_events(registry, year, month, rng, country,
   inpatient_departments=…)`(下記)。病院を要するイベントをキューに積む。
3. **ED 受診**: その月に集団にいる人からその月の ED 枠を引く。件数は
   `locale/<country>/demographics.yaml` の `ed_visit_not_admitted.rate_per_1000_person_years`
   (JP 150、US 380)で、集団の増減に追従する。
4. **Dispatch**: その月の日付のキュー済みイベントを日付順に simulate する(同日は入院が先)。
   dispatch は新たなイベントを積む: index 入院と再入院は退院後フォローアップを、index 入院は
   発火した再入院 (と、条件を満たす自宅退院後の外来リハビリセッション) を、予定入院は 2 か月先に予約してその術前外来を受診日に積み、**分娩は新生児を登録**する。新生児は出生入院の退院翌日に集団へ加わり
   (`PersonRecord.enrollment_start`)、その年の残りのカレンダーを得る。

**ライフサイクル.** 死亡はすべて — 院内(入院の dispatch 時に記録)も地域も —
`PersonRecord.record_death(when, place)` を通る(最も早い死亡が優先、`is_alive` はそこから導出)。
すべてのイベントは `in_population_at(<イベント日>)`(生存かつ在籍)で gate されるので、死亡後の
受診は生じず、新生児は在籍日以降のすべてに参加する。乱数はすべてイベント単位の sub-RNG
(`derive_phase_rng`)なので、dispatch 順はどのイベント自身の乱数もずらさない。

**ライフイベント.** `generate_monthly_events` は、その月のイベント日に集団にいる人ごとに疾患
incidence(発生率 × 年齢 × 季節性 × 生活習慣リスク)を評価し、`rng.random() < rate` で疾患発症を
判定する(その月の life-event stream から引く)。
発症したら:

- **重症度**を `disease.severity.sample_severity(load_disease_protocol(disease_id), person, rng)`
  で決定(AD-67)。疾患 YAML の `severity.distribution × modifiers`(年齢・併存症で補正)から
  カテゴリを引き、連続 score も返す。← **重症度の唯一の source は疾患 YAML**(旧 `severity_beta` は撤廃)。
- **入院要否**を連続 score と受診閾値で判定(`severity > care_seeking_threshold`。閾値は
  incidence エントリの `hospitalization_threshold_modifier[_by_age]` で補正、`always_hospitalize`
  のエントリは常に入院)。
- `LifeEvent`(person_id / disease_id / timestamp / severity / requires_hospital)を生成。

「患者は population から生まれる」— どの患者も最初は住民で、イベントが閾値を超えて初めて
hospital encounter に変換される。これにより疫学が人口レベルで正しくスケールする。

### 1b.2. ヘルスケアカレンダーイベント発火 — `generate_healthcare_calendar`

急性疾患イベントは人口全体で発火する (§1b)。それと並行して
`generate_healthcare_calendar(registry, year, country, rng)`
(`population/engine.py`) が、急性 onset の有無に関わらず実患者が受ける
**カレンダー駆動の encounter** ストリームを別途 emit する — 慢性疾患
管理受診、健診、予防接種、化学療法サイクル、分娩など。各患者は
**独立した RNG stream** を持つので、1 人のスケジュール変更が他の
無関係な患者の timeline に cascade しない (`rng.spawn(len(persons))`)。

**イベントカタログ:**

| `event_type` | 発火対象 | ケイデンス出所 | Dispatch 先 |
| --- | --- | --- | --- |
| `chronic_visit` | `locale/shared/chronic_followup.yaml` にある慢性疾患保有者 (29 の慢性コード、他に Z34 / Z39 の妊娠エントリ) + インフル予防接種 (65 歳以上または慢性疾患 2 つ以上、10-12 月。接種率は予防接種スケジュールの年齢・性別ごとのシーズン接種率、無ければ locale の `preventive_care.flu_vaccination_probability`) + 糖尿病網膜症スクリーニング (`E11.9` を持つ人、60 %/年) | 慢性エントリ毎の `follow_up_interval_months`、年 6 回まで cap (日本は 12 回。国ごとに間隔を置き換えられる) | `_simulate_outpatient_visit(visit_type="chronic_followup")` |
| `pediatric_visit` | active な well-child schedule item を持つ患者 (`modules/pediatric/calendar.py`) | JP MHLW / US CDC well-child schedule に沿った年齢条件付き | `_simulate_outpatient_visit(visit_type="pediatric_visit")` |
| `health_screening` | 40-89 歳 (年 1 健診、locale の `preventive_care.annual_screening_participation` で受診判定) + 45-75 歳 colonoscopy (10 年ごと、該当年の受診率 65 %) + 女性 40-74 歳 mammography (毎年、受診率 40 %) | 年 1 健診: `_population_workflow_thresholds` の population 閾値。colonoscopy / mammography: 各 protocol の `screening_schedule`(`modules/encounter/reference_data/colonoscopy_screening.yaml`, `mammography_screening.yaml`) | `_simulate_outpatient_visit(visit_type="health_screening")` |
| `chemo_visit` | `(patient, cancer_code)` 毎の sub-RNG が `chemo_regimens.yaml` の active regimen を割り当てた慢性がん患者 | Regimen 毎の `cycle_interval_days` (7 regimen、例: FOLFOX q14d / CarboPem q21d / Trastuzumab q3w / LHRH q28d)、`course_cycles` で cap | `_simulate_outpatient_visit(visit_type="chemo_visit")` — Encounter + `chemotherapy_administration` Procedure を emit |
| `chronic_visit` (`condition_type="prenatal_visit"`、`disease_id="Z34"`) | 15-49 歳女性で active な `TemporalStatePeriod(state_type="pregnancy")` を持つ患者 | LMP からの妊娠週 12 / 24 / 36、出所は `perinatal.yaml::lifecycle.prenatal_visit_gestational_weeks` | `_simulate_outpatient_visit(visit_type="chronic_followup")`、`_CHRONIC_DISEASE_SPECIALTY` 経由で `obstetrics_gynecology` に routing |
| `delivery` | active pregnancy period の `planned_delivery_date` (EDD ± 7 d jitter) が sim 年に含まれる女性 — period は `perinatal.yaml::lifecycle.annual_conception_rate.{jp,us}` に対する年次 conception Bernoulli で open | delivered pregnancy period 毎に 1 件、人ごとのカレンダー stream から引く | `simulator/perinatal.py::simulate_delivery_encounter` — `O80` (帝王切開は `O82`) admission dx / `Z37.0` discharge dx + 分娩 Procedure + 新生児 Patient chain の IMP Encounter を emit |
| `chronic_visit` (`condition_type="postpartum"`、`disease_id="Z39"`) | 同じ delivered pregnancy period | `delivery_date` の 7 d + 28 d 後、出所は `perinatal.yaml::lifecycle.postpartum_visit_offsets_days` | `_simulate_outpatient_visit(visit_type="chronic_followup")`、`obstetrics_gynecology` に routing |
| `abortion` | 同 lifecycle generator、per-mother-year の abortion outcome roll が hit (年齢帯別 15-19 40 % → 35-44 7 %) した場合 | 妊娠週 ~10 (LMP + 70 ± 14 d) で発火、period を `outcome="aborted"` で close | `simulator/perinatal.py::simulate_abortion_encounter` — 外来日帰り手術、discharge dx `O03.9` / `O04.5` |
| `protocol_visit` | 18 歳以上の現在喫煙者 (`smoking_cessation`) と `M17` を持つ人 (`orthopedic_injection`)、人・年ごとに 1 回の抽選。抽選は人・protocol・年のハッシュで行い (乱数ストリームは動かない)、2 回の関節注射は protocol の `min_interval_days` より近づかない (Issue #4679)。国ごとの年間確率も持てる (`locale_annual_probability`、Issue #4694: 日本の禁煙外来)。`follow_up` を持つ protocol の受診を実施すると、診療日に再診を 1 回予約する (Issue #4692) | `modules/encounter/reference_data/<protocol>.yaml` の protocol の `condition_schedule` (`annual_probability`、`min_interval_days`、引用した出典付き) | `_simulate_outpatient_visit(visit_type="protocol_visit")`。protocol 自身の検査・薬・処置を実行する (`screening_visit_spec`)。初回の受診は protocol の `discharge_prescriptions` を処方する (`outpatient._protocol_visit_prescription`、Issue #4692: ニコチンパッチかバレニクリンのどちらか。日本でバレニクリンを供給できなかった期間は処方しない。再診は処方なし)。入院中は他の外来受診と同じく受診を行わない |
| `protocol_visit` (`preoperative_assessment`) | カレンダーでは抽選しない。forward loop が予定入院 (`event_type: elective_admission`) を 2 か月先に予約し (`generate_elective_bookings`)、受診日に積む。protocol が `admission_route: elective` の疾患では、入院日の 14〜30 日前、抽選日以前で直近の外来診療日に 1 回受診する。window 開始前・入院中・その日に母集団にいない人では行わない (Issue #4681) | `modules/encounter/reference_data/preoperative_assessment.yaml` の `preadmission_schedule` (`min_lead_days`、`max_lead_days`、`attendance`、引用した出典付き) | `simulator/phases/_preoperative.py::hold_preoperative_visit`。以降は他の `protocol_visit` と同じ dispatch で protocol 自身の検査を実施する |

**妊娠は慢性状態ではない。** Z34 は `chronic_conditions` に append されない (sampling loop は rng cursor 保全のため Bernoulli draw を no-op consume)。代わりに pregnancy-lifecycle generator が受精時に `TemporalStatePeriod(state_type="pregnancy")` を `PersonRecord.state_periods` に open し、分娩 (または中絶) で close する。cross-year 妊娠は `state_periods` 経由で carry — 年 N+1 の generator call は `get_active_state` で conception Bernoulli を short-circuit。詳細: [`architecture-notes.ja.md` §9](../architecture/architecture-notes.ja.md) (AD-71)。

**カレンダー event の乱数.** 妊娠 lifecycle は人ごとのカレンダー stream(`generate_healthcare_calendar` が人ごとに spawn する `prng`)から引く。化学療法の regimen とサイクル offset は (患者, がん code) ごとの値(`chemotherapy_regimen_seed`)で、patient を作るときに activator が同じ regimen を再導出するためである。

`generate_healthcare_calendar` では event の種類ごとに条件が異なる。`chronic_followup.yaml` に載る
慢性疾患が要るのは慢性疾患フォローアップ受診だけで、小児・妊娠 lifecycle の event、年次スクリーニング、
インフル予防接種、大腸内視鏡・乳房撮影は年齢・性別の条件を満たす全員について抽選され、網膜症
スクリーニングと化学療法サイクルは該当する慢性疾患を持つ人について生成される。

腫瘍 + 産科 event の full schema + slice スコープ:
[`../reference/oncology-obstetric-service-lines.ja.md`](../reference/oncology-obstetric-service-lines.ja.md)。

### 1c. 患者の hydrate — `modules/patient`

入院/受診が確定した住民は `activate_patient(person, rng, demo)`(`patient/activator.py`)で
Layer 1 → Layer 2 `PatientProfile` に厚くなる:身長/体重、**慢性疾患の staging**
(`_generate_stage`:CKD G3a / NYHA II / 高血圧 Stage 2 …)、**ステージ由来の生理パラメータ**
(`STAGE_SEVERITY` が stage → severity_score、それが baseline vitals や physiology を駆動 —
例:高血圧 Stage 2 → 高い baseline 血圧)、常用薬、アレルギー、baseline vitals。

### 1d. 受診シミュレーション(daily loop)— `simulator/inpatient.py` ほか

受診タイプ別に分岐:
- **入院**: `inpatient.py:_simulate_patient()` → `inpatient.py:_admit()` (入院時の段階: 下の 1-2 と、encounter・入院時オーダー・処置) → `daily_loop.py:_run_daily_loop()`。
- **ED**: `emergency.py`。**外来**: `outpatient.py`。

入院の 1 日ループがデータの中心。おおまかに:

1. **重症度 → コース選択**: `event.severity`(連続 score)を `category_from_score` で
   mild/moderate/severe に。`sample_archetype(severity, profile, rng, protocol_archetypes=…,
   protocol_modifiers=…, patient=…)`(`clinical_course/engine.py`)が疾患 YAML の
   `course_archetypes`(6 正準アーキタイプの確率 + 患者リスク因子 `archetype_modifiers` 補正、
   AD-68)から **その患者の経過アーキタイプ**を 1 つ引く(smooth_recovery / dip_then_recovery /
   … / sudden_deterioration)。
2. **初期生理状態**: `apply_disease_onset(state, severity, protocol.initial_state_impact, …)` で
   疾患の onset を physiology 状態(inflammation_level / volume_status / perfusion_status /
   renal_function / cardiac_function …)に反映。
3. **日次で状態を進める**: `get_daily_directive(archetype, day, …)` がアーキタイプの
   `trajectory`(状態変数ごとの日次デルタ)を補間して状態を更新。
4. **合併症**: `evaluate_complications(day, state, patient, protocol.complications, …, severity=…)`
   が疾患 YAML の `complications`(発生率・リスク因子・state_impact・actions)を評価。
   `actions: ["icu_transfer"]` を含む合併症が発火すると ICU 転送。
   `start_antibiotic` (または `start_broad_spectrum_antibiotic`) を宣言する
   合併症は、発症時に経験的治療プロトコルの第一選択抗菌薬を発注する。
   `intubation` / `mechanical_ventilation` を宣言する合併症は発症時に状態駆動の経路で気道を確保し
   (人工呼吸器・ICU・手技)、抗凝固・制酸の治療アクションと中止アクション (抗凝固薬の保留、相互作用する
   NSAID の中止) も実行される。実行されるのは
   `modules/clinical_course/reference_data/complication_actions.yaml` に載るアクションだけで、
   それ以外のアクション文字列は臨床メモである。
5. **オーダ/検査/バイタル/投薬**: physiology 状態から `derive_lab_values` で検査値、
   vitals、`place_admission_orders` / `place_daily_lab_orders`(panel-aware)/ 画像
   (`place_imaging_orders`)/ MAR を生成。
6. **退院/死亡**: サンプルした LOS(疾患 YAML `target_los`)と `outcome_benchmarks`(死亡率)が
   予定の終点を決める。`discharge_gate.py` が状態に基づく退院基準を持ち、患者が退院可でない間は
   ループが退院を 1 日ずつ延ばす: 最終日またはその翌観察日までの昇圧薬・強心薬の投与
   (`vasoactive_support.py`)、AKI が回復していない・発熱が続く場合(`aki_response.yaml` の
   `max_extension_days` まで)、AF の心室応答数が調節できていない場合(`observation/ventricular_rate.py`、
   疾患の最大 LOS まで)。`--end`(snapshot)をまたぐ入院は最後まで生成し、出力ビューが in-progress として示す(AD-32)。ループは他にも、
   溶血検体の再採血、昇圧薬の開始、ケトアシドーシスの移行といった日次の規則を実行する
   (`simulator/README.md` 参照)。

結果は 1 患者 = 1 `CIFPatientRecord`。**scenario / severity / course / complications / labs は
すべて疾患 YAML 駆動**で、engine コードに臨床値をハードコードしない。

### 1e. Enricher(モジュール拡張)— `simulator/enrichers.py`

Base の受診シミュレーションの前後に、**opt-in / always-on モジュール**が 3 ステージで走る:

- **POST_POPULATION**(人口生成後・シミュレーション前): `allergy(10)` / `identity(10)`(JP
  マイナンバー/保険)/ `e66_bmi(15)` / `e88_81_syndrome(16)` / `k76_0_nafld(17)` / `g47_30_osa(18)`。
- **POST_ENCOUNTER**(1 受診の daily loop 完了直後、encounter simulator の内側): 臨床カスケード。
  順序固定 `device(70) → prophylaxis(75) → hai(80) → antibiotic(85) → imaging(90) →
  newborn(90) → discontinue_flip(91) → supersede_orders(91) → triage(93) → lab_derived_dx(94) → nursing_assignment(94)
  → document(95)`(同 order は名前順)。前段の `extensions[X]` を読んで次段が動く
  (device なしに HAI なし等)。
- **POST_RECORDS**(全患者シミュレーション後): cross-record。`nursing(20)` flowsheet /
  `immunization(30)` / `family_history(40)` / `code_status(50)` / `resuscitation(55)` /
  `care_level(60)` / `medication_monitoring(65)` / `health_checkup(70)` / `stage_refresh(900)`。

モジュールは `CIFPatientRecord.extensions[<module>]` にだけ書く(コア型への typed field 追加は
Base のみ)。新モジュール追加 = enricher を registry 登録するだけ(dispatch 本体は編集しない、AD-56)。

### 1f. CIF 書き出し

各患者の構造化データを `cif/structural/patients/<encounter_id>.json` に immutable で書く。
この時点で `document` モジュールは `ClinicalDocument` の **stub のみ**(metadata + author +
encounter binding、`narrative=None`)を作る。実際の自然文は Stage 2 で入る(AD-65)。

---

## 2. Stage 2 = `narrate`:ナラティブ生成(差し替え可能層)

`narrate --provider template |mock |ollama |bedrock |vllm |openai_compatible --version-id <id>` が
`cif/narratives/<version>/documents/<enc>/<doc>.json` を書く。

- `NarrativePass`(`document/narrative/passes.py`、ABC)が structural CIF を読み、患者 profile /
  labs / conditions / medications / scenario spine を入力に narrative を導出。
- **walk 順序 = (doc_type, language) group 単位**で、同 prompt prefix を共有する batch を逐次処理
  → LLM prompt cache hit 率最大化(変更禁止)。
- template と LLM で **同一 base class**。LLM 経路は `LLMService.complete_prompt()` が唯一の
  LLM 呼び出し口(AD-11)、prompt は `llm_service/prompts/{en,ja}/*.yaml`。
- version 化されるので、後で別バージョンを作って FHIR を作り直せる。

---

## 3. Stage 3 = `export-fhir`:CIF → FHIR R4

`export-fhir --narrative-version <id>` が `CIFReader` で structural + narrative を merge し、
`modules/output/fhir_r4/` 配下のテーマ別 builder(`conditions/`、`labs/`、`medications/`、
`encounters/`、`documents/` …)が FHIR resource を組む。

- **Bulk Data Access**(AD-31): resource type ごとに 1 NDJSON + `manifest.json`。Bundle でラップしない。
- builder は **CIF を読むだけ**。display は `display(system, code, lang)` + 明示的な fallback(code-mapping spec §4)、URI は
  `get_system_uri`、国→コード体系は `system_key_for` で解決(ハードコード禁止)。
- FHIR resource を足す = `register_bundle_builder` で builder を登録(AD-56、dispatch は編集しない)。
- 出力形式を足す = `register_output_adapter`(CSV が実例)。

出力する resource type には次が含まれる(Patient / Encounter / Condition / Observation / MedicationRequest /
MedicationAdministration / Procedure / DiagnosticReport / ServiceRequest / ImagingStudy /
DocumentReference / Composition / ClinicalImpression / CareTeam / AllergyIntolerance /
Immunization / FamilyMemberHistory / Coverage / Device / Specimen / Organization / Location /
Practitioner / PractitionerRole / Endpoint …)。

---

## 4. 1 人の入院患者を追う(具体トレース)

```
run_beta(config)                                   # simulator/engine.py
 └ generate_population(40000, "US", rng)            # 医療圏 40k 人
     → PersonRecord(age=78, chronic=["I10","N18"])  # 高血圧+CKD の 78 歳
 └ run_forward_loop(ctx, months)                    # simulator/phases/_forward_loop.py
 └ generate_monthly_events(...) 各月                 # population/engine.py
     → incidence 評価 → acute_mi 発症
     → sample_severity(acute_mi protocol, person)   # 疾患YAML分布×modifiers(高齢→severe寄り)
        = ("severe", 0.82)
     → requires_hospital = 0.82 > threshold = True
     → LifeEvent(acute_mi, severe, requires_hospital)
 └ activate_patient(person)                          # patient/activator.py
     → PatientProfile(stage: "CKD G3a"/"HT Stage 2", baseline BP ↑ by stage)
 └ イベント日に dispatch → _simulate_patient(event)   # _dispatch.py → inpatient.py
     → category_from_score(0.82) = "severe"
     → sample_archetype("severe", …, acute_mi.course_archetypes, .archetype_modifiers)
        = "dip_then_recovery"
     → apply_disease_onset(state, "severe", acute_mi.initial_state_impact)
     └ _run_daily_loop(...)  各日                     # 日次で状態→検査/vitals/orders/MAR
         → derive_lab_values(...)  troponin↑ CK-MB↑ Cr↑(CKD baseline)
         → evaluate_complications(...)  # acute_mi.complications
         → POST_ENCOUNTER enrichers: device→…→document(§1e)
     → CIFPatientRecord(orders, labs, vitals, mar, documents(stub), extensions{...})
 └ cif/structural/patients/ENC-....json 書き出し
--- narrate ---
 └ TemplateNarrativePass  → cif/narratives/template/documents/ENC-.../<document_id>.json (H&P 本文)
--- export-fhir ---
 └ conditions/conditions.py → Condition(acute_mi I21, stage "CKD G3a" …)
    labs/observations.py → Observation(troponin, Cr, …)
    medications/medications.py → MedicationRequest/Administration
    … → fhir_r4/*.ndjson
```

---

## 5. データを増やす/直すときの入口

| やりたいこと | どこを触るか |
| --- | --- |
| 新しい疾患 | `modules/disease/reference_data/<id>.yaml` を追加(既存疾患を雛形に)+ 発生率を locale に + 診断コードを `codes/data/` に登録。engine コード変更不要。`CONTRIBUTING-modules.md` |
| 新しい ED/外来条件 | `modules/encounter/reference_data/<id>.yaml` |
| 新しい検査値 analyte | `derive_lab_values`(`physiology/engine.py`)+ code_mapping + `codes/data/loinc.yaml` |
| 新しい FHIR resource | `modules/output/fhir_r4/<theme>/` に builder + `register_bundle_builder`(§3) |
| 新しい出力形式 | `OutputAdapter` + `register_output_adapter` |
| 新しいデータ種(モジュール) | `modules/<name>/` + enricher 登録(§1e)+ `extensions[<name>]` に書く |
| コード → 表示名 | `codes/data/<system>.yaml`(EN 必須、JA 任意)。`display(...)` + 明示的な fallback で解決 |

**必ず守る不変則**(詳細 `implementation-rules.md`):決定性(全乱数 seed 由来)/ CIF は code のみ
(display は出力時解決)/ 疾患 YAML の未知キーは `extra="forbid"` で load 時 raise / 重症度・
course・complications は疾患 YAML 駆動 / silent-no-op 防御(canonical constants + `_validate_*` +
completeness 不変則 test)。

---

## 6. なぜこの形か(設計の背骨)

- **population-driven**: 疫学を人口レベルで正しくスケールさせ、再入院や外来フォローを同一 person_id で
  追跡するため。
- **YAML 駆動**: 臨床値を Python に埋めず、疾患/検査/locale/コードを YAML 定義にすることで、
  「モジュール/疾患を足すだけ」で新データを生成できる(コンセプト要求 4・8)。
- **CIF 2 層 + 3 段 CLI**: ナラティブ品質を後から独立に上げられる(template → LLM)ため(要求 5・6)。
- **決定性**: 同 seed = byte 同一。refactor の byte-diff 検証と regression golden が成立する。
- **silent-no-op 防御**: 「動いているように見えて実は発火していない」バグが
  このプロジェクト最大の敵。canonical constants・fail-loud validation・発火 counter・completeness
  不変則 test の多層で防ぐ(`implementation-rules.md` §9)。
</content>
