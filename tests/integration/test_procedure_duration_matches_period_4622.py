"""Issue #4622: every procedure of a generated cohort states the length of its period.

The outpatient screening / chronic-follow-up procedures (CPAP, polysomnography,
colonoscopy, mammography, ultrasound, endoscopy, CT) and the delivery procedure
kept ``ProcedureRecord.duration_minutes``'s 90-minute default although their
period was shorter.
"""

from __future__ import annotations

from collections import Counter

import pytest

from clinosim.simulator import run_beta
from clinosim.types.config import SimulatorConfig

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_procedure_of_a_cohort_states_the_length_of_its_period(country: str) -> None:
    cfg = SimulatorConfig(random_seed=42, catchment_population=300, country=country, time_range=("2023-01", "2025-01"))
    dataset = run_beta(cfg)
    seen: Counter[str] = Counter()
    wrong: Counter[str] = Counter()
    for rec in dataset.patients:
        for proc in rec.procedures:
            seen[proc.procedure_type] += 1
            period = int((proc.end_datetime - proc.start_datetime).total_seconds() // 60)
            if proc.duration_minutes != period:
                wrong[proc.procedure_type] += 1
    assert seen, "the cohort has no procedure"
    assert not wrong, f"duration_minutes differs from the period: {dict(wrong)} of {dict(seen)}"
