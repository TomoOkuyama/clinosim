"""An operated stay lasts its configured minimum and ends after its rehabilitation starts (Issue #4728).

The invariant is read off forced cohorts of every operated disease, for both countries, whatever the draws:
a stay that ends alive is not shorter than ``target_los.min``, and a stay with planned rehabilitation has a
session and ends on a later date than the first one.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.disease.localization import target_los_config
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.unit

OPERATED = ("hip_fracture", "wrist_fracture_surgical", "acute_appendicitis", "acute_cholecystitis")


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease_id", OPERATED)
def test_alive_operated_stay_honours_minimum_stay_and_rehabilitation(disease_id: str, country: str) -> None:
    protocol = load_disease_protocol(disease_id)
    count = 60 if disease_id == "hip_fracture" else 12
    dataset = run_forced(
        ForcedScenario(disease_id=disease_id, country=country, count=count),
        SimulatorConfig(country=country),
    )
    alive = [r for r in dataset.patients if not r.deceased]
    assert alive, "a forced cohort has surviving stays"
    for record in alive:
        enc = record.encounters[0]
        assert enc.discharge_datetime is not None
        cfg = target_los_config(protocol, country, enc.severity)
        if cfg is not None:
            minimum = timedelta(days=int(cfg.get("min", 0)))
            assert enc.discharge_datetime - enc.admission_datetime >= minimum, (
                f"{record.patient.patient_id}: stay shorter than target_los.min"
            )
        if disease_id == "hip_fracture":
            assert record.rehab_sessions, f"{record.patient.patient_id}: operated hip fracture without rehabilitation"
        if record.rehab_sessions:
            first = min(s.session_datetime for s in record.rehab_sessions)
            assert enc.discharge_datetime.date() >= first.date(), "stay ends before its rehabilitation starts"
