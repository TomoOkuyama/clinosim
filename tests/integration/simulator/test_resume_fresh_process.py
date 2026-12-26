"""A resume in a new process writes the same kinds of resources as one in the process of the first run.

The in-process equivalence tests cannot see what a fresh interpreter lacks (the first run registers the built-in
enrichers in its own process), so this test runs the first run and the resume as separate commands.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

FIRST_END, RESUME_END = "2025-02-28", "2025-03-31"
REPO = Path(__file__).resolve().parents[3]


def _simulate(*args: str) -> None:
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    done = subprocess.run(
        [sys.executable, "-m", "clinosim.simulator.cli", "simulate", *args],
        env=env,
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert done.returncode == 0, done.stderr[-2000:]


def _ids(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_resume_in_a_new_process_keeps_enricher_resources(tmp_path: Path) -> None:
    home = tmp_path / "H"
    common = ["--country", "US", "-p", "20", "-s", "42", "--start", "2025-01-01", "--format", "fhir-r4", "csv"]
    _simulate(*common, "--end", FIRST_END, "--save-state", str(home))
    _simulate("--resume", str(home), "--end", RESUME_END)
    first, delta = home / "deltas" / FIRST_END / "fhir_r4", home / "deltas" / RESUME_END / "fhir_r4"
    for rtype in ("Immunization", "FamilyMemberHistory"):
        assert _ids(first / f"{rtype}.ndjson"), f"the first run wrote no {rtype}"
        assert _ids(delta / f"{rtype}.ndjson"), f"the resume in a new process wrote no new {rtype}"
    # The file is written only when something is deleted; the manifest says how many.
    deleted = delta / "_deleted.ndjson"
    lines = deleted.read_text(encoding="utf-8").splitlines() if deleted.is_file() else []
    gone = [json.loads(line) for line in lines if line]
    assert len(gone) == json.loads((delta / "manifest.json").read_text(encoding="utf-8"))["incremental"]["deleted"]
    lost = [g for g in gone if g["resourceType"] in ("FamilyMemberHistory", "Device", "DeviceUseStatement")]
    assert not lost, f"resources of the first run vanished from the resume: {lost[:3]}"
    assert not [g for g in gone if g["id"].startswith("gcs-")], "nursing Observations vanished from the resume"
    assert not [g for g in gone if g["resourceType"] == "Patient"]
