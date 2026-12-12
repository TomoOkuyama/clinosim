"""LLM service module: the single gateway for all calls to a large language model. Every other module
imports from this package and never calls a provider SDK (Ollama, Bedrock, Anthropic) directly. It
matters only when narratives are written by an LLM.

All LLM calls go through this module, and the judgment and narrative tasks use independently
configured providers (AD-11, AD-24).

Public API surface. All other modules import from
this package root; provider SDKs (Ollama / Bedrock / Anthropic) are never
called directly by any other module.
"""

from clinosim.modules.llm_service.cache import PromptCache
from clinosim.modules.llm_service.engine import (
    TASK_CATEGORY,
    LLMCompletionError,
    LLMResponse,
    LLMService,
    LLMTaskCategory,
    LLMTaskType,
    document_loinc_table,
    document_task_loinc,
)
from clinosim.modules.llm_service.factory import build_from_config, build_from_config_file
from clinosim.modules.llm_service.prompt_registry import PromptRegistry, PromptSpec
from clinosim.modules.llm_service.providers import (
    LLMProvider,
    MockProvider,
    ProviderResponse,
)

__all__ = [
    "LLMService",
    "LLMTaskType",
    "LLMTaskCategory",
    "LLMResponse",
    "LLMCompletionError",
    "TASK_CATEGORY",
    "DOCUMENT_LOINC",
    "document_loinc_table",
    "document_task_loinc",
    "build_from_config",
    "build_from_config_file",
    "LLMProvider",
    "ProviderResponse",
    "MockProvider",
    "PromptRegistry",
    "PromptSpec",
    "PromptCache",
]


def __getattr__(name: str) -> object:
    """``DOCUMENT_LOINC`` is built on first use (the document package imports this one)."""
    if name == "DOCUMENT_LOINC":
        return document_loinc_table()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
