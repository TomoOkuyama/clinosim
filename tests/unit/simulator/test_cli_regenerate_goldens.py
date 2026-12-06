"""AD-66 α-min-2c T3: regenerate-goldens CLI unit tests.

Layout (Issue #3982): one file per document,
``<fixture_dir>/<profile>/<variant>/<document_id>.json``, ``<variant>`` being
``template`` or ``llm-<tag>``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from clinosim.simulator.cli_regenerate import collect_narrative_documents, write_variant_goldens


def _write_profile(fixture_dir: Path, name: str, data: dict) -> Path:
    yaml_path = fixture_dir / f"{name}.yaml"
    yaml_path.write_text(yaml.safe_dump(data))
    return yaml_path


def _env_with(fixture_dir: Path) -> dict[str, str]:
    return {**os.environ, "CLINOSIM_PATIENT_PROFILE_DIR": str(fixture_dir)}


def _document_files(variant_dir: Path) -> dict[str, bytes]:
    """{file name: bytes} of every document file of one profile/variant directory."""
    return {p.name: p.read_bytes() for p in sorted(variant_dir.glob("*.json"))}


def test_regenerate_goldens_help():
    """`clinosim regenerate-goldens --help` mentions --profile and --all."""
    result = subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "--profile" in result.stdout
    assert "--all" in result.stdout
    # β-JP-1 chain 1b T1: LLM golden support
    assert "--provider" in result.stdout
    assert "--llm-config" in result.stdout
    assert "--model-tag" in result.stdout


def test_regenerate_single_profile(tmp_path: Path):
    """--profile <name> writes one <name>/template/<document_id>.json per document."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    _write_profile(
        fixture_dir,
        "single_test",
        {
            "profile_id": "single_test",
            "disease_id": "bacterial_pneumonia",
            "country": "US",
            "severity": "moderate",
            "count": 1,
            "random_seed": 42,
        },
    )

    result = subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--profile", "single_test"],
        capture_output=True,
        text=True,
        check=False,
        env=_env_with(fixture_dir),
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"

    variant_dir = fixture_dir / "single_test" / "template"
    files = _document_files(variant_dir)
    assert files, "no per-document golden written"
    assert not (fixture_dir / "single_test.golden.json").exists(), "old single-file layout must not be written"
    for name, raw in files.items():
        assert name.startswith("doc-") and name.endswith(".json"), name
        payload = json.loads(raw)
        assert isinstance(payload, dict), "a document golden is one narrative dict"
        # canonical bytes: sorted keys, 2-space indent, non-ASCII kept, trailing newline
        assert raw.decode("utf-8") == json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def test_regenerate_all_profiles(tmp_path: Path):
    """--all iterates every YAML in the fixture dir."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    for name in ("all_test_a", "all_test_b"):
        _write_profile(
            fixture_dir,
            name,
            {
                "profile_id": name,
                "disease_id": "bacterial_pneumonia",
                "country": "US",
                "severity": "moderate",
                "count": 1,
                "random_seed": 42,
            },
        )

    result = subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--all"],
        capture_output=True,
        text=True,
        check=False,
        env=_env_with(fixture_dir),
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert _document_files(fixture_dir / "all_test_a" / "template")
    assert _document_files(fixture_dir / "all_test_b" / "template")


def test_profile_and_all_mutually_exclusive(tmp_path: Path):
    """--profile and --all are mutually exclusive."""
    result = subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--profile", "x", "--all"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "not allowed" in result.stderr.lower() or "argument" in result.stderr.lower()


def test_regenerate_is_idempotent(tmp_path: Path):
    """Running --profile twice yields byte-identical golden."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    _write_profile(
        fixture_dir,
        "idem_test",
        {
            "profile_id": "idem_test",
            "disease_id": "bacterial_pneumonia",
            "country": "US",
            "severity": "moderate",
            "count": 1,
            "random_seed": 42,
        },
    )
    env = _env_with(fixture_dir)

    subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--profile", "idem_test"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    first = _document_files(fixture_dir / "idem_test" / "template")

    subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--profile", "idem_test"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    second = _document_files(fixture_dir / "idem_test" / "template")

    assert first, "nothing written"
    assert first == second, "regenerate-goldens is not idempotent (byte-diff between two runs)"


# --- β-JP-1 chain 1b T1: --provider {template,mock,bedrock,ollama} ---


def test_regenerate_mock_provider_writes_llm_mock_golden(tmp_path: Path):
    """--provider mock writes <name>/llm-mock/<document_id>.json (template variant untouched)."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    _write_profile(
        fixture_dir,
        "mock_test",
        {
            "profile_id": "mock_test",
            "disease_id": "bacterial_pneumonia",
            "country": "US",
            "severity": "moderate",
            "count": 1,
            "random_seed": 42,
        },
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "regenerate-goldens",
            "--profile",
            "mock_test",
            "--provider",
            "mock",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env_with(fixture_dir),
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"

    files = _document_files(fixture_dir / "mock_test" / "llm-mock")
    assert files, "llm-mock per-document goldens not written"
    assert not (fixture_dir / "mock_test" / "template").exists(), "--provider mock must NOT touch the template variant"
    golden = {Path(name).stem: json.loads(raw) for name, raw in files.items()}
    # At least one template_seed doc must carry actual mock-LLM section text —
    # otherwise the narrate step silently ran template-only (PR-90 class).
    all_text = json.dumps(golden, ensure_ascii=False)
    assert "[Mock LLM response" in all_text, "mock provider output missing from golden"


def test_regenerate_mock_provider_model_tag_override(tmp_path: Path):
    """--model-tag TAG overrides the filename tag derived from the provider."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    _write_profile(
        fixture_dir,
        "tag_test",
        {
            "profile_id": "tag_test",
            "disease_id": "bacterial_pneumonia",
            "country": "US",
            "severity": "moderate",
            "count": 1,
            "random_seed": 42,
        },
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "regenerate-goldens",
            "--profile",
            "tag_test",
            "--provider",
            "mock",
            "--model-tag",
            "mymodel",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env_with(fixture_dir),
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert _document_files(fixture_dir / "tag_test" / "llm-mymodel")


