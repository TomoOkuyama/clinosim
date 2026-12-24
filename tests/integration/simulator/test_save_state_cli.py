"""``clinosim simulate --save-state HOME`` through the CLI: output unchanged, home layout, atomic replacement."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli
from clinosim.simulator.state.home import STATE_FILES

BASE = [
    "--country",
    "US",
    "-p",
    "100",
    "-s",
    "42",
    "--start",
    "2025-01-01",
    "--end",
    "2025-03-31",
    "--format",
    "fhir-r4",
]

# Files masked before comparing, and the only fields blanked in them:
# cif/metadata.json -> "generation_timestamp" (wall-clock time of the run);
# cif/narratives/template/manifest.json -> "generated_at" (wall-clock time the narrative pass finished).
# fhir_r4/_generator_metadata.json -> "generated_at" and "cif_metadata.generation_timestamp" (wall-clock times;
# the second is a copy of cif/metadata.json).
# fhir_r4/manifest.json -> "transactionTime" (wall-clock time of the export).
# simulator.log is not under cif/ or fhir_r4/, so it is not compared.
MASKED_FIELDS = {
    "cif/metadata.json": ("generation_timestamp",),
    "cif/narratives/template/manifest.json": ("generated_at",),
    "fhir_r4/manifest.json": ("transactionTime",),
    "fhir_r4/_generator_metadata.json": ("generated_at", "cif_metadata.generation_timestamp"),
}


def _simulate(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *BASE, *args])
    cli.main()


def _read(root: Path, rel: Path) -> bytes:
    """The bytes of ``root/rel`` with the masked fields of its file blanked."""
    data = (root / rel).read_bytes()
    fields = MASKED_FIELDS.get(rel.as_posix())
    if not fields:
        return data
    obj = json.loads(data)
    for field in fields:
        *parents, leaf = field.split(".")
        holder = obj
        for key in parents:
            holder = holder[key]
        assert leaf in holder, f"{rel} lost the masked field {field}"
        holder[leaf] = None
    return json.dumps(obj, sort_keys=True).encode()


def _files(root: Path, sub: str) -> list[Path]:
    """The files under ``root/sub`` as paths relative to ``root``, sorted."""
    return sorted(p.relative_to(root) for p in (root / sub).rglob("*") if p.is_file())


def test_save_state_does_not_change_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """cif and fhir_r4 files are byte-identical with and without --save-state (only named wall-clock fields masked)."""
    a, b = tmp_path / "A", tmp_path / "B"
    _simulate(monkeypatch, "-o", str(a))
    _simulate(monkeypatch, "--save-state", str(tmp_path / "H"), "-o", str(b))
    for sub in ("cif", "fhir_r4"):
        files = _files(a, sub)
        assert files and files == _files(b, sub)
        for rel in files:
            assert _read(a, rel) == _read(b, rel), rel


def test_save_state_home_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without -o the outputs go to HOME/deltas/<end> and the state to HOME/state."""
    home = tmp_path / "H"
    _simulate(monkeypatch, "--save-state", str(home))
    assert (home / "deltas" / "2025-03-31" / "fhir_r4").is_dir()
    assert sorted(p.name for p in (home / "state").iterdir()) == sorted(STATE_FILES)
    assert not (home / "state.new").exists()


def test_failed_first_run_leaves_no_state_and_a_retry_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A first run whose export fails leaves no state (only the unreplaced state.new); a retry into the same HOME works.

    There is no earlier state in this test, so it does not cover a failed run keeping a previous state.
    """
    home = tmp_path / "H"
    with monkeypatch.context() as m:

        def boom(*args: object, **kwargs: object) -> None:
            """Fail like an export step that crashed."""
            raise RuntimeError("export failed")

        m.setattr("clinosim.simulator.cli_simulate._run_exports", boom)
        with pytest.raises(RuntimeError, match="export failed"):
            _simulate(monkeypatch, "--save-state", str(home))
    assert not (home / "state").exists()
    assert sorted(p.name for p in (home / "state.new").iterdir()) == sorted(STATE_FILES)
    _simulate(monkeypatch, "--save-state", str(home))
    assert sorted(p.name for p in (home / "state").iterdir()) == sorted(STATE_FILES)
    assert not (home / "state.new").exists()


def test_save_state_with_cache_dir_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--save-state with --cache-dir exits with code 2 and the message names both options."""
    with pytest.raises(SystemExit) as exc:
        _simulate(monkeypatch, "--save-state", str(tmp_path / "H"), "--cache-dir", str(tmp_path / "C"))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "--save-state" in err and "--cache-dir" in err


def test_empty_save_state_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--save-state "" exits with code 2 instead of being treated as not given, and nothing is written."""
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as exc:
        _simulate(monkeypatch, "--save-state", "", "-o", str(out))
    assert exc.value.code == 2
    assert "--save-state" in capsys.readouterr().err
    assert not out.exists()
