"""The saved engine state of a real run loads back as the same object graph, sharing included (Issue #5145)."""

from __future__ import annotations

from pathlib import Path

import pytest

from clinosim.simulator.engine import simulate_forward
from clinosim.simulator.state.store import (
    PATIENT_STORE,
    capture_state,
    load_state,
    save_state,
    save_state_partial,
)
from clinosim.types.config import SimulatorConfig
from clinosim.types.patient import HomeMedication
from tests.support.object_graph import assert_same_graph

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
    result = save_state(state, tmp_path / "state")
    loaded = load_state(tmp_path / "state")
    sizes = {name: (tmp_path / "state" / name).stat().st_size for name in [*result.files, PATIENT_STORE]}
    print(f"{country}: records={len(state.patient_records)} queue_kinds={sorted(kinds)} sizes={sizes}")
    assert_same_graph(vars(state), vars(loaded))

    # The core saved again after every person's lists grew at the front, with no unit rewritten: each unit still
    # resolves to the very objects it held.
    for person in loaded.population.persons.values():
        person.current_medications.insert(0, HomeMedication(drug_name="added"))
        if person.allergies:
            person.allergies.insert(0, person.allergies[-1])
        person.state_periods.insert(0, HomeMedication(drug_name="added"))  # type: ignore[arg-type]
    save_state_partial(loaded, tmp_path / "state", tmp_path / "partial", [])
    assert_same_graph(vars(loaded), vars(load_state(tmp_path / "partial")))
