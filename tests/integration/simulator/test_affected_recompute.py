"""A resume of the affected patients alone equals a full recompute, and both equal one long run (Issue #5192).

One saved run is resumed from end date to end date. Every step is run twice from the same state, by default and with
``--full-recompute``: the delta and the saved state must be the same bytes (the ledger, updated row by row, the same
rows), and the full recompute must find no patient that changed outside the affected set.
The deltas applied in turn give the dataset of the long run.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli, cli_simulate
from clinosim.simulator.state.store import StateUnits, load_state
from clinosim.types.config import SimulatorConfig
from tests.support.object_graph import assert_same_graph
from tests.support.outputs import apply_delta, assert_same_dataset, assert_same_outputs

# Compared byte for byte; the ledger and the checkpoint, which holds its hash, are compared by content.
STATE_FILES = ("core.pkl.gz", "queue.pkl.gz", "patients.sqlite")
FORMATS = ["--format", "fhir-r4", "csv"]
# Daily ends around 1 January, a month, days with a stay open (US on 20 January), the Japanese
# fiscal year end and ordinary days.
ENDS = (
    "2024-12-30",
    "2024-12-31",
    "2025-01-01",
    "2025-01-02",
    "2025-01-20",
    "2025-02-02",
    "2025-02-07",
    "2025-02-08",
    "2025-03-31",
    "2025-04-01",
    "2025-04-02",
)


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _with_checkups(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the opt-in health check-up module on for the runs started from the command line (a resume keeps it)."""
    config = functools.partial(SimulatorConfig, modules={"health_checkup": True})
    monkeypatch.setattr(cli_simulate, "SimulatorConfig", config)


def _options(country: str, population: int) -> list[str]:
    return ["--country", country, "-p", str(population), "-s", "42", "--start", "2024-10-01", *FORMATS]


def _take_note(delta: Path) -> dict:
    """Remove the recompute note from a delta, which names the mode, and return it."""
    note = json.loads((delta / "cif" / "recompute.json").read_text(encoding="utf-8"))
    (delta / "cif" / "recompute.json").unlink()
    manifest_path = delta / "fhir_r4" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["incremental"].pop("recompute") == note
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return note


def _open_stays(dataset: Path) -> int:
    count = 0
    for path in (dataset / "cif" / "structural" / "patients").glob("*.json"):
        encounters = json.loads(path.read_text(encoding="utf-8")).get("encounters") or []
        count += any(e["encounter_type"] == "inpatient" and not e.get("discharge_datetime") for e in encounters)
    return count


# The ledger columns that hold a hint rather than a fact about the output: the next-change dates, and whether several
# records have ever built a resource, which a resume never takes back.
_HINT_COLUMNS = {"records": ("next_change", "refresh"), "patients": ("next_change",), "fhir": ("several",)}


def _ledger_tables(state: Path) -> dict[str, tuple[list[str], list[tuple]]]:
    """Every table of the ledger with its column names and its rows, in an order that does not depend on how the file
    was written."""
    with contextlib.closing(sqlite3.connect(state / "ledger.sqlite")) as db:
        names = sorted(str(r[0]) for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))
        return {
            name: (
                [str(c[1]) for c in db.execute(f'PRAGMA table_info("{name}")')],
                sorted(db.execute(f'SELECT * FROM "{name}"')),
            )
            for name in names
        }


def _ledger_rows(state: Path) -> dict[str, list[tuple]]:
    """Every row of the ledger without its next-change hints, which :func:`_later_hints` compares instead.

    A resume keeps the hint that the run which wrote a record or a patient gave it, and some of those dates are
    anchored on that run's end date (the day an immunization history is drawn to, a dispense held at the end date, the
    season of a checkup two years out), so a kept hint can be older than the one a full recompute writes. An older hint
    only brings the next look at that record forward: it can cost work, never skip any. What the output is -- the
    resources, the records, their hashes and their contributions to the cohort summary -- must match exactly.
    """
    return {
        name: [tuple(v for c, v in zip(cols, row) if c not in _HINT_COLUMNS.get(name, ())) for row in rows]
        for name, (cols, rows) in _ledger_tables(state).items()
    }


