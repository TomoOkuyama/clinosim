"""An LLM-written document says so in FHIR, and the export names the narrative's provider (Issue #4807)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.modules.output.fhir_r4.documents.documents import (
    NARRATIVE_GENERATOR_TAG_SYSTEM,
    narrative_generator_meta,
)
from clinosim.modules.output.fhir_r4.lib.generator_metadata import write_generator_metadata

pytestmark = pytest.mark.unit


def test_an_llm_document_carries_the_provider_tag() -> None:
    narrative = {"generator": "llm-ollama", "generator_metadata": {"generator": "llm"}}
    assert narrative_generator_meta(narrative) == {
        "tag": [{"system": NARRATIVE_GENERATOR_TAG_SYSTEM, "code": "llm-ollama"}]
    }


@pytest.mark.parametrize(
    "narrative",
    [
        {"generator": "template", "generator_metadata": {}},
        {"generator": "llm-ollama", "generator_metadata": {"generator": "template"}},
        {"generator": "llm-ollama", "generator_metadata": {"generator": "template_fallback"}},
    ],
)
def test_template_text_is_not_tagged(narrative: dict) -> None:
    assert narrative_generator_meta(narrative) is None


def test_the_sidecar_names_the_narrative_provider(tmp_path: Path) -> None:
    version = tmp_path / "cif" / "narratives" / "llm"
    version.mkdir(parents=True)
    manifest = {
        "generator": "llm-ollama",
        "generator_config": {"provider": "ollama", "mode": "full", "narrative_model_map": {"note": "m1"}},
    }
    (version / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    path = write_generator_metadata(str(tmp_path), str(tmp_path / "cif"), "US", "llm")
    assert path is not None
    assert json.loads(Path(path).read_text(encoding="utf-8"))["narrative"] == {
        "version": "llm",
        "generator": "llm-ollama",
        "provider": "ollama",
        "mode": "full",
        "models": {"note": "m1"},
    }
