"""``clinosim simulate --resume HOME`` through the CLI: outputs, state rotation, saved options, refusals."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli

FIRST_END = "2025-02-28"
FIRST = [
    "--country",
    "US",
    "-p",
    "100",
    "-s",
    "42",
    "--start",
    "2025-01-01",
    "--end",
    FIRST_END,
    "--format",
    "fhir-r4",
]


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _checkpoint(root: Path, state: str = "state") -> dict[str, object]:
    """The parsed ``checkpoint.json`` of ``root/state``."""
    return json.loads((root / state / "checkpoint.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def first_home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A dataset home holding the state of a first run that ended on 2025-02-28, built once."""
    home = tmp_path_factory.mktemp("resume") / "H"
    mp = pytest.MonkeyPatch()
    try:
        _main(mp, *FIRST, "--save-state", str(home))
    finally:
        mp.undo()
    return home


@pytest.fixture
def home(first_home: Path, tmp_path: Path) -> Path:
    """A fresh copy of the first home that a test may resume."""
    target = tmp_path / "H"
    shutil.copytree(first_home, target)
    return target


def test_resume_writes_outputs_and_rotates_state(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The resume writes HOME/deltas/<end>/ and replaces the state, keeping the previous one."""
    _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31")
    delta = home / "deltas" / "2025-03-31"
    assert (delta / "cif").is_dir()
    assert (delta / "fhir_r4").is_dir()
    state = _checkpoint(home)
    assert state["end"] == "2025-03-31"
    assert state["end_chain"] == [FIRST_END]
    assert _checkpoint(home, "state.prev")["end"] == FIRST_END
    assert not (home / "state.new").exists()


def test_resume_takes_saved_options(home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    """Without --country, -p, -s or --format, the resume uses the saved ones (the formats too)."""
    _main(monkeypatch, "--resume", str(home), "--end", "2025-03-15")
    assert (home / "deltas" / "2025-03-15" / "fhir_r4").is_dir()
    assert "seed=42, country=US" in capsys.readouterr().out


def test_resume_to_saved_end_does_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """A resume to the saved end exits 0, says so and leaves every file of the home as it was."""

    def snapshot() -> dict[str, int]:
        return {p.relative_to(home).as_posix(): p.stat().st_mtime_ns for p in sorted(home.rglob("*"))}

    before = snapshot()
    _main(monkeypatch, "--resume", str(home), "--end", FIRST_END)
    assert f"Nothing to do: the saved state already ends on {FIRST_END}" in capsys.readouterr().out
    assert snapshot() == before


def test_resume_to_earlier_end_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """An end before the saved end is a usage error naming the saved end."""
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--resume", str(home), "--end", "2025-02-01")
    assert exc.value.code == 2
    assert FIRST_END in capsys.readouterr().err


def test_resume_conflicting_option_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """An option that differs from the saved one is a usage error naming the option."""
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31", "-s", "7")
    assert exc.value.code == 2
    assert "--seed" in capsys.readouterr().err


@pytest.mark.parametrize("other", [["--save-state", "X"], ["--cache-dir", "X"]])
def test_resume_with_save_state_or_cache_dir_is_refused(
    other: list[str], home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """--resume cannot be combined with --save-state or --cache-dir."""
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31", *other)
    assert exc.value.code == 2
    assert "--resume" in capsys.readouterr().err


def test_fresh_run_defaults_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """A fresh run without -s, --country or --format uses seed 42, country US and the cif format."""
    out = tmp_path / "out"
    _main(monkeypatch, "-p", "50", "--start", "2025-01-01", "--end", "2025-01-31", "-o", str(out))
    assert "seed=42, country=US" in capsys.readouterr().out
    assert (out / "cif").is_dir()
    assert not (out / "fhir_r4").exists()
