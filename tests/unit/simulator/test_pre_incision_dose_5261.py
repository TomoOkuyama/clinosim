"""Issue #5261: a surgical prophylaxis entry (``pre_incision_minutes``) is one dose timed on the incision."""

from datetime import timedelta
from pathlib import Path

import pytest

from clinosim.api import run_forced
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.types.config import ForcedScenario, SimulatorConfig

_SURGICAL = ("elective_knee_arthroplasty", "wrist_fracture_surgical")
_PROTOCOLS = Path(__file__).parents[3] / "clinosim" / "modules" / "disease" / "reference_data"


@pytest.mark.unit
@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease_id", _SURGICAL)
def test_prophylaxis_is_one_dose_before_the_recorded_incision(disease_id: str, country: str) -> None:
    slot = "us" if country == "US" else "japan"
    entry = next(
        e for e in load_disease_protocol(disease_id).drugs["first_line"][slot] if e.get("pre_incision_minutes")
    )
    dataset = run_forced(
        ForcedScenario(disease_id=disease_id, count=12), SimulatorConfig(country=country, random_seed=42)
    )
    for record in dataset.patients:
        ids = {o.order_id for o in record.orders if o.drug_id == entry["drug_id"]}
        doses = [m for m in record.medication_administrations if m.order_id in ids]
        assert len(doses) == 1
        incision = record.procedures[0].start_datetime
        assert doses[0].actual_datetime == incision - timedelta(minutes=entry["pre_incision_minutes"])


@pytest.mark.unit
def test_every_entry_written_before_incision_is_a_pre_incision_dose() -> None:
    for path in sorted(_PROTOCOLS.glob("*.yaml")):
        disease_id = path.stem
        first_line = load_disease_protocol(disease_id).drugs.get("first_line") or {}
        for entries in (v for v in first_line.values() if isinstance(v, list)):
            for entry in entries:
                if "before incision" in entry.get("dose", "") or "pre-op prophylaxis" in entry.get("note", ""):
                    assert entry.get("pre_incision_minutes"), (disease_id, entry)
