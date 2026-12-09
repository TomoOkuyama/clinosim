"""Issue #4622: the delivery and abortion Procedure state the length of their period."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.perinatal import simulate_abortion_encounter, simulate_delivery_encounter
from clinosim.types.patient import PatientProfile
from tests.factories.delivery import force_delivery_mode

pytestmark = pytest.mark.unit


def _minutes(proc) -> int:  # type: ignore[no-untyped-def]
    return int((proc.end_datetime - proc.start_datetime).total_seconds() // 60)


def test_a_delivery_procedure_states_the_length_of_its_period_for_both_modes() -> None:
    for mode in ("cesarean", "vaginal"):
        with pytest.MonkeyPatch.context() as mp:
            force_delivery_mode(mp, mode)
            records = simulate_delivery_encounter(
                patient=PatientProfile(patient_id="POP-000001", sex="F", age=28),
                visit_date=datetime(2024, 7, 15, 10, 0),
                roster=StaffRoster(),
                rng=np.random.default_rng(42),
                country="US",
            )
        [proc] = records[0].procedures
        assert records[0].extensions["delivery"]["mode"] == mode
        assert proc.duration_minutes == _minutes(proc) > 0


def test_an_abortion_procedure_states_the_length_of_its_period() -> None:
    [rec] = simulate_abortion_encounter(
        PatientProfile(patient_id="POP-000001", sex="F", age=30),
        datetime(2024, 7, 15, 10, 0),
        "O03.9",
        StaffRoster(),
        np.random.default_rng(42),
        "US",
    )
    [proc] = rec.procedures
    assert proc.duration_minutes == _minutes(proc) > 0
