"""``clinosim load`` of a delta of a dataset home: the loaded ledger, the order of deltas and the lock."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli_load, fhir_load
from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.home import DatasetHome, lock_home, point_latest
from clinosim.simulator.state.loaded import loaded_end, stamp_output
from tests.support.fake_fhir import MemoryFhir

E0, E1, E2 = "2025-01-31", "2025-02-01", "2025-02-02"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fhir_load, "_sleep", lambda _s: None)


def _delta(home: Path, end: str, base_end: str | None, value: int, deleted: str | None = None) -> Path:
    """A delta of the home, as a run stamps it: one Patient with ``value``, perhaps one deleted Observation."""
    out = home / "deltas" / end
    fhir = out / "fhir_r4"
    fhir.mkdir(parents=True)
    (home / "state").mkdir(exist_ok=True)
    (fhir / "Patient.ndjson").write_text(
        json.dumps({"resourceType": "Patient", "id": "p", "v": value}) + "\n", encoding="utf-8"
    )
    (fhir / "Observation.ndjson").write_text(
        json.dumps({"resourceType": "Observation", "id": f"o{value}"}) + "\n", encoding="utf-8"
    )
    manifest = {"request": "clinosim generate (country=US)", "output": [{"type": "Patient"}, {"type": "Observation"}]}
    if base_end is not None:
        manifest["incremental"] = {"base_end": base_end, "end": end}
    (fhir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if deleted:
        (fhir / "_deleted.ndjson").write_text(
            json.dumps({"resourceType": "Observation", "id": deleted}) + "\n", encoding="utf-8"
        )
    stamp_output(out, DatasetHome(home), base_end=base_end, end=end)
    return out


def _chain(home: Path) -> list[Path]:
    return [_delta(home, E0, None, 0), _delta(home, E1, E0, 1, deleted="o0"), _delta(home, E2, E1, 2, deleted="o1")]


def _load(capsys: pytest.CaptureFixture[str], target: Path, server: str, *extra: str) -> tuple[int, str]:
    parser = argparse.ArgumentParser()
    cli_load.register(parser.add_subparsers(dest="command"))
    ns = parser.parse_args(["load", str(target), "--server", server, *extra])
    code = 0
    try:
        ns.handler(ns, parser)
    except SystemExit as exc:
        code = int(exc.code or 0)
    cap = capsys.readouterr()
    return code, cap.out + cap.err


def _version_on(server: MemoryFhir) -> int:
    return json.loads(server.store["Patient/p"])["v"]


def test_pending_deltas_are_loaded_oldest_first(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    *_, last = _chain(tmp_path / "H")
    with MemoryFhir() as srv:
        code, text = _load(capsys, last, srv.url)
        assert code == 0, text
        assert _version_on(srv) == 2
        assert sorted(srv.store) == ["Observation/o2", "Patient/p"]
        assert loaded_end(DatasetHome(tmp_path / "H"), srv.url) == E2
        assert text.index(E0) < text.index(E1) < text.index(E2)


def test_refuses_a_delta_older_than_the_loaded_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, middle, last = _chain(tmp_path / "H")
    with MemoryFhir() as srv:
        assert _load(capsys, last, srv.url)[0] == 0
        sent = srv.bundles
        code, text = _load(capsys, middle, srv.url)
    assert code == 2 and "older" in text
    assert srv.bundles == sent


def test_refuses_a_delta_whose_base_is_neither_loaded_nor_in_home(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, middle, last = _chain(tmp_path / "H")
    (middle / "dataset.json").unlink()
    with MemoryFhir() as srv:
        code, text = _load(capsys, last, srv.url)
    assert code == 2 and E1 in text and "base" in text
    assert srv.bundles == 0


def test_a_failed_load_records_nothing_and_is_caught_up(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first, middle, last = _chain(tmp_path / "H")
    home = DatasetHome(tmp_path / "H")
    with MemoryFhir() as srv:
        assert _load(capsys, first, srv.url)[0] == 0
        srv.refuse_after = 0
        assert _load(capsys, middle, srv.url)[0] == 1
        assert loaded_end(home, srv.url) == E0
        srv.refuse_after = None
        code, text = _load(capsys, last, srv.url)
        assert code == 0, text
        assert sorted(srv.store) == ["Observation/o2", "Patient/p"]


def test_a_load_killed_before_it_was_recorded_is_safe_to_repeat(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    *_, last = _chain(tmp_path / "H")

    def killed(*_a: object) -> None:
        raise KeyboardInterrupt

    with MemoryFhir() as srv:
        with monkeypatch.context() as patch:
            patch.setattr(cli_load, "record_loaded", killed)
            with pytest.raises(KeyboardInterrupt):
                _load(capsys, last, srv.url, "--delete-after-load")
        assert last.joinpath("fhir_r4", "manifest.json").is_file()
        code, text = _load(capsys, last, srv.url, "--delete-after-load")
        assert code == 0, text
        assert sorted(srv.store) == ["Observation/o2", "Patient/p"]


def test_each_server_has_its_own_loaded_date(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    *_, last = _chain(tmp_path / "H")
    with MemoryFhir() as one, MemoryFhir() as two:
        assert _load(capsys, last, one.url)[0] == 0
        assert _load(capsys, last, two.url)[0] == 0
        assert one.store == two.store


def test_delete_after_load_keeps_state_and_ledger_and_a_repeat_succeeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "H"
    outputs = _chain(home)
    point_latest(DatasetHome(home), outputs[-1])
    latest = home / "deltas" / "latest" / "fhir_r4"
    with MemoryFhir() as srv:
        code, text = _load(capsys, latest, srv.url, "--delete-after-load")
        assert code == 0, text
        assert not any((o / "fhir_r4").exists() for o in outputs)
        assert (home / "state").is_dir() and (home / "loaded.json").is_file()
        # The next cron run after a day with nothing to generate names the same, already deleted, delta.
        sent = srv.bundles
        code, text = _load(capsys, latest, srv.url, "--delete-after-load")
        assert code == 0 and "already loaded" in text
        assert srv.bundles == sent


@pytest.mark.parametrize("extra", [["--types", "Patient"], ["--dry-run", "DIR"]])
def test_a_partial_or_dry_load_is_not_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    *_, last = _chain(tmp_path / "H")
    extra = [str(tmp_path / "bundles") if a == "DIR" else a for a in extra]
    with MemoryFhir() as srv:
        assert _load(capsys, last, srv.url, *extra)[0] == 0
    assert not (tmp_path / "H" / "loaded.json").exists()


_HOLD = """
import sys, time
from pathlib import Path
from clinosim.simulator.state.home import DatasetHome, lock_home
with lock_home(DatasetHome(Path(sys.argv[1]))):
    print("locked", flush=True)
    time.sleep(60)
"""


def test_a_second_process_is_refused_and_a_killed_one_blocks_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "H"
    *_, last = _chain(home)
    holder = subprocess.Popen([sys.executable, "-c", _HOLD, str(home)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "locked"
        with MemoryFhir() as srv:
            code, text = _load(capsys, last, srv.url)
        assert code == 2 and "another" in text
        assert srv.bundles == 0
        with pytest.raises(StateError), lock_home(DatasetHome(home)):
            pass
        run = subprocess.run(
            [sys.executable, "-m", "clinosim.simulator.cli", "simulate", "--resume", str(home)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert run.returncode == 2 and "another" in run.stderr
    finally:
        holder.kill()
        holder.wait()
    with lock_home(DatasetHome(home)):
        pass


def test_latest_points_to_the_newest_delta_and_never_replaces_a_directory(tmp_path: Path) -> None:
    home = DatasetHome(tmp_path / "H")
    first, middle, _ = _chain(tmp_path / "H")
    point_latest(home, first)
    point_latest(home, middle)
    latest = tmp_path / "H" / "deltas" / "latest"
    assert latest.resolve() == middle.resolve()
    latest.unlink()
    latest.mkdir()
    point_latest(home, middle)
    assert latest.is_dir() and not latest.is_symlink()
