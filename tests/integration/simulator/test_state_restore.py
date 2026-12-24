"""Finishing from a loaded state writes the same CIF as finishing the run that was saved (Issue #5145)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.simulator.engine import finish_run, simulate_forward
from clinosim.simulator.state.engine_state import restore_forward_result, save_engine_state
from clinosim.types.config import SimulatorConfig
from tests.support.object_graph import assert_same_graph

COUNTRIES = ["US", "JP"]


def _config(country: str) -> SimulatorConfig:
    """A one-year cohort of 200 persons with the snapshot at the end date."""
    return SimulatorConfig(
        catchment_population=200,
        time_range=("2025-01-01", "2025-12-31"),
        random_seed=42,
        country=country,
        snapshot_date="2025-12-31",
    )


def _files(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` by relative path; metadata.json has its wall-clock ``generation_timestamp`` masked."""
    files = {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
    meta = json.loads(files["metadata.json"])
    meta["generation_timestamp"] = None
    files["metadata.json"] = json.dumps(meta, sort_keys=True).encode()
    return files


@pytest.mark.parametrize("country", COUNTRIES)
def test_finish_from_loaded_state_writes_same_cif(country: str, tmp_path: Path) -> None:
    """Finishing the restored state writes byte-identical CIF files (metadata.json's generation_timestamp is masked)."""
    forward = simulate_forward(_config(country))
    save_engine_state(forward, tmp_path / "state", formats=["fhir-r4"])
    write_cif(finish_run(forward), str(tmp_path / "a"))
    restored = restore_forward_result(tmp_path / "state")
    write_cif(finish_run(restored), str(tmp_path / "b"))
    a, b = _files(tmp_path / "a"), _files(tmp_path / "b")
    assert a.keys() == b.keys()
    assert len(a) > 2
    assert [name for name in a if a[name] != b[name]] == []


@pytest.mark.parametrize("country", COUNTRIES)
def test_restored_context_is_same_graph(country: str, tmp_path: Path) -> None:
    """The restored context equals the saved one, regenerated objects included (a lost sharing would fail here)."""
    forward = simulate_forward(_config(country))
    save_engine_state(forward, tmp_path / "state", formats=["fhir-r4"])
    restored = restore_forward_result(tmp_path / "state")
    names = [
        "population",
        "patient_records",
        "patient_cache",
        "visit_day_spans",
        "hospital_state",
        "dispatch_state",
        "known_persons",
        "n_life_events",
        "n_hospital_events",
        "roster",
        "protocols",
        "demo",
        "healthcare",
        "hospital_ops",
        "followup_data",
    ]
    original = {n: getattr(forward.ctx, n) for n in names}
    loaded = {n: getattr(restored.ctx, n) for n in names}
    original["queue"] = forward.ctx.queue.snapshot()
    loaded["queue"] = restored.ctx.queue.snapshot()
    original["ed"] = forward.ctx.ed_sampler.state()
    loaded["ed"] = restored.ctx.ed_sampler.state()
    assert_same_graph(original, loaded)
