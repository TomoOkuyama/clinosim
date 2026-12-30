# narrative・simulator・population のレイアウト

テンプレート narrative 生成器、simulator engine、population engine の 3 つの大きなモジュールは、役割ごとのファイルに分割されている。それぞれ薄い façade ファイル (`template_generator.py`、`engine.py`) を残し、他のコードはそこから import する。本ページは、コントリビュータが「特定の挙動が今どこにあるか」を見つけるための地図である。

英語版: [`post-c-refactor-split.md`](post-c-refactor-split.md)。

## 1. 全体の配置

| 領域 | Façade | コードの置き場所 |
|---|---|---|
| テンプレート narrative | `clinosim/modules/document/narrative/template_generator.py` | `renderers/section_builders/` の section ごとの関数 (§2) |
| Simulator | `clinosim/simulator/engine.py` | `_setup.py`、`_dispatch.py`、`phases/` (§3) |
| Population | `clinosim/modules/population/engine.py` | `_chronic.py`、`_demographics.py`、`person_identity.py`、`_pregnancy.py`、`_chemo.py` (§4) |

## 2. narrative テンプレート生成器 (12 section builder + 4 共有 helper)

**Façade**: `clinosim/modules/document/narrative/template_generator.py`。section builder は section registry に自己登録する (下の「パターン」参照)。façade は一部の共有 helper について `_` 付きの薄い delegator メソッド (`TemplateNarrativeGenerator()._compose_<name>()`、`_resolve_*`、`_ed_*`) を残している。

### Section builders — `renderers/section_builders/`

12 ファイル。各ファイルは free function `(generator, ctx) -> (text, facts)`
を定義し、`section_builders/_registry.py` の `@section("<name>")`
デコレータで登録する。

| ファイル | 内容 |
|---|---|
| `assessment_and_plan.py` | ドキュメント種別横断の A&P セクション |
| `care_plans.py` | ACP + NCP + RP (31 メソッド) |
| `chief_complaint.py` | CC resolver + emit |
| `discharge_summary.py` | DS セクションクラスタ |
| `ed_note.py` | ED note セクションクラスタ |
| `hpi.py` | HPI 構成 + `_build_hpi_core` |
| `jp_clins.py` | JP-CLINS 3 Composition profiles |
| `mortality.py` | DC + DDS 死亡 narrative |
| `nursing.py` | 看護師 shift / assessment / discharge |
| `op_pn_notes.py` | Operative + Procedure note クラスタ (17 メソッド) |
| `outpatient_soap.py` | 外来 SOAP (4 builder + 10 composer; 1116 LOC で最大) |
| `patient_history.py` | PMH / medications / allergies / FH / SH |

### 共有 helper — `renderers/`

section builder を支える 4 本の共有モジュール。
モジュールレベルの関数名は公開名 (先頭 `_` なし) で、
`template_generator.py` は大半について `_` 付きの delegator メソッドを持つ。

| ファイル | 内容 |
|---|---|
| `_resolvers.py` | `resolve_physical_exam`、`resolve_daily_trajectory`、`resolve_daily_trajectory_with_source`、`generic_trajectory`、`resolve_discharge_instructions` |
| `_composers.py` | `compose_progress_subjective_from_state`、`compose_progress_assessment_from_state`、`compose_progress_plan_from_state`、`select_stable_progress_phrase`、`compose_today_vitals_line`、`compose_pe_vitals_line`、`apply_cc_pe_consistency`、`compose_vital_signs_line` |
| `_ed_helpers.py` | `get_ed_note_template`、`ed_disposition_reason`、`ed_triage_level` |
| `_shared_helpers.py` | `pydantic_day_findings_to_dict`、`format_physical_exam`、`primary_surgical_procedure`、`resolve_procedure_display` |

section ではない renderer も `renderers/` 配下にある: `ed_triage_note.py`、`nursing_shift_note.py`、`progress_note.py`、`composition_sections.py`。

### パターン

```python
# renderers/section_builders/hpi.py
from clinosim.modules.document.narrative.renderers.section_builders._registry import section


@section("hpi")
def build_hpi(generator, ctx):
    ...
    return text, facts
```

`renderers/composition_sections.py` は文書 spec の各 section 名を registry
で引き (まず `@section(name, document_type=...)` で登録された
`document_section_builders()`、次に `section_builders()`)、generator と
context を渡して builder を呼ぶ。未登録の section には汎用 fallback 文言が
入る。section の追加はデコレータ付き関数 1 つで済み、`template_generator.py`
には何も足さない。

直接 free-function import も動作:

```python
from clinosim.modules.document.narrative.renderers.section_builders.hpi import (
    build_hpi,
)
```

**narrative バグ修正時**: 該当 section の `@section("<name>")` 関数を `renderers/section_builders/<file>.py` で探す — それが本体。

## 3. Simulator engine (setup + dispatch + phase)

**Façade**: `clinosim/simulator/engine.py`。`run_beta` と `run_forced` が top-level entry。

### 抽出モジュール

