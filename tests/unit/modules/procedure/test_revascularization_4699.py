"""An acute myocardial infarction stay records the stent or bypass it was treated with (Issue #4699)."""

from __future__ import annotations

from collections import Counter

import pytest

from clinosim.modules.procedure.revascularization import (
    CABG,
    MEDICAL,
    PCI,
    plan_revascularization,
)
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig


def _plans(country: str, *, sex: str = "M", age: int = 65, codes: tuple[str, ...] = (), n: int = 4000):
    return [
        plan_revascularization(
            "acute_mi", encounter_id=f"ENC-{i}", sex=sex, age=age, chronic_codes=list(codes), country=country
        )
        for i in range(n)
    ]


@pytest.mark.parametrize(
    ("country", "sex", "pci", "cabg"),
    [("US", "M", 0.538, 0.102), ("US", "F", 0.460, 0.060), ("JP", "M", 0.857, 0.026), ("JP", "F", 0.857, 0.026)],
)
def test_the_strategy_shares_follow_the_data(country: str, sex: str, pci: float, cabg: float) -> None:
    counts = Counter(p.strategy for p in _plans(country, sex=sex))
    assert counts[PCI] / 4000 == pytest.approx(pci, abs=0.025)
    # a stay with no exclusion draws the bypass above the all-stays share (0.30 of stays are excluded)
    assert counts[CABG] / 4000 == pytest.approx(cabg / 0.7, abs=0.015)


@pytest.mark.parametrize("kwargs", [{"age": 90}, {"codes": ("F03",)}, {"codes": ("G30.9",)}])
def test_no_bypass_for_the_very_old_or_with_dementia(kwargs: dict) -> None:
    assert not [p for p in _plans("US", n=800, **kwargs) if p.strategy == CABG]


def test_a_revascularised_stay_has_an_angiogram_and_a_stent_within_the_time_bands() -> None:
    plans = _plans("JP")
    assert all(p.angiography for p in plans if p.strategy != MEDICAL)
    assert all(0.5 <= p.pci_delay_hours < 120 for p in plans if p.strategy == PCI)
    assert any(not p.angiography for p in plans if p.strategy == MEDICAL)


def test_another_disease_has_no_plan() -> None:
    assert (
        plan_revascularization(
            "bacterial_pneumonia", encounter_id="ENC-1", sex="M", age=65, chronic_codes=[], country="US"
        )
        is None
    )


def test_the_stay_carries_the_procedure_record_inside_its_dates() -> None:
    records = run_forced(
        ForcedScenario(disease_id="acute_mi", count=60), SimulatorConfig(country="US", random_seed=42)
    ).patients
    revascularised = 0
    for record in records:
        encounter = record.encounters[0]
        done = [p for p in record.procedures if p.procedure_type in ("coronary_pci", "coronary_artery_bypass")]
        assert len(done) <= 1
        for procedure in done:
            revascularised += 1
            assert encounter.admission_datetime <= procedure.start_datetime
            assert procedure.end_datetime <= encounter.discharge_datetime
            assert [o for o in record.orders if o.display_name == "Coronary_angiography"]
    assert revascularised >= 20
