"""Issue #3982: the per-document golden comparison stays strict and names the document.

Fast tests (no subprocess) on `_assert_matches_golden`: a missing, an extra and
a changed document each fail, the failure names the golden file
`<profile>/<variant>/<document_id>.json` and prints the regeneration command,
and an identical set passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.regression import conftest, test_narrative_profiles
from tests.regression.test_narrative_profiles import _assert_matches_golden

HINT = "clinosim regenerate-goldens --profile prof"


@pytest.fixture()
def golden_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(conftest, "FIXTURE_DIR", tmp_path)
    monkeypatch.setattr(test_narrative_profiles, "FIXTURE_DIR", tmp_path)
    variant_dir = tmp_path / "prof" / "template"
    variant_dir.mkdir(parents=True)
    for doc_id, text in (("doc-a", "alpha"), ("doc-b", "beta")):
        (variant_dir / f"{doc_id}.json").write_text(json.dumps({"text": text}) + "\n")
    return variant_dir


@pytest.mark.regression
def test_identical_documents_pass(golden_dir: Path) -> None:
    _assert_matches_golden("prof", "template", {"doc-a": {"text": "alpha"}, "doc-b": {"text": "beta"}}, HINT)


@pytest.mark.regression
def test_changed_document_fails_naming_the_file(golden_dir: Path) -> None:
    with pytest.raises(pytest.fail.Exception) as exc:
        _assert_matches_golden("prof", "template", {"doc-a": {"text": "alpha"}, "doc-b": {"text": "BETA"}}, HINT)
    msg = str(exc.value)
    assert "CHANGED  prof/template/doc-b.json" in msg
    assert "doc-a.json" not in msg
    assert f"`{HINT}`" in msg
    assert '-  "text": "beta"' in msg and '+  "text": "BETA"' in msg


@pytest.mark.regression
def test_missing_document_fails_naming_the_file(golden_dir: Path) -> None:
    with pytest.raises(pytest.fail.Exception) as exc:
        _assert_matches_golden("prof", "template", {"doc-a": {"text": "alpha"}}, HINT)
    assert "MISSING  prof/template/doc-b.json" in str(exc.value)


@pytest.mark.regression
def test_extra_document_fails_naming_the_file(golden_dir: Path) -> None:
    actual = {"doc-a": {"text": "alpha"}, "doc-b": {"text": "beta"}, "doc-c": {"text": "gamma"}}
    with pytest.raises(pytest.fail.Exception) as exc:
        _assert_matches_golden("prof", "template", actual, HINT)
    assert "EXTRA    prof/template/doc-c.json" in str(exc.value)
