# `clinosim.modules.encounter` — encounter 条件 protocol + 日次 cycle timeline

## 概要

入院 / ED / 外来 encounter に関する 2 つの関連責務を持つ:

1. **encounter-condition protocol registry** —
   [`reference_data/`](reference_data/) 配下の 47 YAML。外来 / ED 短期
   条件 (asthma attack、migraine、minor laceration、screening visit、
   allergic reaction、syncope、viral gastroenteritis、annual health
   screening、dialysis session、rehab outpatient 等) を扱う。
   [`clinosim.modules.disease`](../disease/README.ja.md) が担当する
   入院 / 外傷 protocol の兄弟 registry。
2. **入院日次 cycle timeline** — 1 入院 encounter に対する
   決定論的 admission → daily cycle → discharge の event 順序と、
   cursor / snapshot 境界を跨いで encounter id を安定化する
   決定論的 hash-based encounter-id suffix。

## Scope

- **In scope**: `EncounterConditionProtocol` Pydantic schema + child
  model (`OutpatientSoapTemplate`, `EdNoteTemplate`, `EdPhysicalExam`,
  `EdTriageTemplate`, `EncounterNarrativeSpec`, `SymptomOnset`,
  `ScreeningSchedule`, `ScreeningLab`, `VisitProcedure`、および型付きの
  workup / treatment / prescription / scenario 節)、per-protocol loader
  + 全 registry loader (共に `@lru_cache`)、`screening_schedule` と
  `protocol_min_age` / `AGE_DISTRIBUTION_MIN_AGE`、F1 cross-cursor 安定 id
  式付き `create_inpatient_encounter`、`generate_daily_cycle`
  (日次 event 骨格、日本の中規模病院 cadence — morning vitals
  06:00、morning labs 06:30、rounds 09:00、afternoon vitals
  14:00、evening vitals 18:00、evening meds 18:30、night check
  22:00)、`generate_encounter_timeline` (admission + daily × N +
  discharge を時系列 sort)。
- **Out of scope**: 入院 / 外傷 / 労災 protocol
  ([`clinosim.modules.disease`](../disease/README.ja.md))、narrative
  rendering
  ([`clinosim.modules.document.narrative`](../document/narrative/README.ja.md))、
  encounter simulation / stateful daily loop
  ([`clinosim.simulator`](../../simulator/))、FHIR `Encounter`
  emission ([`clinosim.modules.output`](../output/README.ja.md))。

### 縦断サービスライン encounter shape (v0.5 → v0.6.0)

上記 47 YAML protocol は ED / 外来主訴 episode を対象とする。以下 2
縦断サービスラインは `reference_data/` protocol 非依存で、shape は
[`clinosim/locale/shared/perinatal.yaml`](../../locale/shared/perinatal.yaml)
と
[`clinosim/locale/shared/chronic_followup.yaml`](../../locale/shared/chronic_followup.yaml)
に直接持つ:

- **周産期分娩 Encounter** (母親側、IMP admission、admit / discharge dx `O80`、
  secondary dx `Z37.0`、LOS JP 5 日 / US 2 日、部門は `obstetrics_gynecology`、
  `department_rollup` で集約 (同梱の病院設定では `primary_care`)。delivery Procedure
  US CPT `59400`、JP は正常分娩が保険外のため K コードなし)。母親は分娩の `labor_hours_before_delivery` 時間前 (経腟 2 時間 / 帝王切開 1 時間) に陣痛期として入院し、全ての order が入院期間内に入る。分娩 Procedure と新生児の入院は分娩時刻、退院は分娩 + LOS。`O80` (帝王切開は `O82`) は合併症のない分娩のみ: 妊娠合併症を引いた分娩は最初の合併症を主病名として入院し (残りは working diagnosis)、出産に合わない合併症は落とす (`O60.1` は 37 週未満のみ、`O64.9` は帝王切開のみ。`perinatal.yaml complications.bernoulli_draws`)。残った各合併症は record にデータを残す (`complications.effects`: 妊娠高血圧腎症は 48 時間 140/90 mmHg 以上の血圧、血小板・AST・ALT・クレアチニン、硫酸マグネシウムとラベタロールの order。妊娠糖尿病は血糖と HbA1c。前期破水は WBC と CRP)。母親は入院日ごとの Barthel (ADL) 評価を持ち (`maternal_adl`)、nursing enricher が Braden / Morse を導出する。母親の record は notes 用に `extensions["delivery"]` (`mode` / `gestational_age_days` / `complication_codes` / `estimated_blood_loss_ml`。値は delivery Procedure と同じで `delivery_outcome.ebl_ml` から) を持つ。
