"""A saved run resumed to a later end date writes the same CIF as one run to that end date (Issue #5145)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.simulator.engine import run_beta, run_resume, simulate_forward
from clinosim.simulator.state.engine_state import save_engine_state
from clinosim.types.config import SimulatorConfig

START = "2025-01-01"
E2 = date(2025, 6, 30)
CASES = {"month-end": date(2025, 3, 31), "mid-month": date(2025, 4, 17)}


def _config(end: date) -> SimulatorConfig:
    """A 100-person US cohort from the common start to ``end``, with the snapshot at the end."""
    return SimulatorConfig(
        catchment_population=100,
        time_range=(START, end.isoformat()),
        random_seed=42,
        country="US",
        snapshot_date=end.isoformat(),
    )


def _files(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` by relative path; metadata.json has its wall-clock ``generation_timestamp`` masked."""
    files = {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
    meta = json.loads(files["metadata.json"])
    meta["generation_timestamp"] = None
    files["metadata.json"] = json.dumps(meta, sort_keys=True).encode()
    return files


def _first_difference(a: dict[str, bytes], b: dict[str, bytes]) -> str:
    """Name the first differing file and its first differing line, or an empty string when none differs."""
    if a.keys() != b.keys():
        return f"file sets differ: {sorted(a.keys() ^ b.keys())[:5]}"
    for name in a:
        if a[name] != b[name]:
            la, lb = a[name].splitlines(), b[name].splitlines()
            for n, (x, y) in enumerate(zip(la, lb, strict=False), 1):
                if x != y:
                    return f"{name} line {n}: {x[:300]!r} != {y[:300]!r}"
            return f"{name}: {len(la)} lines against {len(lb)} lines"
    return ""


@pytest.mark.parametrize("first_end", CASES.values(), ids=CASES.keys())
def test_resumed_run_writes_same_cif(first_end: date, tmp_path: Path) -> None:
    """Resuming from the end E1 to E2 gives the CIF of a single run to E2 (metadata.json's timestamp is masked)."""
    write_cif(run_beta(_config(E2)), str(tmp_path / "a"))
    save_engine_state(simulate_forward(_config(first_end)), tmp_path / "state", formats=["fhir-r4"])
    write_cif(run_resume(tmp_path / "state", E2), str(tmp_path / "b"))
    a, b = _files(tmp_path / "a"), _files(tmp_path / "b")
    assert len(a) > 2
    assert _first_difference(a, b) == ""


@pytest.mark.parametrize("end", [date(2025, 1, 31), date(2025, 1, 15)], ids=["equal", "before"])
def test_run_resume_refuses_end_not_after_saved_end(end: date, tmp_path: Path) -> None:
    """A library caller that passes an end that is not after the saved end gets a ValueError, before any restore."""
    save_engine_state(simulate_forward(_config(date(2025, 1, 31))), tmp_path / "state", formats=["fhir-r4"])
    with pytest.raises(ValueError, match="not after the saved end 2025-01-31"):
        run_resume(tmp_path / "state", end)
