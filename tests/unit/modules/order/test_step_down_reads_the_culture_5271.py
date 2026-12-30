"""The step-down to an oral antibiotic during the stay reads the stay's cultures (Issue #5271).

The discharge prescription already asks whether every reported isolate supports the oral drug (Issue #5267). The
switch made during the stay asks the same question, so a stay cannot step down to a drug its own isolate is reported
resistant to and then contradict itself at discharge. The invariant is read off forced cohorts of every disease whose
protocol names a step-down, for both countries, whatever the draws.
"""

from __future__ import annotations

import pytest

from clinosim.modules.order.culture_guided_discharge import is_judged, is_supported, reported_isolates
from clinosim.modules.order.step_down import is_step_down_order
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.unit

STEP_DOWN_DISEASES = ("urinary_tract_infection", "cellulitis", "bacterial_pneumonia", "sepsis")


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease_id", STEP_DOWN_DISEASES)
def test_no_stay_steps_down_to_a_drug_its_culture_rejects(disease_id: str, country: str) -> None:
    dataset = run_forced(
        ForcedScenario(disease_id=disease_id, country=country, count=25),
        SimulatorConfig(country=country),
    )
    judged = 0
    for record in dataset.patients:
        orders = list(record.orders)
        for order in orders:
            drug = order.drug_id or order.display_name
            if not is_step_down_order(order) or not is_judged(drug):
                continue
            judged += 1
            at = order.administration_start or order.ordered_datetime
            isolates = reported_isolates(record.microbiology, at)
            if not isolates:
                continue
            assert is_supported(drug, isolates, oral=True), (
                f"{record.patient.patient_id}: stepped down to {drug} although an isolate reported by "
                f"{at.isoformat()} does not support it"
            )
    # Without a step-down to judge, the loop above would pass on an empty cohort.
    assert judged, f"{disease_id} ({country}): no stay stepped down to an antibiotic the cultures judge"
