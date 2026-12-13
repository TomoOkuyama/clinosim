# `clinosim.modules.document.narrative` — Stage 2 narrative 生成 pipeline

## 概要

AD-65 Stage 2 narrative pass の実装。`NarrativePass` が
([`clinosim.modules.document`](../README.ja.md) が stub として
`narrative=None` で emit した) 構造化 CIF を (doc_type, language) group
順に walk し、各 document を `NarrativeGenerator` に渡す。generator は 2 種:

- **`TemplateNarrativeGenerator`** — Stage 1 決定論的 renderer。
  default の `TemplateNarrativePass` が使い、LLM path でも base
  layer として動作する。
- **`LLMNarrativeGenerator`** — template generator を wrap し、
  `DocumentTypeSpec.llm_enabled_sections` を `LLMService.complete_prompt`
  経由で LLM 出力に置換する (AD-11 — 全 LLM 呼び出しは
  [`clinosim.modules.llm_service`](../../llm_service/README.ja.md) 経由)。
  provider 失敗時は per-document で template 出力に fallback。opt-in は
  明示的 CLI `clinosim narrate --provider
  bedrock|ollama|vllm|openai_compatible|mock` — env gate は無し。

`NarrativeCache` は layer-1 in-memory cache (clinical-context +
template-seed-hash key、患者跨ぎ section 再利用用)。layer-2 disk
`PromptCache` は `llm_service` 内。

## Scope