| ファイル | 内容 |
|---|---|
| `clinosim/simulator/_setup.py` | 11 シンボル — `_load_health_screening_visit_reason`、`_HEALTH_SCREENING_VISIT_REASON`、`_HEALTH_SCREENING_VISIT_REASON_FALLBACK`、`_pediatric_visit_reason`、`_parse_time_range_bound`、`_TimeRangeBounds`、`_activate_cached_person`、`_derive_time_range_bounds`、`_load_hospital_ops`、`_resolve_pop_size`、`_load_prev_admission_cache` |
| `clinosim/simulator/_dispatch.py` | 病院イベント dispatcher + overlap 処理 — `_find_active_inpatient_record`、`_find_overlapping_inpatient_record`、`_verify_no_actual_overlap`、`_handle_overlap_via_merge`、`_merge_disease_into_active_encounter`、`_replay_cached_admission_queue`、`_DispatchState`、`_dispatch_hospital_events` |
| `clinosim/simulator/phases/_healthcare_calendar.py` | `calendar_events_for_year`、`newborn_calendar_events`、`dispatch_calendar_event` |
| `clinosim/simulator/phases/_post_discharge.py` | `schedule_post_discharge`、`dispatch_post_discharge` |
| `clinosim/simulator/phases/_readmission.py` | `schedule_readmission`、`dispatch_readmission` |
| `clinosim/simulator/phases/_ed_slot.py` | `EDSlotSampler`、`dispatch_ed_slot` |
| `clinosim/simulator/phases/_forward_loop.py` | `ForwardContext`、`EventQueue`、`run_forward_loop` |
| `clinosim/simulator/phases/_preoperative.py` | `preoperative_visit_day`、`booked_visit_day`、`hold_preoperative_visit`、`resulted_before_admission` |
| `clinosim/simulator/phases/_wound_followup.py` | `WoundFollowup`、`schedule_wound_followup`、`dispatch_wound_followup` |

phase はメインループの後に走るものではない。各 phase は
*schedule* と *dispatch* の 2 段を公開し、`run_forward_loop` が日付順の
イベントキュー 1 本で全 phase を月単位に進める (年境界 → 月次ライフ
イベント → ED 枠 → dispatch)。そのため出産で登録された新生児は、自身の
受診予定とライフイベントが作られる前に集団へ加わり、どの phase で記録
された死亡もその人の以後のイベントをすべて止める。

## 4. Population engine (5 クラスタ)

**Façade**: `clinosim/modules/population/engine.py`。

### 抽出モジュール

| ファイル | 内容 |
|---|---|
| `clinosim/modules/population/_chronic.py` | `ChronicConditionSpec`、`_bmi_category_probabilities`、`_smoking_status_probabilities`、`_expected_lifestyle_multiplier`、`_expected_comorbidity_multiplier`、`_target_prev_at_age_legacy`、`_parse_chronic_prevalence` |
| `clinosim/modules/population/_demographics.py` | `_load_demographics`、`_parse_age_distribution`、`_disease_monthly_rate_from_locale`、`_sample_age_band`、`_sex_ratio_male_probability`、`_care_seeking_threshold_mean`、`_derive_race`、`_derive_ethnicity`、`_derive_rh_factor`、`_sample_blood_type` |
| `clinosim/modules/population/person_identity.py` | `load_name_data`、`_sample_surname`、`sample_given_name`、`_sample_occupation`、`_generate_household_address`、`generate_phone` |
| `clinosim/modules/population/_pregnancy.py` | `_PREGNANCY_ELIGIBLE_MIN_AGE`、`_PREGNANCY_ELIGIBLE_MAX_AGE`、`_PERINATAL_STAGE_COUNTERS`、`_annual_conception_rate`、`_perinatal_stage_incr`、`_pregnancy_lifecycle_events` |
| `clinosim/modules/population/_chemo.py` | `sample_active_chemo_regimen` (public helper)、`_chemo_cycle_events` |

### Lazy local import

`_chemo.py` と `_pregnancy.py` は `clinosim.locale.loader`、`clinosim.seeding`、`clinosim.simulator.perinatal` を関数の内側で import する。これにより `python -c "import clinosim.modules.population"` が軽く保たれ、façade 経由の import サイクルを避けられる。

## 5. Re-export パターン

façade は抽出モジュールのシンボルを次の形で re-export する:

```python
# engine.py (façade)
from clinosim.modules.population._chemo import (
    sample_active_chemo_regimen as sample_active_chemo_regimen,
    _chemo_cycle_events as _chemo_cycle_events,
)
```

`as <name>` 形式は **必須** — そうでないと
`ruff --select F401` が unused import として検出する。`as` export は
re-export を type-checker に可視化し、F401 gate をクリーンに保つ。

外部 caller:

```python
# 動作する (façade 経由の import)
from clinosim.modules.population.engine import sample_active_chemo_regimen

# 権威的 source を直接 import することもできる
from clinosim.modules.population._chemo import sample_active_chemo_regimen
```

## 6. 次に見る場所

- [`module-architecture.md`](module-architecture.md) — top-level パッケージツリー。
- 各抽出モジュールのファイル先頭 docstring — 不変条件 (例: 年をまたぐ状態) などクラスタごとの設計ノートが書かれている。
