"""The saved engine state of a real run loads back as the same object graph, sharing included (Issue #5145)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from clinosim.simulator.engine import simulate_forward
from clinosim.simulator.state.checkpoint import STATE_FILE
from clinosim.simulator.state.store import (
    capture_state,
    load_state,
    open_state,
    save_changes,
    save_state,
)
from clinosim.types.config import SimulatorConfig
from clinosim.types.patient import HomeMedication, TemporalStatePeriod
from tests.support.object_graph import assert_same_graph, state_graph

# (country, population, end). The year-end cases use 1000 persons so that they have newborns (200 had none).
# The mid-year JP case leaves a post-discharge event and calendar events in the queue.
CASES = [("US", 1000, "2025-12-31"), ("JP", 1000, "2025-12-31"), ("JP", 500, "2025-06-17")]


@pytest.mark.parametrize(("country", "population", "end"), CASES)
def test_real_state_round_trips(country: str, population: int, end: str, tmp_path: Path) -> None:
    """Capture the state a run leaves at ``end``, save, load, and compare the whole graph."""
    config = SimulatorConfig(
        catchment_population=population,
        time_range=("2025-01-01", end),
        random_seed=42,
        country=country,
        snapshot_date=end,
    )
    forward = simulate_forward(config)
    state = capture_state(forward.ctx)
    kinds = {e[-1].kind for e in state.queue_heap}
    if not state.perinatal_emitted and "post_discharge" not in kinds:
        pytest.fail(f"{country}: no newborn tracker entry and no post_discharge event, identity paths unexercised")
    newborn_profiles = [
        r for r in state.patient_records if r.patient.patient_id not in state.population.initial_person_ids
    ]
    if end == "2025-12-31" and not newborn_profiles:
        pytest.fail(f"{country}: no newborn person with a record, the mother/newborn sharing path is unexercised")
    save_state(state, tmp_path / "state")
    loaded = load_state(tmp_path / "state")
    size = (tmp_path / "state" / STATE_FILE).stat().st_size
    print(f"{country}: records={len(state.patient_records)} queue_kinds={sorted(kinds)} size={size}")
    assert_same_graph(state_graph(state), state_graph(loaded))

    # Every person changed and no record written again: the records still hold their person's visit ledger.
    units = open_state(tmp_path / "state")
    units.load_all()
    for person in units.state.population.persons.values():
        person.current_medications.insert(0, HomeMedication(drug_name="added"))
        person.state_periods.insert(0, TemporalStatePeriod(state_type="added", start_date=date(2025, 1, 1)))
    changes = units.changes()
    assert changes.persons == set(units.state.population.persons) and not changes.records
    save_changes(units.state, units, changes, tmp_path / "partial")
    assert_same_graph(state_graph(units.state), state_graph(load_state(tmp_path / "partial")))
