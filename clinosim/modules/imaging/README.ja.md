# `clinosim.modules.imaging` — imaging study + series + radiology report

## 概要

always-on module。disease
YAML の `imaging_orders[]` entry を読み、
`ImagingStudyRecord` + view 別 `ImagingSeries` + `RadiologyReport`
を `CIFPatientRecord.extensions["imaging"]` に materialize する。
下流の FHIR builder chain がこの CIF slot から `ImagingStudy` +
`Endpoint` + radiology `DiagnosticReport` + `ServiceRequest` を
emit する。

**imaging-chain DRY rule** (AD-62, AGENTS.md): multi-view →
multi-series 展開ロジックは必ず `engine._expand_views_to_series` に
置くこと。新規 imaging 発注は
[`clinosim.modules.order.engine.place_imaging_orders`](../order/engine.py)
経由 MUST — 呼び出し先で `imaging_modality` / `imaging_body_site_code`
/ `imaging_views` を直接 set してはいけない。

## Scope

- **In scope**: `imaging_enricher` (POST_ENCOUNTER order=90);
  3 YAML loader (`load_modalities`, `load_body_sites`,
  `load_impression_templates`) を load 時に Pydantic model
  (`ImagingModalities`, `ImagingBodySites`,
  `ImpressionTemplates`) で検証; multi-view → multi-series 展開
  (`_expand_views_to_series`); procedure コード解決
  (`resolve_imaging_procedure_code_key`); DICOM UID 導出
  (`_study_uid_from`); body-site key 正規化
  (`body_site_key_from_snomed`); report template 選択
  (`_sample_report_template` + `_build_generic_negative_report`);
  `inference` submodule (case-D fallback、`Order.display_name` から
  modality / body-site を whitelist regex で推論 — 推測しない、
  一致無しは `None` を返し enricher は series 無し・`description =
  display_name`・汎用陰性所見 report 付きの stub study を emit);
  encounter 内重複抑止 (同開始時刻 + 正規化 display name、Issue #822)
  と series-as-studies 統合 (同一 CT / MR / US / XA modality + body site
  で 60 分以内、Issue #918); 滞在に沿った report 内容 (Issue #3394):
  order 自身の部位 key の template (`CT_cervical_spine`) を共有 template
  (`CT_spine`) より先に引き、異常所見は滞在の入院時診断コードの variant
  (`abnormal_by_code`: ICD-10 prefix -> 文、または他部位の外傷なら
  `normal`) を取り、文中の `{side}` は study の laterality
  (`narrative_phrases.yaml` の `imaging_report.side_left` / `side_right`)。
  正常/異常の乱数 draw は 1 回のまま不変。
  脳卒中の滞在 (`cerebral_infarction`、`hemorrhagic_stroke`) の頭部 study の
  `{side}` は `stroke_lesion_side` (Issue #3557) から取る。滞在で 1 つの病巣側で、
  入院時診察が書く麻痺側の反対側
  (`clinosim/modules/disease/laterality.py`)。自由記載の workup オーダー
  (`MRI_brain_DWI`) は自前の `abnormal_rate_by_severity` を持たず、同じ modality と
  部位のプロトコル `imaging_orders` の率で読む (`workup_abnormal_rate`)。
  該当が無ければ正常読影。`body_sites.yaml` の
  `covers_other_sites` は全身 study を示し、order module の
  `drop_legacy_duplicate_imaging` は全部位を覆うものとして扱う。
- **In scope (audit)**: [`audit.py`](audit.py) — per-module
  AD-60 plug-in。7 個の
  `canonical_constants` (`IMAGING_STUDY_ID_PREFIX`
  / `ENDPOINT_ID_PREFIX` / `RADIOLOGY_REPORT_ID_PREFIX` /
  `IMAGING_CATEGORY_SNOMED` / `IMAGING_CATEGORY_V2_0074` /
  `DICOM_UID_SYSTEM` / `DICOM_WADO_RS_CONNECTION_TYPE`) を登録。
  15-check の `lift_firing_proof` は canonical 定数 check 4、
  emission count 3、reference-integrity check 3、Section 3.4
  emission matrix 由来の no-drop 不変量 5 を guard。`imaging_basedon_coverage`
  clinical axis は `ImagingStudy.basedOn` + `ImagingStudy.endpoint`
  の全 ref が resolve することを要求 (n<30 → WARN)。
- **Out of scope**: imaging 発注そのもの (これは
  [`clinosim.modules.order.engine.place_imaging_orders`](../order/engine.py));
  FHIR `ImagingStudy` / `Endpoint` / radiology `DiagnosticReport`
  / `ServiceRequest` emission ([`output/fhir_r4/`](../output/fhir_r4/README.ja.md));
  PACS 側 DICOM store (clinosim scope 外)。

## Public API

```python
from clinosim.modules.imaging import (
    ImagingSeries,                   # dataclass 再 export (types.imaging)
    ImagingStudyRecord,              # dataclass 再 export
    RadiologyReport,                 # dataclass 再 export
)
from clinosim.modules.imaging.engine import (
    imaging_enricher,                # POST_ENCOUNTER enricher entry
    load_modalities,                 # () -> dict (@lru_cache)
    load_body_sites,                 # () -> dict (@lru_cache)
    load_impression_templates,       # () -> dict (@lru_cache)
    imaging_impression_keywords,     # () -> {"normal": tuple[str, ...], "abnormal": tuple[str, ...]} (@lru_cache; FHIR diagnostic-report の conclusion 用)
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

DiagnosticReport の `conclusionCode` は engine が引いた読影に従う
(Issue #3676): `imaging_template_read_is_abnormal` が、modality x 部位の
全疾患の impression template を通して所見文から判定を復元する
(正常 template の impression は正常読影、それ以外の template 由来の
impression (`{side}` 置換後を含む) は異常読影)。どの template も書いていない
文 (汎用・心臓系レポート) だけが `imaging_impression_keywords.yaml` の
キーワード分類に fallback する。

## 決定論

- サブ seed オフセット `0x4947` (`"IG"`) —
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["imaging"]` に登録済み。
- Per-order サブ RNG:
  `derive_sub_seed(master_seed, offset, order_id)` — 患者主
  RNG 未消費 (AD-16)。
- DICOM Study Instance UID はサブ seed から派生
  (`_study_uid_from(sub_seed, kind="study")`、series UID は
  `sub_seed + i` から) — 同一 order は run 跨ぎで同 UID を生成する。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.codes.code_exists` — validator
  helper (`hai/engine.py` pattern 一致)。
- `clinosim.audit.registry` (`audit.py` 経由) — AD-60 audit 登録。
- `clinosim.modules.output.fhir_r4` (`audit.py` のみ) — category /
  DICOM canonical 定数と firing proof が実行する builder。
- `clinosim.types.encounter` — `OrderType`, `OrderStatus`。
- `clinosim.types.imaging` — `ImagingSeries`, `ImagingStudyRecord`,
  `RadiologyReport` (`__init__.py` 経由で再 export)。
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`。
- `clinosim.determinism` — 患者単位 sub-RNG の生成。
- `clinosim.locale` — `i18n.t`, `localized.localized`、`loader.imaging_exam_table_display` (`display.py` のフォールバック先の画像検査表)。
- `clinosim.codes.snomed_concepts` (`audit.py` 経由) —
  `FINDING_NORMAL`, `FINDING_ABNORMAL`。
- `numpy`, `pydantic` (`engine.py` の reference YAML model)。
- `clinosim.modules.disease` — `load_disease_protocol`, `stroke_lesion_side`（関数内の遅延 import）。
- `clinosim.modules.document` — `load_disease_exam`（関数内の遅延 import）。
- `clinosim.modules.output` — 追加で `DICOM_UID_SYSTEM`, `DICOM_WADO_RS_CONNECTION_TYPE`, `IMAGING_CATEGORY_SNOMED`, `IMAGING_CATEGORY_V2_0074`, `SR_ID_PREFIX`、`BundleContext`（関数内の遅延 import）。
- `clinosim.modules.clinical_course` — `terminal_course.drop_reports_after_death`、`terminal_course.record_death_time` (関数内の遅延 import。死亡後に画像検査のレポートを発行しない、Issue #4448)。

## 定数と設定

- **リファレンス YAML** ([`reference_data/`](reference_data/); 各ファイルはディレクトリ構造の節に列挙):
  - `modalities.yaml` — modality カタログ +
    `default_views_by_body_site` (order module が empty-views
    fallback で参照) + modality 別の読影時間 `report_read_minutes`
    (modality を推定できない検査は `stub_report_read_minutes`)。
    各 report の `RadiologyReport.issued_datetime` は検査開始 + その範囲の
    読影時間 (`report_issued_datetime`、order ごとの enricher 生成器から引く)
    で、FHIR の放射線 `DiagnosticReport.issued` と画像検査報告書
    Composition の date になる (Issue #2999)。レコード不変条件
    (`tests/invariants/`) は CIF 層でも同じフィールドを読む。外来・救急の
    受診の報告は、最長の読影時間 (マンモグラフィの範囲の 48 時間) まで受診の
    終了の後になってよい (`encounter/reference_data/rules/temporal_allowances.yaml`
    の `imaging_report` 項目、Issue #4068)。
  - `body_sites.yaml` — SNOMED body-site カタログ。
  - `report_diseases.yaml` — 画像検査を持つ疾患 (`SUPPORTED_IMAGING_DISEASES`)。
  - `impression_templates.yaml` — modality × body-site 別 negative
    / abnormal report template。
  - `follow_up_consistency.yaml` — `abnormal_persists.default_days` (と
    `by_disease` による上書き): stay 内で同じ部位 (modality 不問) の以前の
    検査がこの期間内に異常読影だった場合、その部位の再検査も異常と読影する
    (`abnormal_persists_days`、Issue #3646)。enricher は stay の検査を時刻順に
    処理し、検査ごとの乱数 draw は変えない。この期間はモデル上のパラメータで、
    出典のある値ではない。
  - `cardiac_reports.yaml` — 心電図・冠動脈造影の所見 (Issue #3020)。
    心電図 (`ECG`) は入院の疾患と ICD-10 コード (急性心筋梗塞の部位)、
    慢性心房細動の診断、記録時刻に最も近い心拍数から、調律・心拍数・
    軸・間隔・ST-T 所見を記す。冠動脈造影 (`XA`) は責任病変を記す。
    `cardiac_report.py` が放射線科テンプレートの代わりに作成し、FHIR の
    報告は放射線科医ではなく循環器内科医 (いなければ主治医) が署名する。心不全入院の経胸壁心エコー (心臓の `US`; Issue #3451) は、汎用の正常所見の代わりに LVEF と
    HFrEF / HFmrEF / HFpEF 表現型の所見を記す (重みと LVEF 区分の出典は YAML に記載。
    encounter id の SHA で決まり乱数ストリームは使わない)。心エコーの処置は
    画像検査と同じ時刻にする (`align_echo_procedures_to_imaging`)。他疾患の心エコーは従来の放射線科所見のまま。`ja` は日本語の所見用語 (浸潤影、すりガラス影、
    Kerley B線) で書く (Issue #3030)。
  - `view_labels.yaml` — view key ごとの en / ja 表示名。FHIR
    `ImagingStudy.series.description` は CIF の description ("PA view"、
    "axial acquisition") を `series_view_display(description, lang)` で
    出力言語にする (ja: 正面像 (PA)、横断像; en: "parasternal long-axis view")
    (Issue #3030)。
- 各 YAML は load 時に Pydantic model で検証する (空 top、必須 key、
  双方向 coverage、per-entry 必須 field、SNOMED / body-site / 疾患
  canonical への cross-reference)。
- **Canonical id + system 定数**: ID prefix
  `IMAGING_STUDY_ID_PREFIX` (`"imgst-"`)、`ENDPOINT_ID_PREFIX`
  (`"endpoint-"`)、`RADIOLOGY_REPORT_ID_PREFIX` (`"imgrpt-"`) は
  `engine.py` が所有 (writer 側、FHIR builder が import)。
  `IMAGING_CATEGORY_SNOMED`、`IMAGING_CATEGORY_V2_0074`、
  `DICOM_UID_SYSTEM`、`DICOM_WADO_RS_CONNECTION_TYPE` は FHIR builder が
  所有し `audit.py` が import。
- **統合** (`engine.py`): `same_scan_window_minutes` (60、`reference_data/modalities.yaml`)、
  `_CONSOLIDATABLE_MODALITIES = {CT, MR, US, XA}` (CR は統合しない —
  同一勤務帯の portable 撮影は正当)。
- **Inference whitelist** (`inference.py`): pattern は substring
  match で発火。missed match は `None` を返し、enricher は order を
  silent drop せず stub study (series 無し、汎用陰性 report 付き) を
  emit する。疾患 protocol が出す画像キー (`add_imaging`、`imaging`
  リスト、`type: imaging` の trigger) はすべて modality・body site・
  登録済み LOINC 手技コード・en/ja の検査名を持つ study に解決されねば
  ならない (Issue #3113、`tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py`
  で guard)。CT アンギオは部位を名前に持つ (`CT_pulmonary_angiography`、
  `CT_angiography_abdomen_pelvis`、`CT_angiography_head_neck`)。部位の無い
  `CT_angiography` は match しない。部位・適応別のパターンは Python ではなく
  `reference_data/exam_region_patterns.yaml` (en/ja) に置く。

## ディレクトリ構造

```
clinosim/modules/imaging/
  __init__.py                      3 CIF 型 (ImagingStudyRecord / ImagingSeries / RadiologyReport) を再 export
  engine.py                        imaging_enricher + loader + YAML model + multi-view 展開
  inference.py                     infer_imaging_metadata whitelist (case-D fallback)
  display.py                       imaging_exam_display: body_sites.yaml の LOINC 英語正式名・画像検査 LOINC コード → レジストリ表示名、それ以外は locale の画像検査表 (Issue #3399, #4139)
  cardiac_report.py                ECG / 冠動脈造影 / 心不全心エコーの report 生成 (Issue #3020, #3451)、radiology template の代わりに使う
  audit.py                         AD-60 audit plug-in — 15-check lift_firing_proof + basedon_coverage
  reference_data/
    modalities.yaml                modality + default_views_by_body_site
    body_sites.yaml                SNOMED body-site カタログ
    exam_region_patterns.yaml      部位・適応別の検査の en/ja order 名パターン (inference.py が先に照合、Issue #3113)
    report_diseases.yaml           画像検査を持つ疾患
    impression_templates.yaml      (modality × body_site) 別 report template
    follow_up_consistency.yaml     部位の異常読影が再検査に持続する日数 (Issue #3646)
    cardiac_reports.yaml           ECG・冠動脈造影・心不全心エコーの report 内容
    view_labels.yaml               series description 用の en / ja view 名 (series_view_display、Issue #3030)
    bedside_examinations.yaml      画像検査ではなくベッドサイド診察である work-up order 名 (load_bedside_examination_names、Issue #2796)
    imaging_impression_keywords.yaml  放射線 DiagnosticReport conclusionCode 用の正常 / 異常 impression 語句 (output/fhir_r4/labs/diagnostic_report.py が読む)
```

**`enricher.py` は存在しない** — enricher entry は `engine.py`、
そこから直接 import される。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
の `register_builtin_enrichers` で登録:

- `name="imaging"`, `stage=POST_ENCOUNTER`, `order=90`,
  `enabled=lambda c: True`。`antibiotic` (order=85) の後、
  `triage` (order=93) の前に走る — imaging は HAI cascade とは独立だが
  encounter narrative stage には先行する必要がある。
- `audit.py` module は import 時に AD-60 audit framework に登録される。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_ENCOUNTER order=90 登録。 |
| Audit registry | [`clinosim/modules/imaging/audit.py`](audit.py) | AD-60 audit plug-in。 |
| FHIR `ImagingStudy` / `Endpoint` / radiology `DiagnosticReport` / `ServiceRequest` builder | [`clinosim/modules/output/fhir_r4/`](../output/fhir_r4/) | `extensions["imaging"]` から 4 リソースファミリを emit。 |
| Order module | [`clinosim/modules/order/engine.py`](../order/engine.py) | `place_imaging_orders` が modality カタログの `default_views_by_body_site` を empty-views fallback として read。 |

## テスト

```bash
pytest tests/unit -k "imaging" -q
pytest tests/integration -k "imaging" -q
clinosim audit run -d <cohort_dir> --module imaging
```

個別ファイル:

- [`tests/unit/types/test_types_imaging.py`](../../../tests/unit/types/test_types_imaging.py)
  — dataclass shape。
- [`tests/unit/audit/test_imaging_audit.py`](../../../tests/unit/audit/test_imaging_audit.py)
  — 15-check audit plug-in unit run。
- [`tests/unit/modules/imaging/test_imaging_inference.py`](../../../tests/unit/modules/imaging/test_imaging_inference.py)
  — whitelist regex coverage。
- [`tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py`](../../../tests/unit/modules/imaging/test_imaging_protocol_keys_3113.py)
  — 疾患 protocol の全画像キーがコード付き catalog study に解決される。
- [`tests/unit/output/test_fhir_imaging_study.py`](../../../tests/unit/output/test_fhir_imaging_study.py)
  — FHIR ImagingStudy emission unit。
- [`tests/integration/test_imaging_chain.py`](../../../tests/integration/test_imaging_chain.py),
  [`test_imaging_basedon_coverage.py`](../../../tests/integration/test_imaging_basedon_coverage.py),
  [`test_imaging_snapshot.py`](../../../tests/integration/test_imaging_snapshot.py),
  [`test_imaging_jp_localization.py`](../../../tests/integration/test_imaging_jp_localization.py),
  [`test_imaging_subprocess_fullpipeline.py`](../../../tests/integration/test_imaging_subprocess_fullpipeline.py),
  [`test_imaging_determinism.py`](../../../tests/integration/test_imaging_determinism.py)
  — cross-module + full-pipeline chain、basedOn coverage、snapshot、
  JP localization、determinism。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
