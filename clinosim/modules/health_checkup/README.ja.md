# `clinosim.modules.health_checkup` — JP 事業者健診 opt-in モジュール

## 概要

日本の労働安全衛生法に基づく **事業者健診** (annual employer-provided
health checkup) を JP コホートに追加する opt-in POST_RECORDS enricher。
健診日に 40 歳以上の患者が年度ごとに 30 % の確率で受診し、
受診した年度ごとに 1 件の `CHECKUP` encounter、法定健診項目 5 種 (BMI、収縮期 BP、拡張期 BP、
HbA1c、LDL コレステロール)、および `HEALTH_CHECKUP_REPORT` の
`ClinicalDocument` stub (narrative は
[`document.narrative`](../document/narrative/README.ja.md) が Stage 2
で populate) を emit する。健診日に生存・在籍していなければ
健診は生成しない (Issue #2940)。健診の BMI は健診 encounter で計測した
身長・体重 (`encounter_anthropometrics`) から算出する (Issue #3167)。

**default OFF** — `SimulatorConfig.modules["health_checkup"] == True`
かつ国別プロファイルの `health_checkup` feature が on (JP のみ; `clinosim/locale/<country>/country.yaml` の `features:`) のときのみ発火。OFF 時は simulator default の
急性期病院前提が保たれる。

## Scope

- **In scope**: 受診判定 ((患者, 年度) ごとの生成器 + 健診日の年齢 gate
  と生存 gate)、人と年度で決まる健診日 (下の「健診日」)、年齢層別 checkup type dispatch (40-64 → 事業者健診、
  65-74 → 特定健診、75+ → 広域連合健診 — 年齢による単一 tier dispatch で、
  保険種別は使わない)、CHECKUP encounter 構築
  (`CHK-{patient_id}-{年度}`、同日 09:00-11:00、department
  `health_checkup`)、`panel_key="Checkup"` を共有する LAB `Order` 5 件
  (→ ServiceRequest 1 + DiagnosticReport 1 + Observation 5)、これらを
  患者ごとに新規の独立 `CIFPatientRecord` として追加 (narrative pass が
  CHECKUP encounter を `encounters[0]` として認識するため)、per-analyte 測定ノイズ付きの
  法定 5 項目、per-analyte 解釈 (normal / high) + reference-range
  文字列、`HEALTH_CHECKUP_REPORT` の `ClinicalDocument` stub
  (narrative=None、Stage 2 fill 用)。
- **Out of scope**: narrative content —
  [`clinosim.modules.document.narrative`](../document/narrative/README.ja.md)
  が post-simulation で populate (AD-65 Stage 2)、FHIR Composition +
  section text の emit
  ([`clinosim.modules.output.fhir_r4.documents`](../output/fhir_r4/documents/README.ja.md))、
  保険種別ベースの精緻化、非 JP コホート。

## 健診日 (Issue #5171)

健診日は人と年度 (4 月始まり) で決まり、実行の終了日には依存しない。終了日を延ばしても、それ以前の健診は変わらない。

- (患者, 年度) の生成器が、`reference_data/checkup_schedule.yaml` の実施期間 (5 月 1 日〜12 月 31 日。本シミュレータの規約) の診療日 (`locale.clinic_calendar`) を 1 日選ぶ。
- 期間の開始日より前の日は健診なし。終了日より後の日は出力しない。
- 健診は病院の患者の受診なので、引いた日が初回受診より後でなければ、同じ乱数で初回受診より後の実施期間の診療日から選び直す。
- その日に入院中なら、退院後の最初の診療日 (実施期間内) にする。
- 年齢 (40 歳の受診資格と健診種別)、服薬、生存・在籍、HbA1c と LDL の年次値は、すべて健診日のものを読む。健診 record の患者プロファイルは、健診日までの最新の受診のもの。

## Public API

```python
from clinosim.modules.health_checkup import (
    enrich_health_checkup,          # POST_RECORDS enricher entry
    HEALTH_CHECKUP_SUBSET_RATE,     # 0.30 (調整可能なサブセット率)
)
```

内部 helper (`engine.py`) — public surface ではないが test 参照に有用:
`_sample_checkup_attendance(rng)`, `_select_checkup_type(age)`,
`_checkup_date(draw, fiscal_year, country, *, window_start, first_visit, stays)`,
`_derive_checkup_values(patient, rng, *, charted_bmi, when)`, `_interp_for(lab_name, value)`, `checkup_lab_names()`,
`_build_checkup_encounter`, `_build_checkup_lab_results`,
`_build_checkup_document_stub`, `_is_alive_on_checkup_date` (健診日より
前に死亡した患者をスキップ — population registry があれば
`PersonRecord.is_in_population_at`、無ければ profile の `date_of_death`
で判定)。最低年齢は `reference_data/checkup_schedule.yaml` の `min_age_years`、年齢
tier 閾値 (`CHECKUP_TYPE_SPECIFIC_AGE_MIN = 65`,
`CHECKUP_TYPE_REGIONAL_UNION_AGE_MIN = 75`) は
[`_checkup_thresholds.py`](_checkup_thresholds.py) に定義。

## 決定論

- **(患者, 年度) ごとに 1 本の生成器**、`derive_sub_seed(master_seed,
  ENRICHER_SEED_OFFSETS["health_checkup"], f"{patient_id}|{年度}")`。
  順に、受診判定 (`HEALTH_CHECKUP_SUBSET_RATE` 未満)、健診日、測定値、
  担当医 (`checkup_attending`) を引く。同じオプションなら同じ結果になる。
  患者を確実に採用したいテストは rate を 1.0 にする。
- サブ seed オフセット `0x4843` (`"HC"`) は
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["health_checkup"]` に登録済み。5 項目の
  per-patient 測定ノイズに使い、population 主 RNG 列は消費しない
  (AD-16)。
- 健診日は (患者, 年度) の生成器の一様乱数 1 つで決まる。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`。
- `clinosim.modules.immunization.visits` — `VAX_ENCOUNTER_PREFIX` (合成した予防接種受診の
  レコードを見分ける)。
- `clinosim.modules.health_checkup._checkup_thresholds` — value 導出
  pipeline が使う全 physiologic bound / 測定ノイズ SD / 解釈 cutoff
  / reference range / 年齢 tier (Issue #637 sweep、`engine.py` の
  scalar を全 lift)。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.types.clinical` — `ClinicalDocument`。
- `clinosim.types.encounter` — `Encounter`, `EncounterStatus`,
  `EncounterType`, `Order`, `OrderResult`, `OrderStatus`, `OrderType`。
- `clinosim.types.output` — `CIFPatientRecord` (新規健診 record)。
- `clinosim.modules.document.narrative.registry` — `document_loinc`
  (健診結果文書 stub の LOINC)。
- `clinosim.modules.observation.engine` — `get_lab_unit`。
- `clinosim.modules.order.panel_grouping` — `load_panel_definitions`
  (lazy import。健診検査 panel)。
- `clinosim.modules.physiology.engine` — `HBA1C_NONDM_BASE`,
  `hba1c_from_glycemic_control`, `hba1c_latent_at` (lazy import。
  HbA1c 導出)。
- `clinosim.determinism` — 測定ノイズ用 sub-RNG の生成。
- `clinosim.modules.physiology.engine` — `patient_lipid_panel` (患者の
  脂質状態 — 性別・糖尿病・脂質異常症・スタチンの低下率 — から得る LDL
  真値。入院・外来の検査値導出と共通、Issue #2928, #2941)。服薬は健診日に
  服用中のもの (`modules.patient.medication_timeline.medications_on`、
  Issue #3199) で、健診後に始めた薬はまだ服用していない。健診 record の
  患者はその服薬リストを持つので、報告書の問診もそれに答える。
  `clinosim.codes.valuesets` — `concept_group`。
- `clinosim.locale` — `i18n.t`, `loader.load_reference_ranges`。
- `numpy` — 測定ノイズ用 `np.random.Generator`。
- `clinosim.modules.patient` — `medications_on`（関数内の遅延 import）。
- `clinosim.modules.population` — `encounter_anthropometrics`（関数内の遅延 import）。

## 定数と設定

- [`reference_data/checkup_schedule.yaml`](reference_data/checkup_schedule.yaml) (年度、実施期間、
  受診の時刻もここ。Issue #5194):
  - `participation_rate` (0.30、`HEALTH_CHECKUP_SUBSET_RATE`) — 決定論サブセット率。
    校正定数であり、`employment_status = employed` の患者には
    絞っていない。
  - `min_age_years` (40、`HEALTH_CHECKUP_MIN_AGE`) — 受診資格の最低年齢。
- 年齢 tier dispatch (`_select_checkup_type`):
  - 40-64 歳 → `"occupational"` (事業者健診、労安衛法定)。
  - 65-74 歳 → `"specific"` (特定健診、40-74 保険 base)。
  - 75 歳以上 → `"regional_union"` (広域連合健診、後期高齢者医療)。
- Threshold 表: [`_checkup_thresholds.py`](_checkup_thresholds.py)
  — analyte 別の physiologic min / max、測定ノイズ SD、reference-range
  文字列、high cutoff、DM / non-DM の HbA1c 分岐 (LDL の真値は
  入院・外来の検査値と同じ `physiology/engine.py::patient_lipid_panel`)、および
  上記 2 つの年齢 tier 閾値を保持。
- checkup type 別 chief-complaint テキスト
  (`health_checkup.<type>` in `locale/shared/narrative_phrases.yaml`): `occupational → "事業者健診"`,
  `specific → "特定健診"`, `regional_union → "広域連合健診"`。
- 担当医 (Issue #3153): 健診 encounter の `attending_physician_id` と報告書の
  author は、`reference_data/checkup_staffing.yaml` の `attending_departments`
  (内科、次に総合診療科) のうち医師がいる最初の科の医師を encounter id で
  患者の生成器から引く (`checkup_attending`)。`health_checkup` 科そのものは
  病院 config にあり、自前の医師は持たない (`departments_without_physicians`)。

## ディレクトリ構造

```
clinosim/modules/health_checkup/
  __init__.py                     enrich_health_checkup + HEALTH_CHECKUP_SUBSET_RATE を再 export
  engine.py                       enricher + 患者選定 + 値導出 + record builder
  _checkup_thresholds.py          named threshold 定数 (Issue #637)
  reference_data/
    checkup_schedule.yaml         受診率・最低年齢・年度の開始日・実施期間・受診の時刻
    checkup_staffing.yaml         健診を担当する医師の科 (Issue #3153)
```

**`audit.py` / `enricher.py` は存在しない** — enricher entry は
`engine.py` の `enrich_health_checkup`。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
の `register_builtin_enrichers` で登録:

- `name="health_checkup"`, `stage=POST_RECORDS`, `order=70`。
- `enabled=_health_checkup_enabled` —
  国別プロファイルの `health_checkup` feature
  (`country_profile(config.country).has_feature("health_checkup")`) AND
  `config.is_module_enabled("health_checkup")` を要求。
  `None`-safe (care_level pattern) により registry-helper
  test の `ctx.config=None` にも耐える。
- 内容を追加するほかの POST_RECORDS enricher (nursing 20 / immunization 30 /
  family_history 40 / code_status 50 / care_level 60 /
  medication_monitoring 65) の後に実行し、
  CHECKUP encounter が先行 enricher の RNG stream を乱さないようにする。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_RECORDS order=70 登録。 |
| FHIR Composition builder | [`clinosim/modules/output/fhir_r4/documents/jp_clins/echeckup_general.py`](../output/fhir_r4/documents/jp_clins/echeckup_general.py) (`documents/composition.py` 経由) | populate 済み `HEALTH_CHECKUP_REPORT` を JP-eCheckup General `Composition` として emit。 |
| FHIR DocumentReference builder | [`clinosim/modules/output/fhir_r4/documents/document_reference_checkup.py`](../output/fhir_r4/documents/document_reference_checkup.py) | Composition を参照する付随 `DocumentReference` (`drf-<document_id>`) を emit。`narrative` が `None` の間は skip。 |
| Narrative Stage 2 | [`clinosim/modules/document/narrative/`](../document/narrative/README.ja.md) (`registry.py`、`template_generator.py`) | stub の `narrative.sections` を per-value 解釈 + Q4 summary で埋める。 |

## テスト

```bash
pytest tests/unit -k "health_checkup or checkup" -q
```

個別ファイル:

- [`tests/unit/modules/health_checkup/test_health_checkup_enricher.py`](../../../tests/unit/modules/health_checkup/test_health_checkup_enricher.py)
  — enricher gating (opt-in、JP-only、age ≥ 40)、サブセット選定
  決定論、5 measurement emit。
- [`tests/unit/modules/health_checkup/test_checkup_dates_5171.py`](../../../tests/unit/modules/health_checkup/test_checkup_dates_5171.py)
  — 健診日: 終了日に依存しないこと、年度ごとに 1 回、診療日への分散、初回受診・入院・年齢・死亡。
- [`tests/unit/modules/health_checkup/test_health_checkup_personalization.py`](../../../tests/unit/modules/health_checkup/test_health_checkup_personalization.py)
  — per-patient value 導出 (DM / non-DM 分岐、dyslipidemia lift、
  statin reduction)。
- [`tests/unit/modules/health_checkup/test_checkup_ldl_lipid_state_2941.py`](../../../tests/unit/modules/health_checkup/test_checkup_ldl_lipid_state_2941.py)
  — 健診 LDL が同じ脂質状態の外来 LDL と一致。
- [`tests/unit/modules/document/test_checkup_renderer_personalization.py`](../../../tests/unit/modules/document/test_checkup_renderer_personalization.py)
  — narrative 側 rendering 統合点。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
