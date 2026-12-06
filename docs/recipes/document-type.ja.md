# Recipe: 文書種別の追加

英語版: [`document-type.md`](document-type.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 臨床文書の種別 1 つ: LOINC コード、2 つの enum での位置、`DocumentTypeSpec`、section slug、モデルが書く section への LLM 指示、section の template builder。format の種類 (`composition` と `free_text`) と planner を含む手順の文章は [`docs/clinical_documents.ja.md`](../clinical_documents.ja.md) の「新規文書種別の追加」です。このページは、ファイルの表と、実測で何が落ちたかです。

**まず範囲。** 1 受診あたりの多重度が高い文書 (診察ごとの診療依頼書、勤務帯ごとの記録) は、stay の文書数と FHIR 出力の大きさを倍増させます。ファイルを書く前に頻度と範囲を決めてください。

**実例。** `consult_note` (LOINC `11488-4`、"Consult note"、tx.fhir.org の `$lookup` で読了、LOINC 2.83)。section は `reason_for_consult`、`findings`、`recommendation` の `composition` で、入院 1 回につき 1 件。コミットしない使い捨てコピーに追加しました。例には prompt ブロックと builder を入れていません (表の末尾参照)。

## 触るファイル

| # | ファイル | 入れるもの | 無いと失敗したもの |
|---|---|---|---|
| 1 | `clinosim/codes/data/loinc.yaml` と `clinosim/codes/authoritative/loinc_2_83_tx.json` | `11488-4` の `en` (snapshot の designation) と `ja`、snapshot の行、`metadata.clinosim_codes_total` を 1 増やす | `tests/unit/codes/test_replaced_codes_3157.py::test_every_registered_code_is_in_the_authoritative_snapshot` ([検査の追加](lab.ja.md) の手順 1、2) |
| 2 | `clinosim/types/document.py` (`DocumentType`) と `clinosim/modules/llm_service/engine.py` (`LLMTaskType`)、および `clinosim/modules/llm_service/reference_data/task_categories.yaml` の行 `consult_note: narrative` | 両 enum に同じ値 | import が "DocumentType <-> LLMTaskType drift" で失敗 (`tests/unit/modules/llm_service/test_llm_task_enum_sync.py`)。category 行が無いと `ImportError` |
| 3 | `clinosim/modules/document/narrative/registry.py` (`SUPPORTED_DOCUMENT_TYPES`) と `clinosim/modules/document/reference_data/document_type_specs.yaml` | frozenset (Python) に種別、YAML に spec: `loinc_code`、`format_type`、`countries_supported`、`encounter_types_supported`、`generation_frequency`、`composition_sections`、`stage2_strategy`、`llm_enabled_sections` | どちらか片方: `document_type_specs.yaml <-> SUPPORTED_DOCUMENT_TYPES drift: missing=['consult_note']`。存在しない頻度はコア編集 ([`docs/clinical_documents.ja.md`](../clinical_documents.ja.md) 手順 5) |
| 4 | `clinosim/modules/document/reference_data/section_catalog.yaml` | 新しい slug ごとに行: `title.en`、`title.ja`、`loinc` (section の意味を持つ LOINC section コードが無ければ `""`。コードは tx.fhir.org で確認、issue #2391) | catalog の読み込みが失敗: `section_catalog.yaml: 3 slug(s) authored in document_type_specs.yaml are missing from the catalog`。文書を読み込む全テストで |
| 5 | `clinosim/modules/document/narrative/renderers/section_builders/` の section builder | section ごとに `@section("<slug>")` 関数 1 つ、`(generator, ctx) -> (text, facts)` | `tests/unit/modules/document/narrative/test_section_registry_2531.py::test_every_spec_section_has_a_builder` が builder の無い slug ごとに失敗 (無ければ文書は汎用 fallback 文を出す) |
| 6 | `clinosim/modules/llm_service/prompts/en/narrative_seed_bundle.yaml` と `.../ja/...` | `llm_enabled_sections` ごとに説明する `### consult_note` ブロック。ファイルの `version:` を上げる | 例では未確認: narrate 段を通していない |
| 7 | 種別数と文書数を固定したテスト | | 下記 |

例は、手順 1 から 4 を入れ builder の無い状態で、unit・module・simulator suite の 10 テストが失敗しました。

- `tests/unit/modules/document/narrative/test_section_registry_2531.py::test_every_spec_section_has_a_builder` (手順 5)。
- `tests/unit/modules/document/test_section_loinc_meaning_2391.py::test_catalog_matches_the_reviewed_table`: section の LOINC コードの表は手でレビューされている。3 つの section を、コード (またはその無し) の根拠とともに足す。
- `tests/unit/modules/document/narrative/test_registry.py` (6 テスト: 種別数 18 と入院 stay の 14、および loader テストの合成 spec が全 supported 種別を列挙するので、それぞれに新種別が要る)。
- `tests/unit/modules/document/test_engine_alpha2.py` (2 テスト: 1 日と 3 日の stay の文書数)。新しい種別は stay の生成物を変えます。これは独自の根拠 (`master` とのバイト比較とコホート確認) を要する挙動変更で、黙って上げる固定値ではありません。

## 手順

1. 範囲と頻度 (上記)。
2. 手順 1 から 4。spec を読み込む (`python -c "from clinosim.modules.document.narrative.registry import load_document_type_specs; print(len(load_document_type_specs()))"`)。
3. builder (手順 5) と prompt ブロック (手順 6)。stay を生成して両国で文書を読む。
4. 固定値 (手順 7)。

## 確認

```bash
pytest tests/unit/modules/document tests/unit/modules/llm_service/test_llm_task_enum_sync.py tests/unit/modules/document/test_section_loinc_meaning_2391.py tests/unit/codes tests/unit/modules/llm_service/test_clinical_documents.py
```

## 記載すべき出典

LOINC コードは読んだ LOINC release (snapshot の行)、section の LOINC はレビュー表での意味、section の臨床内容は従う標準 (HL7 C-CDA の section、国の文書標準)。

## 関連

[`docs/clinical_documents.ja.md`](../clinical_documents.ja.md) (format、planner、自由記述 renderer、言語の追加)。
