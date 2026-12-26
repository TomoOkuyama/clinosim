"""Several days of ``simulate --resume`` and ``load`` with one failed load: the server ends like one without it."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli, fhir_load
from tests.support.fake_fhir import MemoryFhir

FIRST_END = "2025-02-28"
RESUME_ENDS = ("2025-03-07", "2025-03-14", "2025-03-21")


def _clinosim(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["clinosim", *args])
    try:
        cli.main()
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_failed_load_is_caught_up(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fhir_load, "_sleep", lambda _s: None)
    home = tmp_path / "H"
    latest = str(home / "deltas" / "latest" / "fhir_r4")
    first = ["--country", country, "-p", "60", "-s", "42", "--start", "2025-01-01", "--format", "fhir-r4"]
    with MemoryFhir() as server, MemoryFhir() as control:

        def day(end: str, run: list[str], *, fails: bool) -> None:
            assert _clinosim(monkeypatch, "simulate", *run, "--end", end) == 0
            out = home / "deltas" / end
            # The control applies every delta at once, from a copy that belongs to no home.
            copy = tmp_path / "control" / end
            shutil.copytree(out / "fhir_r4", copy / "fhir_r4")
            assert _clinosim(monkeypatch, "load", str(copy), "--server", control.url, "--batch-size", "50") == 0
            server.refuse_after = 3 if fails else None
            code = _clinosim(
                monkeypatch, "load", latest, "--server", server.url, "--batch-size", "50", "--delete-after-load"
            )
            assert code == (1 if fails else 0)

        day(FIRST_END, [*first, "--save-state", str(home)], fails=False)
        day(RESUME_ENDS[0], ["--resume", str(home)], fails=True)
        assert server.store != control.store
        day(RESUME_ENDS[1], ["--resume", str(home)], fails=True)
        day(RESUME_ENDS[2], ["--resume", str(home)], fails=False)
        assert server.store == control.store
    record = json.loads((home / "loaded.json").read_text(encoding="utf-8"))
    assert list(record["servers"].values()) == [RESUME_ENDS[2]]
    assert not list((home / "deltas").glob("*/fhir_r4"))
    assert (home / "state" / "ledger.sqlite").is_file()