def _later_hints(resume: Path, full: Path) -> list[str]:
    """The next-change hints of ``resume`` that are later than the ones ``full`` holds, which must be none: a hint a
    resume keeps may be older than a full recompute's (see :func:`_ledger_rows`) but never newer, since a newer one
    would put off a look that the full recompute asks for. An uncollected date (``NULL``) asks for a look at once and
    an empty one for none at all, so they come first and last. A resource that several records built must be known as
    one, or a resume could take its loss at one record for its end."""
    kept, fresh = (
        {
            (name, str(row[0]), col): "" if value is None else value or "never"
            for name, (cols, rows) in _ledger_tables(state).items()
            for col in _HINT_COLUMNS.get(name, ())
            if col in ("next_change", "refresh")
            for row in rows
            for value in [row[cols.index(col)]]
        }
        for state in (resume, full)
    )
    late = [f"{key}: {kept[key]} is later than {fresh[key]}" for key in sorted(kept) if kept[key] > fresh.get(key, "")]
    several = [
        {(row[0], row[1]) for row in rows if row[cols.index("several")]}
        for cols, rows in (_ledger_tables(state)["fhir"] for state in (resume, full))
    ]
    return late + [
        f"{key} is not known to have been built by several records" for key in sorted(several[1] - several[0])
    ]


def _checkpoint(state: Path, *unstable: str) -> dict:
    """The checkpoint without the hashes of the ledger and of the ``unstable`` files."""
    checkpoint = json.loads((state / "checkpoint.json").read_text(encoding="utf-8"))
    for name in ("ledger.sqlite", *unstable):
        del checkpoint["files"][name]
    return checkpoint


