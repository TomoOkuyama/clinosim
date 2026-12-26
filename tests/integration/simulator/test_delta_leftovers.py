"""The used-codes catalog of a dataset brought up to date with a delta, and the output directory of a saved run."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for
from clinosim.simulator import cli
from tests.support.outputs import apply_delta

OPTIONS = ("--country", "US", "-p", "150", "-s", "42", "--start", "2024-10-01", "--format", "fhir-r4")


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _catalog_of(dataset: Path) -> list[str]:
    """The catalog built from the FHIR files of ``dataset``."""
    catalog = UsedCodesCatalog()
    for path in sorted((dataset / "fhir_r4").glob("*.ndjson")):
        for line in path.read_text(encoding="utf-8").splitlines():
            catalog.observe(json.loads(line))
    catalog.end_bundle()
    target = dataset.parent / f"{dataset.name}-catalog.ndjson"
    catalog.write(target)
    return target.read_text(encoding="utf-8").splitlines()


def _without_text(lines: list[str]) -> list[str]:
    """The catalog lines in a fixed order without ``text``, which is the first one met and so depends on the order in
    which the resources are read."""
    return sorted(
        json.dumps({k: v for k, v in json.loads(line).items() if k != "text"}, sort_keys=True) for line in lines
    )


def test_catalog_after_a_delta_is_that_of_one_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, dataset, long_dir = (tmp_path / n for n in ("H", "dataset", "long"))
    _main(monkeypatch, *OPTIONS, "--end", "2025-01-31", "--save-state", str(home))
    shutil.copytree(home / "deltas" / "2025-01-31", dataset)
    _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31")
    apply_delta(dataset, home / "deltas" / "2025-03-31")
    _main(monkeypatch, *OPTIONS, "--end", "2025-03-31", "-o", str(long_dir))

    written = Path(catalog_path_for(str(long_dir / "fhir_r4"))).read_text(encoding="utf-8").splitlines()
    assert written
    assert _without_text(_catalog_of(dataset)) == _without_text(written)


@pytest.mark.parametrize("inside", ["state", "state.new/out", "state.prev", "work-abc"])
def test_an_output_inside_the_state_of_a_home_is_refused(
    inside: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "H"
    with pytest.raises(SystemExit):
        _main(monkeypatch, *OPTIONS, "--end", "2024-10-31", "--save-state", str(home), "-o", str(home / inside))
    assert "inside the state or work directories" in capsys.readouterr().err
    assert not (home / inside).exists()

    _main(monkeypatch, *OPTIONS, "--end", "2024-10-31", "--save-state", str(home))
    capsys.readouterr()
    with pytest.raises(SystemExit):
        _main(monkeypatch, "--resume", str(home), "--end", "2024-11-30", "-o", str(home / inside))
    assert "inside the state or work directories" in capsys.readouterr().err
