"""``clinosim simulate --resume`` writes the delta; the state keeps the ledger it is computed from."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli
from clinosim.simulator import cli_simulate as delta_cli
from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.engine_state import check_restorable
from clinosim.simulator.state.ledger import LEDGER_FILE, read_ledger

FIRST_END = "2025-02-28"
RESUME_END = "2025-03-31"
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
    "csv",
]


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _checkpoint(root: Path) -> dict:
    return json.loads((root / "state" / "checkpoint.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def first_home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A home holding the state of a first run that ended on 2025-02-28, built once."""
    home = tmp_path_factory.mktemp("delta") / "H"
    mp = pytest.MonkeyPatch()
    try:
        _main(mp, *FIRST, "--save-state", str(home))
    finally:
        mp.undo()
    return home


@pytest.fixture
def home(first_home: Path, tmp_path: Path) -> Path:
    target = tmp_path / "H"
    shutil.copytree(first_home, target)
    return target


def test_first_run_creates_ledger(first_home: Path) -> None:
    """The first run's state holds the ledger and its checkpoint lists the ledger's hash."""
    assert (first_home / "state" / LEDGER_FILE).is_file()
    assert LEDGER_FILE in _checkpoint(first_home)["files"]
    first = first_home / "deltas" / FIRST_END
    assert (first / "fhir_r4" / "manifest.json").is_file()
    assert "incremental" not in json.loads((first / "fhir_r4" / "manifest.json").read_text(encoding="utf-8"))
    assert (first / "csv").is_dir()


def test_resume_writes_delta_files(first_home: Path, home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """The resume output is the delta: manifest counts, fewer CIF records, replaced-records list, no work directory."""
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    out = home / "deltas" / RESUME_END
    manifest = json.loads((out / "fhir_r4" / "manifest.json").read_text(encoding="utf-8"))
    inc = manifest["incremental"]
    assert inc["base_end"] == FIRST_END
    assert inc["end"] == RESUME_END
    assert inc["new"] > 0
    assert (out / "csv" / "_replaced_records.csv").is_file()
    assert (out / "catalog" / "codes-used.ndjson").is_file()
    assert (out / "THIRD_PARTY_NOTICES.txt").is_file()
    assert (out / "simulator.log").is_file()
    n_delta = len(list((out / "cif" / "structural" / "patients").glob("*.json")))
    assert 0 < n_delta < len(read_ledger(home / "state").records)
    assert not list(home.glob("work-*"))
    assert LEDGER_FILE in _checkpoint(home)["files"]
    assert "delta: " in capsys.readouterr().out


def test_resume_without_ledger_is_refused(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """A state without a ledger is refused (exit 2) naming the ledger, and HOME is unchanged."""
    state = home / "state"
    (state / LEDGER_FILE).unlink()
    checkpoint = _checkpoint(home)
    del checkpoint["files"][LEDGER_FILE]
    (state / "checkpoint.json").write_text(json.dumps(checkpoint, sort_keys=True, indent=2), encoding="utf-8")
    before = {p.relative_to(home).as_posix(): p.stat().st_mtime_ns for p in sorted(home.rglob("*"))}
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert exc.value.code == 2
    assert "ledger" in capsys.readouterr().err
    assert {p.relative_to(home).as_posix(): p.stat().st_mtime_ns for p in sorted(home.rglob("*"))} == before


def test_failed_delta_leaves_home_clean(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failure while the delta is written keeps the state, leaves no delta part in the output, and a retry works."""
    real = delta_cli.write_record_delta

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("delta failed")

    with monkeypatch.context() as m:
        m.setattr(delta_cli, "write_record_delta", boom)
        with pytest.raises(RuntimeError, match="delta failed"):
            _main(m, "--resume", str(home), "--end", RESUME_END)
    assert _checkpoint(home)["end"] == FIRST_END
    assert not list(home.glob("work-*"))
    out = home / "deltas" / RESUME_END
    for part in ("cif", "csv", "fhir_r4", "catalog"):
        assert not (out / part).exists()
    assert delta_cli.write_record_delta is real
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert _checkpoint(home)["end"] == RESUME_END
    assert (out / "fhir_r4" / "manifest.json").is_file()


def _snapshot(home: Path) -> dict[str, int]:
    return {p.relative_to(home).as_posix(): p.stat().st_mtime_ns for p in sorted(home.rglob("*"))}


def test_resume_into_used_output_is_refused_before_anything_is_written(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """A non-empty -o, or a default deltas/<end> that already holds a delta, exits 2 naming it; HOME is unchanged."""
    used = tmp_path / "used"
    (used / "cif").mkdir(parents=True)
    (used / "cif" / "x.json").write_text("{}")
    default = home / "deltas" / RESUME_END
    (default / "fhir_r4").mkdir(parents=True)
    (default / "fhir_r4" / "Patient.ndjson").write_text("")
    before = _snapshot(home)
    for extra, named in ((["-o", str(used)], str(used)), ([], str(default))):
        with pytest.raises(SystemExit) as exc:
            _main(monkeypatch, "--resume", str(home), "--end", RESUME_END, *extra)
        assert exc.value.code == 2
        assert named in capsys.readouterr().err
        assert _snapshot(home) == before


def test_resume_twice_chains_base_end(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The second resume's delta is based on the first resume's end."""
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    _main(monkeypatch, "--resume", str(home), "--end", "2025-04-30")
    manifest = json.loads((home / "deltas" / "2025-04-30" / "fhir_r4" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["incremental"]["base_end"] == RESUME_END
    assert manifest["incremental"]["end"] == "2025-04-30"


def test_altered_ledger_is_refused_before_anything_is_written(home: Path) -> None:
    """A ledger changed after the save fails the hash check of check_restorable."""
    with open(home / "state" / LEDGER_FILE, "ab") as f:
        f.write(b"x")
    with pytest.raises(StateError, match=LEDGER_FILE):
        check_restorable(home / "state")
    assert not list(home.glob("work-*"))
