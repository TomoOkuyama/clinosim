"""``clinosim simulate --save-state HOME`` through the CLI: output unchanged, home layout, atomic replacement."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli
from clinosim.simulator.state.checkpoint import read_checkpoint
from clinosim.simulator.state.home import STATE_FILES
from clinosim.simulator.state.ledger import LEDGER_FILE
from tests.support.outputs import assert_same_outputs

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


def _simulate(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *BASE, *args])
    cli.main()


def test_save_state_does_not_change_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """cif and fhir_r4 files are byte-identical with and without --save-state (only named wall-clock fields masked)."""
    a, b = tmp_path / "A", tmp_path / "B"
    _simulate(monkeypatch, "-o", str(a))
    _simulate(monkeypatch, "--save-state", str(tmp_path / "H"), "-o", str(b))
    assert_same_outputs(a, b, ("cif", "fhir_r4"))


def test_save_state_home_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without -o the outputs go to HOME/deltas/<end> and the state to HOME/state."""
    home = tmp_path / "H"
    _simulate(monkeypatch, "--save-state", str(home))
    assert (home / "deltas" / "2025-03-31" / "fhir_r4").is_dir()
    assert sorted(p.name for p in (home / "state").iterdir()) == sorted(STATE_FILES)
    assert not (home / "state.new").exists()


def test_failed_first_run_leaves_no_state_and_a_retry_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A first run whose export fails leaves no state (only the unreplaced state.new); a retry into the same HOME works.

    The ledger is written during the export, so state.new holds a partial one that the checkpoint does not list yet.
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
    assert LEDGER_FILE not in read_checkpoint(home / "state.new").files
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
