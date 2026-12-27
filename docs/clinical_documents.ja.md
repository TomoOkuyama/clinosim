# clinosim の臨床文書

clinosim はシミュレーションパイプラインの一部として **臨床的に構造化
された narrative 文書** をシミュレートします。各文書は 2 回書かれ
ます: 一度は CIF 中間 JSON (*narrative CIF*)、もう一度は Bulk Data
NDJSON エクスポート内の FHIR R4 リソースとして書かれます。セクションを持つ文書
(入院時 H&P、退院時サマリー、外来記録など) は `Composition`、自由記述の文書
(経過記録、看護記録、ED トリアージ記録) は `DocumentReference` になります。

本ガイドがカバーする範囲:

- [emit される文書種別と生成タイミング](#document-scope)
- [LOINC マッピングと FHIR フィールド](#fhir-mapping)
- [エンドツーエンドワークフロー](#workflow)
- [プロンプトテンプレートの記述と編集](#prompts)
- [プロブナンスと再現性](#provenance)
- [新規文書種別の追加](#新規文書種別の追加)
- [新規言語の追加](#新規言語の追加)

---

## Document scope

clinosim の国別文書レジストリ
(`clinosim/modules/document/narrative/registry.py::specs_for_country()`)
は **US で 13 文書種別**、**JP で 18 種別** を国 / エンカウンター種別
ゲート → 各文書ビルダー → bundled `narrative_seed_bundle.yaml` LLM
戦略 → FHIR emit path で end-to-end 配線しています。
JP のみの 5 種 (admission_care_plan, nutrition_care_plan,
rehabilitation_plan, referral_note, health_checkup_report) は JP-CLINS
eReferral / 臨床ワークフロー要件を反映しています。

### 医師 (入院) 文書 (US + JP)

| 文書 | LOINC | 生成タイミング | エンカウンター別回数 |
| --- | --- | --- | --- |
| Admission H&P | `34117-2` | 各入院 / ICU / rehab-inpatient エンカウンター | 1 |
| Progress Note | `11506-3` | 入院中の各在院日 | 在院日ごとに 1 |
| Discharge Summary | `18842-5` | 完了した各入院エンカウンター (非死亡) | 1 |
| Operative Note | `11504-8` | `ProcedureRecord.category_code = 387713003` (手術) | 手術ごとに 1 |
| Procedure Note | `28570-0` | 固定 allowlist からの侵襲的ベッドサイド手技 | 0..N |
| Death Discharge Summary | `18842-5` (specialized) | `record.deceased = true` — 死亡症例で通常の退院サマリを置換 | 1 |
| Death Certificate | `64297-5` | `record.deceased = true` — 医師法第 20 条 mandate | 1 |

### 看護記録 (US + JP)

| 文書 | LOINC | 生成タイミング | エンカウンター別回数 |
| --- | --- | --- | --- |
| Admission Nursing Assessment | `78390-2` | 各入院時 | 1 |
| Nursing Shift Note | `34746-8` | 各看護シフト (日勤 / 準夜 / 深夜) | 在院日ごとに 3 |
| Nursing Discharge Summary | `34745-0` | 各入院退院時 | 1 |

### 外来 / 救急 (US + JP)

| 文書 | LOINC | 生成タイミング | エンカウンター別回数 |
| --- | --- | --- | --- |
| Outpatient SOAP | `34131-3` | 各外来エンカウンター | 1 |
| ED Note | `34878-9` | 各救急エンカウンター | 1 |
| ED Triage Note | `54094-8` | 各救急エンカウンター | 1 |

### JP のみ (JP-CLINS / 臨床ワークフロー)

| 文書 | LOINC | 生成タイミング | エンカウンター別回数 |
| --- | --- | --- | --- |
| Admission Care Plan | `18776-5` | JP 各入院 / ICU 入院時 | 1 |
| Nutrition Care Plan | `80791-7` | JP 入院かつ在院 > 7 日 | 1 |
| Rehabilitation Plan | `34823-5` | JP 入院かつリハビリセッションのオーダーあり | 1 |
| Referral Note | `57133-1` | JP の入院が他の医療機関へのケアの移行で終わる場合 (退院先が介護施設 / 病院 / その他の施設 / 精神科。`clinosim/modules/document/reference_data/referral_recipients.yaml` の `transfer_dispositions`)。死亡と入院中は対象外 (JP-CLINS eReferral) | 1 |
| Health Checkup Report | `53576-5` | JP の各 `checkup` エンカウンター。checkup エンカウンターは opt-in の `health_checkup` モジュールを有効にしたときだけ生成される ([JP-CLINS](jp-clins.ja.md)) | 1 |

### Procedure Note allowlist

Procedure Note は、`procedure_code` が
`clinosim/modules/document/reference_data/bedside_procedure_codes.yaml`
の `procedure_note_codes` (正本、現在 16 コード) に含まれる
`ProcedureRecord` ごとに生成される。`operative_note_codes` に含まれる
手術コードには代わりに Operative Note が生成される:

| `procedure_code` | 処置 |
| --- | --- |
| `D225` | 観血的動脈圧測定 (Arterial line) |
| `D302` | 気管支鏡検査 (Bronchoscopy) |
| `D403` | 腰椎穿刺 (Lumbar puncture) |
| `G005-2` | 中心静脈カテーテル挿入 (Central venous catheter insertion) |
| `J008` | 胸腔穿刺 (Thoracentesis) |
| `J010` | 腹腔穿刺 (Paracentesis) |
| `J019` | 持続的胸腔ドレナージ (Chest tube insertion) |
| `J034` | ロングチューブ挿入 (Long tube for bowel obstruction) |
| `J034-2` | 経鼻チューブ挿入 (Nasogastric tube insertion) |
| `J038` | 人工腎臓 (Acute hemodialysis) |
| `J044` | 気管挿管 (Endotracheal intubation) |
| `J047` | カウンターショック (Electrical cardioversion) |
| `J063` | 尿道カテーテル留置 (Urinary catheter insertion) |
| `K546` | 経皮的冠動脈形成術 (PCI) |
| `K597` | ペースメーカー移植術 (Pacemaker implantation) |
| `K920` | 輸血 (Blood transfusion) |

どちらのリストにも無い処置コードには処置単位の文書は生成されない。

### **生成しないもの** (意図的)

| 文書 | LOINC | 除外理由 |
| --- | --- | --- |
| Consultation Note | `11488-4` | consult ワークフロー必須 (未モデル化)。 |
| Radiology Report | `11526-1` | 放射線は Procedure + ServiceRequest + `DiagnosticReport` として表現、自由文レポート文書ではない。 |
| Pathology Report | `11526-1` (pathology variant) | 検体病理未モデル化。 |

---

## FHIR mapping

文書仕様が `format_type: composition` (`document_type_specs.yaml`) の文書は、文書のセクションごとに題名付きの `section[]` を持つ FHIR R4 `Composition` 1 件になり、`free_text` の文書は `DocumentReference` 1 件になります。どちらの profile レベルの形は [出力フォーマット](reference/output-formats.ja.md)、JP-CLINS の Composition は [JP-CLINS](jp-clins.ja.md) にあります。`DocumentReference` は次の形です (JP 出力は `meta.profile` に JP Core と eCS の profile も持ちます):

```
DocumentReference.id          = doc-<hash>
  .masterIdentifier           = { system: urn:clinosim:documentreference-master, value: <id> }
  .identifier[]               = 同じ id と、文書の構造キー
  .status                     = "current"
  .docStatus                  = "final"
  .type.coding[0]             = { system: http://loinc.org, code: <loinc>, display: <lookup> }
  .category[0].coding[0]      = { system: us-core-documentreference-category, code: clinical-note }   (US のみ)
  .securityLabel[0]           = v3-Confidentiality N
  .subject                    = Patient/<patient id>
  .date                       = <作成日時>
  .author[0]                  = Practitioner/<author id>
  .custodian                  = Organization/hospital-main
  .description                = 記録の 1 行説明
  .content[0].attachment
      .contentType            = "text/plain"
      .language               = "en" | "ja"
      .data                   = base64(text)
      .title                  = <type の display>
      .size                   = テキストのバイト長
      .hash                   = base64(sha1(text))
  .context.encounter[0]       = Encounter/<encounter id>
  .context.period             = { start, end }
  .context.related[0]         = Procedure/<id>   (手術記録 / 処置記録)
```

`docStatus` は、どのジェネレータがテキストを書いたかに関わらず、すべての文書で `final` です。文書は実行の出力であり、下書きではありません。文書を書いたジェネレータは narrative CIF に記録されます ([Provenance](#provenance) 参照)。FHIR で印が付くのは、言語モデルが本文を書いた `DocumentReference` だけです (`meta.tag`、system `urn:clinosim:narrative-generator`、code `llm-<provider>`)。

**空 stub は emit されない。** Stage 2 が実行されなかった / `narrate`
がスキップされた / 文書 stub のテキストが空の場合、DocumentReference
は生成されない。これは FHIR R4 profile 期待に合致 (空 `data` の
attachment はセマンティクス上無意味)。

**Reference integrity.** 各 `subject` / `encounter` / `author` /
`context.related[*]` reference は同じ Bulk Data エクスポート内に存在
するリソースに解決。`export-fhir` Stage 3 は対応する NDJSON ファイル
に現れない Patient や Encounter を指す DocumentReference を emit
しない。

---

## Workflow

### 3 ステージ

```
clinosim simulate   →   cif/structural/patients/*.json       (Stage 1)
clinosim narrate    →   cif/narratives/<ver>/documents/*.json (Stage 2)
clinosim export-fhir →  fhir_r4/*.ndjson (DocumentReference.ndjson 含む)  (Stage 3)
```

オプションの完全な一覧は [CLI リファレンス](reference/cli.ja.md) 参照。

### テンプレートモード (LLM なし)

```bash
clinosim narrate --cif-dir ./output/cif --version-id template_v1
```

テンプレートモードは決定的な Python フォールバックを使用し LLM を
呼び出さない。用途:
- LLM 呼び出しが禁止された CI パイプライン
- 再現性テスト
- narrative CIF → FHIR DocumentReference パスの smoke test
- 高価な LLM 実行前のベースライン文書数確立

### ローカル Ollama モード

```bash
ollama pull llama3.1:8b
clinosim narrate --cif-dir ./output/cif \
    --provider ollama --llm-config clinosim/config/llm_service.yaml \
    --version-id ollama_en_v1
```

### AWS Bedrock (EC2)

EC2 + IAM の完全セットアップは
[bedrock_setup.ja.md](bedrock_setup.ja.md) 参照。

```bash
clinosim narrate --cif-dir ./cif \
    --provider bedrock --llm-config clinosim/config/llm_service.bedrock.yaml \
    --version-id bedrock_sonnet_en_v1
```

### サブセットのみ生成

```bash
# 退院・死亡・手術の文書のみ
# (値は registry の type_key 名)
clinosim narrate --cif-dir ./output/cif \
    --tasks discharge_summary,death_discharge_summary,death_certificate,operative_note
```

### 同一 structural CIF から複数 narrative version

```bash
clinosim narrate --cif-dir ./cif --version-id template_v1
clinosim narrate --cif-dir ./cif --version-id ollama_en_v1 --provider ollama --llm-config clinosim/config/llm_service.yaml
clinosim narrate --cif-dir ./cif --version-id bedrock_en_v1 --provider bedrock --llm-config clinosim/config/llm_service.bedrock.yaml

# version ごとに FHIR をエクスポート
clinosim export-fhir --cif-dir ./cif --narrative-version template_v1 -o ./fhir_template
clinosim export-fhir --cif-dir ./cif --narrative-version ollama_en_v1 -o ./fhir_ollama
clinosim export-fhir --cif-dir ./cif --narrative-version bedrock_en_v1 -o ./fhir_bedrock
```

version-id 文字列は呼び出し側が任意に選択できます。共有する narrative bundle では、
次の convention を推奨:

- **template bundle**: `cif/narratives/template/`、`current_version.txt = "template"`。
- **llm-polished bundle**: `cif/narratives/{template,llm-polished}/`
  (両者存在)、`current_version.txt = "llm-polished"`。

ローカル実行では任意のラベルを使える。

---

## Prompts

プロンプトテンプレートは
`clinosim/modules/llm_service/prompts/<language>/<task_type>.yaml`
に配置。各言語ディレクトリには narrative パイプラインの 2 つのプロンプト
`narrative_seed.yaml` (1 section) と `narrative_seed_bundle.yaml`
(ランタイムの multi-document bundle 経路) がある。削除した
`LLMService.generate` 経路の文書別プロンプトは削除した (Issue #2556):

```
clinosim/modules/llm_service/prompts/
├── en/
│   ├── narrative_seed.yaml             # 1 section
│   └── narrative_seed_bundle.yaml      # bundle 戦略 (multi-doc 呼び出し)
└── ja/                                 # 同じ 2 ファイル
```

各ファイルの構造:

```yaml
task_type: discharge_summary
version: 1                # テンプレート変更時に bump
max_tokens: 2000
temperature: 0.4
description: |            # 任意の人間可読目的
  FHIR DocumentReference with LOINC 18842-5 (Discharge summary note).
  Required by CMS §482.24 for every inpatient admission.

system: |                 # システムプロンプト (自然言語、${...} 可)
  You are an attending physician writing a comprehensive discharge summary ...

user_template: |          # ユーザープロンプト、${variable} プレースホルダ付き
  Patient: ${age}yo ${sex}
  Admission date: ${admission_date}
  Discharge date: ${discharge_date}
  ...
```

### 変数レンダリング

- `system` は `string.Template.safe_substitute()` でレンダリング —
  未知の `${...}` シーケンスはそのまま残り自然言語コンテンツを
  壊さない。
- `user_template` は `string.Template.substitute()` でレンダリング —
  欠けた変数は `KeyError` を発生させ、不正なプロンプトを出荷せず
  はっきり失敗。

### 変数フォーマット

プロンプトレジストリは substitution 前に変数を正規化:

| Python 型 | レンダリング形式 |
| --- | --- |
| `str` | そのまま |
| `int` / `float` | `str(value)` |
| `None` | 空文字列 |
| `list[str]` (非空) | 改行結合の bullet リスト (`- item`) |
| `list[str]` (空) | `(none)` |
| `list[dict]` | 再帰的に文字列化 |
| `dict` | `key: value` を 1 行ずつ |

つまり discharge summary プロンプトが
`"discharge_medications": ["Amoxicillin 500mg PO BID x 7 days"]` を
渡せば、テンプレートは自動的に bullet リストとしてレンダリングする。

### プロンプト変数

各プロンプトが参照する変数は `apply_replacement_strategy`
(`clinosim/modules/document/narrative/replacement_strategy.py`) が渡す。
タスク別の変数リストは存在しない。文書ごとの臨床内容は、テンプレート
セクションと `_build_extra_context`
(`narrative/_extra_context_builder.py`) から組み立てた JSON ブロックの
中で LLM に渡る。

**narrative_seed** (1 セクション、`template_seed` strategy):
`section, template_text, severity, day_index, context_json_block`

**narrative_seed_bundle** (1 文書の `llm_enabled_sections` 全体、
`template_seed_bundle` strategy):
`document_type, target_language, severity, day_index,
sections_json_block, context_json_block, output_schema_block`

文書種別ごとの指示は bundle プロンプトの `system:` テキスト内に、
文書種別ごと 1 つの `### <type_key>` ブロック (例: `### admission_hp`、
`### referral_note`) として置かれている。

### プロンプト編集

プロンプトテンプレートを改善するとき:

1. **`version:` フィールドを bump。** version 番号は各生成文書
   (`ClinicalDocument.prompt_version`) に記録され、どの version が
   各 note を生成したかを監査可能。
2. **変数名変更禁止** — `replacement_strategy.py` が渡す変数 dict も
   同時に更新すること。テンプレートがコードの提供しない変数を参照
   すると registry が `KeyError` を発生させる。
3. **LLM token を消費せずレンダリング検証するためテンプレートモード
   で先にテスト**:
   ```bash
   clinosim narrate --cif-dir ./output/cif --version-id prompt_v2_test
   ```

---

## Provenance

各文書は `cif/narratives/<version>/documents/<encounter id>/` 配下の 1 つの JSON ファイルです:

```json
{
  "document_id": "doc-ENC-POP-000025-087391078665-01",
  "encounter_id": "ENC-POP-000025-087391078665",
  "narrative": {
    "text": "",
    "sections": {"subjective": "...", "objective": "...", "assessment": "...", "plan": "..."},
    "generator": "template",
    "generator_metadata": {"generator": "template", "lang": "en"},
    "generated_at": "2026-01-20T10:25:00Z",
    "facts_used": ["ctx.patient.demographics", "ctx.encounter.chief_complaint", "..."]
  }
}
```

- **`narrative.generator`** はテキストがどう生成されたかを示します:
  - `"template"`: 決定的テンプレート (テンプレートモード、または LLM がセクションを書かない文書種別)
  - `"llm"`: `llm_enabled_sections` のセクションを、テンプレート文と記録の事実から LLM が書いた
  - `"template_fallback"`: LLM に依頼したが失敗した (または LLM サービス未設定) ため、テンプレート文のまま
- **`facts_used`** はテンプレートがテキストのために読んだ記録のフィールドの一覧です。

narrative version の `manifest.json` は実行を集約します:

```json
{
  "version_id": "template",
  "generator": "template",
  "generator_config": {},
  "generated_at": "2026-12-18T06:28:40.293826Z",
  "encounter_count": 47,
  "document_count": 66,
  "document_counts_by_type": {"outpatient_soap": 45, "admission_hp": 1, "progress_note": 4},
  "doc_types_enabled": ["admission_hp", "progress_note", "outpatient_soap"],
  "languages_used": ["en"],
  "llm_cost_report": {},
  "patient_filter": "",
  "partial": false
}
```

LLM 実行では `llm_cost_report` に LLM サービスの呼び出し数とトークン数 (`total_calls`、`total_input_tokens`、`total_output_tokens`、`fallback_count`、`cache_hit_count`、`cache_stats`) と、ジェネレータのカウンタ `generator_llm_docs`、`generator_fallback_docs`、`generator_fallback_reasons` (抽出した少数の理由) が入ります。LLM が一度も応答しなかった実行は、`generator_fallback_docs` が対象文書数と等しいことで分かります。`partial` は `--patient-filter` で絞った実行で true になります。

---

## 新規文書種別の追加

実測した例で、手順を飛ばしたときに落ちるテストを付けたファイル一覧は recipe [`docs/recipes/document-type.ja.md`](recipes/document-type.ja.md) にあります。以下の手順は format と planner を説明します。

**スコープ注記:** エンカウンター当たりの生成数が多い文書 (例:
Consultation Note、シフト別追加 note) を追加する際は、スコープ判断
を先に確認 — エンカウンター当たり文書数を 5–10× に増やし FHIR export
を大幅に肥大化させ得るため。

1. **LOINC コードを選択**
   [Regenstrief LOINC browser](https://loinc.org/) から選び、少なく
   とも `en` フィールドとともに `clinosim/codes/data/loinc.yaml` に
   追加:
   ```yaml
   11488-4:
     en: Consultation note
     ja: 診療依頼書
   ```

2. **文書種別を enum に追加** — 2 つの enum は一致していなければならず、
   一致しないと import が失敗する ("DocumentType ↔ LLMTaskType drift"):
   - `clinosim/types/document.py` の `DocumentType`:
     ```python
     class DocumentType(StrEnum):
         ...
         CONSULTATION_NOTE = "consultation_note"  # LOINC 11488-4
     ```
   - `clinosim/modules/llm_service/engine.py` の `LLMTaskType` に同じ値を追加
     し、`clinosim/modules/llm_service/reference_data/task_categories.yaml`
     に行 `consultation_note: narrative` を追加する (`TASK_CATEGORY` はこの
     yaml から構築され、行が無いと `ImportError`)。

   `task_loincs.yaml` には文書種別を**追加しない**: `DOCUMENT_LOINC` は全文書
   種別のコードを `document_type_specs.yaml` (手順 3) から取り、
   `task_loincs.yaml` に重複があると `document_loinc_table()` が
   (初回使用時に) `ImportError` を送出する。

3. **`DocumentTypeSpec` を登録** — 一致していなければならない 2 か所
   (`_validate_document_type_specs` が "document_type_specs.yaml ↔
   SUPPORTED_DOCUMENT_TYPES drift" の `ValueError` を送出する):
   - `clinosim/modules/document/narrative/registry.py` の
     `SUPPORTED_DOCUMENT_TYPES` に `DocumentType.CONSULTATION_NOTE` を追加
     (enum から導出されない Python の frozenset)
   - `clinosim/modules/document/reference_data/document_type_specs.yaml`
     にエントリを追加:
     ```yaml
     consultation_note:
       loinc_code: "11488-4"
       format_type: composition            # または `free_text`
       countries_supported: [us, jp]
       encounter_types_supported: [inpatient]
       generation_frequency: admission_once  # GENERATION_FREQUENCIES の値
       composition_sections:               # `format_type: composition` 時のみ
         - reason_for_consult
         - findings
         - recommendation
       stage2_strategy: template_seed_bundle
       llm_enabled_sections: [recommendation]
     ```
   `format_type: composition` は named `section[]` 付き
   `Composition` を emit、`free_text` は本文全体を
   `content.attachment.data` に収めた `DocumentReference` を emit。
   composition の文書種別では FHIR ビルダー側の編集は不要だった (上記の手順
   だけを加えた試験用の種別が、手順 4 のカタログのタイトル付きセクションを持つ
   `Composition` として出力された)。

4. **新しいセクション slug を全て登録** —
   `clinosim/modules/document/reference_data/section_catalog.yaml`
   (`title.en`、`title.ja`、セクションの `loinc`。そのセクションを意味する
   LOINC セクションコードが無ければ `""`)。`composition_sections` のエントリに
   行が無いと、カタログのロードが "slug(s) authored in
   document_type_specs.yaml are missing from the catalog" で失敗する。意味が
   合う既存 slug があれば再利用する。

5. **planner を選ぶ** — `generation_frequency` が、エンカウンターに何件の
   文書をいつ作成するかを決める planner を選ぶ
   (`clinosim/modules/document/engine.py` の `_PLANNERS`)。既存の値
   (`admission_once`、`daily`、`daily_3shift`、`discharge_once`、
   `encounter_once` など。全一覧は `registry.py` の
   `GENERATION_FREQUENCIES`) を使う。まだ無い頻度は core ファイルを 3 か所
   編集する: `engine.py` の `_plan_<name>` 関数と `_PLANNERS` エントリ、
   `GENERATION_FREQUENCIES` への名前追加。
   `tests/unit/modules/document/test_document_planners_2532.py` が両者の一致を
   保つ。なお `per_encounter` は頻度ではない。

6. **bundle プロンプトに LLM 指示を追加** — 文書種別ごとの
   プロンプトファイルは存在しない (Issue #2556 で削除)。
   `clinosim/modules/llm_service/prompts/<lang>/narrative_seed_bundle.yaml`
   (`en/` と `ja/` の両方) の `system:` テキストに
   `### consultation_note` ブロックを追加し、`llm_enabled_sections` に
   挙げた各セクションの書き方を記述して、ファイルの `version:` を
   bump する。`llm_enabled_sections` に無いセクションはテンプレート
   テキストのまま残る。

7. **テンプレート本文を実装**
   - `format_type: composition`: `composition_sections` の各エントリに
     つき 1 つ、`@section("<name>")` を付けた関数 (`document_type=` で 1
     文書種別に限定) を
     `clinosim/modules/document/narrative/renderers/section_builders/` 配下の
     モジュールに書く。関数は `(generator, ctx)` を受け取り `(text, facts)`
     (セクション本文と使用した fact のリスト、型 `SectionBuilder`) を返す。
     registry (`section_builders/_registry.py`) がそのパッケージの
     アンダースコアで始まらない全モジュールを import し、
     `render_composition_sections` がセクション名で引くため、編集すべき
     dispatcher は無い。builder の無いセクション名はエラーにならず、汎用の
     fallback 文 (`fallback.generic_fallback`、英語では "No special findings")
     になる。新しい種別は builder ができるまでこれが出力される。
   - `format_type: free_text`: registry は無い。
     `TemplateNarrativeGenerator._render_free_text`
     (`clinosim/modules/document/narrative/template_generator.py`) が文書種別
     ごとに専用 renderer (`renderers/` 配下の `nursing_shift_note`、
     `ed_triage_note`) へ分岐し、**それ以外の全種別は progress note の renderer
     に落ちる**。progress note のように読めてはならない新しい free-text 種別は、
     `renderers/` に renderer モジュールを追加し `_render_free_text` に分岐を
     追加する必要がある — この core ファイルの編集になる。

8. **単体テスト追加** —
   `tests/unit/modules/document/narrative/` (per-section builder テスト) と
   `tests/unit/modules/llm_service/test_clinical_documents.py` (end-to-end emit)。

9. **このドキュメント** (`docs/clinical_documents.ja.md`) と
   `README.ja.md`、EN sibling を更新。

---

## 新規言語の追加

1. 臨床文書が使用する各 LOINC コードが新言語の display translation
   を `clinosim/codes/data/loinc.yaml` 内に持つことを確認:
   ```yaml
   18842-5:
     en: Discharge summary note
     ja: 退院時サマリー
     de: Arztbrief / Entlassungsbrief
   ```

2. `clinosim/modules/llm_service/prompts/<lang>/` を作成し、2 つの
   narrative プロンプト `narrative_seed.yaml` と
   `narrative_seed_bundle.yaml` の翻訳を置く。対象言語のネイティブ
   スピーカーの臨床医が各テンプレートを review すべき。

3. `clinosim narrate --cif-dir <cif> --country <XX>` で新規プロンプトをテスト。
   `narrate` に `--language` フラグは無い: 文書言語は国 (`--country`、
   省略時は `cif/metadata.json` から自動検出) に従う。

4. プロンプトレジストリは特定プロンプトファイルが欠けている場合
   自動的に英語にフォールバックするので、部分翻訳は安全。

---

## 関連

- [README.md](../README.ja.md) — メインユーザガイド
- [bedrock_setup.ja.md](bedrock_setup.ja.md) — EC2 + AWS Bedrock
  デプロイ
- [architecture-notes.ja.md](architecture/architecture-notes.ja.md) —
  臨床文書のアーキテクチャ判断 (AD-36〜AD-41)
- `clinosim/modules/llm_service/README.ja.md` — LLM サービスモジュール
  リファレンス
- `clinosim/modules/output/README.ja.md` — 出力アダプタモジュール
  リファレンス