- **In scope**: 2-pass アーキテクチャ (`NarrativePass` 抽象 +
  `TemplateNarrativePass` + `LLMNarrativePass`)、2 generator、
  `apply_replacement_strategy` per-section dispatch (`template_only`
  / LLM driven)、prompt 構築 pipeline (`context.py` CIF→ctx
  factory + helper、`scenario_spine.py` disease / encounter protocol →
  NarrativeSpine、`fact_extractor.py` FactTag materialisation (AD-65
  E2)、`section_extractor.py` per-COMPOSITION section slicing (AD-65
  E3))、`template_generator.py` + `renderers/` の placeholder engine と
  文書別 / section 別 renderer (vitals / discharge / home-med /
  hedging placeholder 解決)、慢性疾患 SOAP resolver (`_chronic_soap.py`
  — disease YAML は急性入院のみカバーするため慢性疾患は ICD-10 のみで
  現れ、独立 SOAP template library を必要とする。計画が薬剤クラスを
  「継続」と書くのは、エントリの `plan_medications` を通して、患者が
  そのクラスの有効な処方を持つときだけ。Issue #4875)、hedging phrase
  pool (`_hedging.py` — 「Template = 単体で adequate density」原則を
  強制)、narrative-interpretation threshold
  (`_narrative_interpretation_thresholds.py`)、narrative cache
  (`cache.py`)、semantic-check gate (`semantic_check.py` — byte-diff
  が効かない非決定論的 LLM 出力に対する検証 gate)、`DocumentTypeSpec`
  registry ([`registry.py`](registry.py) — 6-layer validated
  document-type spec loader + `specs_for_country` +
  `specs_for_encounter_type` filter + `AD-64` の
  `encounter_types_supported` 空 tuple gotcha)。
- **Out of scope**: LLM provider I/O
  ([`llm_service`](../../llm_service/README.ja.md))、stub emission
  ([`document`](../README.ja.md))、FHIR
  `Composition` / `DocumentReference` serialization
  ([`output/fhir_r4/documents/`](../../output/fhir_r4/documents/README.ja.md))。

## Public API

Package `__init__.py` が 4 symbol を再 export、それ以外は必要な
caller が submodule から直接 import:

```python
from clinosim.modules.document.narrative import (
    TemplateNarrativeGenerator,   # Stage 1 決定論的
    LLMNarrativeGenerator,        # template base + per-section LLM 置換
    NarrativeCache,               # layer-1 in-memory cache
    apply_replacement_strategy,   # section 単位 replacement dispatch
)
from clinosim.modules.document.narrative.passes import (
    NarrativePass,                # 抽象
    TemplateNarrativePass,        # default (Stage 1)
    LLMNarrativePass,             # narrate --provider {bedrock |ollama |mock}
)
from clinosim.modules.document.narrative.registry import (
    DocumentTypeSpec,
    load_document_type_specs,     # () -> {DocumentType: DocumentTypeSpec}
    specs_for_country,            # (country) -> list[DocumentTypeSpec]
    specs_for_encounter_type,     # (encounter_type) -> list[DocumentTypeSpec]
)
from clinosim.modules.document.narrative.context import build_narrative_context
    # (record, encounter, document_type, day_index, country, ...) -> NarrativeContext
    # (unit test 用 factory。NarrativePass は ctx を inline で組み、
    #  _build_safety_skips / _build_newborn_workup を共有する)
from clinosim.modules.document.narrative.scenario_spine import build_narrative_spine
    # (disease_protocol, encounter_protocol, archetype) -> NarrativeSpine | None
from clinosim.modules.document.narrative.fact_extractor import extract_all_facts
    # (patient_dict, encounter_dict, ctx) -> list[FactTag]
from clinosim.modules.document.narrative.section_extractor import extract_for_composition
    # (ctx, spec) -> {section_key: SectionFacts}
from clinosim.modules.document.narrative.semantic_check import check_narratives, load_expectations
```

## 決定論

- **`TemplateNarrativeGenerator` は byte-deterministic** — Stage 1
  全出力は構造化 CIF + template seed の純粋関数。default の
  `TemplateNarrativePass` が run 跨ぎ byte-diff を保つ。
- **`LLMNarrativeGenerator` は実 backend で非決定論的**。
  `semantic_check.check_narratives(cif_dir, version_id, …)` が
  LLM path で byte-diff を代替する β-JP-1 検証 gate。
- **NarrativeCache seed_hash** (N-chain adv-1 C-1) — cache key に
  template seed text の `sha256` を含めるため、患者跨ぎ再利用が
  構造的に健全 (誤患者 hit は seed hash が変わり cache miss になる)。
- **Group walk 順** (AD-65) — `NarrativePass` は文書を
  (doc_type, language) 単位で group し、同 prompt prefix を batch 内で
  再利用 → Bedrock の prompt-cache 5 分 TTL hit 最大化。
  `LLMNarrativePass` は drop-in の cache-friendliness のため同 walk 順を
  継承する。
- **fact-first data** (AD-65 E2) — `NarrativePass` は全 context に
  `ctx.materialized_facts` (Composition spec では `ctx.section_facts`
  も) を populate する。ただし現状これらを読んで LLM 出力中の未収載
  数値を拒否する code は無く、LLM path の guard は `check_narratives`。

## 依存

- `clinosim.modules.llm_service` — `LLMService.complete_prompt` +
  `LLMTaskType` / `LLMResponse` (LLM path のみ)。
- `clinosim.modules.document` — `specs_for_country`、`DocumentType`
  再 export、`reference_data_loaders`、`engine` の一部 helper
  (`SHIFT_HOURS` / `SHIFT_SCHEDULE`、`_compute_los_days`。
  `document_enricher` 本体は import しない)、`audit` の JA 文字定数
  (`semantic_check.py`)。
- `clinosim.modules._shared` — `get_attr_or_key`, `is_jp`,
  `practitioner_name`。
- `clinosim.modules.observation.pediatric_ranges` —
  `age_in_completed_months`, `pediatric_vital_range` (外来 SOAP の
  Assessment で小児の心拍数上限を年齢別に判定、Issue #2986)。
- `clinosim.modules.health_checkup.engine` — `checkup_lab_names`
  (`renderers/section_builders/jp_clins.py` で lazy import)。
- `clinosim.log` — シミュレーションログ (`passes.py`)。
- `clinosim.modules.renal.aki_response` — `aki_active_from_records`、
  `fever_persists_from_records`、`metabolic_findings_unresolved_from_records`
  (退院指導のゲート。`renderers/_resolvers.py`)、
  `discharge_findings_unresolved_from_records` (看護の退院行。
  `renderers/section_builders/nursing.py`)。
- `clinosim.modules.clinical_course.complications` —
  `complication_names`, `normalized_complications` (`passes.py`,
  `context.py`)。`clinosim.modules.clinical_course.complication_dx` —
  `complication_diagnosis_code`, `diagnosis_category`
  (`renderers/section_builders/discharge_summary.py`)。
  `clinosim.modules.clinical_course.complication_labels` —
  `complication_label` (合併症トークンの表示ラベル。入院経過・ICU 滞在・経過記録・
  退院時サマリ・外来の各ビルダーが使う。narrative パッケージはもう定義しない)。
- `clinosim.locale` (`i18n.t`, `loader`, `localized`, `free_text`)、
  `clinosim.countries`、`clinosim.codes` — 多言語化と code 表示名 lookup。
- `clinosim.datafiles` — `load_data_yaml`、
  `clinosim.reference_data` — `load_reference_yaml`。
- `clinosim.modules.disease.protocol` — scenario spine 抽出用の
  `load_disease_protocol`。
- `clinosim.modules.encounter.protocol` — 外来 / ED template 用の
  `load_encounter_condition`。
- `clinosim.types.document` — `NarrativeContext`, `NarrativeOutput`,
  `DocumentType`, `FormatType`、`NarrativeGenerator` Protocol。
- `clinosim.types.clinical` — `ClinicalDocumentNarrative`,
  `NarrativeVersionManifest`。
- `hashlib.sha256` — cache key 導出。
- `yaml`。

## 定数と設定

- **`_narrative_interpretation_thresholds.py`** — template generator
  が lab / vital 値を narrativise する際に使う全 scalar
  (`"BP is slightly elevated"` vs `"markedly elevated"`) を臨床引用
  付きで lift 済み (Issue #637 sweep)。
- **`_hedging.py`** — 「SCENARIO 由来 (未確定) 情報」契約の hedging
  phrase pool: 直接観測していない値は必ず hedge する。
- **Document-type spec YAML** —
  [`../reference_data/document_type_specs.yaml`](../reference_data/document_type_specs.yaml)
  (親 `document` package が所有、本 subpackage から load)。registry
  loader `_validate_document_type_specs` が標準 6-layer 防御を実行。
- **`DocumentTypeSpec.stage2_strategy`** — `"template_only"` は LLM
  を完全に skip。それ以外は section ごとに
  `apply_replacement_strategy` に dispatch。
- **`DocumentTypeSpec.llm_enabled_sections`** — LLM path が置換許可
  される section key の allowlist。list 外の section は template
  出力のまま。
- **`DocumentTypeSpec.encounter_types_supported`** — AD-64 α-min-2
  の空 tuple gotcha: 空 tuple は「全 encounter type と一致」を意味
  するため、inpatient 限定 spec は必ず
  `[inpatient, icu, rehab_inpatient]` を明示して outpatient / ED
  leak を防ぐ。

## テンプレート時の値解決 (Issue #819 chain, PR #828/#831/#832/#833)

Template 層が LLM に入力を渡す。生の enum・staff-id・未翻訳
token が template 出力に混入すると LLM は verbatim rule に従って
そのまま保存 → deploy FHIR 内 narrative に残留。以下 2 層で対応:

- **源泉修正 (推奨、template 層)** — LLM が見る前に template 側で
  値を書き換える。
  - `NarrativeContext.roster_map` (PR #831 追加) は `hospital.json`
    から `NarrativePass._load_roster()` が読み込んだ
    `{staff_id: staff_dict}` を各 ctx に伝播。
    `template_generator._resolve_staff_name(staff_id, roster_map)`
    が `DR-CA-002` → `加瀬 幸男` に解決。unknown id は生 id fallback、
    決して fabricate しない。役職 suffix は付けない — 外側 template が
    既に「担当看護師: {name}」「執刀医：{surgeon}」等の役職ラベルを
    持っているため、suffix を足すと役職が二重になる (Phase 1d-71 以前
    は「担当看護師: 田川 智美 看護師」等が発生していた)。
  - Lang-aware localizer wrapper (Phase 1d-61/62 の統一 i18n API)
    により、per-locale data-pipeline lookup (drug names / lab
    names / oxygen device) の外側 `if lang == "ja":` gate を落と
    せる。lookup table を持たない locale では no-op (今日は
    `lang != "ja"` すべて):
    - `clinosim.locale.free_text.localize_free_text(name, lang)` —
      自由文の名称翻訳 (locale 層、Issue #2367)。
    - `_replacement_localization.localize_oxygen_device(device,
      lang)` (`replacement_strategy` から再 export) —
      `locale.loader.oxygen_device_label` の臨床ラベル
      (`llm_prompt_labels.yaml` の `oxygen_device`、なければデバイスの
      SNOMED CT 表示)。FHIR のデバイス概念の `text` と同じ (Issue #3023)。
    - `_replacement_localization.localize_token(raw, section, lang)` —
      重症度・来院手段・リスク区分・Barthel 区分のトークン。
    - `_replacement_localization.localize_lab_names_in_sections(sections,
      lang)` — LLM 出力の英語の検査名 (一般名) を `lang` の名称に置き換える後処理。
    どの helper も文書の言語を受け取り、日本語に固定したものはない
    (Issue #3196)。新 locale 追加は基底 YAML
    (`clinosim/locale/shared/llm_prompt_labels.yaml`) の data 追加のみ、code 変更不要。
- **後段 backstop (post-hoc walker)** —
  `output/fhir_r4/documents/composition.py` の
  `_localize_practitioner_ids_in_text` (PR #828)。
  FHIR emit 時に `Composition.section[].text.div` 内の残 staff-id を
  regex 置換。template 層を bypass する経路 (LLM が verbatim
  preservation から drift 等) の defence-in-depth として維持。

deploy に新たな生 token class が現れたら、両層に resolver /
localizer を追加する — template 修正で source を塞ぎ、walker で
drift を検出する二重体制。

## ディレクトリ構造

```
clinosim/modules/document/narrative/
  __init__.py                              re-exports 4 symbols (2 generators + NarrativeCache + apply_replacement_strategy)
  passes.py                                NarrativePass ABC + TemplateNarrativePass + LLMNarrativePass
  registry.py                              DocumentTypeSpec + loader + filters (6-layer validated)
  context.py                               build_narrative_context (CIF → NarrativeContext) + _build_safety_skips / _build_newborn_workup
  scenario_spine.py                        build_narrative_spine (protocol → NarrativeSpine, AD-65 E1)
  fact_extractor.py                        extract_all_facts (FactTag list, AD-65 E2)
  section_extractor.py                     extract_for_composition (per-COMPOSITION section, AD-65 E3)
  template_generator.py                    TemplateNarrativeGenerator + placeholder engine (per-document rendering split into renderers/)
  renderers/                               per-document renderers (progress_note / nursing_shift_note / ed_triage_note / composition_sections + shared helpers) and section_builders/ (one module per Composition section family)
  renderers/_disease_exam.py               admission_exam / exam_findings — 入院の原因疾患の身体所見 (Issue #3245)
  renderers/_exam_agreement.py             agreeing_clauses / arrival_vital_states — 来院時の測定値と矛盾する身体所見の句を落とす (Issues #3243, #3245)
  lab_timeseries.py                        lab time-series helpers for narrative rendering; group_draws (rows of one analyte close in time are one draw, Issue #3457); select_notable_labs (the abnormal labs a note cites, Issue #3230)
  _notable_labs.py                         notable_lab_entries: wording of those labs for the template Assessment and the LLM context
  _hospital_course.py                      退院時サマリーの入院経過の各文 (治療・処置・合併症・主な異常検査値・薬剤変更・退院時の状態・再入院; Issue #3246)
                                           bleed_withheld_sentence — 入院中に出血で中止し退院時処方に含めなかった抗凝固薬・抗血小板薬 (Issue #4294)
  _drug_names.py                           administered_drug_key / administered_drug_label / administered_drug_name — 投薬行から薬を読む唯一の処理。MAR・退院時・外来の記録で共有 (Issue #3560)
  _icu_stay.py                             経過記録・看護シフト記録・退院時サマリー経過の ICU 滞在の記載 (Issue #3555)
  _localization.py                         JA/EN narrative-token localization helpers (META #1633 P6 slice 1)
  _template_helpers.py                     Template-rendering primitives (_label / _resolve_staff_name / _render_home_med_name / _pick_localized / _fill_template_placeholders / vital-placeholder resolution / fallback constants — META #1633 P6 slice 2)
  _narrative_utils.py                      Miscellaneous narrative helpers (nursing-content lookup / vitals-for-day / SHA-driven autopsy gate / age-at / ISO-datetime parse / chief-complaint keyword / encounter-salted pool pickers / PE clause rewrite — META #1633 P6 slice 3)
  llm_generator.py                         LLMNarrativeGenerator (template base + per-section LLM replacement)
  replacement_strategy.py                  apply_replacement_strategy dispatch (strategy applicators only; helpers extracted to the four files below)
  _replacement_localization.py             Severity / oxygen-device / arrival-mode / Barthel-band token lookups + LLM-output lab-name post-processor (English prose name → document language) (lab names from `lab_display.yaml`) (META #1633 P6 replacement slice 1)
  _replacement_renderers.py                Per-section rendering helpers (chronic list / newborn workup / vitals-for-day / supplemental-O2 / med lists / abnormal labs / lab trend / lab carry-forward / key procedures / stay-phase — META #1633 P6 replacement slice 2)
  _patient_info_renderers.py               Patient demographics / biometrics / health-literacy renderers + _localize_token enum lookup (META #1633 P6 replacement slice 3)
  _extra_context_builder.py                _build_extra_context + _writing_day_of — composes every renderer into the LLM-prompt context dict (META #1633 P6 replacement slice 4)
  _prescription_line.py                    prescription_bits — 処方行の用量・経路・頻度・日数を ED 持ち帰り処方・退院サマリ・外来 SOAP で共有 (Issue #3389)
  _safety_skips.py                         safety_skip_line — 薬剤安全 skip event の文言を template / LLM path で共通化 (Issue #2519)。progress_note_safety_skips — 日々の経過記録が書く入院中の事象 (保留は薬剤ごとに 1 回、回避は薬剤の同一性ごとに 1 回、禁忌未満の相互作用は「相互作用リスク」と表現、記録日より後に起きる薬剤切替は書かない (`known_by_hospital_day`。中止はその中止指示を期間に含む記録だけが `drug_stop_status` で書く (Issue #3963)。LLM プロンプトにも各文書の記載日で適用、全経過文書は全イベントを保持)、Issues #3411 / #3458 / #3914 / #3943)
  _vitals_line.py                          format_vitals_line — narrative 各 style のバイタル 1 行要約を 1 つの formatter に集約 (Issue #2523)
  _as_of.py                                in_force_at / recorded_by / results_known_at / results_after / procedures_started_by / procedures_after — 記録を文書作成時刻までに絞る (Issues #3236, #3241, #3396, #3468)
  cache.py                                 NarrativeCache (layer-1 in-memory, seed_hash keyed)
  semantic_check.py                        check_narratives (β-JP-1 verification gate)
  _hedging.py                              hedging phrase pool
  _chronic_soap.py                         chronic-disease SOAP resolver (v9 density fix)
  _visit_reason.py                         visit_kind / kind_lines / vital_findings / next_visit_line / join_sentences / known_conditions_tail — 受診理由別の外来 SOAP (Issue #3249、#3251、#3252)。join_sentences は文末記号を重ねずに文を連結する (Issue #3410)
  _medication_plan.py                      note_medications / drug_stop_status / ranked_medication_names / cap_names — 日々の記録の計画が挙げる薬剤を階層別に選ぶ (Issue #3247)。記録時刻における中止指示を一つの源とし、継続・中止の一覧と中止の行が共用する (Issue #3963)
                                           + renal_dose_changes_in_period — 記録の期間の腎機能による用量の変更を新しい用法とともに書く。用量の変更は中止ではない (Issue #4316)
  _nursing_shift_items.py                  nursing_shift_item_lines — 看護勤務帯記録の項目を順序付きレジストリから作る (Issues #3478 以降)
  _progress_course.py                      post_procedure_line / lab_course_lines / diet_line / rehab_line / discharge_planning_line — 日々の記録の入院経過
  _progress_state.py                       finding_states — 日々の記録の各バイタル所見を 1 つの状態 (新規/持続/改善/消失) にする。限界値と `exit_margin` の間は境界域とする (Issue #3964)
  _progress_exam.py                        progress_exam_findings / course_line / consciousness_assessment_line / agreeing_clauses — 日々の記録の身体所見と経過を、その期間のバイタルに合わせる
  _progress_symptoms.py                    respiratory_symptom_line — 日々の記録の S に書く呼吸の経過。新規・消失は O と同じ `finding_states` で決める (Issue #4016)
  _state_change.py                         Transition / classify_transition — 記録の経過の語 (新規、持続、改善、増悪、消失、不変など) と、それを選ぶ名前つきの規則 FindingCourseRule、LabFlagTrendRule、LabMeaningfulChangeRule、RespiratoryDirectionRule (Issue #4503)
  _outpatient_results.py                   known_labs / latest_lab_stage / note_time — 外来ノートの時点で判明している検査結果と慢性疾患の病期
  _interval_events.py                      interval_event_line — 前回受診以降の入院・ED 受診 (Issue #3407)
  _next_visit.py                           next_visit_days — 予約されている次回受診 (Issue #3465)
  _ros_contradictions.py                   contradicted — 記録と矛盾する ROS の陰性所見 (Issue #3391)
  _narrative_interpretation_thresholds.py  interpretation cutoff scalars (Issue #637)
  reference_data/
    chief_complaint_variants.yaml          chief-complaint phrasing variants (load_chief_complaint_variant_rules)
```

主訴 variant は受診条件(`min_age`、`max_age`、`onset_types`、`encounter_types`)を持てる。受診に合う variant のみを、患者 ID と受診 ID の SHA-256 で選ぶ(Issue #3275)。

**`audit.py` / `enricher.py` は存在しない**。
`chief_complaint_variants.yaml` 以外の reference data は親 `document`
package。

## Enricher 配線

該当なし — pass は encounter loop 完了後に CLI (`narrate` subcommand)
から呼ばれる。`register_builtin_enrichers` 経由でない。stub は親
`document` package の `document_enricher` が生成し、pass は それを
消費する。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| CLI `narrate` subcommand | [`clinosim/simulator/cli_narrate.py`](../../../simulator/cli_narrate.py) | default で `TemplateNarrativePass`、`--provider` 指定時は `LLMNarrativePass` を `cif_dir` / `version_id` / `country` で instantiate し `.run()` を呼び出す。 |
| Document package | [`clinosim/modules/document/__init__.py`](../__init__.py) | `registry` から `DocumentTypeSpec` + spec loader / filter を再 export。 |
| FHIR document builder | [`clinosim/modules/output/fhir_r4/documents/`](../../output/fhir_r4/documents/README.ja.md) | 本 pass が populate した `ClinicalDocumentNarrative.sections` / `text` を `Composition.section[].text.div` に流し込む。 |
| Semantic-check CLI | `clinosim check-narratives` ([`cli_narrate.py`](../../../simulator/cli_narrate.py) `_run_check_narratives`) | narrative version に対し `check_narratives` (5 axis、任意で expectations YAML) を実行。 |

## テスト

```bash
pytest tests/unit -k narrative -q
pytest tests/unit -k template_narrative -q
pytest tests/integration -k document_chain -q
```

Fixture golden narrative は
`tests/fixtures/patient_profiles/<profile>/llm-mock/<document_id>.json`
(1 document 1 ファイル) に配置。
mock provider が決定論的に replay するため、`LLMNarrativePass` test
は I/O-free に保たれる。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
