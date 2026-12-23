"""AD-66 α-min-2c: byte-diff narrative regression suite.

For each canonical patient profile:
1. Subprocess-invoke `clinosim test-disease --patient-profile <id> --format cif -o <tmpdir>`
2. Walk cif/narratives/template/documents/**/*.json → build canonical dict
3. Load the per-document goldens `<profile>/template/<document_id>.json`
4. Assert the same set of documents with the same content; a missing, an
   extra or a changed document fails, and the failure names its file

β-JP-1 chain 1b T1 adds an llm-mock leg: for each profile with an
`<profile>/llm-mock/` golden directory, additionally run
`clinosim narrate --provider mock` over the structural CIF and byte-diff
against the llm-mock golden (MockProvider is deterministic + per-run reset,
walk order is deterministic → byte-stable).

Marker `regression` = opt-in. Default `pytest` run does not execute this
suite (subprocess latency + β-JP-1 LLM cost budget considerations).
"""

from __future__ import annotations

import difflib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from clinosim.simulator.cli_regenerate import TEMPLATE_VARIANT, collect_narrative_documents
from clinosim.simulator.golden_tokens import normalize
from tests.regression.conftest import FIXTURE_DIR, golden_document_files, llm_mock_profile_ids, profile_ids

#: Documents whose full diff is printed in a failure; the rest are only named.
_MAX_DIFFED_DOCUMENTS = 8

#: Narrative version directory written by `regenerate-goldens --provider mock`
#: (and mirrored here). Keep in sync with `_run_regenerate_goldens`.
LLM_MOCK_VERSION_ID = "llm-mock"


def _run_test_disease(profile_id: str, tmp_path: Path) -> None:
    """Subprocess-invoke the test-disease profile pipeline into tmp_path."""
    profile_path = FIXTURE_DIR / f"{profile_id}.yaml"
    assert profile_path.is_file(), f"missing profile YAML: {profile_path}"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "test-disease",
            "--patient-profile",
            str(profile_path),
            "--format",
            "cif",
            "-o",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"test-disease failed for {profile_id}:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )


def _dump(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)


def _assert_matches_golden(profile_id: str, variant: str, actual: dict[str, dict], regen_hint: str) -> None:
    """Assert the generated documents equal the per-document goldens of (profile, variant).

    Strict in three directions: a golden document that was not generated
    (missing), a generated document with no golden file (extra) and a document
    whose content differs all fail. Each failure names the golden file as
    ``<profile>/<variant>/<document_id>.json``.
    """
    expected = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in golden_document_files(profile_id, variant)}
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(k for k in expected.keys() & actual.keys() if expected[k] != actual[k])
    if not (missing or extra or changed):
        return

    def label(doc_id: str) -> str:
        return f"{profile_id}/{variant}/{doc_id}.json"

    lines = [
        f"Narrative regression for {profile_id} ({variant}): "
        f"{len(changed)} changed, {len(missing)} missing, {len(extra)} extra document(s).",
        f"If intentional, run `{regen_hint}` + commit.",
    ]
    lines += [f"  CHANGED  {label(k)}" for k in changed]
    lines += [f"  MISSING  {label(k)} (golden file exists, the run did not produce this document)" for k in missing]
    lines += [f"  EXTRA    {label(k)} (the run produced a document that has no golden file)" for k in extra]
    for doc_id in changed[:_MAX_DIFFED_DOCUMENTS]:
        lines += [
            "",
            *difflib.unified_diff(
                _dump(expected[doc_id]).splitlines(),
                _dump(actual[doc_id]).splitlines(),
                fromfile=label(doc_id),
                tofile=f"{doc_id}.actual",
                lineterm="",
                n=3,
            ),
        ]
    if len(changed) > _MAX_DIFFED_DOCUMENTS:
        lines += ["", f"(diff shown for the first {_MAX_DIFFED_DOCUMENTS} of {len(changed)} changed documents)"]
    pytest.fail("\n".join(lines))


@pytest.mark.regression
@pytest.mark.parametrize("profile_id", profile_ids())
def test_profile_narrative_byte_diff(profile_id: str, tmp_path: Path) -> None:
    """<profile>.yaml → generate → diff vs <profile>/template/<document_id>.json."""
    assert golden_document_files(profile_id, TEMPLATE_VARIANT), (
        f"missing goldens: no {profile_id}/{TEMPLATE_VARIANT}/<document_id>.json under {FIXTURE_DIR}. "
        f"Run `clinosim regenerate-goldens --profile {profile_id}` to bootstrap."
    )

    _run_test_disease(profile_id, tmp_path)

    narr_dir = tmp_path / "cif" / "narratives" / "template" / "documents"
    if not narr_dir.is_dir():
        pytest.fail(f"no narratives written for {profile_id} (expected {narr_dir})")

    _assert_matches_golden(
        profile_id,
        TEMPLATE_VARIANT,
        normalize(collect_narrative_documents(narr_dir)),
        regen_hint=f"clinosim regenerate-goldens --profile {profile_id}",
    )


@pytest.mark.regression
@pytest.mark.parametrize("profile_id", llm_mock_profile_ids())
def test_profile_narrative_llm_mock_byte_diff(profile_id: str, tmp_path: Path) -> None:
    """<profile>.yaml → generate → narrate --provider mock → diff vs <profile>/llm-mock/<document_id>.json."""
    assert golden_document_files(profile_id, LLM_MOCK_VERSION_ID), f"missing llm-mock goldens of {profile_id}"

    _run_test_disease(profile_id, tmp_path)

    # Mirror `regenerate-goldens --provider mock`: narrate the structural CIF
    # with the deterministic MockProvider under the llm-mock version id.
    profile = yaml.safe_load((FIXTURE_DIR / f"{profile_id}.yaml").read_text())
    cif_dir = tmp_path / "cif"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "narrate",
            "--cif-dir",
            str(cif_dir),
            "--provider",
            "mock",
            "--country",
            str(profile.get("country", "US")),
            "--seed",
            str(profile.get("random_seed", 42)),
            "--version-id",
            LLM_MOCK_VERSION_ID,
            "--no-set-current",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"narrate --provider mock failed for {profile_id}:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )

    narr_dir = cif_dir / "narratives" / LLM_MOCK_VERSION_ID / "documents"
    if not narr_dir.is_dir():
        pytest.fail(f"no llm-mock narratives written for {profile_id} (expected {narr_dir})")

    _assert_matches_golden(
        profile_id,
        LLM_MOCK_VERSION_ID,
        normalize(collect_narrative_documents(narr_dir)),
        regen_hint=f"clinosim regenerate-goldens --profile {profile_id} --provider mock",
    )
