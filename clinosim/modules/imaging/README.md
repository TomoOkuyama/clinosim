# `clinosim.modules.imaging` — imaging study + series + radiology report

## Purpose

Always-on module. Reads a
disease YAML's `imaging_orders[]` entries and materialises
`ImagingStudyRecord` + per-view `ImagingSeries` + `RadiologyReport`
under `CIFPatientRecord.extensions["imaging"]`. The FHIR builder
chain later emits `ImagingStudy` + `Endpoint` +
radiology `DiagnosticReport` + `ServiceRequest` from that CIF slot.

The **imaging-chain DRY rule** (AD-62, AGENTS.md): multi-view →
multi-series expansion logic MUST live in
`engine._expand_views_to_series`. New imaging orders MUST go through
[`clinosim.modules.order.engine.place_imaging_orders`](../order/engine.py)
— never set `imaging_modality` / `imaging_body_site_code` /
`imaging_views` directly at a call site.

## Scope

- **In scope**: `imaging_enricher` (POST_ENCOUNTER order=90);
  three YAML loaders (`load_modalities`, `load_body_sites`,
  `load_impression_templates`) validated at load time by the Pydantic
  models `ImagingModalities`, `ImagingBodySites` and
  `ImpressionTemplates`; the multi-view →
  multi-series expansion (`_expand_views_to_series`);
  procedure-code resolution
  (`resolve_imaging_procedure_code_key`);
  DICOM UID derivation (`_study_uid_from`); body-site key
  canonicalisation (`body_site_key_from_snomed`);
  report-template selection (`_sample_report_template` +
  `_build_generic_negative_report`); `inference` submodule (case-D
  fallback that infers modality / body-site from `Order.display_name`
  using a whitelist regex — no guessing, missing pattern returns
  `None` and the enricher emits a stub study with no series, carrying
  `description = display_name` and a generic negative-findings
  report); per-encounter duplicate suppression (same start time +
  canonicalised display name, Issue #822) and series-as-studies
  consolidation (same CT / MR / US / XA modality + body site within
  60 min, Issue #918); report content that follows the stay (Issue #3394):
  a template keyed by the order's own region (`CT_cervical_spine`) is read
  before the shared one (`CT_spine`), an abnormal read takes the variant of
  the stay's admission diagnosis code (`abnormal_by_code`: ICD-10 prefix ->
  text, or `normal` when the injury is at another site), and `{side}` in a
  text is the study's laterality (`imaging_report.side_left` / `side_right`
  in `narrative_phrases.yaml`). The single normal/abnormal draw is unchanged.
  A head study of a stroke stay (`cerebral_infarction`, `hemorrhagic_stroke`)
  takes its `{side}` from `stroke_lesion_side` (Issue #3557), the one lesion
  side of the stay, opposite to the weakness side the admission exam writes
  (`clinosim/modules/disease/laterality.py`). A free-text workup order
  (`MRI_brain_DWI`) has no `abnormal_rate_by_severity` of its own and reads at
  the rate of the protocol's `imaging_orders` entry with the same modality and
  body site (`workup_abnormal_rate`); it reads normal when there is none.
  `body_sites.yaml` `covers_other_sites` marks a whole-body study, which the
  order module's `drop_legacy_duplicate_imaging` treats as covering every
  region.
- **In scope (audit)**: [`audit.py`](audit.py) — per-module
  AD-60 plug-in. Registers 7
  `canonical_constants` (`IMAGING_STUDY_ID_PREFIX`
  / `ENDPOINT_ID_PREFIX` / `RADIOLOGY_REPORT_ID_PREFIX` /
  `IMAGING_CATEGORY_SNOMED` / `IMAGING_CATEGORY_V2_0074` /
  `DICOM_UID_SYSTEM` / `DICOM_WADO_RS_CONNECTION_TYPE`); its 15-check
  `lift_firing_proof` covers 4 canonical-constant checks, 3 emission
  counts, 3 reference-integrity checks, and 5 no-drop invariants
  from the Section 3.4 emission matrix. `imaging_basedon_coverage`
  clinical axis requires 100 % of `ImagingStudy.basedOn` +
  `ImagingStudy.endpoint` refs to resolve (n<30 → WARN).
- **Out of scope**: imaging order placement itself (that is
  [`clinosim.modules.order.engine.place_imaging_orders`](../order/engine.py));
  FHIR `ImagingStudy` / `Endpoint` /
  radiology `DiagnosticReport` / `ServiceRequest` emission
  ([`output/fhir_r4/`](../output/fhir_r4/README.md)); PACS-side
  DICOM store (out of clinosim scope).

## Public API

```python
from clinosim.modules.imaging import (
    ImagingSeries,                   # dataclass re-export (types.imaging)
    ImagingStudyRecord,              # dataclass re-export
    RadiologyReport,                 # dataclass re-export
)
from clinosim.modules.imaging.engine import (
    imaging_enricher,                # POST_ENCOUNTER enricher entry
    load_modalities,                 # () -> dict (@lru_cache)
    load_body_sites,                 # () -> dict (@lru_cache)
    load_impression_templates,       # () -> dict (@lru_cache)
    imaging_impression_keywords,     # () -> {"normal": tuple[str, ...], "abnormal": tuple[str, ...]} (@lru_cache; FHIR diagnostic-report conclusion)
    imaging_template_read_is_abnormal,  # (modality, body_site_snomed, impressions) -> bool | None
    resolve_imaging_procedure_code_key,  # (modality, body_site, views, contrast) -> str (procedure-code key; order and FHIR adapter)
    body_site_key_from_snomed,       # (snomed) -> str (body-site key; order)
)
from clinosim.modules.imaging.inference import (
    infer_imaging_metadata,          # (display_name) -> dict | None (whitelist regex)
)
from clinosim.modules.imaging.display import (
    imaging_exam_display,            # (exam_id, lang) -> str (FHIR + narrative exam name, Issue #3399 / #4139)
    imaging_loinc_by_english_name,   # () -> {normalised English LOINC long name: LOINC code} (@lru_cache; body_sites.yaml)
)
```

The DiagnosticReport `conclusionCode` follows the read the engine drew
(Issue #3676): `imaging_template_read_is_abnormal` recovers the verdict from
the impression text through the impression templates of the modality x body
site over every disease (a normal template's impression is a normal read, any
other templated impression, `{side}` filled in, an abnormal one). Only a text
no template wrote (generic and cardiac reports) falls back to the keyword
classifier in `imaging_impression_keywords.yaml`.

## Determinism

- Sub-seed offset `0x4947` (`"IG"`) — registered in
  [`clinosim/seeding.py`](../../seeding.py) via
  `ENRICHER_SEED_OFFSETS["imaging"]`.
- Per-order sub-RNG:
  `derive_sub_seed(master_seed, offset, order_id)` — main patient
  RNG untouched (AD-16).
- DICOM Study Instance UIDs are derived from the sub-seed
  (`_study_uid_from(sub_seed, kind="study")`; series UIDs from
  `sub_seed + i`) so the same order always produces the same UID
  across runs.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`.
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`.
- `clinosim.codes.code_exists` — validator
  helper (matches `hai/engine.py` pattern).
- `clinosim.audit.registry` (via `audit.py`) — AD-60 audit
  registration.
- `clinosim.modules.output.fhir_r4` (via `audit.py` only) — canonical
  category / DICOM constants and the builders the firing proof
  exercises.
- `clinosim.types.encounter` — `OrderType`, `OrderStatus`.
- `clinosim.types.imaging` — `ImagingSeries`, `ImagingStudyRecord`,
  `RadiologyReport` (re-exported via `__init__.py`).
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`.
- `clinosim.determinism` — per-patient sub-RNG construction.
- `clinosim.locale` — `i18n.t`, `localized.localized`; `loader.imaging_exam_table_display` (the imaging-exam table `display.py` falls back to).
- `clinosim.codes.snomed_concepts` (via `audit.py`) —
  `FINDING_NORMAL`, `FINDING_ABNORMAL`.
- `numpy`, `pydantic` (reference-YAML models in `engine.py`).
- `clinosim.modules.disease` — `load_disease_protocol`, `stroke_lesion_side` (lazy, in-function import).
- `clinosim.modules.document` — `load_disease_exam` (lazy, in-function import).
- `clinosim.modules.output` — also `DICOM_UID_SYSTEM`, `DICOM_WADO_RS_CONNECTION_TYPE`, `IMAGING_CATEGORY_SNOMED`, `IMAGING_CATEGORY_V2_0074`, `SR_ID_PREFIX`; `BundleContext` (lazy, in-function import).
- `clinosim.modules.clinical_course` — `terminal_course.drop_reports_after_death`, `terminal_course.record_death_time` (lazy, in-function import: no imaging report issued after the death, Issue #4448).

## Constants and configuration

- **Reference YAMLs** ([`reference_data/`](reference_data/); the Directory contents section lists each file):
  - `modalities.yaml` — modality catalog + `default_views_by_body_site`
    (empty-views fallback the order module consults) + `report_read_minutes`
    per modality (and `stub_report_read_minutes` for a study whose modality
    could not be inferred): the radiologist's read time. Each report's
    `RadiologyReport.issued_datetime` is the study start plus a read time in
    that range (`report_issued_datetime`, drawn from the order's enricher generator); FHIR emits it as the radiology `DiagnosticReport.issued` and the
    imaging report Composition date (Issue #2999). The record invariants
    (`tests/invariants/`) read the same field on the CIF layer; a report of an
    outpatient or emergency visit may follow the end of the visit by at most
    the longest read time (48 hours, the mammogram range), the
    `imaging_report` entry of
    `encounter/reference_data/rules/temporal_allowances.yaml` (Issue #4068).
  - `body_sites.yaml` — SNOMED body-site catalog.
  - `report_diseases.yaml` — the diseases with imaging coverage (`SUPPORTED_IMAGING_DISEASES`).
  - `impression_templates.yaml` — per-modality / per-body-site
    negative and abnormal report templates.
  - `follow_up_consistency.yaml` — `abnormal_persists.default_days` (and
    `by_disease` overrides): a repeat study of a body site (any modality)
    reads abnormal while an earlier study of that site in the stay read
    abnormal within this window (`abnormal_persists_days`, Issue #3646); the
    enricher reads a stay's studies in time order and the per-study random
    draw is unchanged. The window is a modelling parameter, not a sourced
    figure.
  - `cardiac_reports.yaml` — ECG and coronary angiography reports
    (Issue #3020): an ECG (`ECG`) states rhythm, rate, axis, intervals and
    ST-T findings from the stay's disease and ICD-10 code (acute-MI
    territory), a chronic AF diagnosis and the heart rate nearest the
    recording; a coronary angiogram (`XA`) names the culprit lesion.
    `cardiac_report.py` builds them in place of the radiology template;
    the FHIR report is signed by a cardiologist (else the attending), not a
    radiologist. The transthoracic echo of a heart-failure stay (`US` of the
    heart; Issue #3451) states the LVEF and the findings of an HFrEF /
    HFmrEF / HFpEF phenotype (weights and LVEF classes cited in the YAML;
    SHA-seeded by encounter id, no random stream) instead of the generic
    normal report; the echo procedure takes the imaging study's time
    (`align_echo_procedures_to_imaging`). Echoes of other diseases keep the
    radiology report. The `ja` text uses Japanese
    finding terms (浸潤影, すりガラス影, Kerley B線; Issue #3030).
  - `view_labels.yaml` — en / ja display of each view key; the FHIR
    `ImagingStudy.series.description` shows the CIF description ("PA view",
    "axial acquisition") through `series_view_display(description, lang)`
    (ja: 正面像 (PA), 横断像; en: "parasternal long-axis view") (Issue #3030).
- Each YAML is checked at load time by its Pydantic model (empty top,
  required keys, forward + reverse coverage, per-entry required
  fields, cross-reference to SNOMED / body-site / disease canonical
  sets).
- **Canonical id + system constants**: the ID prefixes
  `IMAGING_STUDY_ID_PREFIX` (`"imgst-"`), `ENDPOINT_ID_PREFIX`
  (`"endpoint-"`), `RADIOLOGY_REPORT_ID_PREFIX` (`"imgrpt-"`) are
  owned by `engine.py` (writer side; the FHIR builders import them);
  `IMAGING_CATEGORY_SNOMED`, `IMAGING_CATEGORY_V2_0074`,
  `DICOM_UID_SYSTEM`, `DICOM_WADO_RS_CONNECTION_TYPE` are owned by the
  FHIR builders and imported by `audit.py`.
- **Consolidation** (`engine.py`): `same_scan_window_minutes` (60, in `reference_data/modalities.yaml`),
  `_CONSOLIDATABLE_MODALITIES = {CT, MR, US, XA}` (CR is never
  consolidated — same-shift portable films are legitimate).
- **Inference whitelist** (`inference.py`): patterns MUST match on
  substring to fire; a missed match returns `None` so the enricher
  emits a stub study (no series, generic negative report) rather than
  dropping the order silently. Every imaging key a disease protocol
  orders (`add_imaging`, `imaging` lists, `type: imaging` triggers) must
  resolve to a study with a modality, a body site, a registered LOINC
  procedure code and an en/ja exam display (Issue #3113, guarded by
  `tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py`). A CT angiogram names
  its region (`CT_pulmonary_angiography`, `CT_angiography_abdomen_pelvis`,
  `CT_angiography_head_neck`); a bare `CT_angiography` is not matched.
  Region- and indication-specific patterns live in
  `reference_data/exam_region_patterns.yaml` (en/ja), not in Python.

## Directory contents

```
clinosim/modules/imaging/
  __init__.py                      re-exports the three CIF types (ImagingStudyRecord / ImagingSeries / RadiologyReport)
  engine.py                        imaging_enricher + loaders + YAML models + multi-view expansion
  inference.py                     infer_imaging_metadata whitelist (case-D fallback)
  display.py                       imaging_exam_display: English LOINC long name / imaging LOINC code of body_sites.yaml -> registry display, else the locale imaging-exam table (Issue #3399, #4139)
  cardiac_report.py                ECG / coronary angiography / heart-failure echo report builders (Issue #3020, #3451), used in place of the radiology template
  audit.py                         AD-60 audit plug-in — 15-check lift_firing_proof + basedon_coverage
  reference_data/
    modalities.yaml                modality + default_views_by_body_site
    body_sites.yaml                SNOMED body-site catalog
    exam_region_patterns.yaml      en/ja order-name patterns of region- / indication-specific studies, matched first by inference.py (Issue #3113)
    report_diseases.yaml           diseases with imaging coverage
    impression_templates.yaml      per-(modality × body_site) report templates
    follow_up_consistency.yaml     days an abnormal read of a site persists for repeat studies (Issue #3646)
    cardiac_reports.yaml           ECG, coronary angiogram and HF-echo report content
    view_labels.yaml               en / ja view names for series descriptions (series_view_display, Issue #3030)
    bedside_examinations.yaml      work-up order names that are bedside examinations, not imaging (load_bedside_examination_names, Issue #2796)
    imaging_impression_keywords.yaml  normal / abnormal impression phrases for the radiology DiagnosticReport conclusionCode (read by output/fhir_r4/labs/diagnostic_report.py)
```

The module has **no `enricher.py`** — the enricher entry lives in
`engine.py` and is imported directly from there.

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
(`register_builtin_enrichers`):

- `name="imaging"`, `stage=POST_ENCOUNTER`, `order=90`,
  `enabled=lambda c: True`. Runs after `antibiotic` (order=85) and
  before `triage` (order=93) — imaging is independent of the HAI
  cascade but must precede the encounter-narrative stages.
- The `audit.py` module registers with the AD-60 audit framework at
  import time.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_ENCOUNTER order=90 registration. |
| Audit registry | [`clinosim/modules/imaging/audit.py`](audit.py) | AD-60 audit plug-in. |
| FHIR `ImagingStudy` / `Endpoint` / radiology `DiagnosticReport` / `ServiceRequest` builders | [`clinosim/modules/output/fhir_r4/`](../output/fhir_r4/) | Emit the four resource families from `extensions["imaging"]`. |
| Order module | [`clinosim/modules/order/engine.py`](../order/engine.py) | `place_imaging_orders` reads modality catalog's `default_views_by_body_site` for empty-views fallback. |

## Testing

```bash
pytest tests/unit -k "imaging" -q
pytest tests/integration -k "imaging" -q
clinosim audit run -d <cohort_dir> --module imaging
```

Individual files:

- [`tests/unit/types/test_types_imaging.py`](../../../tests/unit/types/test_types_imaging.py)
  — dataclass shape.
- [`tests/unit/audit/test_imaging_audit.py`](../../../tests/unit/audit/test_imaging_audit.py)
  — 15-check audit plug-in unit run.
- [`tests/unit/modules/imaging/test_imaging_inference.py`](../../../tests/unit/modules/imaging/test_imaging_inference.py)
  — whitelist regex coverage.
- [`tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py`](../../../tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py)
  — every disease-protocol imaging key resolves to a coded catalog study.
- [`tests/unit/output/test_fhir_imaging_study.py`](../../../tests/unit/output/test_fhir_imaging_study.py)
  — FHIR ImagingStudy emission unit.
- [`tests/integration/test_imaging_chain.py`](../../../tests/integration/test_imaging_chain.py),
  [`test_imaging_basedon_coverage.py`](../../../tests/integration/test_imaging_basedon_coverage.py),
  [`test_imaging_snapshot.py`](../../../tests/integration/test_imaging_snapshot.py),
  [`test_imaging_jp_localization.py`](../../../tests/integration/test_imaging_jp_localization.py),
  [`test_imaging_subprocess_fullpipeline.py`](../../../tests/integration/test_imaging_subprocess_fullpipeline.py),
  [`test_imaging_determinism.py`](../../../tests/integration/test_imaging_determinism.py)
  — cross-module + full-pipeline chain, basedOn coverage, snapshot,
  JP localization, determinism.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
