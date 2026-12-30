# `clinosim.modules.newborn` — 新生児の出生入院中の臨床 workup

## 概要

実際の新生児カルテが出生入院中に必ず持つ臨床イベントのうち、他の
module が担当していないものを emit する。
`simulator/perinatal.py` (Encounter + Patient の枠を担当) と
`clinosim.modules.pediatric` (退院後の well-child 受診を担当) の間の
ギャップを埋める。

module 境界の根拠と、`perinatal.py` や
`pediatric/` に組み込むより専用 module の方が優れる理由は
[Issue #1252 の設計コメント](https://github.com/TomoOkuyama/clinosim/issues/1252)
にある。

## Scope

- **In scope**: 新生児側 CIF レコード
  (`condition_event.condition_type == "newborn_birth"`) で発火する
  出生入院中の臨床イベント。次をすべて実装済み:
  - ビタミン K 予防投与 (`MedicationAdministration` — JP は入院期間内
    であれば day 0 / 7 に経口 K2 シロップ、US は 1 mg IM)。
  - 新生児の `baseline_vitals` からの勤務帯ごとのバイタルサイン
    (`VitalSignRecord`)。各測定値は baseline を中心に新生児の正常範囲
    (`shift_vitals.measurement`: 心拍数 110-160、呼吸数 30-60、体温
    36.5-37.5、SpO2 95 以上) の中でばらつき、入院ごとの sub-stream から
    引く (Issue #2989)。
  - 1 分 / 5 分 Apgar スコア (`Observation`、LOINC 9272-6 /
    9274-2)。
  - AABR 聴覚スクリーニング (`Procedure`、SNOMED 413083006)。
  - タンデムマス法による先天代謝異常マススクリーニング
    (`Procedure`、SNOMED 428447008、加えて `ServiceRequest` +
    `Specimen` + `Observation` + `DiagnosticReport` の workflow)。report と result の `performer` は国別のスクリーニング
    検査機関 `Organization` (YAML の
    `metabolic_screen.performer_organization`)。
  - 経皮ビリルビン (新生児 1 人につき 1 本の推移: 1-3 日目に共通の個体レベル `bilirubin.level_correlation`、各日の周辺分布は設定の正規分布。Issue #3668。ピークが `bilirubin.documentation_threshold_mg_dl` 以上なら出生入院の診断に P59.9 新生児黄疸を追加。Issue #3669)、CCHD パルスオキシメトリスクリーニング
    (`Observation`)、US のエリスロマイシン眼軟膏予防投与
    (`MedicationAdministration`。JP config は薬剤を宣言しないため
    何も emit されない)。
- **新生児 1 人 1 回の重複排除** (Issue #1736): 聴覚
  スクリーニングと代謝スクリーニングは module レベルの
  `(patient_id, SNOMED)` tracker で gate されるので、1 つの患者 id は各
  スクリーニングを 1 回だけ受ける。実行中に生まれた子は自身の
  `POP-NNNNNN` id を持つ (Issue #4764)。母親を含む population 無しで
  作るレコードだけが `<mother_id>-BABY` になる。tracker
  (`has_perinatal_baseline_emitted` /
  `mark_perinatal_baseline_emitted`) は
  `clinosim.simulator.engine.run_beta` の冒頭と
  `tests/conftest.py` の autouse fixture でリセットされる。
- **出生時の診断** (Issue #4877): 新生児の Z38.0 系コードは分娩様式と国の ICD-10 版で決まる (`perinatal.yaml` の `newborn.birth_diagnosis_code`)。US の ICD-10-CM は Z38.00 (経腟) / Z38.01 (帝王切開)、JP の WHO ICD-10 にはこの区別がないためどちらも Z38.0。
- **Out of scope**: NICU 病態 (Z38.0 の健常新生児のみ)、多胎
  (Z37.2 / 3 / 4 / 5 — 単胎のみ)、自宅 / 助産所での分娩、退院後の
  投与 (例: JP の 1 か月時ビタミン K 投与)。

## Public API

```python
from clinosim.modules.newborn import (
    load_newborn_config,               # locale schedule loader (cached)
    is_newborn_birth_record,           # firing-gate predicate
    build_vitamin_k_administrations,   # (record, country) -> list[MedicationAdministration]
    build_newborn_shift_vitals,        # (record) -> list[VitalSignRecord]
    build_apgar_scores,                # (record) -> list[dict]
    build_hearing_screen_procedure,    # (record) -> ProcedureRecord | None
    build_metabolic_screen_procedure,  # (record, country) -> ProcedureRecord | None
    build_bilirubin_observations,      # (record) -> list[dict]
    build_cchd_pulse_ox,               # (record) -> list[dict]
    build_ophthalmic_prophylaxis,      # (record, country) -> list[MedicationAdministration]
    PERINATAL_BASELINE_SNOMEDS,        # {"413083006", "428447008"}
    has_perinatal_baseline_emitted,
    mark_perinatal_baseline_emitted,
    reset_perinatal_baseline_tracker,
    enrich_newborn,                    # POST_ENCOUNTER enricher entrypoint
)
```

`engine.build_metabolic_screen_workflow_data` (再 export されない) が
ServiceRequest / Specimen / DiagnosticReport の payload を構築する。payload は
`collected_datetime` (足底採血) と `result_datetime` (検査機関が結果を報告する時刻、
Issue #3358) を持つ。結果は採血の数日後で、`metabolic_screen.result_turnaround`
(国別。US は ACHDNC の time-frame goals、JP は札幌市の公表値に基づく) から
専用の sha256 サブ RNG で引く。FHIR の DiagnosticReport / Observation の `issued` は
`result_datetime` を読む。この時刻より前に書かれる文書は結果待ちと記述する。エンリッチャーは常に結果を作り、終了日を読まない。終了日より後に報告される結果 (AD-32, Issue #4344) は出力ビュー (`simulator/snapshot_view.py::_view_newborn_screen`) が伏せる: payload は `result_datetime` / `outcome_key` / `outcome_code` の代わりに `result_pending` を持ち (カウンタ `newborn.metabolic_screen.result_pending`)、FHIR は DiagnosticReport を `registered`、ServiceRequest を `active` とし、結果の Observation は出さない。スクリーニングの足底採血 `Procedure` も `outcome` を述べない (結果が出るまで分からない): 同じ判定で `outcome_code` を空にして `outcome_pending` を立てる (Issue #4387)。結果が出た後の採血 `Procedure.outcome` は、どちらの判定でも SNOMED 385669000 Successful (検体は採取できた。`newborn_screening.yaml` の `procedure_outcome`)。パス / 要精査の判定は結果 Observation の値と DiagnosticReport の `conclusionCode` に、結果概念 SNOMED 260385009 Negative (パス) / 10828004 Positive (要精査) (`result_pass` / `result_refer`) で述べる (Issue #4424)。聴覚 (AABR) の `Procedure` は検査そのもので結果リソースを出さないため、その `Procedure.outcome` は引き続き判定を持つ (`outcome_pass` / `outcome_refer`)。聴覚の結果 Observation はこの変更の範囲外。全文書は単一の状態関数 `document.narrative.context.newborn_metabolic_status` で扱う (未採取: 記載なし、採取後: 提出済・結果待ち、`result_datetime` 以降: 結果)。

## 出力先

`enrich_newborn` は新生児レコードに以下を追記する:

- `medication_administrations` — ビタミン K + 眼軟膏予防投与。
  各投与の `administered_by` は投与看護師で、`enricher._set_giving_nurse`
  が `clinosim.modules.order.placed_order_mar.stable_nurse` 経由で選ぶ —
  出生 encounter の病棟 (無ければ診療科) の看護師を order id から RNG
  なしで安定に選択 (Issue #2824)。
  各投与の元となる標準オーダーはプロトコルの用量をオーダー用量パーサ経由で保持する
  (`dose_quantity` / `dose_unit`。眼軟膏の「1 cm」のように数値量のない用量は
  `dose_text_en`)。`MedicationRequest` に用量が出る (Issue #3595)。
  複数回の投与が 1 つのオーダーに紐づく場合 (JP のビタミン K 投与スケジュール) は、
  オーダーの終了を入院中の最後の投与時刻にする (Issue #4042)。
- `vital_signs` — 勤務帯ごとのバイタル。
- `procedures` — 聴覚 + 代謝スクリーニングの `ProcedureRecord`。
- `extensions["newborn"]` — `apgar`、`bilirubin`、`cchd_pulse_ox`、
  `metabolic_screen` の payload。[`fhir_emit.py`](fhir_emit.py) の
  `_bb_newborn_*` bundle-builder がこれを描画し、
  `clinosim/modules/output/fhir_r4/builder.py` がそれを import する。

## Enricher 登録

`clinosim/simulator/enrichers.py` に
`POST_ENCOUNTER order=90` として登録され、JP / US locale で always-on:

- `imaging` (同じ order 90、同 order は名前順) の後に実行し、module が
  完全に埋まった encounter を参照できるようにする。
- 終了した入院の薬剤オーダーを閉じる `supersede_orders` (91) の前に実行し、
  この module が追加するビタミン K / 点眼予防のオーダーが新生児の退院時に
  閉じられるようにする (Issue #2951)。
- `triage` (93) と `document` (95) の前に実行し、ビタミン K 投与に
  言及する narrative が MAR エントリを既に参照できるようにする。

## 設定

`reference_data/newborn_screening.yaml` — locale 別のプロトコル
パラメータ。repo の規約 (定数はコードではなく yaml に置く) に従い、
臨床的に意味のある定数はすべてここにある。engine は用量 / 日数 /
薬剤名をハードコードしない。

トップレベルキー: `bilirubin`、`cchd_pulse_ox`、`ophthalmic_prophylaxis`、
`metabolic_screen`、`hearing_screen`、`apgar`、`shift_vitals`、
`vitamin_k`。例えばビタミン K ブロックは:

```yaml
vitamin_k:
  jp: {drug_name, dose, route, schedule_days, within_hours_of_birth, yj_code}
  us: {drug_name, dose, route, schedule_days, within_hours_of_birth, rxnorm_code}
```

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`, `set_attr_or_key`。
- `clinosim.codes` — `code_exists`, `display`, `loinc_for`, `snomed_for`, `procedure_anesthesia`, `ucum_quantity` と LOINC / SNOMED の map。
- `clinosim.locale` — `t`, `language_slot`, `localized_field`, `narrative_label` (言語別の出力文)。
- `clinosim.countries` — `lang_for` (`enricher.py` の関数内の遅延 import)。
- `clinosim.datafiles` — `load_data_yaml`、`clinosim.seeding` — `ENRICHER_SEED_OFFSETS`・`derive_sub_seed`、`clinosim.determinism`。
- `clinosim.types` — `Order`, `OrderStatus`, `OrderType`, `MedicationAdministration`, `VitalSignRecord`, `ProcedureRecord`, `ChronicCondition`。
- `clinosim.modules.order` — `parse_dose_string`, `stable_nurse` (`enricher.py` の関数内の遅延 import。新生児の薬剤オーダーが用量パーサと MAR の看護師選択を再利用する)。
- `clinosim.modules.output` — `dual_slot_concept`, `encounter_ref`, `patient_ref`, `wrap_as_identifier` (`fhir_emit.py` の関数内の遅延 import。bundle builder の FHIR 生成ヘルパ)。
- 他の `clinosim.modules.*` は import しない。

## ディレクトリ構造

```
clinosim/modules/newborn/
├── __init__.py            # 公開 re-export (__all__)
├── engine.py              # config loader、firing gate、イベント別 builder、perinatal baseline dedup tracker
├── enricher.py            # enrich_newborn (POST_ENCOUNTER) + _set_giving_nurse
├── fhir_emit.py           # output/fhir_r4/builder.py が import する _bb_newborn_* bundle-builder
├── reference_data/
│   └── newborn_screening.yaml   # locale 別プロトコルパラメータ
├── README.md
└── README.ja.md
```

## 決定論

ビタミン K と眼軟膏予防投与は、出生 encounter の入院日時と yaml
schedule の決定論的関数である。サンプルする値 (勤務帯バイタル、Apgar
スコア、聴覚 / 代謝スクリーニングの結果、代謝の結果時刻、ビリルビン値、
CCHD の SpO2 値) は、出生記録ごとの 1 本の生成器から引く。生成器は
`enrich_newborn` が `derive_sub_seed(master_seed,
ENRICHER_SEED_OFFSETS["newborn"], <出生 encounter id>)` で作り、各 builder に
`rng` として渡す。同じオプションなら同じ新生児になり、ラベルをキーにした
ハッシュ seed は残っていない。代謝スクリーニングは 1 回だけ
(`sample_metabolic_screen`: 判定・結果日・報告時刻) 引き、同じ
`MetabolicScreenDraw` を heel-stick の Procedure とワークフロー payload の
両方に渡す (どちらも結果時刻を読む)。投与看護師は order id の
安定関数 (`stable_nurse`) なので、これも RNG を引かない。ビタミン K の
coverage-miss / 拒否の経路は無い。

## テスト

`tests/unit/modules/newborn/` — `test_vitamin_k.py`、
`test_shift_vitals.py`、`test_apgar.py`、`test_hearing_screen.py`、
`test_metabolic_screen.py`、`test_bilirubin_cchd_ophthalmic.py`、
`test_perinatal_baseline_dedup.py`、`test_newborn_giving_nurse_2824.py`
(出生入院中の投与の投与看護師、Issue #2824)。FHIR の shape は
`tests/unit/output/test_newborn_metabolic_screen_fhir_shape.py`。

## 参考文献

- JP MHLW 新生児 ビタミン K 欠乏性出血症予防 (2011 改訂、3 回経口
  投与 schedule)。
- AAP Guidelines for Perinatal Care 8th ed. (US のビタミン K 1 mg IM、
  出生後 6 時間以内)。
- FHIR R4 `MedicationAdministration` — MAR エントリ用に既存の
  `medications/` builder が使う emit shape。

英語版: [`README.md`](README.md)。
