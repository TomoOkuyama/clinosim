"""A generated dataset carries ``cif_schema_version`` and every consumer runs on it."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.types.output import CIF_SCHEMA_VERSION
from tests.integration._sr_helpers import DEFAULT_END

pytestmark = pytest.mark.integration


def _run_cli(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "clinosim.simulator.cli", *argv], capture_output=True, text=True)


def test_generated_dataset_has_the_version_and_the_exporters_and_narrate_run(tmp_path: Path) -> None:
    out = tmp_path / "out"
    r = _run_cli(
        "generate", "--country", "US", "--population", "40", "--seed", "42", "--format", "fhir-r4", "csv",
        "--end", DEFAULT_END, "--output", str(out),
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    cif_dir = out / "cif"
    meta = json.loads((cif_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["cif_schema_version"] == CIF_SCHEMA_VERSION
    assert isinstance(meta["cif_schema_version"], int)
    # The export steps of ``generate`` rewrote metadata.json; the key survived them.
    assert "cohort_summary" in meta and "used_codes_catalog" in meta
    # The exporters ran on it.
    assert list((out / "fhir_r4").glob("Patient.ndjson")) and (out / "fhir_r4" / "_generator_metadata.json").exists()
    assert list(out.rglob("*.csv"))
    gen = json.loads((out / "fhir_r4" / "_generator_metadata.json").read_text(encoding="utf-8"))
    assert json.dumps(gen).count("cif_schema_version") >= 1, "the sidecar forwards the metadata verbatim"

    r = _run_cli(
        "narrate", "--cif-dir", str(cif_dir), "--provider", "mock", "--version-id", "schema-version-test",
        "--country", "US", "--no-set-current",
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    assert (
        json.loads((cif_dir / "metadata.json").read_text(encoding="utf-8"))["cif_schema_version"] == CIF_SCHEMA_VERSION
    )
