"""Issue #4197: the ED visit builds its work-up in three named steps.

``_simulate_ed_visit`` places the lab orders (with their results), then the
imaging orders, then the treatment orders, each from its own function; the
visit's orders and lab results are exactly what those steps return, in that
order, and each step counts its fired counter once per visit.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim import determinism, fired_counters
from clinosim.locale.loader import load_demographics
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import PersonRecord
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator import emergency
from clinosim.types.encounter import OrderType

pytestmark = pytest.mark.unit

_START = datetime(2026, 3, 2, 10, 0)
_STEPS = ("_ed_lab_orders", "_ed_imaging_orders", "_ed_treatment_orders")
_ORIGINAL = {name: getattr(emergency, name) for name in _STEPS}


def _visit(monkeypatch, condition: str, seed: int):
    returned: dict[str, list] = {}
    for name in _STEPS:
        step = _ORIGINAL[name]

        def _spy(*args, _step=step, _name=name, **kwargs):
            assert _name not in returned, f"{_name} called twice"
            result = _step(*args, **kwargs)
            returned[_name] = result
            return result

        monkeypatch.setattr(emergency, name, _spy)
    person = PersonRecord(
        person_id="T-4197", household_id="H", age=70, sex="F", date_of_birth=datetime(1956, 1, 1).date()
    )
    patient = activate_patient(person, determinism.default_rng(3), load_demographics("US"))
    roster = generate_roster("medium", "US", determinism.default_rng(7))
    fired_counters.reset()
    record = emergency._simulate_ed_visit(
        patient,
        {"name": condition},
        _START,
        roster,
        determinism.default_rng(seed),
        country="US",
        force_severity="moderate",
    )
    return record, returned, fired_counters.snapshot()


def test_the_visit_orders_are_the_labs_then_imaging_then_treatment_of_the_named_steps(monkeypatch) -> None:
    for seed in range(1003, 1023):
        record, returned, _ = _visit(monkeypatch, "elderly_fall", seed)
        assert set(returned) == set(_STEPS)
        lab_orders, lab_results = returned["_ed_lab_orders"]
        imaging = returned["_ed_imaging_orders"]
        treatment = returned["_ed_treatment_orders"]
        if lab_orders and imaging and treatment:
            break
    else:
        pytest.fail("no seed exercised every step")
    assert {o.order_type for o in lab_orders} == {OrderType.LAB}
    assert {o.order_type for o in imaging} == {OrderType.IMAGING}
    assert OrderType.LAB not in {o.order_type for o in treatment}
    assert [id(o) for o in record.orders] == [id(o) for o in (*lab_orders, *imaging, *treatment)]
    assert [id(r) for r in record.lab_results] == [id(r) for r in lab_results]


def test_each_step_counts_its_fired_counter_once_per_visit(monkeypatch) -> None:
    _, _, counts = _visit(monkeypatch, "elderly_fall", 1003)
    assert {k: counts.get(k) for k in ("ed.workup.labs", "ed.workup.imaging", "ed.workup.treatment")} == {
        "ed.workup.labs": 1,
        "ed.workup.imaging": 1,
        "ed.workup.treatment": 1,
    }
