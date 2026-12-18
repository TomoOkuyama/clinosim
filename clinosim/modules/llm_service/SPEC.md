# llm_service — LLM Integration Service

## Purpose
The single gateway through which clinosim calls a large language model. Providers (Ollama, Amazon Bedrock, vLLM or any OpenAI-compatible server, a mock) are called only from here; no other module imports a provider SDK. The module owns the task inventory, the prompt files and their renderer, the on-disk response cache, the retry loop, token counters and the provider registry. It matters only when `clinosim narrate` writes the clinical documents with an LLM; the structured records are generated without it.

It does not decide what a document says and has no template fallback: the narrative pass ([`document/narrative`](../document/narrative/README.md)) builds the context, renders the prompt, and falls back to its own templates when `LLMService` raises.

## Inputs
- A YAML configuration file (`clinosim/config/llm_service.yaml`, `llm_service.bedrock.yaml`, `llm_service.sakura.yaml`, or any file passed with `clinosim narrate --llm-config`), parsed by `build_from_config_file`.
- For one call, `LLMService.complete_prompt(system, user, *, language, task_type, max_tokens=None, temperature=None)`: an already rendered system and user prompt.

## Outputs
- `LLMResponse`: `text`, `source` (`"llm"` or `"cache"`; `"none"` is the dataclass default and is never returned by a call), `model`, `provider`, `input_tokens`, `output_tokens`, `cache_hit`, `finish_reason` (the provider's stop reason, `"length"` when the output was truncated).
- `LLMService.cost_report()`: `total_calls`, `total_input_tokens`, `total_output_tokens`, `fallback_count`, `cache_hit_count`, `cache_stats` (the `PromptCache` counters, or `None`). `fallback_count` stays 0: this service does not fall back; the narrative generator counts its own fallbacks.

## Dependencies
- No other `clinosim.modules.*` is imported at import time, except `clinosim.types.document.DocumentType` (for the task coverage check). `document_loinc_table()` imports `clinosim.modules.document` inside the function, because that package imports this one. It also uses `clinosim.datafiles` (validated YAML loading), `clinosim.codes` (the LOINC lookup), `httpx` (Ollama, vLLM) and `boto3` (Bedrock) lazily, each only when its provider is used.

## Internal Design

```
modules/llm_service/
├── SPEC.md / SPEC.ja.md
├── __init__.py                       ← public surface (17 names in __all__)
├── engine.py                         ← LLMService, LLMResponse, LLMCompletionError, task enums, task metadata
├── factory.py                        ← build_from_config, build_from_config_file
├── prompt_registry.py                ← PromptRegistry, PromptSpec
├── cache.py                          ← PromptCache
├── prompts/{en,ja}/                  ← narrative_seed.yaml, narrative_seed_bundle.yaml
├── reference_data/
│   ├── task_categories.yaml          ← task type to judgment / narrative
│   └── task_loincs.yaml              ← LOINC of tasks outside the document pipeline
└── providers/                        ← base (protocol, ProviderResponse), ollama, bedrock, vllm, mock
```

---

## Confirmed Specifications

### 1. Call path (`complete_prompt`)

1. The provider is chosen by the category of `task_type` (`TASK_CATEGORY`): judgment tasks use the `judgment` section's provider, narrative tasks the `narrative` section's. If that provider is `None`, `LLMCompletionError` is raised.
2. The model is `model_map["medium"]` of the same section, else `model_map["small"]`, else the empty string (the provider then uses its own default model). The tier names `small` and `large` are not selected by any call.
3. `max_tokens` defaults to 1500 and `temperature` to 0.4 when the caller passes none. The narrative pass passes the values of the prompt file. `language` is accepted for the signature and not used.
4. If a `PromptCache` is attached and holds an entry for `(system, user, model)`, it is returned with `source="cache"` and `cache_hit_count` is incremented; no provider call is made.
5. Otherwise the provider is called up to `retry_attempts` times (default 3). After a failed attempt that is not the last, the service sleeps `retry_backoff_seconds * (attempt + 1)` seconds (a linear back-off; default 1.0). Any exception is retried; there is no distinction between timeout, rate limit or parse errors. On success the token counters are increased, the response is stored in the cache, and an `LLMResponse` with `source="llm"` is returned.
6. When all attempts fail, `LLMCompletionError` is raised with the last error text. There is no template fallback in this service.

The `mode` attribute (`llm`, `template`, `none`) is stored and written to the narrative manifest; `complete_prompt` does not read it. The template/none behaviour is chosen by the caller: `clinosim narrate --provider template` (the default) never builds an `LLMService`. In a configuration section, `mode` of `template` or `none` makes `build_from_config` build no provider for that section.

### 2. Task inventory

`LLMTaskType` has 24 values: 4 judgment tasks (`diagnostic_reasoning`, `treatment_decision`, `clinical_judgment`, `consistency_review`) and 20 narrative tasks (`chief_complaint`, `admission_hp`, `progress_note`, `discharge_summary`, `death_summary`, `operative_note`, `procedure_note`, `admission_nursing_assessment`, `nursing_shift_note`, `nursing_discharge_summary`, `outpatient_soap`, `ed_note`, `ed_triage_note`, `admission_care_plan`, `nutrition_care_plan`, `rehabilitation_plan`, `referral_note`, `health_checkup_report`, `death_certificate`, `death_discharge_summary`). No code calls the LLM for a judgment task: the call sites are the narrative strategies, and the judgment tasks have no prompt file.

`TASK_CATEGORY` is read from `reference_data/task_categories.yaml`. Import fails (`ImportError`) if a task has no row or the file names an unknown task. `_validate_document_task_sync()` also fails the import if a `clinosim.types.document.DocumentType` value has no narrative task; the reverse is allowed (`death_summary`, `operative_note`, `procedure_note` and `chief_complaint` are tasks that are not document types).

`DOCUMENT_LOINC` (`document_loinc_table()`, built on first use) maps each document-producing task to its LOINC code. The code of a document type comes from the document module's `document_type_specs.yaml`; `reference_data/task_loincs.yaml` adds only the tasks outside the document pipeline (today `death_summary`, `47046-8`). A task named in both files raises `ImportError`; each code in `task_loincs.yaml` must be registered in `clinosim/codes`. `document_task_loinc(task_type)` returns the code or `None`.

### 3. Prompt files (`PromptRegistry`, `PromptSpec`)

A prompt is `prompts/<language>/<task>.yaml` with the keys `task_type`, `version` (default 1), `system`, `user_template`, `max_tokens` (default 1500), `temperature` (default 0.4) and `description`. `PromptRegistry.get(task, language)` loads it lazily and caches it; if the language folder has no such file it falls back to `en`, and raises `FileNotFoundError` if neither exists. A folder other than the packaged one can be set with `prompts.registry_path` in the configuration.

`PromptSpec.render(variables)` returns `(system, user)` using `string.Template` (`${name}`): the user template with `substitute` (a missing variable raises `KeyError`), the system text with `safe_substitute`. Values are turned into strings: a list becomes `- item` lines (`(none)` when empty), a dict `key: value` lines, `None` the empty string.

Shipped prompts, written in the language they produce (an English prompt for English documents, a Japanese prompt for Japanese ones): `narrative_seed` (one section of a document; version 3, 1500 tokens, temperature 0.1; used as the per-section fallback) and `narrative_seed_bundle` (all sections of one document as a JSON object; 8000 tokens, temperature 0.1; version 24 in `en`, 25 in `ja`). Their wording and how the narrative pass uses them are described in [`narrative-and-document-generation-spec.md`](../../../docs/design-guides/narrative-and-document-generation-spec.md).

### 4. Response cache (`PromptCache`)

A content-addressed disk cache. The key is `sha256` over the system prompt, the user prompt and the model (with separators); the task type and the temperature are not part of it, so it hits only on a byte-identical prompt to the same model. An entry is one JSON file `<directory>/<first two hex digits>/<sha256>.json` with the text, token counts, model, latency and metadata (including `finish_reason`). Writes are atomic (a temporary file, then `os.replace`) and the counters (`hits`, `misses`, `writes`) are guarded by a lock, so one cache can be shared by several narrate worker threads. A missing or unreadable file counts as a miss. `max_entries` is stored but no entry is ever evicted.

### 5. Configuration (`build_from_config`)

Top-level sections and the keys that are read:

- `narrative` and `judgment`: `provider` (a registry key), `mode`, `model_map` (`small` / `medium` / `large`), and a sub-block named like the provider with that provider's settings. `retry_attempts` (default 3) and `retry_backoff_seconds` (default 1.0) are read from the `narrative` section only and apply to both. The service's `mode` is the narrative section's, else the judgment section's, else `template`.
- `cache`: `enabled` (default true), `directory` or `cache_dir`, `max_entries` (default 100000). An enabled cache without a directory logs a warning and is not created.
- `prompts.registry_path`.

Keys that appear in the shipped files but are not read by the code: `timeout_seconds` (the Ollama provider has a fixed 180 s timeout, vLLM reads its own `timeout_seconds` from its sub-block, Bedrock has none), `max_tokens_per_run` and `fallback_on_budget_exceeded` (there is no token budget). `LLMServiceConfig` in `clinosim/types/config.py` is not what the service is built from; the one field of it that is read is `llm.judgment.mode`, copied into the output metadata.

Shipped files: `llm_service.yaml` (Ollama on the local machine, model `llama3.1:8b`, cache `./.llm_cache/local`, `max_entries` 5000), `llm_service.bedrock.yaml` (Amazon Bedrock, region `us-east-1`, Claude models by tier, cache `./.llm_cache/bedrock`), `llm_service.sakura.yaml` (an Ollama server with `qwen3:32b-q4_K_M` and `think: false`, cache `./.llm_cache/sakura`). The Bedrock and Sakura files also set `judgment: {mode: template, provider: ""}`.

`clinosim narrate --provider {bedrock,ollama,vllm,openai_compatible,mock,template}`: `template` is the default and uses no LLM. For an LLM provider, `--llm-config` names the file; without it, `bedrock` reads `llm_service.bedrock.yaml`, `mock` builds an in-code `MockProvider`, and every other provider name reads `llm_service.yaml` (so `vllm` and `openai_compatible` need `--llm-config` with a `vllm` or `openai_compatible` section).

### 6. Providers

Every provider implements the `LLMProvider` protocol: `complete(prompt, model=None, max_tokens=1000, system_prompt="", temperature=0.4, stop_sequences=None) -> ProviderResponse` (`text`, `input_tokens`, `output_tokens`, `model`, `latency_ms`, `metadata`) and `health_check()`. The registry (`providers.build_provider`, extended with `register_provider`) holds these keys:

| Key | Class | Settings read from the sub-block |
|---|---|---|
| `local`, `ollama` | `OllamaProvider` | `endpoint` (default `http://localhost:11434`), `model` (default `llama3.1:8b`), `think` (sent only when set). Calls `/api/generate`. |
| `bedrock` | `BedrockProvider` | `region` (default `us-east-1`), `profile`, `model_id`, `inference_profile_arn` (overrides the model when set). Uses the Converse API through boto3. |
| `vllm`, `openai_compatible` | `VLLMProvider` | `endpoint` (default `http://localhost:8000`), `model`, `enable_thinking`, `seed`, `timeout_seconds` (default 300), `response_format`. Calls `/v1/chat/completions`. |
| `mock` | `MockProvider` | none. Returns a canned text (a JSON object of placeholder sections when the prompt asks for a bundle) and counts calls. |

Each provider reports truncation as `metadata["finish_reason"] == "length"` (Ollama `done_reason`, Bedrock `max_tokens`, vLLM `finish_reason`). The bundle strategy uses it to retry once with a larger `max_tokens`. There is no Anthropic-direct provider; one can be added with `register_provider`.

## Not implemented

Earlier drafts of this specification described a larger service. None of the following exists in the code:

- `LLMRequest`, `ClinicalEventData`, `PatientSummary`, `llm_service.request()` and `generate()`; modules never pass structured events to this service, and it never builds prompts from them;
- a model tier chosen per task in the prompt file (`model_tier`), prompt formatters, event-data schemas and response parsers;
- the scenario-generalising `NarrativeCache` with `CachedNarrative.adapt`, `CostTracker`, a token budget with a fallback to templates, and `LLMHealthReport`;
- exponential back-off, separate handling of timeout / rate-limit / parse errors, and structured-only degradation inside the service;
- the EC2 Bedrock gateway, `AnthropicDirectProvider`, `OpenAICompatibleProvider` as a separate class and the `create_provider` factory;
- judgment-task prompts and callers (diagnostic reasoning, treatment decision, clinical judgment, consistency review).

## Design Notes
- This module is the only place where LLM calls happen ; provider SDKs are imported lazily so a run without an LLM does not need `boto3` or `httpx`.
- Prompts are YAML files, so prompt wording changes without code changes; the prompt language matches the language of the text to be generated.
- Retry, cache and token accounting live here; the content-level fallback (a template when the LLM fails) stays with the caller, so the service never hides a failure.
- Re-running `clinosim narrate` after a failure does not pay twice for prompts that already succeeded, because identical prompts hit the cache.