# a population whose series has a stay open at one of the end dates
_POPULATION = {"US": 400, "JP": 150}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_default_resume_equals_full_recompute_and_one_run(
    country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, other, dataset, long_dir = (tmp_path / n for n in ("H", "F", "dataset", "long"))
    if country == "JP":
        _with_checkups(monkeypatch)
    _main(monkeypatch, *_options(country, _POPULATION[country]), "--end", ENDS[0], "--save-state", str(home))
    shutil.copytree(home / "deltas" / ENDS[0], dataset)
    partial, open_stays = 0, _open_stays(dataset)
    shares: dict[str, float] = {}
    for end in ENDS[1:]:
        shutil.rmtree(other, ignore_errors=True)
        shutil.copytree(home, other)
        _main(monkeypatch, "--resume", str(home), "--end", end)
        _main(monkeypatch, "--resume", str(other), "--end", end, "--full-recompute")
        mine, full = home / "deltas" / end, other / "deltas" / end
        note, full_note = _take_note(mine), _take_note(full)
        assert full_note["changed_outside_affected"] == [], end
        assert note["affected"] == full_note["affected"]
        partial += note["recomputed"] < note["total_patients"]
        assert full_note["written_records"] == full_note["total_records"] == note["total_records"], end
        shares[end] = note["written_records"] / note["total_records"]
        for sub in ("cif", "csv", "fhir_r4"):
            assert_same_outputs(mine, full, (sub,))
        for name in STATE_FILES:
            assert (home / "state" / name).read_bytes() == (other / "state" / name).read_bytes(), (end, name)
        assert _ledger_rows(home / "state") == _ledger_rows(other / "state"), end
        assert _later_hints(home / "state", other / "state") == [], end
        assert _checkpoint(home / "state") == _checkpoint(other / "state"), end
        apply_delta(dataset, mine)
        open_stays += _open_stays(dataset)
    # What a resume writes follows the days it adds, not the history it extends (Issue #5292). Without that every record
    # of a recomputed patient is written, which on 1 January is nearly all of them.
    assert max(shares.values()) < 0.65, shares
    assert max(shares[end] for end in ("2025-01-02", "2025-02-08", "2025-04-02")) < 0.1, shares
    assert partial >= 4, "the series must exercise resumes that leave patients out"
    assert open_stays, "the series must exercise a stay open at an end date"

    _main(monkeypatch, *_options(country, _POPULATION[country]), "--end", ENDS[-1], "-o", str(long_dir))
    assert_same_dataset(long_dir, dataset)


def _loaded(state: Path) -> dict:
    """The saved state as objects, for a comparison by content."""
    loaded = load_state(state)
    return {f.name: getattr(loaded, f.name) for f in dataclasses.fields(loaded)}


def test_resumes_in_separate_processes_save_the_same_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Across processes the order inside a set differs with the hash seed, and with it the bytes of ``core.pkl.gz``, so
    the states are compared by content."""
    home, other = tmp_path / "H", tmp_path / "F"
    _main(monkeypatch, *_options("JP", 150), "--end", "2025-01-31", "--save-state", str(home))
    shutil.copytree(home, other)
    for seed, target, extra in (("1", home, []), ("2", other, ["--full-recompute"])):
        command = [sys.executable, "-m", "clinosim.simulator.cli", "simulate", "--resume", str(target)]
        env = {**os.environ, "PYTHONHASHSEED": seed}
        subprocess.run([*command, "--end", "2025-03-31", *extra], check=True, env=env, capture_output=True)

    mine, full = home / "deltas" / "2025-03-31", other / "deltas" / "2025-03-31"
    _take_note(mine), _take_note(full)
    for sub in ("cif", "csv", "fhir_r4"):
        assert_same_outputs(mine, full, (sub,))
    assert_same_graph(_loaded(home / "state"), _loaded(other / "state"))
    assert _ledger_rows(home / "state") == _ledger_rows(other / "state")
    assert _later_hints(home / "state", other / "state") == []
    unstable = ("core.pkl.gz", "queue.pkl.gz")
    assert _checkpoint(home / "state", *unstable) == _checkpoint(other / "state", *unstable)


def test_a_resume_reads_only_the_units_it_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A unit the resume has no use for is not read: damage to it goes unnoticed then, and is refused by the full
    recompute that reads every unit."""
    home, probe = tmp_path / "H", tmp_path / "P"
    _main(monkeypatch, *_options("US", 150), "--end", "2025-01-31", "--save-state", str(home))
    shutil.copytree(home, probe)
    real = StateUnits.load
    read: set[str] = set()

    def noting(units: StateUnits, patient_id: str) -> None:
        read.add(patient_id)
        real(units, patient_id)

    with monkeypatch.context() as patch:
        patch.setattr(StateUnits, "load", noting)
        _main(monkeypatch, "--resume", str(probe), "--end", "2025-02-01")
    with contextlib.closing(sqlite3.connect(home / "state" / "patients.sqlite")) as db:
        unread = [pid for (pid,) in db.execute("SELECT patient_id FROM units ORDER BY patient_id") if pid not in read]
        assert len(unread) > 10, "a one-day resume must leave units unread"
        db.execute("UPDATE units SET data = x'00' WHERE patient_id = ?", (unread[0],))
        db.commit()

    refused = tmp_path / "F"
    shutil.copytree(home, refused)
    _main(monkeypatch, "--resume", str(home), "--end", "2025-02-01")
    assert_same_outputs(home / "deltas" / "2025-02-01", probe / "deltas" / "2025-02-01", ("csv",))
    capsys.readouterr()
    with pytest.raises(SystemExit):
        _main(monkeypatch, "--resume", str(refused), "--end", "2025-02-01", "--full-recompute")
    assert f"unit of patient {unread[0]}" in capsys.readouterr().err


def test_leaving_one_affected_patient_out_is_detected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A resume whose affected set misses a patient differs from the long run, and --full-recompute names them."""
    home, other, dataset, long_dir = (tmp_path / n for n in ("H", "F", "dataset", "long"))
    options = _options("US", 150)
    _main(monkeypatch, *options, "--end", "2025-01-31", "--save-state", str(home))
    shutil.copytree(home / "deltas" / "2025-01-31", dataset)
    shutil.copytree(home, other)

    real = cli_simulate.affected_patients
    dropped: list[str] = []

    def without_one(*args, **kwargs):
        affected = real(*args, **kwargs)
        # A patient the forward loop changed: it has a new or modified record, so the output changes.
        victim = sorted(affected.reasons["state_changed"])[0]
        dropped.append(victim)
        affected.reasons["state_changed"].discard(victim)
        return affected

    with monkeypatch.context() as patch:
        patch.setattr(cli_simulate, "affected_patients", without_one)
        _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31")
        _main(monkeypatch, "--resume", str(other), "--end", "2025-03-31", "--full-recompute")

    full_note = _take_note(other / "deltas" / "2025-03-31")
    assert full_note["changed_outside_affected"] == [dropped[1]]
    apply_delta(dataset, home / "deltas" / "2025-03-31")
    _main(monkeypatch, *options, "--end", "2025-03-31", "-o", str(long_dir))
    with pytest.raises(AssertionError):
        assert_same_dataset(long_dir, dataset)


def test_full_recompute_needs_a_resume(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        _main(monkeypatch, "--full-recompute")
    assert refused.value.code == 2
    assert "--full-recompute needs --resume" in capsys.readouterr().err