def test_regenerate_template_rejects_llm_only_flags(tmp_path: Path):
    """--model-tag / --llm-config with --provider template = fail-loud (exit != 0)."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    for extra in (["--model-tag", "x"], ["--llm-config", "/tmp/nonexistent.yaml"]):
        result = subprocess.run(
            [sys.executable, "-m", "clinosim.simulator.cli", "regenerate-goldens", "--profile", "whatever", *extra],
            capture_output=True,
            text=True,
            check=False,
            env=_env_with(fixture_dir),
        )
        assert result.returncode != 0, f"expected rejection for {extra}"
        assert "provider" in result.stderr.lower()


def test_regenerate_rejects_patient_filter(tmp_path: Path):
    """T3: regenerate-goldens + --patient-filter = partial-golden hazard → exit 2."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "regenerate-goldens",
            "--profile",
            "whatever",
            "--patient-filter",
            "ENC-1",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env_with(fixture_dir),
    )
    assert result.returncode == 2
    assert "partial goldens" in result.stderr


def test_regenerate_mock_provider_is_idempotent(tmp_path: Path):
    """Two --provider mock runs yield byte-identical llm-mock goldens (AD-16)."""
    fixture_dir = tmp_path / "patient_profiles"
    fixture_dir.mkdir()
    _write_profile(
        fixture_dir,
        "mock_idem",
        {
            "profile_id": "mock_idem",
            "disease_id": "bacterial_pneumonia",
            "country": "US",
            "severity": "moderate",
            "count": 1,
            "random_seed": 42,
        },
    )
    env = _env_with(fixture_dir)
    cmd = [
        sys.executable,
        "-m",
        "clinosim.simulator.cli",
        "regenerate-goldens",
        "--profile",
        "mock_idem",
        "--provider",
        "mock",
    ]

    subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    first = _document_files(fixture_dir / "mock_idem" / "llm-mock")
    subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    second = _document_files(fixture_dir / "mock_idem" / "llm-mock")

    assert first, "nothing written"
    assert first == second, "mock llm golden is not byte-stable across two subprocess runs"


# --- Issue #3982: per-document layout, stale removal, partial regeneration ---


def test_write_variant_goldens_names_files_by_document_id_and_removes_stale(tmp_path: Path):
    """A document the run no longer produces loses its file; kept files keep their bytes."""
    variant_dir = tmp_path / "p" / "template"
    written, removed = write_variant_goldens(variant_dir, {"doc-b": {"x": 1}, "doc-a": {"y": "日本語"}})
    assert (written, removed) == (["doc-a.json", "doc-b.json"], [])
    assert sorted(p.name for p in variant_dir.iterdir()) == ["doc-a.json", "doc-b.json"]
    assert (variant_dir / "doc-a.json").read_text(encoding="utf-8") == '{\n  "y": "日本語"\n}\n'

    # a stray non-document file is not managed by the regeneration
    (variant_dir / "NOTES.txt").write_text("keep")
    written, removed = write_variant_goldens(variant_dir, {"doc-a": {"y": "日本語"}})
    assert written == ["doc-a.json"]
    assert removed == ["doc-b.json"]
    assert sorted(p.name for p in variant_dir.iterdir()) == ["NOTES.txt", "doc-a.json"]


def test_write_variant_goldens_leaves_other_variants_and_profiles_alone(tmp_path: Path):
    """A partial regeneration (one profile, one variant) touches only its own directory."""
    other_variant = tmp_path / "p" / "llm-mock"
    other_profile = tmp_path / "q" / "template"
    for d in (other_variant, other_profile):
        write_variant_goldens(d, {"doc-z": {"k": 0}})
    before = {d: _document_files(d) for d in (other_variant, other_profile)}
    write_variant_goldens(tmp_path / "p" / "template", {"doc-a": {"k": 1}})
    write_variant_goldens(tmp_path / "p" / "template", {"doc-b": {"k": 2}})
    assert {d: _document_files(d) for d in (other_variant, other_profile)} == before


def test_write_variant_goldens_refuses_an_empty_run_without_deleting(tmp_path: Path):
    """An empty result is a failed run, not 'remove every golden'."""
    variant_dir = tmp_path / "p" / "template"
    write_variant_goldens(variant_dir, {"doc-a": {"k": 1}})
    with pytest.raises(ValueError, match="no documents"):
        write_variant_goldens(variant_dir, {})
    assert list(_document_files(variant_dir)) == ["doc-a.json"]


def test_write_variant_goldens_rejects_unsafe_document_ids(tmp_path: Path):
    for bad in ("../x", "a/b", "", ".hidden", "a b"):
        with pytest.raises(ValueError, match="document id"):
            write_variant_goldens(tmp_path / "p" / "template", {bad: {"k": 1}})
    assert not (tmp_path / "p").exists()


def test_collect_narrative_documents_rejects_a_duplicate_document_id(tmp_path: Path):
    """Two encounter directories holding one document id would collapse into one golden."""
    for enc in ("ENC-1", "ENC-2"):
        (tmp_path / enc).mkdir()
        (tmp_path / enc / "doc-1.json").write_text("{}")
    with pytest.raises(ValueError, match="duplicate document id"):
        collect_narrative_documents(tmp_path)
