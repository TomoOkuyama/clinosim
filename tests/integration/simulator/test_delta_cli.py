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
from clinosim.simulator.state.ledger import LEDGER_FILE, open_ledger, resource_hash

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


@pytest.mark.parametrize("country", ["US", "JP"])
def test_first_run_ledger_holds_the_digest_of_every_line(
    country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The digests stored while the resources are written are those of the lines of the output (Issue #5156)."""
    home = tmp_path / "H"
    args = ["--country", country, "-p", "60", "-s", "42", "--start", "2025-01-01", "--end", FIRST_END]
    _main(monkeypatch, *args, "--format", "fhir-r4", "--save-state", str(home))
    lines = {}
    for path in (home / "deltas" / FIRST_END / "fhir_r4").glob("*.ndjson"):
        for line in path.read_text(encoding="utf-8").splitlines():
            resource = json.loads(line)
            lines[(path.stem, resource["id"])] = resource_hash(resource)
    with open_ledger(home / "state") as ledger:
        assert {(rtype, rid): digest for rtype, rid, _patient, digest in ledger.fhir_rows()} == lines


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
    with open_ledger(home / "state") as ledger:
        assert 0 < n_delta < len(ledger.record_digests())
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
    for part in ("cif", "csv", "fhir_r4", "catalog", "summary"):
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


def _no_delta_parts(out: Path) -> None:
    for part in ("cif", "csv", "fhir_r4", "catalog", "summary"):
        assert not (out / part).exists()


def test_failed_second_move_removes_what_was_moved(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A move that stops after the first part removes that part again, keeps the state, and the retry works."""
    real_move = delta_cli.shutil.move
    calls: list[str] = []

    def move_then_fail(src: str, dst: str) -> object:
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("disk full")
        return real_move(src, dst)

    out = home / "deltas" / RESUME_END
    with monkeypatch.context() as m:
        m.setattr(delta_cli.shutil, "move", move_then_fail)
        with pytest.raises(OSError, match="disk full"):
            _main(m, "--resume", str(home), "--end", RESUME_END)
    assert len(calls) == 2
    _no_delta_parts(out)
    assert _checkpoint(home)["end"] == FIRST_END
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert _checkpoint(home)["end"] == RESUME_END


def test_failed_commit_removes_the_moved_delta(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit_state failure after the move removes the delta from the output; the retry with the same end works."""

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("rename failed")

    out = home / "deltas" / RESUME_END
    with monkeypatch.context() as m:
        m.setattr(delta_cli, "commit_state", boom)
        with pytest.raises(OSError, match="rename failed"):
            _main(m, "--resume", str(home), "--end", RESUME_END)
    _no_delta_parts(out)
    assert _checkpoint(home)["end"] == FIRST_END
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert _checkpoint(home)["end"] == RESUME_END


def test_used_output_refusal_explains_leftover_files(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """The refusal names the leftover of a failed earlier run and the directories to delete."""
    out = home / "deltas" / RESUME_END
    (out / "cif").mkdir(parents=True)
    (out / "cif" / "x.json").write_text("{}")
    with pytest.raises(SystemExit):
        _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    err = " ".join(capsys.readouterr().err.split())
    assert "resume that failed earlier" in err
    assert "delete the directories" in err


def test_leftover_work_directory_is_removed_by_a_resume_only(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A work-* directory of a killed run is deleted by a resume that runs, and kept by one that is refused."""
    leftover = home / "work-abc"
    leftover.mkdir()
    (leftover / "x").write_text("x")
    keep = home / "workbench"  # not the work- prefix: untouched
    keep.mkdir()
    out = home / "deltas" / RESUME_END
    (out / "cif").mkdir(parents=True)
    (out / "cif" / "x.json").write_text("{}")
    with pytest.raises(SystemExit):
        _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert (leftover / "x").is_file()
    shutil.rmtree(out / "cif")
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END)
    assert not leftover.exists()
    assert keep.is_dir()


@pytest.mark.parametrize("mode", ["save-state", "resume"])
def test_format_without_delta_support_is_refused(
    mode: str, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """A registered format other than cif, csv and fhir-r4 is refused (exit 2) before anything is written."""
    from clinosim.modules.output import adapter

    monkeypatch.setitem(adapter._ADAPTERS, "dummy-fmt", object())
    before = _snapshot(home)
    if mode == "resume":
        argv = ["--resume", str(home), "--end", RESUME_END, "--format", "dummy-fmt"]
    else:
        argv = [*FIRST[:-3], "--format", "cif", "dummy-fmt", "--save-state", str(tmp_path / "new")]
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, *argv)
    assert exc.value.code == 2
    err = " ".join(capsys.readouterr().err.split())
    assert "dummy-fmt" in err and "cif, csv, fhir-r4" in err
    assert _snapshot(home) == before
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize(
    ("extra", "said", "not_said"),
    [
        ((), "the recomputed patients only", "whole dataset after this run"),
        (("--full-recompute",), "whole dataset after this run", "the recomputed patients only"),
    ],
)
def test_resume_summary_says_what_its_counts_cover(
    extra: tuple[str, ...], said: str, not_said: str, home: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """A resume's counts cover the recomputed patients only, those of a full recompute the whole dataset; both say that
    the output is the delta."""
    _main(monkeypatch, "--resume", str(home), "--end", RESUME_END, *extra)
    out = capsys.readouterr().out
    assert said in out
    assert not_said not in out
    assert f"Delta: {home / 'deltas' / RESUME_END}/" in out
