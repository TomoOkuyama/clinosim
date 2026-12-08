"""The state-based early release does not end a stay before the archetype's last authored step (Issue #4633).

The sampled stay length already reaches two days past the latest authored ``day_N`` step (Issue #4551); the
early-release gate opens no earlier than that same floor, so a patient who is ready for discharge sooner is
still in hospital when the step fires. The decision harness is the one of the discharge characterization table.
"""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.modules.disease.authored_steps import authored_step_los_floor
from clinosim.simulator import daily_loop
from clinosim.types.patient import PatientProfile
from tests.unit.simulator.test_discharge_decision_characterization import ADMIT, Case, _install, _protocol

pytestmark = pytest.mark.unit

TARGET_LOS = 9  # what the sampled length is raised to for a day-7 step (Issue #4551)
MIN_LOS = 2


def _stay_length(monkeypatch: pytest.MonkeyPatch, country: str, archetypes: dict) -> int:
    protocol = _protocol(True).model_copy(update={"course_archetypes": archetypes})
    with monkeypatch.context() as patch:
        _install(patch, Case(country, True, None, "ready"))
        result = daily_loop._run_daily_loop(
            _ready_state(),
            PatientProfile(patient_id="POP-4132", age=70, sex="M"),
            "atrial_fibrillation_rvr",
            protocol,
            "slow",
            None,
            [],
            ADMIT,
            TARGET_LOS,
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            np.random.default_rng(4633),
            country_key=country,
            min_los=MIN_LOS,
            encounter_id="ENC-4633",
            max_los=None,
            master_seed=42,
        )
    return result.actual_los


def _ready_state():  # type: ignore[no-untyped-def]
    from tests.unit.simulator.test_discharge_decision_characterization import _state

    return _state("ready")


@pytest.mark.parametrize("country", ["us", "japan"])
def test_ready_patient_stays_to_the_authored_step_floor(monkeypatch: pytest.MonkeyPatch, country: str) -> None:
    archetypes = {"slow": {"treatment_modifications": {"day_7": {}}}}
    floor = authored_step_los_floor(_protocol(True).model_copy(update={"course_archetypes": archetypes}), "slow")
    assert floor == 9
    assert _stay_length(monkeypatch, country, archetypes) == floor


def test_archetype_without_a_step_still_releases_early(monkeypatch: pytest.MonkeyPatch) -> None:
    # Japanese practice holds a stable patient to the sampled target anyway (Issue #3931), so the US shows it.
    assert _stay_length(monkeypatch, "us", {"slow": {}}) < TARGET_LOS