- **新生児の出生時体重・身長** (Issue #3667): 新生児 profile の `weight_kg` / `height_cm` / `bmi` は出生日の体重・身長 Observation の値 (出生 encounter の `encounter_anthropometrics`) で、定数ではない。
- **新生児 Encounter** (IMP admission、`admit_source = "born"` —
  [`clinosim/codes/hl7_encounter.py`](../../codes/hl7_encounter.py) の
  `AdmitSource.BORN` の値で、
  [`clinosim/types/encounter.py`](../../types/encounter.py) の `str` 型
  `Encounter.admit_source` に格納、`admit_source_encounter_id` が母親の
  分娩 encounter を指し新生児側の FHIR `Encounter.partOf` に emit、
  LOS は母親から継承、discharge dx `Z38.0`)。
- **産褥 (postpartum) 外来 encounter × 2** — 分娩後 ~1 週間 / ~4 週間の
  `chronic_visit` event、disease_id `Z39`、`chronic_followup.yaml` に
  entry。
- **中絶外来日帰り手術 Encounter** (O03.9 spontaneous / O04.5 induced、
  15–19 → 35–44 の年齢帯 gate)、config は `perinatal.yaml::abortion`。
  中絶 outcome が発火した場合は delivery / newborn chain は emit しない。
- **化学療法 Encounter** (`chemo_visit` 外来 event) — 各 regimen
  cycle につき 1 件、cadence は
  [`clinosim/locale/shared/chemo_regimens.yaml`](../../locale/shared/chemo_regimens.yaml)
  から。Encounter は分娩 / 化学療法 Procedure と、([`order`](../order/README.ja.md)
  経由の) regimen `cycle_orders` 各 Day-1 薬剤に対する per-cycle
  MedicationRequest + MedicationAdministration を持つ。放射線治療
  encounter も同様。visit は regimen の `administration` 経路 (`iv` /
  `oral` / `subcutaneous` / `intravesical`) に従い、受診理由と投与
  Procedure (点滴・注射・膀胱内注入。経口 regimen は処方のみで Procedure
  も MedicationAdministration も無い) は `chemo_regimens.yaml::administration`
  から決まる。細胞傷害性 regimen の `pretreatment_labs` (CBC) は当日採血し、
  visit は自コースの何コース目か (`ConditionEvent.chemo_cycle`) を記録する
  (Issue #3568)。

## Public API

`__init__.py` は時間許容表 (Issue #3983) と reference ファイルの accessor を export する。protocol と engine の名前は各 submodule から import:

```python
from clinosim.modules.encounter import (
    TIMED_ITEM_CLASSES,              # record invariant が検査する CIF の時刻付き item 種別
    ItemClassAllowances,             # 1 つの item 種別の許容 (hours_for(encounter_type))、Issue #4067
    TemporalAllowance,               # 1 件の許容 (item 種別、時間、basis、理由) の Pydantic model
    TemporalAllowanceTable,          # reference_data/rules/temporal_allowances.yaml の Pydantic model
    load_temporal_allowances,        # () -> dict[item_class, ItemClassAllowances]  (@lru_cache=1)
    known_condition_ids,             # () -> tuple[str, ...]: reference YAML を持つ全 condition id (ファイル名順、何も load しない)
    encounter_yaml_path,             # (condition_id) -> その id の reference YAML の Path
)

from clinosim.modules.encounter.engine import (
    DailyCycleEvent,                 # dataclass (timestamp, event_type, data)
    create_inpatient_encounter,      # (patient_id, admission_datetime, chief_complaint="…", department_id="internal_medicine", visit_number=1) -> Encounter
    generate_daily_cycle,            # (encounter, day_number) -> list[DailyCycleEvent]  (シミュレータは呼ばない。SPEC.ja.md の 3 を参照)
    generate_encounter_timeline,     # (encounter, total_days) -> list[DailyCycleEvent]
)

from clinosim.modules.encounter.protocol import (
    EncounterConditionProtocol,      # Pydantic BaseModel
    EncounterNarrativeSpec,          # narrative wrapper
    OutpatientSoapTemplate,          # SOAP note field
    EdNoteTemplate,                  # ED physician note field
    EdPhysicalExam,                  # ED physical exam sub-model
    EdTriageTemplate,                # ED triage sub-model
    load_encounter_condition,        # (condition_id) -> dict  (@lru_cache=64)
    load_all_encounter_conditions,   # () -> dict[condition_id, dict]  (@lru_cache=1)
    SymptomOnset,                    # 症状の発症時期 (unit + range)
    DEFAULT_SYMPTOM_ONSET,           # onset 未指定時の既定値 (days, 1-3)
    ScreeningSchedule,               # screening の受診間隔 / 対象年齢 / 受診率
    ScreeningLab,                    # 年齢 / 性別 / BMI で追加する検査
    VisitProcedure,                  # 受診ごとに実施する処置 (code / SNOMED / 名称 / 所要時間)
    AGE_DISTRIBUTION_MIN_AGE,        # age_distribution → 最低年齢
    protocol_min_age,                # (spec) -> int | None  (min_age、なければ age_distribution の下限)
    screening_schedule,              # (condition_id) -> ScreeningSchedule  (screening protocol の schedule (無ければ ValueError))
    discharge_instructions_for_age,  # (protocol, age_months) -> 退院指導; 年齢条件付きの項目は `min_age_months` 未満で `younger` を返す (12か月未満に蜂蜜を勧めない)
)
from clinosim.modules.encounter.discharge_outcome import discharge_outcome
# (encounter, *, deceased) -> 終了した入院の退院時転帰キー (improved / remission /
# unchanged / worsened / death_from_condition / death_other / other)。DPC 様式1 の
# 退院時転帰で、locale/shared/discharge_outcomes.yaml の順序付き規則で経過から導く
# (Issue #3150)。国ごとの符号化は locale/<cc>/code_mapping_discharge_disposition.yaml。
from clinosim.modules.encounter.timing import (
    EncounterWindow,                 # frozen dataclass (start, end=None): 受診の期間。end が None なら上限なし
    place_in_window,                 # (when, window, policy="clamp") -> datetime。clamp は始点より前の時刻を始点に、閉じた終点より
                                     # 後の時刻を終点に留める (encounter.window.clamped として数える)、Issue #4202
)
```

## 決定論

- **Encounter ID は counter 派生ではなく hash 派生** (F1 fix)。
  `_encounter_id_suffix(patient_id, admission_datetime,
  chief_complaint, department_id, visit_number)` は 5 入力を
  SHA-256 digest に折り込み先頭 6 bytes を取り
  `_ENCOUNTER_SUFFIX_MODULUS = 10**12` (12 桁 10 進) で mod する。
  cursor 独立 — `snapshot_date` のみが異なる 2 run は上流で処理された
  無関係 encounter 数によらず同一 encounter に同 id を割り当てる。
  12 桁幅は p=500 の cohort で 6 桁幅が単一患者内衝突を起こした
  実測から選定。
- 日次 cycle + timeline 生成は pure: `rng` 引数無し、cadence 時刻
  (06:00 / 06:30 / 09:00 / 14:00 / 18:00 / 18:30 / 22:00) は固定。
- Protocol loader は pure。`EncounterConditionProtocol` は必須 field
  (`condition_id`, `chief_complaint`, `encounter_type`, `department`)
  と、`icd10_code` / `diagnosis_variants` (受診ごとに変わる診断の
  国別コードの重み付きリスト、Issue #3279。variant は `site` グループと SNOMED CT の `body_site_snomed` も持てる: 軽症裂傷は部位でコード化し、創処置の Procedure は `visit_body_site` で部位を `bodySite` に取り、workup の画像項目の `sites: [...]` はその部位の受診にだけ出す、Issue #3680) のちょうど一方を求め、optional section (workup, treatment, discharge
  prescriptions, narrative 等) をすべて型付き field で宣言し、未知の
  key を拒否する (`extra="forbid"`)。プロトコルの `follow_up_by_closure` (Issue #3681: `treatments`・任意の `sites`・`en`・`ja` の項目) により、ED ノートの follow-up は受診で出した閉鎖処置に従う (最初に一致した項目、`visit_follow_up`)。どれも出さなかった受診には `follow_up` を使う。各 treatment はプロトコルが出すもの、各 site は `diagnosis_variants` の site グループでなければならない。治療を行ったと述べる `discharge_instructions` の項目には `when_ordered: [treatment 名]` (Issue #3879) を付け、その治療を出した受診にだけ表示する (`ordered_treatment_names` が注文 ID `...-ED-T<i>` と表示名から判定し、`visit_follow_up` と共用)。名前はプロトコルの treatment でなければならない。load 時に全 `route:` 値を共有
  route 語彙でも検査する。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key` (`discharge_outcome.py`)。
- `pydantic` — schema (`extra="forbid"`)。
- `yaml` — YAML パーサ。
- `clinosim.types.encounter` — `Encounter`, `EncounterStatus`,
  `EncounterType`。
- `hashlib.sha256` — encounter-id 導出。
- `clinosim.codes.route` (`iter_route_values`, `validate_yaml_route_value`)
  — loader 内で lazy import (`route:` 語彙検査)。
- `clinosim.modules.observation.engine` — `canonical_lab_name`、
  `lab_panel_components` (lazy。`ScreeningLab` の検査名検証)。
- `clinosim.codes.code_exists` (lazy。`VisitProcedure` の code 検証)、
  `clinosim.locale.loader.load_code_mapping` (lazy)、
  `clinosim.age_bands.parse_closed_age_band` (lazy)、
  `clinosim.datafiles.load_data_yaml`、`clinosim.datafiles.load_validated_yaml`
  (時間許容表)。
- `clinosim.fired_counters.count` — `timing.place_in_window` の `encounter.window.clamped` カウンタ。
- `clinosim.modules.population` — `age_at_measurement`（関数内の遅延 import）。

## 定数と設定

- **時間許容表** (Issue #3983):
  [`reference_data/rules/temporal_allowances.yaml`](reference_data/rules/temporal_allowances.yaml)
  は encounter の終了後に記録されてよい時刻付き item 種別を、上限時間 (hours)、
  任意の encounter 種別リスト、理由とともに定める (`basis: modelling` は
  本シミュレータ自身の挙動、`basis: source` は出典の記載が必須)。
  `tests/invariants/` の record invariant が読む (encounter lifecycle spec §5)。
  `reference_data/` 直下の `*.yaml` はすべて encounter condition として読まれる
  ため、サブディレクトリに置く。encounter 種別が重ならなければ 1 つの item 種別に
  複数の行を置ける (Issue #4067: 外来受診後と ED Encounter 後の検査結果)。
- **encounter-condition YAML registry**: [`reference_data/`](reference_data/)
  — 47 file (1 condition = 1 file、filename = condition_id +
  `.yaml`)。外来慢性フォロー、ED 短期、screening (mammography /
  colonoscopy / diabetic retinopathy / annual health screening)、
  rehab、dialysis、cardiac rehab、smoking cessation、mental health
  follow-up の condition class をカバー。各 entry は chief-complaint、
  physical-exam template、narrative section (SOAP / ED-note /
  triage)、臨床 metadata を保持。
- **出生ごとの新生児 ED condition** (Issue #3063): `neonatal_fever.yaml` は
  ED 受診 mix からは引かれない (`probability: 0`)。各乳児は最大 1 回、
  確率 `incidence_per_1000_births` (US 4.56、JP は出典が無いため無し) で、
  日齢 `min_age_days`-`max_age_days` のいずれかの日に受診する。person id の
  hash で決まる (`phases/_ed_slot.py::neonatal_ed_onsets`)。この期間内の
  乳児には他の ED condition を当てない (`neonate_excluded`)。受診では重症
  細菌感染症の検査、`procedures_by_age_days` (日齢 8-21 の腰椎穿刺)、
  体重あたりの抗菌薬初回投与を行い、`transfer_pediatric` (HL7
  `other-hcf`) で転院搬送する。小児病棟のある病院ではこの ED 受診は生じない
  (`admitted_with_inpatient_unit`)。
- **ED ノートの内容** (Issue #3244、#3251): `ed_note_template.physical_exam` は系統別の問題焦点型診察 (`general` / `heent` / `cardiovascular` / `respiratory` / `abdominal` / `skin` / `musculoskeletal` / `neurological` / `psychiatric`)。ノートは全 locale で来院時バイタル (疼痛スコア付き) を診察の前に記載し、トリアージノートにもバイタルを記載する。テンプレートは所見を書き、指示文 (「reviewed」「を確認。」) は書かない。受診ごとに異なる所見 (熱傷の部位・機転、足関節の左右) は `ed_note_template.variants` (言語別の並列リスト、`{<name>_<lang>}` で参照) に置き、encounter id のハッシュで 1 件を選ぶため HPI と診察が一致する (`group__` 接頭辞を共有する名前は同じ index を選ぶ)。`ed_note_template.variants_by_diagnosis` に挙げた group は `diagnosis_variants` に紐づく: 各リストの i 番目が診断 variant i に対応し (リスト長は load 時に検査)、受診は自分の診断コードの元になった variant の要素を記載する (熱傷の部位が診断コードの部位と一致する。JP の熱傷コードのように側を区別できない場合は該当 variant の中から encounter id のハッシュで選び、診断が記録されていなければ通常の受診ごとの抽選)。HPI・診察テキストの placeholder はすべて解決できなければならない (ガードテスト `test_ed_note_content_3244.py`)。ワークアップは検査を値つきで、画像を読影レポートの impression つきで (検査名ごとに 1 件) 記載し、disposition に帰宅時処方 (薬剤・用量・頻度・日数。narrative context は `rx_frequency` / `rx_duration_days` を持つ) を記載し、トリアージ詳細とトリアージノートにアレルギーを記載する。
- **プロトコルの workup・treatment 項目** (Issue #3916, #3928, #3925): `workup.labs` の各項目は loader が知る検査でなければならない (ECG は `imaging` に置く。バイタルや病歴項目は `order_routing.yaml` で宣言する)。薬を指す `treatment` 項目は名前に量を含める (`IV normal saline 500mL`、`Tetanus toxoid 0.5mL`)。どちらも全プロトコルを走査するテストで守る。ED 受診の持ち帰り処方は、自宅薬に加えて院内で投与した薬に対しても薬剤安全性ゲートを通す。
- **帰宅時処方の用量** (Issue #3594): `discharge_prescriptions[]` の各エントリは 1 回量を必ず持つ。`dose` (`10mL`・`2 puffs`・`0.3mg` のような量、または薬剤名に書いた規格)、点眼・外用薬では用法テキスト (`1 drop in the affected eye`)。`locale_dose` で国別に上書きでき (`locale_name` と同様)、`min_age_years` は添付文書の対象年齢未満では処方しない。どの国でも量も用法も得られないエントリは protocol モデルが拒否する (`prescription_dose`)。MedicationRequest は量なら `doseAndRate.doseQuantity` を、量・用法とも `dosageInstruction.text` (用法は `dose_phrases` 表で日本語化) を持つ。ガードテスト `test_ed_take_home_rx_dose_3594.py`。
- **ED 画像検査の国別指定と異常率** (Issue #3294): `countries` を持つ `workup.imaging` 項目はその国でのみオーダーする (`protocol.py::study_in_country`、抽選の後で適用するため受診の乱数列は変わらない)。`abnormal_rate_by_severity` はオーダーに載って画像 enricher に渡り、`impression_templates.yaml` に受診疾患のテンプレートがあればそれで読影する (手関節骨折・肩関節脱臼は film が受診診断を示す)。出典のある率: 片頭痛の頭部 CT 3.7% (頭蓋内病変、Serinken ら、West J Emerg Med 2026)、高齢者転倒の頭部 CT 4.4% (有意な急性外傷性出血、Dubucs ら、PLOS Med 2026)、足関節 X 線 10.9% (骨折、Schiper ら、Acta Ortop Bras 2023)、腎疝痛の CT 64% (結石、Alnazari ら、Urol Ann 2024)。各項目の脇に出典を記載。他の疾患は従来どおり汎用の陰性レポート。
- **ED 画像検査のレッドフラグ** (Issue #3238): `workup.imaging` の各項目は
  `required_if` にレッドフラグを列挙できる。いずれかに該当すると、
  `probability` の抽選で外れても検査をオーダーする (`protocol.py::imaging_red_flag`、
  ED 受診が読む)。1 つのレッドフラグ内の条件はすべて満たす必要がある:
  `min_age`、`conditions` / `without_conditions` (`codes/data/valuesets.yaml`
  の value-set group)、`medication_classes` (常用薬の薬剤カタログ分類)。group と
  分類はロード時に検証する。片頭痛は 50 歳以降の発症 (一次性頭痛の既往なし)、
  免疫不全、悪性腫瘍で頭部 CT を行う (ACR Appropriateness Criteria Headache の
  variant 7)。脳振盪と高齢者の転倒は抗凝固薬内服中なら頭部 CT を行う (NICE
  NG232 1.5.13)。強制オーダーの時刻は stream を使わない draw で決めるため、
  受診内の他の draw は動かない。
- **Encounter-id 形状** (`engine.py`):
  - `_ENCOUNTER_SUFFIX_MODULUS = 10**12` — 12 桁 suffix modulus。
  - Encounter id: `ENC-{patient_id}-{suffix:012d}`。
  - Episode id: `EP-{patient_id}-{suffix:012d}`。
  - Disease-event id: `DE-{patient_id}-001`。
- **日次 cycle cadence** (`generate_daily_cycle`、hard-coded):
  06:00 morning vitals · 06:30 morning labs · 09:00 rounds ·
  14:00 afternoon vitals · 18:00 evening vitals · 18:30 evening
  meds · 22:00 night check。「日本の中規模病院」を前提とし、他の
  cadence は per-country 拡張余地。

## ディレクトリ構造

```
clinosim/modules/encounter/
  __init__.py                     時間許容表を export
  engine.py                       入院 encounter 生成 + 日次 cycle timeline
  protocol.py                     EncounterConditionProtocol + child model + loader
  temporal_allowances.py          TemporalAllowanceTable + load_temporal_allowances (Issue #3983)
  timing.py                       EncounterWindow + place_in_window — 時刻を持つ項目を受診の期間に置く (Issue #4202)
  reference_ids.py                known_condition_ids / encounter_yaml_path: reference YAML を持つ condition id の一覧 (ファイル名のみ。import 時 validator の中でも安全)
  discharge_outcome.py            discharge_outcome — 完了した入院の DPC 退院時転帰 (locale/shared/discharge_outcomes.yaml の規則、Issue #3150)
  reference_data/
    <condition_id>.yaml           47 file (外来 / ED / screening condition ごと 1 file)
    rules/temporal_allowances.yaml  encounter 終了後に記録されてよい item 種別
  SPEC.md / SPEC.ja.md            仕様書 (種別、ID、プロトコル、時刻の処理、未実装の項目)
```

**`enricher.py` / `audit.py` は存在しない**。

## Enricher 配線

該当なし — 本モジュールは data + primitives 層であり enricher では
ない。`register_builtin_enrichers` に登録なく、`ENRICHER_SEED_OFFSETS`
にも seed 未登録。simulator が必要なものを直接 import する。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Simulator boot + 全 encounter simulator | [`clinosim/simulator/{inpatient,outpatient,emergency,perinatal,unknown_condition,enumerate,cli_test_encounter,cli}.py`](../../simulator/), [`clinosim/simulator/phases/_ed_slot.py`](../../simulator/phases/_ed_slot.py) | `create_inpatient_encounter` と condition-protocol loader を import。 |
| Triage | [`clinosim/modules/triage/engine.py`](../triage/engine.py) | `load_all_encounter_conditions` を読む。 |
| Narrative | [`clinosim/modules/document/narrative/passes.py`](../document/narrative/passes.py) | 外来 / ED template flow で `EncounterConditionProtocol.narrative` を read。 |
| Encounter-type FHIR mapping | [`clinosim/modules/output/fhir_r4/encounters/`](../output/fhir_r4/encounters/) | protocol が持つ encounter class + type 文字列を消費。 |
| オーダーの配置 | [`clinosim/simulator/{emergency,inpatient,mixed_condition}.py`](../../simulator/) | 救急・入院時ワークアップ・併存疾患のオーダー時刻を `timing.place_in_window` で期間の中に置く (Issue #4202)。 |

## テスト

```bash
pytest tests/unit -k encounter -q
```

個別ファイル:

- [`tests/unit/modules/encounter/test_encounter_protocol_validation.py`](../../../tests/unit/modules/encounter/test_encounter_protocol_validation.py)
  — 47 YAML 全体に対する Pydantic schema 検証 (必須 field、未知 key の拒否)。
- [`tests/unit/simulator/test_encounter_archetype_severity.py`](../../../tests/unit/simulator/test_encounter_archetype_severity.py)
  — archetype × severity coverage。
- [`tests/unit/modules/encounter/test_encounter_features.py`](../../../tests/unit/modules/encounter/test_encounter_features.py)
  — condition ごとの期待 feature キー。
- [`tests/unit/simulator/test_cli_test_encounter_format.py`](../../../tests/unit/simulator/test_cli_test_encounter_format.py)
  — CLI encounter-id 形式 guard (F1 安定性)。
- [`tests/unit/output/test_fhir_encounter_*`](../../../tests/unit/output/)
  — FHIR 側統合 guard (encounter reason code JP、ED delegation、
  type codes YAML)。
- [`tests/unit/modules/encounter/`](../../../tests/unit/modules/encounter/)
  — module-scoped unit test (`test_temporal_allowances_3983.py`: 許容表の model と loader。`test_encounter_window_4202.py`: `place_in_window`)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
